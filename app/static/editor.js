const DEFAULTS = {
  scale: 1,
  titleScale: 1,
  unitScale: 1,
  opacity: 0.45,
  blur: 10,
  radius: 16,
  accent: "#f6c945",
  text: "#f6c945",
  title: "",
  showIcon: true,
  showBadge: true,
};

let widgets = [];
let selected = null;
let toastTimer = null;

const el = (id) => document.getElementById(id);

function toast(msg) {
  el("toast").textContent = msg;
  el("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el("toast").classList.remove("show"), 2000);
}

function setBg(mode) {
  const c = el("preview-canvas");
  c.classList.remove("bg-check", "bg-dark");
  if (mode === "check") c.classList.add("bg-check");
  if (mode === "dark") c.classList.add("bg-dark");
  el("bg-scene").classList.toggle("active", mode === "scene");
  el("bg-check").classList.toggle("active", mode === "check");
  el("bg-dark").classList.toggle("active", mode === "dark");
}

function currentFormValues() {
  return {
    w: Number(el("inp-w").value),
    h: Number(el("inp-h").value),
    scale: Number(el("inp-scale").value),
    titleScale: Number(el("inp-titleScale").value),
    unitScale: Number(el("inp-unitScale").value),
    opacity: Number(el("inp-opacity").value),
    blur: Number(el("inp-blur").value),
    radius: Number(el("inp-radius").value),
    accent: el("inp-accent").value,
    text: el("inp-text").value,
    title: el("inp-title").value.trim(),
    showIcon: el("inp-showIcon").checked,
    showBadge: el("inp-showBadge").checked,
  };
}

function syncLabelsAndPreview() {
  if (!selected) return;
  const v = currentFormValues();
  el("lbl-w").textContent = v.w;
  el("lbl-h").textContent = v.h;
  el("lbl-scale").textContent = `${v.scale.toFixed(2)}×`;
  el("lbl-titleScale").textContent = `${v.titleScale.toFixed(2)}×`;
  el("lbl-unitScale").textContent = `${v.unitScale.toFixed(2)}×`;
  el("lbl-opacity").textContent = v.opacity.toFixed(2);
  el("lbl-blur").textContent = v.blur;
  el("lbl-radius").textContent = v.radius;

  // Keep top bar quick controls in sync
  el("top-opacity").value = v.opacity;
  el("top-lbl-opacity").textContent = v.opacity.toFixed(2);
  el("top-text").value = v.text;
  el("top-accent").value = v.accent;

  const frame = el("preview-frame");
  frame.width = v.w;
  frame.height = v.h;
  el("size-badge").textContent = `${v.w} × ${v.h}`;

  const fullUrl = `${location.origin}${selected.path}`;
  el("iframe-code").textContent =
    `<iframe src="${fullUrl}" width="${v.w}" height="${v.h}" style="border:0;background:transparent;" allowtransparency="true"></iframe>`;
  el("open-link").href = selected.path;

  try {
    frame.contentWindow.postMessage({ type: "wtp-style-preview", style: v }, "*");
  } catch (_) {}
}

function loadWidgetIntoForm(w) {
  selected = w;
  const st = { ...DEFAULTS, ...(w.style || {}) };
  el("selected-label").textContent = w.label;
  el("selected-path").textContent = w.path;

  el("inp-w").value = w.w;
  el("inp-h").value = w.h;
  el("inp-scale").value = st.scale;
  el("inp-titleScale").value = st.titleScale;
  el("inp-unitScale").value = st.unitScale;
  el("inp-opacity").value = st.opacity;
  el("inp-blur").value = st.blur;
  el("inp-radius").value = st.radius;
  el("inp-accent").value = st.accent;
  el("inp-text").value = st.text;
  el("inp-title").value = st.title || "";
  el("inp-showIcon").checked = st.showIcon !== false;
  el("inp-showBadge").checked = st.showBadge !== false;

  const frame = el("preview-frame");
  frame.onload = () => syncLabelsAndPreview();
  frame.src = w.path;
  renderList();
  syncLabelsAndPreview();
}

function renderList() {
  const container = el("widget-list");
  container.innerHTML = "";
  const groups = new Map();
  for (const w of widgets) {
    if (!groups.has(w.group)) groups.set(w.group, []);
    groups.get(w.group).push(w);
  }
  for (const [group, items] of groups.entries()) {
    const g = document.createElement("div");
    g.className = "list-group";
    g.textContent = group;
    container.appendChild(g);
    for (const w of items) {
      const btn = document.createElement("button");
      btn.className = `list-item${selected && selected.id === w.id ? " active" : ""}`;
      btn.innerHTML = `<span>${w.label.split(" (")[0]}</span><span class="dim">${w.w}×${w.h}</span>`;
      btn.onclick = () => loadWidgetIntoForm(w);
      container.appendChild(btn);
    }
  }
}

async function switchSite(siteId) {
  const res = await fetch("/api/site", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ site_id: siteId }),
  });
  if (res.ok) {
    const data = await res.json();
    toast(`Switched to ${data.site_name}`);
    await fetchWidgets(selected ? selected.id : null);
  } else {
    toast("Site switch failed");
  }
}

async function fetchWidgets(keepSelectedId = null) {
  const res = await fetch("/api/widgets");
  const data = await res.json();
  el("site-saudi").classList.toggle("active", data.site_id === "saudi");
  el("site-uae").classList.toggle("active", data.site_id === "uae");
  widgets = data.widgets;
  const pick =
    widgets.find((w) => w.id === keepSelectedId) ||
    widgets.find((w) => w.id === "tank1") ||
    widgets[0];
  if (pick) loadWidgetIntoForm(pick);
}

async function saveCurrent() {
  if (!selected) return;
  const v = currentFormValues();
  const res = await fetch(`/api/widget-styles/${selected.id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(v),
  });
  if (res.ok) {
    toast(`Saved ${selected.id}`);
    await fetchWidgets(selected.id);
  } else {
    toast("Save failed");
  }
}

async function applyAll() {
  if (!selected) return;
  const v = currentFormValues();
  const res = await fetch("/api/widget-styles/apply-all", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(v),
  });
  if (res.ok) {
    toast("Style applied to all widgets");
    await fetchWidgets(selected.id);
  } else {
    toast("Failed to apply style");
  }
}

async function resetCurrent() {
  if (!selected) return;
  const res = await fetch(`/api/widget-styles/${selected.id}`, { method: "DELETE" });
  if (res.ok) {
    toast(`Reset ${selected.id} to default`);
    await fetchWidgets(selected.id);
  }
}

function copyUrl() {
  if (!selected) return;
  navigator.clipboard.writeText(`${location.origin}${selected.path}`).then(() => toast("Copied URL"));
}

function copyIframe() {
  navigator.clipboard.writeText(el("iframe-code").textContent).then(() => toast("Copied iframe"));
}

for (const id of [
  "inp-w",
  "inp-h",
  "inp-scale",
  "inp-titleScale",
  "inp-unitScale",
  "inp-opacity",
  "inp-blur",
  "inp-radius",
  "inp-accent",
  "inp-text",
  "inp-title",
  "inp-showIcon",
  "inp-showBadge",
]) {
  el(id).addEventListener("input", syncLabelsAndPreview);
  el(id).addEventListener("change", syncLabelsAndPreview);
}

// Mirror top-bar quick controls into the sidebar inputs
for (const [topId, sideId] of [
  ["top-opacity", "inp-opacity"],
  ["top-text", "inp-text"],
  ["top-accent", "inp-accent"],
]) {
  const syncFromTop = () => {
    el(sideId).value = el(topId).value;
    syncLabelsAndPreview();
  };
  el(topId).addEventListener("input", syncFromTop);
  el(topId).addEventListener("change", syncFromTop);
}

fetchWidgets();

