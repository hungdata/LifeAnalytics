"""
Zero-UAC Windows Registry (`HKCU`), Logon Autostart, Task Scheduler XML Builder,
and Single-Instance Deep-Link (`lifeanalytics://`) IPC for `LifeAnalytics.exe`.

All Registry and IPC backends are injectable so 100% of protocol registration,
Run-key autostart, Task Scheduler XML generation, and `--pair-url` single-instance
wakeup logic can be deterministically unit-tested on macOS, Linux, and Windows.
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape as xml_escape

from windows_app.config import resolve_default_config_dir

URI_SCHEME = "lifeanalytics"
PROTOCOL_ROOT_KEY = r"Software\Classes\lifeanalytics"
PROTOCOL_ICON_KEY = r"Software\Classes\lifeanalytics\DefaultIcon"
PROTOCOL_COMMAND_KEY = r"Software\Classes\lifeanalytics\shell\open\command"
RUN_AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "LifeAnalytics"
SCHEDULED_TASK_NAME = "LifeAnalyticsTrayAgent"
IPC_LOCKFILE_NAME = "instance_ipc.json"


class RegistryBackend:
    """Abstract interface for user-space `HKCU` Registry operations."""

    def set_value(self, subkey: str, name: str, value: str | int, value_type: str = "REG_SZ") -> None:
        raise NotImplementedError

    def get_value(self, subkey: str, name: str) -> Any | None:
        raise NotImplementedError

    def delete_value(self, subkey: str, name: str) -> bool:
        raise NotImplementedError

    def delete_tree(self, subkey: str) -> bool:
        raise NotImplementedError

    def key_exists(self, subkey: str) -> bool:
        raise NotImplementedError


class InMemoryRegistryBackend(RegistryBackend):
    """In-memory `HKCU` Registry double for cross-platform tests and dry-run diagnostics."""

    def __init__(self) -> None:
        self.keys: dict[str, dict[str, tuple[Any, str]]] = {}

    @staticmethod
    def _norm(subkey: str) -> str:
        return subkey.strip("\\").replace("/", "\\")

    def set_value(self, subkey: str, name: str, value: str | int, value_type: str = "REG_SZ") -> None:
        norm_key = self._norm(subkey)
        parts = norm_key.split("\\")
        for idx in range(1, len(parts) + 1):
            prefix = "\\".join(parts[:idx])
            self.keys.setdefault(prefix, {})
        self.keys[norm_key][name] = (value, value_type)

    def get_value(self, subkey: str, name: str) -> Any | None:
        norm_key = self._norm(subkey)
        bucket = self.keys.get(norm_key)
        if bucket is None or name not in bucket:
            return None
        return bucket[name][0]

    def delete_value(self, subkey: str, name: str) -> bool:
        norm_key = self._norm(subkey)
        bucket = self.keys.get(norm_key)
        if bucket is None or name not in bucket:
            return False
        del bucket[name]
        return True

    def delete_tree(self, subkey: str) -> bool:
        norm_key = self._norm(subkey)
        norm_prefix = norm_key.lower()
        to_remove = [
            k
            for k in self.keys
            if k.lower() == norm_prefix or k.lower().startswith(norm_prefix + "\\")
        ]
        for k in to_remove:
            del self.keys[k]
        return bool(to_remove)

    def key_exists(self, subkey: str) -> bool:
        return self._norm(subkey) in self.keys


class WinregRegistryBackend(RegistryBackend):
    """Real Windows `winreg` (`HKEY_CURRENT_USER`) backend requiring zero Administrator UAC."""

    def set_value(self, subkey: str, name: str, value: str | int, value_type: str = "REG_SZ") -> None:
        if sys.platform != "win32":
            return
        import winreg  # type: ignore[import-not-found]

        reg_type = winreg.REG_DWORD if value_type == "REG_DWORD" else winreg.REG_SZ
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            subkey,
            0,
            winreg.KEY_WRITE,
        ) as key:
            winreg.SetValueEx(key, name, 0, reg_type, value)

    def get_value(self, subkey: str, name: str) -> Any | None:
        if sys.platform != "win32":
            return None
        import winreg  # type: ignore[import-not-found]

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, name)
                return val
        except OSError:
            return None

    def delete_value(self, subkey: str, name: str) -> bool:
        if sys.platform != "win32":
            return False
        import winreg  # type: ignore[import-not-found]

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
                return True
        except OSError:
            return False

    def delete_tree(self, subkey: str) -> bool:
        if sys.platform != "win32":
            return False
        import winreg  # type: ignore[import-not-found]

        def _recursive_delete(parent_hive: Any, target: str) -> bool:
            try:
                with winreg.OpenKey(
                    parent_hive,
                    target,
                    0,
                    winreg.KEY_READ | winreg.KEY_WRITE,
                ) as opened:
                    subkeys: list[str] = []
                    idx = 0
                    while True:
                        try:
                            subkeys.append(winreg.EnumKey(opened, idx))
                            idx += 1
                        except OSError:
                            break
                for child in subkeys:
                    _recursive_delete(parent_hive, f"{target}\\{child}")
                winreg.DeleteKey(parent_hive, target)
                return True
            except OSError:
                return False

        return _recursive_delete(winreg.HKEY_CURRENT_USER, subkey)

    def key_exists(self, subkey: str) -> bool:
        if sys.platform != "win32":
            return False
        import winreg  # type: ignore[import-not-found]

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ):
                return True
        except OSError:
            return False


_FALLBACK_POSIX_REGISTRY = InMemoryRegistryBackend()


def default_registry_backend() -> RegistryBackend:
    if sys.platform == "win32":
        return WinregRegistryBackend()
    return _FALLBACK_POSIX_REGISTRY


def resolve_app_executable_and_args(
    exe_path: str | Path | None = None,
) -> tuple[str, list[str]]:
    """
    Determine the launch executable and base module args.
    When frozen by PyInstaller (`sys.frozen`) or when an explicit `.exe` path is given,
    launches `LifeAnalytics.exe` directly; otherwise uses `pythonw.exe -m windows_app` / `sys.executable -m windows_app`.
    """
    if exe_path is not None:
        exe_str = str(exe_path)
        if exe_str.lower().endswith(".exe") and not exe_str.lower().endswith(("python.exe", "pythonw.exe", "python3.exe")):
            return exe_str, []
        return exe_str, ["-m", "windows_app"]

    if getattr(sys, "frozen", False):
        return sys.executable, []

    py_exe = sys.executable
    if sys.platform == "win32" and py_exe.lower().endswith("python.exe"):
        pythonw = Path(py_exe).with_name("pythonw.exe")
        if pythonw.exists():
            py_exe = str(pythonw)
    return py_exe, ["-m", "windows_app"]


def format_windows_command_line(executable: str, args: list[str] | None = None) -> str:
    parts = [f'"{executable}"']
    for arg in args or []:
        if arg == '"%1"' or (arg.startswith('"') and arg.endswith('"')):
            parts.append(arg)
        elif " " in arg or "\t" in arg or "%" in arg:
            parts.append(f'"{arg}"')
        else:
            parts.append(arg)
    return " ".join(parts)


def register_uri_protocol(
    exe_path: str | Path | None = None,
    icon_path: str | Path | None = None,
    registry: RegistryBackend | None = None,
) -> dict[str, str]:
    """
    Register `lifeanalytics://` under `HKCU\\Software\\Classes\\lifeanalytics` (zero UAC).
    """
    reg = registry or default_registry_backend()
    executable, base_args = resolve_app_executable_and_args(exe_path)
    open_cmd = format_windows_command_line(executable, [*base_args, "--pair-url", '"%1"'])
    resolved_icon = str(icon_path) if icon_path else executable

    reg.set_value(PROTOCOL_ROOT_KEY, "", "URL:LifeAnalytics Protocol")
    reg.set_value(PROTOCOL_ROOT_KEY, "URL Protocol", "")
    reg.set_value(PROTOCOL_ICON_KEY, "", f'"{resolved_icon}",0')
    reg.set_value(PROTOCOL_COMMAND_KEY, "", open_cmd)
    return {
        "scheme": URI_SCHEME,
        "registry_key": f"HKCU\\{PROTOCOL_ROOT_KEY}",
        "command": open_cmd,
        "icon": f'"{resolved_icon}",0',
    }


def unregister_uri_protocol(registry: RegistryBackend | None = None) -> bool:
    reg = registry or default_registry_backend()
    return reg.delete_tree(PROTOCOL_ROOT_KEY)


def is_uri_protocol_registered(registry: RegistryBackend | None = None) -> bool:
    reg = registry or default_registry_backend()
    cmd = reg.get_value(PROTOCOL_COMMAND_KEY, "")
    url_proto = reg.get_value(PROTOCOL_ROOT_KEY, "URL Protocol")
    return isinstance(cmd, str) and "--pair-url" in cmd and url_proto is not None


def enable_autostart(
    exe_path: str | Path | None = None,
    registry: RegistryBackend | None = None,
) -> dict[str, str]:
    """Register `LifeAnalytics` in `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`."""
    reg = registry or default_registry_backend()
    executable, base_args = resolve_app_executable_and_args(exe_path)
    run_cmd = format_windows_command_line(executable, base_args)
    reg.set_value(RUN_AUTOSTART_KEY, RUN_VALUE_NAME, run_cmd)
    return {
        "status": "enabled",
        "registry_key": f"HKCU\\{RUN_AUTOSTART_KEY}",
        "value_name": RUN_VALUE_NAME,
        "command": run_cmd,
    }


def disable_autostart(registry: RegistryBackend | None = None) -> dict[str, Any]:
    """Remove `LifeAnalytics` from `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`."""
    reg = registry or default_registry_backend()
    removed = reg.delete_value(RUN_AUTOSTART_KEY, RUN_VALUE_NAME)
    return {
        "status": "disabled",
        "removed": removed,
        "registry_key": f"HKCU\\{RUN_AUTOSTART_KEY}",
        "value_name": RUN_VALUE_NAME,
    }


def is_autostart_enabled(registry: RegistryBackend | None = None) -> bool:
    reg = registry or default_registry_backend()
    val = reg.get_value(RUN_AUTOSTART_KEY, RUN_VALUE_NAME)
    return isinstance(val, str) and bool(val.strip())


def build_scheduled_task_xml(
    exe_path: str | Path | None = None,
    arguments: str | None = None,
    user_id: str = "",
    working_directory: str = "",
    description: str = "LifeAnalytics Real-Time Productivity & Hyper-Focus System Tray Agent",
) -> str:
    """
    Build a Windows Task Scheduler 1.2 XML definition for user logon startup
    at `LeastPrivilege` (zero UAC elevation prompt, battery-friendly, single-instance).
    """
    executable, base_args = resolve_app_executable_and_args(exe_path)
    if arguments is None:
        arguments_str = " ".join(
            f'"{a}"' if (" " in a and not a.startswith('"')) else a for a in base_args
        )
    else:
        arguments_str = arguments

    esc_desc = xml_escape(description)
    esc_cmd = xml_escape(executable)
    esc_args = xml_escape(arguments_str)
    esc_user = xml_escape(user_id.strip())
    esc_wd = xml_escape(working_directory.strip() or str(Path(executable).resolve().parent))

    user_id_tag = f"\n      <UserId>{esc_user}</UserId>" if esc_user else ""
    args_tag = f"\n      <Arguments>{esc_args}</Arguments>" if esc_args else ""

    return (
        '<?xml version="1.0" encoding="UTF-16"?>\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\n'
        "  <RegistrationInfo>\n"
        "    <Author>LifeAnalytics</Author>\n"
        f"    <Description>{esc_desc}</Description>\n"
        f"    <URI>\\{SCHEDULED_TASK_NAME}</URI>\n"
        "  </RegistrationInfo>\n"
        "  <Triggers>\n"
        "    <LogonTrigger>\n"
        "      <Enabled>true</Enabled>"
        f"{user_id_tag}\n"
        "      <Delay>PT5S</Delay>\n"
        "    </LogonTrigger>\n"
        "  </Triggers>\n"
        "  <Principals>\n"
        '    <Principal id="Author">\n'
        f"{'      <UserId>' + esc_user + '</UserId>' + chr(10) if esc_user else ''}"
        "      <LogonType>InteractiveToken</LogonType>\n"
        "      <RunLevel>LeastPrivilege</RunLevel>\n"
        "    </Principal>\n"
        "  </Principals>\n"
        "  <Settings>\n"
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\n"
        "    <AllowHardTerminate>true</AllowHardTerminate>\n"
        "    <StartWhenAvailable>true</StartWhenAvailable>\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\n"
        "    <IdleSettings>\n"
        "      <StopOnIdleEnd>false</StopOnIdleEnd>\n"
        "      <RestartOnIdle>false</RestartOnIdle>\n"
        "    </IdleSettings>\n"
        "    <AllowStartOnDemand>true</AllowStartOnDemand>\n"
        "    <Enabled>true</Enabled>\n"
        "    <Hidden>false</Hidden>\n"
        "    <RunOnlyIfIdle>false</RunOnlyIfIdle>\n"
        "    <WakeToRun>false</WakeToRun>\n"
        "    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\n"
        "    <Priority>7</Priority>\n"
        "  </Settings>\n"
        '  <Actions Context="Author">\n'
        "    <Exec>\n"
        f"      <Command>{esc_cmd}</Command>"
        f"{args_tag}\n"
        f"      <WorkingDirectory>{esc_wd}</WorkingDirectory>\n"
        "    </Exec>\n"
        "  </Actions>\n"
        "</Task>\n"
    )


def register_scheduled_task_windows(
    xml_content: str,
    task_name: str = SCHEDULED_TASK_NAME,
    config_dir: Path | None = None,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
) -> bool:
    """Register the logon XML task via `schtasks.exe` on Windows (or via injectable test runner)."""
    cdir = Path(config_dir) if config_dir else resolve_default_config_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    xml_path = cdir / f"{task_name}.xml"
    xml_path.write_bytes(xml_content.encode("utf-16"))
    cmd = ["schtasks.exe", "/Create", "/TN", task_name, "/XML", str(xml_path), "/F"]
    if runner is not None:
        res = runner(cmd)
        return res.returncode == 0
    if sys.platform != "win32":
        return False
    res = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=10.0)
    return res.returncode == 0


class SingleInstanceDeepLinkServer:
    """
    Localhost (`127.0.0.1`) authenticated single-instance IPC server & lockfile manager.

    When Windows invokes `LifeAnalytics.exe --pair-url "lifeanalytics://pair?token=..."`,
    the short-lived helper process reads `instance_ipc.json`, authenticates with the per-user
    `ipc_secret`, and delivers the deep-link callback directly to the running System Tray instance.
    """

    def __init__(
        self,
        on_deep_link: Callable[[str], None],
        config_dir: Path | None = None,
        on_activate: Callable[[], None] | None = None,
    ) -> None:
        self.on_deep_link = on_deep_link
        self.on_activate = on_activate
        self.config_dir = Path(config_dir) if config_dir else resolve_default_config_dir()
        self.lockfile_path = self.config_dir / IPC_LOCKFILE_NAME
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self.port: int = 0
        self.ipc_secret: str = secrets.token_hex(24)

    def start(self) -> bool:
        """
        Start listening on `127.0.0.1:0` and publish `instance_ipc.json`.
        Returns `False` if another live instance already owns the IPC channel.
        """
        if ping_running_instance(config_dir=self.config_dir):
            return False

        self.config_dir.mkdir(parents=True, exist_ok=True)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(8)
        srv.settimeout(0.4)
        self._sock = srv
        self.port = int(srv.getsockname()[1])

        meta = {
            "pid": os.getpid(),
            "port": self.port,
            "ipc_secret": self.ipc_secret,
        }
        self.lockfile_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        if sys.platform != "win32":
            try:
                os.chmod(self.lockfile_path, 0o600)
            except OSError:
                pass

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._serve_loop,
            name="LifeAnalyticsSingleInstanceIPC",
            daemon=True,
        )
        self._thread.start()
        return True

    def _serve_loop(self) -> None:
        assert self._sock is not None
        while not self._stop_event.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    conn.settimeout(2.0)
                    raw = conn.recv(16384)
                    if not raw:
                        continue
                    msg = json.loads(raw.decode("utf-8"))
                    if not isinstance(msg, dict) or not secrets.compare_digest(
                        str(msg.get("ipc_secret", "")),
                        self.ipc_secret,
                    ):
                        conn.sendall(b'{"status":"unauthorized"}')
                        continue
                    action = str(msg.get("action", ""))
                    if action == "ping":
                        conn.sendall(b'{"status":"alive"}')
                    elif action == "activate":
                        if self.on_activate is not None:
                            self.on_activate()
                        conn.sendall(b'{"status":"activated"}')
                    elif action == "pair_url":
                        pair_url = str(msg.get("url", "")).strip()
                        if pair_url:
                            self.on_deep_link(pair_url)
                        if self.on_activate is not None:
                            self.on_activate()
                        conn.sendall(b'{"status":"delivered"}')
                    else:
                        conn.sendall(b'{"status":"unknown_action"}')
                except Exception:  # noqa: BLE001
                    try:
                        conn.sendall(b'{"status":"error"}')
                    except OSError:
                        pass

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        try:
            if self.lockfile_path.exists():
                data = json.loads(self.lockfile_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and int(data.get("pid", -1)) == os.getpid():
                    self.lockfile_path.unlink()
        except (OSError, ValueError, json.JSONDecodeError):
            pass


def _send_ipc_message(
    payload: dict[str, Any],
    config_dir: Path | None = None,
    timeout_sec: float = 1.5,
) -> dict[str, Any] | None:
    cdir = Path(config_dir) if config_dir else resolve_default_config_dir()
    lockfile = cdir / IPC_LOCKFILE_NAME
    if not lockfile.exists():
        return None
    try:
        meta = json.loads(lockfile.read_text(encoding="utf-8"))
        port = int(meta["port"])
        secret = str(meta["ipc_secret"])
    except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError):
        return None

    wire = json.dumps({**payload, "ipc_secret": secret}).encode("utf-8")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout_sec) as sock:
            sock.settimeout(timeout_sec)
            sock.sendall(wire)
            resp = sock.recv(4096)
            if not resp:
                return None
            parsed = json.loads(resp.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def ping_running_instance(config_dir: Path | None = None) -> bool:
    resp = _send_ipc_message({"action": "ping"}, config_dir=config_dir, timeout_sec=0.8)
    return bool(resp and resp.get("status") == "alive")


def activate_running_instance(config_dir: Path | None = None) -> bool:
    resp = _send_ipc_message({"action": "activate"}, config_dir=config_dir, timeout_sec=1.0)
    return bool(resp and resp.get("status") == "activated")


def send_deep_link_to_running_instance(
    pair_url: str,
    config_dir: Path | None = None,
    timeout_sec: float = 1.5,
) -> bool:
    """
    Forward a `lifeanalytics://...` callback URL to the running tray application.
    Returns `True` when delivered to a running primary instance, `False` otherwise.
    """
    resp = _send_ipc_message(
        {"action": "pair_url", "url": pair_url.strip()},
        config_dir=config_dir,
        timeout_sec=timeout_sec,
    )
    return bool(resp and resp.get("status") == "delivered")
