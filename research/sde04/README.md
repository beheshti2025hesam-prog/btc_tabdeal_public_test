# SDE-04 Research Module

- funding_crowding_v1.py contains the frozen funding z-score, prior-hour price context, time alignment, candidate generation, gap censoring, and hash-chain helpers.
- shared_r3_futures_simulator_v2.py is the HES-R3 common futures simulator with an additive candidate-provenance patch only. Its exact source and patch hashes are frozen in the preregistration document; the unified patch is retained under docs/research/.
- The runner and collector live under scripts/. The raw Gate archives are not committed; their hashes and source URLs are preserved under evidence/sde04_funding_crowding_v1_20261221/.

Do not import this module into Mother, Paper, or production execution. It has research-only authority.
