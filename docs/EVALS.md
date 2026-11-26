# DealGuard evals

Built by `tests/evals/build_report.py` from `backend/tests/evals/results/*.json`.
Do not edit by hand. Measured on fake data only (D14).

| Feature | Main metric | Score | Cases | Model | Prompt | Measured |
| --- | --- | --- | --- | --- | --- | --- |
| Chat-to-Deal | — | not measured yet | — | — | — | — |
| Clarity Gate | — | not measured yet | — | — | — | — |
| Change Request Classifier | — | not measured yet | — | — | — | — |
| Rulebook Check | — | not measured yet | — | — | — | — |
| Dispute Evidence Pack | — | not measured yet | — | — | — | — |
| Breach Notice | — | not measured yet | — | — | — | — |
| Handover Pack summary | — | not measured yet | — | — | — | — |
| Submission Checker | — | not measured yet | — | — | — | — |
| Deal Assistant reminders | — | not measured yet | — | — | — | — |
| Rescue skills | — | not measured yet | — | — | — | — |
| Rescue Match | hit@3 | 1.000 | 30 | ollama/qwen3-embedding:0.6b | — | 2026-11-26 (ea48da0) |
| Rescue brief privacy | — | not measured yet | — | — | — | — |

## Details
### Rescue Match
- hit@3: 1.000
- mrr: 1.000
- vector_hit@3: 1.000
- vector_mrr: 0.983
- Notes: ranking only; no LLM. Easy set: filters leave 1-2 profiles in 16 cases.
- Failures (first 10): none

Gate 2: 1 of 12 features measured.
