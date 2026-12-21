# ריצה מחדש – סדר מדויק ובדיקות בכל שלב (נכתב 20.12.2026)

המסמך מתאר מה מריצים, באיזה סדר, ומה צריך לצאת בכל שלב לפני שממשיכים.
הוא נכתב אחרי שלושה סבבי בדיקה מול ה-PDF, שבהם התברר:
- רוב הנתונים (תשובות, פרופילים, טביעות אצבע ושופט) נבנו **לפני** תיקון חילוץ הטקסט, `1b2aa3f` מ-17.12.
- תיקון ידני מגן רק על השורה שתוקנה. כל השאר דורש ריצה מחדש.

כל פקודה רצה מתוך `insurance_ai_platform`:
- `PY=.venv/Scripts/python.exe`
- `export PYTHONIOENCODING=utf-8`

## 0. מה כבר בקוד (בלי עלות)
| דפוס (§9 בקובץ ההערות) | איפה בקוד |
|---|---|
| 2 – מקרה מלא אצל הצד השני הוצג "לא מכוסה" | שאלה חדשה `critical_illness.full_event_list`; השופט מקבל רשימות עד 2000 תווים (`_LONG_ANSWER_QUESTIONS`); כלל בפרומפט השופט |
| 3 – סרטן מוקדם "בנוסף" מול "מנוכה" | שאלה חדשה `critical_illness.partial_offset`; כלל בפרומפט התשובות ובפרומפט השופט |
| 4 – שיעורים שאוחדו לטווח | כלל בפרומפט התשובות (שיעור ותקרה לכל מצב) |
| 5, 11 – תקופות בטביעת אצבע | `core/fingerprint/builder.py`: תשובת "אין תקופת…" מבטלת את התקופה; מספר שהתשובה אומרת עליו "ולא תקופת X" לא נכנס |
| 6 – השתתפות עצמית שהיא בעצם כיסוי | כלל בפרומפט השופט |
| 7 – החזר אשפוז מול פיצוי יומי, בית חולים פרטי | כללים בשני הפרומפטים |
| 8 – חריג גרעיני בלבד ≠ חריג מלחמה | כללים בשני הפרומפטים |
| 9 – "למעט" = מכוסה | כלל בפרומפט התשובות |
| 10 – משכנתא: הפרש למוטב | כלל בפרומפט התשובות ובפרומפט השופט |
| 12 – גיל ביטוחי, הפחתה אוטומטית | כלל בפרומפט התשובות |
| 13 – סכום ליחידה ("1,500 ₪ לשלוש התייעצויות" במקום לכל התייעצות) | כלל בשני הפרומפטים |
| 14 – ניתוחים: משלים שב"ן מול מהשקל הראשון | שאלה חדשה `surgeries.shaban_layer`; כלל בפרומפט השופט |
| 15 – משכנתא: למי מיועד, מה משולם, מי מקבל את ההפרש | קטגוריה חדשה בבנק `life.mortgage_life`: `mortgage.payout_basis`, `mortgage.beneficiary_split`, `mortgage.target_population`; כלל בפרומפט השופט |
| 16 – משכנתא: רכיבי היתרה (פיגורים, עמלה) – "הבדל" כששני הצדדים כוללים אותם | כלל בפרומפט התשובות ובפרומפט השופט; `mortgage.payout_basis` |
| 17 – תקופת ביטוח ("15 שנה") שנכתבה כמגבלת גיל | כלל בפרומפט התשובות |
| תקופות "שנתיים ושישה חודשים", גיל כתקופה, קריסה על "85," | `parse_period_to_days` + בדיקות יחידה (חינמי, נכנס בשלב build_fingerprints) |
| 18 – PDF בשני טורים: טורים מעורבבים (החרגות הוצגו כמכוסות) | `reading_order.py`: קריאה טור אחר טור בעמוד עם שני טורי טקסט שווים, טבלאות לא נוגעות (חינמי, בשלב answer_question_bank) |
| 19 – תנאי מקרה שני מקוצרים / אכשרה מומצאת | שאלה חדשה `critical_illness.second_event_conditions`; כללים בשני הפרומפטים |
| 20 – אין שאלה על מבנה הפרמיה | שאלה חדשה `critical_illness.premium_structure` |
| 21 – חריג "השתתפות פעילה" הוצג כחריג מלחמה כללי | כללים בשני הפרומפטים |
| 22 – שופט כתב "אין" בניגוד לתשובה של אותו צד | כלל בפרומפט השופט |
| "אין" מול "לא מוזכר" | `is_both_absent_row` מוחק שורה ששני צדיה שליליים |
| ציטוט ישן ליד תשובה שתוקנה ידנית | `profile_builder`: תשובה עם `manual_fix` נשלחת לפרופיל בלי הציטוט הישן |

הבדיקות: `$PY -m pytest -q` (624 עוברות).

## 1. גיבוי
```
pg_dump ... > backup_before_rerun_<date>.sql        # או לפחות הטבלאות document_question_answers, document_canonical_profiles, document_fingerprints, document_matches
cp data/processed/review_dropped_verdicts.json data/processed/review_summary_points.json data/processed/review_condensed.json data/processed/backup_before_rerun/
git tag backup-before-rerun-<date>
```

## 2. תשובות לבנק השאלות (בתשלום – OpenAI batch)
```
$PY scripts/answer_question_bank.py --document-ids-file docs/review_page_ids_2026-12-20.txt --force
```
- הסקריפט מחלץ את הטקסט מחדש (`get_document_text`, עם תיקון סדר הספרות) ועונה על **כל** השאלות, כולל 2 החדשות.
- שורות שתוקנו ידנית (`raw_response.manual_fix`) **לא נדרסות**. תשובת המודל החדשה נשמרת לידן ב-`raw_response.latest_model_answer` (עם `answered_at`). כך אפשר לבדוק את המודל עצמו.
- **בדיקה:** `$PY scripts/eval_gold_set.py docs/gold_checks_2026-12-20.json --qa-source model --since <תאריך ההרצה>`
  - שורת MISSING עם "older than --since" פירושה שהמסמך לא נענה מחדש. אל תמשיך.
  - FAIL פירושו שהמודל עדיין טועה בדפוס הזה. רשום, ושקול כלל חד יותר לפני ריצה על כל הקורפוס.

## 3. פרופילים (בתשלום)
```
$PY scripts/build_canonical_profiles.py --document-ids-file docs/review_page_ids_2026-12-20.txt --force
```
הפרופיל נבנה מהתשובות. תשובות שתוקנו ידנית עוברות בלי הציטוט הישן. שדות החילוץ הישנים מסומנים בפרומפט "מקור משני".

## 4. טביעות אצבע (חינם) והחזרת תיקוני טביעות אצבע
```
$PY scripts/build_fingerprints.py --document-ids-file docs/review_page_ids_2026-12-20.txt --force
$PY scripts/reapply_manual_fixes.py docs/agent_audit_2026-12-20_fixes.json --only=qa,fingerprints
```
- **חובה** להחזיר את תיקוני טביעות האצבע לפני השופט, כי השופט רואה את טביעת האצבע.
- בדיקה מקדימה (20.12, על הנתונים הישנים): בנייה מחדש בלי ההחזרה משנה 5 מתוך 78.
  - 4 מהם תיקונים ידניים שהיו נמחקים.
  - כלל 4253 משתנה בגלל פרופיל ישן משובש ("90 חודשים"). אחרי שלב 3 זה אמור להיפתר.

## 5. שופט (בתשלום) – עם קובץ ביקורת
```
$PY scripts/match_documents_v2.py --document-ids-file docs/review_page_ids_2026-12-20.txt --audit-file data/processed/match_audit_rerun.json
```
- פרומפט השופט השתנה, ולכן המטמון לא עוזר: כל זוג נשפט מחדש.
- **אחרי השופט, לפני ההחזרה:** להריץ `export_review_data.py` לקובץ זמני ולבדוק אילו זוגות נעלמו. ב-21.12 כללים חדשים בפרומפט העלימו 53 זוגות נכונים.
  - אם התיקון הוא בקוד בלבד (`_derive_verdict`), מריצים שוב את אותה פקודה. כל הזוגות יוצאים מהמטמון ב-$0 ונגזרים מחדש.
  - אחרי כל הרצה כזו חוזרים לשלב 6. `match_documents_v2` דורס את שורות ההתאמה.
- **בדיקה – לפני שמחזירים תיקונים ידניים:**
  `$PY scripts/eval_gold_set.py docs/gold_checks_2026-12-20.json --qa-source model --matches data/processed/match_audit_rerun.json --json-out data/processed/gold_eval_rerun.json`
  - כך נמדד מה השופט עשה **בעצמו**, וזו התשובה לשאלה "האם הקוד באמת תיקן".
  - השוואה להרצה הקודמת: אותה פקודה עם `--matches db` על הגיבוי.

## 6. החזרת התיקונים הידניים והדחויים
```
$PY scripts/refresh_dropped_verdicts.py data/processed/match_audit_rerun.json --page-ids docs/review_page_ids_2026-12-20.txt
$PY scripts/reapply_manual_fixes.py docs/agent_audit_2026-12-20_fixes.json --only=matches,dropped
$PY scripts/eval_gold_set.py docs/gold_checks_2026-12-20.json --qa-source db --matches db
```
- בהרצה האחרונה (על ה-DB אחרי התיקון הידני) צריך לצאת **0 FAIL בזוגות שמסומנים `[HAND-FIXED PAIR]`**. כשל כזה פירושו שתיקון ידני ישן סותר עובדה שאומתה מאוחר יותר.
- כך נמצאו ותוקנו 20.12 ב"סבב 4": 8 זוגות שסבב 2 תיקן לפני שסבב 3 מצא את העובדה ההפוכה, ועוד 4 זוגות בדף עם אותן עובדות.
- **הערה:** שורות שתוקנו ידנית שומרות את הטקסט הידני, גם אם השופט החדש כתב טוב יותר. השוואה בין קובץ הביקורת לבין שורות הקובץ (שלב 5 מול שלב 6) מראה איפה אפשר לוותר על תיקון ידני.

## 7. דף הבדיקה
```
$PY scripts/export_review_data.py frontend/public/review.html          # בדוק בפלט: "-0 gone"; זוג שנעלם = השופט דחה זוג שהיה בדף
$PY scripts/check_review_page.py --cached-only --report data/processed/review_check_report.json   # בדיקת מספרים מול OCR (חינם)
$PY scripts/condense_review_texts.py frontend/public/review.html --dry  # כמה טקסטים חדשים צריכים קיצור
$PY scripts/split_review_summaries.py frontend/public/review.html --dry # כמה זוגות צריכים נקודות
```
- קיצור ונקודות בתשלום (בסביבות $1–$8, לפי כמות השינוי) עולים רק אחרי אישור.
- בלעדיהם הדף מציג את הטקסט המלא, ושום דבר לא שגוי.

## 8. פריסה
העתקה ל-`C:\Users\izik\Desktop\polydata-review\index.html` (וקובצי PDF חדשים אם יש), commit ו-push בשני המאגרים, ואימות ב-curl שהאתר החי מעודכן.

## עלות משוערת (לפי הריצה של 20.12 על אותם 78 מסמכים, כ-$25; פיילוט 21.12 בפועל כ-$20–$25 בלי קיצור ונקודות)
| שלב | הערכה |
|---|---|
| תשובות, כל השאלות, 78 מסמכים | $4–$8 |
| פרופילים, 78 | $1–$2 |
| שופט, כל הזוגות של 78 מסמכים | כ-$15 |
| קיצור ונקודות | $1–$8 |
| **סה"כ פיילוט** | **כ-$21–$33** |

ריצה על כל הקורפוס (6,233 מסמכים, כ-43,700 התאמות) עולה פי כמה עשרות. את ההערכה שלה כותבים רק אחרי הפיילוט, לפי העלות שנמדדה בפועל למסמך.

## מה **לא** עושים
- לא מריצים את `fix_r3.py` או קבצי תיקון ישנים מחדש. ההחזרה נעשית רק דרך `reapply_manual_fixes.py` וקובץ הרשומה.
- לא מחילים את `matches_superseded_by_rejudge`.
- לא מריצים קיצור, נקודות או שופט על כל הקורפוס בלי אישור ובלי תוצאות הפיילוט.
