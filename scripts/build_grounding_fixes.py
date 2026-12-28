"""Builds docs/grounding_fixes_2026-12-28.json - the PDF-grounding fixes of the client's 2026-12-28 QA (qa_all_48 checks 16-23).

Text fixes are written here by hand from each PDF's own clause (pdftotext / OCR reading, quoted below); citation fixes are computed:
an answer whose segments sit on pages it does not cite gets those pages (raw_response.pages), and a primary page that holds none of
them moves to the page that holds most of them (when the quote stands there). New short points go into review_condensed.json under
the hash of the new answer. Then: reapply_manual_fixes.py docs/grounding_fixes_2026-12-28.json --only=qa, and export_review_data.py.

Usage: .venv/Scripts/python.exe scripts/build_grounding_fixes.py [--citations-only] [--dry-run]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from sqlalchemy import select  # noqa: E402

import qa_all_48 as Q  # noqa: E402
import qa_grounding as G  # noqa: E402
from core.questions.validation import SCHEDULE_DEDUCTIBLE  # noqa: E402
from core.database.models import DocumentQuestionAnswer  # noqa: E402
from core.database.session import session_scope  # noqa: E402
from core.questions.evidence_page import locate_page, moved_page  # noqa: E402
from export_review_data import _CONDENSED_FILE, _display, _sha  # noqa: E402

OUT = ROOT / "docs" / "grounding_fixes_2026-12-28.json"
TAG = "2026-12-28 grounding QA (qa_all_48 checks 16-23, PDF-verified)"

_BARIATRIC = ("ניתוח בריאטרי למבוטח עם יחס BMI מעל 36 הסובל בנוסף מבעיות של סכרת או לחץ דם, או למבוטח עם יחס BMI גבוה מ-40")
_CARVE_SENT = f"חריג הניתוחים האסתטיים והקוסמטיים אינו חל על ניתוח שיקום השד לאחר כריתת שד ועל {_BARIATRIC}."
_CARVE_PTS = ["ניתוח שיקום שד לאחר כריתת שד מכוסה", "ניתוח בריאטרי למבוטח עם BMI מעל 36 עם סכרת או לחץ דם מכוסה",
              "ניתוח בריאטרי למבוטח עם BMI מעל 40 מכוסה"]

# (doc index, question) -> fix. "answer": the new text, or (old, new) replacements on the DB text, or a callable; "pts": the new short
# points (None = keep); "page" / "pages" / "quote": the citation.
D35_EXCL = ("החריגים הם: מקרה הביטוח אירע לפני יום תחילת הביטוח, לאחר תום תקופת הביטוח או במהלך תקופת האכשרה; ניתוח או טיפול מחליף "
            "ניתוח מסיבות של עקרות, פוריות, עיקור מרצון והפלה, למעט הפלה הנדרשת מסיבה רפואית; ניתוח או טיפול מחליף ניתוח שאינו נובע "
            "מצורך רפואי ונועד למטרות אסתטיקה, קוסמטיקה או תיקון קוצר ראייה, למעט ניתוח שיקום השד לאחר כריתת שד ו" + _BARIATRIC +
            "; ניתוח או טיפול מחליף ניתוח הקשור בשיניים או בחניכיים או ניתוחים המבוצעים על ידי רופא שיניים; השתלת איברים (ריאה, לב, "
            "כליה, לבלב, כבד וכל שילוב ביניהם, השתלת מח עצמות מתורם אחר או השתלת לב מלאכותי); ניתוחים או טיפולים מחליפי ניתוח למטרות "
            "מחקר או המבוססים על טכנולוגיות רפואיות ניסיוניות, לרבות כאלה שנדרש לביצועם אישור ועדת הלסינקי עליונה; מקרה ביטוח שאירע עקב "
            "פעילות מלחמתית או פעולת איבה או עקב פעילות בעלת אופי צבאי; מקרה ביטוח שאירע עקב ביקוע גרעיני, היתוך גרעיני, פגיעה מנשק לא "
            "קונבנציונאלי או זיהום רדיואקטיבי; מקרה ביטוח שארע עקב מצב רפואי קודם, בכפוף לתקנות הפיקוח על עסקי ביטוח (הוראות לעניין "
            "מצב רפואי קודם), התשס\"ד-2004.")
D35_EXCL_Q = ("5.1 מקרה הביטוח אירע לפני יום תחילת הביטוח, לאחר תום תקופת הביטוח או במהלך תקופת האכשרה. 5.2 ניתוח או טיפול מחליף ניתוח "
              "מסיבות של עקרות, פוריות, עיקור מרצון והפלה, למעט הפלה הנדרשת מסיבה רפואית. ... 5.3 ניתוח או טיפול מחליף ניתוח שאינו נובע "
              "מצורך רפואי ונועד למטרות אסתטיקה, קוסמטיקה או תיקון קוצר ראייה, למעט הניתוחים האלה: 5.3.1 ניתוח שיקום השד לאחר כריתת שד. "
              "5.3.2 ניתוח בריאטרי למבוטח עם יחס BMI מעל 36 הסובל בנוסף על כך מבעיות של סכרת או לחץ דם או למבוטח עם יחס BMI גבוה מ-40. "
              "5.4 ניתוח או טיפול מחליף ניתוח הקשור בשיניים או בחניכיים או ניתוחים המבוצעים על ידי רופא שיניים. 5.5 השתלת איברים; לעניין "
              "זה, \"השתלת איברים\" - כריתה כירורגית או הוצאה מגוף המבוטח של ריאה, לב, כליה, לבלב, כבד, וכל שילוב ביניהם והשתלת איבר שלם "
              "או חלק מאיבר אשר נלקחו מגופו של אדם אחר במקומם, השתלה של מח עצמות מתורם אחר בגוף המבוטח או השתלת לב מלאכותי. 5.6 ניתוחים או "
              "טיפולים מחליפי ניתוח למטרות מחקר או ניתוחים וטיפולים מחליפי ניתוח המבוססים על טכנולוגיות רפואיות ניסיוניות. 5.7 מקרה ביטוח "
              "שאירע עקב פעילות מלחמתית או פעולת איבה או עקב פעילות בעלת אופי צבאי. 5.8 מקרה ביטוח שאירע עקב ביקוע גרעיני, היתוך גרעיני, "
              "פגיעה מנשק לא קונבנציונאלי או זיהום רדיואקטיבי. 5.9 מקרה ביטוח שארע עקב מצב רפואי קודם, בכפוף להוראות תקנות הפיקוח על עסקי "
              "ביטוח (תנאים בחוזי ביטוח) (הוראות לעניין מצב רפואי קודם), תשס\"ד-2004.")
D35_PROV = ("ניתוח בישראל מכוסה אצל נותני שירות שבהסדר עם החברה, והתשלום מועבר ישירות לנותן השירות עפ\"י הסדר הניתוח בלבד; ניתוח ללא "
            "הסדר אינו מכוסה. בוצע טיפול מחליף ניתוח ע\"י נותן שירות שבהסכם – החברה נושאת בעלות הוצאות הטיפול במלואן, וע\"י נותן שירות אחר – עד לסכום הביטוח המרבי הקבוע "
            "לאותו שירות, כפי שמתפרסם באתר האינטרנט של החברה במועד קרות מקרה הביטוח. התייעצות עם רופא מומחה שבהסכם מכוסה במלואה, ועם "
            "רופא שאין לגביו הסדר – עד 1,500 ₪ לכל התייעצות.")
D35_PROV_Q = ("4.1.2 בוצעה ההתייעצות ע\"י רופא מומחה שאין לגביו הסדר ניתוח או הסדר התייעצות, תישא החברה בעלות ההתייעצות עד לסך של 1,500 ₪ "
              "לכל התייעצות. ... 4.2.1 קרה מקרה ביטוח מסוג ניתוח, המכוסה על פי תכנית זו, השירותים הרפואיים המפורטים בסעיפים 3.1.2-3.1.3 "
              "לעיל, יכוסו על-ידי החברה והתשלומים בגינם ישולמו לנותני השירות שבהסדר עפ\"י הסדר הניתוח בלבד. ... 4.3.1 בוצע הטיפול מחליף "
              "הניתוח ע\"י נותן שירות שבהסכם - תישא החברה בעלות הוצאות הטיפול מחליף הניתוח במלואן. 4.3.2 בוצע הטיפול מחליף הניתוח ע\"י נותן "
              "שירות אחר - תישא החברה בעלות הוצאות הטיפול מחליף הניתוח עד לסכום הביטוח המירבי הקבוע עבור השירות הרפואי שבוצע במבוטח, כפי "
              "שמתפרסם באתר האינטרנט של החברה, במועד קרות מקרה הביטוח.")

D4_EXT = ("בהרחבת הנכות האופציונלית בלבד (פרק 4 להרחבה, סייגים לחבות המבטח) אין כיסוי לנכות שנגרמה עקב: מלחמה, טרור, פעולת אויב או "
          "מעשי איבה; רעידת אדמה, קרינה מייננת, ביקוע או היתוך גרעיני, זיהום רדיואקטיבי, חומרים ביולוגיים, כימיים או מלחמתיים; שירות "
          "המבוטח בכוחות הביטחון (צה\"ל, משטרת ישראל ושירותי הביטחון); אלכוהוליזם, סמים או תרופות שלא נרשמו על ידי רופא; מעשה שבו "
          "המבוטח העמיד עצמו מדעת לסכנה, למעט לצורך הצלת נפשות; פציעה עצמית מכוונת או ניסיון התאבדות; טיפוס הרים, סנפלינג, צייד, "
          "רחיפה, צניחה, דאייה, צלילה, סקי, אגרוף וענפי ספורט מסוכנים נוספים (הרשימה המלאה באתר המבטח); הריון, עד החודש השלישי לאחר גמר "
          "ההיריון; טיסה בכלי טייס, למעט טיסה כנוסע בכלי טייס אזרחי בעל רישיון להובלת נוסעים.")

FIXES = {
    # #31 Migdal 2360 (d35): no "ניתוחים לדיסק" (nowhere in the PDF), bariatric is a carve-out (§5.3.2), §5.2 fertility, §5.5 the whole
    # transplant clause, the quote from p.3-4 (it was reversed Hebrew)
    (35, "base.exclusions"): {"answer": D35_EXCL, "quote": D35_EXCL_Q, "page": 4, "pages": [3],
                              "pts": ["מקרה לפני תחילת הביטוח", "מקרה לאחר תום הביטוח", "מקרה בתקופת אכשרה",
                                      "עקרות, פוריות, עיקור מרצון, הפלה (למעט הפלה רפואית)",
                                      "אסתטיקה, קוסמטיקה, תיקון קוצר ראייה (למעט שיקום שד וניתוח בריאטרי: BMI מעל 36 עם סכרת או לחץ דם, או BMI מעל 40)",
                                      "שיניים, חניכיים, רופא שיניים", "השתלת איברים", "מחקר או טכנולוגיה ניסיונית",
                                      "פעילות מלחמתית, איבה, פעילות צבאית",
                                      "ביקוע/היתוך גרעיני, נשק לא קונבנציונלי, זיהום רדיואקטיבי", "מצב רפואי קודם בכפוף לתקנות"],
                              "why": "#31 d35 §5: 'ניתוחים לדיסק' is nowhere in the PDF; bariatric (§5.3.2) is a carve-out; §5.2 fertility added"},
    (35, "base.exceptions_to_exceptions"): {"page": 4, "pages": [], "why": "#31 d35 §5.3 is on p.4"},
    (35, "base.congenital_preexisting_exclusions"): {"page": 4, "pages": [], "why": "#31 d35 §5.9 is on p.4"},
    (35, "surgeries.provider_restrictions"): {"answer": D35_PROV, "quote": D35_PROV_Q, "page": 3, "pages": [],
                                              "pts": ["ניתוח רק אצל נותן שירות שבהסדר", "ניתוח ללא הסדר אינו מכוסה",
                                                      "טיפול מחליף ניתוח אצל נותן שירות שבהסכם – במלואו",
                                                      "טיפול מחליף ניתוח אצל נותן שירות אחר – עד התקרה באתר החברה",
                                                      "התייעצות ללא הסדר עד 1,500 ₪ להתייעצות"],
                                              "why": "#31 d35 §4.3.2: a substitute treatment out of network is paid up to the website maximum"},
    # AIG mortgage MAX (d4) p.12 §4-§9 of the disability extension
    (4, "base.exclusions"): {"answer": [("(חריגים נוספים – מלחמה, טרור, סמים, ספורט מסוכן ועוד – חלים רק על הרחבת הנכות האופציונלית.)", D4_EXT)],
                             "pages": [3, 12],
                             "pts": ["חריג: התאבדות תוך 12 חודשים",
                                     "בהרחבת הנכות בלבד: מלחמה, טרור, גרעין, שירות בכוחות הביטחון, סמים, סכנה מדעת, פגיעה עצמית, ספורט מסוכן, הריון, טיסה"],
                             "why": "AIG mortgage MAX p.12 ch.4 §4-§9: self-endangerment, dangerous sports, flights, pregnancy were hidden under 'ועוד'"},
    # Hachshara mortgage 710 (d24) p.22 §5.9
    (24, "base.exclusions"): {"answer": [("- מחלת הכשל החיסוני הנרכש (AIDS) למעט אם נדבק עקב טיפול רפואי בישראל.\n",
                                          "- מחלת הכשל החיסוני הנרכש (AIDS) למעט אם נדבק עקב טיפול רפואי בישראל.\n- טיסת המבוטח בכלי טיס "
                                          "אזרחי כלשהו, למעט טיסה כנוסע בכלי טיס אזרחי בעל רישיון טיס מתאים להובלת נוסעים (סעיף 5.9).\n")],
                              "pages": [20, 21, 22, 23],
                              "pts": ["בכיסוי המוות: רק התאבדות בשנה הראשונה",
                                      "בפרק השחרור: מלחמה, שירות צבאי, שכרות, סמים, פלילי, AIDS, טיסה שלא כנוסע, חו\"ל מעל 90 יום, מצב קודם"],
                              "why": "Hachshara 710 §5.9 p.22 (flight) missing"},
    # Menorah 903 (d33) §8.5 p.10: pregnancy carve-outs
    (33, "base.exclusions"): {"answer": [("מקרים הקשורים להריון ולידה פרט למקרים רפואיים מסוימים",
                                          "הריון או לידה, פריון או עקרות וטיפולים בעובר, למעט הפסקת הריון שנדרשה עקב סכנת חיים לאם או עקב גילוי "
                                          "מום בעובר ולידה בניתוח קיסרי אלקטיבי עקב צורך רפואי")],
                              "pages": [10],
                              "pts": {"replace": [("הריון ולידה פרט למקרים רפואיים מסוימים",
                                                   "הריון, לידה, פריון, עקרות, טיפולים בעובר (למעט הפסקת הריון מסכנת חיים או מום, קיסרי רפואי)")]},
                              "why": "Menorah 903 §8.5.1-8.5.2 p.10: the pregnancy carve-outs were 'מקרים רפואיים מסוימים'"},
    (33, "base.exceptions_to_exceptions"): {"answer": lambda t: _insert_after_first_line(
                                                t, " חריג ההריון והלידה אינו חל על הפסקת הריון שנדרשה עקב סכנת חיים לאם או עקב גילוי מום בעובר, ועל "
                                                   "לידה בניתוח קיסרי אלקטיבי עקב צורך רפואי."),
                                            "pages": [3, 5, 10],
                                            "pts": {"add": ["הפסקת הריון עקב סכנת חיים לאם או מום בעובר – לא מוחרגת",
                                                            "לידה בניתוח קיסרי אלקטיבי עקב צורך רפואי – לא מוחרגת"]},
                                            "why": "Menorah 903 §8.5.1-8.5.2 p.10 carve-outs"},
    # Migdal 2146 (d38) §5.8 p.14: flights
    (38, "base.exclusions"): {"answer": [("טיסות מסוימות ופעילויות ספורט מקצועניות",
                                          "טיסה בכלי טייס כלשהו, ממונע או לא (למעט טיסה כנוסע בכלי טיס אזרחי בעל תעודת כשירות להובלת נוסעים), "
                                          "רחיפה, דאייה, גלישה אווירית, צניחה, סקי וצלילה, פעילות ספורטיבית מקצוענית במסגרת אגודת ספורט בשכר")],
                              "pts": {"replace": [("טיסות מסוימות", "טיסה בכלי טייס (למעט כנוסע בטיסה אזרחית)"),
                                                  ("ספורט מקצועני", "רחיפה, דאייה, גלישה אווירית, צניחה, סקי, צלילה")],
                                      "add": ["ספורט מקצועני"]},
                              "why": "Migdal 2146 §5.8 p.14: 'טיסות מסוימות' -> the clause"},
    # AIG surgeries first shekel (d48) §7.5 p.7 transplant; bariatric / breast reconstruction were short points of the exclusions
    (48, "base.exclusions"): {"answer": [("ניתוח או טיפול מחליף ניתוח הקשור בשיניים או בחניכיים או ניתוחים המבוצעים על ידי רופא שיניים;",
                                          "ניתוח או טיפול מחליף ניתוח הקשור בשיניים או בחניכיים או ניתוחים המבוצעים על ידי רופא שיניים; השתלה, "
                                          "כהגדרתה בהוראות הפיקוח על שירותים פיננסים (ביטוח) (תנאים בחוזה ביטוח לפוליסת בריאות בסיסית), התשפ\"ג-2023;")],
                              "pts": {"drop": ["שיקום שד לאחר כריתה חריג", "ניתוח בריאטרי חריג לפי BMI"],
                                      "replace": [("טיפול לא רפואי, אסתטיקה, קוסמטיקה, תיקון קוצר ראיה",
                                                   "אסתטיקה, קוסמטיקה, תיקון קוצר ראיה (למעט שיקום שד וניתוח בריאטרי: BMI מעל 36 עם סכרת או לחץ דם, או BMI מעל 40)")],
                                      "add_after": ("טיפול שיניים או חניכיים", "השתלה כהגדרת הפיקוח")},
                              "why": "AIG 2023.09 first shekel §7.5 p.7 transplant missing; §7.3.1-7.3.2 carve-outs were exclusion points"},
    # Clal 4253 (d51) §6.1 p.5
    (51, "base.exclusions"): {"answer": lambda t: t if t.startswith("מקרה ביטוח שאירע לפני יום") else
                              "מקרה ביטוח שאירע לפני יום תחילת הביטוח, לאחר תום תקופת הביטוח או במהלך תקופת האכשרה; " + t,
                              "pages": [5],
                              "pts": {"prepend": ["מקרה לפני תחילת הביטוח", "מקרה לאחר תום הביטוח", "מקרה בתקופת אכשרה"]},
                              "why": "Clal 4253 §6.1 p.5 (before start / after end / qualifying period) missing"},
    # Harel 514 (d57): the carve-outs were exclusion points
    (57, "base.exclusions"): {"pts": {"drop": ["שיקום שד לאחר כריתת שד – כן", "ניתוח בריאטרי – רק מעל BMI 36 עם סכרת/לחץ דם או מעל 40"],
                                      "replace": [("טיפול לא רפואי, אסתטיקה, קוסמטיקה, תיקון קוצר ראיה",
                                                   "אסתטיקה, קוסמטיקה, תיקון קוצר ראיה (למעט שיקום שד וניתוח בריאטרי: BMI מעל 36 עם סכרת או לחץ דם, או BMI מעל 40)")]},
                              "why": "Harel 514 §6.3.1-6.3.2 p.4 carve-outs were exclusion points"},
    # Menorah 708 (d60) §9.3.2 p.3
    (60, "base.exclusions"): {"answer": [("וניתוח בריאטרי במצבים מסוימים", "ו" + _BARIATRIC)], "pages": [4],
                              "pts": {"replace": [("טיפול אסתטי או קוסמטי למעט שיקום שד לאחר כריתה וניתוח בריאטרי במצבים מסוימים",
                                                   "טיפול אסתטי או קוסמטי (למעט שיקום שד וניתוח בריאטרי: BMI מעל 36 עם סכרת או לחץ דם, או BMI מעל 40)")]},
                              "why": "Menorah 708 §9.3.2 p.3: 'במצבים מסוימים' -> the BMI thresholds"},
}
# citations whose quote stays on its page: the content page is an extra page (regression check 9 "cited page holds the quote")
FIXES[(3, "base.benefit_type")] = {"page": 4, "pages": [11], "why": "quote on p.4, early-cancer partial payout on p.11"}
FIXES[(24, "base.qualifying_period_details")] = {"page": 19, "pages": [20], "why": "quote on p.19, the period also on p.20"}
FIXES[(28, "base.qualifying_period_details")] = {"page": 3, "pages": [2], "quote": "5. תקופת אכשרה תקופת האכשרה תהיה 90 ימים, למעט אם מקרה הביטוח נגרם בשל תאונה.",
                                                 "why": "#24 Harel 512 §5 p.3 holds the 90 days; §1.4 definition on p.2"}
# #11 Direct 92/01 (d15, client blind audit 2026-12-28): p.1-3 are the disclosure summary, p.4-9 the policy terms - untagged partial.
# §3 p.5-6 cover table (surgeon / anesthetist in full by agreement, one consultation before and one after with the agreement surgeon),
# §5 p.7 death payment 80,000 ₪ only when the insured was over 21 at death (p.7, printed letter-spaced and reversed: "1 2"), §8 p.7-9.
D15_P5_Q = "בקרות מקרה ביטוח תשפה החברה את המבוטח בגין ההוצאות שהוצאו בפועל בגין מקרה"
D15_P7_Q = "תשלום מיוחד במקרה של מוות עקב ניתוח"
D15_AGE = "בתנאי שגיל המבוטח במועד פטירתו עלה על 21"
D15_SCOPE = ("שיפוי הוצאות ניתוח בבית חולים פרטי בישראל לפי סעיף 3: שכר מנתח הסכם – מלוא העלות לפי ההסכם; מנתח אחר – עד הסכום המקובל "
             "למנתחי הסכם; שכר רופא מרדים שבהסכם – מלוא העלות לפי ההסכם; רופא מרדים אחר – עד הסכום המקובל לרופא מרדים שבהסכם; הוצאות "
             "בית חולים בהסכם – מלוא העלות, בית חולים אחר – עד תקרת הסכום הקבוע בהסכם; התייעצות אחת לפני הניתוח ואחת אחריו עם מנתח "
             "ההסכם שמבצע אותו – מלוא העלות לפי ההסכם; אח/ות פרטי/ת – עד 500 ₪ ליום, עד 8 ימים; בדיקה פתולוגית – מלוא העלות; שתל – עד "
             "20,000 ₪; פיזיותרפיה – עד 1,000 ₪ בתוך 90 ימים מהניתוח; הסעה באמבולנס – עד תעריף מגן דוד אדום. בנוסף: החלמה לאחר ניתוח לב "
             "או מוח – עד 500 ₪ ליום, עד 7 ימים (סעיף 4); תשלום מיוחד במוות עקב ניתוח אלקטיבי – 80,000 ₪, " + D15_AGE + " (סעיף 5); "
             "פיצוי באשפוז כתוצאה ממחלה או תאונה (סעיף 6); 50% משכר מנתח ההסכם בניתוח אלקטיבי ללא מעורבות החברה (סעיף 7); טיפולים "
             "מחליפי ניתוח בישראל – עד 200,000 ₪.")
D15_SCOPE_PTS = ["שכר מנתח הסכם – מלוא העלות לפי ההסכם", "מנתח אחר – עד הסכום המקובל למנתחי הסכם",
                 "שכר רופא מרדים שבהסכם – מלוא העלות לפי ההסכם", "רופא מרדים אחר – עד הסכום המקובל לרופא מרדים שבהסכם",
                 "הוצאות בית חולים בהסכם – מלוא העלות; בית חולים אחר – עד תקרת ההסכם",
                 "התייעצות אחת לפני הניתוח ואחת אחריו עם מנתח ההסכם – מלוא העלות", "אח/ות פרטי/ת – עד 500 ₪ ליום, עד 8 ימים",
                 "בדיקה פתולוגית – מלוא העלות", "שתל – עד 20,000 ₪", "פיזיותרפיה – עד 1,000 ₪ בתוך 90 ימים",
                 "הסעה באמבולנס – עד תעריף מגן דוד אדום", "החלמה לאחר ניתוח לב או מוח – עד 500 ₪ ליום, עד 7 ימים",
                 "מוות עקב ניתוח אלקטיבי – 80,000 ₪ (גיל המבוטח במועד פטירתו מעל 21)", "פיצוי באשפוז כתוצאה ממחלה או תאונה",
                 "ניתוח אלקטיבי ללא מעורבות החברה – 50% משכר מנתח ההסכם", "טיפולים מחליפי ניתוח בישראל – עד 200,000 ₪"]
D15_BT = ("שיפוי: הוצאות הניתוח בפועל לפי סעיף 3 (מנתח ורופא מרדים, בית חולים, התייעצות לפני ואחרי הניתוח, אח/ות, בדיקה פתולוגית, שתל, "
          "פיזיותרפיה, אמבולנס) והחלמה לאחר ניתוח לב או מוח (סעיף 4); פיצוי חד-פעמי: מוות עקב ניתוח אלקטיבי – 80,000 ₪, " + D15_AGE +
          " (סעיף 5), אשפוז כתוצאה ממחלה או תאונה (סעיף 6), ניתוח אלקטיבי ללא מעורבות החברה – 50% משכר מנתח ההסכם (סעיף 7).")
D15_EXCL_PTS = [
    "מקרה ביטוח לפני תחילת הביטוח, בתקופת האכשרה או לאחר תום תקופת הביטוח",
    "אי שפיות, התאבדות או ניסיון לכך, פגיעה עצמית מכוונת", "אלכוהוליזם ושימוש בסמים (למעט לפי הוראת רופא)",
    "גלישה אווירית, ריחוף, צניחה, סקי, צלילה לעומק מעל 30 מטר, אופנוע שטח, טרקטורונים, סנפלינג, דאייה, טיפוס הרים, בנג'י וצייד",
    "טיסה בכלי טייס (למעט כלי טייס אזרחי בעל תעודת כשירות להובלת נוסעים)", "תסמונת הכשל החיסוני הנרכש (AIDS)",
    "טיפולים ובדיקות הקשורים בפריון ובעקרות", "לידה (למעט ניתוח קיסרי) וטיפולים בעובר", "הפסקת הריון שאינה מסיבה רפואית",
    "אשפוז עקב הריון וסיבוכיו", "שכר מיילדת או רופא בלידה", "ביקוע גרעיני, היתוך גרעיני או זיהום רדיואקטיבי",
    "השתתפות פעילה בפעולה מלחמתית", "השתתפות פעילה בהפיכה, מרד, פרעות ופעילות בלתי חוקית",
    "הפרעות נפש, מחלות נפש, טיפולים נפשיים ופסיכולוגיים", "ספורט מקצועני באגודות ספורט ומרוצים (למעט מרוץ רגלי)",
    "ניתוחים קוסמטיים או אסתטיים, לייזר לתיקון קוצר ראייה וקיצור קיבה (למעט קיצור קיבה מצורך רפואי שקבע רופא מומחה, שיקום שד "
    "לאחר כריתה ושיקום פנים)",
    "ניתוחי ברית מילה", "טיפולי שיניים, ניתוחי שיניים וחניכיים ושתלים דנטליים", "השתלת איברים וטיפולים מיוחדים בחו\"ל",
    "פעולה פולשנית לבדיקה, אבחון או דגימה (בדיקות מעבדה, מי שפיר, טיפולים אונקולוגיים, ניקורים)",
    "הזרקת חומרים רפואיים: טיפולים כימותרפיים, הזלפות, זריקות, שטיפות וטיפולים אונקולוגיים", "טיפול או ניתוח שמטרתו מניעת מחלה"]
FIXES[(15, "base.deductible_exists")] = {"answer": SCHEDULE_DEDUCTIBLE + ".", "pts": [SCHEDULE_DEDUCTIBLE], "sh_drop": ["has", "nums"],
                                         "why": "#11 d15 p.1 'השתתפות עצמית: כמפורט בדף פרטי הביטוח' - no amount, never inferred"}
FIXES[(15, "base.covered_scope")] = {"answer": D15_SCOPE, "quote": D15_P5_Q, "page": 5, "pages": [6, 7], "pts": D15_SCOPE_PTS,
                                     "why": "#11 d15 §3 p.5-6 cover table, §4-§7 p.7 (was the p.1 disclosure line)"}
FIXES[(15, "base.benefit_type")] = {"answer": D15_BT, "quote": D15_P5_Q, "page": 5, "pages": [7], "why": "#11 d15 §3 p.5, §4-§7 p.7"}
FIXES[(15, "surgeries.reimbursement_or_indemnity")] = {"quote": D15_P5_Q, "page": 5, "pages": [7], "why": "#11 d15 §3 p.5, §5-§7 p.7"}
FIXES[(15, "surgeries.provider_restrictions")] = {"quote": "מלוא העלות אך לא יותר מהסכום", "page": 5, "pages": [], "why": "#11 d15 §3 p.5"}
FIXES[(15, "base.insurance_amount_exists")] = {"quote": D15_P5_Q, "page": 5, "pages": [6, 7], "why": "#11 d15 §3 p.5-6"}
FIXES[(15, "base.insurance_amount_details")] = {
    "answer": [("- פיצוי מוות עקב ניתוח: 80,000 ש\"ח", "- פיצוי מוות עקב ניתוח אלקטיבי: 80,000 ש\"ח (" + D15_AGE + ")")],
    "quote": D15_P5_Q, "page": 5, "pages": [2, 6, 7], "why": "#11 d15 §3 p.5-6, §5 p.7 (age over 21); hospital days only on p.2"}
FIXES[(15, "base.cap_exists")] = {"answer": [("פיצוי מוות (80,000 ש\"ח)", "פיצוי מוות (80,000 ש\"ח, " + D15_AGE + ")")],
                                  "sh_nums": {"פיצוי מוות": "פיצוי מוות (גיל מעל 21)"},
                                  "quote": "השתתפות בעלות שתל", "page": 6, "pages": [2, 3, 5, 7],
                                  "why": "#11 d15 §3 p.6 (implant), p.2-3 table; §5 p.7 death only over age 21"}
FIXES[(15, "base.exclusions")] = {"page": 7, "pages": [8, 9], "pts": D15_EXCL_PTS,
                                  "why": "#11 d15 §8 p.7-9: every clause an explicit point (nuclear §8.2.10 p.8)"}
FIXES[(15, "base.covered_events")] = {
    "answer": [("ומוות כתוצאה מניתוח אלקטיבי במהלך הניתוח או תוך 7 ימים ממועד ביצועו.",
                "ומוות כתוצאה מניתוח אלקטיבי במהלך הניתוח או תוך 7 ימים ממועד ביצועו (80,000 ₪, " + D15_AGE + ").")],
    "pages": [7], "pts": {"replace": [("מוות מניתוח אלקטיבי במהלך הניתוח או תוך 7 ימים",
                                       "מוות מניתוח אלקטיבי במהלך הניתוח או תוך 7 ימים (80,000 ₪, גיל המבוטח מעל 21)")]},
    "why": "#11 d15 §5 p.7: the death payment only when the insured was over 21"}
FIXES[(15, "base.extensions_exist")] = {
    "answer": [("פיצוי במקרה מוות עקב ניתוח,", "פיצוי במקרה מוות עקב ניתוח אלקטיבי (80,000 ₪, " + D15_AGE + "),")],
    "quote": D15_P7_Q, "page": 7, "pages": [3],
    "pts": {"replace": [("פיצוי מוות עקב ניתוח", "פיצוי מוות עקב ניתוח – 80,000 ₪ (גיל המבוטח מעל 21)")]},
    "why": "#11 d15 §4-§7 p.7 (death payment age over 21), alternative treatments p.3"}
# #6 Clal 2909 (d10, client 2026-12-28): p.2 group 2 reads "פוליו, ניוון שרירים מסוג ALS, שיתוק (...), יתר לחץ דם ריאתי ראשוני, כוויות
# קשות, דלקת חיידקית של קרום המוח" (the PDF prints "כרום המוח" on the next line) - the list had a garbled "ניוון שרירים מסוג כרום" and
# lacked the two diseases; group 1's transplant list prints "לב-ריאות" too. 33 events, as the covered-events summary.
D10_G1 = ("השתלת איברים (לב, ריאה, כליה, לבלב, כבד)", "השתלת איברים (לב, ריאה, לב-ריאות, כליה, לבלב, כבד)")
D10_G2 = ("שיתוק (פרפלגיה, קוודריפלגיה), ALS, פוליו, ניוון שרירים מסוג כרום, דלקת חיידקית",
          "פוליו, ניוון שרירים מסוג ALS, שיתוק (פרפלגיה, קוודריפלגיה), יתר לחץ דם ריאתי ראשוני, כוויות קשות, דלקת חיידקית")
D10_Q = ("קבוצה ראשונה מחלת כבד סופנית (שחמת), אי ספיקת כבד פולמיננטית, אי ספיקת כליות סופנית, מחלת ריאות חסימתית כרונית, השתלת "
         "איברים (לב, ריאה, לב-ריאות, כליה, לבלב, כבד) קבוצה שניה איבוד גפיים, אילמות (אובדן דיבור), צפדת (טטנוס), טרשת נפוצה, תשישות "
         "נפש, פגיעה מוחית מתאונה, פרקינסון, חירשות, עיוורון, פוליו, ניוון שרירים מסוג ALS, שיתוק (פרפלגיה, קוודריפליה), יתר לחץ דם "
         "ריאתי ראשוני, כוויות קשות, דלקת חיידקית של כרום המוח, דלקת מוח, תרדמת קבוצה שלישית אוטם חמור בשריר הלב, ניתוח מעקפי לב, "
         "ניתוח לב פתוח להחלפה או לתיקון מסתמי לב, קרדיומיופטיה, ניתוח אבי העורקים, שבץ מוחי, סוכרת נעורים (למבוטח שמקרה הביטוח אירע "
         "לו לפני גיל 21) קבוצה רביעית סרטן, אנמיה אפלסטית חמורה, השתלת מוח עצמות, גידול שפיר של המוח")
FIXES[(10, "critical_illness.full_event_list")] = {
    "answer": [D10_G1, D10_G2], "quote": D10_Q, "page": 2,
    "pts": {"replace": [("קבוצה ראשונה: מחלת כבד סופנית, אי ספיקת כבד פולמיננטית, אי ספיקת כליות סופנית, מחלת ריאות חסימתית כרונית, "
                         "השתלת איברים (לב, ריאה, כליה, לבלב, כבד)",
                         "קבוצה ראשונה: מחלת כבד סופנית, אי ספיקת כבד פולמיננטית, אי ספיקת כליות סופנית, מחלת ריאות חסימתית כרונית, "
                         "השתלת איברים (לב, ריאה, לב-ריאות, כליה, לבלב, כבד)"),
                        ("קבוצה שניה: איבוד גפיים, אילמות, צפדת, טרשת נפוצה, תשישות נפש, פגיעה מוחית מתאונה, פרקינסון, חירשות, עיוורון, "
                         "שיתוק (פרפלגיה, קוודריפלגיה), ALS, פוליו, ניוון שרירים מסוג כרום, דלקת חיידקית של קרום המוח, דלקת מוח, תרדמת",
                         "קבוצה שניה: איבוד גפיים, אילמות, צפדת, טרשת נפוצה, תשישות נפש, פגיעה מוחית מתאונה, פרקינסון, חירשות, עיוורון, "
                         "פוליו, ניוון שרירים מסוג ALS, שיתוק (פרפלגיה, קוודריפלגיה), יתר לחץ דם ריאתי ראשוני, כוויות קשות, דלקת חיידקית "
                         "של קרום המוח, דלקת מוח, תרדמת")]},
    "why": "#6 d10 p.2 group 2: garbled 'ניוון שרירים מסוג כרום' -> 'ניוון שרירים מסוג ALS'; added יתר לחץ דם ריאתי ראשוני, כוויות קשות; "
           "group 1 לב-ריאות"}
FIXES[(51, "base.deductible_exists")] ={"page": 3, "pages": [5], "why": "quote (the plan title) on p.3, §3 payment on p.5"}
# the aesthetic carve-outs stated as exceptions to exceptions too (Harel 514 §6.3, Direct 202/01 / 201/01 §7.3, Menorah 708 §9.3)
for _i in (52, 53, 57, 60):
    FIXES[(_i, "base.exceptions_to_exceptions")] = {"answer": lambda t: (t.rstrip() + "\n" + _CARVE_SENT) if "בריאטרי" not in t else t,
                                                    "pts": {"add": _CARVE_PTS}, "why": "aesthetic carve-outs (breast reconstruction, bariatric) as exceptions"}


def _insert_after_first_line(t: str, extra: str) -> str:
    if extra.strip() in t:
        return t
    head, sep, rest = t.partition("\n")
    return head.rstrip() + extra + sep + rest


def _new_text(fix, old: str) -> str:
    a = fix.get("answer")
    if a is None:
        return old
    if isinstance(a, str):
        return a
    if callable(a):
        return a(old)
    t = old
    for o, n in a:
        if n in t:  # applied by an earlier run
            continue
        if o not in t:
            raise SystemExit(f"text not found: {o[:60]!r}")
        t = t.replace(o, n, 1)
    return t


def _new_pts(fix, pts: list[str] | None) -> list[str] | None:
    p = fix.get("pts")
    if p is None:
        return None
    if isinstance(p, list):
        return p
    pts = list(pts or [])
    for o, n in p.get("replace", []):
        if n in pts and o not in pts:  # applied by an earlier run
            continue
        if o not in pts:
            raise SystemExit(f"point not found: {o!r}")
        pts[pts.index(o)] = n
    pts = [x for x in pts if x not in p.get("drop", [])]
    if "add_after" in p:
        o, n = p["add_after"]
        if n not in pts:
            pts.insert(pts.index(o) + 1, n)
    pts = [x for x in p.get("prepend", []) if x not in pts] + pts + [x for x in p.get("add", []) if x not in pts]
    return pts


def citation_fixes(docs, skip: set) -> dict:
    """(doc index, question) -> (page, pages) for every answer check 23 flags."""
    out = {}
    for i, d in enumerate(docs):
        src = Q.src_of(docs, i, Q.DEFAULT_PDFS)
        if not src:
            continue
        for q, cited, off in G.citation_misses(d, src):
            if (i, q) in skip:
                continue
            a = d["qa"][q]
            primary, extra = cited[0], set(cited[1:])
            from core.questions.evidence_page import disclosure_pages, toc_pages  # noqa: PLC0415
            toc, disc = toc_pages(list(src.pages)), disclosure_pages(list(src.pages))
            segs = [x.strip() for x in re.split(r"\s*[;\n]\s*|(?<!\d)\.(?!\d)\s*", a[1]) if len(x.strip()) >= 8]
            located = [pg for x in segs if (pg := G.segment_pages(src, x, toc, disc))]
            if not any(primary in pg for pg in located):
                count = {}
                for pg in located:
                    for p in pg:
                        count[p] = count.get(p, 0) + 1
                best = max(sorted(count), key=lambda p: count[p])
                if a[2] and locate_page(a[2], list(src.pages)) == best and best not in disc:
                    if moved_page(primary, a[2], list(src.pages)) is None:
                        extra.add(primary)  # the quote stands on the old page too
                    primary = best
            chosen = {primary} | extra
            located += [set(where) for _t, where in off if where]  # a figure of a term answer printed only on another page
            for pg in located:
                if not pg & chosen:
                    near = min(sorted(pg), key=lambda p: abs(p - primary))
                    chosen.add(near)
                    extra.add(near)
            out[(i, q)] = (primary, sorted(extra - {primary}))
    return out


def main() -> None:
    dry = "--dry-run" in sys.argv
    html = (ROOT / "frontend" / "public" / "review.html").read_text(encoding="utf-8")
    docs = json.loads(re.search(r"^const DATA = (.*);$", html, re.M).group(1))["docs"]
    cond = json.loads(_CONDENSED_FILE.read_text(encoding="utf-8"))
    ok = cond["ok"]
    texts = {} if "--citations-only" in sys.argv else FIXES
    cites = citation_fixes(docs, set(texts))
    rec = {"note": f"{TAG}. Built by scripts/build_grounding_fixes.py.", "qa": []}
    old_rec = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"qa": []}
    with session_scope() as s:
        for (i, q) in sorted(set(texts) | set(cites)):
            d = docs[i]
            r = s.scalars(select(DocumentQuestionAnswer).where(DocumentQuestionAnswer.document_id == d["id"],
                                                               DocumentQuestionAnswer.question_id == q)).one_or_none()
            if r is None or not r.answer_text:
                print("no DB answer:", i, q)
                continue
            raw = r.raw_response if isinstance(r.raw_response, dict) else {}
            fix = texts.get((i, q), {})
            new = _new_text(fix, r.answer_text)
            page, pages = fix.get("page", r.evidence_page), fix.get("pages", raw.get("pages"))
            if fix and "pages" in fix and fix["pages"] and raw.get("pages"):
                pages = sorted(set(raw["pages"]) | set(fix["pages"]))
            if (i, q) in cites:
                page, more = cites[(i, q)]
                pages = sorted(set(pages or []) | set(more))
            old_note = raw.get("manual_fix") or ""
            why = fix.get("why") or "cited pages hold the answer's segments (check 23)"
            note = (old_note.split(" | " + TAG)[0] + " | " if old_note else "") + f"{TAG}: {why}"
            e = {"document_id": d["id"], "question_id": q, "question_scope": r.question_scope, "status": r.status, "answer_text": new,
                 "evidence_text": fix.get("quote", r.evidence_text), "evidence_page": page, "pages": [p for p in (pages or []) if p != page],
                 "why": note}
            rec["qa"].append(e)
            new_pts = _new_pts(fix, (ok.get(_sha(_display(r.answer_text))) or {}).get("pts"))
            if new_pts is not None or new != r.answer_text or "sh_nums" in fix:
                h = _sha(_display(new))
                entry = dict(ok.get(_sha(_display(r.answer_text))) or {})
                if new_pts is not None:
                    entry["pts"] = new_pts
                for k in fix.get("sh_drop", []):
                    entry.pop(k, None)
                # relabel figures of the short form ({"פיצוי מוות": "פיצוי מוות (גיל מעל 21)"})
                if fix.get("sh_nums") and entry.get("nums"):
                    entry["nums"] = [{**n, "l": fix["sh_nums"].get(n.get("l"), n.get("l"))} for n in entry["nums"]]
                if entry:
                    ok[h] = entry
            print(i, d["co"], d["num"][:14], q, "p", r.evidence_page, "->", page, e["pages"], "text" if new != r.answer_text else "")
    # a re-run keeps the hand-written entries of an earlier run that this run does not rebuild
    keys = {(e["document_id"], e["question_id"]) for e in rec["qa"]}
    rec["qa"] += [e for e in old_rec["qa"] if (e["document_id"], e["question_id"]) not in keys]
    print(len(rec["qa"]), "entries")
    if not dry:
        OUT.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        _CONDENSED_FILE.write_text(json.dumps(cond, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
