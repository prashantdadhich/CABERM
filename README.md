# CABERM reference implementation (v0.2.2)

A synthetic-data prototype of the **Cross-Agency Benefits Eligibility Reconciliation Model** (CABERM), described in the manuscript by Prashant Sharma (ORCID 0009-0007-8783-2959).

> Scope: research prototype. It uses only seeded synthetic data and makes no claim of field performance. It does not represent a deployed agency system.

## Layers
| Layer | Implementation |
|---|---|
| 1 Identity resolution | `Engine._resolve`: weighted bigram scoring, DOB hard constraint, inclusive review band, no forced merge, human `confirm_link`, order-independent person IDs; thresholds from `calibration.calibrate` |
| 2 Harmonization | `Engine._harmonize`: append-only canonical facts with valid time, transaction time and source-event reference; conflicts recorded, never overwritten |
| 3 Rule adjudication | `Rule`: versioned deterministic rules with program ID; `indeterminate` when facts are missing |
| 4 Reconciliation | idempotent event keys; discrepancy classes D1-D6; canonical-order `replay` |
| 5 Audit | evidence records (event hashes, rule and mapping versions, actor); `receipts` log of every delivery, accepted or rejected |

## Identity routing rule
For each new reference, the best opposite-source candidate (highest score, ties broken by reference) is evaluated:
1. Auto-link if `score >= accept` **and** DOB matches **and** the candidate link is not disputed.
2. Otherwise, route to review (D1) if `score >= review`.
3. Otherwise, leave unmatched.

Both comparisons are inclusive, so a score of exactly 0.70 meets a 0.70 bound. With `accept = review = 0.70`, rule 2 is reached only by pairs that fail the DOB hard constraint (or whose candidate is disputed).

## Invariants -> tests
| Invariant | Tests |
|---|---|
| I1 Idempotency | `test_I1_idempotency`, `test_case1_duplicate_delivery_I1` |
| I2 Convergent replay (same final computed state) | `test_I2_replay_determinism_full_state`, `test_case2_reversed_arrival_I2` |
| I3 Non-destructive correction | `test_I3_non_destructive_correction`, `test_case3_disputed_link_I3_I6` |
| I4 Provenance completeness | `test_I4_provenance_completeness` |
| I5 Authority separation | `test_I5_authority_separation` |
| I6 Dependency invalidation | `test_I6_dependency_invalidation`, `test_case3_disputed_link_I3_I6` |

D5 late-arrival notes are audit-only and excluded from the I2 final computed state.

## Run
```bash
python -m pytest -q          # 19 tests
python evaluate.py 7 200     # seed, number of synthetic people
```
Python 3 standard library only, plus pytest.

## Synthetic results (seed 7, 200 people, 677 deliveries, 620 unique events)
| Condition | TP | FP | FN | Precision | Recall | Hypotheses | Review queue | Indeterminate |
|---|---|---|---|---|---|---|---|---|
| Uncalibrated (accept 0.92) | 170 | 0 | 30 | 1.00 | 0.85 | 230 | 132 / 399 | 44 / 230 |
| Calibrated (accept 0.70) | 198 | 0 | 2 | 1.00 | 0.99 | 202 | 104 / 399 | 18 / 202 |

Review-queue denominator: 399 new references evaluated against an opposite-source candidate.

Calibration pairs (seed 11, 800 pairs, 400 matches) at 0.70: TP 384, FP 2, FN 16, TN 398 (precision 0.995, recall 0.96).
Holdout pairs (seed 99, 800 pairs, 400 matches) at 0.70: TP 388, FP 6, FN 12, TN 394 (precision 0.985, recall 0.97).

## Known limitations
- Synthetic data only; the demographic generator is simple.
- D4 compares programs A and B only.
- D5 is logged as a note; no retroactive rule-change engine.
- AI assistance is only an advisory prioritization hook.

## Changelog
- **0.2.2**: `receipts` audit log of all deliveries; documented inclusive routing rule; boundary test at 0.70; 19 tests.
- **0.2.1**: `program_id` and interval on decision candidates; source-event reference on canonical facts; worked-example tests; 18 tests.
- **0.2.0**: D4-D6; threshold calibration with holdout; order-independent person IDs; canonical replay; human link confirmation.
- **0.1.0**: initial five-layer engine.

## Citation
Sharma P. CABERM reference implementation, v0.2.2. 2026. DOI: [add after Zenodo release]. See `CITATION.cff`.

## License
MIT
