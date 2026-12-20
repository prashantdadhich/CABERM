"""Section 5 worked example as executable tests (synthetic; no real beneficiary data).

System A: person A17, program A enrollment ends 2026-06-30.
System B: person B44, an earlier event asserts program B start 2026-06-15,
a later event asserts start 2026-07-01. Income verification is missing.
"""
from datetime import date as D
from caberm.core import Engine, Event, provenance_complete
from caberm.rules import R1

DEMO = ("Rivera", "Maria", "1985-03-02")
A1 = Event("A", "a-1", "A17", DEMO, "enrolled", True, D(2026,1,1), D(2026,6,30), 1)
B1 = Event("B", "b-1", "B44", DEMO, "enrolled", True, D(2026,6,15), D(2026,12,31), 2)
B2 = Event("B", "b-2", "B44", DEMO, "enrolled", True, D(2026,7,1), D(2026,12,31), 3)
BASE = [A1, B1, B2]

def final(evs, replay=False):
    e = Engine(R1)
    if replay: e.replay(evs)
    else:
        for ev in evs: e.ingest(ev)
    return e

def expected_final_state(e):
    assert len(e.links) == 1                                   # one person hypothesis
    (lid, dec), = e.decisions.items()
    assert dec["outcome"] == "indeterminate"                   # required fact missing
    assert dec["reasons"] == ["missing:income_verified"]
    assert sum(1 for f in e.facts[lid] if f["fact_code"] == "enrolled_B") == 2   # both B versions kept
    open_cls = sorted(d["cls"] for d in e.discrepancies.values() if d["status"] == "open")
    assert open_cls == ["D2", "D4"]
    d4 = [d for d in e.discrepancies.values() if d["cls"] == "D4"]
    assert d4[0]["desc"].startswith("overlap 16d")             # June 15 assertion overlaps A
    return lid

def test_case0_expected_final_state():
    expected_final_state(final(BASE))

def test_case1_duplicate_delivery_I1():
    once, dup = final(BASE), final([A1, B1, B1, B2, B1])
    expected_final_state(dup)
    assert len(dup.receipts) == 5                               # five deliveries received
    assert len(dup.log) == 3                                    # three unique events processed
    rej = [r for r in dup.receipts if r["status"] == "rejected_duplicate"]
    assert [r["key"] for r in rej] == [("B", "b-1"), ("B", "b-1")]   # both repeats of B1 recorded
    assert all(r["digest"] == B1.digest() for r in rej)        # identical content, not a correction
    assert dup.snapshot() == once.snapshot()                    # I1
    assert len(dup.discrepancies) == len(once.discrepancies)   # no duplicate work items

def test_case2_reversed_arrival_I2():
    fwd, rev = final(BASE), final(list(reversed(BASE)))
    expected_final_state(rev)
    assert rev.snapshot() == fwd.snapshot()                     # I2: same final computed state
    assert any(n["cls"] == "D5" for n in rev.notes)             # late arrival recorded
    assert not fwd.notes                                        # interim history legitimately differs
    assert final(list(reversed(BASE)), replay=True).snapshot() == fwd.snapshot()

def test_case3_disputed_link_I3_I6():
    e = final(BASE); lid = expected_final_state(e)
    prior = dict(e.decisions[lid])
    e.dispute_link(lid, reviewer="steward_1")
    assert lid not in e.decisions                               # I6 dependent decision reopened
    assert e.links[lid].status == "disputed"
    assert any(h["decision_id"] == prior["decision_id"] for h in e.history)   # I3 preserved
    assert any(r["outcome"] == "reopened" and r["actor"] == "steward_1" for r in e.evidence)
    assert all(provenance_complete(r) for r in e.evidence)      # I4
