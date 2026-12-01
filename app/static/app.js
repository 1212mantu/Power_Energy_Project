"use strict";
const IST = "Asia/Kolkata";
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const number = (value, digits = 2) => Number(value || 0).toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });

async function api(path, options = {}) {
  const response = await fetch(path, { headers: options.body ? { "Content-Type": "application/json" } : {}, ...options });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Request failed");
  return data;
}
function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}
function localTime(value) {
  if (!value) return "No reading yet";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Invalid timestamp";
  return new Intl.DateTimeFormat("en-IN", { timeZone: IST, dateStyle: "medium", timeStyle: "short" }).format(date) + " IST";
}
function machineState(machine) {
  if (["OVERLOAD/FAULT", "FAULT"].includes(machine.status)) return { label: "FAULT", css: "fault", icon: "!" };
  if (machine.stale || ["OFF", "NO DATA", "OFFLINE"].includes(machine.status)) return { label: "OFFLINE", css: "offline", icon: "○" };
  if (machine.status === "IDLE") return { label: "IDLE", css: "idle", icon: "Ⅱ" };
  return { label: "RUNNING", css: "running", icon: "↗" };
}
function setText(id, value) {
  const element = document.getElementById(id);
  if (element) element.textContent = value;
}

async function loadHealth() {
  const health = await api("/api/health");
  const mode = document.getElementById("data-mode");
  const notice = document.getElementById("data-notice");
  const footer = document.getElementById("footer-state");
  if (health.sample_telemetry_loaded) {
    mode.textContent = "SEEDED SAMPLE DATA";
    mode.className = "data-mode sample-mode";
    notice.hidden = false;
    notice.innerHTML = "<span class='notice-icon'>i</span><span><strong>Assignment sample telemetry</strong> This is seeded demonstration data, not live factory telemetry. Meter timestamps may be stale; current load counts only fresh readings.</span>";
    footer.textContent = (health.database || "local") + " · seeded sample";
  } else {
    mode.textContent = "DATABASE CONNECTED";
    mode.className = "data-mode";
    notice.hidden = true;
    footer.textContent = (health.database || "local") + " · API connected";
  }
}

async function loadMachines() {
  const machines = await api("/api/machines");
  const validStatuses = { RUNNING: 0, IDLE: 0, OFFLINE: 0, FAULT: 0 };
  let freshLoad = 0;
  let freshCount = 0;
  machines.forEach(machine => {
    const state = machineState(machine);
    validStatuses[state.label] += 1;
    if (!machine.stale && machine.kw != null && Number(machine.kw) >= 0 && state.label !== "FAULT") {
      freshLoad += Number(machine.kw);
      freshCount += 1;
    }
  });
  setText("machine-nav-count", machines.length);
  setText("load", freshCount ? number(freshLoad, 1) : "—");
  setText("cutting", validStatuses.RUNNING);
  setText("idle", validStatuses.IDLE);
  setText("offline", validStatuses.OFFLINE);
  setText("fault-count", validStatuses.FAULT);
  setText("freshness", freshCount ? freshCount + " fresh meter feed" + (freshCount === 1 ? "" : "s") : "No fresh meter readings available");
  setText("machine-summary", machines.length + " machines · " + validStatuses.RUNNING + " running · " + validStatuses.FAULT + " fault");
  const cells = [...new Set(machines.map(machine => machine.cell || "Unassigned"))].sort();
  document.getElementById("cells").innerHTML = cells.map(cell => {
    const group = machines.filter(machine => (machine.cell || "Unassigned") === cell);
    const faultCount = group.filter(machine => machineState(machine).label === "FAULT").length;
    const counts = { RUNNING: 0, IDLE: 0, OFFLINE: 0, FAULT: 0 };
    group.forEach(machine => counts[machineState(machine).label]++);
    return "<section class='cell-card'><div class='cell-head'><div><span class='cell-tag'>" + esc(cell) + "</span><strong>" + group.length + " machines</strong></div><span class='cell-alerts'>" + (faultCount ? faultCount + " fault" + (faultCount === 1 ? "" : "s") : "Cell status") + "</span></div><div class='cell-summary'>" +
      "<span><i class='dot dot-green'></i>" + counts.RUNNING + " run</span><span><i class='dot dot-amber'></i>" + counts.IDLE + " idle</span><span><i class='dot dot-slate'></i>" + counts.OFFLINE + " offline</span><span><i class='dot dot-red'></i>" + counts.FAULT + " fault</span></div><div class='machine-list'>" +
      group.map(machine => {
        const state = machineState(machine);
        const unreadableFault = ["null_kw", "sensor_fault", "negative_kw", "non_finite_kw"].includes(machine.fault_reason);
        const power = machine.kw == null || unreadableFault ? "—" : number(machine.kw, 2) + " <small>kW</small>";
        const detail = (machine.stale && machine.last_seen ? "STALE · " : "") + localTime(machine.last_seen);
        return "<article class='machine-row'><div class='machine-icon " + state.css + "'>" + state.icon + "</div><div class='machine-main'><div class='machine-name'><strong>" + esc(machine.id) + "</strong><span>" + esc(machine.type || "CNC machine") + "</span></div><small>" + esc(machine.meter_id || "No meter mapping") + " · " + esc(detail) + "</small>" +
          (machine.fault_reason ? "<small class='fault-reason'>" + esc(machine.fault_reason) + "</small>" : "") + "</div><div class='machine-reading'><strong>" + power + "</strong><span class='status-chip " + state.css + "'>" + state.label + "</span></div></article>";
      }).join("") + "</div></section>";
  }).join("");
  if (!machines.length) document.getElementById("cells").innerHTML = "<div class='empty-card'>No machines are configured.</div>";
}

async function loadAlerts() {
  const alerts = await api("/api/alerts");
  const active = alerts.filter(alert => !alert.acknowledged);
  setText("open-alerts", active.length);
  setText("alert-count", alerts.length);
  setText("alert-nav-count", active.length);
  setText("alert-foot", active.length ? "Needs operator review" : "No open alerts");
  const target = document.getElementById("alerts-list");
  target.innerHTML = alerts.length ? alerts.map(alert => {
    const kind = String(alert.kind || "alert").replaceAll("_", " ");
    return "<article class='alert-card " + (alert.acknowledged ? "acknowledged" : "") + "'><div class='alert-title'><span class='alert-mark " + esc(alert.kind) + "'>" + (alert.kind === "idle" ? "Ⅱ" : "!") + "</span><div><strong>" +
      esc(alert.machine_id) + " · " + esc(kind) + "</strong><small>" + esc(localTime(alert.created_at)) + "</small></div><span class='alert-state'>" + (alert.acknowledged ? "Resolved" : "Open") + "</span></div><p>" + esc(alert.message) + "</p>" +
      (alert.acknowledged ? "<div class='rca-note'><strong>" + esc(alert.acknowledged_by) + "</strong><span>" + esc(alert.rca_note) + "</span></div>" :
        "<div class='ack-form'><input id='user-" + alert.id + "' placeholder='Name' autocomplete='username' aria-label='Acknowledging user'><input id='pin-" + alert.id + "' type='password' placeholder='PIN' autocomplete='current-password' aria-label='PIN'><input id='note-" + alert.id + "' placeholder='Root-cause note' maxlength='2000' aria-label='Root cause'><button class='button button-small' onclick='acknowledge(" + Number(alert.id) + ")'>Acknowledge</button></div><div id='ack-error-" + alert.id + "' class='inline-error' role='status'></div>") +
      "</article>";
  }).join("") : "<div class='empty-inline'>No alerts recorded.</div>";
}

async function acknowledge(id) {
  const errorElement = document.getElementById("ack-error-" + id);
  try {
    await api("/api/alerts/" + id + "/acknowledge", { method: "POST", body: JSON.stringify({
      user: document.getElementById("user-" + id).value,
      pin: document.getElementById("pin-" + id).value,
      note: document.getElementById("note-" + id).value
    }) });
    await Promise.all([loadAlerts(), loadReport()]);
  } catch (error) {
    if (errorElement) errorElement.textContent = error.message;
  }
}

async function loadFaults() {
  const faults = await api("/api/faults?limit=100");
  document.getElementById("fault-rows").innerHTML = faults.length ? faults.map(fault =>
    "<tr><td>" + esc(localTime(fault.timestamp)) + "</td><td>" + esc(fault.meter_id) + "</td><td>" + esc(fault.machine_id || "Unmapped") + "</td><td>" +
    (fault.kw == null ? "null" : esc(fault.kw)) + "</td><td><span class='fault-label'>" + esc(fault.fault_reason) + "</span></td></tr>"
  ).join("") : "<tr><td colspan='5' class='table-empty'>No meter faults recorded.</td></tr>";
}

function renderChart(rows) {
  const container = document.getElementById("energy-chart");
  const groups = new Map();
  rows.forEach(row => {
    const key = row.shift_day + " · Shift " + row.shift;
    if (!groups.has(key)) groups.set(key, { C1: 0, C2: 0, C3: 0 });
    const group = groups.get(key);
    group[row.cell] = (group[row.cell] || 0) + Number(row.kwh || 0);
  });
  const data = [...groups.entries()];
  if (!data.length) {
    container.innerHTML = "<div class='chart-empty'>No valid intervals in this report window.</div>";
    return;
  }
  const width = 720, height = 250, left = 55, right = 18, top = 18, bottom = 47;
  const plotHeight = height - top - bottom;
  const maxValue = Math.max(0.01, ...data.map(item => Object.values(item[1]).reduce((a, b) => a + b, 0)));
  const axisMax = Math.ceil(maxValue / 5) * 5 || 5;
  const colors = { C1: "#2a8b6c", C2: "#e0a243", C3: "#6987b6" };
  const plotWidth = width - left - right;
  const step = plotWidth / data.length;
  const barWidth = Math.min(74, step * 0.55);
  const svg = ['<svg class="energy-svg" viewBox="0 0 ' + width + " " + height + '" role="img" aria-label="Stacked energy consumption chart by shift and cell">'];
  for (let tick = 0; tick <= 4; tick++) {
    const y = top + plotHeight * tick / 4;
    const val = axisMax * (4 - tick) / 4;
    svg.push('<line x1="' + left + '" y1="' + y + '" x2="' + (width - right) + '" y2="' + y + '" stroke="#e9edf1" stroke-width="1"/>');
    svg.push('<text x="' + (left - 9) + '" y="' + (y + 4) + '" text-anchor="end" fill="#8995a4" font-size="10">' + number(val, 1) + "</text>");
  }
  data.forEach((item, index) => {
    let cumulative = 0;
    const x = left + step * index + (step - barWidth) / 2;
    ["C1", "C2", "C3"].forEach(cell => {
      const value = item[1][cell] || 0;
      if (value <= 0) return;
      const rectHeight = value / axisMax * plotHeight;
      const y = top + plotHeight - (cumulative + value) / axisMax * plotHeight;
      svg.push('<rect x="' + x + '" y="' + y + '" width="' + barWidth + '" height="' + Math.max(1, rectHeight) + '" rx="3" fill="' + colors[cell] + '"><title>' + esc(item[0] + " · " + cell + " · " + number(value, 3) + " kWh") + "</title></rect>");
      cumulative += value;
    });
    svg.push('<text x="' + (x + barWidth / 2) + '" y="' + (height - 24) + '" text-anchor="middle" fill="#647286" font-size="10">' + esc(item[0]) + "</text>");
  });
  svg.push("</svg>");
  container.innerHTML = svg.join("");
}

function renderRanking(elementId, rows, valueField, costField, titleUnit, colorClass) {
  const target = document.getElementById(elementId);
  if (!rows || !rows.length) {
    target.innerHTML = "<p class='muted'>No " + esc(titleUnit) + " recorded in this report period.</p>";
    return;
  }
  const maximum = Math.max(0.001, ...rows.map(row => Number(row[valueField] || 0)));
  target.innerHTML = rows.map((row, index) => {
    const value = Number(row[valueField] || 0);
    const cost = Number(row[costField] || 0);
    const machine = row.machine_id || row.id || row.machine;
    return "<div class='ranking-row'><div class='rank-number'>0" + (index + 1) + "</div><div class='rank-main'><div><strong>" + esc(machine) + "</strong><span>" +
      number(value, 3) + " kWh · " + currency.format(cost) + "</span></div><div class='rank-track'><i class='" + colorClass + "' style='width:" + Math.max(4, value / maximum * 100) + "%'></i></div></div></div>";
  }).join("");
}

function renderCellSummary(rows) {
  const totals = { C1: 0, C2: 0, C3: 0 };
  rows.forEach(row => { totals[row.cell] = (totals[row.cell] || 0) + Number(row.kwh || 0); });
  const maximum = Math.max(0.001, ...Object.values(totals));
  document.getElementById("cell-summary").innerHTML = Object.entries(totals).map(entry =>
    "<div class='cell-energy'><span class='cell-tag small-tag'>" + esc(entry[0]) + "</span><strong>" + number(entry[1], 3) + " <small>kWh</small></strong><i><b style='width:" +
    Math.max(entry[1] > 0 ? 2 : 0, entry[1] / maximum * 100) + "%'></b></i></div>"
  ).join("");
}

async function loadReport() {
  const query = new URLSearchParams({ start: document.getElementById("start").value, end: document.getElementById("end").value });
  try {
    const report = await api("/api/report?" + query.toString());
    setText("report-energy", number(report.total_kwh, 3));
    setText("report-cost", currency.format(report.total_cost));
    setText("report-resets", report.meter_reset_intervals);
    setText("report-faults", report.fault_readings);
    document.getElementById("report-rows").innerHTML = report.rows.length ? report.rows.map(row =>
      "<tr><td>" + esc(row.shift_day) + "</td><td>Shift " + esc(row.shift) + "</td><td><span class='cell-tag small-tag'>" + esc(row.cell) +
      "</span></td><td>" + number(row.kwh, 3) + " kWh</td><td>" + number(row.idle_waste_kwh, 3) + " kWh</td><td>" + currency.format(row.cost) + "</td></tr>"
    ).join("") : "<tr><td colspan='6' class='table-empty'>No valid meter intervals in this period.</td></tr>";
    renderChart(report.rows);
    renderCellSummary(report.rows);
    const tariffLabels = { normal: "Normal · 06:00–18:00", peak: "Peak · 18:00–22:00", off_peak: "Off-peak · 22:00–06:00" };
    document.getElementById("tariffs").innerHTML = Object.entries(report.tariff_totals).map(([name, value]) =>
      "<div class='tariff-row'><span>" + esc(tariffLabels[name] || name) + "<small>" + number(value.kwh, 3) + " kWh</small></span><strong>" + currency.format(value.cost) + "</strong></div>"
    ).join("");
    renderRanking("top-energy", report.top3_energy_consumers, "kwh", "cost", "energy use", "energy-fill");
    renderRanking("top-waste", report.top3_idle_waste.map(row => ({ machine_id: row.machine_id, idle_waste_kwh: row.idle_waste_kwh, idle_waste_cost: row.idle_waste_cost })), "idle_waste_kwh", "idle_waste_cost", "idle waste", "waste-fill");
    document.getElementById("energy-sources").textContent = "Energy sources: " +
      (Object.entries(report.energy_sources).map(([name, value]) => name.replaceAll("_", " ") + " " + number(value.kwh, 3) + " kWh (" + value.interval_count + " intervals)").join(" · ") || "no intervals") +
      ". " + (report.note || "");
  } catch (error) {
    document.getElementById("energy-chart").innerHTML = "<div class='chart-empty'>Report unavailable: " + esc(error.message) + "</div>";
  }
}

async function ingest() {
  const output = document.getElementById("ingest-result");
  try {
    const payload = JSON.parse(document.getElementById("payload").value);
    const result = await api("/api/ingest", { method: "POST", body: JSON.stringify(payload) });
    output.textContent = JSON.stringify(result, null, 2);
    await loadAll();
  } catch (error) {
    output.textContent = "Ingest failed: " + error.message;
  }
}

async function loadAll() {
  const results = await Promise.allSettled([loadHealth(), loadMachines(), loadAlerts(), loadFaults(), loadReport()]);
  const failures = results.filter(result => result.status === "rejected");
  setText("last-refresh", "Refreshed " + new Intl.DateTimeFormat("en-IN", { timeZone: IST, timeStyle: "short" }).format(new Date()) + " IST");
  if (failures.length) {
    const notice = document.getElementById("data-notice");
    notice.hidden = false;
    notice.textContent = "Dashboard connection issue: " + failures.map(result => result.reason.message).join("; ");
    document.getElementById("data-mode").textContent = "API CONNECTION ISSUE";
    document.getElementById("data-mode").className = "data-mode error-mode";
    setText("footer-state", "API connection issue");
  }
}
function updateClock() {
  setText("clock", new Intl.DateTimeFormat("en-IN", { timeZone: IST, dateStyle: "medium", timeStyle: "short" }).format(new Date()) + " IST");
}
function updateActiveNav() {
  const hash = location.hash || "#overview";
  document.querySelectorAll(".nav-link").forEach(link => link.classList.toggle("active", link.getAttribute("href") === hash));
}
document.querySelectorAll(".nav-link").forEach(link => link.addEventListener("click", () => {
  document.querySelectorAll(".nav-link").forEach(item => item.classList.remove("active"));
  link.classList.add("active");
}));
window.addEventListener("hashchange", updateActiveNav);
updateActiveNav();
updateClock();
window.setInterval(updateClock, 30000);
window.setInterval(loadAll, 15000);
window.refreshDashboard = loadAll;
window.loadReport = loadReport;
window.acknowledge = acknowledge;
window.ingest = ingest;
loadAll();