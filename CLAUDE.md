# insurance_ai_platform – rules for future batches

Environment: `PY=.venv/Scripts/python.exe`, `PYTHONIOENCODING=utf-8`, run from this folder.
Full re-run order, costs and gates: `docs/rerun_runbook.md`.

## Global comparison guardrails (client, 2026-12-25)

These hold for every appendix and every pair, not only for the reviewed ones. Each is enforced in code; keep the
prompt rules and the code backstops in step when changing either.

1. **Do not infer that an exclusion is absent from silence.** When an appendix refers its exclusions to the General Terms
   (תנאים כלליים) and those terms are not in the PDF, the answer is "כפוף לתנאים הכלליים (לא מפורט בנספח)". It is neutral,
   never "אין חריג" or a green "✓ אין חריג כזה" (congenital, suicide, drugs, radiation, war). Never claim a deduction
   ("מנוכה") that the appendix does not state.
   - Code: `core/questions/validation.py` `defers_to_general_terms`, `document_deducts`, `claims_deduction`,
     `apply_global_guardrails`. Page: `d.gt`, `GT_NOTE`, `sideWinner`. Pair check: `core/matching/pair_consistency.said`.
2. **Section-aware full-text matching.** "כלול / נזכר בנוסח המלא" for early-cancer / pre-malignant items comes only from
   coverage or definition text, never from an exclusions list ("מקרה הביטוח אינו כולל:").
   - Code: `scripts/export_review_data.py` `exclusion_spans` (heading spans plus inline sentence spans), `_EARLY_CANCER_PT`.
3. **Keep source units and exact definitions.** Show periods in the appendix's own unit (30 חודשים, not 900 ימים).
   12 חודשים = שנה אחת, so equal durations get no green. Keep apart: a claim payment deadline vs a filing deadline;
   reinstatement after cancellation vs automatic or periodic renewal; termination events (non-payment, cancellation, loan
   repaid) vs exclusions.
   - Code: page `UNIT` (month = 365/12 days), `near()`, `numKey`, `PERIOD()`; `TERMINATION_ITEM`, `_TERMINATION_SEG`,
     `TERMINATION_PT`, `renewal_only_after_cancellation`.
4. **Strict green.** Never on an empty cell, a list tail, a cap or maximum, an "אין" that the competitors share, or an
   identical %, cap or duration. A tie on any row blocks the selected column's green.
   - Code: page `noGreenOnSame`, `CAP_LABEL`, `TOPIC_DIR`, the tie logic in `sideWinner` and `winOf`.
5. **Keep exact bullet boundaries.** A qualifier belongs only to the item it is printed under (e.g. "אלא אם כן התפשטו"
   applies to SCC only, not BCC). Do not merge or split list items during extraction.
   - Code: the answer prompt in `core/questions/llm_answer.py`. The judge prompt in `core/matching/semantic_judge.py` has
     the same block, and changing it invalidates the judge cache.

## Before deploying the review page

All must pass:
- `$PY scripts/check_review_regressions.py frontend/public/review.html --pdf-dir ../../polydata-review/pdf` → `ALL PASS`.
  Check 15 covers the guardrails above plus the #7 Clal 2670 and #40 Phoenix 9629 items.
- `$PY scripts/check_pair_consistency.py frontend/public/review.html` → `{} pairs: 0`.
- `$PY -m pytest -q`.

Then push all three repos together: this repo (branch `review-page`), `polydata-review` (main) and the parent `POLY DATA` (main).
