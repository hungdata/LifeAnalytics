const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";
const RING_CIRCUMFERENCE = 175.93;

const CAT_VI = {
  "Coding": "Lập trình",
  "Education": "Học tập",
  "Productivity": "Hiệu suất",
  "Neutral": "Trung tính",
  "Social Media": "Mạng xã hội",
  "Entertainment": "Giải trí",
  "Personal": "Cá nhân",
  "Other": "Khác"
};

const PULSE_BAND_VI = {
  "Very Productive": "Tập trung cao",
  "Productive": "Hiệu quả",
  "Neutral": "Trung tính",
  "Distracted": "Đang phân tán",
  "Chưa ghi nhận": "Chưa có phiên hôm nay"
};

let focusActive = false;
let selectedBlockLevel = 1;

const DEFAULT_DASHBOARD_URL = "http://127.0.0.1:8501";

async function resolveConfig() {
  try {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      const cfg = await chrome.storage.local.get(["backendUrl", "userId", "apiKey", "dashboardUrl"]);
      return {
        backendUrl: String(cfg.backendUrl || DEFAULT_BACKEND_URL).replace(/\/$/, ""),
        userId: String(cfg.userId || "local_user"),
        apiKey: String(cfg.apiKey || ""),
        dashboardUrl: String(cfg.dashboardUrl || DEFAULT_DASHBOARD_URL).replace(/\/$/, "")
      };
    }
  } catch (_) {}
  return { backendUrl: DEFAULT_BACKEND_URL, userId: "local_user", apiKey: "", dashboardUrl: DEFAULT_DASHBOARD_URL };
}

function apiHeaders(apiKey, withJson) {
  const h = {};
  if (withJson) h["Content-Type"] = "application/json";
  if (apiKey) {
    if (apiKey.startsWith("la_dev_") || apiKey.startsWith("la_sess_")) {
      h["Authorization"] = `Bearer ${apiKey}`;
    } else {
      h["X-API-Key"] = apiKey;
    }
  }
  return h;
}

async function initSettingsPanel() {
  const cfg = await resolveConfig();
  const link = document.getElementById("dashboardLink");
  if (link) link.href = cfg.dashboardUrl;
  const backendEl = document.getElementById("cfgBackend");
  const keyEl = document.getElementById("cfgApiKey");
  const dashEl = document.getElementById("cfgDashboard");
  const saveBtn = document.getElementById("cfgSave");
  if (!backendEl || !saveBtn) return;
  backendEl.value = cfg.backendUrl;
  keyEl.value = cfg.apiKey;
  dashEl.value = cfg.dashboardUrl;
  saveBtn.addEventListener("click", async () => {
    const msg = document.getElementById("cfgMsg");
    const backendUrl = backendEl.value.trim().replace(/\/$/, "") || DEFAULT_BACKEND_URL;
    const dashboardUrl = dashEl.value.trim().replace(/\/$/, "") || DEFAULT_DASHBOARD_URL;
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      await chrome.storage.local.set({ backendUrl, apiKey: keyEl.value.trim(), dashboardUrl });
    }
    if (link) link.href = dashboardUrl;
    msg.textContent = "Đã lưu. Đang kiểm tra kết nối...";
    await refreshPopup();
    if (document.getElementById("connDot").classList.contains("online")) {
      msg.textContent = "Kết nối thành công.";
    } else if (document.getElementById("connState").textContent === "Sai mã API Key") {
      msg.textContent = "Sai mã LIFE_API_KEY (HTTP 401).";
    } else {
      msg.textContent = "Chưa kết nối được (máy chủ Render có thể đang khởi động, chờ ~1 phút).";
    }
  });
}

function formatMinutes(sec) {
  const s = Math.max(0, Math.round(sec || 0));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  return h > 0 ? `${h}h ${m % 60}m` : `${m}m`;
}

function applyBadgeStyle(badgeEl, lvl) {
  if (lvl >= 2) {
    badgeEl.style.background = "#EBF3FF";
    badgeEl.style.color = "#1549B8";
  } else if (lvl === 1) {
    badgeEl.style.background = "#E6F9F1";
    badgeEl.style.color = "#08744F";
  } else if (lvl === -1) {
    badgeEl.style.background = "#FEF3C7";
    badgeEl.style.color = "#92400E";
  } else if (lvl <= -2) {
    badgeEl.style.background = "#FFE4E6";
    badgeEl.style.color = "#9F1239";
  } else {
    badgeEl.style.background = "#F1F5F9";
    badgeEl.style.color = "#334155";
  }
}

function syncSegmentHighlight(level, locked = false) {
  document.querySelectorAll("#lvlSeg .seg-btn").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.level) === level);
    btn.disabled = Boolean(locked);
  });
}

function persistFocusCache(ft) {
  try {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local && ft) {
      const rem = Math.max(0, Number(ft.remaining_sec || 0));
      const active = Boolean(ft.is_active) && rem > 0;
      chrome.storage.local.set({
        focustimeCache: {
          is_active: active,
          remaining_sec: active ? rem : 0,
          block_level: Number(ft.block_level || 1),
          blocked_domains: ft.blocked_domains || [],
          expiresAtMs: active ? Date.now() + rem * 1000 : 0
        }
      });
    }
  } catch (_) {}
}

document.querySelectorAll("#lvlSeg .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (focusActive) return;
    selectedBlockLevel = Number(btn.dataset.level || 1);
    syncSegmentHighlight(selectedBlockLevel, false);
  });
});

async function refreshPopup() {
  try {
    const { backendUrl, userId, apiKey } = await resolveConfig();
    const resp = await fetch(`${backendUrl}/api/v1/live/status?user_id=${encodeURIComponent(userId)}`, {
      headers: apiHeaders(apiKey, false)
    });
    if (resp.status === 401) throw new Error("unauthorized");
    if (!resp.ok) throw new Error("Backend error");
    const data = await resp.json();
    const today = data.today || {};

    document.getElementById("connDot").classList.add("online");
    document.getElementById("connState").textContent = "Trực tiếp 2s";

    const totalActive = Number(today.total_active_sec || 0);
    const pulse = Math.round(today.productivity_pulse || 0);
    const bandVi = totalActive <= 0
      ? "Chưa có phiên hôm nay"
      : (PULSE_BAND_VI[today.pulse_band] || today.pulse_band || "Đang đo lường");

    document.getElementById("pulseVal").textContent = String(pulse);
    document.getElementById("pulseBand").textContent = bandVi;
    document.getElementById("focusWorkText").textContent = `Tập trung sâu: ${formatMinutes(today.focus_work_sec)} / 4.0h`;

    const ring = document.getElementById("pulseRing");
    ring.style.strokeDashoffset = String(RING_CIRCUMFERENCE * (1 - Math.min(1, Math.max(0, pulse / 100))));
    ring.style.stroke = totalActive <= 0
      ? "#94A3B8"
      : (pulse >= 75 ? "#0D9F6E" : (pulse >= 60 ? "#1D63ED" : (pulse >= 45 ? "#D97706" : "#E11D48")));

    const goalPct = Math.min(100, ((today.focus_work_sec || 0) / (4 * 3600)) * 100);
    document.getElementById("goalBar").style.width = `${goalPct.toFixed(1)}%`;

    const cur = data.current_activity || {};
    const badgeEl = document.getElementById("liveLevelBadge");
    if (cur.is_tracking) {
      const label = (cur.domain || cur.app_name || "Đang hoạt động").slice(0, 26);
      document.getElementById("liveAppName").textContent = label;
      const lvl = Number(cur.productivity_level || 0);
      const catVi = CAT_VI[cur.category] || cur.category || "Trung tính";
      badgeEl.textContent = cur.is_idle ? "Đang nghỉ" : catVi;
      applyBadgeStyle(badgeEl, cur.is_idle ? 0 : lvl);
    } else {
      document.getElementById("liveAppName").textContent = "Chưa ghi nhận";
      badgeEl.textContent = "Chờ tín hiệu";
      applyBadgeStyle(badgeEl, 0);
    }

    const ft = data.focustime || {};
    persistFocusCache(ft);
    focusActive = Boolean(ft.is_active);
    const btn = document.getElementById("focusTimeBtn");
    if (focusActive) {
      selectedBlockLevel = Number(ft.block_level || 1);
      syncSegmentHighlight(selectedBlockLevel, true);
      btn.textContent = `Dừng Hyper Focus (${formatMinutes(ft.remaining_sec)})`;
      btn.className = "primary-btn stop";
    } else {
      syncSegmentHighlight(selectedBlockLevel, false);
      btn.textContent = "Bật Hyper Focus 30 phút";
      btn.className = "primary-btn";
    }
  } catch (err) {
    document.getElementById("connDot").classList.remove("online");
    document.getElementById("connState").textContent =
      err && err.message === "unauthorized" ? "Sai mã API Key" : "Ngoại tuyến";
  }
}

document.getElementById("focusTimeBtn").addEventListener("click", async () => {
  const { backendUrl, userId, apiKey } = await resolveConfig();
  const path = focusActive ? "/api/v1/focustime/stop" : "/api/v1/focustime/start";
  const body = focusActive
    ? { user_id: userId }
    : { user_id: userId, target_minutes: 30, block_level: selectedBlockLevel };
  try {
    const resp = await fetch(`${backendUrl}${path}`, {
      method: "POST",
      headers: apiHeaders(apiKey, true),
      body: JSON.stringify(body)
    });
    if (resp.ok) {
      const ftNext = await resp.json();
      persistFocusCache(ftNext);
    }
    await refreshPopup();
  } catch (_) {}
});

initSettingsPanel();
refreshPopup();
setInterval(refreshPopup, 2000);
