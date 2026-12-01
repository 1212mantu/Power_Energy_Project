import platform
import sys
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import (
    AckIn, AdjustmentIn, ReadingIn, acknowledge, adjustment, alerts, app,
    faults, ingest, machines, meter_assignments, readings, report,
)
from app.models import Alert, Reading
from app.seed import seed


class DirectResponse:
    def __init__(self, data, status_code=200):
        self.data = data
        self.status_code = status_code
        self.text = str(data)

    def json(self):
        return self.data


class DirectRouteClient:
    """Windows Python 3.14 fallback: its asyncio socketpair can hang TestClient."""

    def __init__(self, db):
        self.db = db

    def get(self, path, params=None):
        parsed = urlsplit(path)
        query = parse_qs(parsed.query)
        for key, value in (params or {}).items():
            query[key] = [value]
        try:
            if parsed.path == "/api/machines":
                data = machines(self.db)
            elif parsed.path == "/api/alerts":
                data = alerts(self.db)
            elif parsed.path == "/api/faults":
                data = faults(int(query.get("limit", [100])[0]), self.db)
            elif parsed.path == "/api/readings":
                valid_value = query.get("valid", [None])[0]
                valid_filter = None if valid_value is None else str(valid_value).lower() == "true"
                data = readings(int(query.get("limit", [100])[0]), valid_filter, self.db)
            elif parsed.path == "/api/meters":
                data = meter_assignments(self.db)
            elif parsed.path == "/api/report":
                data = report(query["start"][0], query["end"][0], self.db)
            else:
                return DirectResponse({"detail": "Not found"}, 404)
            return DirectResponse(data)
        except HTTPException as exc:
            return DirectResponse({"detail": exc.detail}, exc.status_code)

    def post(self, path, json):
        try:
            if path == "/api/ingest":
                body = [ReadingIn.model_validate(row) for row in json]
                data = ingest(body, self.db)
            elif path.startswith("/api/alerts/") and path.endswith("/acknowledge"):
                alert_id = int(path.split("/")[-2])
                data = acknowledge(alert_id, AckIn.model_validate(json), self.db)
            elif path == "/api/adjustments":
                data = adjustment(AdjustmentIn.model_validate(json), self.db)
            else:
                return DirectResponse({"detail": "Not found"}, 404)
            return DirectResponse(data)
        except HTTPException as exc:
            return DirectResponse({"detail": exc.detail}, exc.status_code)
        except (ValidationError, ValueError) as exc:
            return DirectResponse({"detail": str(exc)}, 422)


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    db = testing_session()
    try:
        seed(db)
        # Tests use the seeded plant configuration, without sample telemetry side effects.
        db.query(Alert).delete()
        db.query(Reading).delete()
        db.commit()

        if platform.system() == "Windows" and sys.version_info >= (3, 14):
            client = DirectRouteClient(db)
            yield client
        else:
            def override_get_db():
                session = testing_session()
                try:
                    yield session
                finally:
                    session.close()

            app.dependency_overrides[get_db] = override_get_db
            yield TestClient(app)
            app.dependency_overrides.clear()
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
