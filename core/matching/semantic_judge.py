"""LLM reading-comprehension judge for cross-company document matches.

Lexical corroboration (see `core.matching.lexical`) catches one class of
false positive (two documents sharing only boilerplate) but not another: two
documents can share a genuinely *specific* word while meaning something
different by it. Confirmed live: Hachshara's נספח 1170 (an accelerated-
payment-for-terminal-illness rider, "...עקב מחלה חשוכת מרפא") shared the word
"מרפא" with ~35 of Phoenix's "מרפא זהב/כסף/פלטינה/ארד" critical-illness
products - there "מרפא" is a brand name, not the word "cure" inside the idiom
"חשוכת מרפא" ("incurable"). No closed vocabulary of boilerplate terms can
catch that: the word is genuinely meaningful in both documents, just in
unrelated senses. Only reading both documents' full extracted fields and
judging *meaning* (not token overlap) can.

This module asks an LLM to do exactly that, over every embedding-ranked
candidate pair (see `core.matching.similarity`), using the full
`DocumentExtraction` schema (coverage_type/name, eligibility_conditions,
qualifying/waiting_period, age_range, survival_period, insurance_amounts,
exclusions, restrictions, disease_list) for both sides - not just the three
name-ish fields lexical corroboration looks at. Uses the Batch API (see
`core.extraction.llm_extract`'s docstring for why: cheaper, and this is
periodic bulk processing, not latency-sensitive) so re-judging the whole
corpus (tens of thousands of pairs) stays affordable.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import tempfile
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, OpenAI, RateLimitError
from pydantic import BaseModel, ValidationError, model_validator

from core.matching.judge_cache import load_cached_responses, save_cached_responses
from core.utils.logging import get_logger

logger = get_logger(__name__)

# Batch API turned out too slow for interactive use for a corpus this size
# (confirmed live: an 800-pair batch took ~26 minutes to complete, and the
# org's shared 2M-enqueued-token cap for this model forces batches to run
# one at a time - ~98 sequential batches would have taken 40+ hours). Plain
# concurrent chat completions calls (see `judge_pair`/`judge_pairs_concurrent`
# below) trade the Batch API's ~50% price discount for finishing in well
# under an hour - worth it for a one-off backfill like this.
_MAX_RETRIES = 5

# Short: verdict + a 2-sentence reasoning fits well under this (confirmed
# live in the smoke test); keeping it small also shrinks the per-request
# token footprint against the account's TPM cap below.
_MAX_TOKENS = 1200
# A reply cut off at _MAX_TOKENS (finish_reason "length": 3/663 pairs once the
# 2026-12-20 questions added more differences) is asked once more with this
# limit. Raising _MAX_TOKENS itself would change every cache key and re-pay
# the whole judge run; the longer reply is cached under the usual key.
_MAX_TOKENS_ON_CUTOFF = 4000

# The account's real limits for gpt-4.1-mini - concurrency alone isn't
# enough to respect these; a request-count gate here would have looked fine
# right up until the shared token budget for the *model*, not this process,
# was exhausted by other in-flight requests. Targets sit at ~85% of the raw
# limits to leave headroom for estimation error (token counts are estimated
# by character count, not the real tokenizer) and any other concurrent usage
# on the account.
#
# NOTE: these were originally 170_000/420, matching the account's tier-1
# limits seen in early 429 error bodies ("Limit 200000" TPM, "Limit 500"
# RPM). The account has since moved to a higher usage tier from accumulated
# spend (confirmed live via response headers: x-ratelimit-limit-tokens:
# 2000000, x-ratelimit-limit-requests: 5000 - a 10x jump) - bumped to match.
# If throughput mysteriously craters again, re-check current limits via
# `client.chat.completions.with_raw_response.create(...).headers` before
# assuming the pacing values below are still right.
_TOKENS_PER_MINUTE = 1_700_000
_REQUESTS_PER_MINUTE = 4_200


class _RateLimiter:
    """Async token-bucket gate for both TPM and RPM, refilled continuously.

    `acquire` blocks until both buckets can afford the request, then debits
    them - so callers naturally serialize behind the account's real
    throughput instead of firing a burst that immediately 429s.
    """

    def __init__(self, tokens_per_minute: int, requests_per_minute: int) -> None:
        self._token_capacity = tokens_per_minute
        self._request_capacity = requests_per_minute
        self._tokens = float(tokens_per_minute)
        self._requests = float(requests_per_minute)
        self._lock = asyncio.Lock()
        self._last_refill = time.monotonic()

    async def acquire(self, estimated_tokens: int) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = now - self._last_refill
                self._last_refill = now
                self._tokens = min(
                    self._token_capacity, self._tokens + elapsed * self._token_capacity / 60
                )
                self._requests = min(
                    self._request_capacity, self._requests + elapsed * self._request_capacity / 60
                )
                if self._tokens >= estimated_tokens and self._requests >= 1:
                    self._tokens -= estimated_tokens
                    self._requests -= 1
                    return
            await asyncio.sleep(0.25)


def _estimate_tokens(doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> int:
    """Rough token estimate (real tokenization needs the model's tokenizer,
    not available here) - used only to pace requests against the account's
    TPM budget, so an approximation biased slightly high is fine."""
    prompt_chars = len(_SYSTEM_PROMPT) + len(build_pair_prompt(doc_a, doc_b))
    return prompt_chars // 3 + _MAX_TOKENS

_SYSTEM_PROMPT = """\
אתה מומחה ביטוח שמשווה בין שני נספחי ביטוח משתי חברות שונות, כדי לקבוע אם \
הם מתארים בפועל את אותו סוג כיסוי ביטוחי - למרות שהניסוח, המספור והשם עשויים \
להיות שונים לגמרי בין החברות.

קיבלת מכל אחד משני המסמכים את המידע שחולץ ממנו. כשמופיעות "תשובות לבנק \
השאלות" - אלה תשובות לאותן שאלות בדיוק, שנשאלו על שני המסמכים מתוך הטקסט \
המלא שלהם; השווה אותן שאלה מול שאלה. השתמש בהבנת הנקרא של המשמעות בפועל, \
לא בהשוואת מילים:

- מילה זהה יכולה להופיע במשמעויות שונות לגמרי אצל שתי חברות (למשל שם מותג \
מסחרי מול ביטוי לשוני רגיל). אל תסתמך על כך ששתי מילים חופפות - בדוק אם \
המשמעות התוכנית באמת זהה.
- "לא נמצא" במסמך אחד אינו אומר שהכיסוי חסר בו - ייתכן שפשוט לא נכתב. אל \
תסיק הבדל מהותי רק מתשובה חסרה.

ענה על שתי שאלות בלבד - ההכרעה הסופית מחושבת מהן:

1. core_insured_event - האירוע הביטוחי העיקרי, זה שמזכה בתגמול העיקרי של \
הנספח (למשל "גילוי מחלת סרטן לראשונה"). התעלם מכיסויים משניים ומהרחבות \
(הישנות המחלה, סרטן מוקדם בתשלום חלקי, חוות דעת שניה, ליווי, שיפוי נוסף, הקדמת חלק מתגמולי המוות בחיי המבוטח באבחון מחלה סופנית):
   * "same" - אותו אירוע עיקרי באותו היקף (גם אם הניסוח שונה).
   * "narrower_in_a" / "narrower_in_b" - האירוע העיקרי באותו נספח מוגבל רק \
לחלק מהמקרים שהשני מכסה (למשל רק סרטן השד והרחם מול כל סוגי הסרטן, או רק \
ילדים מול כלל המבוטחים). היעדר כיסוי משני בנספח אחד (הישנות המחלה, מקרה \
שני, סרטן מוקדם, הרחבות) אינו הופך את האירוע העיקרי שלו לצר יותר - זה הבדל \
שנרשם רק ב-material_differences.
     צר יותר: רשימה סגורה של ניתוחים/איברים/מחלות מול רשימה פתוחה; הגבלת \
אוכלוסיית המבוטחים (למשל רק אדם עם מוגבלות מקצרת חיים, רק ילדים) מול כלל \
המבוטחים. לא צר יותר (רק הבדל): חובה לקבל את השירות אצל נותן שירות שבהסכם, \
השתתפות עצמית, תקרות, מחירון, גיל סיום, תקופות; שתי רשימות סגורות של מחלות \
קשות באורך שונה (למשל 33 מול 49 מחלות) - זה הבדל ברשימה, לא אירוע צר יותר.
   * "different" - אירוע עיקרי אחר.
   * "unclear" - אי אפשר לקבוע מהמידע.
2. core_payment_mechanism - מנגנון התגמול העיקרי (סכום חד-פעמי / תשלומים \
חודשיים / שיפוי הוצאות / שירות / שחרור מפרמיה):
   * "same", "different" או "unclear". נספח שמשלם סכום חד-פעמי וגם נותן \
הרחבות שיפוי או שירות - מנגנונו העיקרי הוא עדיין סכום חד-פעמי.

הבדלים בתקופות (אכשרה/המתנה/הישרדות), בסכומים ובאחוזים, בגילאי כניסה וסיום, \
בחריגים ובכיסויים המשניים וההרחבות אינם משפיעים על שתי השאלות - אבל חובה לפרט \
כל אחד מהם ב-material_differences. כך גם הבדלים בסיום הכיסוי אחרי תביעה, \
במספר מקרי הביטוח ובזמן בין אירועים, בתקופת הנספח ובזכות המבטח לשנות תנאים, \
בחריגי מחלה מלידה/תורשתית/מצב קודם ובחריגי תאונות, מלחמה ושירות צבאי.

החזר גם נימוק בעברית (עד 3 משפטים) - זה "סיכום המוצר" שסוכן הביטוח קורא \
ראשון:
   * משפט 1: האירוע העיקרי ומנגנון התגמול העיקרי בשני הנספחים.
   * משפט 2: כיסויים משניים שקיימים בשני הנספחים (למשל "בשניהם יש גם פיצוי \
של 15% מסכום הביטוח בגילוי סרטן מוקדם") - רק כיסוי שמופיע בתשובות של שני \
הצדדים. כיסוי שקיים רק אצל צד אחד הוא הבדל, לא "בשניהם". אם אין כיסוי משני \
משותף - דלג על משפט 2.
   * משפט 3: ההבדלים העיקריים.
   * אל תכתוב בסוגריים מה האירוע העיקרי אינו (למשל "(לא סרטן מוקדם)") - \
הקורא מבין מזה שאין כיסוי כזה. אל תכתוב שמשהו קיים "רק אצל" חברה אחת אם \
בתשובות של החברה השנייה הוא מופיע, גם בשאלה אחרת.
ו-material_differences: רשימת ההבדלים המהותיים בין שני המסמכים (נושא, מה \
כתוב ב-document_a, מה כתוב ב-document_b), בעברית. רשימה ריקה אם אין הבדלים.

בנימוק ובכל טקסט של material_differences קרא לכל נספח בשם החברה שלו (למשל \
"אצל הראל נדרשת תקופת הישרדות"), לעולם לא "A", "B", "מסמך A" או "ב-B" - \
הקורא לא רואה את האותיות האלה.

כללים ל-material_differences:
- כל צד חייב להיות קביעה ברורה: מה הנספח קובע (עם המספר אם יש), או "לא מכוסה \
בנספח" כשהנספח מפרט רשימה סגורה של מה שמכוסה והנושא לא בה, או "לא מוזכר \
בנספח". אסור לנסח בערפול כמו "לא צוין במפורש ככיסוי עיקרי" או "ייתכנו הבדלים".
- רשום הבדל רק כשיש לפחות צד אחד עם מידע ממשי. אם בשני הצדדים אין מידע - זה \
אינו הבדל.
- סכום ביטוח: תקרה של מקרה מסוים או של כיסוי משני (סרטן מוקדם, סוכרת נעורים, \
התייעצות, טיפול ניסיוני, אחוז מסכום הביטוח) אינה סכום הביטוח - כתוב אותה \
כהבדל בנושא של אותו מקרה, לא כ"סכום ביטוח מקסימלי". כשבשני הנספחים סכום \
הביטוח נקבע בדף פרטי הביטוח - אין כאן הבדל.
- השתתפות עצמית: רק סכום/אחוז שהמבוטח נושא בכל תביעה. זכות החברה לקזז חוב או \
פרמיה מהתגמול, או משפט כללי "(אם קיימת)", אינם השתתפות עצמית.
- לפני שאתה כותב "לא מוזכר" או "אין" על צד אחד - בדוק את כל התשובות של אותו \
צד, לא רק את השאלה באותו נושא (למשל פיצוי לסרטן מוקדם מופיע לפעמים רק \
באופן חישוב התגמול או באירועים המכוסים).
- תקרות ושיעורים: שיעור מסכום הביטוח (למשל 15%) הוא תקרה. לעולם אל תכתוב \
"אין תקרה" או "לא קיימת תקרה מספרית" על צד שיש לו שיעור. כשבשני הצדדים יש \
שיעור - כתוב בכל צד את השיעור ואת התקרה בשקלים אם יש (למשל "15% מסכום \
הביטוח, ועד 50,000 ₪" מול "15% מסכום הביטוח, בלי תקרה בשקלים").
- כתוב לסוכן ביטוח, לא למשפטן: מונח טכני מהנספח - כתוב מה הוא אומר בפועל \
(למשל "גיל 85 לפי תאריך הלידה" - "הכיסוי מסתיים ביום ההולדת ה-85"). אל \
תעתיק מונח בלי הסבר.
- "פיצוי חד-פעמי" פירושו שהפיצוי משולם פעם אחת. גם פיצוי שמותנה בכך שאירע \
לפני מקרה הביטוח העיקרי ניתן פעם אחת. אל תכתוב "ללא מגבלה על מספר הפעמים" או \
"לא מוזכרת מגבלה על מספר הפעמים" על צד כזה, ואל תציג "פעם אחת בלבד" כהבדל מולו.
- גיל שממנו סכום הביטוח מופחת אינו גיל סיום הכיסוי. כשצד אחד לא קובע גיל \
סיום - כתוב "לא נקבע גיל סיום בנספח", ואל תשווה אותו לגיל ההפחתה.
- אל תרשום הבדל על "הגדרות מיוחדות" או על ניסוח בלבד - רק על מה שמשנה את \
הכיסוי בפועל.
- מה שקיים בשני הנספחים אינו הבדל. בכל הבדל כתוב בכל צד רק את מה ששונה בפועל, \
לא את כל הרשימה: למשל כשבשניהם יש חריג התאבדות בשנה הראשונה וחריג נוסף רק \
באחד - ההבדל הוא החריג הנוסף ("יש חריג: מוטב שגרם למוות במתכוון" מול "אין \
חריג כזה"), וחריג ההתאבדות לא נכתב בו. אם אחרי הורדת המשותף לא נשאר הבדל - \
אל תרשום אותו.
- חריג התאבדות בשנה הראשונה הוא חריג, לא תקופת אכשרה - אל תציג אותו כהבדל \
בתקופת אכשרה.
- תקרה, תנאי או חריג שמופיעים בתשובות של שני הצדדים - גם בשאלה אחרת וגם בנוסח \
אחיד שכל החברות מעתיקות (למשל "הוצאות אשפוז עד לתקרה של 30 ימי אשפוז כולל \
אשפוז טרום-ניתוח", "המצטרפים לפוליסה עד גיל 70") - אינם הבדל. לעולם אל תכתוב \
"אין תקרה" או "לא מוזכר" על צד שבתשובות שלו הנתון מופיע; כשאתה כותב נתון כזה, \
העתק את המספר והנוסח כפי שהם בתשובה, בלי להמיר יחידות (30 חודשים נשארים 30 \
חודשים).
- הבדל בתנאים (למשל כמה מתוך רשימת תנאים נדרשים) - כתוב בכל צד במדויק כמה \
תנאים נדרשים ופרט את כל התנאים, בלי "וכו'" או "למשל". כשבשני הצדדים אותו \
מספר תנאים ואותם תנאים - זה אינו הבדל.
- מצב שמופיע אצל צד אחד ברשימת המחלות/המצבים שמזכים בתשלום מלא (למשל מפרצת \
מוחית, גידול שפיר במוח, הסרת גלגל העין, סוכרת נעורים, צנתור כלילי) הוא מקרה \
ביטוח מלא אצלו. לפני שאתה כותב "לא מוזכר", "לא מכוסה" או "פיצוי חלקי" על צד - \
חפש את המצב בתשובות הרשימה, ההגדרות והאירועים המכוסים של אותו צד.
- השתתפות עצמית או אחוז החזר שחלים על שירות נוסף (למשל 400 ₪ לבדיקות סקר, 80% \
לטיפול פסיכולוגי) הם חלק מהכיסוי הנוסף. כתוב שורה על הכיסוי הזה ("בדיקות סקר \
מכוסות... בהשתתפות 400 ₪" מול "לא מכוסות"), לא שורה בנושא "השתתפות עצמית".
- פיצוי חלקי (סרטן מוקדם): כשאצל צד אחד הוא משולם בנוסף לתשלום המלא ואצל השני \
מנוכה ממנו - זה הבדל, גם כשהשיעור זהה. כתוב שיעור ותקרה לכל מצב כפי שהם \
בתשובות, בלי לאחד לטווח.
- דרישה שהניתוח יבוצע בבית חולים פרטי או במרפאה פרטית בישראל אינה הגבלה לנותני \
שירות בהסכם.
- "אין" מול "לא מוזכר" (שני הצדדים בלי הנושא) אינו הבדל.
- תקופת ביטוח וחידוש: "מתחדשת כל שנתיים" מול "לכל החיים, מתחדשת כל שנתיים", מול \
"24 חודשים", או מול נספח שלא מציין (כולם לפי התנאים הכלליים) - אינו הבדל. גם \
"המבטח רשאי לשנות בחידוש" מול "לא מצוין" אינו הבדל. הבדל רק כשצד אחד בהסדר אחר: \
לכל החיים בלי חידוש, 5 שנים, צמוד לביטוח היסודי או להלוואה, או איסור מפורש לשנות.
- בנימוק, "בשניהם" / "בשני הנספחים" על כיסוי משני (פיצוי חלקי, מקרה שני, תגמול \
חודשי) - רק כשהתשובות של שני הצדדים מציינות אותו. כיסוי שיש רק לצד אחד - כתוב \
"רק אצל X".
- חריג מצב רפואי קודם שמפנה לתנאים הכלליים: כתוב "לפי התנאים הכלליים, המשך אינו \
מפורט בנספח", לעולם לא "ללא הגבלת זמן".
- "לאחר 3 שנים החברה לא תהיה זכאית לתרופות" (אי-גילוי) אינו חריג מצב רפואי \
קודם. "תוך 30 יום מקבלת המסמכים" הוא מועד תשלום, לא תקופת הישרדות. מרווח בין \
מקרה ביטוח לבא אחריו אינו תקופת הישרדות.
- חריג לתגובה גרעינית / קרינה בלבד אינו חריג מלחמה. אל תייחס לצד חריג מלחמה \
שאינו בתשובות שלו.
- ביטוח משכנתא: כששני הצדדים משלמים את ההפרש שמעל יתרת ההלוואה למוטב (או למוטב \
נוסף / ליורשים) - אין כאן הבדל, גם אם הניסוח שונה.
- ניסוח של מסמכים לתביעה, או אותו חריג בניסוח שונה, אינו הבדל.
- סכום ליחידה: השווה ליחידה זהה ("1,500 ₪ לכל התייעצות" מול "800 ₪ לכל \
התייעצות"). כתוב בכל צד את היחידה כפי שבתשובה שלו, ולעולם אל תכתוב "X ₪ לשלוש \
התייעצויות" כשהתשובה אומרת X לכל התייעצות.
- ניתוחים: נספח "משלים שב"ן" (חייב חברות בשב"ן ומימוש קודם בשב"ן) מול נספח \
"מהשקל הראשון" או נספח שאינו תלוי בשב"ן - זה הבדל מהותי. כתוב אותו בשורה נפרדת \
("שכבת הכיסוי מול השב"ן"), עם מה שכל צד נותן כשהשב"ן כבר מימן.
- ביטוח משכנתא: נספח למבוטח עם מוגבלות / מחלה מקצרת חיים מול נספח רגיל - הבדל \
מהותי באוכלוסייה. כתוב אותו בשורה "למי מיועד". כששני הנספחים מיועדים לאותה \
אוכלוסייה (שניהם למוגבלות מקצרת חיים) - אין הבדל, אל תכתוב שורה כזו.
- חריג מלחמה רק ב"השתתפות פעילה" של המבוטח מול חריג כללי למלחמה - הבדל מהותי. \
כתוב בכל צד את היקף החריג כפי שבתשובה.
- מקרה שני / הישנות: השווה את כל התנאים - ממתי נספרות השנים (מהאבחון / מהיעלמות \
סימני המחלה / מסיום הטיפול) והאם הכיסוי מסתיים אחריו - לא רק את מספר השנים.
- לעולם אל תכתוב "אין הפחתה" / "אין" בצד שהתשובה שלו מתארת הפחתה או תנאי כזה.
- ביטוח משכנתא - רכיבי היתרה (עמלת פירעון מוקדם, פיגורים, ריבית, הצמדה): הבדל \
רק כשאחד הנספחים כולל רכיב והשני קובע במפורש שאינו כולל אותו או לא מזכיר אותו \
כלל בתשובה המלאה. אם שתי התשובות מזכירות את אותם רכיבים - אין הבדל.
- חריג שהתשובה אומרת שחל רק על הרחבה (נכות, ויתור על פרמיה) אינו חריג של הכיסוי \
העיקרי. אל תכתוב שורת הבדל "חריג X מול אין" על הכיסוי העיקרי בגללו.
- "לפי הגבוה מביניהם" (יתרת הלוואה / סכום ביטוח) הוא רצפה, לא תקרה. אל תכתוב \
"תקרת התגמול" בצד הזה.
- החזר השתתפות עצמית בשב"ן: אם התשובה של צד מתארת אותו (גם עם תנאי, למשל רק אצל \
נותן שירות בהסכם), לעולם אל תכתוב בצד הזה "לא מכוסה" או "אין". ההבדל הוא בתנאי, \
וכתוב אותו.
- הפחתת סכום ביטוח באותו גיל ובאותו שיעור בשני הצדדים אינה הבדל. אם רק סכומי משנה \
מסוימים מופחתים אצל צד אחד ולא אצל השני - כתוב את זה בשורה של אותו כיסוי.
- צד שמסומן "סוג המסמך: גילוי נאות (תמצית)" מפרט רק חלק מהתנאים. חריג, הגדרה, גיל \
הצטרפות או הרחבה שלא מופיעים בתשובות שלו אינם "אין" - הם לא ידועים מהמסמך. אל תכתוב \
שורת הבדל "יש מול אין/לא מוזכר" בגלל זה. אם אין הבדל אחר באותו נושא - אל תכתוב את השורה.
- תקרה להתייעצות או לטיפול "אצל רופא שאין לגביו הסדר" חלה על רופא שלא בהסדר. אל \
תכתוב שההתייעצות מכוסה "רק אצל רופא שבהסדר".

כללי הגנה גלובליים (לקוח, 25.12.2026):
- צד שהתשובות שלו אומרות שהחריגים "כפופים לתנאים הכלליים" / "לפי התנאים הכלליים" \
(והתנאים הכלליים אינם בנספח): החריגים הכלליים שלו (התאבדות, סמים, קרינה, מלחמה, \
מלידה / תורשתי) אינם ידועים. כתוב בצד הזה "כפוף לתנאים הכלליים (לא מפורט בנספח)" - \
לעולם לא "אין חריג", "לא פורטו חריגים" או "אין חריג למחלה מלידה". זה אינו יתרון לאף צד.
- לעולם אל תכתוב "מנוכה מהפיצוי המלא" בצד שהתשובות שלו לא אומרות זאת במפורש. \
"רק לפני מקרה ביטוח ראשון" הוא תנאי, לא ניכוי.
- כתוב תקופות ביחידה שבתשובה ("30 חודשים", לא "900 ימים"). "12 חודשים" ו"שנה \
אחת" הם אותה תקופה - אינם הבדל.
- אירועי סיום / ביטול (אי תשלום פרמיה, ביטול, פירעון ההלוואה, תום התקופה) אינם \
חריגים. לעולם אל תציב אותם מול חריג של הצד השני (למשל "ביטול הפוליסה" מול חריג \
התאבדות), ואל תכתוב בגללם שורת "חריגים".
- "תשלום תוך 30 יום מקבלת המסמכים" הוא מועד תשלום של המבטח - לא מועד להגשת תביעה. \
חידוש אחרי ביטול (החזרה לתוקף) אינו חידוש אוטומטי.
- תקרה (סכום מרבי, "לא יותר מ") אינה יתרון בפני עצמה. שיעור / תקרה / תקופה זהים בשני \
הצדדים (15% עד 50,000 ₪ מול 15% עד 50,000 ₪) אינם הבדל. "אין השתתפות עצמית" מול \
"אין" אינו הבדל.
- ביטוח משכנתא: שיעור הכיסוי של יתרת ההלוואה (למשל 50%) ותקרת סכום הביטוח (למשל \
500,000 ₪) הם שני דברים. אל תכתוב "תקרה: מחצית ההלוואה" כשהתשובה אומרת "שיעור כיסוי 50%".

כללי פסיקה (לקוח, 25.12.2026, #4 / #17):
- מילים נרדפות: "תשישות נפש" = דמנציה / אלצהיימר; "סרטן שד / ערמונית מקומי" = "סרטן \
מוקדם" = Carcinoma in Situ (CIS). אל תכתוב "יש מול אין" כשהצד השני מכסה את המונח הנרדף.
- סעיף פרוצדורלי / מנהלי אינו יתרון ואינו הבדל: "בהתאם לתנאים, סייגים וחריגים", דרישת \
מסמכים, הודעה על מקרה ביטוח, ויתור על סודיות רפואית, חובת גילוי, הודעה מנהלית על שירות \
צבאי. לעולם אל תכתוב בגללו שורת הבדל או "אין סייג כזה" בצד השני.
- צד שכפוף לתנאים כלליים שאינם בנספח: חריג כללי שלא מופיע בו (פעילות אלימה / מהומות, \
מלחמה, מצב רפואי קודם) אינו ידוע - "כפוף לתנאים הכלליים", לא "אין חריג כזה".
- תקופה בין מקרי ביטוח (365 יום בין הראשון לשני) היא תקופת המתנה. אל תכתוב "אין \
תקופת המתנה" על צד כזה.

כללי פסיקה (לקוח, 26.12.2026, #21):
- שכבת כיסוי בניתוחים: "משלים שב\"ן" רק כשהנספח מחייב לממש קודם את זכויות השב\"ן. נספח בלי \
חובה כזו (גם כשההשתתפות העצמית לא נגבית כשהשב\"ן כיסה) הוא "מהשקל הראשון עם השתתפות עצמית". \
לעולם אל תכתוב "בשניהם משלים שב\"ן" כשרק צד אחד מחייב מיצוי שב\"ן - כתוב את ההבדל בשכבה.
- "ניתוח לקיצור קיבה" = "ניתוח בריאטרי" (BMI); "שירות בגוף ביטחוני או משטרתי" = "פעילות בעלת אופי \
צבאי". אל תכתוב "יש מול אין" כשהצד השני מחריג / מכסה במילים האלה.
- תקרת התייעצות: מספר בשנה וסכום לכל התייעצות בנפרד. "3 התייעצויות בשנה, עד 1,500 ₪ להתייעצות" \
בשני הצדדים אינו הבדל.
כללי פסיקה (לקוח, 27.12.2026, #47):
- "איבוד לדעת" = "התאבדות" / "פגיעה עצמית"; "סרטן חוזר" = "סרטן שני" / "גידול ממאיר נוסף"; "צנתור כלילי טיפולי" = "מקרה ביטוח מיוחד" (צנתור); "לאחר תום תקופת הביטוח" נכלל ב"לפני תחילת או לאחר תום תקופת הביטוח". אל תכתוב "יש מול אין" כשהצד השני מכסה / מחריג במילים האלה.
- הגבלה ("רק אחרי כריתה מלאה") אינה יתרון. "אין" ששני הצדדים חולקים (למשל אין הפחתת סכום ביטוח בגיל) אינו יתרון. "אפשרות ביטול פוליסה" היא סעיף פרוצדורלי, לא יתרון ולא הבדל.
- לעולם אל תצטט עמוד "תוכן עניינים".
"""

_JUDGE_JSON_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["core_insured_event", "core_payment_mechanism", "reasoning", "material_differences"],
    "properties": {
        "core_insured_event": {
            "type": "string",
            "enum": ["same", "narrower_in_a", "narrower_in_b", "different", "unclear"],
        },
        "core_payment_mechanism": {"type": "string", "enum": ["same", "different", "unclear"]},
        "reasoning": {"type": "string"},
        "material_differences": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["topic", "document_a", "document_b"],
                "properties": {
                    "topic": {"type": "string"},
                    "document_a": {"type": "string"},
                    "document_b": {"type": "string"},
                },
            },
        },
    },
}


# "Similar, but there may be subtle differences" is not a difference - the
# prompt forbids it, the model still wrote it on ~8% of pairs (2026-11 review
# round), so such entries are dropped in code.
_VAGUE_DIFFERENCE = re.compile(
    r"ייתכנו הבדלים|ייתכן שקיימים הבדלים|ייתכן שיש הבדלים|הבדלים דקים|הבדלים קלים|ייתכנו שינויים"
)
# A side that itself says the other has the same provision ("קיימת הוראה
# דומה – מעבר לפוליסת המשך...", Clal 4154 vs Ayalon 1331) is not a difference.
_SAME_PROVISION = re.compile(
    r"(?:קיימ(?:ת|ים|ות)?|יש)\s+(?:גם\s+)?(?:הוראה|הוראות|אפשרות|כיסוי|מנגנון|תנאי|סעיף)\s+(?:דומה|דומים|דומות|זהה|זהים|זהות)"
)


# "Not stated explicitly that the doctor must be Israeli" is a hedge about
# sameness, not a difference; and when BOTH sides only speculate ("there may
# be an exception..."), there is nothing to compare.
_NOT_EXPLICIT = re.compile(r"לא צוין במפורש|לא נאמר במפורש")
_SPECULATIVE = re.compile(r"ייתכן|ייתכנו|אפשרות פרשנות|לא פורש|לא פורטו|כנראה")


# "(ייתכן מגבלה כללית)" tacked onto a real statement is noise - removed; a
# side whose statement itself is a guess ("ייתכן שתהיה השתתפות עצמית",
# review round 2) makes the whole difference a guess - dropped.
_GUESS_ASIDE = re.compile(r"\s*\([^()]*(?:ייתכן|יתכן|ייתכנו)[^()]*\)")
_GUESS = re.compile(r"ייתכן|יתכן|ייתכנו")
# "Definitions" differences ("הגדרות טכניות", "הגדרות מיוחדות") were what the
# client asked "how is this relevant?" about (review round 2).
_DEFINITIONS_TOPIC = re.compile(
    r"^\s*הגדרות\s*$|הגדרות\s+(?:מיוחדות|ייחודיות|טכניות)"
    # Administrative terms change nothing in the cover, and no question asks
    # about them, so "not mentioned" there is usually false (Clal 2670 does
    # renew every two years - review round 2).
    r"|חידוש|ביטול הפוליסה|הודעות|כתובת|בית משפט|התיישנות|טכני|ערכי פדיון|ערך מסולק"
)
# "Qualifying period for the suicide exclusion" (Direct 62/03 vs Menorah 689,
# review round 3): a suicide exclusion is an exclusion, not a qualifying period.
_QUALIFYING_TOPIC = re.compile(r"אכשרה")
_SUICIDE = re.compile(r"התאבד")
_NONE_STATED = re.compile(r"\s*(?:לא\s+(?:מוזכר|מוזכרת|נקבע|נקבעה|קיימת|קיים|מכוסה)|אין)(?![א-ת])")
# "No limit on how many times" next to an appendix that says "פיצוי חד פעמי"
# (one-time compensation) is wrong (Clal 2670 vs Direct 220/1, round 2).
_NO_FREQUENCY_LIMIT = re.compile(r"(?:לא מוזכרת?|ללא|אין)\s+מגבלה\s+על\s+מספר")
_ONE_TIME = re.compile(r"חד[- ]?פעמי")


def drop_false_frequency_claims(
    differences: list[MaterialDifference], answers_a: str, answers_b: str
) -> list[MaterialDifference]:
    return [
        d
        for d in differences
        if not (
            (_NO_FREQUENCY_LIMIT.search(d.document_a) and _ONE_TIME.search(answers_a))
            or (_NO_FREQUENCY_LIMIT.search(d.document_b) and _ONE_TIME.search(answers_b))
        )
    ]


# 2026-12-11: the judge also words it "רופא או מוסד רפואי שיש (למבטח) עמו
# הסדר" / "ספקי הסדר" / "בהסדר בלבד" (Harel Upgrade Extra vs 17 surgery
# appendices, all dropped as narrower until this matched them too).
_NETWORK_ONLY = re.compile(
    r"נותני? (?:ה)?שירות (?:ש)?ב(?:הסכם|הסדר)|ספקים? (?:ש)?ב(?:הסכם|הסדר)|רשת (?:ה)?הסכמים"
    r"|(?:רופא(?:ים)?|מוסדות|מוסד(?: רפואי)?|ספקי|נותני שירות)[^.;]{0,30}?"
    r"(?:ש)?(?:יש (?:ל(?:מבטח|חברה) )?(?:עמו|עמם|איתו|איתם) |שיש עמם |ש?ב)(?:הסדר|הסכם)"
    r"|ספקי (?:ה)?הסדר|בהסדר בלבד"
    # Migdal 2358 vs Ayalon 1331 (2026-12-21): "רופא או מוסד רפואי שיש להם הסדר עם החברה"
    r"|(?:רופא(?:ים)?|מוסדות|מוסד(?: רפואי)?|נותני שירות)[^.;]{0,30}?שיש (?:להם|לו|לה) (?:הסדר|הסכם)"
)
# Clal 4055 vs Harel 514 (2026-12-21): paying the provider directly and
# refunding the insured are both expense indemnity - one mechanism.
_DIRECT_PAYMENT = re.compile(r"(?:שיפוי|תשלום) ישיר|ישירות ל(?:ספק|נותן|מוסד|רופא)|ישיר לספק")
_LUMP_OR_ANNUITY = re.compile(r"חד[- ]פעמי|קצב|תשלומים חודשיים|פיצוי יומי")
# AIG MAX mortgage (2026-12-03): "AIG also pays half the death benefit in
# advance on a terminal illness" was read as a broader core event against
# Harel 481 / Migdal 20444 but as a secondary benefit against five others.
# An accelerated death benefit is secondary (the prompt says so).
_ACCELERATED_DEATH_BENEFIT = re.compile(r"מחלה סופנית")
# User decision 2026-12-11 (Phoenix 191 "transplants in Israel and abroad"
# vs the uniform abroad-only transplant policies): also covering Israel is a
# difference to show, not a different product. The judge said "same" for 6
# of the 8 identical uniform policies and "narrower" for Migdal 2350; AIG
# Medicare split 3/5 the same way.
_WIDER_GEOGRAPHY_ONLY = re.compile(
    r'(?:מכסה|כולל|יש) גם (?:כיסוי ל)?(?:השתלות|ניתוחים|השתלה) ב(?:ישראל|חו"ל)'
    r'|השתלה \(?בישראל או בחו"ל|(?:או )?גם בישראל'
    # AIG Medicare vs Menorah 704 (2026-12-11): "narrower" only because the
    # uniform policy also covers special treatment abroad; the same pair
    # against the 7 identical uniform policies was "same" with that as a
    # difference. Same rule as the geography decision: show it, don't drop.
    r'|(?:מכסה|כולל|יש) גם (?:כיסוי ל)?טיפול(?:ים)? (?:רפואי(?:ים)? )?מיוחד(?:ים)? (?:מחוץ לישראל|בחו"ל)'
)
# "מוגבלות" only as a population ("אנשים עם מוגבלות"): "התייעצויות מוגבלות
# בתקרה" blocked the in-network backstop for Harel 462 vs Direct 200/01.
# 2026-12-21 paid re-run: once the SHABAN layer and the second-event
# conditions had their own questions, the judge called SHABAN-complement vs
# first-shekel surgery policies (30 page pairs - Harel's own policy lets the
# insured switch between them "ברצף ביטוחי") and "no second cancer event"
# (Ayalon 529 vs Clal 2670 / Direct 220) a narrower or different main event.
# Both are differences to show, by the prompt's own rule.
_SHABAN_LAYER = re.compile(r'משלים שב"ן|מיצוי (?:ה)?זכויות(?: [א-ת]+)? ב?שב"ן|מהשקל הראשון|ללא תלות בשב"ן|רק (?:מעבר|לאחר)[^.]{0,30}שב"ן')
_SECONDARY_BENEFIT = re.compile(r"מקרה שני|הישנות|סרטן מוקדם")
_SCOPE_NARROWING = re.compile(
    # "רשימה סגורה של נותני שירות" is a provider restriction, not a closed
    # list of surgeries (Harel 462 vs Direct, 2026-12-20).
    r"רשימה סגורה(?! של (?:נותני|ספקי|רופאים|מוסדות))|רשימת (?:ה)?ניתוחים|איברים מסוימים|ילדים|קטינים|(?:עם|בעלי) מוגבלות|אוכלוסי|רק סרטן|סוגי סרטן מסוימים"
)


_CONDITIONS_COUNT_ONLY = re.compile(
    r"(?:שניים|שני|2)\s+(?:לפחות\s+)?מ(?:תוך|ה)?\s*(?:ארבעה|4)?\s*(?:ה)?תנאים|כל\s+(?:ארבעת|4)\s+התנאים"
    r"|(?:אין|ללא)\s+פירוט\s+(?:של\s+)?תנאים"
)


_CLOSED_ORGAN_OR_SURGERY_LIST = re.compile(
    r"רשימ(?:ת|ה) (?:ה)?(?:איברים|ניתוחים)[^.;]{0,40}סגורה|רשימה סגורה של (?:איברים|ניתוחים)"
    # Ayalon "מימונית" vs Phoenix 1609 (2026-12-11): "באיילון הכיסוי מוגבל
    # לניתוחים הכלולים ברשימת הניתוחים של החברה" - answered "same".
    r"|(?:מוגבל|רק) ל?(?:ניתוחים|השתלות) (?:ה)?(?:כלולים|מופיעים|המפורטים) ברשימ(?:ת|ה)"
)


# Direct 62/03 vs Harel 481 (client review round 3): "exclusions" showed
# "suicide in the first year" on both sides, next to the one real extra
# exclusion - "this is in both, so it is not a difference". The prompt says
# so, gpt-4.1 still did it on 2 of 6 mortgage pairs; a clause that reads the
# same on both sides is removed from both.
# Sentences, or ", וכן ..." / ", וחריג נוסף ..." / ", בנוסף ..." additions -
# never plain commas.
# A dot between digits is a clause number ("סעיפים 11.1-11.2"), not a
# sentence end: splitting there put "1-11.2;" on the page as its own clause
# (agent audit 2026-12-20, Harel 481 vs Direct 62/03).
_CLAUSE_PIECE = re.compile(r"(?:[^.;\n,]|(?<=\d)\.(?=\d)|,(?!\s*(?:ו[א-ת]|בנוסף)))+[.;\n,]*")
_SIDE_LABEL = re.compile(r"^\s*(?:יש\s+(?:גם\s+)?חריג(?:ים)?|חריג(?:ים)?|קיים(?:ים|ת)?\s+חריג(?:ים)?)\s*:?\s*")
_COLON_LABEL = re.compile(r"^\s*(?:יש\s+(?:גם\s+)?חריג(?:ים)?|חריג(?:ים)?|קיים(?:ים|ת)?\s+חריג(?:ים)?)\s*:\s*")
_CLAUSE_JOINER = re.compile(
    r"^\s*(?:(?:וכן|בנוסף|וגם|ו?כמו כן)\s*,?\s*)?(?:ו?(?:יש\s+)?(?:חריג|סייג)\s+נוסף\s*[-–:]?\s*)?"
)
# In "מוחרגים: X, Y; לא הוזכר Z" against "מוחרגים: Z; לא הוזכר X, Y" the
# item Y is on both sides with opposite meanings (Clal 9264 vs Migdal): a
# side that lists absent items next to present ones is left alone.
_ABSENT_INSIDE = re.compile(r".\s*(?:לא\s+(?:הוזכר|מוזכר|נזכר)|אין\s+חריג)")
# Only list rows: in a number row ("15% מסכום הביטוח, ועד 50,000 ₪" against
# "15% מסכום הביטוח, בלי תקרה") the shared rate is what the cap is a cap of.
# Not limitations ("סייגים") rows: the client wants the important limitations
# (debt set-off, prescription...) shown even where both appendices have them.
_LIST_TOPIC = re.compile(r"^(?!.*סייג).*(?:חריג|הרחב)")
_NOT_MENTIONED = "לא מוזכר בנספח."


def emptied_side_text(topic: str) -> str:
    """What a side says once its shared clauses are gone: in an exclusions
    row "not mentioned" would read as "this appendix has no exclusions"."""
    if "חריג" in (topic or ""):
        return "אין חריג כזה בנספח."
    if "סייג" in (topic or ""):
        return "אין סייג כזה בנספח."
    if "הרחב" in (topic or ""):
        return "אין הרחבה כזו בנספח."
    return _NOT_MENTIONED


def _strip_lead(piece: str) -> str:
    """A piece without its side label and joiner. The joiner goes first:
    in "חריג נוסף: X" the label would take "חריג" alone and leave "נוסף:"
    ("יש חריג: נוסף: ..." on Harel 481, client round-3 pair)."""
    return _CLAUSE_JOINER.sub("", _SIDE_LABEL.sub("", _CLAUSE_JOINER.sub("", piece)))


def _clause_key(piece: str) -> str:
    text = _strip_lead(piece)
    # ", ופטירה בתקופת האכשרה" (a piece split off at ", ו") keys like
    # "פטירה בתקופת האכשרה" written without the "ו" on the other side.
    text = re.sub(r"^\W*ו(?=[א-ת]{3})", "", text)
    return " ".join(re.sub(r"[^\w%₪]+", " ", text).split())


_STATES_ABSENCE = re.compile(r"לא\s+(?:מוזכר|הוזכר|נזכר|קיים|צוין|פורט)|אין\s")


def drop_shared_clauses(document_a: str, document_b: str, topic: str = "") -> tuple[str, str]:
    """Both sides of a list row without the clauses they state identically;
    a side left with nothing comes back empty."""
    a, b, _, _ = split_shared_clauses(document_a, document_b, topic)
    return a, b


# Client round 4 (Direct 62/03 vs Harel 481): with the shared suicide
# exclusion silently removed, Direct's side read "אין חריג כזה בנספח" -
# "Direct has no exclusion" - and the suicide exclusion was not mentioned
# at all. A shared clause is therefore named on each side as shared, in that
# side's own wording, instead of disappearing.
def shared_note(topic: str, shared: str) -> str:
    if not shared:
        return ""
    if "הרחב" in (topic or ""):
        return f"הרחבה משותפת לשני הנספחים: {shared}"
    if "חריג" in (topic or ""):
        return f"חריג משותף לשני הנספחים: {shared}"
    return f"משותף לשני הנספחים: {shared}"


def no_other_side_text(topic: str) -> str:
    """A side whose every clause is shared: nothing beyond the shared note."""
    if "הרחב" in (topic or ""):
        return "אין הרחבה נוספת בנספח."
    if "חריג" in (topic or ""):
        return "אין חריג נוסף בנספח."
    return "אין הוראה נוספת בנספח."


def with_shared_note(kept: str, shared: str, topic: str) -> str:
    note = shared_note(topic, shared)
    if not note:
        return kept
    body = (kept or no_other_side_text(topic)).rstrip()
    if not body.endswith((".", ";", ":")):
        body += "."
    return f"{body} {note}"


def split_shared_clauses(
    document_a: str, document_b: str, topic: str = ""
) -> tuple[str, str, str, str]:
    """(a without shared clauses, b without them, a's shared clauses, b's
    shared clauses) - each side's shared text in its own wording."""
    if not _LIST_TOPIC.search(topic or ""):
        return document_a, document_b, "", ""
    if _ABSENT_INSIDE.search(document_a or "") or _ABSENT_INSIDE.search(document_b or ""):
        return document_a, document_b, "", ""
    pieces_a, pieces_b = _CLAUSE_PIECE.findall(document_a or ""), _CLAUSE_PIECE.findall(document_b or "")
    keys_a = {_clause_key(p) for p in pieces_a}
    shared = {k for k in keys_a & {_clause_key(p) for p in pieces_b} if len(k.split()) >= 2}
    # A suicide exclusion on both sides, however worded ("התאבדות תוך 12
    # חודשים" vs "בתוך שנה מתחילת הביטוח"), is shared - the client's round-3
    # note, which reappeared on Harel 481 vs Clal 1394 / AIG MAX.
    suicide_a = {_clause_key(p) for p in pieces_a if _SUICIDE.search(p) and not _STATES_ABSENCE.search(p)}
    suicide_b = {_clause_key(p) for p in pieces_b if _SUICIDE.search(p) and not _STATES_ABSENCE.search(p)}
    if suicide_a and suicide_b:
        shared |= suicide_a | suicide_b
        # An item that one side lists inside its suicide clause ("התאבדות
        # בשנה הראשונה, פטירה בתקופת האכשרה") and the other on its own.
        whole_a, whole_b = _clause_key(document_a or ""), _clause_key(document_b or "")
        for key in {_clause_key(p) for p in pieces_a} - shared:
            if len(key.split()) >= 2 and key in whole_b:
                shared.add(key)
        for key in {_clause_key(p) for p in pieces_b} - shared:
            if len(key.split()) >= 2 and key in whole_a:
                shared.add(key)
    if not shared:
        return document_a, document_b, "", ""

    def shared_text(pieces: list[str]) -> str:
        parts = [
            _strip_lead(p).strip(" ,;\n.")
            for p in pieces if _clause_key(p) in shared
        ]
        return "; ".join(p for p in parts if re.search(r"[א-ת]{2,}", p)) + ("." if parts else "")

    def rebuild(text: str, pieces: list[str]) -> str:
        kept = [p for p in pieces if _clause_key(p) not in shared]
        if not kept:
            return ""
        label = _COLON_LABEL.match(text)
        first = _strip_lead(kept[0]) if label else _CLAUSE_JOINER.sub("", kept[0])
        body = (first + "".join(kept[1:])).strip(" ,;\n")
        if not re.search(r"[א-ת]{2,}", body):
            return ""
        return (label.group(0) if label else "") + body

    return (
        rebuild(document_a, pieces_a), rebuild(document_b, pieces_b),
        shared_text(pieces_a), shared_text(pieces_b),
    )


# Harel 481 vs Menorah 689 (round 3): "suicide within a year of start or
# renewal" on both sides, worded slightly differently - not a difference.
# Similar length too, so "X, Y, Z" against "X, Y, Z, W" (a real extra item)
# is kept.
_NEAR_SAME_RATIO = 0.75
_NEAR_SAME_LENGTH = 0.8


def is_near_identical_list_row(document_a: str, document_b: str, topic: str = "") -> bool:
    if not _LIST_TOPIC.search(topic or ""):
        return False
    a, b = _clause_key(document_a or ""), _clause_key(document_b or "")
    if not a or not b or _NONE_STATED.match(a) or _NONE_STATED.match(b):
        return False
    if min(len(a), len(b)) / max(len(a), len(b)) < _NEAR_SAME_LENGTH:
        return False
    return SequenceMatcher(None, a, b).ratio() >= _NEAR_SAME_RATIO


# "אין תקופת אכשרה (מפורש בנספח)" against "לא מוזכרת תקופת אכשרה" (Clal 1394
# vs Phoenix 7704, page audit round 3): neither side has the thing - not a
# difference. Only whole-side negatives with no figure count; "אין חריג כזה"
# against a side that HAS it never reaches here (that side is not negative).
_ABSENT_SIDE = re.compile(
    r"^\s*(?:אין|ללא|לא\s+(?:מוזכר|מוזכרת|מוזכרים|נמצא|נמצאה|צוין|צוינה|נקבע|נקבעה|קיים|קיימת|קיימים|מכוסה|הוזכר))(?![א-ת])"
)
_ABSENT_SIDE_BREAK = re.compile(r"[;:]|\d|\bאבל\b|\bאך\b|\bלמעט\b|\bפרט ל")


def is_both_absent_row(document_a: str, document_b: str) -> bool:
    def absent(text: str) -> bool:
        text = (text or "").strip()
        return bool(text) and bool(_ABSENT_SIDE.match(text)) and not _ABSENT_SIDE_BREAK.search(text)

    return absent(document_a) and absent(document_b)


def strip_guess_asides(text: str) -> str:
    return _GUESS_ASIDE.sub("", text or "")


def is_vague_difference(document_a: str, document_b: str, topic: str = "") -> bool:
    a, b = strip_guess_asides(document_a), strip_guess_asides(document_b)
    if _DEFINITIONS_TOPIC.search(topic or ""):
        return True
    if _QUALIFYING_TOPIC.search(topic or ""):
        # Dropped when its only real content is a suicide exclusion; a real
        # 30-month qualifying period against "none, only a suicide
        # exclusion" stays.
        stated = [s for s in (a, b) if s.strip() and not _NONE_STATED.match(s)]
        if _SUICIDE.search(topic) or (stated and all(_SUICIDE.search(s) for s in stated)):
            return True
    if _GUESS.search(a) or _GUESS.search(b):
        return True
    if _VAGUE_DIFFERENCE.search(a) or _VAGUE_DIFFERENCE.search(b):
        return True
    if _SAME_PROVISION.search(a) or _SAME_PROVISION.search(b):
        return True
    if _NOT_EXPLICIT.search(a) or _NOT_EXPLICIT.search(b):
        return True
    return bool(_SPECULATIVE.search(a) and _SPECULATIVE.search(b))


class MaterialDifference(BaseModel):
    topic: str
    document_a: str
    document_b: str


def _core_part(reasoning: str | None) -> str:
    """The reasoning's explanation of the core event - before its list of differences."""
    return (reasoning or "").split("ההבדלים העיקריים")[0]


class JudgeVerdict(BaseModel):
    """The verdict is computed in code from the two core axes, never taken
    from the model directly: asked for an overall verdict, the model (given
    full question-bank answers) called 33 of 40 cancer pilot pairs
    "different" over coverage-end ages, qualifying periods and secondary
    benefits - exactly the differences the prompt said not to decide on."""

    core_insured_event: Literal["same", "narrower_in_a", "narrower_in_b", "different", "unclear"] = (
        "unclear"
    )
    core_payment_mechanism: Literal["same", "different", "unclear"] = "unclear"
    verdict: Literal["same_coverage", "different_coverage", "uncertain"] = "uncertain"
    reasoning: str
    material_differences: list[MaterialDifference] = []

    @model_validator(mode="after")
    def _derive_verdict(self) -> JudgeVerdict:
        if (
            self.core_insured_event in ("narrower_in_a", "narrower_in_b")
            and _CONDITIONS_COUNT_ONLY.search(self.reasoning or "")
            # Only the part that explains the core event: "גיל סיום לקטינים"
            # among the listed differences is not a population restriction.
            and not _SCOPE_NARROWING.search((self.reasoning or "").split("ההבדלים העיקריים")[0])
        ):
            # 2026-12-20: once the special-treatment-abroad conditions had
            # their own question, the judge called "2 of 4 conditions" vs
            # "all 4" narrower (Phoenix 191 vs Direct 198/01, 4 transplant
            # pairs). A condition count is a difference, by the prompt's rule.
            self.core_insured_event = "same"
        elif (
            self.core_insured_event in ("narrower_in_a", "narrower_in_b")
            and _NETWORK_ONLY.search(self.reasoning or "")
            # Only the core-event part: "סיום לקטינים" among the listed
            # differences is not a population restriction (Phoenix 1609 vs
            # Migdal 2360, 2026-12-21 re-run).
            and not _SCOPE_NARROWING.search(_core_part(self.reasoning))
        ):
            # Migdal 2360 (round 2): "narrower" only because service must be
            # from in-network providers - a provider restriction, not a
            # narrower insured event (the prompt says so; backstop in code).
            self.core_insured_event = "same"
        elif (
            self.core_insured_event in ("narrower_in_a", "narrower_in_b")
            and _WIDER_GEOGRAPHY_ONLY.search(self.reasoning or "")
            and not _SCOPE_NARROWING.search(self.reasoning or "")
        ):
            self.core_insured_event = "same"
        elif (
            self.core_insured_event in ("narrower_in_a", "narrower_in_b")
            and _ACCELERATED_DEATH_BENEFIT.search(self.reasoning or "")
            and not _SCOPE_NARROWING.search(self.reasoning or "")
        ):
            self.core_insured_event = "same"
        elif (
            self.core_insured_event in ("narrower_in_a", "narrower_in_b", "different")
            and _SHABAN_LAYER.search(_core_part(self.reasoning))
            and not _SCOPE_NARROWING.search(_core_part(self.reasoning))
            and not _CLOSED_ORGAN_OR_SURGERY_LIST.search(_core_part(self.reasoning))
        ):
            self.core_insured_event = "same"
        elif (
            self.core_insured_event in ("narrower_in_a", "narrower_in_b")
            and _SECONDARY_BENEFIT.search(_core_part(self.reasoning))
            and not _SCOPE_NARROWING.search(_core_part(self.reasoning))
            and not _CLOSED_ORGAN_OR_SURGERY_LIST.search(_core_part(self.reasoning))
        ):
            self.core_insured_event = "same"
        elif self.core_insured_event == "same" and _CLOSED_ORGAN_OR_SURGERY_LIST.search(self.reasoning or ""):
            # Menorah 128 (round 2): the judge wrote "Menorah's organ list is
            # closed" yet answered "same" for 2 of 8 pairs. A closed list of
            # organs/surgeries against an open one is narrower by the rule in
            # the prompt (disease lists are exempt - every CI appendix has one).
            self.core_insured_event = "narrower_in_a"
        if (
            self.core_payment_mechanism == "different"
            and _DIRECT_PAYMENT.search(_core_part(self.reasoning))
            and _core_part(self.reasoning).count("שיפוי") >= 2
            and not _LUMP_OR_ANNUITY.search(_core_part(self.reasoning))
        ):
            self.core_payment_mechanism = "same"
        event, payment = self.core_insured_event, self.core_payment_mechanism
        if event in ("narrower_in_a", "narrower_in_b", "different") or payment == "different":
            self.verdict = "different_coverage"
        elif event == "same" and payment == "same":
            self.verdict = "same_coverage"
        else:
            self.verdict = "uncertain"
        kept: list[MaterialDifference] = []
        for d in self.material_differences:
            if is_vague_difference(d.document_a, d.document_b, d.topic):
                continue
            a, b, shared_a, shared_b = split_shared_clauses(
                strip_guess_asides(d.document_a), strip_guess_asides(d.document_b), d.topic
            )
            if (
                (not a and not b)
                or is_near_identical_list_row(a, b, d.topic)
                or is_same_period_row(a, b, d.topic)
                or is_same_renewal_row(a, b, d.topic)
                or is_both_absent_row(a, b)
            ):
                continue
            if shared_a or shared_b:
                a = with_shared_note(a, shared_a, d.topic)
                b = with_shared_note(b, shared_b, d.topic)
            else:
                empty = emptied_side_text(d.topic)
                a, b = a or empty, b or empty
            kept.append(d.model_copy(update={"document_a": a, "document_b": b}))
        self.material_differences = kept
        return self


# 2026-12-20 re-judge: 8 mortgage rows "30 חודשים (900 ימים)" against
# "30 חודשים מלאים" (the same period) were shown as qualifying-period
# differences. A period row whose two sides give the same length, counted
# from the same point, is not a difference.
_PERIOD_TOPIC = re.compile(r"אכשרה|המתנה|הישרדות")
_PERIOD_FIGURE = re.compile(r"(\d+(?:\.\d+)?)\s*(חודש|יום|ימים|ימי|שנה|שנים)")
_PERIOD_NEGATIVE = re.compile(r"(?:^|\s)(?:אין|ללא|לא\s+(?:מוזכר|צוין|נקבע|קיימ))")
_PERIOD_ANCHORS = (re.compile(r"תחילת|הצטרפות"), re.compile(r"אבחנ|קרות|גילוי|האירוע"))


def _period_months(text: str) -> set[int]:
    out = set()
    # A bracketed conversion is the judge's own ("30 חודשים (730 ימים)"), not the appendix's.
    main = re.sub(r"\([^)]*\)", " ", text)
    for value, unit in _PERIOD_FIGURE.findall(main if _PERIOD_FIGURE.search(main) else text):
        v = float(value)
        months = v / 30 if unit in ("יום", "ימים", "ימי") else v * 12 if unit in ("שנה", "שנים") else v
        out.add(round(months))
    return out


def is_same_period_row(a: str, b: str, topic: str) -> bool:
    if not _PERIOD_TOPIC.search(topic or "") or _PERIOD_NEGATIVE.search(a) or _PERIOD_NEGATIVE.search(b):
        return False
    ma, mb = _period_months(a), _period_months(b)
    if not ma or ma != mb:
        return False
    return all(bool(rx.search(a)) == bool(rx.search(b)) for rx in _PERIOD_ANCHORS)


# 2026-12-21 page audit (Migdal 2350 transplants): ~55 rows on the page set
# "renews every two years" against "no information" or against "for life,
# renews every two years", and "the insurer may change terms on renewal"
# against "not stated". Every post-2016 health appendix renews every two
# years under its general conditions; none of the four appendices checked
# gives (or denies) a right to change terms in the appendix itself. A term /
# renewal row is a difference only when one side has another regime: a
# lifetime policy without renewal, a five-year term, a term tied to the basic
# policy or to a loan.
_RENEWAL_TOPIC = re.compile(r"תקופת (?:ה)?(?:ביטוח|פוליסה|נספח)|חידוש|התחדשות|שינוי (?:ה)?תנאים|זכות (?:ה)?שינוי")
_RENEWAL_NOT_TOPIC = re.compile(r"מקרי ביטוח|מקרה ביטוח|אכשרה|המתנה|הישרדות")
_TWO_YEAR = re.compile(r"שנתיים|24 חודשים")
_RENEWAL_SILENT = re.compile(r"לא (?:נמצא|מוזכר|צוין|מצוין|מופיע|מפורט)|אין (?:מידע|התייחסות|ציון)")
_OTHER_REGIME = re.compile(
    r"אין חידוש|ללא חידוש|לא (?:ת|י)חודש|חמש שנים|5 שנים|שלוש שנים|3 שנים|הביטוח היסודי|פירעון|הלוואה|תקופה קצובה"
)


def is_same_renewal_row(a: str, b: str, topic: str) -> bool:
    if not _RENEWAL_TOPIC.search(topic or "") or _RENEWAL_NOT_TOPIC.search(topic or ""):
        return False

    def standard(text: str) -> bool:
        return not _OTHER_REGIME.search(text) and bool(_TWO_YEAR.search(text) or _RENEWAL_SILENT.search(text))

    return standard(a) and standard(b) and bool(_TWO_YEAR.search(a) or _TWO_YEAR.search(b))


class JudgeAnswer(BaseModel):
    """One question-bank answer (core/questions) as the judge sees it."""

    question: str
    status: str
    answer: str | None = None


class DocumentJudgeInfo(BaseModel):
    """The full comparison-relevant field set for one document, one side of a pair."""

    company_id: str
    appendix_name: str | None = None
    coverage_type: str | None = None
    coverage_name: str | None = None
    eligibility_conditions: str | None = None
    qualifying_period: str | None = None
    waiting_period: str | None = None
    age_range: str | None = None
    survival_period: str | None = None
    insurance_amounts: list[str] = []
    exclusions: list[str] = []
    restrictions: list[str] = []
    disease_list: list[str] = []
    # v2 (question-bank based) input - when `answers` is non-empty the judge
    # compares these instead of the old extraction fields above, which the
    # 2026-10 review found unreliable (period mix-ups, premium-table ages).
    category_id: str | None = None
    fingerprint: dict[str, str] = {}
    answers: list[JudgeAnswer] = []


_ANSWER_STATUS_HE = {
    "FOUND": "נמצא",
    "NOT_FOUND": "לא נמצא במסמך",
    "NOT_APPLICABLE": "לא רלוונטי",
    "AMBIGUOUS": "לא חד-משמעי",
}
# Keeps a 28-question pair comfortably inside a few thousand tokens. 700,
# not 400: a cut answer can lose the early-cancer cap or the second
# sub-coverage, and the judge then writes "not mentioned" (review round 2).
_MAX_ANSWER_CHARS = 700
# List answers run longer (exclusions up to ~1,200 chars on the page, 34 of
# 78 over 700; the new full-event list): cut at 700, a disease or a "למעט"
# at the end was lost and the judge wrote "not mentioned" (page audit round
# 3, 2026-12-20).
_LONG_ANSWER_QUESTIONS = (
    "מהם החריגים", "מהם האירועים המכוסים", "רשימה המלאה", "מקרים שבהם חריג", "מקרה שהנספח מחריג",
    "האם קיימת תקרה", "כיצד מחושב התגמול", "מוחרגים במפורש",
)
_MAX_LONG_ANSWER_CHARS = 2000
# Question ids never shown to the judge: "are there special definitions?"
# is answered with a list of term names, and the judge turned it into
# differences the client could not use (review round 2, 2026-11-30).
JUDGE_SKIPPED_QUESTIONS = frozenset({"base.special_definitions"})


# Short Hebrew company names, as the client reads them (the review page's
# "co"). A company missing here falls back to its id.
_COMPANY_SHORT_HE = {
    "aig": "AIG",
    "ayalon": "איילון",
    "clal": "כלל",
    "directinsurance": "ביטוח ישיר",
    "hachshara": "הכשרה",
    "harel": "הראל",
    "menorah": "מנורה",
    "migdal": "מגדל",
    "phoenix": "הפניקס",
}


def company_short_name(company_id: str) -> str:
    return _COMPANY_SHORT_HE.get(company_id, company_id)


# The judge sees its two sides as "מסמך A"/"מסמך B" and, despite the prompt,
# wrote "ב-A"/"שב-B" in ~19% of the 2026-11 review outcomes - meaningless to
# the reader, who sees company names. Rewritten in code to the company name.
# Only prefixed or labelled letters are touched: a bare "B" can be real text
# ("צהבת B", "מסלול A").
_IN_SIDE = re.compile(r"(?<![\w-])(ו?ש?)ב-?([AB])(?![A-Za-z0-9])")
_LABELLED_SIDE = re.compile(r"(?<![\w-])((?:ו?ש?[בלמ])?)ה?(?:מסמך|נספח)\s+([AB])(?![A-Za-z0-9])")
_PREFIXED_SIDE = re.compile(r"(?<![\w-])(ו?ש?[למ])-([AB])(?![A-Za-z0-9])")


def name_sides(text: str, name_a: str, name_b: str) -> str:
    """Replace the judge's A/B side references with the companies' names."""
    if not text or ("A" not in text and "B" not in text):
        return text
    names = {"A": name_a, "B": name_b}

    def join(prefix: str, name: str) -> str:
        return f"{prefix}-{name}" if prefix and name[:1].isascii() else prefix + name

    text = _LABELLED_SIDE.sub(lambda m: m.group(1) + "נספח " + names[m.group(2)], text)
    text = _IN_SIDE.sub(lambda m: m.group(1) + "אצל " + names[m.group(2)], text)
    return _PREFIXED_SIDE.sub(lambda m: join(m.group(1), names[m.group(2)]), text)


def side_names(doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> tuple[str, str]:
    name_a, name_b = company_short_name(doc_a.company_id), company_short_name(doc_b.company_id)
    if name_a == name_b:  # sister brands of one company: tell them apart by appendix
        name_a = f"{name_a} {doc_a.appendix_name or 'א'}"
        name_b = f"{name_b} {doc_b.appendix_name or 'ב'}"
    return name_a, name_b


# "(לא סרטן מוקדם)" after the main event reads as "early cancer is not
# covered" (review round 2, Clal 2670 vs Direct 220/1) - dropped in code in
# case the prompt is ignored.
# Only "(לא X)" / "(ולא X)": "(למעט מח עצם עצמית)" in a summary is real content.
_NEGATIVE_ASIDE = re.compile(r"\s*\((?:ולא|לא)\s[^()]{1,60}\)")


# "לא צוין במפורש במגדל" in a summary is a hedge; the plain fact is "not mentioned".
_NOT_EXPLICIT_IN_SUMMARY = re.compile(r"לא\s+(?:צוין|נאמר|צויין)\s+במפורש")


def drop_negative_asides(text: str) -> str:
    return _NOT_EXPLICIT_IN_SUMMARY.sub("לא מוזכר", _NEGATIVE_ASIDE.sub("", text or ""))


def apply_side_names(verdict: JudgeVerdict, name_a: str, name_b: str) -> JudgeVerdict:
    verdict.reasoning = name_sides(drop_negative_asides(verdict.reasoning), name_a, name_b)
    for d in verdict.material_differences:
        d.topic = name_sides(d.topic, name_a, name_b)
        d.document_a = name_sides(d.document_a, name_a, name_b)
        d.document_b = name_sides(d.document_b, name_a, name_b)
    return verdict


# Harel 516 (audit 2026-12-21): a 3-page "גילוי נאות" summary compared with full
# policy wordings gave ~34 of 89 rows "not mentioned at Harel vs exclusion X" -
# read as "Harel has no war exclusion", while the summary itself says it is the
# uniform policy. A summary side that only states absence is "not detailed here".
_DISCLOSURE_SUMMARY = re.compile(r"גילוי\s+נאות|תמצית")
_SUMMARY_SIDE_ABSENT = re.compile(
    r"^\s*(?:לא\s+(?:מוזכר|מוזכרת|מוזכרים|מוזכרות|הוזכר|נזכר|נמצא|נמצאו|צוין|צוינה|מצוין|מצוינת|מפורט|מפורטת|מפורטים|פורטו|מופיע|מוגדר)"
    r"|אין\s+(?:חריג|מידע|התייחסות|פירוט|אזכור|הגדרה|מגבלת)|לא\s+קיימ(?:ת|ים|ות)?\s+(?:חריג|מגבלת|הגדרה))")
SUMMARY_SIDE_TEXT = "לא מפורט במסמך: זהו מסמך גילוי נאות (תמצית), והתנאים המלאים מופיעים בפוליסה עצמה."


_WITH_FULL_POLICY = re.compile(r"ופוליסה|ותנאי|כולל\s+גילוי|ופוליסת")


def is_disclosure_summary(info: DocumentJudgeInfo) -> bool:
    """A "גילוי נאות" / "תמצית" document (1,061 of 1,082 such corpus docs are under 5
    pages); not one that ships with the full wording ("גילוי נאות ופוליסה")."""
    name = info.appendix_name or ""
    return bool(_DISCLOSURE_SUMMARY.search(name) and not _WITH_FULL_POLICY.search(name))


def mark_summary_absences(differences: list, doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> list:
    """On a disclosure-summary side, "not mentioned" is unknown, not "none": say so;
    a row where both sides then say nothing definite is dropped."""
    summary_a, summary_b = is_disclosure_summary(doc_a), is_disclosure_summary(doc_b)
    if not (summary_a or summary_b):
        return differences
    kept = []
    for d in differences:
        if summary_a and _SUMMARY_SIDE_ABSENT.search(d.document_a or ""):
            d.document_a = SUMMARY_SIDE_TEXT
        if summary_b and _SUMMARY_SIDE_ABSENT.search(d.document_b or ""):
            d.document_b = SUMMARY_SIDE_TEXT
        if d.document_a == d.document_b == SUMMARY_SIDE_TEXT or (
            SUMMARY_SIDE_TEXT in (d.document_a, d.document_b)
            and _SUMMARY_SIDE_ABSENT.search(d.document_b if d.document_a == SUMMARY_SIDE_TEXT else d.document_a or "")
        ):
            continue
        kept.append(d)
    return kept


def _format_side_v2(label: str, info: DocumentJudgeInfo) -> str:
    lines = [f"=== {label} (חברת {company_short_name(info.company_id)}) ==="]
    if info.appendix_name:
        lines.append(f"שם הנספח: {info.appendix_name}")
    if is_disclosure_summary(info):
        lines.append("סוג המסמך: גילוי נאות (תמצית) - לא כל התנאים מפורטים בו")
    if info.category_id:
        lines.append(f"קטגוריה: {info.category_id}")
    if info.fingerprint:
        lines.append("טביעת אצבע: " + "; ".join(f"{k}={v}" for k, v in info.fingerprint.items()))
    lines.append("תשובות לבנק השאלות:")
    for item in info.answers:
        status = _ANSWER_STATUS_HE.get(item.status, item.status)
        answer = " ".join((item.answer or "").split())
        limit = _MAX_LONG_ANSWER_CHARS if any(k in item.question for k in _LONG_ANSWER_QUESTIONS) else _MAX_ANSWER_CHARS
        if len(answer) > limit:
            answer = answer[:limit] + "…"
        lines.append(f"- {item.question} [{status}]" + (f": {answer}" if answer else ""))
    return "\n".join(lines)


def _format_side(label: str, info: DocumentJudgeInfo) -> str:
    if info.answers:
        return _format_side_v2(label, info)
    lines = [f"=== {label} (חברת {company_short_name(info.company_id)}) ==="]
    fields = [
        ("שם הנספח", info.appendix_name),
        ("סוג כיסוי", info.coverage_type),
        ("שם כיסוי", info.coverage_name),
        ("תנאי זכאות", info.eligibility_conditions),
        ("תקופת אכשרה", info.qualifying_period),
        ("תקופת המתנה", info.waiting_period),
        ("טווח גילאים", info.age_range),
        ("תקופת הישרדות", info.survival_period),
    ]
    for label_he, value in fields:
        if value:
            lines.append(f"{label_he}: {value}")
    for label_he, values in (
        ("סכומי ביטוח", info.insurance_amounts),
        ("חריגים", info.exclusions),
        ("הגבלות", info.restrictions),
        ("רשימת מחלות", info.disease_list),
    ):
        if values:
            lines.append(f"{label_he}: " + "; ".join(values))
    return "\n".join(lines)


def build_pair_prompt(doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> str:
    return _format_side("מסמך A", doc_a) + "\n\n" + _format_side("מסמך B", doc_b)


def judge_request_key(model: str, doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> str:
    """Hash of everything the model sees for this pair - same key, same
    request, so a stored reply can stand in for a new call."""
    payload = json.dumps(
        [model, _MAX_TOKENS, _SYSTEM_PROMPT, build_pair_prompt(doc_a, doc_b), _JUDGE_JSON_SCHEMA],
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_EXCLUSIONS_QUESTION = "מהם החריגים"
_NO_SUCH_EXCLUSION = re.compile(
    r"^\s*(?:אין חריג כזה|לא (?:מוזכר|הוזכר|צוין)(?: חריג כזה)?)(?: בנספח)?\.?\s*$"
)


def suicide_exclusion_clause(info: DocumentJudgeInfo) -> str:
    """The suicide clause of a document's own exclusions answer, or ""."""
    for answer in info.answers:
        if not answer.question.startswith(_EXCLUSIONS_QUESTION) or answer.status != "FOUND":
            continue
        for piece in re.split(r"[;\n]|(?:^|\s)\d{1,2}[.)]\s", answer.answer or ""):
            piece = re.sub(r"^\s*\d{1,2}[.)]\s*", "", piece)
            piece = re.split(r"\s\((?:חריגים|ראה|סייג)", piece)[0].strip(" ,;.")
            if _SUICIDE.search(piece) and not _STATES_ABSENCE.search(piece):
                return _suicide_items(piece)
    return ""


_SHARED_CLAUSE_MAX = 220


def _suicide_items(piece: str) -> str:
    """Only the suicide item of a comma list ("חריגים: מלחמה, התאבדות בשנה
    הראשונה, סמים") - the whole list was named as the shared exclusion and
    cut mid-word (agent audit 2026-12-20)."""
    body = re.sub(r"^[^:]{0,40}:\s*", "", piece) if ":" in piece[:42] else piece
    items = [x.strip(" ,;.") for x in re.split(r",(?!\d)", body)]
    if len(items) >= 3 or body is not piece:
        picked = [x for x in items if _SUICIDE.search(x)]
        if picked:
            body = ", ".join(picked)
    if len(body) > _SHARED_CLAUSE_MAX:
        body = body[:_SHARED_CLAUSE_MAX].rsplit(" ", 1)[0]
    return body.rstrip(" ,;-") + "."


def name_unmentioned_shared_suicide(
    differences: list[MaterialDifference], doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo
) -> list[MaterialDifference]:
    """Client round 4 again (2026-12-11, Harel 481 vs Menorah 689, Migdal
    541108103 vs Hachshara 1): the judge listed only the one differing
    exclusion (beneficiary-caused death) and the other side read "אין חריג
    כזה" with the suicide exclusion both have never mentioned. When both
    documents' own exclusions answers have a suicide clause and an exclusions
    row names it on neither side, each side gets it as a shared exclusion."""
    clause_a, clause_b = suicide_exclusion_clause(doc_a), suicide_exclusion_clause(doc_b)
    if not (clause_a and clause_b):
        return differences
    out: list[MaterialDifference] = []
    named = False
    for d in differences:
        topic = d.topic or ""
        # Once is enough: Phoenix 191 vs AIG Medicare got the note on every
        # exclusions row (agent audit 2026-12-20).
        if (
            not named
            and "חריג" in topic
            and not re.search(r"סייג|לחריג|לא חל", topic)
            and not _SUICIDE.search(f"{d.document_a} {d.document_b}")
        ):
            a = "" if _NO_SUCH_EXCLUSION.match(d.document_a or "") else d.document_a
            b = "" if _NO_SUCH_EXCLUSION.match(d.document_b or "") else d.document_b
            d = d.model_copy(
                update={
                    "document_a": with_shared_note(a, clause_a, topic),
                    "document_b": with_shared_note(b, clause_b, topic),
                }
            )
            named = True
        out.append(d)
    return out


# Ayalon "מימונית" (א"ל1) covers only surgeries "הכלול ברשימת הניתוחים";
# the judge caught it against 20 surgery appendices but answered "same"
# against Direct 92/01 (any surgery) without mentioning the list. Read the
# limit from the documents' own answers, not from the judge's wording.
_COVERED_ONLY_FROM_LIST = re.compile(
    r"(?:ו?ה?כלול|ה?מופיע|ה?מפורט)(?:ים|ה|ות)?\s+ברשימת\s+(?:ה)?ניתוחים"
    r"|רשימה סגורה של (?:איברים|ניתוחים)|מתוך רשימה סגורה"
)
_EVENT_QUESTIONS = ("מהו מקרה הביטוח", "מהם האירועים המכוסים")


def covers_only_a_closed_list(info: DocumentJudgeInfo) -> bool:
    return any(
        a.status == "FOUND" and a.question.startswith(_EVENT_QUESTIONS) and _COVERED_ONLY_FROM_LIST.search(a.answer or "")
        for a in info.answers
    )


# The reasoning is shown on the page card. Client notes: no guesses
# ("(לפי הניסוח, ייתכן שאינו מכוסה כלל...)", Menorah 709 vs Direct 202/01)
# and no "וכו'" (round 5).
_GUESS_ASIDE_NESTED = re.compile(r"\s*\((?:[^()]|\([^()]*\))*?(?:ייתכן|יתכן|ייתכנו)(?:[^()]|\([^()]*\))*\)")
_ETC = re.compile(r",?\s*וכו['׳]?(?![א-ת])")


def tidy_summary(text: str) -> str:
    text = _ETC.sub("", _GUESS_ASIDE_NESTED.sub("", text or ""))
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(x for x in sentences if not _GUESS.search(x)).strip()


def parse_judge_response(message_text: str, doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> JudgeVerdict:
    """The model's raw JSON -> JudgeVerdict, with the code backstops applied
    (used for fresh and for cached replies alike). Raises ValidationError."""
    verdict = JudgeVerdict.model_validate_json(message_text)
    verdict.reasoning = tidy_summary(verdict.reasoning)
    for difference in verdict.material_differences:
        difference.topic = _ETC.sub("", difference.topic)
    closed_a, closed_b = covers_only_a_closed_list(doc_a), covers_only_a_closed_list(doc_b)
    if verdict.core_insured_event == "same" and closed_a != closed_b:
        # Set directly: re-validating would let the in-network / geography
        # backstops turn it back into "same".
        verdict.core_insured_event = "narrower_in_a" if closed_a else "narrower_in_b"
        verdict.verdict = "different_coverage"
    verdict.material_differences = drop_false_frequency_claims(
        verdict.material_differences,
        " ".join(a.answer or "" for a in doc_a.answers),
        " ".join(a.answer or "" for a in doc_b.answers),
    )
    verdict.material_differences = name_unmentioned_shared_suicide(verdict.material_differences, doc_a, doc_b)
    verdict.material_differences = mark_summary_absences(verdict.material_differences, doc_a, doc_b)
    if verdict.verdict == "same_coverage" and not verdict.material_differences:
        verdict.reasoning = drop_unsupported_difference_sentence(verdict.reasoning)
    return apply_side_names(verdict, *side_names(doc_a, doc_b))


# 2026-12-21 page audit: 10 same-coverage pairs had no difference row left
# (the code backstops dropped renewal / wording rows) but the summary still
# said "the main differences are renewal wording, the right to change terms,
# the surplus split" - claims the reader cannot see anywhere and that were
# false. With no row left, the closing sentence says so.
_DIFF_SENTENCE = re.compile(r"ההבדל(?:ים)? העיקרי(?:ים)?")
NO_DIFFERENCES = "לא נמצאו הבדלים מהותיים בין הנספחים."


def drop_unsupported_difference_sentence(reasoning: str) -> str:
    m = _DIFF_SENTENCE.search(reasoning or "")
    if not m or re.search(r"לא נמצאו|אין הבדלים", reasoning[m.start():]):
        return reasoning
    return reasoning[: m.start()] + NO_DIFFERENCES


def submit_judge_batch(
    client: OpenAI, model: str, pairs: dict[str, tuple[DocumentJudgeInfo, DocumentJudgeInfo]]
) -> str:
    """Submit one batch request per candidate pair; returns the batch id.

    `pairs` maps a pair_id (caller's choice, e.g. "doc_a_id|||doc_b_id") to
    the two documents' judge-relevant fields.
    """
    lines = []
    for pair_id, (doc_a, doc_b) in pairs.items():
        body = {
            "model": model,
            "max_tokens": _MAX_TOKENS,
            "temperature": 0,
            "seed": 0,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": build_pair_prompt(doc_a, doc_b)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "judge_verdict", "schema": _JUDGE_JSON_SCHEMA, "strict": True},
            },
        }
        request = {
            "custom_id": pair_id,
            "method": "POST",
            "url": "/v1/chat/completions",
            "body": body,
        }
        lines.append(json.dumps(request, ensure_ascii=False))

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

    logger.info("Submitted judge batch %s (%d pairs)", batch.id, len(pairs))
    return batch.id


def collect_judge_results(client: OpenAI, batch_id: str) -> dict[str, JudgeVerdict | None]:
    """Return pair_id -> JudgeVerdict (None if that pair failed)."""
    batch = client.batches.retrieve(batch_id)
    results: dict[str, JudgeVerdict | None] = {}

    if batch.output_file_id:
        content = client.files.content(batch.output_file_id).text
        for line in content.splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            custom_id = entry["custom_id"]

            if entry.get("error"):
                logger.warning("Judge failed for %s: %s", custom_id, entry["error"])
                results[custom_id] = None
                continue

            message_text = entry["response"]["body"]["choices"][0]["message"]["content"]
            try:
                results[custom_id] = JudgeVerdict.model_validate_json(message_text)
            except ValidationError as exc:
                logger.warning("Judge schema validation failed for %s: %s", custom_id, exc)
                results[custom_id] = None

    if batch.error_file_id:
        error_content = client.files.content(batch.error_file_id).text
        for line in error_content.splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            custom_id = entry["custom_id"]
            if custom_id not in results:
                logger.warning(
                    "Judge request-level error for %s: %s", custom_id, entry.get("error")
                )
                results[custom_id] = None

    return results


# Substrings confirmed live in real 429 error bodies for a drained/expired
# OpenAI balance ("insufficient_quota"/"credit_balance_exhausted") - unlike
# an ordinary rate limit, this never clears on its own, so retrying (let
# alone letting *every other concurrent worker* keep retrying too) only
# burns wall-clock time. Confirmed live: with concurrency=150 and no fast
# fail, a drained balance mid-run kept ~150 workers retrying for over 20
# minutes (surfacing partly as RateLimitError, partly as APIConnectionError
# once the sustained retry storm itself started getting connections
# dropped) before the run gave up - `abort_event` cuts that to seconds.
_QUOTA_EXHAUSTED_MARKERS = ("insufficient_quota", "credit_balance_exhausted")


def _is_quota_exhausted(exc: Exception) -> bool:
    text = str(exc)
    return any(marker in text for marker in _QUOTA_EXHAUSTED_MARKERS)


async def judge_pair(
    client: AsyncOpenAI,
    model: str,
    doc_a: DocumentJudgeInfo,
    doc_b: DocumentJudgeInfo,
    rate_limiter: _RateLimiter,
    abort_event: asyncio.Event,
    new_responses: dict[str, str] | None = None,
) -> JudgeVerdict | None:
    """Judge one pair via a plain (non-batch) chat completion, with retries.

    Retries transient failures (rate limits, connection errors, 5xx) with
    exponential backoff - expected occasionally even with `rate_limiter`
    pacing requests (the token estimate is approximate, and other usage on
    the account isn't visible to it). Returns None only after exhausting
    retries or on a genuine schema-validation failure.

    Checks `abort_event` before spending a rate-limiter slot or making a
    request at all - once *any* call detects a drained account balance (see
    `_is_quota_exhausted`), it sets the event so every other in-flight/
    queued worker bails out immediately instead of independently
    rediscovering the same dead end.
    """
    if abort_event.is_set():
        return None

    estimated_tokens = _estimate_tokens(doc_a, doc_b)
    delay = 2.0
    max_tokens = _MAX_TOKENS
    for attempt in range(_MAX_RETRIES):
        await rate_limiter.acquire(estimated_tokens)
        try:
            response = await client.chat.completions.create(
                model=model,
                max_tokens=max_tokens,
                # Same pair, same answer: a re-run of the cancer pilot's 17
                # dropped pairs flipped 3 verdicts at the default temperature.
                temperature=0,
                seed=0,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": build_pair_prompt(doc_a, doc_b)},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "judge_verdict",
                        "schema": _JUDGE_JSON_SCHEMA,
                        "strict": True,
                    },
                },
            )
            message_text = response.choices[0].message.content
            verdict = parse_judge_response(message_text, doc_a, doc_b)
            if new_responses is not None:
                new_responses[judge_request_key(model, doc_a, doc_b)] = message_text
            return verdict
        except ValidationError as exc:
            if response.choices[0].finish_reason == "length" and max_tokens < _MAX_TOKENS_ON_CUTOFF:
                logger.info("Judge reply cut off at %d tokens; asking again with %d", max_tokens, _MAX_TOKENS_ON_CUTOFF)
                max_tokens = _MAX_TOKENS_ON_CUTOFF
                continue
            logger.warning("Judge schema validation failed: %s", exc)
            return None
        except (RateLimitError, APIConnectionError, APIStatusError) as exc:
            if _is_quota_exhausted(exc):
                if not abort_event.is_set():
                    logger.warning("Account balance exhausted - aborting remaining pairs: %s", exc)
                abort_event.set()
                return None
            if attempt == _MAX_RETRIES - 1:
                logger.warning("Judge call failed after %d attempts: %s", _MAX_RETRIES, exc)
                return None
            await asyncio.sleep(delay)
            delay *= 2
    return None


async def judge_pairs_concurrent(
    model: str,
    pairs: dict[str, tuple[DocumentJudgeInfo, DocumentJudgeInfo]],
    concurrency: int,
    on_result: "callable[[str, JudgeVerdict | None], None]",
    api_key: str | None = None,
    use_cache: bool = True,
) -> bool:
    """Returns True when the run was cut short by an exhausted account
    balance (some pairs then got no verdict). Judge every pair concurrently (bounded by `concurrency` *and* by a
    shared `_RateLimiter` tracking the account's real TPM/RPM budget),
    calling `on_result(pair_id, verdict)` as each one finishes - lets the
    caller checkpoint incrementally instead of holding everything in memory
    until the very end (so a crash partway through doesn't lose completed
    work).

    `concurrency` alone isn't a safe throttle (confirmed live: concurrency=40
    with no rate awareness exhausted the account's real 200k-TPM/500-RPM
    budget for gpt-4.1-mini within the first second and every request failed
    even after 5 retries, since new requests kept arriving faster than the
    budget refilled) - `_RateLimiter` is what actually keeps this under the
    account's throughput; `concurrency` here just bounds how many requests
    can be in flight waiting on it at once.

    `api_key` is passed explicitly (rather than relying on AsyncOpenAI's
    default OPENAI_API_KEY env-var lookup) because this project reads
    secrets from .env via pydantic-settings, which populates `Settings`,
    not the process environment.
    """
    new_responses: dict[str, str] = {}
    to_call = pairs
    if use_cache:
        keys = {pid: judge_request_key(model, a, b) for pid, (a, b) in pairs.items()}
        cached = load_cached_responses(set(keys.values()))
        to_call = {}
        for pair_id, (doc_a, doc_b) in pairs.items():
            text = cached.get(keys[pair_id])
            if text is None:
                to_call[pair_id] = (doc_a, doc_b)
                continue
            try:
                verdict = parse_judge_response(text, doc_a, doc_b)
            except ValidationError:
                to_call[pair_id] = (doc_a, doc_b)
                continue
            on_result(pair_id, verdict)
        logger.info(
            "Judge cache: %d/%d pairs unchanged since a stored reply - sending %d to the model.",
            len(pairs) - len(to_call),
            len(pairs),
            len(to_call),
        )

    client = AsyncOpenAI(api_key=api_key)
    semaphore = asyncio.Semaphore(concurrency)
    rate_limiter = _RateLimiter(_TOKENS_PER_MINUTE, _REQUESTS_PER_MINUTE)
    abort_event = asyncio.Event()

    async def _worker(pair_id: str, doc_a: DocumentJudgeInfo, doc_b: DocumentJudgeInfo) -> None:
        async with semaphore:
            verdict = await judge_pair(client, model, doc_a, doc_b, rate_limiter, abort_event, new_responses)
        on_result(pair_id, verdict)

    try:
        await asyncio.gather(*(_worker(pid, a, b) for pid, (a, b) in to_call.items()))
    finally:
        await client.close()
        if use_cache:
            # Saved even when the run is aborted: paid-for replies are kept.
            save_cached_responses(model, new_responses)
    if abort_event.is_set():
        logger.warning(
            "Run aborted early due to exhausted account balance - re-run once credit is added "
            "to pick up where this left off (unjudged pairs weren't checkpointed as failures)."
        )
    return abort_event.is_set()
