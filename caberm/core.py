"""Five-layer CABERM reference engine.

Layers: 1 identity resolution, 2 harmonization, 3 rule adjudication,
4 reconciliation, 5 audit/provenance. Pure Python, no external deps.
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, field, asdict
from datetime import date
from typing import Callable, Optional

UNKNOWN = "UNKNOWN"  # distinct from False (manuscript 4.2)

@dataclass(frozen=True)
class Event:
    source: str              # agency system, e.g. "A"
    event_id: str            # unique within source
    person_ref: str          # source identifier
    demo: tuple              # (last, first, dob_iso)
    fact_code: str           # e.g. "enrolled", "income_verified"
    value: object            # True/False/UNKNOWN or scalar
    valid_from: date
    valid_to: date
    observed_at: int         # transaction time (monotonic tick)

    @property
    def key(self): return (self.source, self.event_id)
    def digest(self):
        d = asdict(self); d["valid_from"]=str(self.valid_from); d["valid_to"]=str(self.valid_to)
        return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]

@dataclass
class Rule:
    """Versioned deterministic rule: facts -> (outcome, reasons, missing)."""
    version: str
    required: tuple
    fn: Callable[[dict], tuple]

# ---------------- Layer 1: identity resolution ----------------
def _sim(a: str, b: str) -> float:
    a, b = a.lower(), b.lower()
    if a == b: return 1.0
    if not a or not b: return 0.0
    grams = lambda s: {s[i:i+2] for i in range(len(s)-1)} or {s}
    ga, gb = grams(a), grams(b)
    return 2*len(ga & gb)/(len(ga)+len(gb))

WEIGHTS = {"last": 0.4, "first": 0.3, "dob": 0.3}
ACCEPT, REVIEW = 0.92, 0.70  # must be calibrated on labeled pairs

def score(d1, d2):
    s = (WEIGHTS["last"]*_sim(d1[0], d2[0]) + WEIGHTS["first"]*_sim(d1[1], d2[1])
         + WEIGHTS["dob"]*(1.0 if d1[2] == d2[2] else 0.0))
    hard_ok = d1[2] == d2[2]  # hard constraint: DOB must agree for auto-link
    return round(s, 4), hard_ok

@dataclass
class Link:
    link_id: str
    refs: set
    status: str          # provisional | confirmed | disputed
    score: float
    reasons: list

# ---------------- Engine ----------------
class Engine:
    def __init__(self, rule: Rule, mapping_version="M1"):
        self.rule, self.mapping_version = rule, mapping_version
        self.seen = set()                 # I1 idempotency keys
        self.log: list[Event] = []        # immutable event log
        self.ref_link: dict = {}          # (source, person_ref) -> link_id
        self.demo: dict = {}
        self.links: dict[str, Link] = {}
        self.review_queue: list = []
        self.facts: dict = {}             # link_id -> list of canonical facts
        self.decisions: dict = {}         # link_id -> current candidate
        self.history: list = []           # I3 all superseded decisions kept
        self.discrepancies: dict = {}
        self.evidence: list = []          # layer 5
        self._n = 0

    # ---- ingest ----
    def ingest(self, ev: Event):
        if ev.key in self.seen:           # I1
            return False
        self.seen.add(ev.key); self.log.append(ev)
        lid = self._resolve(ev)
        if lid is None: return True       # queued for identity review (D1)
        self._harmonize(lid, ev)
        self._evaluate(lid)
        return True

    def _resolve(self, ev):
        rk = (ev.source, ev.person_ref); self.demo[rk] = ev.demo
        if rk in self.ref_link: return self.ref_link[rk]
        best, best_s, best_ok = None, 0.0, False
        for other, lid in self.ref_link.items():
            if other[0] == ev.source: continue
            s, ok = score(ev.demo, self.demo[other])
            if s > best_s: best, best_s, best_ok = lid, s, ok
        if best and best_s >= ACCEPT and best_ok and self.links[best].status != "disputed":
            self.links[best].refs.add(rk); self.ref_link[rk] = best
            self.links[best].reasons.append(f"auto-link {rk} s={best_s}")
            return best
        if best and best_s >= REVIEW:
            self._disc(best, "D1", "identity uncertainty", [ev.key], owner="identity_steward")
            self.review_queue.append((rk, best, best_s))
        lid = f"P{len(self.links)+1:03d}"
        self.links[lid] = Link(lid, {rk}, "provisional", 1.0, ["new person hypothesis"])
        self.ref_link[rk] = lid
        return lid

    # ---- Layer 2 ----
    def _harmonize(self, lid, ev):
        f = dict(link_id=lid, fact_code=ev.fact_code, value=ev.value, source_value=ev.value,
                 source=ev.source, valid_from=ev.valid_from, valid_to=ev.valid_to,
                 observed_at=ev.observed_at, mapping_version=self.mapping_version, event=ev.key)
        lst = self.facts.setdefault(lid, [])
        for g in lst:  # D3 conflict on overlapping valid time from a different source
            if (g["fact_code"] == f["fact_code"] and g["source"] != f["source"]
                and g["value"] != f["value"] and g["valid_from"] <= f["valid_to"]
                and f["valid_from"] <= g["valid_to"]):
                self._disc(lid, "D3", f"conflict on {f['fact_code']}", [g["event"], f["event"]], owner="data_owner")
        lst.append(f)  # never overwrite (R2 / I3)

    def _current_facts(self, lid):
        """Latest-known value per fact code (by valid_from, then transaction time).
        Deterministic regardless of arrival order (I2)."""
        out = {}
        for f in sorted(self.facts.get(lid, []), key=lambda x: (x["valid_from"], x["observed_at"], x["source"], str(x["event"]))):
            out[f["fact_code"]] = f
        return out

    # ---- Layer 3 + 4 ----
    def _evaluate(self, lid):
        cur = self._current_facts(lid)
        vals = {k: v["value"] for k, v in cur.items()}
        missing = [r for r in self.rule.required if vals.get(r, UNKNOWN) == UNKNOWN]
        if missing:
            outcome, reasons = "indeterminate", ["missing:" + ",".join(missing)]
            self._disc(lid, "D2", "missing fact", [], owner="originating_program", key=("D2", lid))
        else:
            outcome, reasons = self.rule.fn(vals)
        cand = dict(decision_id=f"{lid}-{len(self.history)+1}", link_id=lid, outcome=outcome,
                    reasons=reasons, rule_version=self.rule.version,
                    mapping_version=self.mapping_version, link_status=self.links[lid].status,
                    source_events=sorted({str(v["event"]) for v in cur.values()}))
        prev = self.decisions.get(lid)
        if prev and prev["outcome"] == outcome and prev["source_events"] == cand["source_events"]:
            return prev
        if prev: self.history.append(prev)  # I3 superseded, not deleted
        self.decisions[lid] = cand
        self._audit(cand, cur)
        return cand

    def _disc(self, lid, cls, desc, events, owner, key=None):
        key = key or (cls, lid, tuple(sorted(map(str, events))))
        if key in self.discrepancies: return
        self.discrepancies[key] = dict(cls=cls, link_id=lid, desc=desc, events=events,
                                       owner=owner, status="open")

    # ---- Layer 5 ----
    def _audit(self, cand, cur):
        hashes = sorted(e.digest() for e in self.log if str(e.key) in cand["source_events"])
        self.evidence.append(dict(cand, event_hashes=hashes, actor="rule_engine"))

    # ---- AI advisory (I5): may only reorder the review queue ----
    def ai_prioritize(self, scorer):
        self.review_queue.sort(key=scorer, reverse=True)
        return list(self.review_queue)

    # ---- Human/authorized actions ----
    def dispute_link(self, lid, reviewer):
        """I6: disputing a link reopens dependent determinations."""
        self.links[lid].status = "disputed"
        if lid in self.decisions:
            self.history.append(self.decisions.pop(lid))
        self.evidence.append(dict(decision_id=f"{lid}-dispute", link_id=lid, outcome="reopened",
                                  actor=reviewer, reasons=["identity link disputed"],
                                  rule_version=self.rule.version, mapping_version=self.mapping_version,
                                  link_status="disputed", source_events=[], event_hashes=[]))
        for d in self.discrepancies.values():
            if d["link_id"] == lid and d["status"] == "closed": d["status"] = "reopened"

    def snapshot(self):
        return json.dumps(dict(
            decisions={k: {x: v[x] for x in ("outcome","reasons","rule_version","source_events")}
                       for k, v in sorted(self.decisions.items())},
            disc=sorted((d["cls"], d["link_id"], str(sorted(map(str, d["events"])))) for d in self.discrepancies.values()),
        ), sort_keys=True, default=str)

MANDATORY = ("decision_id","source_events","event_hashes","link_status","mapping_version","rule_version","outcome","reasons","actor")
def provenance_complete(rec): return all(k in rec and rec[k] is not None for k in MANDATORY)
