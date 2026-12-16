"""
Zero-Install Browser Focus Room Telemetry Component (`Page Visibility API`) &
Lightweight FastAPI Status / Redirect Gateway (`GET /`).

Focus time counts only while the tab is visible, the window holds focus and the user
interacted within the last minute. Passive Reading Mode keeps counting without input but
asks for a confirmation every 5 minutes; an unanswered check reclassifies it as idle.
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
    idle_sec = float(data.get("idle_duration_sec", 0.0))
    blur_sec = float(data.get("blur_duration_sec", 0.0))
    streak_sec = float(data.get("longest_streak_sec", 0.0))
    tab_switches = int(data.get("tab_switches", 0))
    interruptions = int(data.get("interruptions", 0))
    if min(active_sec, hidden_sec, idle_sec, blur_sec, streak_sec, tab_switches, interruptions) < 0:
        raise ValueError("Durations and tab_switches must be non-negative")
    observed_sec = active_sec + hidden_sec + idle_sec + blur_sec

    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "task_title": title[:200],
        "category": category,
        "active_duration_sec": round(active_sec, 2),
        "hidden_duration_sec": round(hidden_sec, 2),
        "idle_duration_sec": round(idle_sec, 2),
        "blur_duration_sec": round(blur_sec, 2),
        "longest_streak_sec": round(streak_sec, 2),
        "attention_ratio": round(active_sec / observed_sec, 3) if observed_sec > 0 else 0.0,
        "tab_switches": tab_switches,
        "interruptions": interruptions,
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
    intervention_mode: str = "hard",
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
    js_mode = _js_str("jitai" if intervention_mode == "jitai" else "hard")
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
  .confirm-bar {{
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    background: var(--cobalt-soft);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12.5px;
    font-weight: 500;
  }}
  .confirm-bar[hidden] {{ display: none; }}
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
        <div class="metric-lbl">Lần ngắt mạch</div>
      </div>
      <div class="metric-cell">
        <div class="metric-val" id="awaySecVal">0s</div>
        <div class="metric-lbl">Không chú ý</div>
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

    <div class="confirm-bar" id="confirmBar" role="alert" hidden>
      <span>Bạn vẫn đang đọc tài liệu chứ?</span>
      <button class="btn-start" type="button" onclick="markInput()">Vẫn đang đọc</button>
    </div>

    <div class="status-line" id="statusLine" role="status" aria-live="polite">
      Chỉ tính giờ khi tab hiển thị, cửa sổ đang được chọn và bạn còn tương tác. Khiên Hyper Focus 2 lớp đồng bộ cùng macOS &amp; Windows.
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

  // Multi-signal attention inference
  const IDLE_LIMIT_SEC = 60;         // no input for this long = tab left open, not attended
  const PASSIVE_CONFIRM_SEC = 300;   // Passive Reading: ask "still reading?" this often
  const CONFIRM_GRACE_SEC = 30;      // time to answer before the stretch counts as idle
  let idleSec = 0;
  let blurSec = 0;
  let interruptions = 0;
  let lastInputAt = Date.now();
  let unverifiedSec = 0;             // focused seconds counted since the last real input
  let streakSec = 0;
  let bestStreakSec = 0;
  let attState = 'attending';
  let awayStartedAt = null;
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
  const interventionMode = {js_mode};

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
    document.getElementById('tabSwitchVal').textContent = String(interruptions);
    document.getElementById('awaySecVal').textContent = (hiddenSec + blurSec + idleSec) + 's';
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
    attState = 'attending';
    markInput();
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
          block_level: activeBlockLevel,
          intervention_mode: interventionMode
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
    document.getElementById('confirmBar').hidden = true;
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

  function fmtSpan(sec) {{
    return sec >= 60 ? Math.floor(sec / 60) + ' phút ' + (sec % 60) + 's' : sec + 's';
  }}

  function hasWindowFocus() {{
    // Embedded in a Streamlit iframe: focus anywhere in the host page still counts.
    // shortcut: a cross-origin host only sees focus inside this frame; revisit if embedded off-site.
    try {{ return window.top.document.hasFocus(); }} catch (_) {{ return document.hasFocus(); }}
  }}

  // Any input only stamps a time; the 1 Hz tick samples it, so no per-event work is needed.
  function markInput() {{
    lastInputAt = Date.now();
    unverifiedSec = 0;
  }}
  function watchInput(doc) {{
    ['pointermove', 'pointerdown', 'keydown', 'wheel', 'scroll', 'touchstart'].forEach((ev) => {{
      doc.addEventListener(ev, markInput, {{ passive: true, capture: true }});
    }});
  }}
  watchInput(document);
  try {{ if (window.top !== window) watchInput(window.top.document); }} catch (_) {{}}

  function attentionState() {{
    if (document.hidden) return 'hidden';
    const quietSec = (Date.now() - lastInputAt) / 1000;
    if (document.getElementById('passiveToggle').checked) {{
      // Reading on a second screen is legitimate, so focus is not required here.
      if (quietSec >= PASSIVE_CONFIRM_SEC + CONFIRM_GRACE_SEC) return 'idle';
      return quietSec >= PASSIVE_CONFIRM_SEC ? 'confirm' : 'attending';
    }}
    if (!hasWindowFocus()) return 'blurred';
    return quietSec >= IDLE_LIMIT_SEC ? 'idle' : 'attending';
  }}

  const STATE_LABELS = {{
    attending: 'Đang tập trung',
    confirm: 'Chờ xác nhận',
    hidden: 'Tab bị khuất',
    blurred: 'Mất tiêu điểm',
    idle: 'Không tương tác'
  }};

  function isCounting(state) {{
    return state === 'attending' || state === 'confirm';
  }}

  function onAttentionChange(prev, next) {{
    const statusLine = document.getElementById('statusLine');
    if (isCounting(prev) && !isCounting(next)) {{
      if (next === 'idle') {{
        // Nobody confirmed presence since the last input: that stretch was not attention.
        const n = Math.min(unverifiedSec, activeSec);
        activeSec -= n;
        remainingSec += n;
        idleSec += n;
        streakSec = Math.max(0, streakSec - n);
        unverifiedSec = 0;
      }}
      bestStreakSec = Math.max(bestStreakSec, streakSec);
      streakSec = 0;
      interruptions += 1;
      awayStartedAt = Date.now();
      statusLine.textContent = next === 'idle'
        ? 'Không thấy tương tác, đồng hồ tạm ngừng tính giờ tập trung.'
        : 'Bạn vừa rời phiên, đồng hồ tạm ngừng tính giờ tập trung.';
    }} else if (!isCounting(prev) && isCounting(next)) {{
      const awaySec = awayStartedAt ? Math.round((Date.now() - awayStartedAt) / 1000) : 0;
      awayStartedAt = null;
      statusLine.textContent = 'Quay lại sau ' + fmtSpan(awaySec) + '. '
        + (bestStreakSec >= 60
          ? 'Chuỗi tập trung dài nhất phiên này là ' + fmtSpan(bestStreakSec) + ', thử vượt qua nó.'
          : 'Giữ một nhịp 5 phút liền mạch để lấy lại đà.');
    }}
    document.getElementById('confirmBar').hidden = next !== 'confirm';
    document.getElementById('dialState').textContent = STATE_LABELS[next];
  }}

  document.addEventListener('visibilitychange', () => {{
    if (!running) return;
    if (document.hidden) {{
      tabSwitches += 1;
      hiddenStartedAt = Date.now();
    }} else {{
      if (hiddenStartedAt !== null) {{
        hiddenSec += Math.round((Date.now() - hiddenStartedAt) / 1000);
        hiddenStartedAt = null;
      }}
      markInput();
    }}
    refreshUI();
  }});

  // Coming back to the window is itself a sign of presence.
  window.addEventListener('focus', markInput);

  setInterval(() => {{
    if (!running || remainingSec <= 0) return;
    const next = attentionState();
    if (next !== attState) {{
      onAttentionChange(attState, next);
      attState = next;
    }}
    if (isCounting(next)) {{
      activeSec += 1;
      remainingSec -= 1;
      unverifiedSec += 1;
      streakSec += 1;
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
    }} else if (next === 'blurred') {{
      blurSec += 1;
    }} else if (next === 'idle') {{
      idleSec += 1;
    }}
    refreshUI();
  }}, 1000);

  async function copyOrSyncSession() {{
    const nowIso = new Date().toISOString();
    const payload = {{
      task_title: rawTaskTitle,
      category: rawCategory,
      active_duration_sec: activeSec,
      hidden_duration_sec: hiddenSec,
      idle_duration_sec: idleSec,
      blur_duration_sec: blurSec,
      longest_streak_sec: Math.max(bestStreakSec, streakSec),
      tab_switches: tabSwitches,
      interruptions: interruptions,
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
              // The ingest schema has one "not attending" field, so all three kinds go there.
              hidden_duration_sec: payload.hidden_duration_sec + payload.idle_duration_sec + payload.blur_duration_sec,
              tab_switches: payload.tab_switches,
              is_passive_reading: payload.is_passive_reading
            }}]
          }})
        }});
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
      }}
      document.getElementById('statusLine').textContent = 'Đã lưu phiên (' + activeSec + 's tập trung, ' + interruptions + ' lần ngắt mạch).';
    }} catch (err) {{
      document.getElementById('statusLine').textContent = 'JSON phiên học sẵn sàng: ' + JSON.stringify(payload);
    }}
  }}
</script>
</body>
</html>
"""


def build_deepwork_portal_html(streamlit_url: str = "http://127.0.0.1:8501") -> str:
    """
    Lightweight Daylight Porcelain API Status & Dashboard Redirect Gateway served at `GET /`.
    Eliminates duplicate frontend logic while keeping `/health` and Streamlit access 1-click away.
    """
    safe_streamlit = html.escape(streamlit_url.rstrip("/"), quote=True)
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>LifeAnalytics · Máy chủ đồng bộ</title>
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
      padding: 24px;
      background: #F7FBFF;
      color: #0E1E2E;
      font-family: "Be Vietnam Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    .card {{
      width: 100%;
      max-width: 520px;
      background: #FFFFFF;
      border: 1px solid #E1EAF3;
      border-radius: 16px;
      padding: 32px 30px;
      box-shadow: 0 8px 28px rgba(14, 30, 46, 0.04);
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 4px 11px;
      border-radius: 999px;
      background: #E8F7F1;
      color: #0B6B4C;
      font-size: 12px;
      font-weight: 600;
      margin-bottom: 14px;
    }}
    .dot {{
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #138A63;
    }}
    h1 {{
      margin: 0 0 8px;
      font-size: 22px;
      font-weight: 600;
      letter-spacing: -0.02em;
    }}
    p {{
      margin: 0 0 22px;
      color: #5B6E82;
      font-size: 14px;
      line-height: 1.6;
    }}
    .actions {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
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
  </style>
</head>
<body>
  <main class="card">
    <div class="pill"><span class="dot"></span><span id="healthState">Máy chủ đồng bộ đang hoạt động</span></div>
    <h1>LifeAnalytics</h1>
    <p>
      Dịch vụ nền đang sẵn sàng nhận dữ liệu tập trung theo thời gian thực từ ứng dụng macOS, Windows và trình duyệt.
    </p>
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
