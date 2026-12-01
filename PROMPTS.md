# PROMPTS.md

IMPORTANT: The assignment requires every raw prompt sent to AI tools to be logged in order, unedited, including failed and abandoned prompts. Add the exact prompts from your actual development session below. This file is a starter reminder, not a claim that it contains your complete prompt history.

## Prompt log

## Prompt 1 — User development request (2026-12-01)

# TASK: COMPLETE THE POWER & ENERGY MONITOR PROJECT

Act as a senior software engineer. I have attached `power-energy-monitor.zip`, which contains the starter project for my 3-hour Power & Energy Monitor engineering assignment.

I want you to COMPLETE THE ACTUAL PROJECT, not just explain how to build it.

## 1. First inspect the ZIP

Extract and inspect every relevant project file.

Existing technology:
- Python 3.12
- FastAPI
- SQLAlchemy
- PostgreSQL
- HTML, CSS and JavaScript
- Docker Compose
- Pytest

The existing project already contains backend code, frontend files, database models, seed data, demo scripts and documentation.

Preserve the existing architecture. Do not migrate to Java, React, Node.js or another framework.

## 2. Your working approach

- Use the available file and coding tools to edit the actual project.
- Do not just print code snippets in chat.
- Do not regenerate files unnecessarily.
- Inspect existing implementations before modifying them.
- Prioritize fixing bugs and completing missing functionality.
- Keep dependencies minimal.
- Do not use cloud services, external APIs, hosted databases or external AI services in the application.
- Do not spend excessive tokens explaining basic implementation details.
- Continue until implementation and verification are complete.
- Do not stop after producing a plan.

## 3. Required functionality

Complete the following:

A. Machine monitoring:
- 12 machines across C1, C2 and C3.
- OFF, IDLE, CUTTING and OVERLOAD/FAULT status.
- Machine-specific power thresholds.
- Last reading timestamp.
- Stale/no-data detection.
- Dashboard refresh every 15 seconds.

B. Telemetry:
- POST /api/ingest.
- JSON batch ingestion.
- Packet ID deduplication.
- Out-of-order timestamp handling.
- UTC and IST timestamp support.
- Invalid sensor reading preservation.
- Null, -999, negative and excessive power detection.
- Valid 0.0 kW must remain valid.
- Unknown meter handling.

C. Energy:
- Cumulative kWh difference when valid.
- Meter reset detection.
- Never produce negative energy from resets.
- Trapezoidal power integration as a documented fallback.
- Distinguish estimated and meter-derived energy.
- Prevent cross-meter calculations.
- Preserve M05's EM-05A to EM-05B replacement history.

D. Alerts:
- Idle alert after 15 minutes of sustained idle.
- Overload debounce.
- Fault alerts.
- Duplicate active-alert prevention.
- Acknowledgement with RCA note.
- Record who acknowledged the alert.

E. Reports:
- Total kWh.
- Electricity cost in INR.
- Cell-wise and shift-wise consumption.
- Idle waste and idle cost.
- Top three idle-waste machines.
- Tariff-wise calculations.

IST tariffs:
- Normal 06:00–18:00: ₹8/kWh.
- Peak 18:00–22:00: ₹10.50/kWh.
- Off-peak 22:00–06:00: ₹6/kWh.

Shifts:
- A: 06:00–14:00.
- B: 14:00–22:00.
- C: 22:00–06:00 next day, attributed to its starting date.

Split intervals crossing tariff or shift boundaries proportionally.

F. Data integrity:
- Raw telemetry must remain separate from energy calculations.
- Raw readings must not be overwritten by manual adjustments.
- Store adjustment value, reason, creator and timestamp.
- Maintenance and IT admin can make adjustments.
- Preserve meter assignment history.

G. Users:
- Ramesh – 1111 – supervisor.
- Anitha – 2222 – supervisor.
- Meenakshi – 3333 – maintenance.
- Kavitha – 4444 – manager.
- Prakash – 5555 – it_admin.

Use demo authentication safely. Never expose PINs in API responses.

## 4. Frontend

Improve the existing dashboard without replacing its framework.

Create a professional industrial dashboard with:
- KPI cards.
- Machine status grouped by cells.
- Energy and cost summaries.
- Shift reports.
- Idle waste ranking.
- Alerts and RCA acknowledgement.
- Meter fault history.

Use actual API data, not fabricated frontend statistics.

Keep it responsive and visually polished, but prioritize functionality.

## 5. Docker

These commands must work:

`docker compose up --build`

`docker compose --profile demo up --build`

`docker compose --profile test run --rm tests`

Requirements:
- PostgreSQL persistent named volume.
- Health checks.
- Automatic schema initialization and seed.
- Main dashboard at localhost:8080.
- Environment configuration.
- No runtime internet dependency.

## 6. Documentation

Update:
- README.md
- ASSUMPTIONS.md
- DECISIONS.md
- PROMPTS.md

Preserve existing documentation and append or revise where necessary.

DECISIONS.md must begin with:
- What works.
- What partly works.
- What I did not do.

Include decision, alternatives, reasoning and revisit conditions for significant decisions.

PROMPTS.md must preserve existing entries and include this exact prompt as a new chronological entry. Do not fabricate prompts.

Do not claim a demo video exists. Leave instructions for me to record one.

## 7. Testing

Run existing tests and add important tests for:
- Duplicate packets.
- Out-of-order readings.
- Fault readings.
- Zero power.
- Counter reset.
- Energy calculation.
- Meter replacement.
- Idle alerts.
- Shift C.
- Tariff boundaries.
- RCA acknowledgement.
- Manual adjustments.

Fix failures rather than hiding them.

## 8. Important implementation priorities

If time or complexity becomes a problem, prioritize:

1. Application starts through Docker.
2. Telemetry ingestion works.
3. Duplicate and fault handling works.
4. Energy calculations and resets work.
5. Machine status works.
6. Idle alerts and RCA work.
7. Shift/tariff reports work.
8. Dashboard works with actual data.
9. Documentation and tests.

Do not implement misleading features just to satisfy a checklist.

## 9. Final execution

After editing:

- Inspect the final project structure.
- Run automated tests.
- Build and run Docker Compose if the environment supports Docker.
- Verify the APIs and frontend.
- Fix any errors you can reproduce.
- Report actual test results.
- List incomplete requirements honestly.

Preserve the original project and prepare the completed project as a ZIP file for submission.

I have only three hours for this assignment. Work efficiently, avoid unnecessary code generation, and make the best reliable implementation possible.

**Do the actual development work. Do not respond with another tutorial or a theoretical implementation plan.**---

## User prompt — dashboard-first continuation

Continue working on my existing **Power & Energy Monitor for Unit-2 CNC Machine Shop** project.

## MOST IMPORTANT FINAL GOAL

**At the end of this task, I must be able to SEE and USE the working website in a browser.**

A fully completed backend is less important than having a running, attractive, functional website that I can demonstrate.

Do not spend all the available time completing backend edge cases and leave me without a visible website.

Even if some assignment requirements remain incomplete, the website MUST be running at the end.

## Priority order

### Priority 1 — Get the website running

Immediately inspect the existing project and launch the application.

- Open the website at `http://localhost:8080`.
- Make sure the dashboard actually renders.
- Fix blank pages, JavaScript errors, missing CSS, API connection failures and startup errors.
- Use the existing frontend wherever possible.
- Do not rebuild the entire application unnecessarily.
- Keep the website running after implementation.
- Open the website in the available browser preview so I can see it.

### Priority 2 — Make the dashboard look professional

Create a professional industrial energy-monitoring dashboard with:

1. Sidebar navigation.
2. Dashboard overview.
3. Total energy consumption (kWh).
4. Total electricity cost (₹).
5. 12 CNC machine status cards.
6. Machine statuses: RUNNING, IDLE, OFFLINE and FAULT.
7. Cell-wise energy consumption (C1, C2 and C3).
8. Energy consumption charts.
9. Recent alerts and notifications.
10. Top three energy-consuming machines.
11. Shift-wise energy report.
12. Tariff information.
13. Responsive desktop and mobile layout.

Use a clean industrial dashboard design. Use appropriate charts, clear typography, readable cards and consistent spacing.

### Priority 3 — Make the website display data

Connect the dashboard to the existing FastAPI endpoints.

Display real database data wherever available.

If the database or Docker is unavailable:

- Try running the application locally.
- Use an existing SQLite development/demo option if available.
- Otherwise implement a clearly labelled demo-data fallback for the dashboard.
- Make all 12 machines visible with realistic sample values and statuses.
- Make sure the website does not appear empty just because the database is unavailable.
- Do not present demo data as real factory telemetry.

The fallback must not silently replace or damage the normal PostgreSQL production configuration.

### Priority 4 — Make the main interactions work

At minimum, ensure:

- Dashboard navigation works.
- Machine cards display details.
- Alerts are visible.
- The user can acknowledge alerts if the API supports it.
- Reports can be viewed.
- Dashboard data refreshes.
- No broken buttons or non-working navigation links.

### Priority 5 — Complete critical backend requirements

After the website is running, work on the remaining assignment requirements in this order:

- Telemetry ingestion.
- Duplicate packet handling.
- Fault reading handling.
- Meter replacement history.
- Counter reset and estimated energy.
- Idle alerts and acknowledgement with RCA.
- Shift and tariff calculations.
- Manual adjustment audit trail.
- PostgreSQL persistence.
- Docker Compose and test profile.

Do as much as possible, but do not sacrifice the working website to complete every advanced requirement.

### Testing

Run the existing test suite and fix important failures.

Try:
```
docker compose up --build
```

If Docker is unavailable, try an appropriate local development startup method.

Do not claim that Docker, PostgreSQL, HTTP APIs or browser rendering passed unless you actually verified them.

### Documentation

Update README.md with:

- How to start the website.
- Dashboard URL.
- Docker startup instructions.
- Demo mode instructions.
- Test instructions.
- Implemented features.
- Remaining limitations.

Update ASSUMPTIONS.md, DECISIONS.md and PROMPTS.md where necessary. Preserve existing prompt history and append this prompt verbatim.

### Final deliverables

1. Working website opened in the browser.
2. Website accessible at `http://localhost:8080`, where possible.
3. Complete project source code.
4. Updated README and other documentation.
5. Updated test results.
6. Final `Power_Energy_Monitor_Submission.zip`.

### Final instruction — DO NOT SKIP THIS

Before finishing:

- Start the application.
- Open the actual website.
- Check that the dashboard is visible.
- Fix any visual or startup problems you can reproduce.
- Leave the application running.
- Show me the final website in the browser preview.

If some advanced features are unfinished, leave them documented and focus on making the website demonstrable.

**Success means I can see a professional-looking, working energy-monitoring dashboard at the end. A partially complete but visible and usable website is better than a backend-complete project with no working website.**