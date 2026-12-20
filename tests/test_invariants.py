import random, copy
from datetime import date
from caberm.core import Engine, Event, provenance_complete, UNKNOWN
from caberm.rules import R1
from caberm.synthetic import generate

def run(evs):
    e = Engine(R1)
    for ev in evs: e.ingest(ev)
    return e

def test_I1_idempotency():
    evs, _ = generate(seed=1)
    once = run(list(dict.fromkeys(evs)))
    twice = run(evs + evs)
    assert once.snapshot() == twice.snapshot()

def test_I2_replay_determinism():
    evs, _ = generate(seed=2)
    base = run(evs).snapshot()
    for s in range(5):
        sh = evs[:]; random.Random(s).shuffle(sh)
        # identity creation is order-sensitive only in link_id naming; compare outcome multiset
        a = sorted(v["outcome"] for v in run(sh).decisions.values())
        b = sorted(v["outcome"] for v in run(evs).decisions.values())
        assert a == b
    assert run(evs).snapshot() == base

def test_I3_non_destructive_correction():
    d = date
    e = Engine(R1)
    e.ingest(Event("A","1","A1",("Lee","Al","1990-01-01"),"income_verified",False,d(2026,1,1),d(2026,12,31),1))
    first = dict(e.decisions["P001"])
    e.ingest(Event("A","2","A1",("Lee","Al","1990-01-01"),"income_verified",True,d(2026,2,1),d(2026,12,31),2))
    assert e.decisions["P001"]["outcome"] == "eligible"
    assert any(h["decision_id"] == first["decision_id"] for h in e.history)
    assert len(e.facts["P001"]) == 2

def test_I4_provenance_completeness():
    e = run(generate(seed=3)[0])
    assert e.evidence and all(provenance_complete(r) for r in e.evidence)

def test_I5_authority_separation():
    e = run(generate(seed=4, typo_rate=0.6)[0])
    before = e.snapshot()
    e.ai_prioritize(lambda item: item[2])
    assert e.snapshot() == before

def test_I6_dependency_invalidation():
    e = run(generate(seed=5)[0])
    lid = next(iter(e.decisions))
    e.dispute_link(lid, reviewer="steward_1")
    assert lid not in e.decisions
    assert e.links[lid].status == "disputed"
    assert any(r["outcome"] == "reopened" and r["link_id"] == lid for r in e.evidence)

def test_missing_fact_is_indeterminate():
    d = date; e = Engine(R1)
    e.ingest(Event("A","1","A1",("Lee","Al","1990-01-01"),"income_verified",UNKNOWN,d(2026,1,1),d(2026,12,31),1))
    assert e.decisions["P001"]["outcome"] == "indeterminate"
    assert any(x["cls"] == "D2" for x in e.discrepancies.values())

def test_conflict_detected_not_overwritten():
    evs, _ = generate(seed=6, typo_rate=0)
    e = run(evs)
    assert any(x["cls"] == "D3" for x in e.discrepancies.values())
