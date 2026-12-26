let toastTimer = null;

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2000);
}

function setBackdrop(mode) {
  document.body.classList.remove("bg-check", "bg-dark");
  if (mode === "check") document.body.classList.add("bg-check");
  if (mode === "dark") document.body.classList.add("bg-dark");

  document.getElementById("btn-bg-scene").classList.toggle("active", mode === "scene");
  document.getElementById("btn-bg-check").classList.toggle("active", mode === "check");
  document.getElementById("btn-bg-dark").classList.toggle("active", mode === "dark");
}

function copyText(text, label) {
  navigator.clipboard.writeText(text).then(() => toast(`Copied ${label}`));
}

async function switchSite(siteId) {
  try {
    const res = await fetch("/api/site", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ site_id: siteId }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed");
    toast(`Switched to ${data.site_name}`);
    await init();
  } catch (err) {
    toast(`Error: ${err.message}`);
  }
}

async function init() {
  const res = await fetch("/api/widgets");
  const data = await res.json();

  document.getElementById("btn-site-saudi").classList.toggle("active", data.site_id === "saudi");
  document.getElementById("btn-site-uae").classList.toggle("active", data.site_id === "uae");

  document.getElementById("site-name").textContent = `${data.site_name} — Transparent Widgets`;
  document.getElementById("site-meta").textContent =
    `${data.widgets.length} standalone overlay routes · Site: ${data.site_id.toUpperCase()} · Transparent background by default`;

  const groups = new Map();
  for (const w of data.widgets) {
    if (!groups.has(w.group)) groups.set(w.group, []);
    groups.get(w.group).push(w);
  }

  const container = document.getElementById("groups-container");
  container.innerHTML = "";

  for (const [groupName, items] of groups.entries()) {
    const section = document.createElement("section");
    section.className = "group";
    section.innerHTML = `<h2 class="group-title">${groupName}</h2>`;
    const grid = document.createElement("div");
    grid.className = "widget-grid";

    for (const w of items) {
      const fullUrl = `${location.origin}${w.path}`;
      const iframeCode = `<iframe src="${fullUrl}" width="${w.w}" height="${w.h}" style="border:0;background:transparent;" allowtransparency="true"></iframe>`;
      const card = document.createElement("article");
      card.className = "hub-card";
      card.innerHTML = `
        <div class="preview-stage">
          <iframe src="${w.path}" width="${w.w}" height="${w.h}" allowtransparency="true" loading="lazy"></iframe>
        </div>
        <div class="hub-card-foot">
          <div class="hub-card-title">
            <span>${w.label}</span>
            <span style="font-size:0.7rem;color:#94a3b8;">${w.w}×${w.h}</span>
          </div>
          <div class="route-code">${w.path}</div>
          <div class="card-actions">
            <button class="mini-btn" onclick='copyText(${JSON.stringify(fullUrl)}, "URL")'>Copy URL</button>
            <button class="mini-btn" onclick='copyText(${JSON.stringify(iframeCode)}, "iframe")'>Copy iframe</button>
            <a class="mini-btn" href="${w.path}" target="_blank">Open ↗</a>
          </div>
        </div>
      `;
      grid.appendChild(card);
    }

    section.appendChild(grid);
    container.appendChild(section);
  }
}

init();
