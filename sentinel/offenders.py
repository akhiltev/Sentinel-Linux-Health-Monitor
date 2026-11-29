"""Sustained-offender detection.

An outside tool cannot see a code loop inside a program. It can see the
*pattern* a runaway loop or leak produces, so Sentinel flags a process when:
  * CPU      : at least ``cpu_core_pct`` of one core for ``sustain_s`` seconds.
  * Leak     : resident memory grows steadily at >= ``leak_mb_min`` MB/min.
Processes are also rolled up per application (e.g. all Chrome processes).
"""

from collections import deque
from typing import Deque, Dict, List, Optional, Tuple

from .collector import ProcInfo, MB
from .config import Config
from .predict import linear_fit, fmt_duration

Key = Tuple[int, float]


def app_name(name: str) -> str:
    n = name.lower()
    return n[:-4] if n.endswith(".exe") else n


class OffenderTracker:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.hist: Dict[Key, Deque[Tuple[float, float, int]]] = {}
        self.first_seen: Dict[Key, float] = {}
        self.busy_since: Dict[Key, Optional[float]] = {}

    def update(self, procs: List[ProcInfo], now: float) -> List[Dict]:
        cfg = self.cfg
        keep = max(cfg.sustain_s, cfg.leak_window_s) * 1.5
        alive = set()
        findings: List[Dict] = []
        total_cpu = sum(p.cpu for p in procs) or 1.0

        for p in procs:
            key = (p.pid, p.create_time)
            alive.add(key)
            h = self.hist.setdefault(key, deque())
            self.first_seen.setdefault(key, now)
            h.append((now, p.cpu, p.rss))
            while h and h[0][0] < now - keep:
                h.popleft()

            # --- sustained CPU ---
            if p.cpu >= cfg.cpu_core_pct:
                if self.busy_since.get(key) is None:
                    self.busy_since[key] = now
            else:
                self.busy_since[key] = None
            since = self.busy_since.get(key)
            cpu_dur = (now - since) if since is not None else 0.0
            cpu_flag = cpu_dur >= cfg.sustain_s

            # --- memory growth ---
            leak_mb_min = 0.0
            leak_flag = False
            pts = [(t, r) for t, _, r in h if t >= now - cfg.leak_window_s]
            if len(pts) >= 5 and pts[-1][0] - pts[0][0] >= cfg.leak_window_s * 0.6:
                fit = linear_fit([t - now for t, _ in pts], [r / MB for _, r in pts])
                if fit and fit.r2 >= 0.7 and fit.slope > 0:
                    leak_mb_min = fit.slope * 60
                    leak_flag = leak_mb_min >= cfg.leak_mb_min

            if not (cpu_flag or leak_flag):
                continue

            kinds = []
            reasons = []
            if cpu_flag:
                kinds.append("cpu")
                reasons.append(
                    f"has used {p.cpu:.0f}% of a CPU core for {fmt_duration(cpu_dur)}")
            if leak_flag:
                kinds.append("memory")
                reasons.append(
                    f"memory is growing by {leak_mb_min:.0f} MB/min "
                    f"(now {p.rss / MB:.0f} MB)")
            findings.append({
                "pid": p.pid, "create_time": p.create_time, "name": p.name,
                "app": app_name(p.name), "user": p.user,
                "cmd": " ".join(p.cmd)[:300],
                "kinds": kinds, "cpu_pct": round(p.cpu, 1),
                "cpu_share_pct": round(p.cpu / total_cpu * 100, 1),
                "rss_mb": round(p.rss / MB, 1),
                "leak_mb_min": round(leak_mb_min, 1),
                "busy_for_s": round(cpu_dur, 1),
                "reason": f"{p.name} (PID {p.pid}) " + " and ".join(reasons) + ".",
            })

        for k in list(self.hist):
            if k not in alive:
                self.hist.pop(k, None)
                self.first_seen.pop(k, None)
                self.busy_since.pop(k, None)

        findings.sort(key=lambda f: (f["cpu_pct"] if "cpu" in f["kinds"] else 0)
                      + f["leak_mb_min"], reverse=True)
        return findings

    def leak_rate(self, key: Key, now: float) -> float:
        """MB/s growth for one process (0 if unknown)."""
        h = self.hist.get(key)
        if not h:
            return 0.0
        pts = [(t - now, r / MB) for t, _, r in h if t >= now - self.cfg.leak_window_s]
        fit = linear_fit([a for a, _ in pts], [b for _, b in pts]) if len(pts) >= 5 else None
        return max(0.0, fit.slope) if fit else 0.0


def top_apps(procs: List[ProcInfo], limit: int = 8) -> List[Dict]:
    """Roll processes up by application name."""
    agg: Dict[str, Dict] = {}
    for p in procs:
        a = agg.setdefault(app_name(p.name), {"app": app_name(p.name),
                                              "cpu_pct": 0.0, "rss_mb": 0.0,
                                              "procs": 0})
        a["cpu_pct"] += p.cpu
        a["rss_mb"] += p.rss / MB
        a["procs"] += 1
    rows = sorted(agg.values(), key=lambda a: a["cpu_pct"] + a["rss_mb"] / 100,
                  reverse=True)[:limit]
    for r in rows:
        r["cpu_pct"] = round(r["cpu_pct"], 1)
        r["rss_mb"] = round(r["rss_mb"], 1)
    return rows
