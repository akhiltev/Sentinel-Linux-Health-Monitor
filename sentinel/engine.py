"""Engine: sampling loop, forecasting, offender detection, state snapshot."""

import csv
import threading
import time
from collections import deque
from typing import Deque, Dict, List, Optional

from . import browsers
from .actions import ActionManager, check_allowed
from .collector import ProcessScanner, TempReader, sample_system, system_drive
from .config import Config
from .offenders import OffenderTracker, top_apps
from .predict import describe, fmt_duration, forecast, what_if_removed

METRICS = {
    # key: (label, unit, direction of danger)
    "mem_avail_mb": ("Available memory", "MB", "down"),
    "swap_used_pct": ("Swap used", "%", "up"),
    "cpu_temp_c": ("CPU temperature", "C", "up"),
    "disk_free_pct": ("Disk free", "%", "down"),
    "cpu_pct": ("CPU load", "%", "up"),
}


class Engine:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.temp = TempReader()
        self.scanner = ProcessScanner()
        self.tracker = OffenderTracker(cfg)
        self.actions = ActionManager(cfg.data_dir, cfg.dry_run, cfg.kill_grace_s)
        self.drive = system_drive()
        self.samples: Deque[Dict] = deque(maxlen=cfg.history_len)
        self.lock = threading.Lock()
        self.snapshot: Dict = {"ready": False}
        self._stop = threading.Event()
        self._tab_cache: Dict = {"t": 0.0, "port": None, "tabs": []}
        self._proc_index: Dict[int, tuple] = {}
        self._last_scan_end = 0.0
        self._scan_every = cfg.interval
        self._last_procs: List = []
        self._raw_offenders: List[Dict] = []
        self._top_apps: List[Dict] = []
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        self._csv_path = cfg.data_dir / "metrics.csv"
        self._csv_new = not self._csv_path.exists()

    # ---------- thresholds ----------
    def thresholds(self, total_mb: float) -> Dict[str, Dict]:
        crit_mem = max(300.0, total_mb * 0.03)
        return {
            "mem_avail_mb": {"warn": max(crit_mem * 3, total_mb * 0.12), "crit": crit_mem},
            "swap_used_pct": {"warn": 70.0, "crit": 90.0},
            "cpu_temp_c": {"warn": 80.0, "crit": 95.0},
            "disk_free_pct": {"warn": 15.0, "crit": 5.0},
            "cpu_pct": {"warn": 85.0, "crit": 98.0},
        }

    @staticmethod
    def level(value: Optional[float], thr: Dict, direction: str) -> str:
        if value is None:
            return "unknown"
        if direction == "up":
            return "critical" if value >= thr["crit"] else "warning" if value >= thr["warn"] else "ok"
        return "critical" if value <= thr["crit"] else "warning" if value <= thr["warn"] else "ok"

    # ---------- lifecycle ----------
    def start(self) -> None:
        self.scanner.scan()                # prime cpu_percent counters
        time.sleep(0.5)
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            t0 = time.time()
            try:
                self.step()
            except Exception as e:           # keep monitoring alive
                print(f"[sentinel] sample error: {e!r}")
            self._stop.wait(max(0.1, self.cfg.interval - (time.time() - t0)))

    # ---------- one sampling step ----------
    def step(self, sample: Optional[Dict] = None, procs=None) -> Dict:
        cfg = self.cfg
        s = sample or sample_system(self.temp, self.drive)
        now = s["ts"]
        due = procs is not None or self._last_scan_end == 0.0 or \
            (now - self._last_scan_end) >= self._scan_every
        if due:
            t_scan = time.time()
            procs = procs if procs is not None else self.scanner.scan()
            took = time.time() - t_scan
            # Keep process scanning to ~25% duty cycle (it is costly on Windows).
            self._scan_every = max(cfg.interval, 4 * took)
            self._last_scan_end = now
            self._last_procs = procs
            self._proc_index = {p.pid: (p.create_time, p.name) for p in procs}
            self._raw_offenders = self.tracker.update(procs, now)
            self._top_apps = top_apps(procs)
        self.samples.append(s)
        self._log_csv(s)

        ts = [x["ts"] for x in self.samples]
        thr = self.thresholds(s["mem_total_mb"])
        metrics: Dict[str, Dict] = {}
        for key, (label, unit, direction) in METRICS.items():
            pairs = [(t, x.get(key)) for t, x in zip(ts, self.samples)
                     if x.get(key) is not None]
            cur = s.get(key)
            fc = forecast([p[0] for p in pairs], [p[1] for p in pairs],
                          thr[key]["crit"], direction, cfg.window_s, cfg.min_points)
            metrics[key] = {
                "label": label, "unit": unit, "direction": direction,
                "current": None if cur is None else round(cur, 2),
                "warn": round(thr[key]["warn"], 1), "crit": round(thr[key]["crit"], 1),
                "level": self.level(cur, thr[key], direction),
                "forecast": fc, "text": describe(label, fc),
                "history": [[round(t - now, 1), round(v, 2)] for t, v in pairs[-300:]],
            }

        offenders = [dict(o) for o in self._raw_offenders]
        self._enrich(offenders, metrics["mem_avail_mb"], thr["mem_avail_mb"]["crit"], now)
        soonest = self._soonest(metrics)
        levels = [m["level"] for m in metrics.values()]
        overall = "critical" if "critical" in levels else "warning" if "warning" in levels else "ok"
        if soonest and soonest["eta_s"] < 1800 and overall == "ok":
            overall = "warning"

        snap = {
            "ready": True, "time": now, "platform": self._platform(),
            "dry_run": cfg.dry_run, "overall": overall, "soonest": soonest,
            "metrics": metrics, "offenders": offenders,
            "top_apps": self._top_apps, "audit": self.actions.recent_audit(8),
            "scan_every_s": round(self._scan_every, 1),
            "samples": len(self.samples), "interval": cfg.interval,
        }
        with self.lock:
            self.snapshot = snap
        return snap

    @staticmethod
    def _soonest(metrics: Dict[str, Dict]) -> Optional[Dict]:
        best = None
        for k in ("mem_avail_mb", "swap_used_pct", "cpu_temp_c", "disk_free_pct"):
            fc = metrics[k]["forecast"]
            if fc["status"] in ("projected", "breached") and fc["eta_s"] is not None:
                if best is None or fc["eta_s"] < best["eta_s"]:
                    best = {"metric": k, "label": metrics[k]["label"],
                            "eta_s": fc["eta_s"], "eta_min_s": fc["eta_min_s"],
                            "eta_max_s": fc["eta_max_s"],
                            "confidence": fc["confidence"], "status": fc["status"]}
        return best

    @staticmethod
    def _platform() -> str:
        import platform
        return f"{platform.system()} {platform.release()}"

    def _log_csv(self, s: Dict) -> None:
        cols = ["ts", "cpu_pct", "mem_avail_mb", "swap_used_pct",
                "disk_free_pct", "cpu_temp_c"]
        try:
            with open(self._csv_path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if self._csv_new:
                    w.writerow(cols)
                    self._csv_new = False
                w.writerow([round(s[c], 2) if s.get(c) is not None else ""
                            for c in cols])
        except OSError:
            pass

    def _browser_tabs(self, cmds: List[str]) -> Dict:
        c = self._tab_cache
        if time.time() - c["t"] < 10:
            return c
        port = browsers.find_debug_port(cmds)
        tabs = browsers.list_tabs(port) if port else []
        self._tab_cache = {"t": time.time(), "port": port, "tabs": tabs}
        return self._tab_cache

    def _enrich(self, offenders: List[Dict], mem: Dict, mem_crit: float,
                now: float) -> None:
        fc = mem["forecast"]
        slope = fc["slope_per_s"] or 0.0
        cur_avail = mem["current"] or 0.0
        base_eta = fc["eta_s"] if fc["status"] == "projected" else None
        browser_cmds = [o["cmd"] for o in offenders if browsers.is_browser(o["app"])]
        for o in offenders:
            allowed = check_allowed(o["pid"], o["create_time"])
            o["can_terminate"] = allowed["ok"]
            o["blocked_reason"] = None if allowed["ok"] else allowed["reason"]
            leak = self.tracker.leak_rate((o["pid"], o["create_time"]), now)
            wi = what_if_removed(cur_avail, slope, o["rss_mb"], leak, mem_crit)
            o["what_if"] = {"mem_freed_mb": o["rss_mb"], "mem_status": wi["status"],
                            "mem_eta_s": wi["eta_s"], "current_eta_s": base_eta,
                            "text": self._what_if_text(o, wi, base_eta)}
            if browsers.is_browser(o["app"]):
                kind = browsers.process_kind(o["cmd"])
                info = self._browser_tabs(browser_cmds)
                o["browser_kind"] = kind
                o["browser_port"] = info["port"]
                o["tabs"] = info["tabs"] if info["port"] else []
                if kind == "renderer":
                    o["note"] = ("Tab/site renderer. Terminating it closes every "
                                 "tab it hosts (they can be reloaded).")
                else:
                    o["note"] = f"Browser {kind} process."
                if not info["port"]:
                    o["note"] += (" To see and close individual tabs, start the "
                                  "browser with --remote-debugging-port=9222 "
                                  "--user-data-dir=<a separate folder> "
                                  "(required since Chrome 136).")

    @staticmethod
    def _what_if_text(o: Dict, wi: Dict, base_eta: Optional[float]) -> str:
        freed = f"frees about {o['rss_mb']:.0f} MB"
        if wi["status"] == "stable":
            return f"Closing it {freed}; memory would stop trending toward a crash."
        if base_eta is not None and wi["eta_s"] is not None and wi["eta_s"] > base_eta:
            return (f"Closing it {freed}; projected memory exhaustion moves from "
                    f"~{fmt_duration(base_eta)} to ~{fmt_duration(wi['eta_s'])}.")
        return f"Closing it {freed}."

    # ---------- public API ----------
    def get_snapshot(self) -> Dict:
        with self.lock:
            return self.snapshot

    def terminate(self, pid: int, force: bool) -> Dict:
        ct = self._proc_index.get(pid, (None, ""))[0]
        if ct is None:
            return {"ok": False, "outcome": "refused",
                    "message": "Unknown process (not in the latest scan)."}
        reason = next((o["reason"] for o in self.get_snapshot().get("offenders", [])
                       if o["pid"] == pid), "user request")
        return self.actions.terminate(pid, ct, force=force, reason=reason)

    def close_tab(self, port: int, tab_id: str) -> Dict:
        known = self._tab_cache
        ids = {t["id"] for t in known["tabs"]}
        if port != known["port"] or tab_id not in ids:
            res = {"ok": False, "outcome": "refused", "message": "Unknown tab."}
        elif self.cfg.dry_run:
            res = {"ok": True, "outcome": "dry_run",
                   "message": "Dry run: tab not closed."}
        else:
            ok = browsers.close_tab(port, tab_id)
            self._tab_cache["t"] = 0.0
            res = {"ok": ok, "outcome": "tab_closed" if ok else "failed",
                   "message": "Tab closed." if ok else "Browser did not respond."}
        title = next((t["title"] for t in known["tabs"] if t["id"] == tab_id), "")
        self.actions.audit({"action": "close_tab", "tab": title, **res})
        return res
