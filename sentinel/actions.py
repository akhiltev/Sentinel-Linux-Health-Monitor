"""Safe, user-confirmed process termination with an audit log.

Rules enforced here (not in the UI, so they cannot be bypassed by a client):
  * a protected list of OS-critical processes can never be terminated
  * Sentinel itself and its parent chain are protected
  * only processes owned by the current user can be terminated
  * the (pid, create_time) pair must match, so a reused PID is never killed
  * graceful terminate first; force-kill only on an explicit second request
  * every attempt (including refusals and dry runs) is written to the audit log
"""

import json
import os
import time
from pathlib import Path
from typing import Dict, Optional, Set

import psutil

from .collector import IS_WINDOWS, current_user

PROTECTED_WINDOWS = {
    "system", "system idle process", "registry", "smss.exe", "csrss.exe",
    "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe",
    "dwm.exe", "fontdrvhost.exe", "explorer.exe", "sihost.exe", "ctfmon.exe",
    "lsaiso.exe", "memory compression", "secure system", "taskhostw.exe",
    "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
    "msmpeng.exe", "wudfhost.exe", "spoolsv.exe", "powershell.exe", "cmd.exe",
    "conhost.exe", "windowsterminal.exe", "code.exe",
}
PROTECTED_LINUX = {
    "systemd", "init", "kthreadd", "sshd", "xorg", "xwayland", "gnome-shell",
    "kwin_x11", "kwin_wayland", "plasmashell", "dbus-daemon", "dbus-broker",
    "networkmanager", "systemd-logind", "systemd-journald", "udevd",
    "systemd-udevd", "login", "bash", "zsh", "sh", "fish", "tmux", "screen",
    "gdm", "lightdm", "sddm", "pulseaudio", "pipewire", "wireplumber",
    "dockerd", "containerd", "containerd-shim", "cron", "crond", "atd",
    "rsyslogd", "systemd-resolved", "systemd-timesyncd", "systemd-networkd",
    "polkitd", "agetty", "getty", "mysqld", "mariadbd", "postgres",
    "nginx", "apache2", "httpd", "cupsd", "avahi-daemon", "wpa_supplicant",
    "dhclient", "chronyd", "ntpd", "snapd", "rpcbind", "auditd", "irqbalance",
    "gnome-session-binary", "gnome-terminal-server", "konsole", "xterm",
}


def protected_names() -> Set[str]:
    return PROTECTED_WINDOWS if IS_WINDOWS else PROTECTED_LINUX


def _protected_pids() -> Set[int]:
    pids = {0, 1, 4, os.getpid()}
    try:
        for parent in psutil.Process().parents():
            pids.add(parent.pid)
    except Exception:
        pass
    return pids


def check_allowed(pid: int, create_time: Optional[float]) -> Dict:
    """Return {'ok': bool, 'reason': str, 'name': str}."""
    try:
        p = psutil.Process(pid)
        name = p.name()
        if create_time is not None and abs(p.create_time() - create_time) > 1.0:
            return {"ok": False, "name": name,
                    "reason": "Process identity changed (PID was reused)."}
    except psutil.NoSuchProcess:
        return {"ok": False, "name": "?", "reason": "Process no longer exists."}
    except psutil.AccessDenied:
        return {"ok": False, "name": "?", "reason": "Access denied."}

    if pid in _protected_pids():
        return {"ok": False, "name": name,
                "reason": "Protected: Sentinel or its parent process."}
    if name.lower() in protected_names():
        return {"ok": False, "name": name,
                "reason": f"Protected system/shell process ({name})."}
    try:
        owner = p.username()
    except Exception:
        owner = None
    me = current_user()
    if owner is None or me is None or owner.lower() != me.lower():
        return {"ok": False, "name": name,
                "reason": "Not owned by the current user."}
    return {"ok": True, "name": name, "reason": "Allowed."}


class ActionManager:
    def __init__(self, data_dir: Path, dry_run: bool = False,
                 grace_s: float = 5.0):
        self.dry_run = dry_run
        self.grace_s = grace_s
        self.audit_path = Path(data_dir) / "audit.jsonl"
        self.audit_path.parent.mkdir(parents=True, exist_ok=True)

    def audit(self, entry: Dict) -> None:
        entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), **entry}
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def recent_audit(self, limit: int = 20):
        if not self.audit_path.exists():
            return []
        lines = self.audit_path.read_text(encoding="utf-8").splitlines()[-limit:]
        return [json.loads(l) for l in reversed(lines) if l.strip()]

    def terminate(self, pid: int, create_time: Optional[float],
                  force: bool = False, reason: str = "") -> Dict:
        verdict = check_allowed(pid, create_time)
        base = {"pid": pid, "name": verdict["name"], "force": force,
                "reason": reason, "dry_run": self.dry_run}
        if not verdict["ok"]:
            res = {**base, "ok": False, "outcome": "refused",
                   "message": verdict["reason"]}
            self.audit(res)
            return res
        if self.dry_run:
            res = {**base, "ok": True, "outcome": "dry_run",
                   "message": f"Dry run: would terminate {verdict['name']} (PID {pid})."}
            self.audit(res)
            return res
        try:
            p = psutil.Process(pid)
            if force:
                p.kill()
            else:
                p.terminate()
            try:
                p.wait(timeout=self.grace_s)
                res = {**base, "ok": True, "outcome": "terminated",
                       "message": f"{verdict['name']} (PID {pid}) was closed."}
            except psutil.TimeoutExpired:
                res = {**base, "ok": False, "outcome": "still_running",
                       "message": (f"{verdict['name']} did not exit within "
                                   f"{self.grace_s:.0f}s. You can force-kill it.")}
        except psutil.NoSuchProcess:
            res = {**base, "ok": True, "outcome": "terminated",
                   "message": "Process already exited."}
        except psutil.AccessDenied:
            res = {**base, "ok": False, "outcome": "denied",
                   "message": "Operating system denied the request."}
        self.audit(res)
        return res
