import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import psutil

from sentinel.actions import ActionManager, check_allowed
from sentinel.collector import ProcInfo, MB
from sentinel.config import Config
from sentinel.engine import Engine
from sentinel.offenders import OffenderTracker


def pi(pid, cpu, rss_mb, name="burn.exe"):
    return ProcInfo(pid, 1000.0, name, "u", [name], cpu, int(rss_mb * MB))


class OffenderTests(unittest.TestCase):
    def test_sustained_cpu_flagged_only_after_window(self):
        tr = OffenderTracker(Config(sustain_s=30))
        out = []
        for i in range(20):                       # 38 s at 2 s steps
            out = tr.update([pi(1, 95, 100), pi(2, 5, 100, "idle")], 1000 + i * 2)
            if i * 2 < 30:
                self.assertEqual(out, [], f"flagged too early at {i * 2}s")
        self.assertEqual([o["pid"] for o in out], [1])
        self.assertIn("cpu", out[0]["kinds"])

    def test_short_spike_not_flagged(self):
        tr = OffenderTracker(Config(sustain_s=30))
        out = []
        for i in range(30):
            out = tr.update([pi(1, 95 if i % 5 == 0 else 3, 100)], 1000 + i * 2)
        self.assertEqual(out, [])

    def test_memory_growth_flagged(self):
        tr = OffenderTracker(Config(leak_mb_min=20, leak_window_s=60))
        out = []
        for i in range(40):                       # +10 MB per 2 s = 300 MB/min
            out = tr.update([pi(1, 1, 100 + 10 * i)], 1000 + i * 2)
        self.assertEqual(len(out), 1)
        self.assertIn("memory", out[0]["kinds"])
        self.assertGreater(out[0]["leak_mb_min"], 200)

    def test_steady_memory_not_flagged(self):
        tr = OffenderTracker(Config())
        out = []
        for i in range(40):
            out = tr.update([pi(1, 1, 500 + (i % 2))], 1000 + i * 2)
        self.assertEqual(out, [])


class SafetyTests(unittest.TestCase):
    def test_refuses_self_and_pid_zero_one(self):
        self.assertFalse(check_allowed(os.getpid(), None)["ok"])
        self.assertFalse(check_allowed(1, None)["ok"])
        self.assertFalse(check_allowed(0, None)["ok"])

    def test_refuses_pid_reuse(self):
        p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
        try:
            ct = psutil.Process(p.pid).create_time()
            self.assertFalse(check_allowed(p.pid, ct + 500)["ok"])
            self.assertTrue(check_allowed(p.pid, ct)["ok"])
        finally:
            p.kill()

    def test_dry_run_does_not_kill_and_is_audited(self):
        d = Path(tempfile.mkdtemp())
        p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
        try:
            ct = psutil.Process(p.pid).create_time()
            res = ActionManager(d, dry_run=True).terminate(p.pid, ct)
            self.assertEqual(res["outcome"], "dry_run")
            self.assertIsNone(p.poll())
            self.assertIn("dry_run", (d / "audit.jsonl").read_text())
        finally:
            p.kill()

    def test_real_terminate(self):
        d = Path(tempfile.mkdtemp())
        p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)"])
        ct = psutil.Process(p.pid).create_time()
        res = ActionManager(d, grace_s=5).terminate(p.pid, ct)
        self.assertEqual(res["outcome"], "terminated")
        p.wait(timeout=5)

    def test_refused_is_audited(self):
        d = Path(tempfile.mkdtemp())
        res = ActionManager(d).terminate(os.getpid(), None)
        self.assertEqual(res["outcome"], "refused")
        self.assertIn("refused", (d / "audit.jsonl").read_text())


class EndToEnd(unittest.TestCase):
    def test_leak_detected_with_forecast_and_what_if(self):
        cfg = Config(data_dir=Path(tempfile.mkdtemp()), leak_window_s=30, min_points=8)
        eng = Engine(cfg)
        t0 = time.time()
        snap = None
        for i in range(60):
            sample = {"ts": t0 + i * 2, "cpu_pct": 30, "mem_total_mb": 16000,
                      "mem_avail_mb": 9000 - 100 * i,          # -100 MB per 2 s
                      "swap_used_pct": 5, "disk_free_pct": 50, "cpu_temp_c": 55}
            snap = eng.step(sample, [pi(77, 2, 200 + 100 * i, "leaky.exe"),
                                     pi(78, 3, 300, "calm.exe")])
        m = snap["metrics"]["mem_avail_mb"]
        self.assertEqual(m["forecast"]["status"], "projected")
        self.assertEqual(snap["soonest"]["metric"], "mem_avail_mb")
        self.assertEqual(snap["offenders"][0]["pid"], 77)
        self.assertIn("MB", snap["offenders"][0]["what_if"]["text"])
        self.assertEqual(snap["metrics"]["cpu_temp_c"]["forecast"]["status"], "stable")


if __name__ == "__main__":
    unittest.main()
