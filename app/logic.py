"""Pure rules for timestamp, machine-state, energy, and tariff calculations."""

import math
from datetime import datetime, timedelta, timezone
IST = timezone(timedelta(hours=5, minutes=30), name="IST")
TARIFFS = {"peak": 10.50, "normal": 8.00, "off_peak": 6.00}
TARIFF_HOURS = (6, 18, 22)
SHIFT_HOURS = (6, 14, 22)


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp and normalize it to UTC; naive values are unsafe."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be an ISO-8601 value with timezone")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("timestamp must be a valid ISO-8601 value") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include Z or an explicit UTC offset")
    return parsed.astimezone(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """SQLite drops timezone metadata; restore the UTC convention on read."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def tariff_name(local_dt: datetime) -> str:
    hour = local_dt.astimezone(IST).hour
    if 18 <= hour < 22:
        return "peak"
    if hour >= 22 or hour < 6:
        return "off_peak"
    return "normal"


def shift_name(local_dt: datetime) -> tuple[str, str]:
    local_dt = local_dt.astimezone(IST)
    hour = local_dt.hour
    day = local_dt.date()
    if 6 <= hour < 14:
        return "A", day.isoformat()
    if 14 <= hour < 22:
        return "B", day.isoformat()
    if hour < 6:
        return "C", (day - timedelta(days=1)).isoformat()
    return "C", day.isoformat()


def classify(machine, kw: float | None) -> str:
    if kw is None or not math.isfinite(kw) or kw < 0 or kw > machine.rated_max_kw:
        return "OVERLOAD/FAULT"
    if kw < machine.off_threshold_kw:
        return "OFF"
    if kw <= machine.idle_max_kw:
        return "IDLE"
    if kw >= machine.cutting_min_kw:
        return "CUTTING"
    # Small gaps in the supplied machine profiles are conservatively treated as idle.
    return "IDLE"


def power_integral(prev_kw: float, curr_kw: float, seconds: float) -> float:
    """Trapezoidal power integration in kWh, used only when counters are unusable."""
    if seconds <= 0:
        return 0.0
    average_kw = (max(0.0, prev_kw) + max(0.0, curr_kw)) / 2.0
    return average_kw * seconds / 3600.0


def interval_energy(prev, curr) -> tuple[float, str]:
    """Return interval energy and its provenance for chronological, valid readings."""
    seconds = (as_utc(curr.timestamp) - as_utc(prev.timestamp)).total_seconds()
    if seconds <= 0:
        return 0.0, "unusable_interval"
    old = prev.kwh_total
    new = curr.kwh_total
    counters_valid = (
        old is not None and new is not None and
        math.isfinite(old) and math.isfinite(new) and old >= 0 and new >= 0
    )
    if counters_valid and new >= old:
        return new - old, "meter"
    estimate = power_integral(prev.kw, curr.kw, seconds)
    if counters_valid and new < old:
        return estimate, "estimated_after_reset"
    return estimate, "estimated_power_integration"


def interval_slices(start_utc: datetime, end_utc: datetime, energy_kwh: float):
    """Split signed energy proportionally at IST tariff and shift boundaries.

    Intervals use a half-open [start, end) convention. With only endpoint samples,
    proportional allocation assumes constant average power over elapsed time.
    """
    start_utc, end_utc = as_utc(start_utc), as_utc(end_utc)
    if end_utc <= start_utc or energy_kwh == 0:
        return []
    total_seconds = (end_utc - start_utc).total_seconds()
    points = [start_utc]
    cursor = start_utc
    while cursor < end_utc:
        local = cursor.astimezone(IST)
        candidates = []
        for offset in range(3):
            day = (local + timedelta(days=offset)).date()
            for hour in sorted(set(TARIFF_HOURS + SHIFT_HOURS)):
                boundary = datetime(day.year, day.month, day.day, hour, tzinfo=IST).astimezone(timezone.utc)
                if boundary > cursor:
                    candidates.append(boundary)
        next_boundary = min(candidates) if candidates else end_utc
        if next_boundary >= end_utc:
            break
        points.append(next_boundary)
        cursor = next_boundary
    points.append(end_utc)

    pieces = []
    for start, end in zip(points, points[1:]):
        midpoint = start + (end - start) / 2
        local = midpoint.astimezone(IST)
        shift, shift_day = shift_name(local)
        tariff = tariff_name(local)
        kwh = energy_kwh * (end - start).total_seconds() / total_seconds
        pieces.append({
            "start": start,
            "end": end,
            "shift": shift,
            "shift_day": shift_day,
            "tariff": tariff,
            "kwh": kwh,
            "cost": kwh * TARIFFS[tariff],
        })
    return pieces
