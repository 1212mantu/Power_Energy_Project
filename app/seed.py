from datetime import datetime, timezone
from sqlalchemy.orm import Session
from .models import Alert, Machine, MeterAssignment, Reading, User
from .logic import parse_timestamp
from .security import hash_pin

MACHINES = [
("M01","C1","VMC-850",15,.15,1.80,1.81,"EM-01A"),
("M02","C1","VMC-850",15,.15,1.80,1.81,"EM-02A"),
("M03","C1","CNC Lathe",11,.10,1.20,1.21,"EM-03A"),
("M04","C1","CNC Lathe",11,.10,1.20,1.21,"EM-04A"),
("M05","C2","5-Axis Mill",22,.20,2.50,2.51,"EM-05B"),
("M06","C2","5-Axis Mill",22,.20,2.50,2.51,"EM-06A"),
("M07","C2","Surface Grinder",7.5,.10,.90,.91,"EM-07A"),
("M08","C2","Surface Grinder",7.5,.10,.90,.91,"EM-08A"),
("M09","C3","Boring Mill",18.5,.20,2.20,2.21,"EM-09A"),
("M10","C3","Boring Mill",18.5,.20,2.20,2.21,"EM-10A"),
("M11","C3","HMC-500",18.5,.20,2.20,2.21,"EM-11A"),
("M12","C3","HMC-500",18.5,.20,2.20,2.21,"EM-12A"),
]
USERS = [("Ramesh","1111","supervisor"),("Anitha","2222","supervisor"),
         ("Meenakshi","3333","maintenance"),("Kavitha","4444","manager"),
         ("Prakash","5555","it_admin")]

# The assignment's feed has truncated voltage fields, so the seeded replay keeps
# those optional values null instead of inventing measurements.
SAMPLE_READINGS = [
    ("PKT-001", "EM-01A", "2026-11-10T06:00:00+05:30", 0.85),
    ("PKT-002", "EM-01A", "2026-11-10T06:05:00+05:30", 6.40),
    ("PKT-003", "EM-01A", "2026-11-10T06:10:00+05:30", 6.20),
    ("PKT-004", "EM-01A", "2026-11-10T06:15:00+05:30", 17.50),
    ("PKT-005", "EM-01A", "2026-11-10T06:15:08+05:30", 6.10),
    ("PKT-006", "EM-03A", "2026-11-10T08:00:00+05:30", 0.65),
    ("PKT-007", "EM-03A", "2026-11-10T08:10:00+05:30", 0.62),
    ("PKT-008", "EM-03A", "2026-11-10T08:20:00+05:30", 0.64),
    ("PKT-009", "EM-05A", "2026-11-10T09:30:00+05:30", 9.20),
    ("PKT-010", "EM-05A", "2026-11-10T09:45:00+05:30", -999.0),
    ("PKT-011", "EM-05B", "2026-11-10T10:05:00+05:30", 8.90),
    ("PKT-012", "EM-05B", "2026-11-10T10:35:00+05:30", 9.10),
    ("PKT-013", "EM-06A", "2026-11-10T08:25:00Z", 11.40),
    ("PKT-014", "EM-06A", "2026-11-10T08:40:00Z", 11.20),
    ("PKT-015", "EM-06A", "2026-11-10T08:15:00Z", 11.00),
    ("PKT-016", "EM-09A", "2026-11-10T17:50:00+05:30", 8.40),
    ("PKT-017", "EM-09A", "2026-11-10T18:10:00+05:30", 8.60),
    ("PKT-018", "EM-11A", "2026-11-10T21:50:00+05:30", 7.80),
    ("PKT-019", "EM-11A", "2026-11-10T22:10:00+05:30", 0.00),
]

def seed(db: Session):
    if db.query(Machine).count() == 0:
        for mid,cell,typ,rated,off,idle,cut,meter in MACHINES:
            db.add(Machine(id=mid,cell=cell,machine_type=typ,rated_max_kw=rated,
                           off_threshold_kw=off,idle_min_kw=off,idle_max_kw=idle,
                           cutting_min_kw=cut))
            # M05 historical meter identity, replaced at 10:00 IST on 2026-11-10.
            if mid == "M05":
                db.add(MeterAssignment(meter_id="EM-05A",machine_id=mid,
                    valid_from=datetime(2020,1,1,tzinfo=timezone.utc),
                    valid_to=datetime.fromisoformat("2026-11-10T04:30:00+00:00")))
                db.add(MeterAssignment(meter_id="EM-05B",machine_id=mid,
                    valid_from=datetime.fromisoformat("2026-11-10T04:30:00+00:00")))
            else:
                db.add(MeterAssignment(meter_id=meter,machine_id=mid,
                    valid_from=datetime(2020,1,1,tzinfo=timezone.utc)))
    if db.query(User).count() == 0:
        for name,pin,role in USERS:
            db.add(User(name=name,pin_hash=hash_pin(pin, name),role=role))
    if db.query(Reading).count() == 0:
        machine_by_meter = {row[-1]: row[0] for row in MACHINES}
        machine_by_meter["EM-05A"] = "M05"
        machine_max = {row[0]: row[3] for row in MACHINES}
        for packet_id, meter_id, timestamp, kw in SAMPLE_READINGS:
            ts = parse_timestamp(timestamp)
            machine_id = machine_by_meter.get(meter_id)
            reason = None
            if kw == -999:
                reason = "sensor_fault"
            elif kw < 0:
                reason = "negative_kw"
            elif machine_id and kw > machine_max[machine_id]:
                reason = "above_rated_max"
            db.add(Reading(
                packet_id=packet_id, meter_id=meter_id, timestamp=ts, kw=kw,
                kwh_total=None, voltage_v=None, pf=None, valid=reason is None,
                fault_reason=reason,
            ))
        db.flush()
        db.add(Alert(
            machine_id="M03", kind="idle",
            message="M03 has remained idle for at least 15 minutes",
            created_at=parse_timestamp("2026-11-10T08:20:00+05:30"),
        ))
        db.add(Alert(
            machine_id="M05", kind="fault",
            message="M05 meter EM-05A reported sensor_fault",
            created_at=parse_timestamp("2026-11-10T09:45:00+05:30"),
        ))
    db.commit()
