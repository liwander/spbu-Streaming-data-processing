const byId = (id) => document.getElementById(id);
const canvas = byId("history");
const chart = byId("chart");
const tooltip = byId("chart-tooltip");
const context = canvas.getContext("2d");
const theme = getComputedStyle(document.documentElement);
const zones = { north: "North", east: "East", south: "South", west: "West" };
const colors = Object.fromEntries(Object.keys(zones).map((zone) => [zone, theme.getPropertyValue(`--${zone}`).trim()]));
const visibleZones = new Set(Object.keys(zones));
const clock = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
const count = new Intl.NumberFormat();
const decimal = new Intl.NumberFormat(undefined, { minimumFractionDigits: 1, maximumFractionDigits: 1 });

let field = "temperature";
let minutes = "1";
let series = [];
let selection = null;
let request;
let plot;

function valueText(value, kind) {
  if (value == null) return "—";
  return `${decimal.format(value)}${kind === "temperature" ? " °C" : "%"}`;
}

function status(state, label) {
  const badge = byId("status");
  badge.dataset.state = state;
  if (badge.textContent !== label) badge.textContent = label;
}

function zoneLabel(cell, zone) {
  const dot = document.createElement("span");
  dot.classList.add("dot", zone);
  cell.append(dot, zones[zone]);
}

function updateDashboard(data) {
  const now = data.updated_at;
  byId("updated").textContent = `Updated ${clock.format(now * 1000)}`;
  if (!data.last_reading_at) status("waiting", "Waiting for data");
  else if (now - data.last_reading_at > 10) status("delayed", "Stream delayed");
  else status("live", "Live stream");

  byId("processed").textContent = count.format(data.processed);
  byId("processed-detail").textContent = data.rejected ? `${count.format(data.rejected)} rejected` : "Across all zones";
  byId("temperature").textContent = valueText(data.summary.temperature, "temperature");
  byId("humidity").textContent = valueText(data.summary.humidity, "humidity");
  byId("alert-count").textContent = count.format(data.summary.alerts);

  const zoneRows = document.createDocumentFragment();
  for (const [zone, values] of Object.entries(data.zones)) {
    const row = zoneRows.appendChild(document.createElement("tr"));
    zoneLabel(row.insertCell(), zone);
    row.insertCell().textContent = count.format(values.count);
    row.insertCell().textContent = valueText(values.temperature, "temperature");
    row.insertCell().textContent = valueText(values.humidity, "humidity");
  }
  byId("zones").replaceChildren(zoneRows);

  const alertRows = document.createDocumentFragment();
  for (const alert of data.alerts) {
    const row = alertRows.appendChild(document.createElement("tr"));
    row.insertCell().textContent = clock.format(alert.timestamp * 1000);
    const sensor = row.insertCell();
    zoneLabel(sensor, alert.zone);
    sensor.append(` · ${alert.sensor_id}`);
    const condition = row.insertCell();
    condition.className = "alert-reason";
    condition.textContent = alert.reasons.map((reason) => {
      const kind = reason === "High temperature" ? "temperature" : "humidity";
      return `${reason} (${valueText(alert[kind], kind)})`;
    }).join(", ");
  }
  if (!data.alerts.length) {
    const cell = alertRows.appendChild(document.createElement("tr")).insertCell();
    cell.colSpan = 3;
    cell.className = "no-alerts";
    cell.textContent = "No recent alerts";
  }
  byId("alerts").replaceChildren(alertRows);
  series = data.series;
  if (selection >= series.length) selection = null;
  draw();
}

async function refresh(replace = false) {
  if (request && !replace) return;
  request?.abort();
  const controller = new AbortController();
  request = controller;
  const timeout = setTimeout(() => controller.abort(), 6500);
  try {
    const response = await fetch(`/api/dashboard?minutes=${minutes}`, { signal: controller.signal });
    if (!response.ok) throw new Error(`Dashboard request failed (${response.status})`);
    const data = await response.json();
    if (request === controller) updateDashboard(data);
  } catch {
    if (request === controller) status("offline", "Connection lost");
  } finally {
    clearTimeout(timeout);
    if (request === controller) request = null;
  }
}

function scale(values) {
  if (!values.length) return field === "temperature" ? [16, 18, 20, 22, 24, 26, 28] : [30, 40, 50, 60, 70, 80];
  const minimum = Math.min(...values);
  const maximum = Math.max(...values);
  const smallestStep = field === "temperature" ? 1 : 2;
  const targetStep = Math.max(smallestStep, (maximum - minimum) / 4);
  const step = [1, 2, 5, 10, 20, 50].find((candidate) => candidate >= targetStep);
  const low = Math.floor((minimum - step / 2) / step) * step;
  const high = Math.ceil((maximum + step / 2) / step) * step;
  return Array.from({ length: (high - low) / step + 1 }, (_, index) => low + step * index);
}

function draw() {
  const width = chart.clientWidth;
  const height = chart.clientHeight;
  if (!width || !height) return;
  const density = window.devicePixelRatio || 1;
  canvas.width = width * density;
  canvas.height = height * density;
  context.scale(density, density);

  const active = [...visibleZones];
  const values = series.flatMap((point) => active.map((zone) => point.zones[zone][field])).filter((value) => value != null);
  const empty = byId("chart-empty");
  empty.hidden = values.length > 0;
  empty.textContent = active.length ? "Waiting for readings" : "Select a zone to show its readings";
  tooltip.hidden = true;

  const axis = scale(values);
  const left = 44;
  const right = width - 18;
  const top = 12;
  const bottom = height - 31;
  const x = (index) => left + index / Math.max(1, series.length - 1) * (right - left);
  const y = (value) => bottom - (value - axis[0]) / (axis.at(-1) - axis[0]) * (bottom - top);
  plot = { left, right };
  context.font = "11px system-ui, sans-serif";
  context.textBaseline = "middle";
  context.textAlign = "right";
  context.fillStyle = theme.getPropertyValue("--muted");
  context.strokeStyle = theme.getPropertyValue("--line");
  for (const tick of axis) {
    const row = y(tick);
    context.beginPath();
    context.moveTo(left, row);
    context.lineTo(right, row);
    context.stroke();
    context.fillText(`${tick}${field === "temperature" ? "°" : "%"}`, left - 8, row);
  }
  if (!series.length) return;

  const labels = width < 450 ? 3 : 5;
  for (let i = 0; i < labels; i++) {
    const index = Math.round(i * (series.length - 1) / (labels - 1));
    context.textAlign = i === 0 ? "left" : i === labels - 1 ? "right" : "center";
    context.fillText(clock.format(series[index].timestamp * 1000), x(index), bottom + 19);
  }

  for (const zone of active) {
    context.strokeStyle = colors[zone];
    context.fillStyle = colors[zone];
    context.lineWidth = 2;
    context.lineJoin = "round";
    context.beginPath();
    let connected = false;
    series.forEach((point, index) => {
      const value = point.zones[zone][field];
      if (value == null) connected = false;
      else if (connected) context.lineTo(x(index), y(value));
      else {
        context.moveTo(x(index), y(value));
        connected = true;
      }
    });
    context.stroke();

    series.forEach((point, index) => {
      const value = point.zones[zone][field];
      if (value == null) return;
      const adjacent = [series[index - 1], series[index + 1]];
      if (index !== selection && adjacent.some((neighbor) => neighbor?.zones[zone][field] != null)) return;
      context.beginPath();
      context.arc(x(index), y(value), 3, 0, Math.PI * 2);
      context.fill();
    });
  }

  if (selection == null || !active.length) return;
  const time = document.createElement("time");
  time.textContent = clock.format(series[selection].timestamp * 1000);
  const entries = active.map((zone) => {
    const entry = document.createElement("div");
    zoneLabel(entry, zone);
    entry.append(` ${valueText(series[selection].zones[zone][field], field)}`);
    return entry;
  });
  tooltip.replaceChildren(time, ...entries);
  tooltip.hidden = false;
  tooltip.style.left = `${Math.max(0, Math.min(x(selection) + 10, width - tooltip.offsetWidth))}px`;
}

function segmented(id, change) {
  byId(id).addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button || button.getAttribute("aria-pressed") === "true") return;
    byId(id).querySelector('[aria-pressed="true"]').setAttribute("aria-pressed", "false");
    button.setAttribute("aria-pressed", "true");
    change(button.value);
  });
}

segmented("metric-control", (value) => { field = value; draw(); });
segmented("range-control", (value) => { minutes = value; selection = null; refresh(true); });
byId("legend").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const enabled = visibleZones.has(button.value);
  if (enabled) visibleZones.delete(button.value);
  else visibleZones.add(button.value);
  button.setAttribute("aria-pressed", String(!enabled));
  draw();
});

canvas.addEventListener("pointermove", (event) => {
  if (!plot || !series.length) return;
  const position = (event.offsetX - plot.left) / (plot.right - plot.left);
  const index = Math.round(Math.max(0, Math.min(1, position)) * (series.length - 1));
  if (selection !== index) { selection = index; draw(); }
});
function clearSelection() { selection = null; draw(); }
canvas.addEventListener("pointerleave", clearSelection);
canvas.addEventListener("blur", clearSelection);
canvas.addEventListener("keydown", (event) => {
  if (!series.length || !["ArrowLeft", "ArrowRight", "Escape"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Escape") return clearSelection();
  const current = selection ?? series.length - 1;
  const direction = event.key === "ArrowLeft" ? -1 : 1;
  selection = Math.max(0, Math.min(series.length - 1, current + direction));
  draw();
});

new ResizeObserver(draw).observe(chart);
refresh();
setInterval(refresh, 2000);
