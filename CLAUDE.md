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
9. **SHABAN layer = exhaustion duty, not the deductible waiver.** A surgery appendix is "משלים שב"ן" only when it requires
   using the HMO plan (שב"ן) first. One with a deductible and no such duty is "מהשקל הראשון עם השתתפות עצמית" even if the
   deductible is waived when the HMO plan takes part (#21 Harel 462: tier `שקל ראשון עם השתתפות עצמית`, label "ניתוחים עם
   השתתפות עצמית (3,000 ₪, ללא חובת מיצוי שב"ן)"). Its parallels are of the same tier, else the same family (first shekel);
   against a משלים שב"ן appendix the tier row shows the difference, never "בשניהם ... משלים לשב"ן". A line that only names the
   layer ("מעבר לזכאות שב"ן", "משלים שב"ן אינו חלק מהנספח", "מהשקל הראשון") is no cover item: never green, never "✗ אין".
   The tier is hand-tagged from the PDF's own "סוג הביטוח" field (a regex on "מעבר לשב"ן" is unreliable).
   - Code: `docs/review_doc_tags.json`; page `findOutcome` (family fallback `fam`), `LAYER_PT` in `SKIP_PT.good`.
10. **More synonyms.** "ניתוח קיצור קיבה" = "ניתוח בריאטרי" / BMI (a carve-out "למעט" from the cosmetic exclusion);
    "שירות בגוף ביטחוני או משטרתי" = "פעילות (ישירה) בעלת אופי צבאי" (never the administrative "בעת שירות צבאי" notice).
    A good point that ends "בניכוי השתתפות עצמית" is matched without that tail.
    - Code: export `_STOMACH_STAPLING` in `_synonyms`, `_CARVE_CAUSES` / `_FullText.carve_out`, `_BAD_CAUSES["military"]`,
      `_DEDUCT_TAIL`; page `namedBy` in `markAdvantages` (no green on a good list row the other side names).
11. **Consultation caps per consultation.** "3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות" – count per year and amount per
    consultation; never "1,500 ₪ להתייעצות בשנה" or "עד 1,500 ₪ בשנה" when the PDF caps each consultation.
    - Code: `core/questions/validation.py` `consultation_cap`, `fix_consultation_cap` (in `apply_global_guardrails`).
12. **More synonyms (#47).** "איבוד לדעת" / "איבוד דעת" = "התאבדות" / "פגיעה עצמית"; "סרטן חוזר" = "סרטן שני" / "גידול ממאיר
    נוסף"; "צנתור כלילי טיפולי" = "מקרה ביטוח מיוחד" when it names catheterization; "לאחר תום תקופת הביטוח" is held by "לפני
    מועד תחילת תקופת הביטוח, או לאחר תום תקופת הביטוח". Never "✓ אין חריג כזה" or "✗ אין" when the other side holds the synonym.
    - Code: export `_SELF_KILL`, `_RECUR_CANCER` in `_synonyms`, `_BAD_CAUSES["suicide"/"after_end"]`, `_GOOD_CONCEPTS` /
      `_FullText.good_concept`, `_BUNDLE` / `_FullText.bundle_part`; page `SYN_PHRASES`, `CONCEPT["@recur"]`, `STRONG`,
      `BUNDLE` in `hasPoint`; `NOT_IN_DOC` no longer fires on "מחלות שאינן מפורטות".
13. **Never cite a Table of Contents page.** A citation on a "תוכן עניינים" page moves to the page that holds the clause
    (quote coverage), else no page. #47 AIG Extra Care: cover / conditions p.10–14, renewal p.18, never p.2.
    - Code: `core/questions/evidence_page.py` `is_toc_page`, `toc_pages`, `off_toc_page` (in `checked_page`).
14. **Disease-list completeness and strict green.** A numbered disease list is copied with every item, exact names and the
    same count (#47: 48 items incl. זאבת (לופוס), "לב-ריאות" not "כבד-לב", "צנתור כלילי טיפולי"). A restriction ("ערמונית רק
    אחרי כריתה מלאה") is never green; "אין" on both sides (e.g. no age reduction of the sum) is a tie, never green;
    "אפשרות ביטול פוליסה" is procedural (a termination item).
    - Code: page `RESTRICT_PT` in `SKIP_PT.good`, `SURVIVAL_PT` in `SKIP_PT.bad`, `sideWinner` (both none → tie),
      `TERMINATION_PT` / `TERMINATION_ITEM` with the "אפשרות / זכות ל" prefix.
15. **Systemic QA gate (client, 2026-12-27).** Every rule above holds on all 48 appendices, every view (all companies and each
    company alone), not only on the reviewed pairs. `scripts/qa_all_48.py` renders all 411 views and checks them against each
    PDF's own text (the pipeline's reading, OCR for scanned pages: `core/pdf_processing/page_text_cache.py`).
    - "נזכר / כלול בנוסח המלא" only when the line's distinctive words stand together as whole words in one window of the PDF,
      or in one sentence of the appendix's own answers (`core/matching/strict_words.py`). "טיפולים פסיכולוגיים" is never in
      "נוירופסיכולוגיות". "כלול" needs a cover clause, outside an exclusion section. Only some of the words → neutral "לא מפורט
      בנספח" (`d.fp`, `data-ment="part"`); none → "✗ אין". A parallel's status is of the selected appendix's own wording of the
      line, the exact wording before its key. Export `line_status`, `d.ft/fm/fo/fp/fn` as indices into `DATA.lines`; page
      `lineSt`, `wordsOf`, `stOf`.
    - Never "✗ אין" on the core cover: death in a mortgage life appendix, critical-illness diagnosis, cancer in a CI document
      (page `CORE_DEATH`, `CORE_CI`, `CORE_CANCER`).
    - BCC never carries the SCC "אלא אם כן התפשטו" (`validation.fix_bcc_spread`). A mixed side of a gtr appendix ("קיים חריג
      מצב קודם; לא נמצא חריג מלידה") drops its inferred "אין חריג מלידה" (`validation.inferred_denial`, export `_guard_side`).
    - No green "אין השתתפות" against a deductible on ancillary services only (page `noGreenAncillaryDeductible`); no green
      "✓ אין" when two parallels lack the same exclusion (`sharedLack`).
    - Point-vs-point keeps the base period of "פרמטרים מרכזיים" (90 days, not only 365 / 180; page `withBase`). "תקרות" shows
      no partial-payout rate ("סרטן מוקדם: 15%", "קרוהן: 20% מסכום הביטוח"; page `capText`, `PCT_RATE`).
16. **Completeness and alignment gate (client, 2026-12-27, #22 / #23 / #28 / #29 / #33 / #34 / #38).** `qa_all_48.py` checks 11–14
    and the tightened 2 / 5 / 9 / 10:
    - A deductible on an ancillary / optional service only (second / pathology opinion, psychological support, screening, medical
      research and case management, consultation): NEITHER cell of the deductible row is green (export `ancillary_only_deductible` →
      `d.dedAnc`; page `noGreenAncillaryDeductible(t, ds)`, `ANCILLARY_ONLY`).
    - BCC and SCC named together under one carve-out ("BCC ו-SCC אלא אם התפשטו", "BCC/SCC ללא התפשטות") are split: "Basal Cell
      Carcinoma (בכל מקרה); Squamous Cell Carcinoma אלא אם ..." (`validation.split_joined_bcc_scc`, also in quotes and pair texts). A
      visual-order PDF line (".1 אלא אם כן התפשטוSquamous") is no tie of the carve-out to BCC (`document_ties_spread_to_bcc`).
    - Nuclear / unconventional weapons = war-time nuclear material ("חומר גרעיני מלחמתי", "תהליכים גרעיניים"): export cause
      `nukeweapon` (also a bare "נשק לא קונבנציונלי" line); never "✓ אין חריג כזה" when the column's PDF prints that exclusion family
      (check 11, #29 Direct 216/02 §11.4.3).
    - Never infer "ללא הגבלת זמן" for a pre-existing condition exclusion the appendix sends to the General Terms / regulations: "משך
      החריג אינו מפורט בנספח", also for a bare "החריג אינו מוגבל לתקופה" (`validation.preexisting_duration_unstated`, `fix_unlimited_preexisting`, in answers, short points, pair
      sides, summaries; check 12, #34 Migdal 2146, Menorah 707 / 708, Hachshara 532, Harel 512).
    - Two items share an exclusion line only by a topic word, never by a qualifier ("מסוימות", "מוחרגות", "חריג", "אחרים"; page
      `ALIGN_FILLER` in `itemSim`, also "בנספח" / "לא מפורט"; check 13: "טיסות מסוימות" was opposite "מחלות עור מסוימות"). A line that
      holds the selected appendix's item is matched against that item only, never through another parallel's item (`alignedList`: Ayalon
      529 "BCC" got Direct's "Hyperkeratosis" through Clal's "BCC ו-Hyperkeratosis"; Harel 462's nuclear line got war-only items).
    - Every major exclusion family the PDF prints (suicide, drugs, nuclear, war, crime, military) is in the extracted exclusions; the
      export adds the PDF's own clause (`missing_exclusions`, #34 §5.9 "ניסיון התאבדות או פגיעה עצמית מכוונת"; check 14).
    - The covered-events summary holds every disease of the appendix's own full list (`complete_lists`, #34: עמילואידוזיס ראשונית,
      ניוון שרירים Limb Girdle / Becker Duchenne; check 10).
    - "מה מכוסה" / "סוג תגמול" cite the policy clause, not a disclosure summary (גילוי נאות / תמצית תנאי הביטוח / תיאור הכיסויים): the
      page the appendix's insured-event / benefit-calculation answers cite (`evidence_page.disclosure_pages`, `off_disclosure_page`,
      export `_CLAUSE_CITED`; check 9; #34 p.16 → p.2 / p.9). The quote moves with the citation: the clause answer's quote on that page
      (regression check 9 "cited page holds the quote").
17. **"לא מפורט בנספח" only when the appendix does not name the line (client, 2026-12-28, #33 Migdal 2150 / #3 Ayalon 529).** Before a
    card shows the neutral "לא מפורט בנספח" for a covered event, early-cancer item or exclusion, the line is looked up in the appendix's
    PDF and its own answers: all of its words together (a window of at least three tokens per word; a negation only before or among
    the words, never after the last one and never before a list number: Migdal p.2 "לויקמיה, לימפומה ומחלת הודג'קין. ... אינו כולל"),
    "בשד" = "שד", "גילוי / אבחון" are generic; and medical subjects in any spelling or wording (`strict_words.SUBJECTS`: leukemia /
    lymphoma / Hodgkin, CLL = "C.L.L" = "לוקמיה לימפוציטית כרונית", thyroid, MGUS, Kaposi, skin T-cell lymphoma, breast CIS = "סרטן שד
    מקומי" = "CARCINOMA IN SITU של סרטן שד", cervix CIS = CIN3 = "דיספלזיה קשה של צוואר הרחם", prostate Gleason, early cancer). A cover
    subject counts outside an exclusion section with no negation right before; an exclusion-only disease anywhere (Migdal lists them
    under "אינו כולל" with no heading). Then "נזכר בנוסח המלא · עמוד N" (`d.fm`), or from its own answers `d.fo`.
    - Code: `core/matching/strict_words.py` `WordIndex.find`, `_SHORT_BODY`, `SUBJECTS`, `subjects_page`; export `line_status`.
      QA check 15; check 3 accepts the same subjects (`_subjects_held`).
    - A deductible on screening tests only is ancillary (#33 Migdal 2150 §5 p.4, 400 ₪): a date ("15.12.2018") is no segment of the
      answer (`ancillary_only_deductible`, check 5).
    - The deductible and qualifying / waiting / survival period answers cite their own clause, not the disclosure summary: a numbered
      heading of the topic on a page outside the summary and the TOC, the quote from that clause (`evidence_page.clause_page`,
      `clause_quote`, `TERM_QUESTIONS`; check 9; #33 p.5 / p.6 → §5 / §6 p.4).

18. **PDF-grounding gate (client, 2026-12-28, #31 Migdal 2360 d35 blind audit).** `qa_all_48.py` checks 16–23 hold every extracted
    answer against the PDF's own text (pdftotext for the 43 text PDFs, the OCR reading for d22 / d40 / d41 / d43 / d69; helpers in
    `scripts/qa_grounding.py`, cache `data/processed/qa_pdftotext/`):
    - 16: no exclusion / cover point whose core words are nowhere in the PDF ("ניתוחים לדיסק" in d35: no "דיסק" at all). Framing and
      paraphrase words (`_FRAME`), spelling skeletons and `_EQUIV` synonyms do not count as missing.
    - 17: every numbered clause of the PDF's exclusions chapter is in an exclusion-like answer (d35 §5.2 fertility; before start / after
      end / qualifying period; AIG mortgage MAX ch.4 sports / flights; Menorah 903 §8.5 pregnancy carve-outs).
    - 18: a covered carve-out (למעט / ואולם / יכוסה) is never an exclusion point (d35 §5.3.2 bariatric, BMI > 36 with diabetes or blood
      pressure, or > 40; breast reconstruction).
    - 19: no "not covered outside the network" when the PDF pays there (d35 §4.3.2: a substitute treatment up to the maximum on the
      insurer's website).
    - 20: no "✓ אין חריג כזה" when the column's PDF prints the exclusion, any category (synonyms: "לאחר תום / סיום הביטוח", "שירות
      ביטחוני", "השתלת איברים"; export `_BAD_CAUSES["after_end" / "military"]`).
    - 21: no GT note in a column whose PDF replaces the General Terms' exclusions ("לא יחולו החריגים המפורטים בתנאים הכלליים ובמקומם
      יבואו", `validation.replaces_general_exclusions`); no "לא מפורט בנספח" on a cover line "<head>: items" whose head concept (two
      distinctive words) the PDF covers (export `head_concept`, `line_status` → `fm`; #33 vs Clal 2670 "סרטן מוקדם" d11 §2.2).
    - 22: a deductible on one specific service only (out-of-basket drugs "300 ₪ למרשם", #46 AIG Medicare) sets `d.dedAnc`; no green
      opposite it (export / page `ANCILLARY_DED`).
    - 23: the cited pages hold every locatable segment of the answer (no off-by-one, no disclosure-only page; extra pages in
      `raw_response.pages`).
    - Fixes: `docs/grounding_fixes_2026-12-28.json` (built by `scripts/build_grounding_fixes.py`: hand text fixes from each PDF clause,
      computed citations, new short points in `review_condensed.json`), applied by `reapply_manual_fixes.py ... --only=qa` (its "pages"
      field sets `raw_response.pages`).
19. **No false "✓ אין חריג כזה" / "לא מפורט בנספח" (client, 2026-12-28 round 2, #18 / #1 / #39, #31 / #16 / #24).**
    - A generic exclusion holds its members: "סרטני עור למיניהם" holds BCC, SCC, Hyperkeratosis, thin melanoma, skin T-cell
      lymphoma; "טרום סרטניות" holds dysplasia / CIN1-2; "סרטן מקומי של צוואר הרחם" holds CIN3; "גידולים ... הכשל החיסוני הנרכש"
      holds Kaposi (#18 Hachshara 49 §3ב). One way only: a BCC exclusion never holds SCC. Export `_EXCL_FAMILIES`, `excl_family`.
    - Cosmetic = aesthetic = "ניתוחי יופי" (export cause `cosmetic`, #39 Phoenix 191 §9); military = "שירות(ו) של המבוטח בצה"ל",
      "כוחות הביטחון", "צבאית או משטרתית" (#1 Ayalon Mimonit §11ו, #39 §9.4.3); the PDF typo "בעלת אופן צבאי" too (Menorah 709 §8.8,
      Migdal 2350 §5.2). Check 20 ignores an answer sentence that denies the exclusion ("אין חריג מפורש ... לפגיעה בשירות צבאי",
      Direct 216/02, which has no military exclusion: its "✓ אין" is right).
    - Before "לא מפורט בנספח", one sub-clause of the PDF (cut at ";", a sentence end or a clause number) that holds all the line's
      words counts, however far apart (cover lines outside exclusions with no negation, exclusion lines inside them, carve-outs
      anywhere); "בחו"ל" = "מחוץ לישראל"; an excluded "השתלת איברים" = "השתלה" = "השתלה כהגדרת הפיקוח" (the whole term anywhere in the PDF: d35 §5.5 sits on p.4, its chapter
      heading on p.3; only for a bare transplant exclusion line, `bare_transplant`, never a restriction such as "השתלה רק לפי חוק השתלת
      איברים" against a transplant cover). Qualifiers ("בהסדר", "כלול", "אירוע") drop while two other
      words say which line it is (`strict_words.SOFT`: "אירוע רפואי חמור" keeps "אירוע").
      `strict_words.clause_page`, `abroad`, export `line_status`, QA check 15 the same way (#31 d35 §3.1.2–3.1.3 surgeon /
      anesthetist, #16 d20 §7.1 qualifying-period event, #42 d46 §5.4 transplants, #24 d28 §4.2.2–4.2.3).
    - The core cover keeps "כלול (מקרה הביטוח)" over a bare "נזכר" (page `stOf`); a CI lump sum "בגין מחלה קשה" is core (`CORE_CI`,
      check 4 `CORE`; Phoenix 1541 was "✗ אין").
    - Check 23 also needs every figure of a qualifying / waiting / survival answer on a cited page (#24 Harel 512: 90 days in §5 p.3,
      not the §1.4 definition on p.2).

20. **The `partial` tag and a deductible sent to the schedule (client, 2026-12-28 round 3, #11 Direct 92/01 d15 blind audit).**
    - `partial` ("גילוי נאות / תמצית", `docs/review_doc_tags.json`) only on a PDF that is a disclosure summary alone. One that also
      holds the policy terms (d15: p.1–3 summary, p.4–9 policy with the §3 cover table and §8 exclusions) is not partial: its
      exclusions compare normally (no "לא ניתן להשוות – חסר במסמך"), its cover lines (anesthetist, consultations before / after the
      surgery) are looked up in the whole PDF. A "ריכוז הכיסויים ומאפייניהם" / "ריכוז תנאים" / "פירוט הכיסויים בפוליסה" page is a
      summary page, so "סוג תגמול" / "סכום ביטוח" cite the policy clause (d15 §3 p.5–6, exclusions p.7–9). QA check 24: a partial
      appendix with ≥3 numbered exclusion clauses or a numbered policy chapter outside the summary / TOC pages fails.
      Remaining partial: Harel 515, Harel 516, AIG transplants disclosure (4-page disclosure documents only).
    - A deductible "כמפורט בדף פרטי הביטוח" (or "מפרט הפוליסה", "דף הרשימה") with no amount is unknown: the answer, short form and pair
      sides read "ההשתתפות העצמית כמפורט בדף פרטי הביטוח – הסכום לא מפורט בנספח", never "קיימת השתתפות עצמית" or a "כן"; a
      competitor's "אין השתתפות" is never green opposite it (overview and pair cards). Code: `validation.deductible_in_schedule`,
      `fix_schedule_deductible` (in `apply_global_guardrails`), export `_guard_side` / `d.dedSched`, page `SCHED_DED` in `sideWinner`
      and `noGreenAncillaryDeductible`. QA check 25.
    - d15 fixes: `scripts/build_grounding_fixes.py` (answers: §3 scope incl. consultations / anesthetist, death 80,000 ₪ only when
      the insured was over 21 at death §5 p.7, every §8 exclusion as an explicit point incl. nuclear §8.2.10 p.8) and
      `scripts/build_d15_pair_fixes.py` (pair sides, both directions → `docs/d15_pair_fixes_2026-12-28.json`, `--only=matches`).

21. **Survival ≠ qualifying / waiting; the partial notice only in its own column (client, 2026-12-28 round 4, #6 / #7 / #11 / #8 / #43).**
    - The days the insured must stay alive after the diagnosis ("לא נפטר במשך 14 יום") are the survival period (תקופת הישרדות),
      never "אכשרה" (#6 Clal 2909 d10 "תנאי זכאות" showed "אכשרה: 14 ימים", its qualifying period is 90 days) or "המתנה" (#7 Clal
      2670 "המתנה לאחר גילוי: 14 ימים"). A day figure labeled אכשרה / המתנה that is the appendix's survival figure and none of its
      qualifying / waiting figures gets the survival label in answers, short points, figure chips and pair sides. Code:
      `validation.survival_only_days`, `fix_survival_label`, `fix_survival_nums`; export (`d._surv`, `_guard_side`). QA check 26 (also
      survival figures read from the PDF: "לא נפטר ... N יום", "הישרדות").
    - "לא ניתן להשוות – חסר במסמך (גילוי נאות / תמצית)" only in a partial document's own column: the fallback rows "חריגים מהותיים" /
      "הבדלים מהותיים" are per column when some (not all) columns are partial; the selected full policy shows its own exclusions list
      (page `perCol`, `CANT`). QA check 27.
    - A pair summary ("הסיכום המלא", `o.r` / `o.rs`) never says a schedule-deductible appendix "has" a deductible ("בביטוח ישיר קיימת
      השתתפות עצמית", "ובביטוח ישיר יש", "דורש השתתפות עצמית", "בשני הנספחים קיימת"): a claim belongs to the company named nearest
      before it; the other company's own deductible stays. Code: export `sched_summary_fix`, `DED_CLAIM`, `co_name`; QA check 25.
    - #6 d10 disease list (p.2): "ניוון שרירים מסוג ALS" (not the garbled "מסוג כרום": the PDF prints "כרום המוח" for קרום), "יתר לחץ
      דם ריאתי ראשוני", "כוויות קשות", group 1 "לב-ריאות" – `scripts/build_grounding_fixes.py`.

22. **The pair-card layer is fixed once, by construction, for every card (client, 2026-12-29).** Extraction and profiles hold against
    the PDFs; errors left in the cards came from how two appendices are lined up and how rows are generated. `scripts/qa_paircards.py`
    renders the 411 views (48 overviews + 363 pair cards) and checks every cell; it must report 0 failures before any deploy:
    - A1: "לא מפורט בנספח" / "חסר במסמך" / "כפוף לתנאים הכלליים" only when the column's appendix holds none of the line's topics, in its
      own profile (short points, answer sentences) or its PDF. A topic taxonomy (`core/matching/topics.py` `TOPICS`, shared with the page
      as `DATA.topics`) names each line's topics; when the appendix holds them, the cell shows its own wording: "בנספח: «...»" (an
      exclusion clause under a cover row: "בנספח – בחריגים"), its page, or "בנספח – ראה עמוד" when the PDF clause reads garbled or in visual order
      (`topics.garbled`, `_VISUAL`: d42 "AIDS .ה ... )כולל(", d32 "סעיפי ם") – never "נזכר", which needs the words themselves. Export `topic_clause` → `d.fc` (list lines), `topic_table` → `d.tc` (question rows,
      fallbacks, a column with no list on the row); page `stOf` "clause", `topicHold`, `holdSpan`, `split` in `alignedList`.
      #11 d15 §3 consultations, #28 d32 melanoma / breast CIS / paid in addition / in force, #31 d35, #33 d37, Ayalon d7, Clal d11.
    - A2: "אכשרה (מקרה ראשון)" is the first waiting period (#38 Phoenix 5630 d42: 90 days §5.1, never the 60 months of §5.2).
      `core/matching/paircard_layer.py` `first_waiting`, `fix_first_waiting_text`, `fix_first_waiting_nums`.
    - A3: never green on a reduction ("מגיל 70 מסכום הביטוח המופחת", d42 §4.1.2). Page `reductionIn` in `noGreenOnSame`.
    - A4: items on one line share a topic or topic family (`FAMILIES`: war = hostile acts; early cancer / CIS = local breast / cervix
      cancer; skin cancers are no family). Page `topicDisjoint` in `itemSim` and in `alignedList` (an item never joins a line through an
      item of another topic). Menorah prostate surgery is never opposite Phoenix "מקרה ביטוח ראשון".
    - A5: no claim the column's PDF does not make ("המבטח רשאי לשנות תנאים / דמי ביטוח", "ללא חיתום") in answers, short points, pair
      sides, points or summaries (#28 d32 renewal §1.7). `paircard_layer.CLAIMS`, `drop_unsupported` (a text with no claim stays as it is:
      a one-word point is never dropped), export `apply_paircard_layer`, summary claims by the company named nearest before them.
    - A6: a cited page holds the cell's clause numbers, its ₪ figures (digits next to ₪ / ש"ח, `num_on`) and a piece of each group the
      cell may show alone (short points, figure chips, answer sentences, the opening statement): `citation_pages`, `piece_pages`
      (#28 d32 renewal p.2, "תקרות" 10,000 ₪ p.3 §2.5.3.1; Clal 1394 term p.2).
    - The named cases are listed apart by `known_cases` (a regression shows by name). Unit tests: `tests/core/test_paircard_layer.py`.

Rules 6–8 and the extension of rule 1 are in the "כללי פסיקה (לקוח, 25.12.2026, #4 / #17)" block of both prompts; rules
9–11 in the "כללי פסיקה (לקוח, 26.12.2026, #21)" block; rules 12–14 in the "כללי פסיקה (לקוח, 27.12.2026, #47)" block.
Manual DB fixes keep extra cited pages in `raw_response.pages`; the page shows them as additional page links.

## Core-row tables (DATA.core)

The 9 rules for the hand-written core rows and matrices (client, CROSS_FIX_PROMPT.md 2026-12-30) are in `docs/core_rules.md`:
one fix checked across all docs, full text only (summary-only = `d.partial`), every cell from its own PDF with clause + page,
uniform policy only when stated, track-transfer direction, age limits, the "הצמדה ומדד בסיס" row with `core.idx` / `ils`,
summary-only notices, new b values only through `docs/core_b_approved.json`. `scripts/validate_core.py` enforces the
structural part and runs at the end of every `scripts/cancer_core.py` apply (a failure stops the build). Tests:
`tests/scripts/test_validate_core.py`, `node tests/js/core_cmp.test.mjs`.
General Terms (client, GT_PROMPT.md 2026-12-30, rules 10–15 of `docs/core_rules.md`): `docs/gt_2026-12-30.json` → `DATA.gt`
(12 files served at `polydata-review/pdf/gt/<id>.pdf`, which appendix each applies to, `note` / `missing`); a cell's `g` lists the
topics whose quotes the page shows under "מתוך התנאים הכלליים" (`gtBlock`, `gtHead`). `p` stays the appendix's own text only.

## Before deploying the review page (and before every new batch)

All must pass:
- `$PY scripts/qa_all_48.py` → `ALL 48 PASS` (0 failures and 0 JS errors on all 48 appendices, 27 checks; about 5 minutes). It is
  the systemic gate of rules 15–21. Also `node --check` on the page's script (extract the `<script>` blocks). Run it after every data or page change, before any deploy and before starting a new batch. `--all`
  prints every failure, `--only 3,7` runs some checks, and `--from-dump` re-checks a saved render. After a page data change,
  re-run `$PY scripts/export_review_data.py frontend/public/review.html --ft-only ../../polydata-review/pdf` (about 22 minutes, no
  DB, no OpenAI cost).
- `$PY scripts/check_review_regressions.py frontend/public/review.html --pdf-dir ../../polydata-review/pdf` → `ALL PASS`.
  Check 15 covers guardrails 1–5 plus the #7 Clal 2670 and #40 Phoenix 9629 items; check 16 covers 6–8, the `gtr`
  extension and the #4 Ayalon 1346 / #17 Hachshara 532 items; check 17 covers 9–11 (the PDF "סוג הביטוח" field against the
  tag, no green beside a layer line, no "בשניהם משלים" across tiers, no "₪ להתייעצות בשנה") and the #21 Harel 462 items;
  check 14 has the bariatric, security-body, self-harm, recurrent-cancer, after-end and lupus subjects; check 18 covers
  12–14 (no cited TOC page in the PDFs, no green on a restriction, a shared none or the cancellation option) and the #47
  AIG Extra Care items (48 diseases, citations p.10 / p.18, 180-day events rule, the per-company views). `ALL_FAILS=1` prints every failure.
- `$PY scripts/qa_paircards.py` → `PAIR CARDS PASS` (A1–A6 and the named cases at 0 on all 411 views; about 10 minutes, `--from-dump`
  re-checks a saved render of `qa_all_48.py --dump` / its own `--dump`). The pair-card gate of rule 22.
- `$PY scripts/check_pair_consistency.py frontend/public/review.html` → `{} pairs: 0`.
- `$PY scripts/validate_core.py` → `validate_core: OK` and `node tests/js/core_cmp.test.mjs` (docs/core_rules.md).
- `node scripts/validate_display.mjs` → `DISPLAY VALIDATION OK` (client, DISPLAY_PROMPT.md 2026-12-31: every core cell's short value `s`
  equals `short_final.json` byte for byte, no other data change against the previous build, and the comparison-first view checked in
  headless Chrome at 412px / 1440px; rules 16–18 of `docs/core_rules.md`).
- `node scripts/validate_profile.mjs` → `PROFILE VALIDATION OK` (client, PROFILE_PROMPT.md 2026-12-31: `DATA.profile` equals
  `profile_data.json` byte for byte (625 cells), the rest of DATA unchanged against the previous build, the "תנאי הפוליסה" rows checked
  in headless Chrome at 412px / 1440px; rules 19–21 of `docs/core_rules.md`).
- `node scripts/validate_top.mjs` → `TOP VALIDATION OK` (client, TOP_PROMPT.md / TOP2_PROMPT.md 2026-12-31: DATA byte for byte the reference
  `docs/data_reference_2026-12-31.json`, the build of `9bfc6b1` (live before TOP2_PROMPT.md) and the live build; `docs/CATEGORIES.md`; the head of the comparison checked on every doc at
  412px / 1440px; rules 22–26 of `docs/core_rules.md`).
- `node scripts/validate_top3.mjs` → `TOP3 VALIDATION OK` (client, TOP3_PROMPT.md 2026-12-31: DATA sha256 `6d7d757e…`, `GREEN_TOP` equals
  `data/green_top.json`, all 78 docs at 412px / 1440px: 0 JS errors, 275 green cells = `entries`, 0 green `nf`, a clean top, the reason on tap,
  2-company subsets green per `pairs`). No deploy before the client's external review gate approves.
- `$PY -m pytest -q`.

## 4. תצוגה (client, TOP2_PROMPT.md 2026-12-31)

1. **ראש ההשוואה**: מיד בפתיחה, מתחת לכותרת הקומפקטית, מופיעה `טבלת סיכום: הנספח שבחרת מול כל החברות` ובה `פרמטרים מרכזיים` בלבד. הרשימה, לפי `docs/CATEGORIES.md`, פותחת בסוג התגמול ובכל הסכומים העיקריים (סכומי ביטוח, תקרות, סכומים ליום, השתתפות עצמית כשרלוונטי), ואחריהם תקופות וחריגים. הנספח הנבחר בעמודה הראשונה, ושאר החברות לצידו. מוצגים ערכים קצרים ומספרים, בלי ציטוטים.
2. **כל השאר תחת כפתור אחד, `הצג את כל ההשוואה`**, סגור כברירת מחדל: `הבדלים נוספים בין הנספחים (N)` (עם `זהה בכל הנספחים: N פרמטרים`), טבלת הליבה המלאה, `תנאי הפוליסה`, המטריצות וההשוואה הזוגית. אין שני מקטעים מקופלים נפרדים.
3. **הכל השוואתי**: כל טבלה, כולל המטריצות ושורות הפרופיל, מציגה את כל החברות זו לצד זו באותן עמודות. הקישור `לפרופיל המלא ולסעיפי הנספח` בתצוגת ההשוואה פותח את `הצג את כל ההשוואה` בשורות `תנאי הפוליסה`, ולא עמוד של נספח בודד. עמוד הנספח הבודד נגיש מרשימת הנספחים בקישור `פרופיל הנספח (נספח בודד)`.

### TOP3 (client, TOP3_PROMPT.md 2026-12-31)

1. **ירוק בשורות המרכזיות (TOP3) הוא data-driven בלבד**: מקור האמת היחיד הוא `data/green_top.json` המבוקר. אין לחשב או לנחש ירוק בקוד JS.
2. **הוספת נספח חדש / קטגוריה חדשה**: Claude Code מציע רשומות מועמדות ל-`data/green_top.json` (עם סיבה בעברית ≤ 60 תווים וציטוטים תומכים, ללא ירוק על שווה / לא בר-השוואה / `nf` / תלוי-תנאי / הפרשי מדד ב-₪) ומעביר את ההצעה + הבילד ל-**external review gate** לפני פריסה.
3. **ביקורת נתונים כוללת תמיד גם נספחי ייחוס (`d.ref`)**: בכל ביקורת נתונים עתידית יש לבדוק את כל 78 הנספחים כולל `d.ref` (אין לדלג על נספחי ייחוס).
4. **ניקיון האזור העליון**: כרטיס הנספח מציג רק שם, חברה, קטגוריה ו`שנה חברות להשוואה`; אין להוסיף קישורים או מתרחבים מעל `הצג את כל ההשוואה`.

הערה: כלל 4 מחליף את המשפט על הקישור `לפרופיל המלא ולסעיפי הנספח` בסעיף 3 שלמעלה — הקישור הוסר מהאזור העליון; `תנאי הפוליסה` וקישורי התנאים הכלליים נגישים בתוך `הצג את כל ההשוואה` ובלחיצה על כל תא. בעמודת `נבחר` התא ירוק רק כשב-`GREEN_TOP.pairs` הוא עדיף (`w: "a"`) מול **כל** מקביל שאינו `nf` המוצג מולו (עיקרון 1 של TOP3 §5). השער: `node scripts/validate_top3.mjs` → `TOP3 VALIDATION OK`; הנתונים: `data/green_top.json`, `data/data_changes_ref.json`, `docs/core_fix_ref_2026-12-31.json`.

### תת-מסלולים (client, FIX_MORTGAGE_PROMPT.md 2026-12-31)

- **התאמה לפי תת-מסלול (Subtype Matching)**: מוצרי אוכלוסייה/חקיקה ייחודית (כגון ביטוח חיים למשכנתא לאדם עם מוגבלות מקצרת חיים) מושווים **רק** למוצרים מאותו תת-מסלול, ולעולם לא למוצר רגיל בהשוואת ברירת המחדל.
- **חובת תיוג תת-מסלול ב-UI**: כל נספח השייך לתת-מסלול ייעודי חייב להציג תגית תת-מסלול (`.sub-pill`) גם בכרטיס הנספח וגם בכל כותרת עמודה בטבלה, וכן שורת הסבר קבועה (`.subtype-note`) מעל הטבלה — כך שגם בקטיעת כותרת בטלפון הסוכן יראה מיד שמדובר במקביל אמיתי מאותו תת-מסלול.
- **מוצר ייחודי ללא מקביל / תתי-מסלול שונים**: אם לנספח יש ≤2 מקבילים או שההשוואה מציגה תתי-מסלול שונים, יש להציג התראה ברורה (`מוצר ייחודי / תת-מסלול שונה`) ואסור לסמן ירוק על פערים הנובעים מסוג מוצר שונה.

Code: `SUBTYPES` / `subtypeOf` / `subPill` in `frontend/public/review.html` (hand-tagged doc list per category, label, note); gate `node scripts/validate_top3.mjs` [3].
The mortgage head list is 11 rows (`docs/CATEGORIES.md`). DATA fixes: `docs/core_fix_mortgage_2026-12-31.json` (from `data/data_changes_mortgage.json`).

### בדיקות קבלה חובה לנספח חדש / שינוי נתונים (client, FIX_CROSS_PROMPT.md 2026-12-31)

1. **תת-מסלול (Subtype)**: כל נספח חדש בעל מאפיין מבחין שעלול להיחתך ב-412px (שקל ראשון / משלים שב"ן / השתתפות עצמית / אוכלוסייה ייעודית / פיצוי מול שיפוי / ללא טיפולים מיוחדים) חייב להיות משויך ב-`SUBTYPES` עם `.sub-pill`, ואם הוא מושווה מול מסלולים אחרים — גם עם `.subtype-note`.
2. **אימות `s` מול `p[0]` ו-PDF**: אסור שתקציר `s` ישמיט תנאי מהותי או כיסוי שמופיע ב-`p[0]` (כגון עמלת פירעון מוקדם, השתתפות עצמית, ניכוי או תקרה), ואסור ש-`s` יטען עובדה שאינה מופיעה ב-PDF (כגון "ללא ערכי פדיון" או מספר תיקון חוק).
3. **שורות מרכזיות וירוקים**: כל שורה שנוספת ל-`TOP_ROWS` חייבת לעבור בדיקת `GREEN_RULES.md` (0 ירוק על `nf`, 0 ירוק בטרייד-אוף, נימוק עד 60 תווים).

Code: `SUBTYPES` in `frontend/public/review.html` now holds 11 entries (mortgage sub-route + surgery tiers / special routes + d22 + d2 / d30 / d43); `.subtype-note` only when the entry has a `note`. Only the mortgage sub-route limits the parallels; the others are tags. Head rows: cancer 13, CI 11, surgeries 14, transplants 10, mortgage 11 (`docs/CATEGORIES.md`). DATA fixes: `docs/core_fix_cross_2026-12-31.json` (from `data/data_changes_x.json`, DATA sha256 ff5ab23c…); green `data/green_top.json` sha256 0d0e090c… (326; cancer c9: no green between d11 and d17 / d27 / d32 — age-end vs age-reduction trade-off). Gate `node scripts/validate_top3.mjs`. `GREEN_RULES.md` (rule 3) is not a file in this repo: the green rules are `docs/CATEGORIES.md` "ירוק בראש ההשוואה (TOP3)" and CLAUDE.md section 4.

### נוסחי תצוגה (client, FIX_LABELS_PROMPT.md 2027-01-01)

- כאשר לחברה אין נספח מקביל (`dropped`), מציגים תגית ניטרלית **אין מקביל · מוצג הקרוב ביותר**, עם הסבר בריחוף ובנגיעה: **לחברה זו אין נספח מקביל; מוצג הנספח הקרוב ביותר לצורך התמצאות**. אין להציג לסוכן את המילה "נדחה" ואין להשתמש באדום עבור מצב זה.
- כאשר נספח אינו מתייחס לנושא (nf), מציגים **הנספח לא מתייחס** באפור ולעולם לא בירוק. ערכי nf נשארים שמורים ב-`DATA` בנוסח המקורי `לא נמצא בנספח`; ההחלפה היא בזמן רינדור בלבד ואינה משנה את סיווג ההבדלים.
- עובדות חסרות אינן מעידות שהכיסוי קיים או אינו קיים.

Code: `frontend/public/review.html` — the chip `.chip.no-parallel` (in `coreHeadCompact` `.ch-co`, `overview`, the QA text of `resultCard`; the popup `#no-parallel-pop`), the `dropped` status kept as is; the `<script id="labels-display-js">` at the end of the page (its CSS: `<style id="labels-display-css">`) swaps "לא נמצא בנספח" for "הנספח לא מתייחס" in the DOM after `showCompare` and through a `MutationObserver` (text, `title`, `aria-label`, the legend line), and adds the new label to `NF_LABELS`. `CORE_NF_S`, `MX_NF`, `NF_LABELS` and `notFoundLabel` keep the original wording for the logic. A page check that reads a cell's text must accept both labels.

### תצוגת לקוח כברירת מחדל (client, FIX_CLIENT_VIEW_PROMPT 2027-01-01)

ברירת המחדל באתר היא תצוגת לקוח (body.mode-client), והמתג בין מצב בדיקה לתצוגת לקוח מוסתר. מצב QA זמין רק דרך &qa=1, וגם אז נדרש מפתח הגישה הקיים (?k=). עם qa=1 האתר נפתח ב-QA ומציג את המתג; הבחירה אינה נשמרת בין פתיחות של קישורים רגילים.

בתצוגת לקוח אין להציג תגיות וסטטוסים של QA ("ממתין לבדיקה", "נמצא מקביל", "מסמך חלקי"), כרטיסי שופט והתאמה, סימונים והערות בודקים, או את המקטע "השוואה זוגית וסימוני QA לפי חברה". כותרת הרשימה היא "השוואת נספחים · N נספחים · X חברות × Y קטגוריות", וכל המספרים מחושבים מהרשימה בפועל. התגית "אין מקביל · מוצג הקרוב ביותר", מקורות הפוליסה ואזהרות על מידע חסר נשארים גלויים.

Code: `frontend/public/review.html` — `<script id="client-view-init">` (html `.qa-enabled` / `.client-display`) and `<style id="client-view-css">` in the head, `QA_ENABLED` / `MODE` / `isQA` (no `?mode=`, no `review_mode` in localStorage), `.client-only` / `.qa-only` texts. Page checks that need the QA view open the page with `&qa=1`.

## Head of the comparison (client, TOP_PROMPT.md 2026-12-31; structure replaced by section 4, TOP2_PROMPT.md)

- The compare view of a core category is: compact head → "טבלת סיכום: הנספח שבחרת מול כל החברות" with "פרמטרים מרכזיים" only →
  one `details.all-compare` "הצג את כל ההשוואה" (closed; TOP2_PROMPT.md, section 4 above) holding the differences table, the full
  table with "תנאי הפוליסה", the links, the matrix and the pair cards. No data change of any kind for this view: not `DATA.core` / `profile` / `gt` / `outcomes` / `docs`
  (never the QA fields of `DATA.docs`, not even a quote or a page list), and never an `s` written, shortened or filled from `d.qa` or
  outcomes text.
- The mapping is one definition per category (the lists of `docs/CATEGORIES.md`): `TOP_ROWS` in `frontend/public/review.html` (`c<i>` core row, `p<i>` policy-terms row,
  `name` = the verified full row name, `l` = the label shown). `scripts/validate_top.mjs` holds an independent copy of the client's
  mapping and fails on any name that does not match; no row is guessed. A new category gets no entry without the product owner's
  approval.
- Differences: every other core / policy-terms row whose trimmed `s` differ between the columns shown (exact). Core rows with a green
  cell first, then other core rows, then policy-terms rows; last "זהה בכל הנספחים: N פרמטרים". Recomputed on every company change.
- "לפרופיל המלא" inside the compare view opens "הצג את כל ההשוואה" at "תנאי הפוליסה" (no hash change); `#profile-N` stays the single-appendix
  page, linked from the list as "פרופיל הנספח (נספח בודד)".
- A new appendix: add its client data, build, run `node scripts/validate_top.mjs --allow-new-docs --prev-ref <previous build>` (existing
  data must equal the previous build field by field) and the other gates.

The two "no other change" checks ([2] of `validate_display.mjs` / `validate_profile.mjs`) ignore only the answer fields listed in
`docs/data_changes_2026-12-31.json` (the 2026-12-31 gate fixes: the quote of the cited page, one extra page; `GATE_FIXES_2026_12_31` in
`scripts/client_fixes_2026_12_29.py`). A later data fix that these gates should allow is added there by exact path, never by a broader mask.

Short values `s` (client, FIX_SAMPLE_PROMPT.md 2026-12-31): every condition, proviso or approving party in the source quote must appear in
the short value, or the cell is marked partial; never copy a short value from another appendix without checking it against that
appendix's own PDF (its applicability clause too: "כל הוראות התנאים הכלליים חלות" vs "חריגי התנאים הכלליים לא יחולו"). An approved change
of `s` is listed by exact cell in `docs/core_s_changes_<date>.json` ([cat, doc, row, old, new, source]) and applied to `short_final.json` by
`scripts/apply_core_s_changes.py` (old values checked), then `scripts/cancer_core.py`; `validate_top.mjs` [1] and `validate_profile.mjs` [2]
allow exactly those cells. Rule 27 of `docs/core_rules.md`.
A patch that also removes `k` or sets `n` / `b` (client, FIX_ALL_PROMPT.md 2026-12-31) is `docs/core_fix_all_<date>.json` (`patch`: [{cat, id,
ci, s, k: null?, n?, b?}], applied by `apply_core_s_changes.py --patch`, which checks the start sha and stores each cell's `before` state). A
patch item that fails the build's citation check is not forced: it goes to `excluded` with the decision (d48 c3 kept nf, user 2026-12-31).
`scripts/core_changes.mjs` puts every approved cell back (newest file first, key order too) after checking it holds the approved new
state; `validate_top.mjs` [1] / [5], `validate_profile.mjs` [2] and `validate_display.mjs` [2] then compare byte for byte with the earlier
build, and the live build may be an earlier approved state.

Then push all three repos together: this repo (branch `review-page`), `polydata-review` (main) and the parent `POLY DATA` (main).
