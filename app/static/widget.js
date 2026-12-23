const params = new URLSearchParams(location.search);
if (params.get("bg") === "dark") {
  document.body.classList.add("solid-bg");
}

const widgetId = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
const root = document.getElementById("widget-root");
let lastFeedback = { text: "", err: false };
let lastSnap = null;
let widgetStyle = {};

const ICONS = {
  motor: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>`,
  agitator: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v14"/><path d="M7 18c0-2 2.2-3 5-3s5 1 5 3-2.2 3-5 3-5-1-5-3z"/><path d="M5 6h14"/></svg>`,
  valve: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v6"/><path d="M8 4h8"/><path d="M4 10l8 4-8 4V10z"/><path d="M20 10l-8 4 8 4V10z"/></svg>`,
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
  try {
    const res = await fetch(`/api/control/${target}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ state }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed");
    lastFeedback = { text: `Sent: ${JSON.stringify(data.payload)}`, err: false };
  } catch (e) {
    lastFeedback = { text: e.message, err: true };
  }
  const fb = document.getElementById("w-feedback");
  if (fb) {
    fb.textContent = lastFeedback.text;
    fb.className = `w-feedback${lastFeedback.err ? " err" : ""}`;
  }
}

function renderControl(iconKey, title, target, badgeHtml, onLabel, onVal, offLabel, offVal) {
  const onArg = typeof onVal === "string" ? `'${onVal}'` : onVal;
  const offArg = typeof offVal === "string" ? `'${offVal}'` : offVal;
  return `
    <div class="w-card">
      <div class="w-head">
        ${iconHead(iconKey, title)}
        ${badgeHtml}
      </div>
      <div class="w-btns">
        <button class="w-btn on" onclick="sendCtrl('${target}', ${onArg})">${onLabel}</button>
        <button class="w-btn off" onclick="sendCtrl('${target}', ${offArg})">${offLabel}</button>
      </div>
      <div id="w-feedback" class="w-feedback${lastFeedback.err ? " err" : ""}">${lastFeedback.text}</div>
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

function renderTank(num, s) {
  const key = `tank${num}`;
  const water = s ? s[`${key}_water_filled_mm`] : null;
  const cap = s ? s[`${key}_capacity_mm`] : null;
  const ok = s ? s[`${key}_sensor_ok`] : undefined;
  const badge =
    ok === false
      ? `<span class="w-badge off">ERR</span>`
      : ok === true
      ? `<span class="w-badge on">OK</span>`
      : `<span class="w-badge">${s ? "LIVE" : "--"}</span>`;

  return `
    <div class="w-card">
      <div class="w-head">
        ${iconHead("tank", `Tank ${num}`)}
        ${badge}
      </div>
      <div class="w-tank-rows">
        <div class="w-tank-line">
          <span class="lbl">Filled</span>
          <span class="val">${water !== null && water !== undefined ? `${fmt(water, 1)}<small>mm</small>` : "--"}</span>
        </div>
        <div class="w-tank-line">
          <span class="lbl">Capacity</span>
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
      html = renderControl("motor", "Pump 1", "motor1", boolBadge(c ? c.motor1 : s?.motor1), "ON", true, "OFF", false);
      break;
    case "motor2":
      html = renderControl("motor", "Pump 2", "motor2", boolBadge(c ? c.motor2 : s?.motor2), "ON", true, "OFF", false);
      break;
    case "motor3":
      html = renderControl("motor", "Dosing Pump", "motor3", boolBadge(c?.motor3), "ON", true, "OFF", false);
      break;
    case "agitator":
      html = renderControl("agitator", "Agitator 1", "agitator", boolBadge(a?.motor), "ON", true, "OFF", false);
      break;
    case "valve":
      html = renderControl("valve", "Sludge Pump", "valve", valveBadge(c?.valve), "OPEN", "open", "CLOSE", "close");
      break;
    case "tank1":
    case "tank2":
    case "tank3":
    case "tank4":
      html = renderTank(Number(widgetId.replace("tank", "")), s);
      break;
    case "ph1":
      html = renderMetric("ph", "pH 1", `${s ? fmt(s.ph1, 2) : "--"}<small>pH</small>`);
      break;
    case "ph2":
      html = renderMetric("ph", "pH 2", `${s ? fmt(s.ph2, 2) : "--"}<small>pH</small>`);
      break;
    case "ph3":
      html = renderMetric("ph", "pH 3", `${s ? fmt(s.ph3, 2) : "--"}<small>pH</small>`);
      break;
    case "turbidity1":
      html = renderMetric("turbidity", "Turbidity T1", `${s ? fmt(s.turbidity_tank1, 1) : "--"}<small>NTU</small>`);
      break;
    case "turbidity2":
      html = renderMetric("turbidity", "Turbidity T2", `${s ? fmt(s.turbidity_tank2, 1) : "--"}<small>NTU</small>`);
      break;
    case "turbidity3":
      html = renderMetric("turbidity", "Turbidity T3", `${s ? fmt(s.turbidity_tank3, 1) : "--"}<small>NTU</small>`);
      break;
    case "flow": {
      const flow = a?.flow_rate_lpm ?? s?.flow_rate_lpm;
      html = renderMetric("flow", "Flow Rate", `${fmt(flow, 2)}<small>L/min</small>`, "", boolBadge(a?.motor));
      break;
    }
    case "pressure": {
      const badge = s?.pressure_source === "flow_based_demo_estimate" ? `<span class="w-badge idle">EST</span>` : "";
      html = renderMetric(
        "pressure",
        "Pressure",
        `${s ? fmt(s.pressure_bar, 2) : "--"}<small>bar</small>`,
        "",
        badge
      );
      break;
    }
    case "vibration":
      html = `
        <div class="w-card">
          <div class="w-head">
            ${iconHead("vibration", "Vibration")}
            <span class="w-badge ${s ? "on" : ""}">${s ? "LIVE" : "--"}</span>
          </div>
          <div class="w-grid-2">
            <div class="w-stat"><span>Velocity</span><strong>${s ? fmt(s.velocity, 2) : "--"}</strong></div>
            <div class="w-stat"><span>Accel</span><strong>${s ? fmt(s.acceleration, 2) : "--"}</strong></div>
            <div class="w-stat"><span>Disp</span><strong>${s ? fmt(s.displacement, 2) : "--"}</strong></div>
            <div class="w-stat"><span>Freq</span><strong>${s ? fmt(s.frequency, 2) : "--"}</strong></div>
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
