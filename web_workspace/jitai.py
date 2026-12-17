"""
Just-in-Time Adaptive Intervention (JITAI) policy for the Hyper Focus shield.

Two intervention modes are compared per focus session:
- `hard`  : the existing binary block (redirect immediately, no way through).
- `jitai` : a soft block. The gate asks "do you really need this page?", makes the
            user wait a short countdown, then offers a 2-minute exception pass that
            needs a written reason. Friction grows with every pass used; once the
            session budget is spent the shield falls back to a hard block.

All outcome tracking is inferred from signals the backend already receives
(heartbeats, pass requests, shield stop), so both modes are measured the same way:
- `blocked`    : a block episode started
- `returned`   : a productive heartbeat arrived shortly after a block
- `pass`       : an exception pass was granted (hard mode: the plain 2-minute snooze)
- `shield_off` : the shield was switched off shortly after a block

The functions below mutate the per-user FocusTime dict owned by the backend
(`repo.focustime_by_user[uid]`) and never touch I/O.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

INTERVENTION_MODES = ("hard", "jitai")
PASS_SECONDS = 120
MAX_PASSES_PER_SESSION = 2
BASE_COUNTDOWN_SEC = 10
MIN_REASON_CHARS = 5
BLOCK_EPISODE_GAP_SEC = 30  # heartbeats arrive every 2s: one visit must not count as many blocks
OUTCOME_WINDOW_SEC = 120  # how long after a block a return / shield-off is attributed to it
MAX_LOG_ENTRIES = 500


def choose_friction(mode: str, passes_used: int) -> dict[str, Any]:
    """Pick the friction tier for the next block of this session."""
    if mode != "jitai" or passes_used >= MAX_PASSES_PER_SESSION:
        return {"tier": "hard", "countdown_sec": 0, "passes_left": 0}
    return {
        "tier": "soft",
        "countdown_sec": BASE_COUNTDOWN_SEC * (1 + passes_used),
        "passes_left": MAX_PASSES_PER_SESSION - passes_used,
    }


def nudge_message(domain: str, remaining_sec: float, episodes: int) -> str:
    """Reminder text adapted to where the user is in the session."""
    target = domain or "trang này"
    if 0 < remaining_sec <= 300:
        mins = max(1, round(remaining_sec / 60))
        return f"Chỉ còn {mins} phút nữa là xong phiên. {target} vẫn ở đó sau khi bạn hoàn thành."
    if episodes >= 3:
        return f"Đây là lần thứ {episodes} bạn tìm tới {target} trong phiên này. Có việc gì đang làm bạn kẹt không?"
    return f"Bạn có thực sự cần mở {target} ngay bây giờ?"


def _log(ft: dict[str, Any], outcome: str, target: str, now: datetime, **extra: Any) -> None:
    entries = ft.setdefault("interventions", [])
    entries.append(
        {
            "ts": now.isoformat(),
            "mode": ft.get("intervention_mode", "hard"),
            "outcome": outcome,
            "target": target,
            **extra,
        }
    )
    del entries[:-MAX_LOG_ENTRIES]


def _block_is_fresh(ft: dict[str, Any], now: datetime) -> bool:
    last = ft.get("last_block_at")
    return last is not None and (now - last).total_seconds() <= OUTCOME_WINDOW_SEC


def record_block(ft: dict[str, Any], target: str, now: datetime) -> None:
    """Log a block episode, collapsing the repeated heartbeats of one visit."""
    last = ft.get("last_block_at")
    same_visit = (
        ft.get("last_block_target") == target
        and last is not None
        and (now - last).total_seconds() < BLOCK_EPISODE_GAP_SEC
    )
    ft["last_block_at"] = now
    if same_visit:
        return
    ft["last_block_target"] = target
    ft["block_episodes"] = int(ft.get("block_episodes", 0)) + 1
    ft["block_open"] = True
    _log(ft, "blocked", target, now)


def record_productive(ft: dict[str, Any] | None, now: datetime) -> None:
    """A productive heartbeat right after a block means the user went back to work."""
    if not ft or not ft.get("block_open"):
        return
    ft["block_open"] = False
    if _block_is_fresh(ft, now):
        _log(ft, "returned", str(ft.get("last_block_target", "")), now)


def record_stop(ft: dict[str, Any] | None, now: datetime) -> None:
    """Switching the shield off right after a block is the outcome JITAI tries to avoid."""
    if not ft or not ft.get("is_active") or not ft.get("block_open"):
        return
    ft["block_open"] = False
    if _block_is_fresh(ft, now):
        _log(ft, "shield_off", str(ft.get("last_block_target", "")), now)


def record_pass(ft: dict[str, Any], target: str, now: datetime, **extra: Any) -> None:
    """Log that a target was opened for a short while (JITAI pass, or a plain snooze in hard mode)."""
    ft["block_open"] = False
    _log(ft, "pass", target, now, **extra)


def grant_pass(ft: dict[str, Any], target: str, reason: str, now: datetime) -> datetime:
    """Spend one exception pass and return its expiry. Raises ValueError when the policy refuses.

    The caller stores the expiry in the backend's snooze table, which heartbeats already honour.
    """
    if not ft.get("is_active"):
        raise ValueError("Khiên Hyper Focus hiện không bật.")
    passes_used = int(ft.get("passes_used", 0))
    if choose_friction(str(ft.get("intervention_mode", "hard")), passes_used)["tier"] != "soft":
        raise ValueError("Phiên này không còn thẻ ngoại lệ.")
    if not target or target == "__all__":  # "__all__" is the snooze table's wildcard
        raise ValueError("Thiếu trang cần mở.")
    clean_reason = reason.strip()
    if len(clean_reason) < MIN_REASON_CHARS:
        raise ValueError(f"Lý do cần ít nhất {MIN_REASON_CHARS} ký tự.")
    ft["passes_used"] = passes_used + 1
    record_pass(ft, target, now, reason=clean_reason[:200])
    return now + timedelta(seconds=PASS_SECONDS)


def summarize_outcomes(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-mode outcome counts and rates over block episodes (the hard vs. JITAI comparison)."""
    summary: dict[str, dict[str, Any]] = {}
    for entry in entries:
        row = summary.setdefault(
            str(entry.get("mode", "hard")),
            {"blocked": 0, "returned": 0, "pass": 0, "shield_off": 0},
        )
        outcome = str(entry.get("outcome", ""))
        if outcome in row:
            row[outcome] += 1
    for row in summary.values():
        blocks = row["blocked"]
        for outcome in ("returned", "pass", "shield_off"):
            row[f"{outcome}_rate"] = round(row[outcome] / blocks, 3) if blocks else 0.0
    return summary


def outcome_lines(summary: dict[str, dict[str, Any]]) -> list[str]:
    """Vietnamese one-liners for the dashboard, one per mode that has blocked something."""
    labels = {"hard": "Chặn cứng", "jitai": "Chặn mềm thích ứng"}
    return [
        f"{label}: chặn {row['blocked']} lần · quay lại làm việc {row['returned_rate']:.0%} · "
        f"xin mở tạm {row['pass_rate']:.0%} · tắt khiên {row['shield_off_rate']:.0%}"
        for mode, label in labels.items()
        if (row := summary.get(mode)) and row["blocked"]
    ]


def public_state(ft: dict[str, Any] | None) -> dict[str, Any]:
    """JITAI fields merged into the FocusTime state returned by the API."""
    ft = ft or {}
    mode = str(ft.get("intervention_mode", "hard"))
    passes_used = int(ft.get("passes_used", 0))
    friction = choose_friction(mode if ft.get("is_active") else "hard", passes_used)
    return {
        "intervention_mode": mode,
        "friction_tier": friction["tier"],
        "countdown_sec": friction["countdown_sec"],
        "passes_left": friction["passes_left"],
        "block_episodes": int(ft.get("block_episodes", 0)),
        "intervention_summary": summarize_outcomes(ft.get("interventions") or []),
    }

