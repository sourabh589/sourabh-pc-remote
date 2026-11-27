"use strict";

const $ = (id) => document.getElementById(id);

const state = {
  token: "",
  activeTab: "dashboard",
  cwd: "",
  apps: [],
  screenRunning: true,
  screenLoopActive: false,
  screenZoomed: false,
  dragLocked: false,
  monitorTimer: null,
  deferredPrompt: null,
  prefs: {
    sensitivity: 1.8,
    quality: 55,
    interval: 150,
    haptic: true,
  },
};

try {
  state.token = sessionStorage.getItem("pcRemoteToken") || "";
  const savedPrefs = JSON.parse(localStorage.getItem("pcRemotePrefs") || "null");
  if (savedPrefs) Object.assign(state.prefs, savedPrefs);
} catch (_) {}

function savePrefs() {
  try { localStorage.setItem("pcRemotePrefs", JSON.stringify(state.prefs)); } catch (_) {}
}

function haptic(ms = 12) {
  if (state.prefs.haptic && navigator.vibrate) {
    try { navigator.vibrate(ms); } catch (_) {}
  }
}

let toastTimer = null;
function showToast(msg) {
  const el = $("toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 2200);
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (state.token) headers["Authorization"] = "Bearer " + state.token;
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(path, { ...options, headers });
  if (res.status === 401) {
    setConnected(false);
    throw new Error("Session expired. Please reconnect.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Request failed");
  return data;
}

function setConnected(on) {
  $("login-screen").hidden = on;
  $("app-shell").hidden = !on;
  if (!on) {
    state.token = "";
    try { sessionStorage.removeItem("pcRemoteToken"); } catch (_) {}
    stopMonitorLoop();
    state.screenRunning = false;
  } else {
    state.screenRunning = true;
    loadInitialData();
    switchTab("dashboard");
  }
}

// ---------------------------------------------------------------------------
// Login / Logout
// ---------------------------------------------------------------------------
$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const pin = $("pin-input").value.trim();
  $("login-error").textContent = "";
  try {
    const res = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Incorrect PIN");
    state.token = data.token;
    try { sessionStorage.setItem("pcRemoteToken", state.token); } catch (_) {}
    $("pin-input").value = "";
    setConnected(true);
    haptic(20);
  } catch (err) {
    $("login-error").textContent = err.message;
  }
});

async function doLogout() {
  try { await api("/api/logout", { method: "POST" }); } catch (_) {}
  setConnected(false);
}
$("sidebar-logout").addEventListener("click", doLogout);
$("settings-logout").addEventListener("click", doLogout);

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------
const TAB_TITLES = {
  dashboard: "Dashboard",
  screen: "Live Screen",
  touchpad: "Touchpad",
  keyboard: "Keyboard",
  apps: "Applications",
  files: "File Manager",
  monitor: "System Monitor",
  media: "Media & Volume",
  settings: "Settings",
};

function switchTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + tab));
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".bnav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $("topbar-title").textContent = TAB_TITLES[tab] || "Sourabh PC Remote";
  $("more-sheet").hidden = true;

  if (tab === "screen" && state.screenRunning) startScreenLoop(); else stopScreenStream();
  if (tab === "apps") loadApps();
  if (tab === "files") loadFiles(state.cwd);
  if (tab === "monitor" || tab === "dashboard") refreshStats();
  if (tab === "media" || tab === "dashboard") syncVolume();
  if (tab === "monitor") startMonitorLoop();
  else stopMonitorLoop();
}

document.querySelectorAll("[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => { haptic(8); switchTab(btn.dataset.tab); });
});
document.querySelectorAll("[data-goto]").forEach((btn) => {
  btn.addEventListener("click", () => { haptic(8); switchTab(btn.dataset.goto); });
});
document.querySelectorAll("[data-tab-sheet]").forEach((btn) => {
  btn.addEventListener("click", () => { haptic(8); switchTab(btn.dataset.tabSheet); });
});
$("more-menu-btn").addEventListener("click", () => { $("more-sheet").hidden = false; });
$("more-close-btn").addEventListener("click", () => { $("more-sheet").hidden = true; });
$("more-sheet").addEventListener("click", (e) => { if (e.target === $("more-sheet")) $("more-sheet").hidden = true; });

// ---------------------------------------------------------------------------
// Initial Info & Stats
// ---------------------------------------------------------------------------
async function loadInitialData() {
  try {
    const info = await api("/api/info");
    $("topbar-host").textContent = `${info.hostname} · ${info.ip}:${info.port}`;
    $("dash-hostname").textContent = info.hostname;
    $("dash-endpoint").textContent = `http://${info.ip}:${info.port} · ${info.os}`;
    $("info-host").textContent = info.hostname;
    $("info-ip").textContent = `${info.ip}:${info.port}`;
    $("info-os").textContent = info.os;
    $("info-share").textContent = info.share_dir;
  } catch (_) {}
  refreshStats();
  syncVolume();
}

async function refreshStats() {
  try {
    const s = await api("/api/system/stats");
    const cpu = s.cpu_percent ?? 0;
    const ram = s.ram?.percent ?? 0;
    const disk = s.disk?.percent ?? 0;
    const batPct = s.battery ? s.battery.percent : null;

    $("dash-cpu").textContent = cpu + "%";
    $("dash-cpu-bar").style.width = cpu + "%";
    $("dash-ram").textContent = ram + "%";
    $("dash-ram-bar").style.width = ram + "%";
    $("dash-disk").textContent = disk + "%";
    $("dash-disk-bar").style.width = disk + "%";
    $("dash-bat").textContent = batPct !== null ? `${batPct}%${s.battery.plugged ? " ⚡" : ""}` : "AC Power";
    $("dash-bat-bar").style.width = (batPct ?? 100) + "%";

    $("mon-cpu").textContent = cpu + "%";
    $("mon-cores").textContent = `${s.cpu_cores} logical cores`;
    $("mon-cpu-bar").style.width = cpu + "%";
    $("mon-ram").textContent = ram + "%";
    $("mon-ram-detail").textContent = `${s.ram.used_gb} / ${s.ram.total_gb} GB`;
    $("mon-ram-bar").style.width = ram + "%";
    $("mon-disk").textContent = disk + "%";
    $("mon-disk-detail").textContent = `${s.disk.used_gb} / ${s.disk.total_gb} GB`;
    $("mon-disk-bar").style.width = disk + "%";
    $("mon-bat").textContent = batPct !== null ? `${batPct}%${s.battery.plugged ? " (Charging)" : ""}` : "AC / Desktop";
    $("mon-bat-bar").style.width = (batPct ?? 100) + "%";
    const hrs = Math.floor((s.uptime_sec || 0) / 3600);
    const mins = Math.floor(((s.uptime_sec || 0) % 3600) / 60);
    $("mon-uptime").textContent = `Uptime: ${hrs}h ${mins}m`;
  } catch (_) {}
}

function startMonitorLoop() {
  stopMonitorLoop();
  if ($("mon-auto").checked) {
    state.monitorTimer = setInterval(refreshStats, 2000);
  }
}
function stopMonitorLoop() {
  if (state.monitorTimer) {
    clearInterval(state.monitorTimer);
    state.monitorTimer = null;
  }
}
$("mon-refresh-btn").addEventListener("click", refreshStats);
$("mon-auto").addEventListener("change", () => {
  if ($("mon-auto").checked) startMonitorLoop();
  else stopMonitorLoop();
});

// ---------------------------------------------------------------------------
// Mouse, Keyboard, Media & Volume Bindings
// ---------------------------------------------------------------------------
function fire(path, body = {}) {
  haptic(10);
  return api(path, { method: "POST", body: JSON.stringify(body) }).catch((e) => showToast(e.message));
}

document.querySelectorAll("[data-click]").forEach((b) => {
  b.addEventListener("click", () => fire("/api/mouse/click", { button: b.dataset.click }));
});
document.querySelectorAll("[data-scroll]").forEach((b) => {
  b.addEventListener("click", () => fire("/api/mouse/scroll", { amount: Number(b.dataset.scroll) }));
});
document.querySelectorAll("[data-key]").forEach((b) => {
  b.addEventListener("click", () => fire("/api/keyboard/key", { key: b.dataset.key }));
});
document.querySelectorAll("[data-hotkey]").forEach((b) => {
  b.addEventListener("click", () => fire("/api/keyboard/hotkey", { keys: b.dataset.hotkey.split(",") }));
});
document.querySelectorAll("[data-media]").forEach((b) => {
  b.addEventListener("click", () => fire("/api/media/" + b.dataset.media));
});
document.querySelectorAll("[data-volume]").forEach((b) => {
  b.addEventListener("click", async () => {
    haptic(10);
    try {
      const r = await api("/api/volume/" + b.dataset.volume, { method: "POST" });
      if (typeof r.level === "number") updateVolumeUI(r.level, r.muted);
    } catch (e) { showToast(e.message); }
  });
});

$("dbl-click-btn").addEventListener("click", () => fire("/api/mouse/double-click", { button: "left" }));
$("drag-lock-btn").addEventListener("click", async () => {
  state.dragLocked = !state.dragLocked;
  $("drag-lock-btn").textContent = state.dragLocked ? "Drag: ON" : "Drag: Off";
  $("drag-lock-btn").classList.toggle("btn-primary", state.dragLocked);
  await fire(state.dragLocked ? "/api/mouse/down" : "/api/mouse/up", { button: "left" });
});

function sendTyped(inputEl) {
  const text = inputEl.value;
  if (!text) return;
  fire("/api/keyboard/type", { text });
  inputEl.value = "";
}
$("dash-type-send").addEventListener("click", () => sendTyped($("dash-type-input")));
$("dash-type-input").addEventListener("keydown", (e) => { if (e.key === "Enter") sendTyped($("dash-type-input")); });
$("kb-send-btn").addEventListener("click", () => sendTyped($("kb-text-input")));
$("kb-text-input").addEventListener("keydown", (e) => { if (e.key === "Enter") sendTyped($("kb-text-input")); });

// Volume Sliders (Pycaw)
function updateVolumeUI(level, muted) {
  $("dash-vol-slider").value = level;
  $("media-vol-slider").value = level;
  const label = muted ? `${level}% (Muted)` : `${level}%`;
  $("dash-vol-label").textContent = label;
  $("media-vol-badge").textContent = label;
}

async function syncVolume() {
  try {
    const v = await api("/api/volume/status");
    if (typeof v.level === "number") updateVolumeUI(v.level, v.muted);
    else {
      $("dash-vol-label").textContent = "Step Mode";
      $("media-vol-badge").textContent = "Step Mode";
    }
  } catch (_) {}
}
$("media-sync-btn").addEventListener("click", syncVolume);

let volTimer = null;
function onVolumeInput(val) {
  updateVolumeUI(val, false);
  clearTimeout(volTimer);
  volTimer = setTimeout(() => {
    api("/api/volume/set", { method: "POST", body: JSON.stringify({ level: Number(val) }) })
      .catch((e) => showToast(e.message));
  }, 80);
}
$("dash-vol-slider").addEventListener("input", (e) => onVolumeInput(e.target.value));
$("media-vol-slider").addEventListener("input", (e) => onVolumeInput(e.target.value));

// ---------------------------------------------------------------------------
// Touchpad Gesture Engine
// ---------------------------------------------------------------------------
const pad = $("touchpad");
let lastTouch = null;
let accumX = 0, accumY = 0, accumScroll = 0;
let touchMoved = false, touchStartTime = 0, touchFingers = 0;

setInterval(() => {
  if (!state.token || state.activeTab !== "touchpad") return;
  if (Math.abs(accumX) >= 1 || Math.abs(accumY) >= 1) {
    const dx = accumX, dy = accumY;
    accumX = 0; accumY = 0;
    api("/api/mouse/move", { method: "POST", body: JSON.stringify({ dx, dy }) }).catch(() => {});
  }
  if (Math.abs(accumScroll) >= 1) {
    const amount = Math.round(accumScroll);
    accumScroll = 0;
    api("/api/mouse/scroll", { method: "POST", body: JSON.stringify({ amount }) }).catch(() => {});
  }
}, 28);

pad.addEventListener("touchstart", (e) => {
  e.preventDefault();
  touchFingers = e.touches.length;
  touchMoved = false;
  touchStartTime = Date.now();
  lastTouch = { x: e.touches[0].clientX, y: e.touches[0].clientY };
}, { passive: false });

pad.addEventListener("touchmove", (e) => {
  e.preventDefault();
  if (!lastTouch) return;
  const t = e.touches[0];
  const mx = t.clientX - lastTouch.x;
  const my = t.clientY - lastTouch.y;
  if (Math.abs(mx) + Math.abs(my) > 1.2) touchMoved = true;
  if (e.touches.length >= 2) {
    accumScroll += -my / 8;
  } else {
    accumX += mx * state.prefs.sensitivity;
    accumY += my * state.prefs.sensitivity;
  }
  lastTouch = { x: t.clientX, y: t.clientY };
}, { passive: false });

pad.addEventListener("touchend", (e) => {
  if (!touchMoved && Date.now() - touchStartTime < 260 && e.touches.length === 0) {
    fire("/api/mouse/click", { button: touchFingers >= 2 ? "right" : "left" });
  }
  if (e.touches.length === 0) lastTouch = null;
});

// Desktop mouse fallback on touchpad
let mouseDownPad = false;
pad.addEventListener("mousedown", (e) => {
  mouseDownPad = true;
  touchMoved = false;
  lastTouch = { x: e.clientX, y: e.clientY };
});
window.addEventListener("mousemove", (e) => {
  if (!mouseDownPad || !lastTouch) return;
  const mx = e.clientX - lastTouch.x;
  const my = e.clientY - lastTouch.y;
  if (Math.abs(mx) + Math.abs(my) > 1) touchMoved = true;
  accumX += mx * state.prefs.sensitivity;
  accumY += my * state.prefs.sensitivity;
  lastTouch = { x: e.clientX, y: e.clientY };
});
window.addEventListener("mouseup", () => {
  if (mouseDownPad && !touchMoved) fire("/api/mouse/click", { button: "left" });
  mouseDownPad = false;
});

// ---------------------------------------------------------------------------
// Live Screen Mirroring (Ultra-Low Latency MJPEG + Frame Fallback)
// ---------------------------------------------------------------------------
function stopScreenStream() {
  state.screenLoopActive = false;
  const img = $("screen-img");
  if (img && img.src && img.src.includes("/api/screen/")) {
    img.removeAttribute("src");
  }
}

function startScreenLoop() {
  if (!state.screenRunning || state.activeTab !== "screen" || !state.token) return;
  const img = $("screen-img");
  $("screen-hint").hidden = false;
  $("screen-hint").textContent = "Streaming live display...";
  img.onload = () => { $("screen-hint").hidden = true; };
  img.onerror = () => {
    if (!state.screenRunning || state.activeTab !== "screen") return;
    $("screen-hint").hidden = false;
    $("screen-hint").textContent = "Reconnecting stream...";
    setTimeout(() => {
      if (state.screenRunning && state.activeTab === "screen") {
        img.src = `/api/screen/frame?quality=${state.prefs.quality}&token=${encodeURIComponent(state.token)}&t=${Date.now()}`;
      }
    }, 600);
  };
  const fpsInterval = Math.max(30, Math.min(250, Number(state.prefs.interval) || 45));
  img.src = `/api/screen/mjpeg?quality=${state.prefs.quality}&interval_ms=${fpsInterval}&token=${encodeURIComponent(state.token)}&t=${Date.now()}`;
}

$("screen-toggle").addEventListener("click", () => {
  state.screenRunning = !state.screenRunning;
  $("screen-toggle").textContent = state.screenRunning ? "⏸ Pause Stream" : "▶ Resume Stream";
  if (state.screenRunning) startScreenLoop();
  else stopScreenStream();
});

$("screen-refresh-btn").addEventListener("click", () => {
  stopScreenStream();
  startScreenLoop();
});

$("screen-zoom-btn").addEventListener("click", () => {
  state.screenZoomed = !state.screenZoomed;
  $("screen-stage").classList.toggle("zoomed", state.screenZoomed);
  $("screen-zoom-btn").textContent = state.screenZoomed ? "🔍 1:1" : "🔍 Fit";
});

let screenTapStart = null;
$("screen-img").addEventListener("pointerdown", (e) => {
  screenTapStart = { x: e.clientX, y: e.clientY, t: Date.now() };
});
$("screen-img").addEventListener("pointerup", (e) => {
  if (!screenTapStart) return;
  const moved = Math.hypot(e.clientX - screenTapStart.x, e.clientY - screenTapStart.y);
  screenTapStart = null;
  if (moved > 12) return;
  const rect = e.target.getBoundingClientRect();
  const x_ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  const y_ratio = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
  const mode = $("screen-tap-mode").value;
  fire("/api/screen/click", {
    x_ratio,
    y_ratio,
    button: mode === "right" ? "right" : "left",
    double: mode === "double",
  });
});

// ---------------------------------------------------------------------------
// Applications Launcher
// ---------------------------------------------------------------------------
async function loadApps() {
  try {
    const res = await api("/api/apps");
    state.apps = res.apps || [];
    renderApps();
  } catch (e) { showToast(e.message); }
}

const APP_SVGS = {
  whatsapp: { bg: "rgba(37, 211, 102, 0.14)", color: "#25d366", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>' },
  chrome: { bg: "rgba(59, 130, 246, 0.14)", color: "#60a5fa", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/><line x1="21.17" y1="8" x2="12" y2="8"/><line x1="3.95" y1="6.06" x2="8.54" y2="14"/><line x1="10.88" y1="21.94" x2="15.46" y2="14"/></svg>' },
  youtube: { bg: "rgba(239, 68, 68, 0.15)", color: "#f87171", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="20" height="14" rx="4"/><polygon points="10 9 16 12 10 15 10 9" fill="currentColor" stroke="none"/></svg>' },
  chatgpt: { bg: "rgba(16, 185, 129, 0.14)", color: "#34d399", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l3.5 2v4l3.5 2-1.5 3.5-3.5-2V16l-2 3.5L8.5 17v-4L5 11l1.5-3.5 3.5 2V5z"/><circle cx="12" cy="11.5" r="2"/></svg>' },
  gemini: { bg: "rgba(99, 102, 241, 0.16)", color: "#818cf8", svg: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2C12.8 7.2 16.8 11.2 22 12C16.8 12.8 12.8 16.8 12 22C11.2 16.8 7.2 12.8 2 12C7.2 11.2 11.2 7.2 12 2Z"/></svg>' },
  claude: { bg: "rgba(245, 158, 11, 0.15)", color: "#fbbf24", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 3v18M4.5 7.5l15 9M19.5 7.5l-15 9M3 12h18"/></svg>' },
  canva: { bg: "rgba(6, 182, 212, 0.15)", color: "#22d3ee", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M15 9.5a3.5 3.5 0 1 0 0 5"/></svg>' },
  explorer: { bg: "rgba(251, 191, 36, 0.14)", color: "#fbbf24", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>' },
  pcremote_dir: { bg: "rgba(99, 102, 241, 0.16)", color: "#a5b4fc", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 11v5m0 0-2-2m2 2 2-2"/></svg>' },
  notepad: { bg: "rgba(56, 189, 248, 0.14)", color: "#38bdf8", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>' },
  calc: { bg: "rgba(148, 163, 184, 0.14)", color: "#cbd5e1", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2" width="16" height="20" rx="2"/><line x1="8" y1="6" x2="16" y2="6"/><line x1="8" y1="11" x2="8.01" y2="11"/><line x1="12" y1="11" x2="12.01" y2="11"/><line x1="16" y1="11" x2="16.01" y2="11"/><line x1="8" y1="15" x2="8.01" y2="15"/><line x1="12" y1="15" x2="12.01" y2="15"/><line x1="16" y1="15" x2="16.01" y2="15"/></svg>' },
  taskmgr: { bg: "rgba(52, 211, 153, 0.14)", color: "#34d399", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>' },
  settings: { bg: "rgba(148, 163, 184, 0.14)", color: "#cbd5e1", svg: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.09a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.09a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>' },
};

function renderApps() {
  const q = ($("app-search").value || "").toLowerCase().trim();
  const grid = $("apps-grid");
  grid.textContent = "";
  const list = state.apps.filter((a) => !q || a.name.toLowerCase().includes(q));
  if (!list.length) {
    grid.innerHTML = '<div class="muted">No matching shortcuts found.</div>';
    return;
  }
  list.forEach((a) => {
    const tile = document.createElement("div");
    tile.className = "app-tile";
    const meta = APP_SVGS[a.id];
    if (meta) {
      tile.innerHTML = `<span class="app-ico-badge" style="background:${meta.bg};color:${meta.color}">${meta.svg}</span><span class="app-name"></span>`;
    } else {
      tile.innerHTML = `<span class="app-ico-badge"><span class="app-ico"></span></span><span class="app-name"></span>`;
      tile.querySelector(".app-ico").textContent = a.icon || "🚀";
    }
    tile.querySelector(".app-name").textContent = a.name;
    tile.addEventListener("click", () => {
      fire("/api/apps/launch", { id: a.id }).then(() => showToast("Launched " + a.name));
    });
    if (!a.builtin) {
      const del = document.createElement("button");
      del.className = "app-del";
      del.textContent = "✕";
      del.title = "Delete shortcut";
      del.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await api("/api/apps/" + encodeURIComponent(a.id), { method: "DELETE" });
        loadApps();
      });
      tile.appendChild(del);
    }
    grid.appendChild(tile);
  });
}
$("app-search").addEventListener("input", renderApps);

$("add-app-open").addEventListener("click", () => {
  openModal(
    "Add Custom Shortcut",
    `<div class="modal-fields">
      <input id="new-app-name" type="text" placeholder="App Name (e.g. VS Code)">
      <input id="new-app-icon" type="text" placeholder="Emoji Icon (e.g. 💻)" value="🚀">
      <input id="new-app-target" type="text" placeholder="Command, Path, or URL (e.g. code)">
    </div>`,
    async () => {
      const name = $("new-app-name").value.trim();
      const icon = $("new-app-icon").value.trim() || "🚀";
      const target = $("new-app-target").value.trim();
      if (!name || !target) return showToast("Name and target are required.");
      await api("/api/apps/add", { method: "POST", body: JSON.stringify({ name, icon, target }) });
      showToast("Shortcut added");
      loadApps();
    }
  );
});

// ---------------------------------------------------------------------------
// File Manager
// ---------------------------------------------------------------------------
function fmtSize(bytes) {
  if (bytes >= 1048576) return (bytes / 1048576).toFixed(1) + " MB";
  return Math.max(1, Math.round(bytes / 1024)) + " KB";
}

async function loadFiles(path = "") {
  try {
    const res = await api("/api/files/list?path=" + encodeURIComponent(path));
    state.cwd = res.cwd || "";
    $("file-cwd").textContent = state.cwd ? `~/PCRemote/${state.cwd}` : "~/PCRemote";
    const list = $("file-list");
    list.textContent = "";
    if (!res.items.length) {
      list.innerHTML = '<div class="card muted">This folder is empty. Upload files from your phone or place them in ~/PCRemote on your PC.</div>';
      return;
    }
    res.items.forEach((item) => {
      const row = document.createElement("div");
      row.className = "file-row";
      const meta = document.createElement("div");
      meta.className = "file-meta";
      meta.innerHTML = `<div class="file-name"></div><div class="file-sub"></div>`;
      meta.querySelector(".file-name").textContent = (item.is_dir ? "📁 " : "📄 ") + item.name;
      meta.querySelector(".file-sub").textContent = item.is_dir ? "Folder" : fmtSize(item.size);
      if (item.is_dir) {
        meta.style.cursor = "pointer";
        meta.addEventListener("click", () => loadFiles(item.path));
      }

      const actions = document.createElement("div");
      actions.className = "file-actions";
      if (!item.is_dir) {
        const dl = document.createElement("a");
        dl.className = "btn btn-secondary btn-xs";
        dl.textContent = "⬇";
        dl.title = "Download";
        dl.href = `/api/files/download?path=${encodeURIComponent(item.path)}&token=${encodeURIComponent(state.token)}`;
        dl.setAttribute("download", item.name);
        actions.appendChild(dl);

        const openBtn = document.createElement("button");
        openBtn.className = "btn btn-secondary btn-xs";
        openBtn.textContent = "PC";
        openBtn.title = "Open on PC";
        openBtn.addEventListener("click", () => fire("/api/files/open", { path: item.path }).then(() => showToast("Opened on PC")));
        actions.appendChild(openBtn);
      }
      const delBtn = document.createElement("button");
      delBtn.className = "btn btn-danger-soft btn-xs";
      delBtn.textContent = "🗑";
      delBtn.addEventListener("click", () => {
        openModal("Delete Item", `<p class="muted">Delete <strong>${item.name}</strong> from PC?</p>`, async () => {
          await api("/api/files/delete", { method: "POST", body: JSON.stringify({ path: item.path }) });
          loadFiles(state.cwd);
        });
      });
      actions.appendChild(delBtn);

      row.append(meta, actions);
      list.appendChild(row);
    });
  } catch (e) { showToast(e.message); }
}

$("file-refresh-btn").addEventListener("click", () => loadFiles(state.cwd));
$("file-up-btn").addEventListener("click", () => {
  if (!state.cwd) return;
  const parts = state.cwd.split("/");
  parts.pop();
  loadFiles(parts.join("/"));
});
$("file-upload-btn").addEventListener("click", () => $("file-upload-input").click());
$("file-upload-input").addEventListener("change", (e) => {
  const files = e.target.files;
  if (!files || !files.length) return;
  const form = new FormData();
  form.append("path", state.cwd);
  for (const f of files) form.append("files", f);

  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/files/upload");
  xhr.setRequestHeader("Authorization", "Bearer " + state.token);
  xhr.upload.onprogress = (ev) => {
    if (ev.lengthComputable) {
      $("file-upload-status").textContent = `Uploading... ${Math.round((ev.loaded * 100) / ev.total)}%`;
    }
  };
  xhr.onload = () => {
    $("file-upload-status").textContent = "";
    $("file-upload-input").value = "";
    if (xhr.status >= 200 && xhr.status < 300) {
      showToast("Upload complete");
      loadFiles(state.cwd);
    } else {
      showToast("Upload failed");
    }
  };
  xhr.onerror = () => { $("file-upload-status").textContent = ""; showToast("Upload error"); };
  xhr.send(form);
});

$("file-mkdir-btn").addEventListener("click", () => {
  openModal("Create Folder", `<input id="mkdir-name" type="text" placeholder="Folder name">`, async () => {
    const name = $("mkdir-name").value.trim();
    if (!name) return;
    await api("/api/files/mkdir", { method: "POST", body: JSON.stringify({ path: state.cwd, name }) });
    loadFiles(state.cwd);
  });
});

// ---------------------------------------------------------------------------
// Power & Modals
// ---------------------------------------------------------------------------
document.querySelectorAll("[data-power]").forEach((b) => {
  b.addEventListener("click", () => fire("/api/system/power", { action: b.dataset.power }).then(() => showToast("Sent " + b.dataset.power)));
});
document.querySelectorAll("[data-power-confirm]").forEach((b) => {
  b.addEventListener("click", () => {
    const act = b.dataset.powerConfirm;
    openModal("Confirm Power Action", `<p class="muted">Are you sure you want to <strong>${act}</strong> your PC?</p>`, () => {
      return fire("/api/system/power", { action: act });
    });
  });
});

let modalAction = null;
function openModal(title, html, onConfirm) {
  $("modal-title").textContent = title;
  $("modal-body").innerHTML = html;
  modalAction = onConfirm;
  $("modal-backdrop").hidden = false;
}
$("modal-cancel").addEventListener("click", () => { $("modal-backdrop").hidden = true; });
$("modal-confirm").addEventListener("click", async () => {
  $("modal-backdrop").hidden = true;
  if (modalAction) {
    try { await modalAction(); } catch (e) { showToast(e.message); }
  }
});

// ---------------------------------------------------------------------------
// Settings & PWA Install
// ---------------------------------------------------------------------------
$("set-sens").value = state.prefs.sensitivity;
$("set-sens-val").textContent = state.prefs.sensitivity + "x";
$("set-quality").value = String(state.prefs.quality);
$("set-interval").value = String(state.prefs.interval);
$("set-haptic").checked = state.prefs.haptic;

$("set-sens").addEventListener("input", (e) => {
  state.prefs.sensitivity = Number(e.target.value);
  $("set-sens-val").textContent = state.prefs.sensitivity.toFixed(1) + "x";
  savePrefs();
});
$("set-quality").addEventListener("change", (e) => { state.prefs.quality = Number(e.target.value); savePrefs(); });
$("set-interval").addEventListener("change", (e) => { state.prefs.interval = Number(e.target.value); savePrefs(); });
$("set-haptic").addEventListener("change", (e) => { state.prefs.haptic = e.target.checked; savePrefs(); });

window.addEventListener("beforeinstallprompt", (e) => {
  e.preventDefault();
  state.deferredPrompt = e;
  $("install-pwa-btn").hidden = false;
});

$("install-pwa-btn").addEventListener("click", async () => {
  if (!state.deferredPrompt) return;
  state.deferredPrompt.prompt();
  await state.deferredPrompt.userChoice;
  state.deferredPrompt = null;
  $("install-pwa-btn").hidden = true;
});

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

if (state.token) {
  setConnected(true);
}
