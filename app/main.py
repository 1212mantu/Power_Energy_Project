"""HTTP API and dashboard for the local Unit-2 power monitor."""

import math
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine, get_db
from .logic import (
    TARIFFS, as_utc, classify, interval_energy, interval_slices, parse_timestamp,
)
from .models import Adjustment, Alert, Machine, MeterAssignment, Reading, User
from .security import hash_pin, verify_pin
from .seed import seed

def json_number(value):
    if value is None or math.isfinite(value):
        return value
    return str(value)


@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed(db)
    yield


app = FastAPI(title="Power & Energy Monitor", version="1.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/")
def home():
    return FileResponse("app/static/index.html")


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    seeded_sample = db.execute(select(Reading.id).where(
        Reading.packet_id.like("PKT-%"),
    ).limit(1)).first() is not None
    return {
        "ok": True,
        "database": engine.dialect.name,
        "sample_telemetry_loaded": seeded_sample,
    }


class ReadingIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    packet_id: str = Field(min_length=1, max_length=80)
    meter_id: str = Field(min_length=1, max_length=20)
    ts: str = Field(min_length=1, max_length=64)
    kw: float | None = None
    kwh_total: float | None = None
    voltage_v: float | None = None
    pf: float | None = None


def assignment_for_meter(db: Session, meter_id: str, ts: datetime):
    ts = as_utc(ts)
    rows = db.execute(select(MeterAssignment).where(
        MeterAssignment.meter_id == meter_id,
        MeterAssignment.valid_from <= ts,
    ).order_by(MeterAssignment.valid_from.desc())).scalars().all()
    for row in rows:
        start = as_utc(row.valid_from)
        end = as_utc(row.valid_to) if row.valid_to is not None else None
        if start <= ts and (end is None or ts < end):
            return row
    return None


def machine_for_meter(db: Session, meter_id: str, ts: datetime):
    assignment = assignment_for_meter(db, meter_id, ts)
    return db.get(Machine, assignment.machine_id) if assignment else None


def create_active_alert(db: Session, machine: Machine, kind: str, message: str, created_at: datetime):
    created_at = as_utc(created_at)
    active = db.execute(select(Alert).where(
        Alert.machine_id == machine.id,
        Alert.kind == kind,
        Alert.acknowledged.is_(False),
    ).limit(1)).scalar_one_or_none()
    if active:
        return False
    # Acknowledging an ongoing condition must not make every subsequent packet
    # reopen the same event. A later event gets a different event-time timestamp.
    same_event = db.execute(select(Alert.id).where(
        Alert.machine_id == machine.id,
        Alert.kind == kind,
        Alert.created_at == created_at,
    ).limit(1)).first()
    if same_event:
        return False
    db.add(Alert(machine_id=machine.id, kind=kind, message=message, created_at=created_at))
    db.flush()
    return True


def evaluate_alerts(db: Session, machine: Machine, reading: Reading):
    """Evaluate event-time history so late packets do not create false transitions."""
    ts = as_utc(reading.timestamp)
    if reading.fault_reason in {"null_kw", "sensor_fault", "negative_kw", "non_finite_kw"}:
        create_active_alert(
            db, machine, "fault",
            f"{machine.id} meter {reading.meter_id} reported {reading.fault_reason}", ts,
        )

    series = db.execute(select(Reading).where(
        Reading.meter_id == reading.meter_id,
    ).order_by(Reading.timestamp, Reading.id)).scalars().all()

    idle_start = None
    last_idle_ts = None
    idle_alert_at = None
    overload_run = 0
    overload_start = None
    overload_alert_at = None
    debounce = max(2, int(os.getenv("OVERLOAD_DEBOUNCE_READINGS", "2")))
    debounce_seconds = max(1, int(os.getenv("OVERLOAD_DEBOUNCE_SECONDS", "10")))
    idle_max_gap = timedelta(minutes=max(1, int(os.getenv("IDLE_MAX_SAMPLE_GAP_MINUTES", "10"))))
    for point in series:
        point_ts = as_utc(point.timestamp)
        point_machine = machine_for_meter(db, point.meter_id, point_ts)
        if point_machine is None or point_machine.id != machine.id:
            idle_start = None
            last_idle_ts = None
            idle_alert_at = None
            overload_run = 0
            overload_start = None
            overload_alert_at = None
            continue

        if (point.valid and point.kw is not None and
                classify(machine, point.kw) == "IDLE"):
            if idle_start is None or (last_idle_ts and point_ts - last_idle_ts > idle_max_gap):
                idle_start = point_ts
            last_idle_ts = point_ts
            if (idle_alert_at is None and
                    point_ts - idle_start >= timedelta(minutes=max(1, int(os.getenv("IDLE_ALERT_MINUTES", "15"))))):
                idle_alert_at = point_ts
        else:
            idle_start = None
            last_idle_ts = None
            idle_alert_at = None

        if point.fault_reason == "above_rated_max":
            if overload_run == 0:
                overload_start = point_ts
                overload_alert_at = None
            overload_run += 1
            if (overload_alert_at is None and overload_run >= debounce and
                    point_ts - overload_start >= timedelta(seconds=debounce_seconds)):
                overload_alert_at = point_ts
        else:
            overload_run = 0
            overload_start = None
            overload_alert_at = None

    if idle_alert_at:
        create_active_alert(
            db, machine, "idle",
            f"{machine.id} has remained idle for at least {max(1, int(os.getenv('IDLE_ALERT_MINUTES', '15')))} minutes",
            idle_alert_at,
        )
    if overload_alert_at:
        create_active_alert(
            db, machine, "overload",
            f"{machine.id} exceeded its rated power on {debounce} consecutive readings",
            overload_alert_at,
        )


@app.post("/api/ingest")
def ingest(payload: list[ReadingIn], db: Session = Depends(get_db)):
    accepted = duplicates = faults = unknown = 0
    for item in payload:
        if db.execute(select(Reading.id).where(Reading.packet_id == item.packet_id)).first():
            duplicates += 1
            continue
        try:
            ts = parse_timestamp(item.ts)
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422, str(exc)) from exc

        machine = machine_for_meter(db, item.meter_id, ts)
        if machine is None:
            unknown += 1
        reason = None
        if item.kw is None:
            reason = "null_kw"
        elif not math.isfinite(item.kw):
            reason = "non_finite_kw"
        elif item.kw == -999:
            reason = "sensor_fault"
        elif item.kw < 0:
            reason = "negative_kw"
        elif machine and item.kw > machine.rated_max_kw:
            reason = "above_rated_max"
        elif machine is None:
            reason = "unknown_meter"

        reading = Reading(
            packet_id=item.packet_id,
            meter_id=item.meter_id,
            timestamp=ts,
            kw=item.kw,
            kwh_total=item.kwh_total,
            voltage_v=item.voltage_v,
            pf=item.pf,
            valid=reason is None,
            fault_reason=reason,
        )
        db.add(reading)
        db.flush()
        if reason:
            faults += 1
        if machine:
            evaluate_alerts(db, machine, reading)
        accepted += 1
    db.commit()
    return {
        "accepted": accepted,
        "duplicates_ignored": duplicates,
        "faults_recorded": faults,
        "unknown_meter_readings": unknown,
    }


@app.get("/api/machines")
def machines(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    stale_after = timedelta(minutes=max(1, int(os.getenv("STALE_READING_MINUTES", "15"))))
    all_readings = db.execute(select(Reading).order_by(Reading.timestamp.desc(), Reading.id.desc())).scalars().all()
    result = []
    for machine in db.execute(select(Machine).order_by(Machine.cell, Machine.id)).scalars():
        latest = None
        for reading in all_readings:
            assignment = assignment_for_meter(db, reading.meter_id, reading.timestamp)
            if assignment and assignment.machine_id == machine.id:
                latest = reading
                break
        if latest is None:
            result.append({
                "id": machine.id, "cell": machine.cell, "type": machine.machine_type,
                "kw": None, "meter_id": None, "status": "NO DATA", "last_seen": None,
                "stale": True, "fault_reason": None,
            })
            continue
        latest_ts = as_utc(latest.timestamp)
        status = "OVERLOAD/FAULT" if not latest.valid else classify(machine, latest.kw)
        result.append({
            "id": machine.id, "cell": machine.cell, "type": machine.machine_type,
            "kw": json_number(latest.kw), "meter_id": latest.meter_id, "status": status,
            "last_seen": latest_ts.isoformat(), "stale": now - latest_ts > stale_after,
            "fault_reason": latest.fault_reason,
        })
    return result


@app.get("/api/alerts")
def alerts(db: Session = Depends(get_db)):
    rows = db.execute(select(Alert).order_by(Alert.created_at.desc(), Alert.id.desc())).scalars().all()
    return [{
        "id": a.id, "machine_id": a.machine_id, "kind": a.kind, "message": a.message,
        "created_at": as_utc(a.created_at).isoformat(), "acknowledged": a.acknowledged,
        "acknowledged_by": a.acknowledged_by, "rca_note": a.rca_note,
    } for a in rows]


class AckIn(BaseModel):
    user: str = Field(min_length=1, max_length=40)
    pin: str = Field(min_length=4, max_length=20)
    note: str = Field(min_length=3, max_length=2000)


@app.post("/api/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: int, body: AckIn, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.name == body.user)).scalar_one_or_none()
    if not user or not verify_pin(body.pin, user.name, user.pin_hash):
        raise HTTPException(401, "Invalid user or PIN")
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alert not found")
    if alert.acknowledged:
        raise HTTPException(409, "Alert has already been acknowledged")
    user.pin_hash = hash_pin(body.pin, user.name)
    alert.acknowledged = True
    alert.acknowledged_by = user.name
    alert.rca_note = body.note.strip()
    db.commit()
    return {"ok": True, "acknowledged_by": user.name}


class AdjustmentIn(BaseModel):
    machine_id: str = Field(min_length=1, max_length=8)
    start_at: str
    end_at: str
    kwh_delta: float
    reason: str = Field(min_length=3, max_length=2000)
    created_by: str = Field(min_length=1, max_length=40)
    pin: str = Field(min_length=4, max_length=20)


@app.post("/api/adjustments")
def adjustment(body: AdjustmentIn, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.name == body.created_by)).scalar_one_or_none()
    if not user or not verify_pin(body.pin, user.name, user.pin_hash):
        raise HTTPException(401, "Invalid user or PIN")
    if user.role not in ("maintenance", "it_admin"):
        raise HTTPException(403, "Maintenance or IT admin role required")
    if not math.isfinite(body.kwh_delta):
        raise HTTPException(422, "kwh_delta must be finite")
    try:
        start = parse_timestamp(body.start_at)
        end = parse_timestamp(body.end_at)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if end <= start:
        raise HTTPException(422, "end_at must be after start_at")
    if db.get(Machine, body.machine_id) is None:
        raise HTTPException(404, "Machine not found")
    row = Adjustment(
        machine_id=body.machine_id, start_at=start, end_at=end,
        kwh_delta=body.kwh_delta, reason=body.reason.strip(), created_by=user.name,
    )
    user.pin_hash = hash_pin(body.pin, user.name)
    db.add(row)
    db.commit()
    return {"id": row.id, "message": "Adjustment stored separately; raw readings unchanged"}


def _report(db: Session, start_dt: datetime, end_dt: datetime):
    machine_map = {m.id: m for m in db.execute(select(Machine)).scalars()}
    assignments = db.execute(select(MeterAssignment)).scalars().all()
    by_meter = {}
    for assignment in assignments:
        by_meter.setdefault(assignment.meter_id, []).append(assignment)

    grouped = {}
    readings = db.execute(select(Reading).where(Reading.timestamp <= end_dt)
                          .order_by(Reading.meter_id, Reading.timestamp, Reading.id)).scalars().all()
    for reading in readings:
        reading_ts = as_utc(reading.timestamp)
        assignment = None
        for candidate in by_meter.get(reading.meter_id, []):
            valid_from = as_utc(candidate.valid_from)
            valid_to = as_utc(candidate.valid_to) if candidate.valid_to is not None else None
            if valid_from <= reading_ts and (valid_to is None or reading_ts < valid_to):
                assignment = candidate
                break
        if assignment and assignment.machine_id in machine_map:
            grouped.setdefault((reading.meter_id, assignment.machine_id), []).append(reading)

    buckets = {}
    tariff_totals = {name: {"kwh": 0.0, "cost": 0.0} for name in TARIFFS}
    source_totals = {}
    source_counts = {}
    machine_idle = {}
    machine_energy = {}
    reset_intervals = 0

    def add_piece(machine_id, cell, piece, source, idle=False):
        key = (piece["shift_day"], piece["shift"], cell)
        bucket = buckets.setdefault(key, {
            "shift_day": key[0], "shift": key[1], "cell": cell,
            "kwh": 0.0, "cost": 0.0, "idle_waste_kwh": 0.0, "idle_waste_cost": 0.0,
            "tariffs": {name: {"kwh": 0.0, "cost": 0.0} for name in TARIFFS},
        })
        bucket["kwh"] += piece["kwh"]
        bucket["cost"] += piece["cost"]
        bucket["tariffs"][piece["tariff"]]["kwh"] += piece["kwh"]
        bucket["tariffs"][piece["tariff"]]["cost"] += piece["cost"]
        tariff_totals[piece["tariff"]]["kwh"] += piece["kwh"]
        tariff_totals[piece["tariff"]]["cost"] += piece["cost"]
        source_totals[source] = source_totals.get(source, 0.0) + piece["kwh"]
        machine_total = machine_energy.setdefault(
            machine_id, {"machine_id": machine_id, "kwh": 0.0, "cost": 0.0},
        )
        machine_total["kwh"] += piece["kwh"]
        machine_total["cost"] += piece["cost"]
        if idle:
            bucket["idle_waste_kwh"] += piece["kwh"]
            bucket["idle_waste_cost"] += piece["cost"]
            rank = machine_idle.setdefault(machine_id, {"machine_id": machine_id, "idle_waste_kwh": 0.0, "idle_waste_cost": 0.0})
            rank["idle_waste_kwh"] += piece["kwh"]
            rank["idle_waste_cost"] += piece["cost"]

    for (meter_id, machine_id), series in grouped.items():
        machine = machine_map[machine_id]
        series.sort(key=lambda r: (as_utc(r.timestamp), r.id))
        for previous, current in zip(series, series[1:]):
            if not previous.valid or not current.valid or previous.kw is None or current.kw is None:
                continue
            previous_ts, current_ts = as_utc(previous.timestamp), as_utc(current.timestamp)
            start = max(previous_ts, start_dt)
            end = min(current_ts, end_dt)
            if end <= start:
                continue
            energy, source = interval_energy(previous, current)
            if source == "unusable_interval":
                continue
            fraction = (end - start).total_seconds() / (current_ts - previous_ts).total_seconds()
            energy *= fraction
            source_totals.setdefault(source, 0.0)
            source_counts[source] = source_counts.get(source, 0) + 1
            if source == "estimated_after_reset":
                reset_intervals += 1
            idle = classify(machine, previous.kw) == "IDLE" and classify(machine, current.kw) == "IDLE"
            for piece in interval_slices(start, end, energy):
                add_piece(machine_id, machine.cell, piece, source, idle=idle)

    adjustments = db.execute(select(Adjustment).where(
        Adjustment.start_at < end_dt, Adjustment.end_at > start_dt,
    )).scalars().all()
    for correction in adjustments:
        start = max(as_utc(correction.start_at), start_dt)
        end = min(as_utc(correction.end_at), end_dt)
        full_seconds = (as_utc(correction.end_at) - as_utc(correction.start_at)).total_seconds()
        if end <= start or full_seconds <= 0:
            continue
        energy = correction.kwh_delta * (end - start).total_seconds() / full_seconds
        source_counts["manual_adjustment"] = source_counts.get("manual_adjustment", 0) + 1
        for piece in interval_slices(start, end, energy):
            add_piece(correction.machine_id, machine_map[correction.machine_id].cell, piece,
                      "manual_adjustment", idle=False)

    fault_count = db.execute(select(Reading.id).where(
        Reading.timestamp >= start_dt, Reading.timestamp < end_dt, Reading.valid.is_(False),
    )).all()
    total_kwh = round(sum(bucket["kwh"] for bucket in buckets.values()), 6)
    total_cost = round(sum(bucket["cost"] for bucket in buckets.values()), 4)
    rows = []
    for key, bucket in sorted(buckets.items()):
        bucket["tariffs"] = {
            name: {"kwh": round(values["kwh"], 6), "cost": round(values["cost"], 4)}
            for name, values in bucket["tariffs"].items()
        }
        for field in ("kwh", "cost", "idle_waste_kwh", "idle_waste_cost"):
            bucket[field] = round(bucket[field], 6 if field.endswith("kwh") else 4)
        rows.append(bucket)

    top3 = sorted(machine_idle.values(), key=lambda item: item["idle_waste_kwh"], reverse=True)[:3]
    for item in top3:
        item["idle_waste_kwh"] = round(item["idle_waste_kwh"], 6)
        item["idle_waste_cost"] = round(item["idle_waste_cost"], 4)
    top3_energy = sorted(machine_energy.values(), key=lambda item: item["kwh"], reverse=True)[:3]
    for item in top3_energy:
        item["kwh"] = round(item["kwh"], 6)
        item["cost"] = round(item["cost"], 4)
    return {
        "currency": "INR",
        "rows": rows,
        "total_kwh": total_kwh,
        "total_cost": total_cost,
        "tariff_totals": {
            name: {"kwh": round(value["kwh"], 6), "cost": round(value["cost"], 4)}
            for name, value in tariff_totals.items()
        },
        "top3_idle_waste": top3,
        "top3_energy_consumers": top3_energy,
        "energy_sources": {
            name: {"kwh": round(value, 6), "interval_count": source_counts.get(name, 0)}
            for name, value in source_totals.items()
        },
        "meter_reset_intervals": reset_intervals,
        "fault_readings": len(fault_count),
        "note": "Raw readings are preserved. Counter deltas are meter-derived; gaps, missing counters and resets use trapezoidal kW integration. Intervals are split proportionally in IST.",
    }


@app.get("/api/report")
def report(start: str, end: str, db: Session = Depends(get_db)):
    try:
        start_dt = parse_timestamp(start)
        end_dt = parse_timestamp(end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if end_dt <= start_dt:
        raise HTTPException(422, "end must be after start")
    return _report(db, start_dt, end_dt)


@app.get("/api/readings")
def readings(limit: int = Query(default=100, ge=1, le=500), valid: bool | None = None,
             db: Session = Depends(get_db)):
    statement = select(Reading)
    if valid is not None:
        statement = statement.where(Reading.valid.is_(valid))
    rows = db.execute(statement.order_by(Reading.timestamp.desc(), Reading.id.desc()).limit(limit)).scalars().all()
    return [{
        "packet_id": r.packet_id, "meter_id": r.meter_id,
        "timestamp": as_utc(r.timestamp).isoformat(), "kw": json_number(r.kw),
        "kwh_total": json_number(r.kwh_total), "valid": r.valid, "fault_reason": r.fault_reason,
    } for r in rows]


@app.get("/api/faults")
def faults(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(select(Reading).where(Reading.valid.is_(False))
                      .order_by(Reading.timestamp.desc(), Reading.id.desc()).limit(limit)).scalars().all()
    result = []
    for reading in rows:
        assignment = assignment_for_meter(db, reading.meter_id, reading.timestamp)
        result.append({
            "packet_id": reading.packet_id, "meter_id": reading.meter_id,
            "timestamp": as_utc(reading.timestamp).isoformat(), "kw": json_number(reading.kw),
            "fault_reason": reading.fault_reason,
            "machine_id": assignment.machine_id if assignment else None,
        })
    return result


@app.get("/api/meters")
def meter_assignments(db: Session = Depends(get_db)):
    assignments = db.execute(select(MeterAssignment).order_by(
        MeterAssignment.machine_id, MeterAssignment.valid_from,
    )).scalars().all()
    return [{
        "meter_id": row.meter_id,
        "machine_id": row.machine_id,
        "valid_from": as_utc(row.valid_from).isoformat(),
        "valid_to": as_utc(row.valid_to).isoformat() if row.valid_to is not None else None,
    } for row in assignments]
