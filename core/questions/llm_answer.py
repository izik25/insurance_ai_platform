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
שתקבל. עבור כל שאלה ברשימה למטה, החזר תשובה במבנה הבא:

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
- קצר וממוקד, בלשון הנספח: ענה רק על השאלה שנשאלה, ואל תחזור על מידע \
שעונה בשאלה אחרת (סכומי ביטוח ותקרות נכתבים בשאלות הסכום והתקרה; תקופות \
בשאלות התקופות). זה לא משנה את התשובה עצמה: הרחבה, חריג או תנאי שקיימים \
בנספח נכתבים בשאלה שלהם גם כשהם מוזכרים בתשובה אחרת (למשל קצבה חודשית או \
פיצוי חד-פעמי שמופיעים בסוג התגמול הם גם הרחבות). אל תסיים רשימה ב"וכו'" - כשרשימה ארוכה, כתוב מה היא \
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
- תקרה (cap_exists): כשסכומי הביטוח הם התקרות - כתוב "סכומי הביטוח הם \
התקרות" ופרט רק תקרות משנה שאינן סכום הביטוח.
- סייגים (limitations): תנאים שמגבילים את הזכאות או את התשלום ואינם \
חריגים, תקרות סכום, תקופות או הגדרות - למשל בדיקה של עמידה בחוק לפני \
תשלום, צורך באישור מראש, הגבלה לנותני שירות מסוימים. תקרות, תקופות \
וחריגים נכתבים בשאלות שלהם ולא כאן. אין סייגים כאלה - NOT_FOUND.
- תקופת המתנה (waiting_period_*): רק תקופה שנספרת מקרות מקרה הביטוח. נספח \
שיש בו רק תקופת אכשרה ו/או תקופת הישרדות - NOT_FOUND לשתי שאלות ההמתנה (לא \
AMBIGUOUS), ואל תתאר שם את תקופת ההישרדות או האכשרה.
- הרחבות (extensions_exist): כיסוי נוסף שהנספח עצמו נותן מעבר למקרה הביטוח \
העיקרי - למשל פיצוי חלקי בגין סרטן מוקדם, חוות דעת שנייה, ליווי, כיסוי לילד. \
פרט כל אחד עם השיעור/הסכום שלו. גם תשלום שניתן לצד הכיסוי העיקרי - קצבה \
חודשית, גמלת החלמה, פיצוי חד-פעמי במקום שיפוי - הוא הרחבה, גם כשהוא כתוב \
בפרק הכיסוי עצמו. אין כאלה - NOT_FOUND.
- מקרים שבהם חריג אינו חל (exceptions_to_exceptions): מקרה שהנספח מחריג אבל \
בתנאי מסוים בכל זאת מכוסה (למשל "סרטן עור מסוג SCC מוחרג, אלא אם התפשט \
לאיברים אחרים"). כתוב לכל אחד: מה מוחרג, ומתי בכל זאת מכוסה. גבול הזמן של \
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


def submit_question_batch(
    client: OpenAI, model: str, documents: dict[str, tuple[str, list[QuestionDef]]]
) -> str:
    """documents maps document_id -> (full_document_text, applicable_questions)."""
    lines = []
    for document_id, (text, questions) in documents.items():
        question_ids = [q.question_id for q in questions]
        body = {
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
                    "schema": _answer_json_schema(question_ids),
                    "strict": True,
                },
            },
        }
        lines.append(
            json.dumps(
                {"custom_id": document_id, "method": "POST", "url": "/v1/chat/completions", "body": body},
                ensure_ascii=False,
            )
        )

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
                evidence_text="[pipeline: model did not return an answer for this question]",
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
                parsed = _fill_missing_answers(
                    parsed, expected_question_ids.get(custom_id, []), custom_id
                )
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

    return results
