"""Synthetic evaluation: identity linkage precision/recall and discrepancy counts.
Results describe synthetic data only and must not be reported as field performance."""
import json, sys
from caberm.core import Engine
from caberm.rules import R1
from caberm.synthetic import generate

def main(seed=7, n=200):
    evs, truth = generate(n_people=n, seed=seed)
    e = Engine(R1)
    for ev in evs: e.ingest(ev)
    tp = fp = fn = 0
    for p, (a, b) in truth.items():
        la, lb = e.ref_link.get(("A", a)), e.ref_link.get(("B", b))
        if la == lb: tp += 1
        else: fn += 1
    for lid, L in e.links.items():
        people = {int(r[1][1:]) for r in L.refs}
        if len(people) > 1: fp += len(people) - 1
    prec = tp/(tp+fp) if tp+fp else 0; rec = tp/(tp+fn) if tp+fn else 0
    cls = {}
    for d in e.discrepancies.values(): cls[d["cls"]] = cls.get(d["cls"], 0) + 1
    res = dict(seed=seed, people=n, events=len(evs), duplicates_ignored=len(evs)-len(e.log),
               link_precision=round(prec,4), link_recall=round(rec,4),
               review_queue=len(e.review_queue), discrepancies=cls,
               outcomes={o: sum(1 for d in e.decisions.values() if d["outcome"]==o)
                         for o in ("eligible","ineligible","indeterminate")})
    print(json.dumps(res, indent=2)); return res

if __name__ == "__main__":
    main(*(int(x) for x in sys.argv[1:]))
