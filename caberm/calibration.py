"""Threshold calibration on labeled pairs (manuscript 4.1)."""
from .core import score

def calibrate(pairs, min_precision=0.95, grid=None):
    """Highest-recall threshold meeting the precision floor. Returns None if no threshold qualifies."""
    grid = grid or [round(0.60 + 0.01*i, 2) for i in range(40)]
    scored = [(score(a, b), y) for a, b, y in pairs]
    best = None
    for t in grid:
        tp = sum(1 for (s, ok), y in scored if s >= t and ok and y == 1)
        fp = sum(1 for (s, ok), y in scored if s >= t and ok and y == 0)
        fn = sum(1 for (s, ok), y in scored if not (s >= t and ok) and y == 1)
        p = tp/(tp+fp) if tp+fp else 1.0; r = tp/(tp+fn) if tp+fn else 0.0
        if p >= min_precision and (best is None or r > best["recall"] or (r == best["recall"] and t > best["accept"])):
            best = dict(accept=t, precision=round(p,4), recall=round(r,4))
    return best
