"""Spread of repeated / per-interval measurements, and the history check against earlier runs."""

from __future__ import annotations

from statistics import mean, median, pstdev

UNSTABLE_CV = 5.0      # % - above this a result is flagged as unstable (low confidence)
HIST_MIN_RUNS = 3      # earlier comparable runs needed before "usual range" is shown
HIST_MARGIN = 2.0      # % - a value must fall this far outside the usual range to be mentioned


def spread(values) -> dict | None:
    """{n, median, mean, sd, cv_pct, min, max} of the numeric values, or None if fewer than 2."""
    v = [float(x) for x in values if isinstance(x, (int, float))]
    if len(v) < 2:
        return None
    m = mean(v)
    sd = pstdev(v)
    return {"n": len(v), "median": round(median(v), 3), "mean": round(m, 3), "sd": round(sd, 3),
            "cv_pct": round(100 * sd / abs(m), 2) if m else None, "min": round(min(v), 3), "max": round(max(v), 3)}


def unstable(sp: dict | None) -> bool:
    return bool(sp and sp.get("cv_pct") is not None and sp["cv_pct"] > UNSTABLE_CV)


def outside_usual(value: float, hist: dict, own_cv: float | None = None) -> float | None:
    """Signed % by which value lies outside hist's [min, max], if that exceeds the margin; else None."""
    if not hist or hist.get("n", 0) < HIST_MIN_RUNS or not value:
        return None
    lo, hi = hist["min"], hist["max"]
    margin = max(HIST_MARGIN, 3 * (own_cv or 0))
    if value < lo and lo:
        pct = 100 * (value - lo) / abs(lo)
    elif value > hi and hi:
        pct = 100 * (value - hi) / abs(hi)
    else:
        return None
    return round(pct, 1) if abs(pct) > margin else None
