"""Client fix list of 2026-12-29 (FIX 1-7), applied to the review page's DATA.

Every text here was copied from or checked against the appendix's own PDF page (pdf/dN.pdf in polydata-review). Nothing is generated:
no keyword or page-proximity matching. A cell that has no clause of the same appendix on the same topic reads "לא נמצא סעיף מקביל
בנספח" (page NOT_FOUND).

- APPROVED: the only cells that quote a clause where the line itself is not one of the appendix's own points (FIX 2). The page shows
  them through DATA.approved (`approvedFor` / `approvedSpan`): doc index, list kind (good / bad), a regex on the line's text, an
  optional row-label regex, the clause text, its clause number and pages.
- FIXES: edits of answers (d.qa), short points (d.qs), pair sides (outcomes[].diffs / sp) and summaries, by doc index.

Usage: python scripts/client_fixes_2026_12_29.py [page.html]   (also called at the end of export_review_data.py)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_DATA_LINE = re.compile(r"const DATA = (\{.*?\});\n", re.S)

# ---------------------------------------------------------------- FIX 2: approved cells (hand-checked against the PDF)
APPROVED = [
    # #11 Direct 92/01 (d15) §3 p.5: consultation before / after the surgery with the agreement surgeon - full cost.
    {"i": 15, "kind": "good", "rx": "התייעצ",
     "text": "עלות התייעצות טרום ניתוחית ועלות התייעצות לאחר ניתוח עם מנתח הסכם שיבצע את הניתוח – מלוא העלות בהתאם לסכום הקבוע "
             "בהסכם כדמי התייעצות", "cl": "סעיף 3", "pgs": [5]},
    # #28 Menorah 762 (d32) §1.1.1.2 p.1: thin melanoma is not an insured event.
    {"i": 32, "kind": "bad", "rx": "מלנומ",
     "text": "מלנומה ממאירה בעובי פחות מ-0.75 מ\"מ, עם פחות ממיטוזה אחת לממ\"ר וללא אולצרציות (התכייבויות) – אינה מקרה ביטוח",
     "cl": "סעיף 1.1.1.2", "pgs": [1]},
    # #28 d32 §1.3 p.1 + §2.2.1 p.2: Carcinoma in Situ of the breast is covered (20%), no surgery required.
    {"i": 32, "kind": "good", "rx": "(?:in\\s*situ|CIS|מקומי|מוקדם)[^;]{0,40}(?:שד|בשד)|(?:שד|בשד)[^;]{0,40}(?:in\\s*situ|CIS|מקומי)",
     "text": "Carcinoma in Situ בשד – 20% מסכום הביטוח (גילוי בתקופת הביטוח ולאחר האכשרה; אין דרישה לניתוח)",
     "cl": "סעיפים 1.3, 2.2.1", "pgs": [1, 2]},
    # #28 d32 §2.2.3 p.2: the early-cancer benefit is paid in addition to any future cancer benefit.
    {"i": 32, "kind": "good", "row": "סרטן מוקדם|הרחב", "rx": "בנוסף|מנוכה|ינוכה|יופחת|קיזוז|מקוזז|לא נוסף|מבלי לגרוע",
     "text": "סכום סרטן מוקדם (20% / 10%) ישולם באופן חד פעמי, בנוסף ומבלי לגרוע מהזכאות העתידית לתגמולי ביטוח בגין גילוי מחלת סרטן",
     "cl": "סעיף 2.2.3", "pgs": [2]},
    # #28 d32 introduction p.1: cover only while the plan is in force for the insured when the event occurs.
    {"i": 32, "row": "סייג|תנאי זכאות", "rx": "בתוקף",
     "text": "הכיסוי יחול רק בתנאי שתכנית ביטוח זו הינה בתוקף לגבי אותו מבוטח בעת קרות מקרה הביטוח", "cl": "מבוא", "pgs": [1]},
    # FIX 6c: #12 Direct transplants (d16) §2.3 p.1 - the special-treatment conditions exist (the rows Menorah d67 lists were "—").
    #   "skip": shown also on a condition / restriction row (no advantage, no lack).
    {"i": 16, "kind": "good", "row": "אירועים מכוסים", "skip": True, "rx": "טיפול חלופי",
     "text": "שירותי הרפואה בישראל אינם מספקים את הטיפול המיוחד ואין לו טיפול חלופי בישראל", "cl": "סעיף 2.3.1", "pgs": [1]},
    {"i": 16, "kind": "good", "row": "אירועים מכוסים", "skip": True, "rx": "המתנה",
     "text": "זמן ההמתנה המקובל בישראל, לטיפול מאותו סוג הוא ארוך, באופן שעלול לגרום להחמרה משמעותית המסכנת את חיי המבוטח",
     "cl": "סעיף 2.3.3", "pgs": [1]},
    {"i": 16, "kind": "good", "row": "אירועים מכוסים", "skip": True, "rx": "טיפול מיוחד[^;]*(?:שניים|תנאים)",
     "text": "טיפול רפואי מחוץ לישראל לרבות ניתוח שרופא מומחה בישראל בתחום הנוגע לעניין הוציא לגביו חוות דעת בכתב, כי מצבו "
             "הרפואי של המבוטח מחייב את ביצועו ומתקיימים בו שניים מהתנאים האלה לפחות", "cl": "סעיף 2.3", "pgs": [1]},
    # FIX 4 / 5: #14 Direct critical illness (d18) §11.4.4 p.15 excludes the dangerous sports #19 Hachshara lists (§6).
    {"i": 18, "kind": "bad", "rx": "ספורט|קרב מגע|פארקור|אופנוע (?:ים|שלג)",
     "text": "אגרוף, היאבקות וכל סוגי קרב מגע למיניהם, סקי שלג, דאייה, צניחה, סנפלינג, טיפוס מצוקים, צלילה, קניונינג, פארקור, "
             "מרוץ מכוניות, מרוץ אופנועים, אופנוע ים, אופנוע שלג, רחיפה, או גלישה אוירית", "cl": "סעיף 11.4.4", "pgs": [15]},
    # FIX 7: #10 Direct mortgage (d14) - the intentional-death row is the suicide clause §3.2.2 p.2 (not the §3.1 qualifying period).
    {"i": 14, "kind": "bad", "row": "^חריגים$", "rx": "מתכוון",
     "text": "החברה תהיה פטורה מתשלום תגמולי הביטוח לאחר תום תקופת האכשרה, אם מות המבוטח נגרם עקב התאבדותו, שאירעה בתוך 12 "
             "חודשים מיום קבלת בקשת המבוטח בחברה לחידוש הפוליסה לאחר שבוטלה", "cl": "סעיף 3.2.2", "pgs": [2]},
    # FIX 7: #22 Harel (d26) §1.3-1.4 p.17 - Carcinoma in Situ other than breast / prostate is not excluded: an additional payment.
    {"i": 26, "kind": "bad", "rx": "^(?!.*(?:שד|ערמונית)).*(?:in.?situ|CIS|סרטן מקומי)",
     "text": "תשלום נוסף בגובה 10% מסכום הביטוח בגין CARCINOMA IN SITU בצוואר הרחם מסוג CIN2, CIN3; נוכחות גידול מסוג קרצינומה "
             "המאובחן בשלב לא חודרני (carcinoma in situ) ובתנאי שבוצע ניתוח להסרתו – תשלום נוסף בגובה 10% מסכום הביטוח ועד "
             "50,000 ₪", "cl": "סעיפים 1.3–1.4", "pgs": [17]},
    # FIX 7: #28 Menorah 762 (d32) §1.2.3 p.1, §2.3.1 p.2 - the cover continues after a recurrence (another 100% for a further cancer).
    {"i": 32, "row": "סייג", "rx": "הישנות|תגמול נוסף|פיצוי נוסף",
     "text": "מקרה ביטוח נוסף – כל מקרה ביטוח של גילוי מחלת סרטן שארע למבוטח, לאחר קרות מקרה הביטוח הראשון ו/או קודם, במהלך "
             "תקופת הביטוח ולאחר תום תקופת אכשרה; בקרותו – תגמולי ביטוח בשיעור 100% מסכום הביטוח", "cl": "סעיפים 1.2.3, 2.3.1",
     "pgs": [1, 2]},
]

# ---------------------------------------------------------------- FIX 3-7: data edits
# op "qa": set an answer's text (and optionally its page, short points, figures, has).
# op "rep": replace a substring in every text of doc i (answers, short points, figure labels, its sides of every pair, summaries
#           that name it); "only" limits to answers / short points / pairs.
# op "side": set doc i's side of the pair with doc j on a diff whose topic matches "topic" (or an sp row "sp").
# op "drop_side_pts" / "drop_pts": remove short points matching rx.
FIXES: list[dict] = []

# ---- FIX 3: #15 Direct 62/03 (d19), with #48 AIG mortgage MAX (d4) and #25 Harel 481 (d29)
FIXES += [
    # 3a: the target population is derived on the page (targetOf no longer reads a negated "מוגבלות"); d4's disability cover is the
    #     optional extension (p.10), shown on the extensions rows.
    # 3b: d19 §3 p.2 - suicide excluded in the FIRST insurance year only (the "12 חודשים ממועד כריתת חוזה או חידוש" was AIG d4 p.3).
    {"op": "side", "i": 19, "j": 4, "sp": True, "topic": "חריג התאבדות", "text": "התאבדות המבוטח בשנת הביטוח הראשונה"},
    # 3e: d19 has no disability extension - its side of the d4 disability-extension row is NOT_FOUND, never "לא מוזכר" / "אין".
    {"op": "side", "i": 19, "j": 4, "topic": "^הרחבה לנכות", "text": "לא נמצא סעיף מקביל בנספח.", "pts": None},
    {"op": "side", "i": 19, "j": 4, "sp": True, "topic": "^הרחבה לנכות", "text": "לא נמצא סעיף מקביל בנספח"},
    # 3c: d19 §2 p.1 - the higher of the insured sum or the loan balance.
    {"op": "rep", "i": 19, "old": "הגבוה מיתרת ההלוואה בדף פרטי הביטוח או בספרי המלווה",
     "new": "הגבוה מבין סכום הביטוח (בדף פרטי הביטוח) לבין יתרת ההלוואה"},
    # 3d: the surplus over the loan balance is one line: d19 §4.4 p.2, d29 §7.3 p.9, d4 ch.2 §1ג p.5 (d4 had no such point).
    {"op": "qa", "i": 19, "q": "base.covered_scope", "pts": ["תשלום למוטב הבלתי חוזר לפירעון ההלוואה, עד יתרת ההלוואה",
                                                             "הסכום העודף מעל יתרת ההלוואה (עד סכום הביטוח) משולם למוטב"]},
    {"op": "qa", "i": 29, "q": "base.covered_scope", "pts": ["תשלום יתרת ההלוואה למוטב הבלתי חוזר",
                                                             "הסכום העודף מעל יתרת ההלוואה משולם למוטבים האחרים או ליורשים"]},
    {"op": "qa", "i": 4, "q": "base.covered_scope", "pg": 5,
     "text": "פירעון יתרת ההלוואה למלווה (המוטב הבלתי חוזר) במות המבוטח במהלך תקופת הביטוח; יתרת תגמולי הביטוח (סכום הביטוח שבמפרט "
             "בהפחתת יתרת ההלוואה), אם תהיה, משולמת למוטבים האחרים (פרק 2 סעיף 1ג, עמ' 5); הקדמת מחצית מהתגמולים באבחון מחלה סופנית "
             "(פרק 2 סעיף 2); בהרחבה אופציונלית שצוינה במפרט – גם בנכות מוחלטת ותמידית של 75% לפחות (עמ' 10).",
     "pts": ["פירעון יתרת הלוואה למלווה במות המבוטח", "הסכום העודף מעל יתרת ההלוואה משולם למוטבים האחרים",
             "הקדמת מחצית תגמולים במחלה סופנית", "הרחבה אופציונלית: נכות מוחלטת ותמידית"]},
    # 3f: beneficiary-caused death is its own row: d19 has no such clause (§3 p.2 defines the event: death from any cause).
    {"op": "side", "i": 19, "j": 71, "topic": "מוטב", "text": "לא נמצא סעיף מקביל בנספח.", "pts": None},
    {"op": "side", "i": 71, "j": 19, "topic": "מוטב", "text": "יש חריג: מקרה ביטוח שנגרם במתכוון על ידי מוטב."},
    {"op": "side", "i": 19, "j": 29, "topic": "^חריגים$", "text": "לא נמצא סעיף מקביל בנספח.", "pts": None,
     "topic_new": "חריג: מקרה ביטוח שנגרם במתכוון על ידי מוטב"},
    {"op": "side", "i": 29, "j": 19, "topic": "מקרה ביטוח שנגרם במתכוון על ידי מוטב|^חריגים$",
     "text": "יש חריג: מקרה ביטוח שנגרם במתכוון על ידי מוטב."},
    # 3g: vs #48 - d4 figures and wording
    {"op": "qa", "i": 4, "q": "base.accident_war_military_exclusions", "nums": None},
    {"op": "qa", "i": 4, "q": "base.congenital_preexisting_exclusions", "nums": None,
     "text": "רק בהרחבת הנכות האופציונלית, הגדרת \"מחלה\" קובעת שהכיסוי לא יחול ביחס למצב רפואי קודם, משך החריג אינו מפורט בנספח "
             "(עמ' 10). חריג מצב רפואי קודם / מחלה מלידה: כפוף לתנאים הכלליים (לא מפורט בנספח)."},
    {"op": "qa", "i": 4, "q": "base.insurance_amount_details",
     "text": "סכום הביטוח נקוב במפרט, לכל כיסוי. התגמול בפועל הוא הגבוה מבין סכום זה לבין יתרת ההלוואה בספרי המלווה (כולל פיגורים "
             "עד 12 חודשים ועמלת פירעון מוקדם), ולכן סכום המפרט הוא רצפה ולא תקרה. \"עוד בחיים\": באבחון מחלה סופנית משולמת למוטב "
             "הבלתי חוזר מחצית (50%) מיתרת ההלוואה, ויתרת תגמולי הביטוח (50%) משולמת לאחר מות המבוטח (פרק 2 סעיף 2, עמ' 5).",
     "nums": [{"l": "פיגורים", "v": 12, "u": "חודשים"}, {"l": "הקדמה באבחון מחלה סופנית", "v": 50, "u": "%"}],
     "pts": ["סכום הביטוח נקוב במפרט", "תגמול הגבוה מיתרת הלוואה או סכום במפרט", "סכום במפרט הוא רצפה",
             "מחלה סופנית: מחצית (50%) מראש, היתרה (50%) לאחר המוות"]},
    {"op": "qa", "i": 4, "q": "base.cap_exists",
     "text": "אין תקרה קבועה. התגמול הוא הגבוה מבין יתרת ההלוואה בספרי המלווה (כולל הפרשי ריבית והצמדה, עמלת פירעון מוקדם ופיגורים "
             "עד 12 חודשים) לבין הסכום הנקוב במפרט, ביחס להלוואה שבוטחה בפוליסה. לכן הסכום שבמפרט הוא רצפה, לא תקרה. כשמבוטחים כמה "
             "אנשים, תגמולי הביטוח הכוללים לכל המבוטחים יחדיו לא יעלו על התגמולים הנקובים במפרט לאדם יחיד (עמ' 3); אירע מקרה הביטוח "
             "לשני המבוטחים עקב אותו אירוע – תגמולי הביטוח הכוללים שווים למכפלת תגמולי הביטוח הנקובים במפרט בגין מבוטח יחיד "
             "(פרק 2 סעיף 1ד, עמ' 5).",
     "nums": [{"l": "פיגורים", "v": 12, "u": "חודשים"}],
     "pts": ["אין תקרה קבועה", "תגמול הגבוה מיתרת הלוואה או סכום במפרט", "סכום במפרט הוא רצפה",
             "תגמולים לכל המבוטחים יחד לא יעלו על תגמול למבוטח יחיד",
             "שני המבוטחים באותו אירוע: מכפלת תגמולי הביטוח הנקובים במפרט בגין מבוטח יחיד (פרק 2 סעיף 1ד)"]},
    {"op": "qa", "i": 4, "q": "base.material_terms_not_in_schema", "pg": 5,
     "text": "הכיסוי חל על מקרה ביטוח שארע בכל מקום בעולם (עמ' 3). אירע מקרה הביטוח לשני המבוטחים עקב אותו אירוע – תגמולי הביטוח "
             "הכוללים שווים למכפלת תגמולי הביטוח הנקובים במפרט בגין מבוטח יחיד (פרק 2 סעיף 1ד, עמ' 5).",
     "pts": ["כיסוי בכל העולם", "שני המבוטחים באותו אירוע: מכפלת תגמולי הביטוח הנקובים במפרט בגין מבוטח יחיד"]},
    # 3h: d19 §11 p.3 limitation; §7.1 p.2 termination: 15 days after the demand + a further 30 days after the notice.
    {"op": "qa", "i": 19, "q": "base.material_terms_not_in_schema", "pg": 3,
     "quote": "11. תקופת התיישנות\nתקופת ההתיישנות של תביעה לתגמולי ביטוח היא חמש שנים ממועד קרות מקרה הביטוח.",
     "text": "תקופת ההתיישנות של תביעה לתגמולי ביטוח היא חמש שנים ממועד קרות מקרה הביטוח (סעיף 11).",
     "pts": ["התיישנות: 5 שנים ממועד קרות מקרה הביטוח"], "nums": [{"l": "התיישנות", "v": 5, "u": "שנים"}]},
    {"op": "qa", "i": 19, "q": "base.termination_conditions", "pg": 2,
     "text": "לא שולמו דמי הביטוח במועדם ולא שולמו גם תוך 15 ימים לאחר שהחברה דרשה לשלמם – רשאית החברה להודיע למבוטח ולמוטב הבלתי "
             "חוזר כי הפוליסה תתבטל כעבור 30 ימים נוספים אם הפיגור לא יסולק (סעיף 7.1); בעל הפוליסה רשאי לבטל את הפוליסה בכל עת בהודעה "
             "בכתב (סעיף 7.2); לאחר הודעת ביטול רשאי המוטב הבלתי חוזר לאמץ את הפוליסה בהודעה בכתב בתוך 30 ימים (סעיף 7.3).",
     "nums": [{"l": "תשלום לאחר דרישת החברה", "v": 15, "u": "ימים"}, {"l": "ביטול – ימים נוספים לאחר ההודעה", "v": 30, "u": "ימים"},
              {"l": "אימוץ הפוליסה על ידי המוטב הבלתי חוזר", "v": 30, "u": "ימים"}],
     "pts": ["אי תשלום: 15 ימים מדרישת החברה, והביטול כעבור 30 ימים נוספים", "בעל הפוליסה רשאי לבטל בכל עת בהודעה בכתב",
             "המוטב הבלתי חוזר רשאי לאמץ את הפוליסה בתוך 30 ימים"]},
    # 3i: d4 citations - 15 / 21 days ch.5 §4 p.7; non-disclosure 3 years p.7; never the table of contents (p.2).
    {"op": "qa", "i": 4, "q": "base.termination_conditions", "pg": 7},
    {"op": "qa", "i": 4, "q": "base.limitations", "pg": 7},
    {"op": "qa", "i": 4, "q": "base.benefit_type", "pg": 5},
    # 3j: vs #25 - Harel 481 is a life policy: no "אין הגבלה למספר מקרי ביטוח בשנה"; §1.1.22 p.4 sum insured = the higher of the loan
    #     balance per the schedule and the updated loan balance (no fixed sum).
    {"op": "drop_pts", "i": 29, "q": "base.events_limit", "rx": "אין הגבלה למספר מקרי ביטוח בשנה"},
    {"op": "qa", "i": 29, "q": "mortgage.payout_basis", "pg": 4,
     "text": "סכום הביטוח הוא הגבוה מבין יתרת ההלוואה על פי המפורט בדף פרטי הביטוח לבין יתרת ההלוואה המעודכנת (סעיף 1.1.22), כולל "
             "עמלת פירעון מוקדם, סכומים בגין פיגור בהחזר ההלוואות לתקופה של עד 12 חודשים וריבית פיגורים של עד 12 חודשים.",
     "pts": ["סכום הביטוח: הגבוה מבין יתרת ההלוואה לפי דף פרטי הביטוח לבין יתרת ההלוואה המעודכנת", "כולל עמלת פירעון מוקדם",
             "כולל סכומים בגין פיגור עד 12 חודשים", "כולל ריבית פיגורים עד 12 חודשים"]},
]

# ---- FIX 4: #19 Hachshara 178 critical illness (d23); clauses from pdf/d23.pdf
_D23_PARTIAL = "פיצוי חד פעמי 20% מסכום הביטוח ועד 50,000 ₪"
FIXES += [
    # 4a: ch.B §1.2 p.2 - a second event from ANOTHER disease group (not the same disease, no causal link); §1.4 p.2-3 - a second
    #     cancer: the full sum once more after 60 months; §1.3 - after primary amyloidosis only a second event of cancer.
    {"op": "qa", "i": 23, "q": "critical_illness.second_event_conditions", "pg": 2, "pgs": [3],
     "text": "מקרה ביטוח שני מזכה בתגמולי ביטוח לאחר תקופת האכשרה למקרה שני (180 ימים), ובלבד שאינו נמנה עם אותה קבוצת מחלות "
             "שעמה נמנה מקרה הביטוח הראשון, אינו אותה מחלה ואין קשר סיבתי בינו לבין המקרה הקודם (פרק ב' סעיף 1.2). סרטן שני – "
             "המבוטח זכאי לקבל פעם נוספת את סכום הביטוח בגין מחלת הסרטן, בתנאי שהתקיימו במצטבר: חלפו 60 חודשים מהמועד האחרון בו "
             "נעלמו סימני הסרטן הראשון; חוות דעת מתועדת של רופא מומחה על כך; חלפו 60 חודשים מהטיפול הרפואי האחרון (למעט טיפול "
             "מונע); בדיקות הדמיה תקינות במהלך 60 החודשים ובתומם (סעיף 1.4). לאחר עמילואידוזיס ראשונית – תביעה נוספת רק בגין סרטן "
             "(סעיף 1.3). שולמו תגמולים בגין מקרה ביטוח שני – הפוליסה פוקעת (סעיף 1.5).",
     "pts": ["מקרה שני מקבוצת מחלות אחרת, לא אותה מחלה ובלי קשר סיבתי (סעיף 1.2)",
             "סרטן שני: מלוא סכום הביטוח פעם נוספת לאחר 60 חודשים ללא סימני מחלה, טיפול וממצא בהדמיה (סעיף 1.4)",
             "לאחר עמילואידוזיס ראשונית – רק סרטן (סעיף 1.3)", "הפוליסה פוקעת לאחר תשלום מקרה שני (סעיף 1.5)"],
     "nums": [{"l": "אכשרה למקרה שני", "v": 180, "u": "ימים"}, {"l": "סרטן שני לאחר", "v": 60, "u": "חודשים"}]},
    {"op": "drop_pts", "i": 23, "q": "critical_illness.repeat_compensation", "rx": "^פיצוי נוסף רק"},
    # the d10 pair said "לא מוזכר פיצוי כזה" for d23's second cancer
    {"op": "side", "i": 23, "j": 10, "topic": "^פיצוי בגין סרטן שני$",
     "text": "סרטן שני – מלוא סכום הביטוח פעם נוספת, בתנאי שחלפו 60 חודשים מהמועד האחרון בו נעלמו סימני הסרטן הראשון ומהטיפול "
             "האחרון, עם חוות דעת רופא מומחה ובדיקות הדמיה תקינות (פרק ב' סעיף 1.4)."},
    {"op": "side", "i": 23, "j": 10, "sp": True, "topic": "^פיצוי סרטן שני$", "text": "מלוא סכום הביטוח פעם נוספת לאחר 60 חודשים"},
    # 4b: ch.B §2.1 p.3 - paid only if at the diagnosis no first insured event has occurred (nothing about deduction / instead of).
    {"op": "qa", "i": 23, "q": "critical_illness.partial_offset", "pg": 3,
     "text": "הפיצוי החלקי (20% מסכום הביטוח ועד 50,000 ₪) משולם רק אם במועד הגילוי טרם אירע \"מקרה ביטוח ראשון\" (פרק ב' סעיף 2.1).",
     "pts": ["פיצוי חלקי משולם רק אם טרם אירע מקרה ביטוח ראשון (סעיף 2.1)"]},
    {"op": "drop_side_pts", "i": 23, "rx": "מנוכה"},
    {"op": "rep", "i": 23, "only": "pairs", "old": ", לא מנוכה מהפיצוי המלא", "new": "; רק אם טרם אירע מקרה ביטוח ראשון"},
    {"op": "rep", "i": 23, "only": "pairs", "old": "; לא מנוכה מהפיצוי המלא", "new": "; רק אם טרם אירע מקרה ביטוח ראשון"},
    # 4c: a benign brain tumor is a FULL insured event of group 3 (ch.C group 3 §7 p.7, table p.18), not the 20% partial benefit.
    {"op": "split_diff", "i": 23, "j": 26, "topic": "^מפרצת מוחית, גידול שפיר",
     "rows": [["גידול שפיר של המוח",
               "מקרה ביטוח מלא – קבוצה שלישית (פרק ג', קבוצה שלישית סעיף 7).",
               "גידול שפיר של המוח / יותרת המוח / קרומי המוח – מקרה ביטוח מלא (סעיף 1.3.3)."],
              ["גידול לא ממאיר של יותרת המח",
               f"{_D23_PARTIAL} (פרק ב' סעיף 2.1).",
               "גידול שפיר של המוח / יותרת המוח / קרומי המוח – מקרה ביטוח מלא (סעיף 1.3.3)."],
              ["מפרצת מוחית, הסרת גלגל העין",
               f"{_D23_PARTIAL} (פרק ב' סעיף 2.1).",
               "מקרי ביטוח מלאים – 100% מסכום הביטוח (סעיפים 1.4.19, 1.4.20)."]]},
    {"op": "split_diff", "i": 23, "j": 75, "topic": "^מפרצת מוחית, גידול שפיר",
     "rows": [["גידול שפיר של המוח",
               "מקרה ביטוח מלא – קבוצה שלישית (פרק ג', קבוצה שלישית סעיף 7).",
               "גידול שפיר במוח (1.34) – מקרה ביטוח מלא (100%)."],
              ["מפרצת מוחית",
               f"{_D23_PARTIAL} (פרק ב' סעיף 2.1).",
               "טיפול במפרצת (1.10) – מקרה ביטוח מלא (100%)."],
              ["הסרת גלגל העין",
               f"{_D23_PARTIAL} (פרק ב' סעיף 2.1).",
               "הסרת גלגל העין – לא מכוסה."]]},
    {"op": "line", "i": 23, "rx": "^גידול שפיר (של ה|במ|ב)(מוח|מח)$", "pg": 7},
    # 4d: ch.D §6 / §7 / §10 p.11
    {"op": "qa", "i": 23, "q": "base.exclusions", "pg": 11,
     "text": "החריגים (פרק ד'): טיסה בכלי טיס, פרט לטיסה כנוסע בכלי טיס אזרחי בעל תעודת כשירות להובלת נוסעים; השתתפות פעילה בפעולה "
             "מלחמתית, משטרתית, במהפכה, במרד, בפרעות, במהומות ובמעשה חבלה, ומקרה ביטוח במהלך שירות צבאי הנובע ישירות מפעילות בעלת "
             "אופי צבאי; השתתפות בפעילות פלילית; אלכוהוליזם, שימוש בסמים למעט סמים רפואיים לפי הוראת רופא; התאבדות או ניסיון לכך, "
             "פגיעה עצמית; פעילות מסוג אגרוף, היאבקות וכל סוגי קרב מגע למיניהם, סקי שלג, דאייה, צניחה, סנפלינג, טיפוס מצוקים, צלילה, "
             "קניונינג, פארקור, מרוץ מכוניות, מרוץ אופנועים, אופנוע ים, אופנוע שלג, רחיפה או גלישה אווירית (סעיף 6); ביקוע גרעיני, "
             "היתוך גרעיני, פגיעה בנשק לא קונבנציונלי (כגון אטומי, כימי, ביולוגי) או מטילים בליסטיים קונבנציונליים (סעיף 7); פעילות "
             "חבלה, מעשה איבה או טרור; מקרה ביטוח שארע לפני תחילת תקופת הביטוח, במהלך תקופת האכשרה או לאחר תום תקופת הביטוח; מקרה "
             "ביטוח מסוג סוכרת נעורים ו/או צהבת (הפטיטיס) שנתגלו לאחר גיל 18 (סעיף 10); מצב רפואי קודם שאובחן לפני ההצטרפות – החריג "
             "מוגבל לשנה אחת (פחות מגיל 65) או לחצי שנה (גיל 65 ומעלה), ואינו תקף אם המבוטח הודיע על מצבו והחברה לא סייגה אותו במפורש "
             "(סעיף 11).",
     "pts": ["טיסה פרט לטיסה אזרחית",
             "השתתפות פעילה בפעולה מלחמתית, משטרתית, מהפכה, מרד, פרעות, מהומות, חבלה, שירות צבאי עם פעילות צבאית",
             "השתתפות בפעילות פלילית", "אלכוהוליזם ושימוש בסמים למעט רפואיים", "התאבדות, ניסיון התאבדות, פגיעה עצמית",
             "ספורט מסוכן: אגרוף, היאבקות, כל סוגי קרב מגע, סקי שלג, דאייה, צניחה, סנפלינג, טיפוס מצוקים, צלילה, קניונינג, פארקור, "
             "מרוצי מכוניות ואופנועים, אופנוע ים, אופנוע שלג, רחיפה, גלישה אווירית",
             "ביקוע גרעיני, היתוך גרעיני, נשק לא קונבנציונלי או מטילים בליסטיים קונבנציונליים", "חבלה, איבה, טרור",
             "מקרה לפני תחילת הביטוח, בתקופת אכשרה או אחרי סיום הביטוח", "סוכרת נעורים או צהבת (הפטיטיס) שנתגלו לאחר גיל 18",
             "מצב רפואי קודם שאובחן לפני הצטרפות, אלא אם דווח והוסכם אחרת"]},
    {"op": "rep", "i": 23, "only": "qs", "old": "פגיעה בנשק גרעיני או לא קונבנציונלי",
     "new": "פגיעה בנשק גרעיני, לא קונבנציונלי או מטילים בליסטיים קונבנציונליים"},
    {"op": "rep", "i": 23, "only": "qs", "old": "פעילויות ספורט מסוכנות",
     "new": "ספורט מסוכן: קרב מגע, פארקור, אופנוע ים, אופנוע שלג ועוד (סעיף 6)"},
    # 4e: the qualifying ("waiting") field holds ch.A §13 p.2: 90 / 180 days, not the pre-existing-condition durations.
    {"op": "qa", "i": 23, "q": "critical_illness.pre_existing_waiting", "pg": 2, "pgs": [11],
     "text": "מקרה ביטוח שאירע בתקופת האכשרה אינו מכוסה (למעט מקרה ביטוח שארע עקב תאונה): 90 ימים מתחילת תקופת הביטוח למקרה "
             "ביטוח ראשון; 180 ימים מקרות מקרה הביטוח הראשון למקרה ביטוח שני; 90 ימים לכיסויים הנוספים (פרק א' סעיף 13).",
     "nums": [{"l": "אכשרה מקרה ראשון", "v": 90, "u": "ימים"}, {"l": "אכשרה מקרה שני", "v": 180, "u": "ימים"}],
     "pts": ["מקרה בתקופת האכשרה אינו מכוסה, למעט תאונה", "90 ימים למקרה ראשון", "180 ימים למקרה שני"]},
    {"op": "qa", "i": 23, "q": "base.qualifying_period_details", "pg": 2},
    # 4f: ch.B §2 p.3 additional coverages exist (vs Menorah d33 the pair said "אין").
    {"op": "side", "i": 23, "j": 33, "topic": "^כיסויים נוספים$",
     "text": f"כיסויים נוספים (פרק ב' סעיף 2): {_D23_PARTIAL} בגילוי סרטן שד / ערמונית / צוואר הרחם מקומי, מפרצת מוחית, מחלת "
             "קרוהן עם כריתת מעי, גידול לא ממאיר של יותרת המח או הסרת גלגל העין."},
    {"op": "side", "i": 23, "j": 33, "sp": True, "topic": "^כיסויים נוספים$", "text": f"{_D23_PARTIAL} (פרק ב' סעיף 2)"},
    # 4g / 4i: covered events the line lookup missed (other spellings in the other appendix), with the clause's page.
    {"op": "line", "i": 23, "rx": "^עמי?א?לואידוזיס", "pg": 9},
    {"op": "line", "i": 23, "rx": "^מצב וגטטיבי", "pg": 6},
    {"op": "line", "i": 23, "rx": "^נמק (של )?חוט השדרה", "pg": 6},
    {"op": "line", "i": 23, "rx": "^מחלת דוויק", "pg": 9},
    {"op": "line", "i": 23, "rx": "^דום לב עם (השתלה של |השתלת )?דפיברילטור$", "pg": 6},
    {"op": "line", "i": 23, "rx": "^ניתוח אבי העורקים בצנתור מכוסה במפרצת 5", "pg": 5},
    # 4h: the age reduction 5% a year from 65 (ch.A §10.3 p.1) is the appendix's own restriction: never "✓ אין סייג כזה"
    #     (the green on the reduction rows is blocked on the page, noGreenOnSame).
    {"op": "qa", "i": 23, "q": "base.limitations",
     "pts": ["אין כיסוי בתקופת אכשרה למעט תאונה", "הפחתת סכום הביטוח ב-5% מסכום הביטוח המקורי מדי שנה מגיל 65",
             "כיסוי מקרה שני רק אם לא מאותה קבוצה, לא אותה מחלה, אין קשר סיבתי", "השתלה רק לפי חוק השתלת איברים",
             "תשלום דמי ביטוח", "גילוי מלא וכנה", "דרישות מסמכים לתגמולים", "הודעה על מקרה ביטוח", "ויתור על סודיות רפואית",
             "אפשרות ביטול פוליסה", "אפשרות שינוי תנאים ודמי ביטוח בחידוש", "אפשרות לבדיקות רפואיות נוספות",
             "אין תגמולים במקרה מרמה או אי גילוי מלא"]},
    {"op": "line", "i": 23, "q": "base.limitations", "rx": "^תגמולים קטנים ב-50% בגיל 70 עד 75$", "st": "fp", "pg": 1},
    # 4j: 4 disease groups, 49 diseases (pp.17-18)
    {"op": "qa", "i": 23, "q": "base.covered_scope",
     "nums": [{"l": "מספר קבוצות מחלות", "v": 4, "u": ""}, {"l": "מספר מחלות", "v": 49, "u": ""}]},
    # 4k: ch.E §3.6 p.14 - no automatic renewal without explicit consent when the monthly premium rises by more than 10 ₪ or 20%.
    {"op": "qa", "i": 23, "q": "base.policy_term_renewal", "pg": 14,
     "text": "תקופת הביטוח היא 24 חודשים. אחת לשנתיים הפוליסה מתחדשת מאליה, ללא צורך בהסכמת המבוטח, באותם תנאים או בתנאים שונים, "
             "אלא אם המבוטח הגיע לגיל הביטוח המרבי (75) או מיצה את כל תגמולי הביטוח (סעיפים 3.1–3.5). הפוליסה לא תחודש מאליה ללא "
             "הסכמתו המפורשת של המבוטח אם דמי הביטוח החודשיים עולים ביותר מ-10 ש\"ח או ביותר מ-20%, לפי הגבוה מביניהם (סעיף 3.6).",
     "nums": [{"l": "תקופת ביטוח", "v": 24, "u": "חודשים"}, {"l": "סיום חידוש בגיל", "v": 75, "u": "גיל"},
              {"l": "עלייה בלי הסכמה עד", "v": 10, "u": "₪"}, {"l": "עלייה בלי הסכמה עד", "v": 20, "u": "%"}],
     "pts": ["חידוש אוטומטי כל 24 חודשים", "אין צורך בהסכמת המבוטח לחידוש, למעט עלייה של יותר מ-10 ש\"ח או 20% בדמי הביטוח",
             "חידוש באותם תנאים או בתנאים שונים", "הפוליסה מסתיימת במיצוי תגמולים"]},
    # 4l: citations - limb loss group 4 §9 p.9; ages: §14 p.2 (75), §10.3 p.1 (reduction), never the premium table p.19.
    {"op": "line", "i": 23, "rx": "^איבוד גפיים$", "pg": 9},
    {"op": "qa", "i": 23, "q": "base.age_limitations", "pg": 2, "pgs": [1]},
    #     the #14 Direct column in the #19 card: suicide §11.4.1 p.15, payment within 30 days §13 p.15.
    {"op": "line", "i": 18, "rx": "^התאבדות או ניסיון$", "st": "fm", "pg": 15},
    {"op": "qa", "i": 18, "q": "base.claim_requirements", "pgs": [15]},
    # 4m: the pre-existing exclusion is known (ch.D §11 p.11): the page no longer puts the row's "? לא ידוע" chip on it.
]

# ---- FIX 5: #14 Direct critical illness (d18) and #6 Clal 2909 (d10); clauses from pdf/d18.pdf, pdf/d10.pdf
FIXES += [
    # group 4 §3.4 p.8-10 (extensions), payment §7.1.1-7.1.2 p.12; eyeball removal §3.4.5 p.9 is covered.
    {"op": "qa", "i": 18, "q": "base.extensions_exist", "pg": 8, "pgs": [9, 12],
     "text": "קבוצה רביעית (סעיף 3.4): סרטן שד מקומי – Carcinoma In Situ (3.4.1); Carcinoma In Situ של הערמונית שבעקבותיו בוצע ניתוח "
             "נדרש רפואית (3.4.2); טיפול פולשני במפרצת מוחית (3.4.3); מחלת קרוהן שטופלה בכריתה מלאה של המעי (3.4.4); הוצאת גלגל העין "
             "(3.4.5); ממצא טרום סרטני (Carcinoma in Situ) באיברים נוספים כשנדרש ניתוח להסרת הגידול (3.4.6). פיצוי חלקי חד פעמי: "
             "20% מסכום הביטוח או 50,000 ₪, הנמוך מביניהם, בגין סעיפים 3.4.1–3.4.4 (סעיף 7.1.1); 10% מסכום הביטוח או 50,000 ₪, "
             "הנמוך מביניהם, בגין הוצאת גלגל העין וממצא טרום סרטני באיברים נוספים (סעיף 7.1.2).",
     "pts": ["סרטן שד מקומי (CIS)", "CIS של הערמונית עם ניתוח", "טיפול פולשני במפרצת מוחית", "מחלת קרוהן עם כריתה מלאה של המעי",
             "הוצאת גלגל העין", "ממצא טרום סרטני (CIS) באיברים נוספים עם ניתוח"]},
    {"op": "line", "i": 18, "rx": "^(הסרת|הוצאת) גלגל העין$", "pg": 9},
    # SCC: §3.3.1(3) p.5 - excluded unless it spread to other organs (the same carve-out as #19): no green for #19 over "✗ אין".
    {"op": "qa", "i": 18, "q": "base.exceptions_to_exceptions", "pg": 5, "has": True,
     "text": "מחלות עור מסוג Squamous Cell Carcinoma אינן מקרה ביטוח, אלא אם כן התפשטו לאיברים אחרים (סעיף 3.3.1(3)).",
     "quote": "■ מחלות עור מסוג Squamous Cell Carcinoma אלא אם כן התפשטו לאיברים אחרים.",
     "pts": ["SCC מוחרג אלא אם התפשט לאיברים אחרים"]},
    # §11.6 p.15 wording (the short point read "אין כיסוי אם לא דווח מצב קודם והחברה לא סייגה").
    {"op": "qa", "i": 18, "q": "critical_illness.pre_existing_waiting",
     "pts": ["החריג לא חל אם המבוטח הודיע לחברה על מצב בריאותו הקודם והחברה לא סייגה במפורש בדף פרטי הביטוח את חבותה לגבי "
             "המצב הרפואי הקודם המסוים שנכלל בהודעה (סעיף 11.6)"]},
    {"op": "rep", "i": 18, "old": "אין כיסוי אם לא דווח מצב קודם והחברה לא סייגה",
     "new": "החריג לא חל אם המבוטח הודיע על מצבו הקודם והחברה לא סייגה אותו במפורש בדף פרטי הביטוח (סעיף 11.6)"},
    # #6 Clal d10: the cite of the "before the start / qualifying / after the end" line was §2.5.1 p.11 (child hospitalization).
    #   d10 prints only the qualifying period (§4 p.12); a bare "before the start" line has no clause in d10.
    {"op": "line", "i": 10, "rx": "^מקרה לפני תחילת הביטוח, בתקופת אכשרה", "st": "fm", "pg": 12},
    {"op": "line", "i": 10, "rx": "^מקרה (ביטוח )?לפני (מועד )?תחילת (תקופת )?הביטוח$", "st": "fp", "pg": 0},
]

# ---- FIX 6: #12 Direct transplants (d16); clauses from pdf/d16.pdf, Clal d12, Migdal d36
_D16_SCOPE_PTS = ["השתלה בהסכם: כיסוי מלא, שיפוי מוגבל, פיצוי", "השתלה לא בהסכם: כיסוי מלא, שיפוי מוגבל, פיצוי עד סכום מרבי",
                  "טיפול מיוחד בחו\"ל בהסכם: כיסוי מלא, שיפוי מוגבל", "טיפול מיוחד בחו\"ל לא בהסכם: כיסוי מלא, שיפוי מוגבל עד סכום מרבי",
                  "קציר האיבר, שימורו והעברתו",
                  "אשפוז בחו\"ל עד 180 ימים לפני ההשתלה או הטיפול המיוחד ועד 365 ימים לאחריהם",
                  "שכר צוות רפואי", "עלות חדר ניתוח", "כרטיס טיסה למבוטח ומלווה אחד", "שני מלווים אם המבוטח קטין",
                  "הוצאות שיבה לישראל", "הוצאות נסיעה יבשתיות משדה תעופה לבית חולים וחזרה", "הטסת גופה לישראל במקרה פטירה",
                  "מיסים והיטלים", "המרת סכום ביטוח למטבע חוץ", "בדיקות לאיתור תרומת מח עצם", "הערכה רפואית לפני השתלה",
                  "טיפולים רפואיים קשורים", "הטסה רפואית במקרה צורך", "הוצאות שהייה בחו\"ל (עד 1,000 ₪ ליום)",
                  "טיפולי המשך בתוך 12 חודשים", "הבאת מומחה רפואי לישראל",
                  "קצבה חודשית למועמד להשתלה (באישור המרכז הלאומי להשתלות בישראל)", "גמלת החלמה חודשית לאחר השתלה"]
FIXES += [
    # 6a: §4.5.2 p.2 - hospitalization abroad up to 180 days before and 365 days after the transplant / special treatment.
    # 6b: §4.7.1 p.3 - "מועמד להשתלה" = an insured with the approval of the National Transplant Center.
    {"op": "qa", "i": 16, "q": "base.covered_scope", "pg": 2, "pgs": [3], "pts": _D16_SCOPE_PTS},
    {"op": "rep", "i": 16, "only": "qa", "old": "אשפוז מחוץ לישראל לפני ההשתלה או הטיפול המיוחד ואחריהם",
     "new": "אשפוז מחוץ לישראל עד 180 ימים לפני ההשתלה או הטיפול המיוחד ועד 365 ימים לאחריהם (סעיף 4.5.2)"},
    {"op": "rep", "i": 16, "only": "qa", "old": "פיצוי: קצבה חודשית למועמד להשתלה וגמלת",
     "new": "פיצוי: קצבה חודשית למועמד להשתלה – מבוטח שקיבל אישור של המרכז הלאומי להשתלות בישראל על הצורך בביצוע ההשתלה "
            "(סעיף 4.7.1) – וגמלת"},
    {"op": "rep", "i": 16, "only": "qa", "old": "קצבה חודשית למועמד להשתלה: 4,500 ₪, או 2,000 ₪ אם מאושפז, עד 9 חודשים.",
     "new": "קצבה חודשית למועמד להשתלה: 4,500 ₪, או 2,000 ₪ אם מאושפז, עד 9 חודשים; \"מועמד להשתלה\" – מבוטח שקיבל אישור של "
            "המרכז הלאומי להשתלות בישראל על הצורך בביצוע ההשתלה (סעיף 4.7.1)."},
    {"op": "rep", "i": 16, "only": "pairs", "old": "קצבה למועמד להשתלה",
     "new": "קצבה חודשית למועמד להשתלה (באישור המרכז הלאומי להשתלות)"},
    # 6e: claim conditions - §2.1 / §2.3 p.1: a specialist in Israel approves the transplant / writes an opinion on the treatment.
    {"op": "qa", "i": 16, "q": "base.claim_requirements", "pg": 1,
     "text": "השתלה: רופא מומחה בתחום הנוגע לעניין בישראל אישר כי מצבו הרפואי של המבוטח מחייב את ביצועה (סעיף 2.1). טיפול מיוחד "
             "מחוץ לישראל: רופא מומחה בישראל בתחום הנוגע לעניין הוציא חוות דעת בכתב כי מצבו הרפואי של המבוטח מחייב את ביצועו "
             "(סעיף 2.3).",
     "quote": "רופא מומחה בישראל בתחום הנוגע לעניין הוציא לגביו חוות דעת בכתב, כי מצבו הרפואי של המבוטח מחייב את ביצועו",
     "pts": ["השתלה: אישור רופא מומחה בישראל (סעיף 2.1)", "טיפול מיוחד בחו\"ל: חוות דעת בכתב של רופא מומחה בישראל (סעיף 2.3)"]},
    # 6d: Clal d12 p.1 - the military-service notice is ONE clause (administrative, no exclusion); its second half was a separate
    #     line, which put Direct's §6.2 military exclusion opposite it.
    {"op": "qa", "i": 12, "q": "base.limitations",
     "pts": ["השתלה רק לפי חוק השתלת איברים",
             "בעת שירות צבאי (סדיר, מילואים או קבע) ניצול הזכויות כפוף להנחיות הצבא, העלולות להגביל או למנוע טיפול רפואי מחוץ "
             "למסגרת הצבא"]},
    # 6f: the stay caps are per day (§4.6.5 p.3; the same clause in every transplant appendix that prints "ליום").
    *[{"op": "num_unit", "i": i, "q": "base.cap_exists", "lrx": "^שהייה", "u": "₪ ליום"} for i in (16, 6, 12, 21, 28, 36, 67, 68)],
    # 6f: Clal d12 p.2 and Migdal d36 §6 p.4 print the indexation; Direct d16 has no indexation clause.
    {"op": "add_diff", "i": 16, "j": 12, "topic": "הצמדת סכומי הביטוח למדד", "sp_t": "הצמדת סכומים",
     "a": "לא נמצא סעיף מקביל בנספח.",
     "b": "הסכומים צמודים למדד המחירים לצרכן, מדד הבסיס 13,684 נקודות שפורסם ביום 15.08.2023 (עמ' 2)."},
    {"op": "add_diff", "i": 16, "j": 36, "topic": "הצמדת סכומי הביטוח למדד", "sp_t": "הצמדת סכומים",
     "a": "לא נמצא סעיף מקביל בנספח.",
     "b": "הסכומים המפורטים בתכנית יוצמדו למדד מידי חודש; מדד הבסיס שפורסם ביום 15.08.2023, 13,684 נקודות (סעיף 6, עמ' 4)."},
    {"op": "side", "i": 16, "j": 67, "topic": "הצמדת", "text": "לא נמצא סעיף מקביל בנספח."},
    {"op": "side", "i": 16, "j": 67, "sp": True, "topic": "הצמדת", "text": "לא נמצא סעיף מקביל בנספח."},
]

# ---- FIX 7: d14, d26, d25, d3, d5, d37, #28 (d32), #1 (page ownText: entry age is no coverage-end age)
FIXES += [
    # d26 (#22 Harel): CIS other than breast / prostate is not excluded (§1.3-1.4 p.17); the CIS exclusion lines opposite it are
    #   neutral, and the row shows the §1.3-1.4 clause (DATA.approved).
    {"op": "drop_pts", "i": 26, "q": "critical_illness.excluded_states", "rx": "^CARCINOMA IN SITU שאינו"},
    {"op": "rep", "i": 26, "only": "qa", "old": "גידולים המאובחנים כשינויים ממאירים של CARCINOMA IN SITU שאינם בסרטן שד וערמונית, ",
     "new": ""},
    {"op": "line", "i": 26, "q": "base.exclusions", "st": "fp", "pg": 0,
     "rx": "(?i)^(?:CARCINOMA IN SITU מוחרג$|Carcinoma in.?Situ (?:מוחרג|\\(כללי\\))|סרטן מקומי צוואר הרחם מוחרג$)"},
    # d25 (#21 Harel 462): no clause refunds the deductible paid in the HMO plan (§3.5.1 is the waiver when the plan took part).
    {"op": "drop_pts", "i": 25, "q": "surgeries.shaban_layer", "rx": "^אין החזר השתתפות עצמית ששולמה"},
    {"op": "side", "i": 25, "j": 46, "topic": "שיפוי בגין השתתפות עצמית ששולמה", "text": "לא נמצא סעיף מקביל בנספח.", "pts": None},
    {"op": "side", "i": 25, "j": 46, "sp": True, "topic": "שיפוי השתתפות עצמית שב", "text": "לא נמצא סעיף מקביל בנספח."},
    {"op": "side", "i": 25, "j": 63, "topic": "החזר השתתפות עצמית ששולמה", "text": "לא נמצא סעיף מקביל בנספח.", "pts": None},
    {"op": "side", "i": 25, "j": 63, "sp": True, "topic": "החזר השתתפות עצמית שב", "text": "לא נמצא סעיף מקביל בנספח."},
    {"op": "line", "i": 25, "st": "fp", "pg": 0, "rx": "^(?:החזר|שיפוי|כיסוי) (?:ה)?השתתפות עצמית (?:ששולמה )?ב?שב\"ן$"},
    # d3 (#47 AIG Extra Care) ch.D p.14: no nuclear exclusion; terror only as the insured's active part in sabotage (§7).
    {"op": "qa", "i": 3, "q": "base.accident_war_military_exclusions", "pg": 14,
     "text": "קיים חריג למקרה ביטוח שארע עקב פעילות מלחמתית, או הנובע באופן ישיר מפעילות כוחות ביטחון בעלת אופי צבאי או "
             "משטרתי לרבות בתרגילים או באימונים (סעיף 6); וחריג להתנגדות למעצר, להשתתפות פעילה של המבוטח בפעילות אלימה, מעשה "
             "חבלה, מהפכה, מרד, פרעות או מהומות (סעיף 7) – טרור מוחרג רק בהשתתפות פעילה של המבוטח במעשה חבלה. אין חריג לנשק "
             "גרעיני או לקרינה, לתאונת דרכים או לתאונת עבודה.",
     "pts": ["פעילות מלחמתית", "כוחות ביטחון", "השתתפות פעילה בפעילות אלימה / מעשה חבלה / מהומות", "אין חריג לתאונת דרכים / עבודה"]},
    {"op": "side", "i": 3, "j": 18, "sp": True, "topic": "^חריגים$",
     "text": "חריג לפעילות מלחמתית, כוחות ביטחון, השתתפות פעילה בפעילות אלימה או במעשה חבלה (פרק ד' סעיפים 6–7)"},
    # d5 (#1 Ayalon) p.1 §4: war / hostile acts / nationalist act are excluded only when the insured is entitled to government
    #   compensation, even if he waived it (the OCR read "חתר" for "ויתר").
    {"op": "qa", "i": 5, "q": "base.accident_war_military_exclusions",
     "pts": ["חריג לפגיעה ממלחמה – אם זכאי לפיצוי מגורם ממשלתי", "חריג לפעולות איבה – אם זכאי לפיצוי מגורם ממשלתי",
             "חריג לפעולה על רקע לאומני – אם זכאי לפיצוי מגורם ממשלתי", "חל גם אם ויתר על הזכות לפיצוי"]},
    {"op": "rep", "i": 5, "old": "גם אם חתר על", "new": "גם אם ויתר על"},
    # d37 (#33 Migdal 2150) p.2 §1.1: thin melanoma with the mitosis and ulceration conditions.
    {"op": "rep", "i": 37, "only": "qs", "old": "מלנומה <0.75 מ\"מ מוחרגת",
     "new": "מלנומה ממאירה בעובי פחות מ-0.75 מ\"מ, עם פחות ממיטוזה אחת לממ\"ר וללא אולצרציות – מוחרגת"},
    # 3i: AIG mortgage MAX (d4) p.2 is the table of contents - never a citation. A line the export found only by a TOC heading moves
    #     to the clause's own page (ch.3 premiums p.6, ch.2 payment to the beneficiary p.5), else it has no clause ("לא נמצא").
    {"op": "toc", "i": 4, "page": 2, "move": {"דמי (?:ה)?ביטוח": 6, "למוטב": 5}},
    {"op": "rep", "i": 37, "only": "qa", "old": "מלנומה בעובי <0.75 מ\"מ (ללא אולצרציות ומיטוזה)",
     "new": "מלנומה ממאירה בעובי פחות מ-0.75 מ\"מ, עם פחות ממיטוזה אחת לממ\"ר וללא אולצרציות"},
]

# PROMPT.md Part 3.7 (2026-12-29): "מועד תשלום התגמולים" leaves the critical-illness core; its values must stay in each full
# profile with their clause. d18 (#14) already reads "... תוך 30 יום ... (סעיף 13)" on p.15 - unchanged. d40 (#36) had the
# 30-day payment sentence on p.2 with no clause number: it is §7.1ג p.2.
FIXES += [
    {"op": "rep", "i": 40, "only": "qa", "old": "או תום תקופת ההמתנה במקרה שבץ מוחי.",
     "new": "או תום תקופת ההמתנה במקרה שבץ מוחי (סעיף 7.1ג)."},
]


def _load(page: Path):
    html = page.read_text(encoding="utf-8")
    m = _DATA_LINE.search(html)
    return html, m, json.loads(m.group(1))


def _rep_text(t, old, new):
    if isinstance(t, str) and old in t:
        return t.replace(old, new), 1
    return t, 0


def _sides(data, i):
    """(outcome, diff dict, key 'document_a'/'document_b', short key 'as'/'bs', other doc) for every pair side of doc i."""
    for o in data["outcomes"]:
        if i not in (o["f"], o["t"]):
            continue
        a = o["f"] == i
        yield o, a, (o["t"] if a else o["f"])


def apply(data: dict) -> dict:
    data["approved"] = APPROVED
    docs = data["docs"]
    n = {"ops": 0, "edits": 0}
    for f in FIXES:
        n["ops"] += 1
        op, i = f["op"], f.get("i")
        d = docs[i] if i is not None else None
        hit = 0
        if op == "qa":
            a = d["qa"].setdefault(f["q"], ["FOUND", None, None, None])
            if "text" in f:
                a[0], a[1] = "FOUND", f["text"]
                hit += 1
            if "quote" in f:
                a[2] = f["quote"]
                hit += 1
            if "pg" in f:
                hit += a[3] != f["pg"]
                a[3] = f["pg"]
            if "pgs" in f:  # extra cited pages (raw_response.pages): a[4]
                del a[4:]
                if f["pgs"]:
                    a.append(f["pgs"])
                hit += 1
            sh = d["qs"].setdefault(f["q"], {})
            for k in ("pts", "nums", "has"):
                if k in f:
                    if f[k] is None:
                        sh.pop(k, None)
                    else:
                        sh[k] = f[k]
                    hit += 1
        elif op == "rep":
            old, new, only = f["old"], f["new"], f.get("only", "qa,qs,pairs")
            if "qa" in only:
                for a in d["qa"].values():
                    if a and isinstance(a[1], str):
                        a[1], k = _rep_text(a[1], old, new)
                        hit += k
            if "qs" in only:
                for sh in d["qs"].values():
                    for k2, p in enumerate(sh.get("pts") or []):
                        sh["pts"][k2], k = _rep_text(p, old, new)
                        hit += k
                    for x in sh.get("nums") or []:
                        x["l"], k = _rep_text(x.get("l"), old, new)
                        hit += k
            if "pairs" in only:
                for o, a, j in _sides(data, i):
                    if f.get("with") is not None and j != f["with"]:
                        continue
                    side, short = ("document_a", "as") if a else ("document_b", "bs")
                    for x in o.get("diffs") or []:
                        x[side], k = _rep_text(x.get(side), old, new)
                        hit += k
                        for k2, p in enumerate((x.get(short) or {}).get("pts") or []):
                            x[short]["pts"][k2], k = _rep_text(p, old, new)
                            hit += k
                    for x in o.get("sp") or []:
                        sk = "a" if a else "b"
                        x[sk], k = _rep_text(x.get(sk), old, new)
                        hit += k
        elif op == "side":
            j, rx = f["j"], re.compile(f["topic"])
            for o, a, jj in _sides(data, i):
                if jj != j:
                    continue
                if f.get("sp"):
                    for x in o.get("sp") or []:
                        if rx.search(x.get("t", "")):
                            x["a" if a else "b"] = f["text"]
                            if "other" in f:
                                x["b" if a else "a"] = f["other"]
                            hit += 1
                    continue
                side, short = ("document_a", "as") if a else ("document_b", "bs")
                for x in o.get("diffs") or []:
                    if rx.search(x.get("topic", "")):
                        if "text" in f:
                            x[side] = f["text"]
                        if "pts" in f and f["pts"] is None:
                            x.pop(short, None)
                        elif "pts" in f:
                            x[short] = {**(x.get(short) or {}), "pts": f["pts"]}
                            if f.get("nums") is not None:
                                x[short]["nums"] = f["nums"]
                        if "topic_new" in f:
                            x["topic"] = f["topic_new"]
                        hit += 1
        elif op == "drop_diff":
            j, rx = f["j"], re.compile(f["topic"])
            for o, a, jj in _sides(data, i):
                if jj == j:
                    before = len(o.get("diffs") or [])
                    o["diffs"] = [x for x in o.get("diffs") or [] if not rx.search(x.get("topic", ""))]
                    hit += before - len(o["diffs"])
                    if f.get("sp"):
                        before = len(o.get("sp") or [])
                        o["sp"] = [x for x in o.get("sp") or [] if not rx.search(x.get("t", ""))]
                        hit += before - len(o["sp"])
        elif op == "drop_pts":
            rx = re.compile(f["rx"])
            for q, sh in d["qs"].items():
                if f.get("q") and q != f["q"]:
                    continue
                before = len(sh.get("pts") or [])
                if "pts" in sh:
                    sh["pts"] = [p for p in sh["pts"] if not rx.search(p)]
                    hit += before - len(sh["pts"])
                if f.get("nums_too") and sh.get("nums"):
                    b2 = len(sh["nums"])
                    sh["nums"] = [x for x in sh["nums"] if not rx.search(f"{x.get('l')}:{x.get('v')}")]
                    hit += b2 - len(sh["nums"])
        elif op == "line":
            # The status of a list line (DATA.lines) in doc i's column: "ft" = covered / held, with the PDF page of the clause.
            # Every line whose text matches rx and that doc i already holds a status for (any question) gets it.
            rx, st, pg = re.compile(f["rx"]), f.get("st", "ft"), f["pg"]
            lines = data["lines"]
            for q in set().union(*(d.get(k, {}).keys() for k in ("ft", "fm", "fo", "fp", "fn"))):
                if f.get("q") and q != f["q"]:
                    continue
                held = set()
                for k in ("ft", "fm"):
                    held |= {int(x) for x in (d.get(k, {}).get(q) or {})}
                for k in ("fo", "fp", "fn"):
                    held |= {int(x) for x in (d.get(k, {}).get(q) or [])}
                for li in sorted(held):
                    if not rx.search(lines[li]):
                        continue
                    for k in ("ft", "fm"):
                        (d.get(k, {}).get(q) or {}).pop(str(li), None)
                    for k in ("fo", "fp", "fn"):
                        if li in (d.get(k, {}).get(q) or []):
                            d[k][q].remove(li)
                    if st in ("ft", "fm"):  # {line: page}
                        d.setdefault(st, {}).setdefault(q, {})[str(li)] = pg
                    else:  # fo / fp / fn: [line, ...]
                        d.setdefault(st, {}).setdefault(q, []).append(li)
                    hit += 1
        elif op == "split_diff":
            # Replace doc i's diff row (topic rx) in its pair with doc j by rows [topic, doc i's text, doc j's text], both directions.
            j, rx = f["j"], re.compile(f["topic"])
            for o, a, jj in _sides(data, i):
                if jj != j:
                    continue
                out = []
                for x in o.get("diffs") or []:
                    if not rx.search(x.get("topic", "")):
                        out.append(x)
                        continue
                    for t, mine, other in f["rows"]:
                        out.append({"topic": t, "document_a": mine if a else other, "document_b": other if a else mine})
                    hit += 1
                o["diffs"] = out
        elif op == "num_unit":
            # The unit of doc i's figures whose label matches lrx (the clause's own unit, e.g. "₪ ליום").
            lrx = re.compile(f["lrx"])
            for x in (d["qs"].get(f["q"]) or {}).get("nums") or []:
                if lrx.search(x.get("l", "")) and x.get("u") != f["u"]:
                    x["u"] = f["u"]
                    hit += 1
        elif op == "add_diff":
            # A pair row the two appendices differ on, in both directions (f -> t and t -> f), with its summary row; once.
            j = f["j"]
            for o, a, jj in _sides(data, i):
                if jj != j:
                    continue
                mine, theirs = (f["a"], f["b"])
                da, db = (mine, theirs) if a else (theirs, mine)
                if not any(x.get("topic") == f["topic"] for x in o.get("diffs") or []):
                    o.setdefault("diffs", []).append({"topic": f["topic"], "document_a": da, "document_b": db})
                    hit += 1
                if f.get("sp_t") and not any(x.get("t") == f["sp_t"] for x in o.get("sp") or []):
                    o.setdefault("sp", []).append({"t": f["sp_t"], "a": da, "b": db})
                    hit += 1
        elif op == "toc":
            # A table-of-contents page is never cited: answers drop it, list lines move to their clause's page or lose the status.
            tp = f["page"]
            for a in d["qa"].values():
                if not a:
                    continue
                extra = list(a[4]) if len(a) > 4 and a[4] else []
                if a[3] == tp or tp in extra:
                    rest = [x for x in ([a[3]] + extra) if x is not None and x != tp]
                    a[3] = rest[0] if rest else None
                    if len(a) > 4:
                        a[4] = rest[1:]
                    hit += 1
            for k in ("ft", "fm"):
                for q, m in (d.get(k) or {}).items():
                    for li, pg in list(m.items()):
                        if pg != tp:
                            continue
                        new = next((v for rx, v in f.get("move", {}).items() if re.search(rx, data["lines"][int(li)])), None)
                        if new:
                            m[li] = new
                        else:
                            m.pop(li)
                            d.setdefault("fp", {}).setdefault(q, []).append(int(li))
                        hit += 1
        elif op == "drop_side_pts":
            rx = re.compile(f["rx"])
            for o, a, jj in _sides(data, i):
                short = "as" if a else "bs"
                for x in o.get("diffs") or []:
                    sh = x.get(short) or {}
                    if sh.get("pts"):
                        before = len(sh["pts"])
                        sh["pts"] = [p for p in sh["pts"] if not rx.search(p)]
                        hit += before - len(sh["pts"])
        elif op == "summary":
            j = f["j"]
            for o, a, jj in _sides(data, i):
                if jj == j:
                    o["r"], k = _rep_text(o.get("r"), f["old"], f["new"])
                    hit += k
                    for k2, p in enumerate((o.get("rs") or {}).get("pts") or []):
                        o["rs"]["pts"][k2], k = _rep_text(p, f["old"], f["new"])
                        hit += k
        if not hit:  # already applied (the --ft-only export keeps the page's own DATA) or a text that changed: say so, never guess
            n.setdefault("no_effect", []).append(json.dumps(f, ensure_ascii=False)[:120])
        n["edits"] += hit
    for d in docs:  # FIX 1: the filler holder's data is gone
        d.pop("fc", None)
        d.pop("tc", None)
    return n


def main() -> None:
    page = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "frontend" / "public" / "review.html"
    html, m, data = _load(page)
    print("client fixes 2026-12-29:", apply(data))
    blob = json.dumps(data, ensure_ascii=False, separators=(", ", ": "))
    page.write_text(html[: m.start(1)] + blob + html[m.end(1):], encoding="utf-8", newline="")


if __name__ == "__main__":
    main()
