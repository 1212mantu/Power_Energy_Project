"""Run a local replay that demonstrates dedupe, faults, idle alert and RCA."""

import json

from sqlalchemy import select

from .database import Base, SessionLocal, engine
from .main import AckIn, _report, acknowledge, ingest
from .logic import parse_timestamp
from .models import Alert
from .seed import seed
from .main import ReadingIn


def main():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed(db)
        payload = [
            ReadingIn(packet_id="DEMO-001", meter_id="EM-03A", ts="2026-11-10T08:00:00+05:30", kw=0.65),
            ReadingIn(packet_id="DEMO-002", meter_id="EM-03A", ts="2026-11-10T08:20:00+05:30", kw=0.64),
            ReadingIn(packet_id="DEMO-003", meter_id="EM-05A", ts="2026-11-10T09:45:00+05:30", kw=-999),
            ReadingIn(packet_id="DEMO-004", meter_id="EM-01A", ts="2026-11-10T06:10:00+05:30", kw=6.2),
            ReadingIn(packet_id="DEMO-004", meter_id="EM-01A", ts="2026-11-10T06:10:00+05:30", kw=6.2),
        ]
        print("Demo ingest:", ingest(payload, db))
        idle = db.execute(select(Alert).where(
            Alert.machine_id == "M03", Alert.kind == "idle", Alert.acknowledged.is_(False),
        ).order_by(Alert.created_at.desc()).limit(1)).scalar_one_or_none()
        if idle:
            print("Demo acknowledgement:", acknowledge(
                idle.id,
                AckIn(user="Ramesh", pin="1111", note="Demo RCA: coolant pump left on during break"),
                db,
            ))
        start = parse_timestamp("2026-11-10T06:00:00+05:30")
        end = parse_timestamp("2026-11-10T14:00:00+05:30")
        print("Shift A report:")
        print(json.dumps(_report(db, start, end), indent=2))
        print("Dashboard: http://localhost:8080")


if __name__ == "__main__":
    main()
