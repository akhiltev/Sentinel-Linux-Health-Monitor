"""Telemetry collection for Linux and Windows (via psutil)."""

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import psutil

IS_WINDOWS = os.name == "nt"
MB = 1024 * 1024


def system_drive() -> str:
    return (os.environ.get("SystemDrive", "C:") + "\\") if IS_WINDOWS else "/"


class TempReader:
    """CPU/ACPI temperature in Celsius, refreshed in the background.

    Linux  : psutil.sensors_temperatures()
    Windows: ACPI thermal-zone performance counter (1 K resolution, no admin).
    """

    def __init__(self, ttl: float = 15.0):
        self.ttl = ttl
        self.value: Optional[float] = None
        self._last = 0.0
        self._busy = False
        self._failures = 0

    def read(self) -> Optional[float]:
        if time.time() - self._last > self.ttl and not self._busy and self._failures < 3:
            self._busy = True
            threading.Thread(target=self._refresh, daemon=True).start()
        return self.value

    def _refresh(self) -> None:
        try:
            v = self._read_windows() if IS_WINDOWS else self._read_linux()
            if v is None:
                self._failures += 1
            else:
                self.value = v
                self._failures = 0
        except Exception:
            self._failures += 1
        finally:
            self._last = time.time()
            self._busy = False

    @staticmethod
    def _read_linux() -> Optional[float]:
        if not hasattr(psutil, "sensors_temperatures"):
            return None
        data = psutil.sensors_temperatures()
        if not data:
            return None
        for name in ("coretemp", "k10temp", "cpu_thermal", "acpitz"):
            if name in data and data[name]:
                return max(t.current for t in data[name])
        return max(t.current for entries in data.values() for t in entries)

    @staticmethod
    def _read_windows() -> Optional[float]:
        cmd = [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation"
            " | ForEach-Object { $_.Name + '=' + $_.Temperature }",
        ]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                             creationflags=0x08000000).stdout
        zones: Dict[str, float] = {}
        for line in out.splitlines():
            if "=" not in line:
                continue
            name, _, val = line.partition("=")
            try:
                kelvin = float(val)
            except ValueError:
                continue
            if kelvin > 200:
                zones[name.strip()] = kelvin - 273.15
        if not zones:
            return None
        for name, c in zones.items():
            if "CPU" in name.upper():
                return c
        return max(zones.values())


def sample_system(temp: TempReader, drive: str) -> Dict:
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    du = psutil.disk_usage(drive)
    return {
        "ts": time.time(),
        "cpu_pct": psutil.cpu_percent(None),
        "mem_total_mb": vm.total / MB,
        "mem_avail_mb": vm.available / MB,
        "swap_used_pct": sw.percent if sw.total else None,
        "disk_free_pct": du.free / du.total * 100.0,
        "cpu_temp_c": temp.read(),
    }


@dataclass
class ProcInfo:
    pid: int
    create_time: float
    name: str
    user: Optional[str]
    cmd: List[str]
    cpu: float      # percent of ONE core (100 = one full core)
    rss: int        # bytes


class ProcessScanner:
    """Scans all visible processes; caches static fields (user, cmdline)."""

    def __init__(self):
        self._static: Dict[Tuple[int, float], Tuple[str, Optional[str], List[str]]] = {}

    def scan(self) -> List[ProcInfo]:
        out: List[ProcInfo] = []
        alive = set()
        for p in psutil.process_iter():
            try:
                if p.pid == 0:   # Windows "System Idle Process"
                    continue
                with p.oneshot():
                    ct = p.create_time()
                    key = (p.pid, ct)
                    alive.add(key)
                    cpu = p.cpu_percent(None)
                    rss = p.memory_info().rss
                    st = self._static.get(key)
                    if st is None:
                        name = p.name()
                        try:
                            user = p.username()
                        except (psutil.AccessDenied, KeyError):
                            user = None
                        try:
                            cmd = p.cmdline()
                        except (psutil.AccessDenied, psutil.ZombieProcess):
                            cmd = []
                        st = (name, user, cmd)
                        self._static[key] = st
                out.append(ProcInfo(p.pid, ct, st[0], st[1], st[2], cpu, rss))
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        for k in list(self._static):
            if k not in alive:
                del self._static[k]
        return out


def is_elevated() -> bool:
    """True when running as root (POSIX) or an elevated Administrator (Windows)."""
    try:
        if IS_WINDOWS:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:
        return False


def current_user() -> Optional[str]:
    try:
        return psutil.Process().username()
    except Exception:
        return None
