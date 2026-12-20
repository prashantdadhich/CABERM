"""Seeded synthetic data generator. Contains no real beneficiary data."""
import random
from datetime import date, timedelta
from .core import Event, UNKNOWN

LAST = ["Garcia","Nguyen","Smith","Patel","Johnson","Kim","Brown","Lopez","Davis","Wilson"]
FIRST = ["Ana","Ben","Chen","Dana","Eli","Fatima","Gus","Hana","Ivan","Jo"]

def typo(s, rng):
    if len(s) < 3: return s
    i = rng.randrange(1, len(s)-1); return s[:i] + s[i+1] + s[i] + s[i+2:]

def generate(n_people=50, seed=7, typo_rate=0.15, dup_rate=0.1, missing_rate=0.1):
    rng = random.Random(seed); evs = []; truth = {}; t = 0
    for p in range(n_people):
        last, first = rng.choice(LAST), rng.choice(FIRST)
        dob = str(date(1960,1,1) + timedelta(days=rng.randrange(20000)))
        truth[p] = (f"A{p}", f"B{p}")
        end = date(2026, rng.randint(1, 11), 1)
        t += 1
        evs.append(Event("A", f"a{p}", f"A{p}", (last, first, dob), "enrolled", True, date(2026,1,1), end, t))
        bl, bf = (typo(last, rng), first) if rng.random() < typo_rate else (last, first)
        t += 1
        evs.append(Event("B", f"b{p}", f"B{p}", (bl, bf, dob), "enrolled", False, date(2026,1,1), end, t))
        t += 1
        v = UNKNOWN if rng.random() < missing_rate else rng.random() < 0.8
        evs.append(Event("A", f"a{p}i", f"A{p}", (last, first, dob), "income_verified", v, date(2026,1,1), end, t))
    dups = [e for e in evs if rng.random() < dup_rate]
    return evs + dups, truth
