## What works

- Local Docker Compose stack with PostgreSQL named-volume persistence, health checks, automatic clean-database initialization and seeded plant/sample data.
- 12 machine profiles, five demo users, and effective-dated meter assignments including the M05 swap.
- Batch HTTP ingestion with event-time UTC normalization, packet-ID deduplication, out-of-order preservation, unknown-meter recording and visible invalid-reading history.
- Machine-specific Off/Idle/Cutting/Overload-Fault status, last event time, stale/no-data flags and 15-second dashboard refresh.
- Counter-based energy where possible; nonnegative trapezoidal estimates after resets or missing counters, with source shown in reports.
- Idle, debounced overload and sensor-fault alerts; duplicate active-alert suppression; one-time RCA acknowledgement recording the user.
- Shift/cell/tariff energy and INR cost, idle waste and cost, top three idle-waste machines, and separate signed manual corrections.
- Responsive static dashboard using live API responses, plus API-level tests and demo/test Compose profiles.

## What partly works

- Machine activity is inferred from kW thresholds. No spindle, coolant, cycle or breaker signal is supplied.
- The 10-minute maximum idle-sample gap, 2-sample/10-second overload debounce and 15-minute stale threshold are defaults that need calibration to actual gateway cadence and alarm policy.
- Counter reset intervals are estimates from endpoint kW, not a recovered meter counter delta. Sample telemetry contains no cumulative counters.
- Shift/tariff crossing intervals assume constant average power and distribute interval energy by elapsed seconds.
- Raw readings are append-only through this API, but a database administrator can still update them directly. The demo PIN check is not production authentication.
- SQLAlchemy create_all initializes an empty database; there is no versioned migration framework for upgrading an already deployed schema.

## What I did not do

- No cloud, hosted database, external MQTT, internet API, CDN or runtime font service.
- No real gateway connection, physical machine control, breaker-trip inference, SMS/email notification, calibration/CT-ratio correction or industrial safety certification.
- No production session/authentication flow, slow PIN/password KDF, rate limiting or immutable database trigger.
- No video recording. The repository owner must run the demo, record it and add the link to README.
- No Git commit or private repository share was created because the supplied workspace has no .git directory and no repository ID was provided. The submission ZIP is prepared separately.

## Decision records

### D1 — Keep the supplied local stack

- **Decision:** FastAPI, SQLAlchemy, PostgreSQL, and the existing static HTML/CSS/JavaScript dashboard.
- **Alternatives:** React build chain, a different backend, hosted database.
- **Why:** Preserve the starter architecture, keep the image/dependency footprint small, and run the app entirely on the local Compose network.
- **Revisit if:** UI complexity or plant-wide scale warrants a separate frontend build or service split.

### D2 — Preserve every unique raw packet and represent faults

- **Decision:** Store invalid sensor values and unknown meter packets with valid=false and a reason. Deduplicate only by the packet ID unique constraint. Do not expose mutation routes for raw readings.
- **Alternatives:** Drop bad data, coerce it to zero, deduplicate by timestamp/value, or edit readings during correction.
- **Why:** Zero is valid; maintenance needs the original evidence; timestamp/value dedupe can discard legitimate repeated samples.
- **Revisit if:** Gateways reuse IDs, retention rules require archival, or database-level immutability is required.

### D3 — Derive energy from event-time intervals per meter

- **Decision:** Sort raw readings by event timestamp and compute each interval only between adjacent valid readings for the same meter and effective machine assignment. Use a nondecreasing kwh_total delta when available. Use trapezoidal endpoint kW integration when the counter is absent or unusable, and label the estimate; a reset never creates negative energy.
- **Alternatives:** Subtract report-period min/max, clamp negative deltas to zero, drop reset intervals, persist a mutable derived total.
- **Why:** Handles late packets and resets without rewriting raw records or mixing counters from different meters. Recomputing keeps the derived view easy to explain and correct when a late packet arrives.
- **Revisit if:** Data volume needs materialized intervals, gateways provide explicit reset events, or counter rollover/calibration semantics are documented.

### D4 — Effective-dated meter assignments

- **Decision:** Map a meter to a machine for a half-open validity interval and keep old assignments. M05 uses EM-05A until 10:00 IST and EM-05B from then onward.
- **Alternatives:** Store only the machine's current meter or attach readings directly to a mutable machine/meter field.
- **Why:** Historical M05 readings remain attributable and no counter calculation crosses a meter swap.
- **Revisit if:** A meter is shared between machines, commissioning periods overlap, or CT-ratio history must transform readings.

### D5 — Treat machine status as a sampled estimate

- **Decision:** Use each machine's supplied kW bands, show the latest event-time sample, and separately show stale/no-data state. An invalid latest sample is OVERLOAD/FAULT; a valid zero is OFF.
- **Alternatives:** Infer state from current time or latest arrival order, or claim actual cutting without a PLC signal.
- **Why:** Event time supports buffered packets; explicit freshness prevents old samples looking live; the supplied profile is the only consistent activity signal.
- **Revisit if:** PLC spindle/cycle signals or a reliable meter heartbeat become available.

### D6 — Debounce alerts and avoid guessing a trip

- **Decision:** Require an idle run of at least 15 minutes with no sample gap above 10 minutes; require two above-rated readings spanning 10 seconds for overload; alert on known sensor faults; suppress a duplicate while the same alert is active. Do not infer breaker trips from zero kW.
- **Alternatives:** Alert on each packet, alert after a single spike, or infer trips from any power drop.
- **Why:** Avoid noisy inrush alerts and false idle/ trip claims during missing data. Thresholds are configurable because the actual cadence is unspecified.
- **Revisit if:** Gateway cadence, breaker flags, PLC state or operator escalation policy is clarified.

### D7 — Split report intervals proportionally at local boundaries

- **Decision:** Treat report windows as half-open; split interval energy at IST shift and tariff boundaries by elapsed seconds, then price the slices at their tariff.
- **Alternatives:** Assign the full interval to its start or end bucket; discard boundary-crossing intervals.
- **Why:** Avoids charging an interval crossing 18:00 wholly at peak or normal rate and attributes overnight Shift C to its start date.
- **Revisit if:** Meter data supplies interval-level energy or finer samples that directly align with tariff boundaries.

### D8 — Keep corrections separate and auditable

- **Decision:** Store signed manual kWh adjustments with machine, time range, reason, creator and creation time; include them in report totals as manual_adjustment source.
- **Alternatives:** Edit a raw reading or silently overwrite a report total.
- **Why:** Maintains traceability from raw evidence to corrected report values. Only maintenance and IT admin can submit adjustments.
- **Revisit if:** Corrections need approval, attachment evidence, reversal links or dual control.

### D9 — Use demo PIN checks only for write actions

- **Decision:** Seed the five supplied users with per-user salted PBKDF2 PIN hashes; require a matching name/PIN for acknowledgement and adjustments, never return PIN material, and restrict adjustments by role.
- **Alternatives:** No write attribution, plaintext PINs, or a full production identity provider.
- **Why:** Enables a local walkthrough without external identity services; the assignment's known demo PINs are salted and slower to guess offline than fast unsalted hashes.
- **Revisit if:** The monitor is deployed beyond a disposable local demo; add sessions, rate limits, secret rotation and stronger audit policy first.

### D10 — Initialize with create_all and seed

- **Decision:** On API startup, create missing tables and idempotently seed a clean database, including a deterministic subset of the provided sample feed.
- **Alternatives:** Require a separate migration command, package a prefilled database, or seed only the demo profile.
- **Why:** Satisfies a one-command clean Docker start and gives the dashboard immediately inspectable sample data.
- **Revisit if:** Schema upgrades or multiple app replicas require ordered, versioned migrations.

### D11 — Keep the existing static dashboard and disclose sample telemetry

- **Decision:** Use the existing HTML/CSS/JavaScript frontend with FastAPI data, add responsive sidebar navigation, chart/table views and visible seeded-sample labeling. Keep SQLite as the unset-DATABASE_URL local development default and PostgreSQL as the Compose configuration.
- **Alternatives:** Replace the frontend stack or silently substitute hard-coded browser data when the API is down.
- **Why:** The dashboard stays demonstrable on a host without Docker while showing where its values came from. Fresh load excludes stale readings; historical report totals remain available for the seeded period.
- **Revisit if:** Live gateway telemetry or a separately hosted production frontend is deployed.