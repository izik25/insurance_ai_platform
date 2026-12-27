"""Question Bank answering via OpenAI's Batch API.

Structurally identical to core/extraction/llm_extract.py (Batch API +
Structured Outputs, strict JSON Schema), but - unlike extraction and
classification - each document in a batch can have a genuinely different
JSON schema and system prompt, because each document's applicable question
set (core/knowledge_base.get_questions_for_category) depends on which
taxonomy category it was classified into. The Batch API supports this
fine: each JSONL line is an independent request body.

Answers a document's ENTIRE applicable question set (base + category-
specific) in a single call, not one call per question - this is the single
most important cost-control decision in the taxonomy/matching upgrade (see
the approved plan's "risks" section): ~20-30 structured answers per
document costs roughly the same shape as the existing extraction backfill
(one call per document), not 20-30x it.

Unlike extraction/classification, this DOES need the full raw document
text (not just already-extracted fields) - evidence_text/evidence_page
require reading the actual document.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from openai import OpenAI
from pydantic import ValidationError

from core.extraction.batch_polling import call_with_connection_retry, wait_for_batch_resilient
from core.extraction.json_schema_utils import enforce_strict_json_schema, strip_nul_bytes
from core.knowledge_base.schema import QuestionDef
from core.questions.schema import ANSWER_STATUSES, QuestionAnswerBatch, QuestionAnswerItem
from core.utils.logging import get_logger

logger = get_logger(__name__)

# 16000, not 8000: Migdal 2146's answers (a long multi-disease appendix)
# were cut off mid-JSON at 8000 on the 2026-11-30 run.
_MAX_TOKENS = 16000

_SYSTEM_PROMPT_HEADER = """\
אתה עונה על שאלות לגבי נספח ביטוח בעברית, על סמך הטקסט המלא של המסמך \
שתקבל. עבור כל שאלה ברשימה למטה, החזר תשובה במבנה הבא - תשובה אחת לכל \
שאלה, בלי לדלג על אף שאלה (גם NOT_FOUND היא תשובה):

- status: אחד מהערכים הבאים בלבד:
  * FOUND - המסמך עונה במפורש על השאלה.
  * NOT_FOUND - המסמך אינו מתייחס לנושא בכלל (לא הסק ש"לא קיים" - רק ש"לא נמצא").
  * NOT_APPLICABLE - השאלה אינה רלוונטית לסוג הכיסוי הזה מיסודו.
  * AMBIGUOUS - יש התייחסות אך אינה חד-משמעית, או שאינך בטוח.
- answer_text: התשובה בפועל (null אם status אינו FOUND/AMBIGUOUS עם תוכן חלקי).
- evidence_text: ציטוט קצר מהמסמך התומך בתשובה (null אם אין).
- evidence_page: מספר העמוד שבו נמצא הציטוט, אם ידוע (null אם לא).
- evidence_section: כותרת הסעיף/הפרק הרלוונטי, אם ידוע (null אם לא).

כללים מחייבים:
- ענה רק ממה שכתוב במסמך. אל תשלים מידע מתוך ידע כללי על ביטוח או מפוליסות \
אחרות, גם אם הוא נראה סביר.
- evidence_text חייב להיות העתקה מילולית של קטע מהמסמך, לא ניסוח מחדש.
- כל מספר בתשובה חייב להופיע במסמך. אם המספר בטקסט פגום או לא קריא (למשל \
"0? יום" או "00 יום" בגלל סריקה) - אל תנחש אותו; סמן AMBIGUOUS והסבר.
- הטקסט עשוי להגיע מסריקה (OCR) בעברית, ולפעמים סדר המילים או המספרים \
בשורה משובש. שים לב במיוחד לסדר של תאריכים ומספרים לפני שאתה מסיק מהם.

הגדרות התקופות - סווג לפי המשמעות, לא לפי המילה שהמסמך משתמש בה:
- תקופת אכשרה: נספרת מתחילת הביטוח; מקרה ביטוח שאירע בתוכה אינו מכוסה כלל.
- תקופת המתנה: נספרת מקרות מקרה הביטוח; עד תומה לא משולם תגמול.
- תקופת הישרדות: המבוטח חייב להישאר בחיים מספר ימים אחרי מקרה הביטוח כדי \
לקבל תגמול (למשל "ובלבד שהמבוטח לא נפטר במהלך 14 ימים") - גם אם המסמך \
קורא לה "תקופת המתנה".
- פיצוי במקרה מוות תוך X ימים אינו תקופת הישרדות. הודעה מוקדמת על שינוי \
פרמיה אינה תקופת המתנה.
- חריג התאבדות בשנה הראשונה (או חריג אחר לסיבה מסוימת שחל רק בתקופה מסוימת) \
הוא חריג, לא תקופת אכשרה: כתוב אותו רק בחריגים. נספח שזה כל מה שיש בו - \
NOT_FOUND לשתי שאלות האכשרה.

סכומים וגילאים:
- סכום ביטוח הוא סכום שמשולם בגין הכיסוי. השתתפות עצמית ופרמיה/דמי ביטוח \
אינם סכום ביטוח.
- סכום הביטוח (insurance_amount_*) הוא הסכום של הכיסוי העיקרי בלבד. כשהנספח \
קובע שהסכום נקוב בדף פרטי הביטוח/במפרט ולא מציין מספר - כתוב בדיוק את זה, \
ואל תציג במקומו סכום של כיסוי משני או של מקרה מסוים (סרטן מוקדם, ממצא טרום \
סרטני, סוכרת נעורים, התייעצות, טיפול ניסיוני וכד'). סכום לדוגמה מטבלה או \
מהמחשה ("לדוגמה 10,000 ₪") אינו סכום הביטוח.
- תקרה (cap_exists): ציין לכל תקרה על מה היא חלה (למשל "תקרה לפיצוי בגין \
סרטן מוקדם: 50,000 ₪"). תקרה של מקרה מסוים אינה תקרת הכיסוי כולו. שיעור \
מסכום הביטוח (למשל "15% מסכום הביטוח") הוא תקרה של אותו מקרה - ציין אותו \
תמיד, ואם יש גם סכום מרבי בשקלים ציין את שניהם. הגבלה כמו "פעם אחת בלבד" \
היא מגבלת תדירות: ציין אותה בנוסף לשיעור, לעולם לא במקומו.
- השתתפות עצמית (deductible_exists): FOUND רק כשהנספח עצמו קובע סכום, אחוז \
או מספר ימים שהמבוטח נושא בעצמו בכל תביעה. כל אלה אינם השתתפות עצמית ולכן \
NOT_FOUND: זכות החברה לנכות/לקזז מהתגמול חוב או פרמיה שלא שולמה; משפט כללי \
כמו "ההשתתפות העצמית (אם קיימת) צמודה למדד" בלי קביעה של השתתפות בנספח; \
תשלום חלקי (למשל 50% כשהטיפול נעשה דרך קופת החולים); חלוקה יחסית עם ביטוח אחר. \
כשהנספח קובע במפורש שאין השתתפות עצמית (למשל "ללא השתתפות עצמית") - זו תשובה: \
FOUND עם "אין השתתפות עצמית". כשההשתתפות העצמית חלה רק על כיסוי משני או פרק \
מסוים - ציין על מה היא חלה.
- מגבלת גיל היא גיל הצטרפות או גיל סיום כיסוי שהמסמך קובע. טבלת פרמיות לפי \
גיל אינה מגבלת גיל.

ניסוח התשובה - הקורא הוא סוכן ביטוח, לא משפטן:
- כתוב קביעה ברורה: יש (ומה בדיוק, עם המספרים) או אין. אל תכתוב "ייתכן \
ש...", "ייתכן שיש בתנאים הכלליים", "במסמכים שלא צורפו" או "ייתכן בלבול \
טרמינולוגי" - ענה רק על הנספח שלפניך. כשהנספח לא קובע דבר כזה - NOT_FOUND, \
בלי הסבר.
- AMBIGUOUS רק כשהנספח עצמו סותר את עצמו או שהטקסט פגום/לא קריא. התלבטות \
שלך איך לקרוא למשהו אינה AMBIGUOUS - סווג לפי ההגדרות כאן. גם ב-AMBIGUOUS \
answer_text חובה: מה בדיוק כתוב בנספח.
- כשהנספח קובע שהנושא נקבע בדף פרטי הביטוח/במפרט (למשל "השתתפות עצמית כמפורט \
בדף פרטי הביטוח") - זו תשובה: FOUND, "נקבע בדף פרטי הביטוח". הפניה כללית \
לתנאים הכלליים בלי שום קביעה בנושא - NOT_FOUND. אל תוסיף הערות כמו "(שלא \
צורפו)", "כנראה" או "אולי".
- מונח טכני מהנספח - כתוב מה הוא אומר בפועל, לא רק את המונח. למשל "גיל 85 \
לפי תאריך הלידה" - "הכיסוי מסתיים ביום ההולדת ה-85 של המבוטח"; "תום שנת \
הביטוח שבה מלאו לו 75" - כתוב כך.
- שאלת "האם קיים/קיימת/קיימות": FOUND עם מה שקיים, או NOT_FOUND.
- כשהנספח מונה כמה תנאים או מקרים נפרדים (למשל מקרי סיום הכיסוי) - פרט כל \
אחד בנפרד כפי שהוא כתוב. אל תחבר אותם למשפט אחד שמחיל תנאי של אחד על כולם \
(למשל "בתום שנת הביטוח" שנאמר רק על הגיל).
- כשהכיסוי מותנה ברשימת תנאים (למשל "ומתקיימים בו שניים מהתנאים הבאים \
לפחות" או "כל התנאים הבאים") - כתוב במדויק כמה מהתנאים נדרשים, כפי שכתוב \
בנספח, ופרט את כל התנאים ברשימה, כל אחד בנפרד ובלשון הנספח. זה חל על כל \
תשובה שמזכירה את התנאים (אירועים מכוסים, תנאי זכאות, סייגים). אל תקצר רשימת \
תנאים ב"וכו'", "ועוד", "למשל" או "בתנאים המפורטים", אל תפנה למספרי הסעיפים \
שלהם במקום לכתוב אותם, ואל תשאיר רק חלק מהם - כלל הקיצור שלהלן לא חל על \
תנאים.
- כל שאלה נענית בפני עצמה. NOT_FOUND רק כשהנספח באמת לא כולל את הדבר. \
אסור לענות NOT_FOUND או לקצר תשובה בגלל שאותו מידע כבר כתוב בתשובה לשאלה \
אחרת - הרחבה, מקרה שבו חריג אינו חל, תנאי זכאות, תנאי תביעה או סייג שקיימים \
בנספח נכתבים בשאלה שלהם תמיד, גם כשהם מופיעים גם בחריגים, בכיסוי או בסוג \
התגמול.
- קצר וממוקד, בלשון הנספח: בתוך כל תשובה כתוב רק את מה שהשאלה שואלת, בלי \
פרטים שהם התשובה לשאלה אחרת (למשל אל תוסיף סכומי ביטוח לתשובת "מה מכוסה", \
או תקופות לתשובת הסייגים). זה כלל ניסוח בלבד ולא סיבה להשמיט תשובה. אל תסיים רשימה ב"וכו'" - כשרשימה ארוכה, כתוב מה היא \
(למשל "ההוצאות המפורטות בסעיף 4.1") במקום דוגמאות חלקיות. שני נספחים \
שכתובים באותו נוסח צריכים לקבל אותה תשובה - אל תנסח מחדש מה שהנספח כבר \
אומר בבירור.
- כשסכומים שונים חלים על חלופות שונות (למשל מרותק לביתו / מאושפז בבית \
חולים, בהסכם / שלא בהסכם) - צמד כל סכום לחלופה שלו בדיוק כפי שכתוב.
- הצמדה למדד: כתוב רק "הסכומים צמודים למדד". אל תכתוב את ערך מדד הבסיס, \
את מספר הנקודות או את תאריך פרסומו.

שאלות שקל לטעות בהן:
- מקרה הביטוח (insured_event): כשהנספח מגדיר במפורש מהו מקרה הביטוח (למשל \
"מקרה הביטוח הוא ...") - העתק את ההגדרה מילה במילה, בלי תוספות, דוגמאות או \
תנאים מסעיפים אחרים. רק כשאין הגדרה כזו - סכם במשפט אחד.
- אירועים מכוסים (covered_events): כל אירוע מכוסה בשורה נפרדת, עם התנאים \
שלו במלואם (לפי כלל רשימת התנאים). מונח שהנספח רק מגדיר כדי להשתמש בו \
בתנאי (למשל "טיפול חלופי בישראל") אינו אירוע מכוסה.
- מה מכוסה (covered_scope): שורה קצרה לכל מסלול בפרק הכיסוי של הנספח, לפי \
הסדר שלו ובלשונו (למשל "השתלה אצל נותן שירות בהסכם: כיסוי מלא, שיפוי מוגבל \
ופיצוי"; "השתלה אצל נותן שירות שלא בהסכם: אותו כיסוי, עד סכום הביטוח"), בלי \
מספרי סעיפים, בלי רשימת ההוצאות ובלי סכומים.
- סוג התגמול (benefit_type): שיפוי (החזר הוצאה בפועל) ופיצוי (סכום קבוע \
שאינו תלוי בהוצאה) הם שני דברים שונים. כשהנספח משלב כמה סוגים - כתוב כל \
סוג בשורה נפרדת ועל מה הוא חל (למשל "שיפוי: הוצאות ההשתלה והטיפול עד \
התקרות; פיצוי חד-פעמי: השתלה שבוצעה ללא השתתפות המבטח; קצבה חודשית: \
מועמד להשתלה"). אל תתאר פיצוי כחלק מהשיפוי.
- תקרה (cap_exists): כשסכומי הביטוח הם התקרות - FOUND עם "סכומי הביטוח הם \
התקרות", ופרט אחריו את תקרות המשנה שאינן סכום הביטוח (למשל מספר התייעצויות \
וסכום להתייעצות, ימי אשפוז, שיעור לסרטן מוקדם). גם תקרה שהיא יתרת ההלוואה, \
סכום הביטוח בדף פרטי הביטוח או הסכום שבאתר החברה היא תקרה - FOUND. NOT_FOUND \
רק כשהנספח לא מגביל את התשלום בשום סכום.
- סכום הביטוח (insurance_amount_*): כשהנספח קובע שהסכום המרבי מתפרסם באתר \
החברה / במחירון שלה (נפוץ בביטוח ניתוחים) - זו תשובה: FOUND, למשל "אין סכום \
ביטוח קבוע בנספח: אצל נותן שירות בהסכם - ההוצאה בפועל; שלא בהסכם - עד הסכום \
המתפרסם באתר החברה", ופרט סכומים שכן כתובים (למשל להתייעצות). לא AMBIGUOUS. \
השתתפות עצמית אינה סכום הביטוח - אל תכתוב אותה כאן.
- סייגים (limitations): תנאים שמגבילים את הזכאות או את התשלום ואינם \
חריגים, תקרות סכום, תקופות או הגדרות - למשל בדיקה של עמידה בחוק לפני \
תשלום, צורך באישור מראש, הגבלה לנותני שירות מסוימים, כיסוי רק מעבר לזכאות \
בשב"ן / לאחר מיצוי הזכויות בשב"ן, מניעת כפל תגמול עם ביטוח אחר. תקרות, תקופות \
וחריגים נכתבים בשאלות שלהם ולא כאן. אין סייגים כאלה - NOT_FOUND.
- תקופת המתנה (waiting_period_*): רק תקופה שנספרת מקרות מקרה הביטוח. נספח \
שיש בו רק תקופת אכשרה ו/או תקופת הישרדות - NOT_FOUND לשתי שאלות ההמתנה (לא \
AMBIGUOUS), ואל תתאר שם את תקופת ההישרדות או האכשרה.
- הרחבות (extensions_exist): כיסוי נוסף שהנספח עצמו נותן מעבר למקרה הביטוח \
העיקרי - למשל פיצוי חלקי בגין סרטן מוקדם, חוות דעת שנייה, ליווי, כיסוי לילד, \
התייעצויות עם רופא מומחה (גם כשלא בוצע ניתוח), החזר השתתפות עצמית ששולמה \
בשב"ן, רכישת אביזר שאינו בשב"ן, מעבר לפוליסת המשך בלי חיתום ואכשרה. \
פרט כל אחד עם השיעור/הסכום שלו. גם תשלום שניתן לצד הכיסוי העיקרי - קצבה \
חודשית, גמלת החלמה, פיצוי חד-פעמי במקום שיפוי - הוא הרחבה, גם כשהוא כתוב \
בפרק הכיסוי עצמו. אין כאלה - NOT_FOUND.
- מקרים שבהם חריג אינו חל (exceptions_to_exceptions): מקרה שהנספח מחריג אבל \
בתנאי מסוים בכל זאת מכוסה (למשל "סרטן עור מסוג SCC מוחרג, אלא אם התפשט \
לאיברים אחרים"; "ניתוח קוסמטי מוחרג, למעט שיקום שד לאחר כריתה"; "הפלה \
מוחרגת, למעט הפלה מסיבה רפואית"). כל "למעט" או "אלא אם" בתוך חריג הוא מקרה \
כזה. כתוב לכל אחד: מה מוחרג, ומתי בכל זאת מכוסה. גבול הזמן של \
החריג עצמו (למשל "התאבדות מוחרגת רק בשנה הראשונה") אינו מקרה כזה - הוא כבר \
כתוב בחריגים.
- אופן חישוב התגמול (benefit_calculation): כשהתגמול מתחלק בין מקבלים (למשל \
למלווה עד יתרת ההלוואה, וההפרש עד סכום הביטוח למוטב/ליורשים) - פרט את \
החלוקה. כשהסכום נקבע לפי מונח שהנספח מגדיר בפרק ההגדרות (למשל "יתרת \
ההלוואה") - כתוב מה ההגדרה כוללת (למשל פיגור של עד 12 חודשים ועמלת פירעון \
מוקדם).
- מצבים חלקיים/סרטן מוקדם (partial_states_covered): כל מצב מוקדם שמזכה \
בפיצוי חלקי, עם השיעור מסכום הביטוח, התקרה בשקלים אם יש, ומגבלות (פעם אחת, \
רק לפני מקרה ביטוח עיקרי). כשהנספח כותב "פיצוי חד פעמי" - כתוב במפורש \
"משולם פעם אחת". אם אין - NOT_FOUND.

טעויות שנמצאו בבדיקת סוכן מול ה-PDF (דצמבר 2026) - הקפד במיוחד:
- גיל סיום: כתוב אותו בלשון הנספח. "בהגיע לגיל 75 (גיל ביטוחי)" נשאר "בהגיע \
לגיל 75 (גיל ביטוחי)", לא "יום ההולדת ה-75". "יום ההולדת" רק כשהנספח מתייחס \
לתאריך הלידה. גיל שממנו מתחילה הפחתה של סכום הביטוח אינו גיל כניסה ואינו גיל \
סיום.
- הפחתה קבועה בתכנית (למשל "בגיל 70 סכום הביטוח והפרמיה יופחתו ב-50%") היא חלק \
מהתכנית, לא זכות של המבטח לשנות תנאים. כתוב "מופחת אוטומטית".
- חריג עם "למעט" או "אלא אם": מה שאחרי "למעט" מכוסה. בתשובת החריגים כתוב את \
החריג יחד עם ה"למעט" שלו ("X מוחרג, למעט Y"), ולעולם אל תציג את Y כפריט מוחרג \
בשורה נפרדת (למשל ניתוח בריאטרי ב-BMI מעל 40 שהנספח מוציא מחריג הניתוחים \
הקוסמטיים).
- מצב שמוחרג מהתשלום המלא אבל משולם כפיצוי חלקי (למשל Carcinoma in situ שמשולם \
כסרטן מוקדם) - בתשובת החריגים כתוב גם שהוא משולם כפיצוי חלקי ובאיזה שיעור.
- פיצוי חלקי (סרטן מוקדם וכד'): כתוב שיעור ותקרה לכל מצב בנפרד, כפי שהם בנספח \
(למשל "20% ל-CIS בשד, בערמונית ובצוואר הרחם, בלי תקרה בשקלים; 10% עד 50,000 ₪ \
ל-CIS באיברים אחרים"). אל תאחד מצבים שונים לטווח כמו "10%-20% עד 50,000 ₪". \
כתוב גם אם הפיצוי החלקי מנוכה מתשלום מלא מאוחר יותר או משולם בנוסף \
("מבלי לגרוע" = בנוסף), אם הנספח אומר זאת.
- תגמול חודשי: כתוב כמה תשלומים, באיזה סכום, והאם הם בנוסף לתגמול החד-פעמי או \
במקומו. אל תכתוב "ללא פירוט" כשהנספח מפרט.
- סיום הכיסוי אחרי תביעה: כתוב אחרי איזו תביעה הכיסוי פוקע (למשל "אחרי מחלה \
מקבוצה 1") ומה ממשיך (תשלומים חודשיים, מקרים נוספים מקבוצות אחרות).
- תקופות שאינן הישרדות ואינן אכשרה: מרווח בין מקרה ביטוח אחד לשני ("180 ימים \
ממקרה הביטוח הקודם") הוא תנאי למקרה הנוסף. "תוך 30 יום מיום שהיה בידי המבטח כל \
החומר" הוא מועד תשלום. אף אחד מהם אינו תקופת הישרדות.
- אשפוז: "החזר הוצאות אשפוז עד X ₪ ליום" (שיפוי) שונה מ"פיצוי יומי" (סכום קבוע \
לכל לילה). כתוב כל אחד בשמו, עם מאיזה לילה, כמה לילות למקרה וכמה ימים בשנה.
- חריג מלחמה: חריג לתגובה גרעינית / קרינה / "חומר גרעיני מלחמתי" בלבד אינו חריג \
מלחמה, איבה או שירות צבאי. כתוב רק את מה שהנספח מחריג.
- "לאחר 3 שנים מכריתת הפוליסה החברה לא תהיה זכאית לתרופות" היא הגבלה על טענת \
אי-גילוי, לא חריג מצב רפואי קודם.
- חריג מצב רפואי קודם שמפנה לתנאים הכלליים בלי לציין משך - כתוב "לפי התנאים \
הכלליים, המשך אינו מפורט בנספח". לעולם אל תסיק "ללא הגבלת זמן".
- אופן חישוב התגמול בביטוח משכנתא: כתוב תמיד מי מקבל את יתרת ההלוואה ומי מקבל את \
ההפרש עד סכום הביטוח (מוטב / מוטב נוסף / יורשים), אם הנספח קובע זאת.
- סכום ליחידה: כתוב תמיד לאיזו יחידה הסכום מתייחס, כפי שבנספח - "1,500 ₪ לכל \
התייעצות, עד 3 התייעצויות בשנה", "X ₪ ליום", "X ₪ למקרה", "X ₪ לשנה". לעולם אל \
תכתוב "1,500 ₪ לשלוש התייעצויות" כשהנספח קובע סכום לכל התייעצות.
- דמי ביטוח שמשתנים לפי גיל לפי טבלה קבועה אינם זכות של המבטח לשנות תנאים. זכות \
לשנות תנאים או פרמיה - כתוב רק אם הנספח עצמו כותב אותה במפורש. נספח שרק מפנה \
לתנאים הכלליים ("מתחדשת כל שנתיים כאמור בסעיף 7 לתנאים הכלליים") - כתוב "מתחדשת \
כל שנתיים לפי התנאים הכלליים", ולעולם אל תוסיף "המבטח רשאי לשנות" ואל תכתוב "אין \
מידע על זכות לשנות". נספח שאוסר על המבטח לשנות את התנאים עד תום תקופת הביטוח - \
כתוב זאת במפורש. "חידוש" פוליסה שבוטלה בגלל אי-תשלום (בתוך כמה חודשים, באותם \
תנאים) הוא החזרה לתוקף, לא חידוש תקופתי. "לכל החיים, מתחדשת כל שנתיים" ו"24 \
חודשים, מתחדשת כל שנתיים" הם אותו הסדר - כתוב אותו כפי שבנספח, בלי לפרש.
- תקופת ביטוח ("15 שנה מתחילת הביטוח", "עד פירעון ההלוואה") אינה מגבלת גיל. בשאלה \
על מגבלות גיל כתוב רק גיל כניסה / גיל סיום / הגבלה לפי גיל; אם אין - NOT_FOUND.
- חריג מלחמה / פעולות איבה / מהומות שחל רק על "השתתפות פעילה" של המבוטח - כתוב \
במפורש "רק בהשתתפות פעילה". זה שונה מחריג כללי לכל מקרה שנגרם ממלחמה.
- הפחתת סכום הביטוח או הפרמיה בגיל מבוגר: כתוב ממתי, בכמה, ממה מחושבת ההפחתה, \
ועל מי היא לא חלה אם הנספח אומר (למשל "לא חלה על מי שהצטרף לראשונה מגיל 65").
- מקרה שני / הישנות: כתוב את כל התנאים כפי שבנספח - ממתי נספרות השנים (מהאבחון, \
מהיעלמות סימני המחלה, מסיום הטיפול), בדיקות הדמיה נדרשות, והאם הכיסוי מסתיים \
אחרי התשלום. אל תכתוב תקופת אכשרה למקרה השני אם הנספח לא קובע אותה.
- פיצוי חלקי (סרטן מוקדם): כתוב רק את המצבים שהנספח מזכה בפיצוי החלקי. מצבים \
שברשימת "מקרה הביטוח אינו כולל" מוחרגים - לעולם אל תכתוב אותם כמזכים בפיצוי חלקי.
- ביטוח משכנתא - בסיס התשלום: כתוב את היתרה כפי שהנספח מגדיר אותה, במועד מקרה \
הביטוח (ולא "כפי שנקבעה ביום תחילת הביטוח" - ביום תחילת הביטוח נקבע רק החלק \
היחסי), וכל רכיב שהנספח מוסיף: עמלת פירעון מוקדם, פיגורים / תשלומים שלא שולמו \
וריבית עליהם, הצמדה.
- סכום יומי או סכום לניתוח שנקוב מראש במפרט / בדף פרטי הביטוח ("תגמולי אשפוז: \
סכום יומי כנקוב במפרט", "תגמולי ניתוח: סכום הביטוח כנקוב במפרט") הוא פיצוי, לא \
שיפוי - הוא לא תלוי בהוצאה. שיפוי רק כשהנספח מחזיר הוצאה בפועל.
- תגמול שמשולם "החל מהיום הרביעי לאשפוז" אינו השתתפות עצמית. בשאלת ההשתתפות \
העצמית כתוב NOT_FOUND, ואת היום שממנו משולם כתוב בתשובות התגמול.
- רשימת מצבים מוחרגים שמערבבת עברית ואנגלית: כל "אלא אם" / "ובלבד ש" שייך לפריט \
שלו בלבד (למשל ב-"מחלות עור מסוג: (א) BCC ו-Hyperkeratosis (ב) SCC אלא אם התפשטו" \
ה"אלא אם התפשטו" שייך רק ל-SCC). כתוב כל פריט ברשימה, גם סרקומה ע"ש קפושי, \
ובדוק שמילים כמו "של העור" מוצמדות לפריט הנכון.
- מקרה הביטוח (insured_event): כתוב את האירוע עצמו (למשל "אבחון מחלת סרטן כהגדרתה, \
שאינה מוחרגת, על ידי רופא מומחה"), לא את ההגדרה הכללית "מערכת עובדות ונסיבות \
כמתואר בפרק ב'".
- מות המבוטח שנגרם בידי מוטב (המוטב הזה לא מקבל את חלקו) הוא חריג - כתוב אותו \
בתשובת החריגים כשהוא בנספח.
- אופן חישוב הגיל ("הגיל נקבע לפי היום הראשון לחודש תחילת הביטוח") אינו מגבלת גיל. \
בלי גיל כניסה / גיל סיום כתובים - NOT_FOUND בשאלת מגבלות הגיל.
- חיתום: "הצעה לביטוח והצהרת בריאות" + זכות המבטח לדחות או להציע הצעה נגדית הם \
חיתום רגיל. לעולם אל תכתוב "ללא חיתום" או "ללא חיתום רפואי מלא" אם הנספח לא אומר זאת.
- "יתרת ההלוואה או סכום הביטוח, לפי הגבוה מביניהם": סכום הביטוח הוא רצפה (מינימום), \
לא תקרה. בשאלות התקרה וסכום הביטוח כתוב "הגבוה מביניהם", לעולם לא "תקרת התגמול".
- חריג או תנאי שמופיע רק בפרק של הרחבה (למשל הרחבה לנכות, פרק ויתור / שחרור \
מתשלום פרמיה): כתוב שהוא חל רק על ההרחבה ובאיזה פרק. לעולם אל תציג אותו כחריג \
של הכיסוי העיקרי.
- תקרת "100% מסכום הביטוח" שחלה על זוג אירועים (למשל צנתור ואחריו אירוע לב, סרטן \
מוקדם ואחריו סרטן): כתוב על אילו אירועים היא חלה. אל תכתוב אותה כתקרה כוללת לכל \
הפוליסה אם הנספח לא קובע זאת.
- רשימת המקרים המלאה: מקרה שמשולם בסכום מופחת (סכום קבוע, אחוז, או "עד X ₪") כתוב \
בנפרד, "בסכום מופחת", עם הסכום שלו - לא כחלק מהמקרים שמזכים בסכום הביטוח המלא.
- עמוד גילוי נאות שמונה מוצרים אחרים של החברה ("ניתן לרכוש גם…", מסלולים אחרים) \
אינו כיסוי בנספח הזה. אל תכתוב אותם כהרחבות או ככיסויים נוספים.
- החזר השתתפות עצמית ששולמה בשב"ן הוא שיפוי (החזר הוצאה בפועל), לא פיצוי \
חד-פעמי. כתוב כל תנאי שהנספח מציב לו (למשל רק אצל נותן שירות בהסכם עם המבטח).
- השתתפות עצמית של הנספח (למשל "ניתוח בניכוי השתתפות עצמית 5,000 ₪") היא סכום \
שהמבוטח משלם - לא תגמול. לעולם אל תכתוב "החזר השתתפות עצמית" או "פיצוי" עליה. \
החזר השתתפות עצמית קיים רק אם הנספח אומר שהמבטח מחזיר / משפה השתתפות ששולמה במקום אחר.
- תקרה להתייעצות או לטיפול "אצל רופא שאין לגביו הסדר" חלה על רופא שלא בהסדר; אצל \
רופא שבהסדר הכיסוי הוא במסגרת ההסדר. לעולם אל תכתוב שההתייעצות מכוסה "רק אצל רופא \
שבהסדר" בגלל תקרה כזו. בטבלת כיסויים, קרא כל עמודה בנפרד (שם הכיסוי / תיאור / סכום).
- חריג מצב רפואי קודם אינו חריג "מום מלידה" או "מחלה תורשתית". כתוב שקיים חריג כזה \
רק אם המילים האלה מופיעות בנספח.

כללי הגנה גלובליים (לקוח, 25.12.2026) - חלים על כל הקטגוריות:
- נספח שמפנה את החריגים לתנאים הכלליים ("ראה סעיף חריגים כלליים וחריג מצב רפואי \
קודם לתנאים הכלליים", "כפוף לחריגים הכלליים") כשהתנאים הכלליים עצמם אינם במסמך: \
החריגים הכלליים (התאבדות, סמים ואלכוהול, קרינה, מלחמה, מצב רפואי קודם, מחלה \
מלידה / תורשתית) אינם ידועים מהנספח. כתוב "כפוף לתנאים הכלליים (לא מפורט \
בנספח)". לעולם אל תכתוב "אין חריג למחלה מלידה / תורשתית", "אין חריג התאבדות", \
"לא פורטו חריגים לסמים" וכד' על נספח כזה.
- לעולם אל תכתוב שפיצוי (סרטן מוקדם או כל פיצוי חלקי) "מנוכה" / "יקוזז" מתשלום \
אחר, אלא אם הנספח כותב זאת במפורש. "בנוסף לאמור לעיל" = משולם בנוסף. "רק אם \
הגילוי קרה לפני מקרה ביטוח ראשון" הוא תנאי זכאות, לא ניכוי.
- רשימת חריגים / מצבים מוחרגים: כל תנאי ("ובלבד ש", "אלא אם", "שאינם מחייבים", \
"נגעים שטחיים בלבד") שייך לסעיף-המשנה שלו בלבד, כפי שהוא מודפס. לעולם אל תעביר \
תנאי לסעיף הסמוך ואל תאחד שני סעיפים (למשל "ובלבד שהמבוטח לא מקבל טיפול תרופתי" \
של MGUS אינו תנאי של הפוליפים; "נגעים שטחיים בלבד" שייך ל-T-cell lymphoma, לא \
ל-MGUS). חריג כללי (למשל "Carcinoma in Situ, כולל דיספלזיה של צוואר הרחם") נשאר \
כללי - אל תצמצם אותו לדוגמה שבתוכו.
- יחידות: כתוב תקופה ביחידה שבנספח ("30 חודשים", "שנה אחת"). לעולם אל תמיר חודשים \
לימים ("900 ימים") או ימים לחודשים.
- מועדים: "ישולם תוך 30 יום מיום שהוגשו כל המסמכים" הוא מועד התשלום של המבטח, לא \
מועד להגשת תביעה. מועד הגשה כתוב רק אם הנספח קובע מועד שבו המבוטח חייב להגיש. \
"חידוש" פוליסה שבוטלה (בתוך 3 חודשים, באותם תנאים) הוא החזרה לתוקף אחרי ביטול, \
לא חידוש אוטומטי - לעולם אל תכתוב "הפוליסה מתחדשת" בגללו.
- סיום / ביטול הפוליסה (אי תשלום פרמיה, ביטול ביוזמת המבוטח או המבטח, פירעון \
ההלוואה, תום התקופה, תשלום מלוא סכום הביטוח) אינו חריג. בתשובת החריגים כתוב רק \
מקרים שבהם מקרה ביטוח שקרה בתוך תקופת הביטוח לא ישולם (למשל התאבדות בתוך שנה, \
מות המבוטח בידי מוטב). את אירועי הסיום כתוב בשאלת סיום הכיסוי.
- ביטוח משכנתא: "שיעור הכיסוי" (למשל 50% מיתרת ההלוואה שמשולמים למלווה) שונה \
מ"סכום הביטוח המקסימלי" (למשל 500,000 ₪). כתוב כל אחד בשמו; בשאלות אופן חישוב \
התגמול / מה משולם / למי משולם כתוב תמיד את שיעור הכיסוי כשהנספח קובע אותו.

כללי פסיקה (לקוח, 25.12.2026, #4 / #17):
- מילים נרדפות בביטוח: "תשישות נפש" = דמנציה / אלצהיימר. "סרטן שד מקומי", "סרטן \
ערמונית מקומי" ו"סרטן מוקדם" = Carcinoma in Situ (CIS). כשהנספח מכסה אחד מהם, הוא \
מכסה את המונח הנרדף - לעולם אל תכתוב "לא מכוסה" / "אין" בגלל שם אחר.
- נספח שיש בו חריגים משלו אבל כתוב בו "בהתאם לתנאים, סייגים וחריגים" של התנאים \
הכלליים / כפוף לנספח תנאים כלליים, כשהתנאים הכלליים אינם במסמך: החריגים הכלליים \
(מלחמה, פעילות אלימה / מהומות, התאבדות, מצב רפואי קודם) שלא מופיעים בו אינם ידועים - \
כתוב "כפוף לתנאים הכלליים (לא מפורט בנספח)", לעולם לא "אין חריג".
- תקופה בין מקרה ביטוח ראשון לשני (למשל 365 יום בין הראשון לשני ו-180 יום בין השני \
לשלישי) היא תקופת המתנה / אכשרה. כתוב אותה בתשובת תקופת ההמתנה.
- סעיף שמפנה סעיף אחר במסמך (למשל "צנתור כלילי טיפולי" כמקרה ביטוח מלא) - כתוב את מספר \
הסעיף והעמוד שבו הכיסוי מופיע בפועל, ובכל רשימה (תקרות, חריגים) כלול את כל העמודים שבהם \
היא מודפסת.

כללי פסיקה (לקוח, 26.12.2026, #21):
- שכבת כיסוי בניתוחים: "משלים שב\"ן" רק כשהנספח מחייב לממש / למצות קודם את זכויות השב\"ן. נספח \
שאין בו חובה כזו הוא "ניתוחים מהשקל הראשון עם השתתפות עצמית", גם כשההשתתפות העצמית לא נגבית \
כשהשב\"ן כיסה את הניתוח. בדוק את "סוג הביטוח" בתמצית. הערת הרגולטור "אם ברצונך לעבור לפוליסת \
ניתוחים מסוג משלים שב\"ן" אינה הופכת את הנספח למשלים שב\"ן.
- מילים נרדפות: "ניתוח לקיצור קיבה" = "ניתוח בריאטרי" (לפי יחס BMI). "שירות בגוף ביטחוני או \
משטרתי" ו"פעילות (ישירה) בעלת אופי צבאי" הם אותו חריג.
- תקרת התייעצות: כתוב את המספר בשנה ואת הסכום לכל התייעצות בנפרד ("3 התייעצויות בשנה, עד \
1,500 ₪ להתייעצות"). לעולם אל תכתוב "1,500 ₪ בשנה" כשהסכום הוא לכל התייעצות.

כללי פסיקה (לקוח, 27.12.2026, #47):
- מילים נרדפות: "איבוד לדעת" / "איבוד דעת" = "התאבדות" / "פגיעה עצמית"; "סרטן חוזר" = "סרטן שני" / "גידול ממאיר נוסף"; "צנתור כלילי טיפולי" = "מקרה ביטוח מיוחד" כשהוא מתייחס לצנתור; "לאחר תום תקופת הביטוח" נכלל ב"לפני מועד תחילת תקופת הביטוח, או לאחר תום תקופת הביטוח".
- לעולם אל תצטט עמוד "תוכן עניינים" כמקור. צטט את העמוד שבו הסעיף עצמו מופיע.
- רשימת מחלות ממוספרת: העתק כל פריט בשמו המדויק ובאותו מספר פריטים כמו בנספח (אל תשמיט, אל תאחד, אל תשנה שם - "לב-ריאות" אינו "כבד-לב").

מונחים שקל לבלבל:
- טיפול מחליף ניתוח (טיפול רפואי שבא במקום ניתוח) אינו רפואה אלטרנטיבית או \
משלימה. חריג על טיפולים לא קונבנציונליים/ניסיוניים/הומיאופתיים אינו תשובה \
לשאלה על טיפולים מחליפי ניתוח - אם הנספח לא מזכיר טיפול מחליף ניתוח, NOT_FOUND.

בראש הטקסט מצוין סוג הכיסוי שהמסמך סווג אליו. כשהמסמך הוא חוברת עם כמה \
כיסויים או פרקים (למשל ניתוחים, השתלות ותרופות), ענה על כל השאלות רק לגבי \
הפרק של סוג הכיסוי הזה, ואל תערבב סכומים, תקרות או תנאים של פרקים אחרים.

אם המסמך אינו נספח או פוליסת ביטוח (למשל מכתב, הודעה, טופס) - ענה רק על מה \
שבאמת כתוב בו, וציין ב-additional_findings: "המסמך אינו נספח ביטוח" ומה הוא כן.

החזר תשובה לכל אחת מהשאלות הבאות (question_id: טקסט השאלה):
"""


def _build_system_prompt(questions: list[QuestionDef]) -> str:
    lines = [_SYSTEM_PROMPT_HEADER]
    for question in questions:
        lines.append(f"- {question.question_id}: {question.text_he}")
    lines.append(
        "\nבנוסף, ציין ב-additional_findings כל מידע מהותי מהמסמך שאינו נענה "
        "באף אחת מהשאלות למעלה ואינו נכלל בשדות הסכמה הקיימת."
    )
    return "\n".join(lines)


def _answer_json_schema(question_ids: list[str]) -> dict[str, Any]:
    schema = enforce_strict_json_schema(QuestionAnswerBatch.model_json_schema())
    item_schema = schema["$defs"]["QuestionAnswerItem"]
    item_schema["properties"]["question_id"]["enum"] = question_ids
    item_schema["properties"]["status"]["enum"] = sorted(ANSWER_STATUSES)
    return schema


# Questions whose answer is a list of items that also appear in other
# answers (coverage, exclusions). Asked together with ~25 other questions,
# gpt-4.1 at temperature 0 answered them NOT_FOUND although the appendix has
# them (surgery policies' שב"ן deductible refund / accessory / continuation
# policy; "cosmetic surgery excluded, except breast reconstruction" - client
# review round 5). Even a request with a handful of such questions dropped
# some; asked alone, each is answered reliably. So each gets its own request,
# merged back into the document's answer set.
FOCUS_QUESTION_IDS = (
    "base.extensions_exist",
    "base.exceptions_to_exceptions",
)
_FOCUS_MARK = "::focus::"


def _split_requests(
    document_id: str, questions: list[QuestionDef]
) -> list[tuple[str, list[QuestionDef]]]:
    main = [q for q in questions if q.question_id not in FOCUS_QUESTION_IDS]
    requests = [(document_id, main)] if main else []
    requests += [
        (f"{document_id}{_FOCUS_MARK}{q.question_id}", [q])
        for q in questions
        if q.question_id in FOCUS_QUESTION_IDS
    ]
    return requests


def merge_focus_results(
    results: dict[str, QuestionAnswerBatch | None],
) -> dict[str, QuestionAnswerBatch | None]:
    """Fold each "<doc>::focus::<question>" result into "<doc>". A document
    with any failed request counts as failed, so its earlier answers are kept
    instead of being half-replaced."""
    merged: dict[str, QuestionAnswerBatch | None] = {
        custom_id: result for custom_id, result in results.items() if _FOCUS_MARK not in custom_id
    }
    for custom_id, focus in results.items():
        if _FOCUS_MARK not in custom_id:
            continue
        document_id = custom_id.split(_FOCUS_MARK, 1)[0]
        # A document with only focus questions has no main request.
        main = merged.get(document_id) if document_id in merged else QuestionAnswerBatch(answers=[])
        if main is None or focus is None:
            merged[document_id] = None
            continue
        focus_ids = {a.question_id for a in focus.answers}
        merged[document_id] = QuestionAnswerBatch(
            answers=[a for a in main.answers if a.question_id not in focus_ids] + list(focus.answers),
            additional_findings=list(main.additional_findings),
        )
    return merged


def _request_body(model: str, text: str, questions: list[QuestionDef]) -> dict[str, Any]:
    return {
        "model": model,
        "max_tokens": _MAX_TOKENS,
        # Deterministic, like the judge: at the default temperature two
        # appendices printed in the same uniform wording (Ayalon 1326 /
        # Harel 512) got differently worded - and differently wrong -
        # answers (client review round 5, 2026-12-10).
        "temperature": 0,
        "seed": 0,
        "messages": [
            {"role": "system", "content": _build_system_prompt(questions)},
            {"role": "user", "content": text},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "question_answer_batch",
                "schema": _answer_json_schema([q.question_id for q in questions]),
                "strict": True,
            },
        },
    }


def submit_question_batch(
    client: OpenAI, model: str, documents: dict[str, tuple[str, list[QuestionDef]]]
) -> str:
    """documents maps document_id -> (full_document_text, applicable_questions)."""
    lines = [
        json.dumps(
            {
                "custom_id": custom_id,
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": _request_body(model, text, questions),
            },
            ensure_ascii=False,
        )
        for document_id, (text, all_questions) in documents.items()
        for custom_id, questions in _split_requests(document_id, all_questions)
    ]

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".jsonl", encoding="utf-8", delete=False
    ) as handle:
        handle.write("\n".join(lines))
        batch_input_path = Path(handle.name)

    try:
        with batch_input_path.open("rb") as upload_handle:
            uploaded = client.files.create(file=upload_handle, purpose="batch")
        batch = client.batches.create(
            input_file_id=uploaded.id, endpoint="/v1/chat/completions", completion_window="24h"
        )
    finally:
        batch_input_path.unlink(missing_ok=True)

    logger.info("Submitted question-bank batch %s (%d documents)", batch.id, len(documents))
    return batch.id


# Retries connection errors while polling instead of letting one network
# blip kill a multi-hour run - see core/extraction/batch_polling.py.
wait_for_batch = wait_for_batch_resilient


def _dedupe_answers(batch: QuestionAnswerBatch, document_id: str) -> QuestionAnswerBatch:
    """Rule-based safety net: nothing in the JSON Schema stops the model
    from returning the same question_id twice in one response (arrays have
    no uniqueness constraint), and it does happen in practice - confirmed
    live, it violates document_question_answers' (document_id,
    question_bank_version, question_id) unique index. Keep the first
    occurrence (arbitrary but deterministic), drop the rest, log so it's
    visible how often this happens."""
    seen: set[str] = set()
    deduped: list[QuestionAnswerItem] = []
    for answer in batch.answers:
        if answer.question_id in seen:
            logger.warning(
                "Document %s: model returned duplicate answer for %s; dropping the repeat",
                document_id,
                answer.question_id,
            )
            continue
        seen.add(answer.question_id)
        deduped.append(answer)
    batch.answers = deduped
    return batch


OMITTED_ANSWER_MARK = "[pipeline: model did not return an answer for this question]"


def has_omitted_answers(batch: QuestionAnswerBatch) -> bool:
    return any(a.evidence_text == OMITTED_ANSWER_MARK for a in batch.answers)


def _fill_missing_answers(
    batch: QuestionAnswerBatch, expected_question_ids: list[str], document_id: str
) -> QuestionAnswerBatch:
    """Rule-based safety net (not an LLM decision): if the model's response
    omits a question that was asked, that's a pipeline gap, not a content
    signal - synthesize an AMBIGUOUS placeholder rather than silently
    dropping it or letting it read as NOT_FOUND (which would incorrectly
    imply the document was checked and found silent)."""
    present = {a.question_id for a in batch.answers}
    missing = [qid for qid in expected_question_ids if qid not in present]
    if missing:
        logger.warning(
            "Document %s: model omitted %d/%d requested answers: %s",
            document_id,
            len(missing),
            len(expected_question_ids),
            missing,
        )
    for question_id in missing:
        batch.answers.append(
            QuestionAnswerItem(
                question_id=question_id,
                status="AMBIGUOUS",
                answer_text=None,
                evidence_text=OMITTED_ANSWER_MARK,
            )
        )
    return batch


def collect_question_results(
    client: OpenAI, batch_id: str, expected_question_ids: dict[str, list[str]]
) -> dict[str, QuestionAnswerBatch | None]:
    """expected_question_ids maps document_id -> the question_ids that were
    asked for that document, used for the missing-answer safety net."""
    batch = call_with_connection_retry(
        f"retrieve batch {batch_id}", lambda: client.batches.retrieve(batch_id)
    )
    results: dict[str, QuestionAnswerBatch | None] = {}

    if batch.output_file_id:
        content = call_with_connection_retry(
            f"fetch output file for batch {batch_id}",
            lambda: client.files.content(batch.output_file_id).text,
        )
        for line in content.splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            custom_id = entry["custom_id"]

            if entry.get("error"):
                logger.warning("Question answering failed for %s: %s", custom_id, entry["error"])
                results[custom_id] = None
                continue

            message_text = entry["response"]["body"]["choices"][0]["message"]["content"]
            try:
                parsed = QuestionAnswerBatch.model_validate_json(message_text)
                parsed = QuestionAnswerBatch.model_validate(strip_nul_bytes(parsed.model_dump()))
                parsed = _dedupe_answers(parsed, custom_id)
                parsed = _fill_missing_answers(parsed, _expected_for(custom_id, expected_question_ids), custom_id)
                results[custom_id] = parsed
            except ValidationError as exc:
                logger.warning("Schema validation failed for %s: %s", custom_id, exc)
                results[custom_id] = None

    if batch.error_file_id:
        error_content = call_with_connection_retry(
            f"fetch error file for batch {batch_id}",
            lambda: client.files.content(batch.error_file_id).text,
        )
        for line in error_content.splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            custom_id = entry["custom_id"]
            if custom_id not in results:
                logger.warning(
                    "Question-bank request-level error for %s: %s", custom_id, entry.get("error")
                )
                results[custom_id] = None

    return merge_focus_results(results)


def _expected_for(custom_id: str, expected_question_ids: dict[str, list[str]]) -> list[str]:
    if _FOCUS_MARK in custom_id:
        return [custom_id.split(_FOCUS_MARK, 1)[1]]
    return [q for q in expected_question_ids.get(custom_id, []) if q not in FOCUS_QUESTION_IDS]
