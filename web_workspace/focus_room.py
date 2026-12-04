"""
Zero-Install Browser Focus Room & Telemetry Component (`Page Visibility API`).

Tracks real study sessions directly inside Chrome / Safari / Edge / Firefox with zero
desktop or mobile app installation:
- `document.addEventListener('visibilitychange', ...)` detects exact tab switches
- `window.addEventListener('blur' / 'focus', ...)` tracks window focus loss
- Passive Reading Mode toggle preserves academic lecture / PDF reading intervals
- 1-Click POST to FastAPI `/api/v1/events/ingest` or JSON session export
"""

from __future__ import annotations

import html
from datetime import datetime, timezone
from typing import Any

ALLOWED_WEB_CATEGORIES = {
    "Coding",
    "Education",
    "Productivity",
    "Social Media",
    "Entertainment",
    "Personal",
    "Other",
}


def validate_focus_session_payload(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a browser Focus Room telemetry payload."""
    title = str(data.get("task_title") or data.get("title") or "").strip()
    if not title:
        raise ValueError("task_title must not be empty")

    category = str(data.get("category") or "Education").strip()
    if category not in ALLOWED_WEB_CATEGORIES:
        category = "Other"

    active_sec = float(data.get("active_duration_sec", 0.0))
    hidden_sec = float(data.get("hidden_duration_sec", 0.0))
    tab_switches = int(data.get("tab_switches", 0))
    if active_sec < 0 or hidden_sec < 0 or tab_switches < 0:
        raise ValueError("Durations and tab_switches must be non-negative")

    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "task_title": title[:200],
        "category": category,
        "active_duration_sec": round(active_sec, 2),
        "hidden_duration_sec": round(hidden_sec, 2),
        "tab_switches": tab_switches,
        "is_passive_reading": bool(data.get("is_passive_reading", False)),
        "start_ts": str(data.get("start_ts") or now_iso),
        "end_ts": str(data.get("end_ts") or now_iso),
        "source": "web_focus_room",
    }


def build_focus_room_html(
    task_title: str = "Ôn tập Cấu trúc Dữ liệu & Giải thuật",
    category: str = "Education",
    target_minutes: int = 25,
    backend_url: str = "",
) -> str:
    """
    Build a self-contained HTML5/CSS/JS Live Web Focus Timer component embeddable
    inside Streamlit (`st.components.v1.html`) or any standard Web page.
    """
    safe_title = html.escape(task_title.strip() or "Phiên học tập trung")
    safe_cat = html.escape(category if category in ALLOWED_WEB_CATEGORIES else "Education")
    safe_mins = max(1, min(int(target_minutes), 180))
    safe_backend = html.escape(backend_url.rstrip("/"))

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<style>
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    margin: 0;
    padding: 16px;
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
    color: #f8fafc;
    border-radius: 14px;
  }}
  .room-card {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  .header-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }}
  .badge {{
    background: #2563eb;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
  }}
  .timer-display {{
    font-size: 44px;
    font-weight: 800;
    letter-spacing: 2px;
    text-align: center;
    color: #38bdf8;
    margin: 6px 0;
  }}
  .metrics-grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
    text-align: center;
  }}
  .metric-box {{
    background: rgba(255, 255, 255, 0.07);
    padding: 10px;
    border-radius: 10px;
  }}
  .metric-val {{
    font-size: 20px;
    font-weight: 700;
    color: #fbbf24;
  }}
  .metric-lbl {{
    font-size: 12px;
    color: #cbd5e1;
  }}
  .btn-row {{
    display: flex;
    gap: 10px;
    justify-content: center;
    flex-wrap: wrap;
  }}
  button {{
    border: none;
    border-radius: 8px;
    padding: 9px 16px;
    font-weight: 600;
    cursor: pointer;
    font-size: 13px;
  }}
  .btn-start {{ background: #10b981; color: #052e16; }}
  .btn-pause {{ background: #f59e0b; color: #451a03; }}
  .btn-sync  {{ background: #3b82f6; color: #ffffff; }}
  .status-line {{
    font-size: 12px;
    color: #94a3b8;
    text-align: center;
  }}
</style>
</head>
<body>
<div class="room-card" data-backend="{safe_backend}">
  <div class="header-row">
    <div><strong>🎯 Mục tiêu:</strong> <span id="taskTitle">{safe_title}</span></div>
    <span class="badge">{safe_cat} · {safe_mins} phút</span>
  </div>

  <div class="timer-display" id="clockDisplay">{safe_mins:02d}:00</div>

  <div class="metrics-grid">
    <div class="metric-box">
      <div class="metric-val" id="activeSecVal">0s</div>
      <div class="metric-lbl">Giây Tập Trung Thực</div>
    </div>
    <div class="metric-box">
      <div class="metric-val" id="tabSwitchVal">0</div>
      <div class="metric-lbl">Số Lần Rời Tab</div>
    </div>
    <div class="metric-box">
      <div class="metric-val" id="awaySecVal">0s</div>
      <div class="metric-lbl">Giây Khuất Tab</div>
    </div>
  </div>

  <div class="btn-row">
    <button class="btn-start" onclick="startSession()">▶ Bắt đầu Phiên</button>
    <button class="btn-pause" onclick="pauseSession()">⏸ Tạm dừng</button>
    <label style="display:flex;align-items:center;gap:5px;font-size:12px;">
      <input type="checkbox" id="passiveToggle" /> Chế độ Đọc tài liệu / Xem bài giảng
    </label>
    <button class="btn-sync" onclick="copyOrSyncSession()">📋 Sao chép JSON / Đồng bộ API</button>
  </div>
  <div class="status-line" id="statusLine">
    Trình duyệt tự động đếm số lần chuyển tab qua chuẩn W3C Page Visibility API (Zero Install).
  </div>
</div>

<script>
  let running = false;
  let remainingSec = {safe_mins * 60};
  let activeSec = 0;
  let hiddenSec = 0;
  let tabSwitches = 0;
  let hiddenStartedAt = null;
  let sessionStartIso = null;
  const backendUrl = "{safe_backend}" || "http://127.0.0.1:8000";
  const targetMinutes = {safe_mins};

  function fmtClock(sec) {{
    const m = Math.floor(Math.max(0, sec) / 60);
    const s = Math.floor(Math.max(0, sec) % 60);
    return String(m).padStart(2, '0') + ':' + String(s).padStart(2, '0');
  }}

  function refreshUI() {{
    document.getElementById('clockDisplay').textContent = fmtClock(remainingSec);
    document.getElementById('activeSecVal').textContent = activeSec + 's';
    document.getElementById('tabSwitchVal').textContent = String(tabSwitches);
    document.getElementById('awaySecVal').textContent = hiddenSec + 's';
  }}

  async function startSession() {{
    if (!sessionStartIso) sessionStartIso = new Date().toISOString();
    running = true;
    document.getElementById('statusLine').textContent = '🛡️ Đang bật Khiên Hyper-Focus chặn Facebook/MXH & ghi nhận phiên học...';
    try {{
      await fetch(backendUrl + '/api/v1/focustime/start', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{
          user_id: 'local_user',
          target_minutes: targetMinutes,
          block_level: 1
        }})
      }});
      document.getElementById('statusLine').textContent = '🟢 Khiên Hyper-Focus ĐANG BẬT (Tự động chặn Facebook, TikTok, MXH)!';
    }} catch (_) {{
      document.getElementById('statusLine').textContent = '🟢 Đang ghi nhận phiên học trực tiếp trên trình duyệt...';
    }}
  }}

  async function pauseSession() {{
    running = false;
    document.getElementById('statusLine').textContent = '⏸ Đã tạm dừng đồng hồ & tắt Khiên Hyper-Focus.';
    try {{
      await fetch(backendUrl + '/api/v1/focustime/stop', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{ user_id: 'local_user' }})
      }});
    }} catch (_) {{}}
  }}

  document.addEventListener('visibilitychange', () => {{
    if (!running) return;
    if (document.hidden) {{
      tabSwitches += 1;
      hiddenStartedAt = Date.now();
    }} else if (hiddenStartedAt !== null) {{
      hiddenSec += Math.round((Date.now() - hiddenStartedAt) / 1000);
      hiddenStartedAt = null;
    }}
    refreshUI();
  }});

  window.addEventListener('blur', () => {{
    if (running && !document.hidden) {{
      document.getElementById('statusLine').textContent = '⚠️ Cửa sổ trình duyệt vừa mất tiêu điểm (Window Blur).';
    }}
  }});

  window.addEventListener('focus', () => {{
    if (running) {{
      document.getElementById('statusLine').textContent = '🟢 Đã quay lại cửa sổ tập trung.';
    }}
  }});

  setInterval(() => {{
    if (!running) return;
    if (!document.hidden && remainingSec > 0) {{
      activeSec += 1;
      remainingSec -= 1;
      refreshUI();
    }} else if (document.hidden) {{
      refreshUI();
    }}
  }}, 1000);

  async function copyOrSyncSession() {{
    const payload = {{
      task_title: "{safe_title}",
      category: "{safe_cat}",
      active_duration_sec: activeSec,
      hidden_duration_sec: hiddenSec,
      tab_switches: tabSwitches,
      is_passive_reading: document.getElementById('passiveToggle').checked,
      start_ts: sessionStartIso || new Date().toISOString(),
      end_ts: new Date().toISOString(),
      source: "web_focus_room"
    }};
    try {{
      if (navigator.clipboard) {{
        await navigator.clipboard.writeText(JSON.stringify(payload));
      }}
      if (backendUrl) {{
        await fetch(backendUrl + '/api/v1/events/ingest', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{
            events: [{{
              idempotency_key: 'web_' + Date.now(),
              source: 'web_focus_room',
              title: payload.task_title,
              category: payload.category,
              start_time: payload.start_ts,
              end_time: payload.end_ts,
              duration_sec: Math.max(1, payload.active_duration_sec),
              tab_switches: payload.tab_switches
            }}]
          }})
        }});
      }}
      document.getElementById('statusLine').textContent = '✅ Đã sao chép JSON phiên học (' + activeSec + 's tập trung, ' + tabSwitches + ' lần chuyển tab)!';
    }} catch (err) {{
      document.getElementById('statusLine').textContent = '📋 JSON sẵn sàng: ' + JSON.stringify(payload);
    }}
  }}
</script>
</body>
</html>
"""
