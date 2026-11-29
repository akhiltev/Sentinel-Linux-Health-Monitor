"""Trajectory prediction: simple, explainable linear regression with ranges.

All forecasts are directional estimates, not guarantees. The module reports
"stable" or "unpredictable" instead of inventing a number when the data does
not support one.
"""

import math
from dataclasses import dataclass
from typing import Dict, Optional, Sequence

Z90 = 1.645  # two-sided 90% interval


@dataclass
class Fit:
    slope: float
    intercept: float   # value of the fit at x = 0
    r2: float
    se: float          # standard error of the slope
    n: int


def linear_fit(xs: Sequence[float], ys: Sequence[float]) -> Optional[Fit]:
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = my - slope * mx
    sse = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    sst = sum((y - my) ** 2 for y in ys)
    r2 = max(0.0, 1.0 - sse / sst) if sst > 1e-12 else 0.0
    se = math.sqrt(sse / (n - 2) / sxx)
    return Fit(slope, intercept, r2, se, n)


def fmt_duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return "unknown"
    s = max(0.0, seconds)
    if s < 90:
        return f"{s:.0f} s"
    if s < 90 * 60:
        return f"{s / 60:.0f} min"
    if s < 48 * 3600:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} days"


def forecast(
    ts: Sequence[float],
    ys: Sequence[float],
    threshold: float,
    direction: str,
    window_s: float,
    min_points: int,
    horizon_s: float = 7 * 86400,
    chart_cap_s: float = 1800.0,
) -> Dict:
    """Estimate when ``ys`` will cross ``threshold``.

    direction: "up"   -> danger when the value rises to the threshold
               "down" -> danger when the value falls to the threshold
    """
    result: Dict = {
        "status": "insufficient_data", "eta_s": None, "eta_min_s": None,
        "eta_max_s": None, "confidence": None, "r2": None,
        "slope_per_s": None, "n": 0, "levelling": False,
        "projection": None, "note": "Collecting data...",
    }
    if len(ts) < min_points:
        return result

    t_last = ts[-1]
    start = 0
    while start < len(ts) and ts[start] < t_last - window_s:
        start += 1
    wt = list(ts[start:])
    wy = list(ys[start:])
    if len(wt) < min_points:
        return result

    sign = 1.0 if direction == "up" else -1.0
    xs = [t - t_last for t in wt]
    Y = [sign * y for y in wy]
    thr = sign * threshold
    result["n"] = len(Y)

    if Y[-1] >= thr:
        result.update(status="breached", eta_s=0.0, eta_min_s=0.0,
                      eta_max_s=0.0, confidence="high",
                      note="Critical threshold already reached.")
        return result

    fit = linear_fit(xs, Y)
    if fit is None:
        return result

    result["r2"] = round(fit.r2, 3)
    result["slope_per_s"] = fit.slope * sign

    if fit.slope <= 0:
        result.update(status="stable", note="Not moving toward the critical threshold.")
        return result

    lo = fit.slope - Z90 * fit.se
    hi = fit.slope + Z90 * fit.se
    if lo <= 0:
        result.update(status="unpredictable",
                      note="Trend is not distinguishable from noise yet.")
        return result

    gap = max(0.0, thr - fit.intercept)
    eta = gap / fit.slope
    eta_min = gap / hi
    eta_max = gap / lo

    if eta > horizon_s:
        result.update(status="stable",
                      note="No crossing expected within 7 days at this rate.")
        return result

    # Is the trend flattening out (e.g. temperature approaching a plateau)?
    levelling = False
    if len(Y) >= 12:
        mid = len(Y) // 2
        f1 = linear_fit(xs[:mid], Y[:mid])
        f2 = linear_fit(xs[mid:], Y[mid:])
        if f1 and f2 and f1.slope > 0 and f2.slope < 0.4 * f1.slope:
            levelling = True

    if fit.r2 >= 0.8 and fit.n >= 15:
        conf = "high"
    elif fit.r2 >= 0.5:
        conf = "medium"
    else:
        conf = "low"
    if levelling:
        conf = {"high": "medium", "medium": "low", "low": "low"}[conf]

    dt = min(eta, chart_cap_s)
    projection = [
        [t_last, sign * fit.intercept],
        [t_last + dt, sign * (fit.intercept + fit.slope * dt)],
    ]
    note = "Linear trend over the recent window."
    if levelling:
        note = "Rate is slowing; the linear estimate is probably pessimistic."
    result.update(status="projected", eta_s=eta, eta_min_s=eta_min,
                  eta_max_s=eta_max, confidence=conf, levelling=levelling,
                  projection=projection, note=note)
    return result


def describe(label: str, fc: Dict) -> str:
    st = fc["status"]
    if st == "insufficient_data":
        return f"{label}: collecting data..."
    if st == "breached":
        return f"{label}: critical threshold reached."
    if st == "stable":
        return f"{label}: stable."
    if st == "unpredictable":
        return f"{label}: trend unclear (too noisy to estimate)."
    return (f"{label}: critical in ~{fmt_duration(fc['eta_s'])} "
            f"(range {fmt_duration(fc['eta_min_s'])} to "
            f"{fmt_duration(fc['eta_max_s'])}, {fc['confidence']} confidence)")


def what_if_removed(current: float, slope_per_s: float, freed: float,
                    leak_per_s: float, threshold: float) -> Dict:
    """Memory what-if for a 'higher is better' metric (available memory).

    ``slope_per_s`` is the observed (negative) trend of available memory.
    Removing a growing process frees ``freed`` now and removes ``leak_per_s``
    of the decline.
    """
    new_cur = current + freed
    new_slope = (slope_per_s or 0.0) + leak_per_s
    if new_slope >= -1e-9:
        return {"status": "stable", "eta_s": None, "freed": freed}
    eta = max(0.0, (new_cur - threshold) / -new_slope)
    return {"status": "projected", "eta_s": eta, "freed": freed}
