const BACKEND_URL = "http://127.0.0.1:8000";
let focusActive = false;

function formatMinutes(sec) {
  if (sec < 60) return `${Math.round(sec)}s`;
  const m = Math.floor(sec / 60);
  const h = Math.floor(m / 60);
  return h > 0 ? `${h}h ${m % 60}m` : `${m}m`;
}

async function refreshPopup() {
  try {
    const resp = await fetch(`${BACKEND_URL}/api/v1/live/status?user_id=local_user`);
    if (!resp.ok) throw new Error("Backend error");
    const data = await resp.json();

    document.getElementById("connState").textContent = "🟢 Live";
    document.getElementById("pulseVal").textContent = Math.round(data.today.productivity_pulse);
    document.getElementById("pulseBand").textContent = `Productivity Pulse · ${data.today.pulse_band}`;
    document.getElementById("focusWorkText").textContent = `${formatMinutes(data.today.focus_work_sec)} / 4h`;

    const cur = data.current_activity;
    if (cur && cur.is_tracking) {
      const label = (cur.domain || cur.app_name || "Active").slice(0, 22);
      document.getElementById("liveAppName").textContent = label;
      const lvl = cur.productivity_level;
      document.getElementById("liveLevelBadge").textContent = lvl > 0 ? `+${lvl}` : `${lvl}`;
    }

    focusActive = Boolean(data.focustime && data.focustime.is_active);
    const btn = document.getElementById("focusTimeBtn");
    if (focusActive) {
      btn.textContent = `⏹ Stop FocusTime (${formatMinutes(data.focustime.remaining_sec)})`;
      btn.className = "stop";
    } else {
      btn.textContent = "⚡ Start 30m FocusTime";
      btn.className = "";
    }
  } catch (_) {
    document.getElementById("connState").textContent = "⚪ Offline";
  }
}

document.getElementById("focusTimeBtn").addEventListener("click", async () => {
  const path = focusActive ? "/api/v1/focustime/stop" : "/api/v1/focustime/start";
  const body = focusActive
    ? { user_id: "local_user" }
    : { user_id: "local_user", target_minutes: 30 };
  try {
    await fetch(`${BACKEND_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    await refreshPopup();
  } catch (_) {}
});

refreshPopup();
setInterval(refreshPopup, 2000);
