"""
Zero-Install Browser Focus Room Telemetry Component (`Page Visibility API`) &
Lightweight FastAPI Status / Redirect Gateway (`GET /`).
"""

from __future__ import annotations

import html
import json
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

CATEGORY_VI_LABELS: dict[str, str] = {
    "Coding": "Lập trình",
    "Education": "Học tập",
    "Productivity": "Hiệu suất",
    "Neutral": "Trung tính",
    "Social Media": "Mạng xã hội",
    "Entertainment": "Giải trí",
    "Personal": "Cá nhân",
    "Other": "Khác",
}


def _js_str(val: str) -> str:
    """Serialize a Python string into a safe JavaScript literal safe inside `<script>`."""
    return json.dumps(val, ensure_ascii=False).replace("</", "<\\/")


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
    api_key: str = "",
    user_id: str = "local_user",
    block_level: int = 1,
) -> str:
    """
    Build a self-contained HTML5/CSS/JS Live Web Focus Chronometer component embeddable
    inside Streamlit (`st.components.v1.html`) or any standard Web page.
    """
    raw_title = task_title.strip() or "Phiên học tập trung"
    raw_cat = category if category in ALLOWED_WEB_CATEGORIES else "Education"
    raw_backend = backend_url.rstrip("/")

    safe_title = html.escape(raw_title)
    safe_cat_vi = html.escape(CATEGORY_VI_LABELS.get(raw_cat, raw_cat))
    safe_mins = max(1, min(int(target_minutes), 180))
    safe_lvl = 2 if int(block_level) >= 2 else 1
    safe_backend = html.escape(raw_backend)
    js_title = _js_str(raw_title)
    js_cat = _js_str(raw_cat)
    js_backend = _js_str(raw_backend)
    js_api_key = _js_str(api_key.strip())
    js_user_id = _js_str(user_id.strip() or "local_user")
    total_sec = safe_mins * 60
    circumference = 376.99  # 2 * pi * 60

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet" />
<style>
  :root {{
    --air: #F7FBFF;
    --surface: #FFFFFF;
    --stone: #EEF4FA;
    --line: #E1EAF3;
    --ink: #0E1E2E;
    --muted: #5B6E82;
    --cobalt: #1D63ED;
    --cobalt-soft: #EDF4FF;
    --emerald: #138A63;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Be Vietnam Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    margin: 0;
    padding: 2px;
    background: transparent;
    color: var(--ink);
    -webkit-font-smoothing: antialiased;
  }}
  .room-shell {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 18px 22px;
    display: grid;
    grid-template-columns: 148px 1fr;
    gap: 22px;
    align-items: center;
    box-shadow: 0 1px 2px rgba(14, 30, 46, 0.03);
  }}
  .dial-wrap {{
    position: relative;
    width: 138px;
    height: 138px;
    margin: 0 auto;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .dial-svg {{
    width: 138px;
    height: 138px;
    transform: rotate(-90deg);
  }}
  .dial-track {{
    fill: none;
    stroke: var(--stone);
    stroke-width: 5.5;
  }}
  .dial-progress {{
    fill: none;
    stroke: var(--cobalt);
    stroke-width: 5.5;
    stroke-linecap: round;
    stroke-dasharray: {circumference};
    stroke-dashoffset: 0;
    transition: stroke-dashoffset 0.6s linear, stroke 0.25s ease;
  }}
  .dial-progress.running {{
    stroke: var(--emerald);
  }}
  .dial-center {{
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
  }}
  .timer-display {{
    font-size: {'24px' if safe_mins >= 100 else '29px'};
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.03em;
    color: var(--ink);
    line-height: 1.05;
  }}
  .dial-state {{
    font-size: 11.5px;
    font-weight: 500;
    color: var(--muted);
    margin-top: 5px;
  }}
  .content-col {{
    display: flex;
    flex-direction: column;
    gap: 14px;
    min-width: 0;
  }}
  .header-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }}
  .task-heading {{
    font-size: 18px;
    font-weight: 600;
    letter-spacing: -0.015em;
    color: var(--ink);
    line-height: 1.3;
    margin: 0;
  }}
  .session-pill {{
    background: var(--stone);
    color: var(--ink);
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 500;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }}
  .telemetry-strip {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    border-top: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
    padding: 10px 0;
  }}
  .metric-cell {{
    padding: 0 14px;
    border-left: 1px solid #ECF2F8;
  }}
  .metric-cell:first-child {{
    padding-left: 0;
    border-left: none;
  }}
  .metric-val {{
    font-size: 18px;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.02em;
    color: var(--ink);
    line-height: 1.2;
  }}
  .metric-lbl {{
    font-size: 12px;
    color: var(--muted);
    margin-top: 2px;
  }}
  .controls-row {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }}
  button {{
    font-family: inherit;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
    font-size: 13px;
    cursor: pointer;
    transition: background-color 0.15s ease, border-color 0.15s ease;
  }}
  button:focus-visible, input:focus-visible {{
    outline: 2px solid var(--cobalt);
    outline-offset: 2px;
  }}
  .btn-start {{
    background: var(--cobalt);
    color: #FFFFFF;
    border: 1px solid var(--cobalt);
  }}
  .btn-start:hover {{
    background: #1752C9;
  }}
  .btn-secondary {{
    background: var(--surface);
    color: var(--ink);
    border: 1px solid var(--line);
  }}
  .btn-secondary:hover {{
    background: var(--stone);
  }}
  .passive-label {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    color: var(--muted);
    margin-left: 4px;
    cursor: pointer;
    user-select: none;
  }}
  .passive-label input {{
    accent-color: var(--cobalt);
    width: 14px;
    height: 14px;
  }}
  .status-line {{
    font-size: 12px;
    color: var(--muted);
    line-height: 1.45;
  }}
  @media (max-width: 620px) {{
    .room-shell {{
      grid-template-columns: 74px 1fr;
      padding: 12px 13px;
      gap: 10px;
      align-items: start;
    }}
    .dial-wrap, .dial-svg {{
      width: 70px;
      height: 70px;
    }}
    .timer-display {{
      font-size: 14.5px;
    }}
    .dial-state {{
      font-size: 9.5px;
      margin-top: 2px;
    }}
    .content-col {{
      gap: 7px;
    }}
    .task-heading {{
      font-size: 15px;
    }}
    .session-pill {{
      font-size: 10.5px;
      padding: 2px 8px;
    }}
    .telemetry-strip {{
      padding: 6px 0;
    }}
    .metric-cell {{
      padding: 0 6px;
    }}
    .metric-val {{
      font-size: 14px;
    }}
    .metric-lbl {{
      font-size: 10px;
    }}
    .controls-row {{
      gap: 6px;
    }}
    button {{
      padding: 6px 9px;
      font-size: 11.5px;
    }}
    .passive-label {{
      font-size: 11px;
      margin-left: 0;
    }}
    .status-line {{
      font-size: 10.5px;
      line-height: 1.35;
    }}
  }}
  @media (prefers-reduced-motion: reduce) {{
    .dial-progress, button {{
      transition: none !important;
    }}
  }}
</style>
</head>
<body>
<div class="room-shell" data-backend="{safe_backend}">
  <div class="dial-wrap" aria-label="Đồng hồ phiên tập trung">
    <svg class="dial-svg" viewBox="0 0 140 140">
      <circle class="dial-track" cx="70" cy="70" r="60" />
      <circle class="dial-progress" id="dialRing" cx="70" cy="70" r="60" />
    </svg>
    <div class="dial-center">
      <div class="timer-display" id="clockDisplay">{safe_mins:02d}:00</div>
      <div class="dial-state" id="dialState">Sẵn sàng</div>
    </div>
  </div>

  <div class="content-col">
    <div class="header-row">
      <h3 class="task-heading" id="taskTitle">{safe_title}</h3>
      <span class="session-pill">{safe_cat_vi}, {safe_mins} phút</span>
    </div>

    <div class="telemetry-strip">
      <div class="metric-cell">
        <div class="metric-val" id="activeSecVal">0s</div>
        <div class="metric-lbl">Tập trung thực</div>
      </div>
      <div class="metric-cell">
        <div class="metric-val" id="tabSwitchVal">0</div>
        <div class="metric-lbl">Lần rời tab</div>
      </div>
      <div class="metric-cell">
        <div class="metric-val" id="awaySecVal">0s</div>
        <div class="metric-lbl">Thời gian khuất</div>
      </div>
    </div>

    <div class="controls-row">
      <button class="btn-start" type="button" onclick="startSession()">Bắt đầu</button>
      <button class="btn-secondary" type="button" onclick="pauseSession()">Tạm dừng</button>
      <button class="btn-secondary" type="button" onclick="copyOrSyncSession()">Lưu phiên</button>
      <label class="passive-label">
        <input type="checkbox" id="passiveToggle" /> Đọc tài liệu
      </label>
    </div>

    <div class="status-line" id="statusLine">
      Tự động đo thời gian mở cửa sổ thực tế trên trình duyệt, đồng bộ Khiên Hyper Focus 2 lớp cùng macOS &amp; Windows.
    </div>
  </div>
</div>

<script>
  let running = false;
  const totalSessionSec = {total_sec};
  let remainingSec = totalSessionSec;
  let activeSec = 0;
  let hiddenSec = 0;
  let tabSwitches = 0;
  let hiddenStartedAt = null;
  let sessionStartIso = null;
  const circumference = {circumference};
  const rawTaskTitle = {js_title};
  const rawCategory = {js_cat};
  const backendUrl = {js_backend} || "http://127.0.0.1:8000";
  const lifeApiKey = {js_api_key};
  const activeUserId = {js_user_id};
  const activeBlockLevel = {safe_lvl};
  const apiHeaders = {{ 'Content-Type': 'application/json' }};
  if (lifeApiKey) {{
    if (lifeApiKey.startsWith('la_sess_') || lifeApiKey.startsWith('la_dev_')) {{
      apiHeaders['Authorization'] = 'Bearer ' + lifeApiKey;
    }} else {{
      apiHeaders['X-API-Key'] = lifeApiKey;
    }}
  }}
  const targetMinutes = {safe_mins};

  function notifyParentHeight() {{
    try {{
      const shell = document.querySelector('.room-shell');
      if (!shell || !window.parent) return;
      const h = Math.ceil(shell.getBoundingClientRect().height) + 12;
      window.parent.postMessage({{
        isStreamlitMessage: true,
        type: "streamlit:setFrameHeight",
        height: Math.max(220, h)
      }}, "*");
    }} catch (_) {{}}
  }}
  if (typeof ResizeObserver !== "undefined") {{
    const ro = new ResizeObserver(() => notifyParentHeight());
    ro.observe(document.body);
  }}
  window.addEventListener("load", notifyParentHeight);
  window.addEventListener("resize", notifyParentHeight);
  setTimeout(notifyParentHeight, 60);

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
    const ring = document.getElementById('dialRing');
    const ratio = totalSessionSec > 0 ? Math.max(0, Math.min(1, remainingSec / totalSessionSec)) : 1;
    ring.style.strokeDashoffset = String(circumference * (1 - ratio));
    ring.classList.toggle('running', running);
  }}

  const CATEGORY_LEVEL_MAP = {{
    "Coding": 2,
    "Education": 2,
    "Productivity": 1,
    "Personal": 0,
    "Other": 0,
    "Social Media": -2,
    "Entertainment": -2
  }};

  async function startSession() {{
    if (remainingSec <= 0) {{
      remainingSec = totalSessionSec;
      sessionStartIso = new Date().toISOString();
    }} else if (!sessionStartIso) {{
      sessionStartIso = new Date().toISOString();
    }}
    running = true;
    document.getElementById('dialState').textContent = 'Đang tập trung';
    document.getElementById('statusLine').textContent = 'Đang bật Khiên Hyper Focus và ghi nhận phiên làm việc...';
    refreshUI();
    try {{
      await fetch(backendUrl + '/api/v1/focustime/start', {{
        method: 'POST',
        headers: apiHeaders,
        body: JSON.stringify({{
          user_id: activeUserId,
          target_minutes: Math.max(1, Math.ceil(remainingSec / 60)),
          block_level: activeBlockLevel
        }})
      }});
      document.getElementById('statusLine').textContent = 'Khiên Hyper Focus 2 lớp đang hoạt động trên Web, macOS & Windows, các trang gây xao nhãng đã tạm khóa.';
    }} catch (_) {{
      document.getElementById('statusLine').textContent = 'Đang ghi nhận phiên tập trung trực tiếp trên trình duyệt.';
    }}
  }}

  async function pauseSession() {{
    if (hiddenStartedAt !== null) {{
      hiddenSec += Math.round((Date.now() - hiddenStartedAt) / 1000);
      hiddenStartedAt = null;
    }}
    running = false;
    document.getElementById('dialState').textContent = 'Tạm dừng';
    document.getElementById('statusLine').textContent = 'Đã tạm dừng đồng hồ và tắt Khiên Hyper Focus.';
    refreshUI();
    try {{
      await fetch(backendUrl + '/api/v1/focustime/stop', {{
        method: 'POST',
        headers: apiHeaders,
        body: JSON.stringify({{ user_id: activeUserId }})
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
      document.getElementById('statusLine').textContent = 'Cửa sổ trình duyệt vừa rời tiêu điểm.';
    }}
  }});

  window.addEventListener('focus', () => {{
    if (running) {{
      document.getElementById('statusLine').textContent = 'Đã quay lại cửa sổ làm việc.';
    }}
  }});

  setInterval(() => {{
    if (!running) return;
    if (!document.hidden && remainingSec > 0) {{
      activeSec += 1;
      remainingSec -= 1;
      if (remainingSec === 0) {{
        running = false;
        document.getElementById('dialState').textContent = 'Hoàn thành';
        document.getElementById('statusLine').textContent = 'Hoàn thành chu kỳ tập trung. Nhấn Lưu phiên để ghi lại.';
        fetch(backendUrl + '/api/v1/focustime/stop', {{
          method: 'POST',
          headers: apiHeaders,
          body: JSON.stringify({{ user_id: activeUserId }})
        }}).catch(() => {{}});
      }}
      refreshUI();
    }} else if (document.hidden) {{
      refreshUI();
    }}
  }}, 1000);

  async function copyOrSyncSession() {{
    const nowIso = new Date().toISOString();
    const payload = {{
      task_title: rawTaskTitle,
      category: rawCategory,
      active_duration_sec: activeSec,
      hidden_duration_sec: hiddenSec,
      tab_switches: tabSwitches,
      is_passive_reading: document.getElementById('passiveToggle').checked,
      start_ts: sessionStartIso || nowIso,
      end_ts: nowIso,
      source: "web_focus_room"
    }};
    try {{
      if (navigator.clipboard) {{
        await navigator.clipboard.writeText(JSON.stringify(payload)).catch(() => {{}});
      }}
      if (backendUrl) {{
        const prodLvl = Object.prototype.hasOwnProperty.call(CATEGORY_LEVEL_MAP, payload.category)
          ? CATEGORY_LEVEL_MAP[payload.category]
          : 1;
        const resp = await fetch(backendUrl + '/api/v1/events/ingest', {{
          method: 'POST',
          headers: apiHeaders,
          body: JSON.stringify({{
            events: [{{
              idempotency_key: 'web_' + Date.now(),
              user_id: activeUserId,
              source: 'web_focus_room',
              title: payload.task_title,
              category: payload.category,
              productivity_level: prodLvl,
              start_time: payload.start_ts,
              end_time: payload.end_ts,
              duration_sec: Math.max(1, payload.active_duration_sec),
              hidden_duration_sec: payload.hidden_duration_sec,
              tab_switches: payload.tab_switches,
              is_passive_reading: payload.is_passive_reading
            }}]
          }})
        }});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
      }}
      document.getElementById('statusLine').textContent = 'Đã lưu phiên (' + activeSec + 's tập trung, ' + tabSwitches + ' lần rời tab).';
    }} catch (err) {{
      document.getElementById('statusLine').textContent = 'JSON phiên học sẵn sàng: ' + JSON.stringify(payload);
    }}
  }}
</script>
</body>
</html>
"""


def build_deepwork_portal_html(
    streamlit_url: str = "http://127.0.0.1:8501",
    promo_video_url: str = "/assets/lifeanalytics_promo.mp4",
    promo_poster_url: str = "/assets/lifeanalytics_promo_poster.jpg",
) -> str:
    """
    Lightweight Daylight Porcelain API Status & Dashboard Redirect Gateway served at `GET /`.
    Eliminates duplicate frontend logic while keeping `/health` and Streamlit access 1-click away.
    """
    safe_streamlit = html.escape(streamlit_url.rstrip("/"), quote=True)
    safe_promo_video = html.escape(promo_video_url, quote=True)
    safe_promo_poster = html.escape(promo_poster_url, quote=True)
    promo_desc = (
        "Đặt cạnh hai ngày làm việc trên cùng một khung hình: một bên bật Khiên Hyper Focus "
        "và giữ nhịp 92 điểm, một bên liên tục đứt mạch với 24 tab mở và chỉ còn 38 điểm."
    )
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>LifeAnalytics</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 24px 16px;
      background: #F7FBFF;
      color: #0E1E2E;
      font-family: "Be Vietnam Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    .card {{
      width: 100%;
      max-width: 820px;
      background: #FFFFFF;
      border: 1px solid #E1EAF3;
      border-radius: 16px;
      padding: 32px 32px 28px;
      box-shadow: 0 8px 28px rgba(14, 30, 46, 0.04);
    }}
    .head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 14px;
    }}
    .brand {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 5px 12px;
      border-radius: 999px;
      background: #E8F7F1;
      color: #0B6B4C;
      font-size: 12px;
      font-weight: 600;
    }}
    .dot {{
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #138A63;
    }}
    h1 {{
      margin: 0;
      font-size: 24px;
      font-weight: 600;
      letter-spacing: -0.02em;
    }}
    h2 {{
      margin: 0 0 6px;
      font-size: 17px;
      font-weight: 600;
      letter-spacing: -0.015em;
    }}
    .lead {{
      margin: 0 0 18px;
      color: #5B6E82;
      font-size: 14px;
      line-height: 1.6;
      max-width: 68ch;
    }}
    a.btn-primary:focus-visible,
    a.btn-secondary:focus-visible {{
      outline: 2px solid #1D63ED;
      outline-offset: 2px;
    }}
    .video-wrap {{
      margin: 0 0 14px;
      border-radius: 12px;
      overflow: hidden;
      border: 1px solid #E1EAF3;
      background: #0E1E2E;
    }}
    .video-wrap video {{
      display: block;
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #0E1E2E;
    }}
    .video-caption {{
      margin: 0 0 22px;
      color: #5B6E82;
      font-size: 13.5px;
      line-height: 1.6;
      max-width: 72ch;
    }}
    .actions {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      align-items: center;
    }}
    a.btn-primary {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 11px 20px;
      border-radius: 9px;
      background: #1D63ED;
      color: #FFFFFF;
      font-size: 13.5px;
      font-weight: 600;
      text-decoration: none;
    }}
    a.btn-primary:hover {{ background: #1752C9; }}
    a.btn-secondary {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 11px 16px;
      border-radius: 9px;
      background: #FFFFFF;
      border: 1px solid #E1EAF3;
      color: #0E1E2E;
      font-size: 13.5px;
      font-weight: 500;
      text-decoration: none;
    }}
    a.btn-secondary:hover {{ background: #EEF4FA; }}
    @media (max-width: 600px) {{
      .card {{ padding: 22px 18px 20px; }}
      .actions a {{ flex: 1 1 auto; }}
    }}
  </style>
</head>
<body>
  <main class="card">
    <div class="head">
      <div class="brand">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="9.5" stroke="#0E1E2E" stroke-width="1.8" />
          <circle cx="12" cy="12" r="3.5" fill="#1D63ED" />
        </svg>
        <h1>LifeAnalytics</h1>
      </div>
      <div class="pill"><span class="dot"></span><span id="healthState">Máy chủ đồng bộ đang hoạt động</span></div>
    </div>
    <p class="lead">
      Giữ mạch làm việc sâu trên macOS, Windows và trình duyệt nhờ Khiên Hyper Focus 2 lớp và thống kê tập trung theo thời gian thực.
    </p>
    <div class="video-wrap">
      <video controls playsinline preload="metadata" poster="{safe_promo_poster}">
        <source src="{safe_promo_video}" type="video/mp4" />
      </video>
    </div>
    <h2>Khác biệt khi bật Khiên Hyper Focus</h2>
    <p class="video-caption">{html.escape(promo_desc)}</p>
    <div class="actions">
      <a class="btn-primary" href="{safe_streamlit}">Mở bảng điều khiển chính</a>
      <a class="btn-secondary" href="/health">Kiểm tra trạng thái</a>
    </div>
  </main>
  <script>
    fetch('/health').then(r => r.json()).then(d => {{
      if (d && d.status === 'ok') {{
        document.getElementById('healthState').textContent = 'Hệ thống sẵn sàng';
      }}
    }}).catch(() => {{}});
  </script>
</body>
</html>
"""
