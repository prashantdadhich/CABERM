"""Five-layer CABERM reference engine (v0.2.0).

Layers: 1 identity resolution, 2 harmonization, 3 rule adjudication,
4 reconciliation, 5 audit/provenance. Pure Python, no external deps.
"""
from __future__ import annotations
import hashlib, json
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from typing import Callable

UNKNOWN = "UNKNOWN"  # distinct from False (manuscript 4.2)

@dataclass(frozen=True)
class Event:
    source: str
    event_id: str
    person_ref: str
    demo: tuple              # (last, first, dob_iso)
    fact_code: str           # source-native field name
    value: object
    valid_from: date
    valid_to: date
    observed_at: int         # transaction time

    @property
    def key(self): return (self.source, self.event_id)
    def digest(self):
        d = asdict(self); d["valid_from"] = str(self.valid_from); d["valid_to"] = str(self.valid_to)
        return hashlib.sha256(json.dumps(d, sort_keys=True, default=str).encode()).hexdigest()[:16]

@dataclass
class Rule:
    version: str
    required: tuple
    fn: Callable[[dict], tuple]
    program_id: str = "SYNTH-PROGRAM"

# ---------------- Mapping (Layer 2 governance, D6) ----------------
# (source, source_field) -> (canonical_code, definition)
DEFAULT_MAPPING = {
    ("A", "enrolled"): ("enrolled_A", "Enrolled in program A for the interval"),
    ("B", "enrolled"): ("enrolled_B", "Enrolled in program B for the interval"),
    ("A", "income_verified"): ("income_verified", "Household income verified against authoritative source"),
    ("B", "income_verified"): ("income_verified", "Household income verified against authoritative source"),
}

def mapping_audit(mapping, version):
    """D6: a shared source field name that maps to non-equivalent canonical definitions."""
    by_field = {}
    for (src, fld), (code, defn) in mapping.items():
        by_field.setdefault(fld, set()).add((code, defn))
    return [dict(cls="D6", field=f, targets=sorted(t), mapping_version=version,
                 owner="mapping_governance_board", status="open")
            for f, t in sorted(by_field.items()) if len(t) > 1]

# ---------------- Layer 1: identity resolution ----------------
def _sim(a, b):
    a, b = a.lower(), b.lower()
    if a == b: return 1.0
    if not a or not b: return 0.0
    g = lambda s: {s[i:i+2] for i in range(len(s)-1)} or {s}
    ga, gb = g(a), g(b)
    return 2*len(ga & gb)/(len(ga)+len(gb))

WEIGHTS = {"last": 0.4, "first": 0.3, "dob": 0.3}

def score(d1, d2):
    s = (WEIGHTS["last"]*_sim(d1[0], d2[0]) + WEIGHTS["first"]*_sim(d1[1], d2[1])
         + WEIGHTS["dob"]*(1.0 if d1[2] == d2[2] else 0.0))
    return round(s, 4), d1[2] == d2[2]

@dataclass
class Link:
    link_id: str
    refs: set
    status: str
    reasons: list

def canon(refs):
    """Order-independent person ID: hash of the sorted member references."""
    return "P-" + hashlib.sha256("|".join(sorted(f"{s}:{r}" for s, r in refs)).encode()).hexdigest()[:10]

# ---------------- Engine ----------------
class Engine:
    def __init__(self, rule, mapping=None, mapping_version="M1", accept=0.92, review=0.70):
        self.rule, self.mapping_version = rule, mapping_version
        self.mapping = mapping or DEFAULT_MAPPING
        self.accept, self.review = accept, review
        self.seen, self.log = set(), []
        self.receipts = []                # every delivery, accepted or rejected (audit only)
        self.resolutions = 0              # new references compared against an opposite-source candidate
        self.ref_link, self.demo, self.links = {}, {}, {}
        self.review_queue, self.facts, self.decisions = [], {}, {}
        self.history, self.discrepancies, self.evidence, self.notes = [], {}, [], []
        self.mapping_findings = mapping_audit(self.mapping, mapping_version)
        self._seq = 0

    def ingest(self, ev):
        dup = ev.key in self.seen
        self.receipts.append(dict(seq=len(self.receipts) + 1, key=ev.key, digest=ev.digest(),
                                  status="rejected_duplicate" if dup else "accepted"))
        if dup: return False                                       # I1
        self.seen.add(ev.key); self.log.append(ev)
        lid = self._resolve(ev)
        self._harmonize(lid, ev)
        self._evaluate(lid)
        return True

    def replay(self, events):
        """I2: rebuild state from an event log in canonical order (transaction time, source, id),
        so the result does not depend on delivery order."""
        for ev in sorted(set(events), key=lambda e: (e.observed_at, e.source, e.event_id)):
            self.ingest(ev)
        return self

    # ---- Layer 1 ----
    def _resolve(self, ev):
        rk = (ev.source, ev.person_ref); self.demo[rk] = ev.demo
        if rk in self.ref_link: return self.ref_link[rk]
        cands = []
        for other, lid in self.ref_link.items():
            if other[0] == ev.source: continue
            s, ok = score(ev.demo, self.demo[other])
            cands.append((s, ok, lid, other))
        cands.sort(key=lambda c: (-c[0], str(c[3])))              # deterministic tie-break
        self._seq += 1; lid = f"L{self._seq}"
        self.links[lid] = Link(lid, {rk}, "provisional", ["new person hypothesis"]); self.ref_link[rk] = lid
        if cands:
            self.resolutions += 1
            s, ok, best, other = cands[0]
            if s >= self.accept and ok and self.links[best].status != "disputed":
                self._merge(best, lid, f"auto-link s={s}")
                return best
            # Reached only if auto-link failed: s < accept, or the DOB hard constraint failed,
            # or the best candidate is disputed. Comparisons are inclusive (>=): s == 0.70 is in band.
            if s >= self.review:
                self.review_queue.append((rk, other, s))
                self._disc("D1", [rk, other], "identity uncertainty", "identity_steward")
        return lid

    def _merge(self, keep, drop, reason):
        L = self.links.pop(drop)
        for r in L.refs: self.ref_link[r] = keep
        self.links[keep].refs |= L.refs; self.links[keep].reasons.append(reason)
        self.facts.setdefault(keep, []).extend(self.facts.pop(drop, []))
        self.decisions.pop(drop, None)

    def confirm_link(self, ref_a, ref_b, reviewer):
        """Authorized human confirmation of a queued identity pair."""
        a, b = self.ref_link[ref_a], self.ref_link[ref_b]
        if a != b:
            self._merge(a, b, f"confirmed by {reviewer}"); self.links[a].status = "confirmed"
            self._evaluate(a)
        self._close("D1", [ref_a, ref_b])

    def pid(self, lid): return canon(self.links[lid].refs)

    # ---- Layer 2 ----
    def _harmonize(self, lid, ev):
        code, _ = self.mapping.get((ev.source, ev.fact_code), (f"{ev.source}.{ev.fact_code}", "unmapped"))
        f = dict(fact_code=code, value=ev.value, source_value=ev.value, source=ev.source,
                 valid_from=ev.valid_from, valid_to=ev.valid_to, observed_at=ev.observed_at,
                 mapping_version=self.mapping_version, event=ev.key, source_event=ev.key)
        lst = self.facts.setdefault(lid, [])
        # D5: late / out-of-order arrival for this fact code
        later = [g for g in lst if g["fact_code"] == code and g["valid_from"] > f["valid_from"]]
        if later:
            self.notes.append(dict(cls="D5", event=ev.key, fact_code=code,
                                   action="recomputed affected intervals under " + self.rule.version))
        lst.append(f)                                              # never overwrite (I3)

    def _current(self, lid):
        out = {}
        for f in sorted(self.facts.get(lid, []), key=lambda x: (x["valid_from"], x["observed_at"], x["source"], str(x["event"]))):
            out[f["fact_code"]] = f
        return out

    # ---- Layer 3 + 4 ----
    def _evaluate(self, lid):
        if lid not in self.links: return
        cur = self._current(lid); vals = {k: v["value"] for k, v in cur.items()}
        missing = [r for r in self.rule.required if vals.get(r, UNKNOWN) == UNKNOWN]
        if missing: outcome, reasons = "indeterminate", ["missing:" + ",".join(missing)]
        else: outcome, reasons = self.rule.fn(vals)
        cand = dict(decision_id=f"{lid}-{len(self.history)+len(self.decisions)+1}", link_id=lid,
                    program_id=self.rule.program_id, interval=self._interval(cur),
                    outcome=outcome, reasons=reasons, rule_version=self.rule.version,
                    mapping_version=self.mapping_version, link_status=self.links[lid].status,
                    source_events=sorted({str(v["event"]) for v in cur.values()}), actor="rule_engine")
        prev = self.decisions.get(lid)
        if not (prev and prev["outcome"] == outcome and prev["source_events"] == cand["source_events"]):
            if prev: self.history.append(prev)                     # I3
            self.decisions[lid] = cand; self._audit(cand)
        self._derived_discrepancies(lid)

    @staticmethod
    def _interval(cur):
        if not cur: return None
        return (str(min(f["valid_from"] for f in cur.values())), str(max(f["valid_to"] for f in cur.values())))

    def _derived_discrepancies(self, lid):
        """D2/D3/D4 are recomputed from current state, so they do not depend on arrival order."""
        refs = sorted(self.links[lid].refs)
        for k in [k for k, d in self.discrepancies.items() if d["cls"] in ("D2","D3","D4") and set(d["refs"]) & set(refs)]:
            del self.discrepancies[k]
        facts = self.facts.get(lid, []); cur = self._current(lid)
        miss = [r for r in self.rule.required if cur.get(r, {}).get("value", UNKNOWN) == UNKNOWN]
        if miss: self._disc("D2", refs, "missing:" + ",".join(miss), "originating_program")
        for i, g in enumerate(facts):                              # D3
            for f in facts[i+1:]:
                if (g["fact_code"] == f["fact_code"] and g["source"] != f["source"] and g["value"] != f["value"]
                        and g["valid_from"] <= f["valid_to"] and f["valid_from"] <= g["valid_to"]):
                    self._disc("D3", refs, "conflict:" + f["fact_code"], "data_owner",
                               extra=tuple(sorted([str(g["event"]), str(f["event"])])))
        a = [f for f in facts if f["fact_code"] == "enrolled_A" and f["value"] is True]   # D4
        b = [f for f in facts if f["fact_code"] == "enrolled_B" and f["value"] is True]
        for x in a:
            for y in b:
                if x["valid_from"] <= y["valid_to"] and y["valid_from"] <= x["valid_to"]:
                    days = (min(x["valid_to"], y["valid_to"]) - max(x["valid_from"], y["valid_from"])).days + 1
                    self._disc("D4", refs, f"overlap {days}d (not presumed improper)", "program_caseworker")
                elif y["valid_from"] > x["valid_to"] + timedelta(days=1):
                    self._disc("D4", refs, f"gap {(y['valid_from']-x['valid_to']).days-1}d", "program_caseworker")

    def _disc(self, cls, refs, desc, owner, extra=()):
        key = (cls, tuple(sorted(map(str, refs))), desc, extra)
        self.discrepancies.setdefault(key, dict(cls=cls, refs=list(refs), desc=desc, owner=owner, status="open"))

    def _close(self, cls, refs):
        for k, d in self.discrepancies.items():
            if d["cls"] == cls and set(map(str, d["refs"])) == set(map(str, refs)): d["status"] = "closed"

    # ---- Layer 5 ----
    def _audit(self, cand):
        hashes = sorted(e.digest() for e in self.log if str(e.key) in cand["source_events"])
        self.evidence.append(dict(cand, person_id=self.pid(cand["link_id"]), event_hashes=hashes))

    def ai_prioritize(self, scorer):                               # I5 advisory only
        self.review_queue.sort(key=scorer, reverse=True); return list(self.review_queue)

    def dispute_link(self, lid, reviewer):                         # I6
        self.links[lid].status = "disputed"
        if lid in self.decisions: self.history.append(self.decisions.pop(lid))
        self.evidence.append(dict(decision_id=f"{lid}-dispute", link_id=lid, person_id=self.pid(lid),
                                  program_id=self.rule.program_id,
                                  outcome="reopened", actor=reviewer, reasons=["identity link disputed"],
                                  rule_version=self.rule.version, mapping_version=self.mapping_version,
                                  link_status="disputed", source_events=[], event_hashes=[]))

    def snapshot(self):
        """Canonical state: keyed by order-independent person IDs. D5 notes excluded (arrival-dependent by definition)."""
        return json.dumps(dict(
            decisions=sorted((self.pid(k), v["outcome"], tuple(v["reasons"]), tuple(v["source_events"])) for k, v in self.decisions.items()),
            disc=sorted((d["cls"], tuple(map(str, d["refs"])), d["desc"]) for d in self.discrepancies.values() if d["status"] == "open"),
            persons=sorted(self.pid(l) for l in self.links)), default=str)

MANDATORY = ("decision_id","person_id","program_id","link_id","source_events","event_hashes","link_status","mapping_version","rule_version","outcome","reasons","actor")
def provenance_complete(rec): return all(k in rec and rec[k] is not None for k in MANDATORY)
