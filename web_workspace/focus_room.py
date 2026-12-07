"""
Zero-Install Browser Focus Room, Telemetry Component (`Page Visibility API`) &
Standalone Deep Work Live Web Workspace (`GET /` on FastAPI).

Tracks real study sessions directly inside Chrome / Safari / Edge / Firefox with zero
desktop or mobile app installation:
- Multi-signal attention inference: time only counts as focused while the tab is visible
  (`visibilitychange`), the window holds focus (`blur` / `focus`) and the user interacted
  within the last minute (pointer / keyboard / scroll)
- Passive Reading Mode keeps counting without interaction, but asks for a confirmation
  every 5 minutes; an unanswered check reclassifies that stretch as idle
- Focus streaks and interruption recovery feedback for the current session
- 1-Click POST to FastAPI `/api/v1/events/ingest` or JSON session export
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
    safe_backend = html.escape(raw_backend)
    js_title = _js_str(raw_title)
    js_cat = _js_str(raw_cat)
    js_backend = _js_str(raw_backend)
    js_api_key = _js_str(api_key.strip())
    js_user_id = _js_str(user_id.strip() or "local_user")
    safe_block_level = 2 if int(block_level) >= 2 else 1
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
      Chỉ tính giờ khi tab hiển thị, cửa sổ đang được chọn và bạn còn tương tác.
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
  const apiHeaders = {{ 'Content-Type': 'application/json' }};
  if (lifeApiKey) {{
    if (lifeApiKey.startsWith('la_sess_') || lifeApiKey.startsWith('la_dev_')) {{
      apiHeaders['Authorization'] = 'Bearer ' + lifeApiKey;
    }} else {{
      apiHeaders['X-API-Key'] = lifeApiKey;
    }}
  }}
  const targetMinutes = {safe_mins};
  const userId = {js_user_id};
  const blockLevel = {safe_block_level};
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
          user_id: userId,
          target_minutes: Math.max(1, Math.ceil(remainingSec / 60)),
          block_level: blockLevel,
          intervention_mode: interventionMode
        }})
      }});
      document.getElementById('statusLine').textContent = 'Khiên Hyper Focus đang hoạt động, các trang gây xao nhãng đã tạm khóa.';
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
        body: JSON.stringify({{ user_id: userId }})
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
          body: JSON.stringify({{ user_id: userId }})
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
    Build the standalone Daylight Chronometer Deep Work Workspace served at `GET /` on FastAPI.
    Connects directly to `/api/v1/live/status`, `/api/v1/focustime/*`, and `/api/v1/ai/refresh-live-suggestion`
    every 2 seconds with zero synthetic/mock data.
    """
    safe_streamlit = html.escape(streamlit_url.rstrip("/"))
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
    :root {{
      --air: #F7FBFF;
      --surface: #FFFFFF;
      --well: #F8FAFC;
      --stone: #EEF4FA;
      --line: #E1EAF3;
      --hairline: #ECF2F8;
      --ink: #0E1E2E;
      --muted: #5B6E82;
      --cobalt: #1D63ED;
      --cobalt-soft: #EDF4FF;
      --emerald: #138A63;
      --emerald-soft: #E8F7F1;
      --ochre: #C97A16;
      --rose: #D92D4B;
      --rose-soft: #FFF0F3;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      font-family: "Be Vietnam Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink);
      background: var(--air);
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 26px 24px 56px;
    }}
    header.topbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      flex-wrap: wrap;
      margin-bottom: 18px;
    }}
    .brand-cluster {{
      display: flex;
      align-items: center;
      gap: 12px;
    }}
    .brand-mark {{
      width: 24px;
      height: 24px;
      flex-shrink: 0;
    }}
    .brand-title {{
      font-size: 18px;
      font-weight: 600;
      letter-spacing: -0.02em;
      margin: 0;
      color: var(--ink);
    }}
    .date-sep {{
      width: 1px;
      height: 14px;
      background: var(--line);
    }}
    .today-date {{
      font-size: 13px;
      font-weight: 500;
      color: var(--muted);
    }}
    .head-actions {{
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .live-pill {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 6px 12px;
      border-radius: 999px;
      background: var(--surface);
      border: 1px solid var(--line);
      font-size: 12px;
      font-weight: 500;
      color: var(--ink);
    }}
    .dot {{
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--emerald);
    }}
    .studio-link {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 7px 13px;
      border-radius: 8px;
      background: var(--surface);
      border: 1px solid var(--line);
      color: var(--ink);
      font-size: 12.5px;
      font-weight: 600;
      text-decoration: none;
      transition: background-color 0.15s ease, border-color 0.15s ease;
    }}
    .studio-link:hover {{
      background: var(--stone);
      border-color: #CBD9E8;
    }}
    main.sheet {{
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: 14px;
      box-shadow: 0 2px 10px rgba(14, 30, 46, 0.03);
      overflow: hidden;
    }}
    .deck {{
      display: grid;
      grid-template-columns: 1.62fr 1fr;
      border-bottom: 1px solid var(--line);
    }}
    .focus-zone {{
      padding: 28px 30px 24px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 20px;
    }}
    .control-zone {{
      padding: 28px 26px 24px;
      background: var(--well);
      border-left: 1px solid var(--line);
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 16px;
    }}
    .stream-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .state-tag {{
      display: inline-flex;
      align-items: center;
      padding: 4px 10px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      background: var(--stone);
      color: var(--ink);
    }}
    .source-hint {{
      font-size: 12px;
      color: var(--muted);
    }}
    .chrono-row {{
      display: grid;
      grid-template-columns: auto 1px 1fr;
      gap: 22px;
      align-items: center;
    }}
    .chrono-divider {{
      width: 1px;
      height: 54px;
      background: var(--hairline);
    }}
    .streak-clock {{
      font-size: 46px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.035em;
      line-height: 1;
      color: var(--ink);
    }}
    .streak-caption {{
      font-size: 12px;
      color: var(--muted);
      margin-top: 6px;
    }}
    .active-app {{
      font-size: 22px;
      font-weight: 600;
      letter-spacing: -0.02em;
      margin: 0 0 5px;
      line-height: 1.25;
      color: var(--ink);
    }}
    .active-ctx {{
      font-size: 13.5px;
      color: var(--muted);
      margin: 0;
      line-height: 1.5;
      max-width: 56ch;
    }}
    .blocks-wrap {{
      padding-top: 16px;
      border-top: 1px solid var(--hairline);
    }}
    .blocks-meta {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      flex-wrap: wrap;
      font-size: 12.5px;
      font-weight: 500;
      color: var(--muted);
      margin-bottom: 9px;
      font-variant-numeric: tabular-nums;
    }}
    .blocks-meta strong {{
      color: var(--ink);
      font-weight: 600;
      white-space: nowrap;
    }}
    .block-grid {{
      display: grid;
      grid-template-columns: repeat(16, 1fr);
      gap: 4px;
    }}
    .time-block {{
      height: 10px;
      border-radius: 3px;
      background: var(--stone);
      overflow: hidden;
      position: relative;
    }}
    .time-block-fill {{
      height: 100%;
      background: var(--cobalt);
      transition: width 0.35s ease;
    }}
    .studio-note {{
      padding-top: 14px;
      border-top: 1px solid var(--hairline);
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 14px;
    }}
    .note-copy {{
      min-width: 0;
      flex: 1;
    }}
    .coach-head {{
      font-size: 13.5px;
      font-weight: 600;
      color: var(--ink);
      margin: 0 0 3px;
      line-height: 1.35;
    }}
    .coach-body {{
      font-size: 13px;
      color: var(--muted);
      margin: 0;
      line-height: 1.5;
      max-width: 66ch;
    }}
    .ghost-btn {{
      flex-shrink: 0;
      border: 1px solid var(--line);
      background: var(--surface);
      color: var(--muted);
      font-family: inherit;
      font-size: 11.5px;
      font-weight: 500;
      border-radius: 6px;
      padding: 5px 10px;
      cursor: pointer;
    }}
    .ghost-btn:hover {{
      color: var(--ink);
      background: var(--stone);
    }}
    .pulse-header {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 10px;
    }}
    .pulse-readout {{
      display: flex;
      align-items: baseline;
      gap: 6px;
    }}
    .pulse-num {{
      font-size: 34px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.03em;
      line-height: 1;
      color: var(--ink);
    }}
    .pulse-denom {{
      font-size: 13px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }}
    .pulse-band {{
      font-size: 12.5px;
      font-weight: 600;
      color: var(--muted);
    }}
    .pulse-meter {{
      height: 5px;
      border-radius: 999px;
      background: #E4ECF5;
      overflow: hidden;
      margin-top: 10px;
    }}
    .pulse-meter-fill {{
      height: 100%;
      width: 0%;
      border-radius: 999px;
      background: var(--cobalt);
      transition: width 0.4s ease, background-color 0.25s ease;
    }}
    .ctrl-group-lbl {{
      font-size: 12px;
      color: var(--muted);
      margin-bottom: 6px;
      font-weight: 500;
    }}
    .seg-row {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 3px;
      background: #E8EFF7;
      padding: 3px;
      border-radius: 8px;
    }}
    .seg-row.two {{
      grid-template-columns: repeat(2, 1fr);
    }}
    .seg-btn {{
      border: none;
      background: transparent;
      padding: 7px 6px;
      border-radius: 6px;
      font-family: inherit;
      font-size: 12px;
      font-weight: 500;
      color: var(--muted);
      cursor: pointer;
    }}
    .seg-btn.active {{
      background: var(--surface);
      color: var(--ink);
      font-weight: 600;
      box-shadow: 0 1px 2px rgba(14, 30, 46, 0.06);
    }}
    .seg-btn:disabled {{
      cursor: not-allowed;
      opacity: 0.65;
    }}
    .primary-btn {{
      width: 100%;
      border: none;
      border-radius: 9px;
      padding: 12px 16px;
      font-family: inherit;
      font-size: 13.5px;
      font-weight: 600;
      cursor: pointer;
      background: var(--cobalt);
      color: #FFFFFF;
      font-variant-numeric: tabular-nums;
      transition: background-color 0.15s ease;
    }}
    .primary-btn:hover {{ background: #1752C9; }}
    .primary-btn.stop {{
      background: var(--rose);
    }}
    .primary-btn.stop:hover {{ background: #BE1E3C; }}
    button:focus-visible, a:focus-visible {{
      outline: 2px solid var(--cobalt);
      outline-offset: 2px;
    }}
    .rhythm-band {{
      padding: 22px 30px 20px;
      border-bottom: 1px solid var(--line);
    }}
    .rhythm-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
      margin-bottom: 14px;
    }}
    .sec-title {{
      font-size: 14.5px;
      font-weight: 600;
      letter-spacing: -0.01em;
      color: var(--ink);
      margin: 0;
    }}
    .legend {{
      display: flex;
      align-items: center;
      gap: 14px;
      font-size: 12px;
      color: var(--muted);
    }}
    .leg-item {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }}
    .leg-swatch {{
      width: 8px;
      height: 8px;
      border-radius: 2px;
    }}
    .hourly-bars {{
      display: grid;
      grid-template-columns: repeat(24, minmax(0, 1fr));
      gap: 6px;
      align-items: end;
      height: 84px;
      padding-top: 6px;
    }}
    .hr-col {{
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 6px;
      height: 100%;
      justify-content: flex-end;
    }}
    .hr-stack {{
      width: 100%;
      height: 62px;
      background: #F2F6FA;
      border-radius: 3px;
      display: flex;
      flex-direction: column-reverse;
      overflow: hidden;
      position: relative;
    }}
    .hr-col.now .hr-stack {{
      box-shadow: inset 0 0 0 1px #BBD2F8;
      background: #EDF4FF;
    }}
    .hr-seg-focus {{ background: var(--cobalt); width: 100%; transition: height 0.35s ease; }}
    .hr-seg-neutral {{ background: #94A3B8; width: 100%; transition: height 0.35s ease; }}
    .hr-seg-dist {{ background: var(--rose); width: 100%; transition: height 0.35s ease; }}
    .hr-lbl {{
      font-size: 10.5px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
      line-height: 1;
    }}
    .hr-col.now .hr-lbl {{
      color: var(--cobalt);
      font-weight: 600;
    }}
    .ledger {{
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      border-bottom: 1px solid var(--line);
    }}
    .ledger-cell {{
      padding: 16px 22px;
      border-left: 1px solid var(--hairline);
    }}
    .ledger-cell:first-child {{ border-left: none; padding-left: 30px; }}
    .ledger-lbl {{
      font-size: 12px;
      color: var(--muted);
      margin-bottom: 5px;
    }}
    .ledger-val {{
      font-size: 22px;
      font-weight: 600;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.02em;
      color: var(--ink);
    }}
    .ledger-note {{
      font-size: 12px;
      color: var(--muted);
      margin-top: 4px;
      font-weight: 500;
      font-variant-numeric: tabular-nums;
    }}
    .bottom-grid {{
      display: grid;
      grid-template-columns: 1fr 1.38fr;
    }}
    .bottom-left {{
      padding: 24px 28px 26px 30px;
    }}
    .bottom-right {{
      padding: 24px 30px 26px 28px;
      border-left: 1px solid var(--line);
    }}
    .lvl-list {{
      margin-top: 14px;
      display: flex;
      flex-direction: column;
      gap: 11px;
    }}
    .lvl-head {{
      display: flex;
      justify-content: space-between;
      font-size: 12.5px;
      margin-bottom: 5px;
      font-variant-numeric: tabular-nums;
    }}
    .lvl-head span:last-child {{
      color: var(--muted);
    }}
    .lvl-bar {{
      height: 6px;
      border-radius: 3px;
      background: var(--stone);
      overflow: hidden;
    }}
    .lvl-fill {{
      height: 100%;
      border-radius: 3px;
      transition: width 0.35s ease;
    }}
    table.act-table {{
      width: 100%;
      margin-top: 10px;
      border-collapse: collapse;
      font-size: 13px;
      font-variant-numeric: tabular-nums;
    }}
    table.act-table th {{
      text-align: left;
      font-weight: 500;
      color: var(--muted);
      padding: 6px 8px 8px 0;
      border-bottom: 1px solid var(--hairline);
      font-size: 12px;
    }}
    table.act-table th:last-child,
    table.act-table td:last-child {{
      text-align: right;
      padding-right: 0;
    }}
    table.act-table td {{
      padding: 9px 8px 9px 0;
      border-bottom: 1px solid #F1F5FA;
      color: var(--ink);
    }}
    table.act-table tr:last-child td {{
      border-bottom: none;
    }}
    .empty-msg {{
      font-size: 13px;
      color: var(--muted);
      line-height: 1.6;
      padding: 14px 0 4px;
    }}
    @media (max-width: 920px) {{
      .deck, .bottom-grid {{ grid-template-columns: 1fr; }}
      .control-zone, .bottom-right {{ border-left: none; border-top: 1px solid var(--line); }}
      .ledger {{ grid-template-columns: repeat(2, 1fr); }}
      .ledger-cell {{ border-bottom: 1px solid var(--hairline); padding-left: 22px !important; }}
      .ledger-cell:last-child {{ grid-column: 1 / -1; border-left: none; border-bottom: none; }}
      .chrono-row {{ grid-template-columns: 1fr; gap: 10px; }}
      .chrono-divider {{ display: none; }}
    }}
    @media (max-width: 560px) {{
      .wrap {{ padding: 18px 14px 42px; }}
      .focus-zone, .control-zone, .rhythm-band, .bottom-left, .bottom-right {{ padding: 20px 18px; }}
      .hourly-bars {{ gap: 3px; }}
      .ledger {{ grid-template-columns: 1fr; }}
      .ledger-cell {{ border-left: none; padding: 14px 18px !important; }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      * {{ transition: none !important; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <div class="brand-cluster">
        <svg class="brand-mark" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="12" cy="12" r="9.5" stroke="#0E1E2E" stroke-width="1.75" />
          <circle cx="12" cy="12" r="3.5" fill="#1D63ED" />
        </svg>
        <h1 class="brand-title">LifeAnalytics</h1>
        <span class="date-sep" aria-hidden="true"></span>
        <span class="today-date" id="todayDate">Hôm nay</span>
      </div>
      <div class="head-actions">
        <span class="live-pill"><span class="dot" id="liveDot"></span><span id="liveStatusText">Đang kết nối</span></span>
        <a class="studio-link" href="{safe_streamlit}">Phân tích chuyên sâu</a>
      </div>
    </header>

    <main class="sheet">
      <section class="deck">
        <div class="focus-zone">
          <div class="stream-top">
            <span class="state-tag" id="curBadge">Chờ tín hiệu</span>
            <span class="source-hint" id="curSource">Menu Bar macOS hoặc trình duyệt</span>
          </div>

          <div class="chrono-row">
            <div>
              <div class="streak-clock" id="curStreak">00:00:00</div>
              <div class="streak-caption">Chuỗi phiên hiện tại</div>
            </div>
            <div class="chrono-divider" aria-hidden="true"></div>
            <div>
              <h2 class="active-app" id="curApp">Sẵn sàng bắt đầu chu kỳ làm việc sâu</h2>
              <p class="active-ctx" id="curCtx">Mở LifeAnalytics trên thanh Menu Bar macOS để tự động ghi nhận cửa sổ và tab đang mở.</p>
            </div>
          </div>

          <div class="blocks-wrap">
            <div class="blocks-meta">
              <span>16 phiên 15 phút trong mục tiêu 4.0h</span>
              <strong id="goalSummary">0m / 4.0h (0%)</strong>
            </div>
            <div class="block-grid" id="blockGrid" aria-label="16 ô tiến độ tập trung sâu"></div>
          </div>

          <div class="studio-note">
            <div class="note-copy">
              <h3 class="coach-head" id="aiHead">Ghi chú nhịp làm việc</h3>
              <p class="coach-body" id="aiBody">Gợi ý sẽ tự động cập nhật ngay khi có hoạt động thực tế đầu tiên trong ngày.</p>
            </div>
            <button type="button" class="ghost-btn" id="aiRefreshBtn">Làm mới</button>
          </div>
        </div>

        <div class="control-zone">
          <div>
            <div class="pulse-header">
              <div class="pulse-readout">
                <span class="pulse-num" id="pulseNum">0</span>
                <span class="pulse-denom">/ 100 nhịp</span>
              </div>
              <span class="pulse-band" id="pulseBand">Chưa có phiên hôm nay</span>
            </div>
            <div class="pulse-meter"><div class="pulse-meter-fill" id="pulseFill"></div></div>
          </div>

          <div>
            <div class="ctrl-group-lbl">Thời lượng Khiên Hyper Focus</div>
            <div class="seg-row" id="durSeg">
              <button type="button" class="seg-btn" data-min="15">15 phút</button>
              <button type="button" class="seg-btn active" data-min="30">30 phút</button>
              <button type="button" class="seg-btn" data-min="50">50 phút</button>
            </div>
          </div>

          <div>
            <div class="ctrl-group-lbl">Phạm vi tạm khóa</div>
            <div class="seg-row two" id="lvlSeg">
              <button type="button" class="seg-btn active" data-level="1">Chặn mạng xã hội</button>
              <button type="button" class="seg-btn" data-level="2">Chặn cả tin nhắn</button>
            </div>
          </div>

          <button type="button" class="primary-btn" id="ftBtn">Bật Hyper Focus 30 phút</button>
        </div>
      </section>

      <section class="rhythm-band" aria-label="Nhịp tập trung 24 giờ">
        <div class="rhythm-head">
          <h3 class="sec-title">Nhịp hoạt động theo khung giờ hôm nay</h3>
          <div class="legend">
            <span class="leg-item"><span class="leg-swatch" style="background:#1D63ED;"></span>Tập trung</span>
            <span class="leg-item"><span class="leg-swatch" style="background:#94A3B8;"></span>Trung tính</span>
            <span class="leg-item"><span class="leg-swatch" style="background:#D92D4B;"></span>Xao nhãng</span>
          </div>
        </div>
        <div class="hourly-bars" id="hourlyChart"></div>
      </section>

      <section class="ledger" aria-label="Bảng chỉ số trong ngày">
        <div class="ledger-cell">
          <div class="ledger-lbl">Chỉ số nhịp hiệu suất</div>
          <div class="ledger-val" id="mPulse">0 / 100</div>
          <div class="ledger-note" id="mPulseNote">Đang chờ dữ liệu</div>
        </div>
        <div class="ledger-cell">
          <div class="ledger-lbl">Giờ tập trung sâu</div>
          <div class="ledger-val" id="mFocus">0s</div>
          <div class="ledger-note" id="mPace">Mục tiêu 4.0h</div>
        </div>
        <div class="ledger-cell">
          <div class="ledger-lbl">Rời mạch mỗi giờ</div>
          <div class="ledger-val" id="mDistShift">0.0/h</div>
          <div class="ledger-note" id="mSessions">0 phiên hoàn tất</div>
        </div>
        <div class="ledger-cell">
          <div class="ledger-lbl">Chuyển sang trò chuyện</div>
          <div class="ledger-val" id="mCommShift">0.0/h</div>
          <div class="ledger-note" id="mSwitches">0 lần chuyển ngữ cảnh</div>
        </div>
        <div class="ledger-cell">
          <div class="ledger-lbl">Thời gian xao nhãng</div>
          <div class="ledger-val" id="mDistTime">0s</div>
          <div class="ledger-note" id="mFocusScore">Điểm tập trung 0.0</div>
        </div>
      </section>

      <section class="bottom-grid">
        <div class="bottom-left">
          <h3 class="sec-title">Phân bổ 5 mức năng lượng nhận thức</h3>
          <div class="lvl-list" id="levelsBox"></div>
        </div>
        <div class="bottom-right">
          <h3 class="sec-title">Ứng dụng và trang web hôm nay</h3>
          <div id="topActBox" class="empty-msg">Chưa ghi nhận hoạt động nào trong hôm nay.</div>
        </div>
      </section>
    </main>
  </div>

  <script>
    // Cloud deploy: open once as `/?key=YOUR_LIFE_API_KEY`; the key is remembered in this browser only.
    (function rememberApiKey() {{
      try {{
        const k = new URLSearchParams(window.location.search).get('key');
        if (k) {{
          localStorage.setItem('lifeApiKey', k);
          history.replaceState(null, '', window.location.pathname);
        }}
      }} catch (_) {{}}
    }})();
    function portalHeaders() {{
      const h = {{ 'Content-Type': 'application/json' }};
      try {{
        const k = localStorage.getItem('lifeApiKey');
        if (k) {{
          if (k.startsWith('la_sess_') || k.startsWith('la_dev_')) {{
            h['Authorization'] = 'Bearer ' + k;
          }} else {{
            h['X-API-Key'] = k;
          }}
        }}
      }} catch (_) {{}}
      return h;
    }}

    let selectedMin = 30;
    let selectedLevel = 1;
    let ftActive = false;

    const CAT_VI = {{
      "Coding": "Lập trình",
      "Education": "Học tập",
      "Productivity": "Hiệu suất",
      "Neutral": "Trung tính",
      "Social Media": "Mạng xã hội",
      "Entertainment": "Giải trí",
      "Personal": "Cá nhân",
      "Other": "Khác"
    }};
    const BAND_VI = {{
      "Very Productive": "Tập trung cao",
      "Productive": "Hiệu quả",
      "Neutral": "Trung tính",
      "Distracted": "Đang phân tán",
      "Chưa ghi nhận": "Chưa ghi nhận"
    }};
    const PACE_VI = {{
      "Goal met!": "Đạt mục tiêu ngày",
      "On pace": "Đúng tiến độ",
      "Tight pace": "Cần tăng nhịp"
    }};
    const SRC_VI = {{
      "macos_native_app": "Menu Bar macOS",
      "desktop_agent": "Desktop Agent",
      "browser_extension": "Tiện ích trình duyệt",
      "web_focus_room": "Phòng tập trung Web"
    }};

    (function renderDate() {{
      const days = ["Chủ Nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];
      const now = new Date();
      const d = String(now.getDate()).padStart(2, "0");
      const m = String(now.getMonth() + 1).padStart(2, "0");
      document.getElementById("todayDate").textContent = days[now.getDay()] + ", " + d + "/" + m;
    }})();

    function escHtml(raw) {{
      return String(raw == null ? '' : raw)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }}

    function fmtDur(sec) {{
      const s = Math.max(0, Math.round(sec || 0));
      if (s < 60) return s + 's';
      const m = Math.floor(s / 60);
      const h = Math.floor(m / 60);
      return h > 0 ? (h + 'h ' + String(m % 60).padStart(2, '0') + 'm') : (m + 'm ' + String(s % 60).padStart(2, '0') + 's');
    }}

    function fmtHMS(sec) {{
      const s = Math.max(0, Math.round(sec || 0));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      return [h, m, r].map(v => String(v).padStart(2, '0')).join(':');
    }}

    function styleBadgeByLevel(el, lvl) {{
      if (lvl >= 2) {{
        el.style.background = '#EDF4FF';
        el.style.color = '#1549B8';
      }} else if (lvl === 1) {{
        el.style.background = '#E8F7F1';
        el.style.color = '#0B6B4C';
      }} else if (lvl === -1) {{
        el.style.background = '#FEF3C7';
        el.style.color = '#92400E';
      }} else if (lvl <= -2) {{
        el.style.background = '#FFF0F3';
        el.style.color = '#A61B38';
      }} else {{
        el.style.background = '#EEF4FA';
        el.style.color = '#334155';
      }}
    }}

    function renderBlocks(focusSec) {{
      const grid = document.getElementById('blockGrid');
      const blockSec = 15 * 60;
      let htmlOut = '';
      for (let i = 0; i < 16; i++) {{
        const rem = Math.max(0, focusSec - i * blockSec);
        const pct = Math.min(100, (rem / blockSec) * 100);
        htmlOut += '<div class="time-block"><div class="time-block-fill" style="width:' + pct.toFixed(0) + '%;"></div></div>';
      }}
      grid.innerHTML = htmlOut;
    }}

    let lastHourlyBuckets = [];
    function renderHourlyChart(buckets) {{
      lastHourlyBuckets = buckets || [];
      const box = document.getElementById('hourlyChart');
      const curHr = new Date().getHours();
      const isNarrow = window.innerWidth <= 560;
      const step = isNarrow ? 6 : 3;
      const minGap = isNarrow ? 2 : 1;
      const map = {{}};
      lastHourlyBuckets.forEach(b => {{ map[Number(b.hour)] = b; }});
      let out = '';
      for (let h = 0; h < 24; h++) {{
        const b = map[h] || {{ focus_min: 0, neutral_min: 0, distracting_min: 0 }};
        const fPct = Math.min(100, (Number(b.focus_min || 0) / 60) * 100);
        const nPct = Math.min(100 - fPct, (Number(b.neutral_min || 0) / 60) * 100);
        const dPct = Math.min(100 - fPct - nPct, (Number(b.distracting_min || 0) / 60) * 100);
        const isTick = (h % step === 0) || (!isNarrow && h === 23);
        const showLbl = (h === curHr) || (isTick && Math.abs(h - curHr) > minGap);
        const lbl = showLbl ? (String(h).padStart(2, '0') + 'h') : '';
        const cls = h === curHr ? 'hr-col now' : 'hr-col';
        const tip = String(h).padStart(2, '0') + ':00: Tập trung ' + Math.round(b.focus_min || 0) + 'p, Xao nhãng ' + Math.round(b.distracting_min || 0) + 'p';
        out += '<div class="' + cls + '" title="' + escHtml(tip) + '">' +
          '<div class="hr-stack">' +
            '<div class="hr-seg-focus" style="height:' + fPct.toFixed(1) + '%;"></div>' +
            '<div class="hr-seg-neutral" style="height:' + nPct.toFixed(1) + '%;"></div>' +
            '<div class="hr-seg-dist" style="height:' + dPct.toFixed(1) + '%;"></div>' +
          '</div>' +
          '<span class="hr-lbl">' + lbl + '</span>' +
        '</div>';
      }}
      box.innerHTML = out;
    }}
    window.addEventListener('resize', () => renderHourlyChart(lastHourlyBuckets));

    renderBlocks(0);
    renderHourlyChart([]);

    function syncPortalSegments(minVal, lvlVal, locked) {{
      document.querySelectorAll('#durSeg .seg-btn').forEach(b => {{
        b.classList.toggle('active', Number(b.dataset.min) === minVal);
        b.disabled = Boolean(locked);
      }});
      document.querySelectorAll('#lvlSeg .seg-btn').forEach(b => {{
        b.classList.toggle('active', Number(b.dataset.level) === lvlVal);
        b.disabled = Boolean(locked);
      }});
    }}

    document.querySelectorAll('#durSeg .seg-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        if (ftActive) return;
        selectedMin = Number(btn.dataset.min || 30);
        syncPortalSegments(selectedMin, selectedLevel, false);
        document.getElementById('ftBtn').textContent = 'Bật Hyper Focus ' + selectedMin + ' phút';
      }});
    }});

    document.querySelectorAll('#lvlSeg .seg-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        if (ftActive) return;
        selectedLevel = Number(btn.dataset.level || 1);
        syncPortalSegments(selectedMin, selectedLevel, false);
      }});
    }});

    document.getElementById('ftBtn').addEventListener('click', async () => {{
      const path = ftActive ? '/api/v1/focustime/stop' : '/api/v1/focustime/start';
      const body = ftActive
        ? {{ user_id: 'local_user' }}
        : {{ user_id: 'local_user', target_minutes: selectedMin, block_level: selectedLevel }};
      await fetch(path, {{
        method: 'POST',
        headers: portalHeaders(),
        body: JSON.stringify(body)
      }});
      await syncLive();
    }});

    document.getElementById('aiRefreshBtn').addEventListener('click', async () => {{
      const btn = document.getElementById('aiRefreshBtn');
      btn.textContent = 'Đang tải';
      try {{
        await fetch('/api/v1/ai/refresh-live-suggestion', {{
          method: 'POST',
          headers: portalHeaders(),
          body: JSON.stringify({{ user_id: 'local_user', goal_hours: 4.0 }})
        }});
        await syncLive();
      }} catch (_) {{}}
      btn.textContent = 'Làm mới';
    }});

    async function syncLive() {{
      try {{
        const res = await fetch('/api/v1/live/status?user_id=local_user&goal_hours=4.0', {{ headers: portalHeaders() }});
        if (!res.ok) throw new Error('status');
        const data = await res.json();
        const cur = data.current_activity || {{}};
        const today = data.today || {{}};
        const ft = data.focustime || {{}};
        const nudge = data.live_ai_suggestion || {{}};

        document.getElementById('liveDot').style.background = '#138A63';
        document.getElementById('liveStatusText').textContent = 'Trực tiếp 2s';

        const curBadge = document.getElementById('curBadge');
        if (cur.is_tracking) {{
          const lvl = Number(cur.productivity_level || 0);
          const catVi = CAT_VI[cur.category] || cur.category || 'Trung tính';
          curBadge.textContent = cur.is_idle ? 'Đang nghỉ' : catVi;
          styleBadgeByLevel(curBadge, cur.is_idle ? 0 : lvl);
          document.getElementById('curSource').textContent = SRC_VI[cur.source] || 'Thiết bị trực tiếp';
          document.getElementById('curApp').textContent = cur.app_name || 'Màn hình chính macOS';
          document.getElementById('curCtx').textContent = cur.domain ? (cur.domain + (cur.title ? ' (' + cur.title + ')' : '')) : (cur.title || 'Đang mở cửa sổ làm việc');
          document.getElementById('curStreak').textContent = fmtHMS(cur.streak_sec || 0);
        }} else {{
          curBadge.textContent = 'Chờ tín hiệu';
          styleBadgeByLevel(curBadge, 0);
          document.getElementById('curSource').textContent = 'Menu Bar macOS hoặc trình duyệt';
          document.getElementById('curApp').textContent = 'Sẵn sàng bắt đầu chu kỳ làm việc sâu';
          document.getElementById('curCtx').textContent = 'Mở LifeAnalytics trên thanh Menu Bar macOS để tự động ghi nhận cửa sổ và tab đang mở.';
          document.getElementById('curStreak').textContent = '00:00:00';
        }}

        const focusSec = Number(today.focus_work_sec || 0);
        const totalActive = Number(today.total_active_sec || 0);
        const pulse = Math.round(today.productivity_pulse || 0);
        const bandVi = totalActive <= 0
          ? 'Chưa có phiên hôm nay'
          : (BAND_VI[today.pulse_band] || today.pulse_band || 'Đang đo lường');
        document.getElementById('pulseNum').textContent = String(pulse);
        document.getElementById('pulseBand').textContent = bandVi;
        const pFill = document.getElementById('pulseFill');
        pFill.style.width = Math.min(100, Math.max(0, pulse)).toFixed(0) + '%';
        pFill.style.background = totalActive <= 0 ? '#94A3B8' : (pulse >= 75 ? '#138A63' : (pulse >= 60 ? '#1D63ED' : (pulse >= 45 ? '#C97A16' : '#D92D4B')));

        const ratio = Math.min(100, (focusSec / (4 * 3600)) * 100);
        renderBlocks(focusSec);
        document.getElementById('goalSummary').textContent = fmtDur(focusSec) + ' / 4.0h (' + ratio.toFixed(0) + '%)';

        renderHourlyChart(today.hourly_buckets || []);

        if (nudge.headline) document.getElementById('aiHead').textContent = nudge.headline;
        if (nudge.suggestion) document.getElementById('aiBody').textContent = nudge.suggestion;

        document.getElementById('mPulse').textContent = pulse + ' / 100';
        const pNote = document.getElementById('mPulseNote');
        pNote.textContent = bandVi;
        pNote.style.color = totalActive <= 0 ? '#5B6E82' : (pulse >= 60 ? '#138A63' : (pulse >= 45 ? '#5B6E82' : '#C97A16'));
        document.getElementById('mFocus').textContent = fmtDur(focusSec);
        const mPace = document.getElementById('mPace');
        const rawPace = String(today.goal_pace_message || 'On pace');
        mPace.textContent = PACE_VI[rawPace] || rawPace;
        mPace.style.color = totalActive <= 0 ? '#5B6E82' : (rawPace.toLowerCase().includes('tight') ? '#C97A16' : '#138A63');
        document.getElementById('mDistShift').textContent = Number(today.distraction_shifts_per_hour || 0).toFixed(1) + '/h';
        document.getElementById('mSessions').textContent = (today.focus_sessions_completed || 0) + ' phiên hoàn tất';
        document.getElementById('mCommShift').textContent = Number(today.comm_shifts_per_hour || 0).toFixed(1) + '/h';
        document.getElementById('mSwitches').textContent = (today.context_switches || 0) + ' lần chuyển ngữ cảnh';
        document.getElementById('mDistTime').textContent = fmtDur(today.distracting_sec || 0);
        const fScore = Number(today.focus_score || 0);
        const mFs = document.getElementById('mFocusScore');
        mFs.textContent = 'Điểm tập trung ' + fScore.toFixed(1);
        mFs.style.color = fScore >= 70 ? '#138A63' : (fScore >= 50 || totalActive <= 0 ? '#5B6E82' : '#C97A16');

        ftActive = Boolean(ft.is_active);
        const ftBtn = document.getElementById('ftBtn');
        if (ftActive) {{
          selectedLevel = Number(ft.block_level || 1);
          const srvMin = Number(ft.target_minutes || selectedMin);
          if ([15, 30, 50].includes(srvMin)) selectedMin = srvMin;
          syncPortalSegments(selectedMin, selectedLevel, true);
          ftBtn.textContent = 'Dừng Hyper Focus (' + fmtDur(ft.remaining_sec || 0) + ')';
          ftBtn.classList.add('stop');
        }} else {{
          syncPortalSegments(selectedMin, selectedLevel, false);
          ftBtn.textContent = 'Bật Hyper Focus ' + selectedMin + ' phút';
          ftBtn.classList.remove('stop');
        }}

        const fl = today.five_level_breakdown || {{}};
        const totalSec = Math.max(1, today.total_active_sec || 1);
        const levels = [
          ['Tập trung sâu', fl.level_plus_2_sec || 0, '#1D63ED'],
          ['Hiệu quả', fl.level_plus_1_sec || 0, '#138A63'],
          ['Trung tính', fl.level_0_sec || 0, '#94A3B8'],
          ['Trò chuyện & tin tức', fl.level_minus_1_sec || 0, '#C97A16'],
          ['Giải trí & mạng xã hội', fl.level_minus_2_sec || 0, '#D92D4B']
        ];
        document.getElementById('levelsBox').innerHTML = levels.map(([lbl, sec, col]) => {{
          const pct = Math.min(100, (sec / totalSec) * 100);
          return '<div class="lvl-row"><div class="lvl-head"><span>' + lbl + '</span><span>' + fmtDur(sec) + '</span></div>' +
                 '<div class="lvl-bar"><div class="lvl-fill" style="width:' + pct.toFixed(1) + '%;background:' + col + ';"></div></div></div>';
        }}).join('');

        const tops = today.top_activities || [];
        const topBox = document.getElementById('topActBox');
        if (tops.length > 0) {{
          topBox.innerHTML = '<table class="act-table"><thead><tr><th>Ứng dụng / Trang</th><th>Danh mục</th><th>Thời lượng</th><th>Tỷ trọng</th></tr></thead><tbody>' +
            tops.slice(0, 6).map(it => {{
              const safeName = escHtml(it.name || '');
              const safeCat = escHtml(CAT_VI[it.category] || it.category || '');
              return '<tr><td><strong>' + safeName + '</strong></td><td>' + safeCat + '</td><td>' + fmtDur(it.duration_sec) + '</td><td>' + Number(it.share_pct || 0).toFixed(1) + '%</td></tr>';
            }}).join('') + '</tbody></table>';
        }} else {{
          topBox.textContent = 'Chưa ghi nhận hoạt động nào trong hôm nay.';
        }}
      }} catch (_) {{
        document.getElementById('liveDot').style.background = '#C97A16';
        document.getElementById('liveStatusText').textContent = 'Máy chủ ngoại tuyến';
      }}
    }}

    syncLive();
    setInterval(syncLive, 2000);
  </script>
</body>
</html>
"""
