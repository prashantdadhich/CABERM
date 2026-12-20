"""Seeded synthetic data generator with ground truth. Contains no real beneficiary data."""
import random
from datetime import date, timedelta
from .core import Event, UNKNOWN

LAST = ["Garcia","Nguyen","Smith","Patel","Johnson","Kim","Brown","Lopez","Davis","Wilson"]
FIRST = ["Ana","Ben","Chen","Dana","Eli","Fatima","Gus","Hana","Ivan","Jo"]

def typo(s, rng):
    if len(s) < 3: return s
    i = rng.randrange(1, len(s)-1); return s[:i] + s[i+1] + s[i] + s[i+2:]

def person(rng):
    return rng.choice(LAST), rng.choice(FIRST), str(date(1960,1,1) + timedelta(days=rng.randrange(20000)))

def generate(n_people=50, seed=7, typo_rate=0.15, dup_rate=0.1, missing_rate=0.1,
             conflict_rate=0.1, transition_mix=(0.7, 0.15, 0.15)):
    """Each person transitions from program A to B. transition_mix = (clean, gap, overlap).
    Returns (events, truth) where truth[p] = (A ref, B ref)."""
    rng = random.Random(seed); evs = []; truth = {}; t = 0
    for p in range(n_people):
        last, first, dob = person(rng); truth[p] = (f"A{p}", f"B{p}")
        a_end = date(2026, rng.randint(2, 10), 1) - timedelta(days=1)
        r = rng.random()
        if r < transition_mix[0]: b_start = a_end + timedelta(days=1)
        elif r < transition_mix[0] + transition_mix[1]: b_start = a_end + timedelta(days=rng.randint(10, 45))
        else: b_start = a_end - timedelta(days=rng.randint(5, 20))
        bl = typo(last, rng) if rng.random() < typo_rate else last
        t += 1; evs.append(Event("A", f"a{p}", f"A{p}", (last, first, dob), "enrolled", True, date(2026,1,1), a_end, t))
        t += 1; evs.append(Event("B", f"b{p}", f"B{p}", (bl, first, dob), "enrolled", True, b_start, date(2026,12,31), t))
        v = UNKNOWN if rng.random() < missing_rate else rng.random() < 0.8
        t += 1; evs.append(Event("A", f"a{p}i", f"A{p}", (last, first, dob), "income_verified", v, date(2026,1,1), date(2026,12,31), t))
        if v is not UNKNOWN and rng.random() < conflict_rate:
            t += 1; evs.append(Event("B", f"b{p}i", f"B{p}", (bl, first, dob), "income_verified", not v, date(2026,1,1), date(2026,12,31), t))
    evs += [e for e in evs if rng.random() < dup_rate]
    return evs, truth

def labeled_pairs(n=400, seed=11, typo_rate=0.3):
    """Labeled record pairs for threshold calibration: matches (with typos) and hard non-matches."""
    rng = random.Random(seed); out = []
    for _ in range(n):
        l, f, d = person(rng)
        out.append(((l, f, d), (typo(l, rng) if rng.random() < typo_rate else l, f, d), 1))
        l2, f2, d2 = person(rng)
        r = rng.random()
        if r < 0.4: l2, f2 = l, f                       # same name, different person
        elif r < 0.7:                                   # same DOB and first name, different surname
            d2, f2 = d, f
            l2 = rng.choice([x for x in LAST if x != l])
        if (l2, f2, d2) == (l, f, d):                   # indistinguishable records cannot be labeled non-match
            continue
        out.append(((l, f, d), (l2, f2, d2), 0))
    return out
