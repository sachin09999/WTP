const params = new URLSearchParams(location.search);
if (params.get("bg") === "dark") {
  document.body.classList.add("solid-bg");
}

const widgetId = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
const root = document.getElementById("widget-root");
let lastSnap = null;
let widgetStyle = {};
const optimisticState = {};

const ICONS = {
  motor: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 10h2v7H5z"/><path d="M7 11h10a2 2 0 0 1 2 2v2a2 2 0 0 1-2 2H7"/><path d="M10 11v6M13 11v6M16 11v6"/><path d="M11 8h4v3h-4z"/><path d="M12 6h2v2h-2z"/><path d="M9 17l-1 3h10l-1-3"/></svg>`,
  agitator: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v13"/><path d="M8 3h8"/><path d="M6 18c0-1.6 2.7-2.8 6-2.8s6 1.2 6 2.8-2.7 2.8-6 2.8-6-1.2-6-2.8z"/><path d="M4 9h16"/></svg>`,
  valve: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v6"/><path d="M8 4h8"/><path d="M4 10l8 4-8 4V10z"/><path d="M20 10l-8 4 8 4V10z"/></svg>`,
  tank: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="3" width="16" height="18" rx="3"/><path d="M8 10h8M8 15h8"/></svg>`,
  ph: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2v6l-5.2 9.4A2 2 0 0 0 6.5 20h11a2 2 0 0 0 1.7-2.6L14 8V2"/><path d="M8.5 2h7"/><path d="M7 15h10"/></svg>`,
  turbidity: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2.7l5.7 5.7a8 8 0 1 1-11.4 0z"/><path d="M8.5 14.5h7"/><path d="M10 17.5h4"/></svg>`,
  flow: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12c2-3 4-3 6 0s4 3 6 0 4-3 6 0"/><path d="M2 7c2-3 4-3 6 0s4 3 6 0 4-3 6 0"/><path d="M2 17c2-3 4-3 6 0s4 3 6 0 4-3 6 0"/></svg>`,
  pressure: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 14l4-4"/><circle cx="12" cy="14" r="1.5"/><path d="M5.6 18.4A9 9 0 1 1 18.4 18.4"/></svg>`,
  vibration: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="2 12 6 12 9 4 13 20 16 12 22 12"/></svg>`,
};

function applyStyle(style = {}) {
  widgetStyle = style || {};
  const r = document.documentElement.style;
  if (widgetStyle.opacity !== undefined) r.setProperty("--glass-opacity", String(widgetStyle.opacity));
  else r.removeProperty("--glass-opacity");
  if (widgetStyle.blur !== undefined) r.setProperty("--glass-blur", `${widgetStyle.blur}px`);
  else r.removeProperty("--glass-blur");
  if (widgetStyle.radius !== undefined) r.setProperty("--glass-radius", `${widgetStyle.radius}px`);
  else r.removeProperty("--glass-radius");
  if (widgetStyle.scale !== undefined) r.setProperty("--scale", String(widgetStyle.scale));
  else r.removeProperty("--scale");
  if (widgetStyle.titleScale !== undefined) r.setProperty("--title-scale", String(widgetStyle.titleScale));
  else r.removeProperty("--title-scale");
  if (widgetStyle.unitScale !== undefined) r.setProperty("--unit-scale", String(widgetStyle.unitScale));
  else r.removeProperty("--unit-scale");
  if (widgetStyle.accent) r.setProperty("--accent", widgetStyle.accent);
  else r.removeProperty("--accent");
  if (widgetStyle.text) r.setProperty("--text", widgetStyle.text);
  else r.removeProperty("--text");

  document.body.classList.toggle("hide-icons", widgetStyle.showIcon === false);
  document.body.classList.toggle("hide-badges", widgetStyle.showBadge === false);

  render(lastSnap);
}

window.addEventListener("message", (ev) => {
  if (ev.data && ev.data.type === "wtp-style-preview") {
    applyStyle(ev.data.style || {});
  }
});

function iconHead(iconKey, defaultTitle) {
  const title = widgetStyle.title ? widgetStyle.title : defaultTitle;
  const svg = ICONS[iconKey] || "";
  return `<span class="w-title"><span class="w-icon">${svg}</span><span>${title}</span></span>`;
}

function fmt(val, digits = 2) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "--";
  return Number(val).toFixed(digits);
}

function boolBadge(val) {
  if (val === null || val === undefined) return `<span class="w-badge">--</span>`;
  return val
    ? `<span class="w-badge on">ON</span>`
    : `<span class="w-badge off">OFF</span>`;
}

function valveBadge(val) {
  if (!val) return `<span class="w-badge">--</span>`;
  const v = String(val).toLowerCase();
  if (v === "open") return `<span class="w-badge on">OPEN</span>`;
  if (v === "close" || v === "closed") return `<span class="w-badge off">CLOSED</span>`;
  return `<span class="w-badge idle">${v.toUpperCase()}</span>`;
}

async function sendCtrl(target, state) {
  // Instant UI feedback — no waiting for ESP32 status heartbeat.
  optimisticState[target] = { value: state, until: Date.now() + 6000 };
  render(lastSnap);

  try {
    const res = await fetch(`/api/control/${target}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed");
  } catch (e) {
    delete optimisticState[target];
    render(lastSnap);
    console.error("Control failed:", e.message);
  }
}

function renderControl(iconKey, title, subtitle, target, stateVal, onLabel, onVal, offLabel, offVal, mode = "bool") {
  const opt = optimisticState[target];
  const effectiveVal = opt && Date.now() < opt.until ? opt.value : stateVal;

  let isOn = false;
  let isOff = false;
  let isIdle = false;

  if (mode === "valve") {
    const v = effectiveVal ? String(effectiveVal).toLowerCase() : "";
    // Never show "OPENING"/"CLOSING" transition text — snap directly to OPEN / CLOSE.
    isOn = v === "open" || v === "opening";
    isOff = v === "close" || v === "closed" || v === "closing";
    isIdle = !!v && !isOn && !isOff;
  } else if (effectiveVal !== null && effectiveVal !== undefined) {
    isOn = Boolean(effectiveVal);
    isOff = !isOn;
  }

  const nextVal = isOn ? offVal : onVal;
  const nextArg = typeof nextVal === "string" ? `'${nextVal}'` : nextVal;
  const cardState = isOn ? "is-on" : isOff ? "is-off" : isIdle ? "is-idle" : "";
  const displayTitle = widgetStyle.title ? widgetStyle.title : title;
  const svg = ICONS[iconKey] || "";
  const stateLabel = isOn ? onLabel : isOff ? offLabel : isIdle ? String(effectiveVal).toUpperCase() : offLabel;

  return `
    <div class="w-card ctrl-card ${cardState}">
      <div class="w-ctrl-left">
        <span class="w-ctrl-icon">${svg}</span>
        <div class="w-ctrl-text">
          <span class="w-ctrl-title">${displayTitle}</span>
          <span class="w-ctrl-sub">${subtitle}</span>
        </div>
      </div>
      <button
        class="w-pill-toggle ${cardState}"
        role="switch"
        aria-checked="${isOn}"
        aria-label="Toggle ${displayTitle}"
        onclick="sendCtrl('${target}', ${nextArg})"
      >
        <span class="w-pill-knob"></span>
        <span class="w-pill-text">${stateLabel}</span>
      </button>
    </div>
  `;
}

function renderMetric(iconKey, title, valueHtml, sub = "", badgeHtml = "") {
  return `
    <div class="w-card">
      <div class="w-head">
        ${iconHead(iconKey, title)}
        ${badgeHtml}
      </div>
      <div class="w-value">${valueHtml}</div>
      ${sub ? `<div class="w-sub">${sub}</div>` : ""}
    </div>
  `;
}

function renderMetricRow(iconKey, defaultTitle, valueHtml) {
  const title = widgetStyle.title ? widgetStyle.title : defaultTitle;
  const svg = ICONS[iconKey] || "";
  return `
    <div class="w-card metric-row-card">
      <div class="w-metric-left">
        <span class="w-metric-icon">${svg}</span>
        <span class="w-metric-label">${title}</span>
      </div>
      <div class="w-metric-val">${valueHtml}</div>
    </div>
  `;
}

const TANK_NAMES = {
  1: "Raw Water Tank",
  2: "Coagulation Tank",
  3: "Filtered Water Tank",
  4: "Supply Tank",
};

function renderTank(num, s) {
  const key = `tank${num}`;
  const water = s ? s[`${key}_water_filled_mm`] : null;
  const cap = s ? s[`${key}_capacity_mm`] : null;

  return `
    <div class="w-card">
      <div class="w-head">
        ${iconHead("tank", TANK_NAMES[num] || `Tank ${num}`)}
      </div>
      <div class="w-tank-rows">
        <div class="w-tank-line">
          <span class="lbl">Tank Filled</span>
          <span class="val">${water !== null && water !== undefined ? `${fmt(water, 1)}<small>mm</small>` : "--"}</span>
        </div>
        <div class="w-tank-line">
          <span class="lbl">Total Capacity</span>
          <span class="val">${cap !== null && cap !== undefined ? `${fmt(cap, 0)}<small>mm</small>` : "--"}</span>
        </div>
      </div>
    </div>
  `;
}

function render(snap) {
  lastSnap = snap;
  const s = snap?.sensors;
  const c = snap?.controller;
  const a = snap?.agitator;

  let html = "";
  switch (widgetId) {
    case "motor1":
      html = renderControl("motor", "Transfer Pump", "Tank 1 → 2", "motor1", c ? c.motor1 : s?.motor1, "ON", true, "OFF", false);
      break;
    case "motor2":
      html = renderControl("motor", "Transfer Pump", "Tank 3 → 4", "motor2", c ? c.motor2 : s?.motor2, "ON", true, "OFF", false);
      break;
    case "motor3":
      html = renderControl("motor", "Alum Pump", "Dosing", "motor3", c?.motor3, "ON", true, "OFF", false);
      break;
    case "agitator":
      html = renderControl("agitator", "Agitator", "Mixing", "agitator", a?.motor, "ON", true, "OFF", false);
      break;
    case "valve":
      html = renderControl("valve", "Sludge Valve", "Discharge", "valve", c?.valve, "OPEN", "open", "CLOSE", "close", "valve");
      break;
    case "tank1":
    case "tank2":
    case "tank3":
    case "tank4":
      html = renderTank(Number(widgetId.replace("tank", "")), s);
      break;
    case "ph1":
      html = renderMetricRow("ph", "pH", `${s ? fmt(s.ph1, 2) : "--"}<small>pH</small>`);
      break;
    case "ph2":
      html = renderMetricRow("ph", "pH", `${s ? fmt(s.ph2, 2) : "--"}<small>pH</small>`);
      break;
    case "ph3":
      html = renderMetricRow("ph", "pH", `${s ? fmt(s.ph3, 2) : "--"}<small>pH</small>`);
      break;
    case "turbidity1":
      html = renderMetricRow("turbidity", "Turbidity", `${s ? fmt(s.turbidity_tank1, 1) : "--"}<small>NTU</small>`);
      break;
    case "turbidity2":
      html = renderMetricRow("turbidity", "Turbidity", `${s ? fmt(s.turbidity_tank2, 1) : "--"}<small>NTU</small>`);
      break;
    case "turbidity3":
      html = renderMetricRow("turbidity", "Turbidity", `${s ? fmt(s.turbidity_tank3, 1) : "--"}<small>NTU</small>`);
      break;
    case "flow": {
      const flow = a?.flow_rate_lpm ?? s?.flow_rate_lpm;
      html = renderMetricRow("flow", "Flow", `${fmt(flow, 2)}<small>L/min</small>`);
      break;
    }
    case "pressure": {
      html = renderMetricRow("pressure", "Pressure", `${s ? fmt(s.pressure_bar, 2) : "--"}<small>bar</small>`);
      break;
    }
    case "vibration":
      html = `
        <div class="w-card">
          <div class="w-head">
            ${iconHead("vibration", "Pump Vibration")}
          </div>
          <div class="w-tank-rows">
            <div class="w-tank-line">
              <span class="lbl">Acceleration</span>
              <span class="val">${s ? `${fmt(s.acceleration, 2)}<small>m/s²</small>` : "--"}</span>
            </div>
            <div class="w-tank-line">
              <span class="lbl">Velocity</span>
              <span class="val">${s ? `${fmt(s.velocity, 2)}<small>mm/s</small>` : "--"}</span>
            </div>
            <div class="w-tank-line">
              <span class="lbl">Displacement</span>
              <span class="val">${s ? `${fmt(s.displacement, 2)}<small>µm</small>` : "--"}</span>
            </div>
          </div>
        </div>
      `;
      break;
    case "status": {
      const h = snap?.health;
      const m = snap?.mqtt?.connected;
      html = `
        <div class="w-card row-card">
          <div class="w-pills">
            <span class="w-pill ${m ? "online" : ""}"><span class="w-dot"></span>MQTT</span>
            <span class="w-pill ${h?.sensors?.online ? "online" : ""}"><span class="w-dot"></span>Sensors</span>
            <span class="w-pill ${h?.controller?.online ? "online" : ""}"><span class="w-dot"></span>Pump</span>
            <span class="w-pill ${h?.agitator?.online ? "online" : ""}"><span class="w-dot"></span>Agit</span>
          </div>
        </div>
      `;
      break;
    }
    default:
      html = renderMetric("motor", "Unknown Widget", "--", widgetId);
  }

  root.innerHTML = html;
}

function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  ws.onmessage = (ev) => {
    try {
      render(JSON.parse(ev.data));
    } catch (_) {}
  };
  ws.onclose = () => setTimeout(connectWs, 2500);
}

async function init() {
  render(null);
  try {
    const stylesRes = await fetch("/api/widget-styles");
    const allStyles = await stylesRes.json();
    if (allStyles && allStyles[widgetId]) {
      applyStyle(allStyles[widgetId]);
    }
  } catch (_) {}
  try {
    const state = await (await fetch("/api/state")).json();
    render(state);
  } catch (_) {}
  connectWs();
}

init();
