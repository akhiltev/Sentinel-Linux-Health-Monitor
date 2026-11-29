import unittest

from sentinel.predict import forecast, linear_fit, what_if_removed


def series(n, step, fn):
    ts = [i * step for i in range(n)]
    return ts, [fn(t) for t in ts]


class PredictTests(unittest.TestCase):
    def test_linear_fit_exact(self):
        f = linear_fit([0, 1, 2, 3], [1, 3, 5, 7])
        self.assertAlmostEqual(f.slope, 2.0)
        self.assertAlmostEqual(f.r2, 1.0)

    def test_memory_leak_eta(self):
        # 8000 MB available, shrinking 10 MB/s, critical at 500 MB -> ~750 s left
        ts, ys = series(60, 2, lambda t: 8000 - 10 * t)
        r = forecast(ts, ys, 500, "down", 600, 8)
        self.assertEqual(r["status"], "projected")
        end = 8000 - 10 * ts[-1]
        self.assertAlmostEqual(r["eta_s"], (end - 500) / 10, delta=5)
        self.assertEqual(r["confidence"], "high")
        self.assertLessEqual(r["eta_min_s"], r["eta_s"])
        self.assertGreaterEqual(r["eta_max_s"], r["eta_s"])

    def test_rising_temperature(self):
        ts, ys = series(40, 2, lambda t: 60 + 0.05 * t)
        r = forecast(ts, ys, 95, "up", 600, 8)
        self.assertEqual(r["status"], "projected")
        self.assertAlmostEqual(r["eta_s"], (95 - ys[-1]) / 0.05, delta=5)

    def test_flat_is_stable(self):
        ts, ys = series(40, 2, lambda t: 5000)
        self.assertEqual(forecast(ts, ys, 500, "down", 600, 8)["status"], "stable")

    def test_recovering_is_stable(self):
        ts, ys = series(40, 2, lambda t: 3000 + 5 * t)
        self.assertEqual(forecast(ts, ys, 500, "down", 600, 8)["status"], "stable")

    def test_noise_is_not_a_prediction(self):
        import random
        random.seed(3)
        ts, ys = series(40, 2, lambda t: 5000 + random.uniform(-400, 400))
        self.assertIn(forecast(ts, ys, 500, "down", 600, 8)["status"],
                      ("unpredictable", "stable"))

    def test_breached(self):
        ts, ys = series(20, 2, lambda t: 400)
        self.assertEqual(forecast(ts, ys, 500, "down", 600, 8)["status"], "breached")

    def test_insufficient_data(self):
        self.assertEqual(forecast([0, 1], [1, 2], 5, "up", 600, 8)["status"],
                         "insufficient_data")

    def test_levelling_flagged_and_less_confident(self):
        # rises quickly then flattens near 70C
        import math
        ts, ys = series(60, 2, lambda t: 40 + 30 * (1 - math.exp(-t / 40)))
        r = forecast(ts, ys, 95, "up", 600, 8)
        self.assertNotEqual(r.get("confidence"), "high")

    def test_what_if(self):
        # removing a 2000 MB process that causes the whole decline
        r = what_if_removed(1000, -10, 2000, 10, 500)
        self.assertEqual(r["status"], "stable")
        r = what_if_removed(1000, -10, 2000, 5, 500)
        self.assertEqual(r["status"], "projected")
        self.assertAlmostEqual(r["eta_s"], (3000 - 500) / 5)


if __name__ == "__main__":
    unittest.main()
