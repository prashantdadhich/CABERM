# CABERM reference implementation (v0.1.0)

A synthetic-data prototype of the **Cross-Agency Benefits Eligibility Reconciliation Model** (CABERM), described in the manuscript by Prashant Sharma (ORCID 0009-0007-8783-2959).

> Scope: research prototype. It uses only seeded synthetic data and makes no claim of field performance. It does not represent a deployed agency system.

## Layers
| Layer | Implementation |
|---|---|
| 1 Identity resolution | `Engine._resolve` – weighted bigram scoring, DOB hard constraint, review band, no forced merge |
| 2 Harmonization | `Engine._harmonize` – canonical facts with valid time and transaction time; conflicts recorded, never overwritten |
| 3 Rule adjudication | `Rule` – versioned deterministic rules; `indeterminate` when facts are missing |
| 4 Reconciliation | idempotent event keys; typed discrepancies D1–D3 (D4–D6 are planned) |
| 5 Audit | evidence records with event hashes, rule and mapping versions, actor |

## Invariants (manuscript Section 4.6) → tests
| Invariant | Test |
|---|---|
| I1 Idempotency | `test_I1_idempotency` |
| I2 Replay determinism | `test_I2_replay_determinism` |
| I3 Non-destructive correction | `test_I3_non_destructive_correction` |
| I4 Provenance completeness | `test_I4_provenance_completeness` |
| I5 Authority separation | `test_I5_authority_separation` |
| I6 Dependency invalidation | `test_I6_dependency_invalidation` |

## Run
```bash
python -m pytest -q
python evaluate.py 7 200     # seed, number of synthetic people
```
No third-party dependencies beyond pytest.

## Known limitations
- Matching weights and thresholds are illustrative, not calibrated.
- Replay determinism is checked on decision outcomes; link-ID naming depends on arrival order.
- D4 (interval overlap/gap), D5 (late-event recomputation reporting) and D6 (mapping incompatibility) are not yet implemented.
- AI assistance is represented only by an advisory prioritization hook.

## Citation
Sharma P. CABERM reference implementation, v0.1.0. 2026. [DOI pending – Zenodo]

## License
MIT
