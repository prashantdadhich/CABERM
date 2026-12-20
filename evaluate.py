"""Synthetic evaluation with ablations. Results describe synthetic data only
and must not be reported as field performance."""
import json, sys
from caberm.core import Engine
from caberm.rules import R1
from caberm.synthetic import generate, labeled_pairs
from caberm.calibration import calibrate

def linkage(e, truth):
    tp = sum(1 for a, b in truth.values() if e.ref_link.get(("A", a)) == e.ref_link.get(("B", b)))
    fn = len(truth) - tp
    fp = sum(max(0, len({int(r[1][1:]) for r in L.refs}) - 1) for L in e.links.values())
    return round(tp/(tp+fp), 4) if tp+fp else 0.0, round(tp/(tp+fn), 4)

def run(evs, truth, **kw):
    e = Engine(R1, **kw)
    for ev in evs: e.ingest(ev)
    p, r = linkage(e, truth)
    cls = {}
    for d in e.discrepancies.values():
        if d["status"] == "open": cls[d["cls"]] = cls.get(d["cls"], 0) + 1
    cls["D5"] = len(e.notes); cls["D6"] = len(e.mapping_findings)
    return dict(link_precision=p, link_recall=r, review_queue=len(e.review_queue),
                discrepancies=dict(sorted(cls.items())),
                outcomes={o: sum(1 for d in e.decisions.values() if d["outcome"] == o)
                          for o in ("eligible","ineligible","indeterminate")})

def main(seed=7, n=200):
    cal = calibrate(labeled_pairs(seed=11))
    evs, truth = generate(n_people=n, seed=seed)
    res = dict(seed=seed, people=n, events=len(evs), calibration=cal,
               uncalibrated=run(evs, truth, accept=0.92),
               calibrated=run(evs, truth, accept=cal["accept"]) if cal else None)
    print(json.dumps(res, indent=2)); return res

if __name__ == "__main__":
    main(*(int(x) for x in sys.argv[1:]))
