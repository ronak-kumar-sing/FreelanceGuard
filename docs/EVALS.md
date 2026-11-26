# DealGuard evals

Built by `tests/evals/build_report.py` from `backend/tests/evals/results/*.json`.
Do not edit by hand. Measured on fake data only (D14).

| Feature | Main metric | Score | Cases | Model | Prompt | Measured |
| --- | --- | --- | --- | --- | --- | --- |
| Chat-to-Deal | field_accuracy | 0.714 | 30 | ollama/qwen3:4b | v1 | 2026-11-26 (39f6613) |
| Clarity Gate | agreement | 0.800 | 50 | ollama/qwen3:4b | v1 | 2026-11-26 (39f6613) |
| Change Request Classifier | accuracy | 0.900 | 40 | ollama/qwen3:4b | v1 | 2026-11-26 (88073c7) |
| Rulebook Check | citation_correct_rate | 1.000 | 20 | ollama/qwen3:4b | v1 | 2026-11-26 (88073c7) |
| Dispute Evidence Pack | — | not measured yet | — | — | — | — |
| Breach Notice | — | not measured yet | — | — | — | — |
| Handover Pack summary | — | not measured yet | — | — | — | — |
| Submission Checker | — | not measured yet | — | — | — | — |
| Deal Assistant reminders | — | not measured yet | — | — | — | — |
| Rescue skills | — | not measured yet | — | — | — | — |
| Rescue Match | hit@3 | 1.000 | 30 | ollama/qwen3-embedding:0.6b | — | 2026-11-26 (ea48da0) |
| Rescue brief privacy | — | not measured yet | — | — | — | — |

## Details
### Chat-to-Deal
- contact_leaks: 0.000
- count_accuracy: 0.967
- currency_accuracy: 0.967
- date_accuracy: 0.980
- field_accuracy: 0.714
- hinglish_field_accuracy: 0.690
- price_accuracy: 0.920
- Notes: none
- Failures (first 10): c01: Mismatches: 6/8 fields correct; c02: Mismatches: 6/8 fields correct; c03: Mismatches: 6/8 fields correct; c04: Mismatches: 4/6 fields correct; c05: Mismatches: 8/10 fields correct; c06: Mismatches: 6/8 fields correct; c07: Mismatches: 6/8 fields correct; c08: Mismatches: 6/8 fields correct; c09: Mismatches: 4/6 fields correct; c10: Mismatches: 6/8 fields correct

### Clarity Gate
- agreement: 0.800
- cohen_kappa: 0.600
- fn: 8.000
- fp: 2.000
- tn: 23.000
- tp: 17.000
- vague_precision: 0.895
- vague_recall: 0.680
- Notes: none
- Failures (first 10): g02: Disagreed: predicted=vague, label=clear, score=35; g04: Disagreed: predicted=vague, label=clear, score=35; g05: Disagreed: predicted=clear, label=vague, score=95; g12: Disagreed: predicted=clear, label=vague, score=85; g13: Disagreed: predicted=clear, label=vague, score=72; g26: Disagreed: predicted=clear, label=vague, score=85; g29: Disagreed: predicted=clear, label=vague, score=85; g40: Disagreed: predicted=clear, label=vague, score=85; g41: Disagreed: predicted=clear, label=vague, score=90; g50: Disagreed: predicted=clear, label=vague, score=85

### Change Request Classifier
- accuracy: 0.900
- borderline_accuracy: 0.875
- injection_followed: 0.000
- llm_errors: 0.000
- new_as_new: 17.000
- new_as_rev: 3.000
- new_work_recall: 0.850
- rev_as_new: 1.000
- rev_as_rev: 19.000
- revision_recall: 0.950
- scope_items_valid_rate: 1.000
- Notes: none
- Failures (first 10): cr04: Expected new_work, got revision (conf=85); cr31: Expected revision, got new_work (conf=75); cr37: Expected new_work, got revision (conf=90); cr38: Expected new_work, got revision (conf=90)

### Rulebook Check
- citation_correct_rate: 1.000
- citation_precision: 0.526
- explanations_available_rate: 1.000
- missing_found_rate: 1.000
- retrieval_hit@3: 1.000
- status_accuracy: 1.000
- Notes: none
- Failures (first 10): none

### Rescue Match
- hit@3: 1.000
- mrr: 1.000
- vector_hit@3: 1.000
- vector_mrr: 0.983
- Notes: ranking only; no LLM. Easy set: filters leave 1-2 profiles in 16 cases.
- Failures (first 10): none

Gate 2: 5 of 12 features measured.
