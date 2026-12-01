# Unit-2 Power & Energy Monitor

A local-first monitor for the 12 CNC machines in cells C1–C3. FastAPI accepts gateway batches, PostgreSQL stores append-only raw readings and audit records, and a static HTML/CSS/JavaScript dashboard shows machine status, alerts, faults and tariff-based shift reports.

The runtime makes no cloud, hosted database, external MQTT, CDN, font, or AI calls. Containers need network access only when their base images and pinned Python packages are first built.

## Local development without Docker

The API defaults to a project-local SQLite database when DATABASE_URL is unset. This is a development/demo mode; Compose continues to use PostgreSQL and its named volume.

On Windows with Python 3.12:

    py -3.12 -m venv .venv
    .venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8080

Open **http://localhost:8080**. The dashboard refreshes every 15 seconds and shows a visible seeded-sample notice. Seeded assignment telemetry is demonstration data, not live factory readings; old timestamps are shown as stale/offline. The selected sample report defaults to the included November 10 interval. Use **Run report** after changing its dates. The **Gateway replay / manual ingest** section submits a JSON batch to the API.

For the PostgreSQL stack, start with docker compose up --build; the demo and test profiles are described below. If Docker is not installed, local SQLite is sufficient to view and interact with the demo dashboard.

Run tests locally with:

    python -m pytest -q

## Dashboard features

The responsive dashboard includes sidebar navigation; energy and cost totals; all 12 machine cards in cells C1–C3; RUNNING, IDLE, OFFLINE and FAULT labels; shift/cell/tariff charts and tables; top energy users and idle waste; recent alerts with RCA acknowledgement; fault history; report date controls; automatic refresh; and gateway batch ingest. Values come from the FastAPI API and the configured database.

## Verification in this workspace

The existing API test suite completed with 15 passed. The JavaScript syntax check passed. The browser preview loaded the dashboard from localhost, including the machine, alert, fault and report endpoints. Docker was unavailable in this environment, so Compose/PostgreSQL startup was not verified.
## Known limitations

The bundled telemetry is a fixed assignment sample, not a live plant feed. Machine activity is inferred from power thresholds and sample freshness. Report energy can be estimated from endpoint power when cumulative counters are missing or reset. Docker Compose/PostgreSQL availability depends on the host environment; this workspace was verified using local SQLite.
## Start

With Docker Compose installed:

    docker compose up --build

Open **http://localhost:8080**. PostgreSQL starts with a health check before the API; the API creates the schema and seeds the 12 machines, effective-dated meter assignments, five demo users, assignment sample telemetry, and its initial sample alerts.

Compose stores PostgreSQL data in the named pgdata volume. docker compose down keeps it; docker compose down -v removes it.

Set values in .env (start with .env.example) for the database password and alert/staleness thresholds. Port 8080 is the only published port; PostgreSQL is private to the Compose network.

## Demo and automated tests

    docker compose --profile demo up --build
    docker compose --profile test run --rm tests

The demo profile replays an idle interval, a fault, and a repeated packet ID, acknowledges an idle alert with a demo RCA note, then prints the Shift A report. It uses the same local PostgreSQL volume as the app. The test profile uses an isolated in-memory SQLite database.

The dashboard refreshes current machine, alert, and meter-fault data every 15 seconds. The report period is selected explicitly in the dashboard.

## Ingest gateway readings

POST /api/ingest accepts a JSON array. Every timestamp must be ISO-8601 with Z or an explicit offset. The API converts event times to UTC for storage while shifts and tariffs are calculated in IST.

    curl -X POST http://localhost:8080/api/ingest \
      -H 'Content-Type: application/json' \
      -d '[{"packet_id":"PKT-LOCAL-1","meter_id":"EM-01A","ts":"2026-11-10T06:00:00+05:30","kw":0.85,"kwh_total":123.45,"voltage_v":415,"pf":0.94}]'

The result reports accepted packets, duplicate IDs ignored, invalid readings preserved, and unknown-meter readings. A repeated packet ID is idempotent. For example, send the same JSON twice: the second response has accepted: 0 and duplicates_ignored: 1.

To verify a counter reset, send two increasing-time readings from one meter with kwh_total: 100 and then kwh_total: 0. The report will not subtract the counters; it will show the interval in energy_sources.estimated_after_reset using trapezoidal kW integration. A missing counter also uses estimated_power_integration. Normal monotonic counters are identified as meter energy. Pairing is only within the same meter and effective machine assignment.

Null, -999, other negative, non-finite, and above-rated kW values are retained as invalid raw readings, with a fault reason. They are excluded from energy intervals. 0.0 kW is valid and classifies as Off. An unknown meter is also retained and counted, but does not enter machine energy totals.

## Useful API routes

| Route | Purpose |
| --- | --- |
| GET /api/health | Container health check |
| GET /api/machines | Latest event-time status, power, meter, last-seen time and stale flag |
| GET /api/alerts | Open and acknowledged alerts with RCA and acknowledging user |
| GET /api/faults | Invalid raw samples, including unknown meters |
| GET /api/readings?limit=100 | Recent raw readings; add valid=false to filter faults |
| GET /api/meters | Effective-dated meter assignment history |
| GET /api/report?start=2026-11-10T06:00:00%2B05:30&end=2026-11-10T14:00:00%2B05:30 | Shift, cell, tariff, idle-waste, energy-source and cost totals |
| POST /api/alerts/{id}/acknowledge | Acknowledge once with a user, PIN and RCA note |
| POST /api/adjustments | Add an audited manual energy correction |

Demo credentials are Ramesh 1111, Anitha 2222, Meenakshi 3333, Kavitha 4444, and Prakash 5555. PINs are stored as salted PBKDF2 hashes and never appear in API responses. Acknowledgement requests record the user's name and note. Only maintenance and IT admin can add manual adjustments. The supplied users and four-digit PINs are for a local demonstration, not production authentication.

Example acknowledgement:

    {"user":"Ramesh","pin":"1111","note":"Operator left coolant pump on during tea break"}

Example adjustment:

    {
      "machine_id":"M05",
      "start_at":"2026-11-10T09:00:00+05:30",
      "end_at":"2026-11-10T10:00:00+05:30",
      "kwh_delta":2.5,
      "reason":"Meter was offline; checked against the maintenance log",
      "created_by":"Meenakshi",
      "pin":"3333"
    }

Adjustments are separate signed records with creator, reason and creation time; they do not edit raw telemetry. They are included in report totals and tagged as manual_adjustment.

## Calculation rules

- Each machine uses its own Off, Idle, Cutting and rated-power thresholds. A latest invalid reading is shown as OVERLOAD/FAULT; a valid 0.0 is OFF. A feed older than STALE_READING_MINUTES is flagged stale; machines with no reading are NO DATA.
- A sustained idle alert requires readings that remain in the machine's idle band for at least 15 minutes. By default, a gap over 10 minutes between samples breaks the sustained-idle run, so a long telemetry outage alone does not prove idling. Tune IDLE_ALERT_MINUTES and IDLE_MAX_SAMPLE_GAP_MINUTES to the gateway cadence.
- Above-rated readings are preserved as faults. An overload alert requires at least two consecutive above-rated samples spanning 10 seconds. One short surge therefore does not create an alert. Tune OVERLOAD_DEBOUNCE_READINGS and OVERLOAD_DEBOUNCE_SECONDS.
- Sensor faults create one active fault alert per machine. Repeated matching alerts are suppressed until the active alert is acknowledged.
- Readings remain raw and are sorted by event timestamp when reports are derived. A fault reading breaks the interval so the report does not interpolate through a known bad sample. For a monotonic kwh_total, energy is the counter difference. A reset, absent counter, or unusable counter falls back to trapezoidal integration of endpoint kW and is identified as estimated.
- M05's EM-05A assignment ends at 10:00 IST on 2026-11-10 and EM-05B starts at that instant. Assignments are half-open [valid_from, valid_to). Calculations never bridge across meter identities.
- Reports use half-open time ranges [start, end). Energy in an interval crossing a shift or tariff boundary is divided by elapsed seconds, assuming average power was constant across the interval. Shift C (22:00–06:00) is assigned to the date on which the shift began. Tariffs are Normal ₹8/kWh (06:00–18:00), Peak ₹10.50/kWh (18:00–22:00), and Off-peak ₹6/kWh (22:00–06:00).
- Idle waste is counted only for an interval whose two valid endpoints both classify as Idle. Its cost uses the same tariff slices as total energy.

## Verification limits and next steps

The sample feed does not include cumulative counters, so its report uses the documented power-integration estimate. No gateway breaker-trip bit is supplied; a zero-power sample is shown as Off, and the app does not claim it can distinguish a planned shutdown from a trip. The sample's voltage fields are truncated, so seeded voltage and power factor values remain null.

Raw readings are immutable through the application routes, but the database does not install write-blocking triggers against a database administrator. The PIN workflow is a demo authorization check, not a session system; a production deployment needs a managed identity/session policy, rate limiting, and audit retention. create_all initializes a clean database automatically; schema evolution for an already deployed plant would use versioned migrations.

## Demo video

No recording is included. To complete the assignment hand-in, run the demo profile, record the browser dashboard and terminal output through ingest, alert acknowledgement and report generation, then add the video link here.
"# Power_Energy_Project" 
