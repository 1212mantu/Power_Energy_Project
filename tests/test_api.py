from app.logic import parse_timestamp


def packet(packet_id, meter, ts, kw, counter=None):
    return {"packet_id": packet_id, "meter_id": meter, "ts": ts, "kw": kw, "kwh_total": counter}


def report(client, start, end):
    response = client.get("/api/report", params={"start": start, "end": end})
    assert response.status_code == 200, response.text
    return response.json()


def test_duplicate_out_of_order_and_valid_zero_power(client):
    payload = [
        packet("new", "EM-01A", "2026-11-10T06:10:00+05:30", 1.5, 12),
        packet("old", "EM-01A", "2026-11-10T06:00:00+05:30", 0.0, 10),
        packet("middle", "EM-01A", "2026-11-10T06:05:00+05:30", 1.0, 11),
        packet("middle", "EM-01A", "2026-11-10T06:05:00+05:30", 1.0, 11),
    ]
    result = client.post("/api/ingest", json=payload).json()
    assert result == {"accepted": 3, "duplicates_ignored": 1, "faults_recorded": 0, "unknown_meter_readings": 0}
    readings = client.get("/api/readings?limit=20").json()
    zero = next(row for row in readings if row["packet_id"] == "old")
    assert zero["kw"] == 0.0 and zero["valid"] is True
    calculated = report(client, "2026-11-10T06:00:00+05:30", "2026-11-10T06:15:00+05:30")
    assert calculated["total_kwh"] == 2.0
    assert calculated["energy_sources"]["meter"]["kwh"] == 2.0
    assert calculated["top3_idle_waste"][0]["idle_waste_kwh"] == 1.0


def test_faults_are_preserved_unknown_meter_and_zero_is_valid(client):
    payload = [
        packet("null", "EM-01A", "2026-11-10T07:00:00Z", None),
        packet("sensor", "EM-01A", "2026-11-10T07:01:00Z", -999),
        packet("negative", "EM-01A", "2026-11-10T07:02:00Z", -0.1),
        packet("excessive", "EM-01A", "2026-11-10T07:03:00Z", 15.1),
        packet("unknown", "NO-SUCH-METER", "2026-11-10T07:04:00Z", 0.0),
        packet("zero", "EM-02A", "2026-11-10T07:05:00Z", 0.0),
    ]
    result = client.post("/api/ingest", json=payload).json()
    assert result["accepted"] == 6
    assert result["faults_recorded"] == 5
    assert result["unknown_meter_readings"] == 1
    faults = client.get("/api/faults").json()
    assert {row["fault_reason"] for row in faults} == {
        "null_kw", "sensor_fault", "negative_kw", "above_rated_max", "unknown_meter"
    }
    machine = next(row for row in client.get("/api/machines").json() if row["id"] == "M02")
    assert machine["status"] == "OFF"


def test_counter_reset_uses_nonnegative_trapezoidal_estimate(client):
    client.post("/api/ingest", json=[
        packet("before-reset", "EM-02A", "2026-11-10T07:00:00Z", 2.0, 100),
        packet("after-reset", "EM-02A", "2026-11-10T07:10:00Z", 2.0, 0),
    ])
    result = report(client, "2026-11-10T07:00:00Z", "2026-11-10T08:00:00Z")
    assert result["meter_reset_intervals"] == 1
    assert result["energy_sources"]["estimated_after_reset"]["kwh"] == 0.333333
    assert result["total_kwh"] == 0.333333
    assert result["total_kwh"] >= 0


def test_meter_replacement_keeps_history_and_never_bridges_counters(client):
    client.post("/api/ingest", json=[
        packet("a-before", "EM-05A", "2026-11-10T09:40:00+05:30", 9.0, 1),
        packet("a-after", "EM-05A", "2026-11-10T09:50:00+05:30", 9.0, 2),
        packet("b-before", "EM-05B", "2026-11-10T10:05:00+05:30", 9.0, 40),
        packet("b-after", "EM-05B", "2026-11-10T10:15:00+05:30", 9.0, 41),
    ])
    result = report(client, "2026-11-10T09:00:00+05:30", "2026-11-10T11:00:00+05:30")
    assert result["total_kwh"] == 2.0
    machines = {row["id"]: row for row in client.get("/api/machines").json()}
    assert machines["M05"]["meter_id"] == "EM-05B"
    rejected = client.post("/api/ingest", json=[
        packet("retired-meter", "EM-05A", "2026-11-10T10:05:00+05:30", 9.0, 3),
    ]).json()
    assert rejected["unknown_meter_readings"] == 1


def test_idle_alert_is_deduplicated_and_acknowledgement_saves_rca(client):
    client.post("/api/ingest", json=[
        packet("idle-1", "EM-03A", "2026-11-10T08:00:00+05:30", 0.6),
        packet("idle-2", "EM-03A", "2026-11-10T08:10:00+05:30", 0.7),
        packet("idle-3", "EM-03A", "2026-11-10T08:20:00+05:30", 0.8),
    ])
    alerts = client.get("/api/alerts").json()
    idle = [alert for alert in alerts if alert["kind"] == "idle"]
    assert len(idle) == 1
    ack = client.post(f"/api/alerts/{idle[0]['id']}/acknowledge", json={
        "user": "Ramesh", "pin": "1111", "note": "Coolant pump left on during tea break",
    })
    assert ack.status_code == 200
    saved = client.get("/api/alerts").json()[0]
    assert saved["acknowledged"] is True
    assert saved["acknowledged_by"] == "Ramesh"
    assert saved["rca_note"] == "Coolant pump left on during tea break"
    assert client.post(f"/api/alerts/{idle[0]['id']}/acknowledge", json={
        "user": "Ramesh", "pin": "1111", "note": "second note",
    }).status_code == 409
    client.post("/api/ingest", json=[
        packet("idle-4", "EM-03A", "2026-11-10T08:30:00+05:30", 0.8),
        packet("cutting", "EM-03A", "2026-11-10T08:40:00+05:30", 4.0),
        packet("idle-5", "EM-03A", "2026-11-10T09:00:00+05:30", 0.8),
        packet("idle-6", "EM-03A", "2026-11-10T09:10:00+05:30", 0.8),
        packet("idle-7", "EM-03A", "2026-11-10T09:20:00+05:30", 0.8),
    ])
    idle_events = [alert for alert in client.get("/api/alerts").json() if alert["kind"] == "idle"]
    assert len(idle_events) == 2
    assert sum(alert["acknowledged"] for alert in idle_events) == 1


def test_long_telemetry_gap_does_not_prove_sustained_idle(client):
    client.post("/api/ingest", json=[
        packet("idle-gap-1", "EM-03A", "2026-11-10T08:00:00+05:30", 0.6),
        packet("idle-gap-2", "EM-03A", "2026-11-10T08:20:00+05:30", 0.7),
    ])
    assert not [alert for alert in client.get("/api/alerts").json() if alert["kind"] == "idle"]


def test_machine_api_reports_stale_and_no_data(client):
    client.post("/api/ingest", json=[
        packet("old-reading", "EM-01A", "2026-11-10T08:00:00+05:30", 0.6),
    ])
    machines = {row["id"]: row for row in client.get("/api/machines").json()}
    assert machines["M01"]["stale"] is True
    assert machines["M01"]["last_seen"] is not None
    assert machines["M12"]["status"] == "NO DATA"
    assert machines["M12"]["stale"] is True


def test_overload_needs_debounce_but_sensor_fault_alerts_immediately(client):
    client.post("/api/ingest", json=[packet("surge", "EM-01A", "2026-11-10T06:00:00Z", 17.0)])
    assert not [a for a in client.get("/api/alerts").json() if a["kind"] == "overload"]
    client.post("/api/ingest", json=[packet("surge-2", "EM-01A", "2026-11-10T06:01:00Z", 16.0)])
    alerts = client.get("/api/alerts").json()
    assert len([a for a in alerts if a["kind"] == "overload"]) == 1
    client.post("/api/ingest", json=[packet("fault", "EM-03A", "2026-11-10T07:00:00Z", -999)])
    alerts = client.get("/api/alerts").json()
    assert len([a for a in alerts if a["kind"] == "fault"]) == 1


def test_shift_and_tariff_boundaries_are_split_proportionally(client):
    client.post("/api/ingest", json=[
        packet("shift-before", "EM-09A", "2026-11-10T13:55:00+05:30", 8.0, 10),
        packet("shift-after", "EM-09A", "2026-11-10T14:05:00+05:30", 8.0, 12),
        packet("tariff-before", "EM-09A", "2026-11-10T17:55:00+05:30", 8.0, 12),
        packet("tariff-after", "EM-09A", "2026-11-10T18:05:00+05:30", 8.0, 13),
    ])
    result = report(client, "2026-11-10T13:00:00+05:30", "2026-11-10T19:00:00+05:30")
    shift_rows = {(row["shift"], row["kwh"]) for row in result["rows"]}
    assert ("A", 1.0) in shift_rows and ("B", 2.0) in shift_rows
    assert result["tariff_totals"]["normal"]["kwh"] == 2.5
    assert result["tariff_totals"]["peak"]["kwh"] == 0.5
    assert result["total_cost"] == 25.25


def test_manual_adjustment_is_role_checked_audited_and_separate(client):
    client.post("/api/ingest", json=[packet("raw", "EM-01A", "2026-11-10T06:00:00Z", 1.0)])
    adjustment = {
        "machine_id": "M01", "start_at": "2026-11-10T06:00:00Z", "end_at": "2026-11-10T07:00:00Z",
        "kwh_delta": 1.25, "reason": "Counter unavailable; checked against service log",
    }
    denied = client.post("/api/adjustments", json={**adjustment, "created_by": "Ramesh", "pin": "1111"})
    assert denied.status_code == 403
    saved = client.post("/api/adjustments", json={**adjustment, "created_by": "Meenakshi", "pin": "3333"})
    assert saved.status_code == 200
    result = report(client, "2026-11-10T06:00:00Z", "2026-11-10T07:00:00Z")
    assert result["total_kwh"] == 1.25
    assert result["energy_sources"]["manual_adjustment"]["kwh"] == 1.25
    raw = client.get("/api/readings").json()
    assert len(raw) == 1 and raw[0]["packet_id"] == "raw"


def test_timezone_parser_accepts_utc_and_ist():
    utc = parse_timestamp("2026-11-10T08:25:00Z")
    ist = parse_timestamp("2026-11-10T13:55:00+05:30")
    assert utc == ist
