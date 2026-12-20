import random
from datetime import date
from caberm.core import Engine, Event, provenance_complete, UNKNOWN, DEFAULT_MAPPING, mapping_audit
from caberm.rules import R1
from caberm.synthetic import generate, labeled_pairs
from caberm.calibration import calibrate

def run(evs, **kw):
    e = Engine(R1, **kw)
    for ev in evs: e.ingest(ev)
    return e

D = date
def ev(src, eid, ref, code, val, f, t, obs, demo=("Lee","Al","1990-01-01")):
    return Event(src, eid, ref, demo, code, val, f, t, obs)

def test_I1_idempotency():
    evs, _ = generate(seed=1)
    assert run(list(dict.fromkeys(evs))).snapshot() == run(evs + evs).snapshot()

def test_I2_replay_determinism_full_state():
    evs, _ = generate(seed=2)
    base = Engine(R1).replay(evs).snapshot()
    for s in range(5):
        sh = evs[:]; random.Random(s).shuffle(sh)
        assert Engine(R1).replay(sh).snapshot() == base

def test_I3_non_destructive_correction():
    e = Engine(R1)
    e.ingest(ev("A","1","A1","income_verified",False,D(2026,1,1),D(2026,12,31),1))
    lid = e.ref_link[("A","A1")]; first = dict(e.decisions[lid])
    e.ingest(ev("A","2","A1","income_verified",True,D(2026,2,1),D(2026,12,31),2))
    assert e.decisions[lid]["outcome"] == "eligible"
    assert any(h["decision_id"] == first["decision_id"] for h in e.history)
    assert len(e.facts[lid]) == 2

def test_I4_provenance_completeness():
    e = run(generate(seed=3)[0])
    assert e.evidence and all(provenance_complete(r) for r in e.evidence)

def test_I5_authority_separation():
    e = run(generate(seed=4, typo_rate=0.6)[0]); before = e.snapshot()
    e.ai_prioritize(lambda item: item[2])
    assert e.snapshot() == before

def test_I6_dependency_invalidation():
    e = run(generate(seed=5)[0]); lid = next(iter(e.decisions))
    e.dispute_link(lid, reviewer="steward_1")
    assert lid not in e.decisions and e.links[lid].status == "disputed"
    assert any(r["outcome"] == "reopened" and r["link_id"] == lid for r in e.evidence)

def test_D2_missing_fact_is_indeterminate():
    e = Engine(R1); e.ingest(ev("A","1","A1","income_verified",UNKNOWN,D(2026,1,1),D(2026,12,31),1))
    assert next(iter(e.decisions.values()))["outcome"] == "indeterminate"
    assert any(x["cls"] == "D2" for x in e.discrepancies.values())

def test_D3_conflict_detected_not_overwritten():
    e = Engine(R1)
    e.ingest(ev("A","1","A1","income_verified",True,D(2026,1,1),D(2026,12,31),1))
    e.ingest(ev("B","1","B1","income_verified",False,D(2026,1,1),D(2026,12,31),2))
    assert any(x["cls"] == "D3" for x in e.discrepancies.values())
    assert len(next(iter(e.facts.values()))) == 2

def test_D4_gap_and_overlap():
    g = Engine(R1)
    g.ingest(ev("A","1","A1","enrolled",True,D(2026,1,1),D(2026,6,30),1))
    g.ingest(ev("B","1","B1","enrolled",True,D(2026,7,20),D(2026,12,31),2))
    assert any(x["cls"] == "D4" and x["desc"].startswith("gap 19d") for x in g.discrepancies.values())
    o = Engine(R1)
    o.ingest(ev("A","1","A1","enrolled",True,D(2026,1,1),D(2026,6,30),1))
    o.ingest(ev("B","1","B1","enrolled",True,D(2026,6,21),D(2026,12,31),2))
    assert any(x["cls"] == "D4" and x["desc"].startswith("overlap 10d") for x in o.discrepancies.values())
    c = Engine(R1)
    c.ingest(ev("A","1","A1","enrolled",True,D(2026,1,1),D(2026,6,30),1))
    c.ingest(ev("B","1","B1","enrolled",True,D(2026,7,1),D(2026,12,31),2))
    assert not any(x["cls"] == "D4" for x in c.discrepancies.values())

def test_D5_late_event_recomputes():
    e = Engine(R1)
    e.ingest(ev("A","2","A1","income_verified",True,D(2026,3,1),D(2026,12,31),2))
    e.ingest(ev("A","1","A1","income_verified",False,D(2026,1,1),D(2026,12,31),3))
    assert any(n["cls"] == "D5" for n in e.notes)
    assert next(iter(e.decisions.values()))["outcome"] == "eligible"   # later valid time still governs

def test_D6_mapping_incompatibility():
    assert mapping_audit({("A","income_verified"): ("income_verified","x"),
                          ("B","income_verified"): ("income_verified","x")}, "M1") == []
    found = mapping_audit(DEFAULT_MAPPING, "M1")
    assert [f["field"] for f in found] == ["enrolled"]

def test_calibration_meets_precision_floor():
    c = calibrate(labeled_pairs(seed=11))
    assert c and c["precision"] >= 0.95 and c["recall"] >= 0.8

def test_calibration_generalizes_to_holdout():
    c = calibrate(labeled_pairs(seed=11))
    h = calibrate(labeled_pairs(seed=99), grid=[c["accept"]])
    assert h is not None and h["precision"] >= 0.95

def test_human_confirmation_closes_D1():
    evs, truth = generate(n_people=30, seed=8, typo_rate=1.0)
    e = run(evs)
    if e.review_queue:
        ra, rb, _ = e.review_queue[0]
        e.confirm_link(ra, rb, reviewer="steward_1")
        assert e.ref_link[ra] == e.ref_link[rb]

def test_review_band_boundary_inclusive():
    """Score exactly at the review lower bound is routed to review; DOB mismatch blocks auto-link."""
    e = Engine(R1, accept=0.70, review=0.70)
    e.ingest(ev("A","1","A1","income_verified",True,D(2026,1,1),D(2026,12,31),1, demo=("Lee","Al","1990-01-01")))
    e.ingest(ev("B","1","B1","income_verified",True,D(2026,1,1),D(2026,12,31),2, demo=("Lee","Al","1991-05-05")))
    assert e.review_queue and e.review_queue[0][2] == 0.70
    assert e.ref_link[("A","A1")] != e.ref_link[("B","B1")]   # not merged
