"""
LifeAnalytics Native Windows 10/11 System Tray Agent (`windows_app`).

Provides:
- `%APPDATA%\\LifeAnalytics\\config.json` atomic config + `HKCU\\Software\\LifeAnalytics` Registry sync
- Zero-UAC `lifeanalytics://` custom URI protocol, `HKCU\\...\\Run` autostart, Task Scheduler XML & single-instance IPC
- 24-browser Windows Hyper-Focus distraction rules (Level 1 & Level 2) with 5.0s safe grace cooldown
- `WindowsAgentViewModel`: Google PKCE pairing, 2.0s local / 5.0s cloud heartbeat, and 0.6s 2-layer Hyper-Focus guard
- Per-Monitor-V2 High-DPI Win32 System Tray, `388px` Daylight Porcelain Popover, `560x390` non-locking Floating Shield,
  and headless Pillow UI preview renderer.
"""

from __future__ import annotations

__version__ = "7.0.0"

__all__ = [
    "__version__",
]
