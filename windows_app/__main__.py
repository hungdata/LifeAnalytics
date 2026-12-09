"""
CLI & GUI Entrypoint for `LifeAnalytics` Windows 10/11 Native System Tray Application.

Supports Contract C CLI modes:
- `--headless-once`: prints 1 JSON observation (`source="windows_native_app"`, `os_platform="windows"`, `supported_browsers_count=24`)
- `--verify-shield-self-test`: runs 24-browser rule, exemption, `560x390` geometry, `Esc` & pixel self-test
- `--render-ui-preview <dir>`: generates 5 Daylight Porcelain PNG sheets (`08_..12_`) via Pillow
- `--register-protocol` / `--unregister-protocol`: manages `HKCU\\Software\\Classes\\lifeanalytics`
- `--enable-autostart` / `--disable-autostart`: manages `HKCU\\...\\CurrentVersion\\Run`
- `--pair-url <lifeanalytics://...>`: wakes running tray instance over localhost IPC or persists callback
- Default (no CLI flag): launches the High-DPI Win32 System Tray + 0.6s Hyper-Focus Guard GUI.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from windows_app.agent_vm import apply_deep_link_to_config, collect_native_windows_observation
from windows_app.config import WindowsAppConfig
from windows_app.registry_and_startup import (
    activate_running_instance,
    build_scheduled_task_xml,
    disable_autostart,
    enable_autostart,
    register_uri_protocol,
    send_deep_link_to_running_instance,
    unregister_uri_protocol,
)
from windows_app.tray_and_ui import (
    WindowsTrayApplication,
    render_windows_ui_previews,
    verify_windows_shield_self_test,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="LifeAnalytics",
        description="LifeAnalytics Native Windows 10/11 System Tray & 2-Layer Hyper-Focus Agent",
    )
    parser.add_argument(
        "--headless-once",
        action="store_true",
        help="Capture one native Windows observation, print JSON, and exit 0.",
    )
    parser.add_argument(
        "--verify-shield-self-test",
        action="store_true",
        help="Run Hyper-Focus rule, safe-exemption, 560x390 floating shield & pixel self-test.",
    )
    parser.add_argument(
        "--render-ui-preview",
        metavar="OUTPUT_DIR",
        help="Render 5 Daylight Porcelain Windows UI PNG previews into OUTPUT_DIR and exit 0.",
    )
    parser.add_argument(
        "--register-protocol",
        action="store_true",
        help="Register zero-UAC HKCU lifeanalytics:// custom URI protocol.",
    )
    parser.add_argument(
        "--unregister-protocol",
        action="store_true",
        help="Remove HKCU lifeanalytics:// custom URI protocol.",
    )
    parser.add_argument(
        "--enable-autostart",
        action="store_true",
        help="Enable HKCU CurrentVersion\\Run logon autostart for LifeAnalytics.",
    )
    parser.add_argument(
        "--disable-autostart",
        action="store_true",
        help="Disable HKCU CurrentVersion\\Run logon autostart for LifeAnalytics.",
    )
    parser.add_argument(
        "--print-task-xml",
        action="store_true",
        help="Print Windows Task Scheduler LeastPrivilege logon XML and exit 0.",
    )
    parser.add_argument(
        "--pair-url",
        metavar="LIFEANALYTICS_URL",
        help="Handle a lifeanalytics:// deep-link callback (forwards to running tray instance or saves token).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.headless_once:
        obs = collect_native_windows_observation(enrich_browser=True)
        print(json.dumps(obs.to_headless_dict(), ensure_ascii=False))
        return 0

    if args.verify_shield_self_test:
        try:
            report = verify_windows_shield_self_test()
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write(f"SHIELD_SELF_TEST_FAILED: {exc}\n")
            return 1
        print(json.dumps(report, ensure_ascii=False))
        return 0

    if args.render_ui_preview:
        files = render_windows_ui_previews(Path(args.render_ui_preview))
        print(
            json.dumps(
                {
                    "status": "ok",
                    "rendered_count": len(files),
                    "files": [str(p) for p in files],
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.register_protocol:
        icon_candidate = Path(__file__).resolve().parent / "build" / "AppIcon.ico"
        info = register_uri_protocol(icon_path=icon_candidate if icon_candidate.exists() else None)
        print(json.dumps({"status": "registered", **info}, ensure_ascii=False))
        return 0

    if args.unregister_protocol:
        removed = unregister_uri_protocol()
        print(json.dumps({"status": "unregistered", "removed": removed}, ensure_ascii=False))
        return 0

    if args.enable_autostart:
        cfg = WindowsAppConfig()
        info = enable_autostart()
        cfg.update(autostart_enabled=True)
        print(json.dumps(info, ensure_ascii=False))
        return 0

    if args.disable_autostart:
        cfg = WindowsAppConfig()
        info = disable_autostart()
        cfg.update(autostart_enabled=False)
        print(json.dumps(info, ensure_ascii=False))
        return 0

    if args.print_task_xml:
        print(build_scheduled_task_xml(), end="")
        return 0

    if args.pair_url:
        cfg = WindowsAppConfig()
        delivered = send_deep_link_to_running_instance(args.pair_url, config_dir=cfg.config_dir)
        if delivered:
            print(json.dumps({"status": "forwarded_to_running_instance"}, ensure_ascii=False))
            return 0
        applied = apply_deep_link_to_config(args.pair_url, cfg)
        if not applied.get("ok"):
            sys.stderr.write(f"Invalid lifeanalytics:// URL: {applied.get('reason')}\n")
            return 1
        print(json.dumps({"status": "persisted_offline", **applied}, ensure_ascii=False))
        return 0

    cfg = WindowsAppConfig()
    if activate_running_instance(config_dir=cfg.config_dir):
        return 0

    app = WindowsTrayApplication()
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
