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
   - The same holds when an appendix has its own exclusions but is "בהתאם לתנאים, סייגים וחריגים" of General Terms it does
     not hold (#4 Ayalon 1346 → appendix 512): a general exclusion it does not print (violence / riots, war, pre-existing)
     is unknown, never "✓ אין חריג כזה". Code: `subject_to_general_terms` (not when the document holds a General Terms
     chapter), export `d.gtr`, `_GTR_NONE`; page `GEN_EXCL`, `gtrRef`.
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
6. **Israeli insurance synonyms.** "תשישות נפש" = דמנציה / אלצהיימר; "סרטן שד / ערמונית מקומי" = "סרטן מוקדם" =
   Carcinoma in Situ (CIS). Never "✗ אין" or green when the other side covers the synonym. "כריתה מקומית" is not CIS.
   - Code: export `_synonyms`, `_early_alts`, `@dementia` / `@cis` in `_CONCEPT_WORDS`; page `SYN_PHRASES`, `CONCEPT`.
7. **Never green on procedural or boilerplate clauses.** "בהתאם לתנאים, סייגים וחריגים", document or claim-notice
   requirements, the medical confidentiality waiver, the duty of disclosure, an administrative military-service notice,
   counting rules, and "X: לא כולל ..." scope notes are neither an advantage nor a difference.
   - Code: page `PROC_PT`, `SCOPE_NOTE_PT` (in `SKIP_PT`), neutral `TOPIC_DIR` entry; judge prompt rule.
8. **A gap between claims is a waiting period.** "365 יום בין מקרה ראשון לשני" makes the waiting row neutral ("ראה מקרה
   ביטוח נוסף"), never a green "אין תקופת המתנה" on the other side. Code: page `gapElsewhere`.

Rules 6–8 and the extension of rule 1 are in the "כללי פסיקה (לקוח, 25.12.2026, #4 / #17)" block of both prompts.
Manual DB fixes keep extra cited pages in `raw_response.pages`; the page shows them as additional page links.

## Before deploying the review page

All must pass:
- `$PY scripts/check_review_regressions.py frontend/public/review.html --pdf-dir ../../polydata-review/pdf` → `ALL PASS`.
  Check 15 covers guardrails 1–5 plus the #7 Clal 2670 and #40 Phoenix 9629 items; check 16 covers 6–8, the `gtr`
  extension and the #4 Ayalon 1346 / #17 Hachshara 532 items. `ALL_FAILS=1` prints every failure.
- `$PY scripts/check_pair_consistency.py frontend/public/review.html` → `{} pairs: 0`.
- `$PY -m pytest -q`.

Then push all three repos together: this repo (branch `review-page`), `polydata-review` (main) and the parent `POLY DATA` (main).
