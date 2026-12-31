"""PDF-grounding checks of the review page data (client, 2026-12-28, blind audit of #31 Migdal 2360 surgeries, d35.pdf).

The comparison checks of scripts/qa_all_48.py verify the page's rules; these verify the extracted answers themselves against the raw PDF
text: the pipeline's page reading (core.pdf_processing.page_text_cache, OCR on the scanned PDFs d22 / d40 / d41 / d43 / d69) plus a
second, independent reading by `pdftotext` (poppler) for the text PDFs. A word is "in the PDF" when either reading holds it.

  16  no hallucinated exclusion / coverage: every point of the exclusion and coverage answers keeps its core words in the PDF
      (#31 d35: "ניתוחים לדיסק מאבחנה אחרי מקרה הביטוח" - "דיסק" is nowhere in d35.pdf).
  17  no missing numbered exclusion: every numbered clause of the PDF's exclusions section (חריגים / סייגים) is named by one of the
      appendix's exclusion answers or by its carve-out answer (#31 d35 §5.2 infertility / sterilization / abortion).
  18  no reversed carve-out: no exclusion point whose words the PDF prints only as a covered exception (למעט / ואולם / יכוסה) of an
      exclusion clause (#31 d35 §5.3.2 bariatric surgery BMI > 36 with diabetes / blood pressure, or BMI > 40).
  19  no wrong "not covered" provider limit: no answer says a service outside the insurer's network is not covered when the PDF pays
      for it there (#31 d35 §4.3.2: a substitute treatment by another provider up to the maximum on Migdal's website).
  23  clause citations: an exclusion / coverage / term answer's cited pages hold its content - never only the disclosure summary or the
      page before or after (#31 §5.3 / §5.9 are on p.4, not p.3).

Checks 20-22 (false green "✓ אין חריג כזה", false "לא מפורט בנספח" in pair cards, deductible on one specific service) run on the
rendered views in qa_all_48.py.
"""
from __future__ import annotations

import re
import subprocess
from functools import lru_cache
from pathlib import Path

from core.matching.strict_words import TOKEN, WordIndex, compat, content_words, norm, word_stems

ROOT = Path(__file__).resolve().parent.parent
_CACHE = ROOT / "data" / "processed" / "qa_pdftotext"
_BIDI = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

# Answers whose points are exclusion items / cover items.
EXCL_QS = ("base.exclusions", "base.accident_war_military_exclusions", "base.limitations", "critical_illness.excluded_states")
COVER_QS = ("base.covered_scope", "base.covered_events", "base.insured_event", "base.extensions_exist", "surgeries.types_covered",
            "critical_illness.full_event_list", "critical_illness.partial_states_covered", "base.exceptions_to_exceptions")


@lru_cache(maxsize=None)
def pdftotext_pages(path: str) -> tuple[str, ...]:
    """The PDF read by poppler's pdftotext, page by page (form feed), bidi marks dropped; cached by file name and size."""
    p = Path(path)
    _CACHE.mkdir(parents=True, exist_ok=True)
    cache = _CACHE / f"{p.stem}_{p.stat().st_size}.txt"
    if cache.exists():
        raw = cache.read_text(encoding="utf-8")
    else:
        try:
            raw = subprocess.run(["pdftotext", "-enc", "UTF-8", str(p), "-"], capture_output=True, check=True).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.CalledProcessError):
            raw = ""
        cache.write_text(raw, encoding="utf-8")
    return tuple(_BIDI.sub("", t) for t in raw.split("\f"))


class Source:
    """Both readings of one PDF: the pipeline's pages (OCR where scanned) and pdftotext's."""

    def __init__(self, pdf, path: Path):
        self.pdf = pdf
        self.pages = pdf.pages
        alt = list(pdftotext_pages(str(path)))
        self.alt = alt[: pdf.n] + [""] * max(0, pdf.n - len(alt))
        self.alt_idx = WordIndex(self.alt)
        self.scanned = sum(len(t.strip()) for t in self.alt) < 200

    def has_word(self, w: str) -> bool:
        return bool(self.pdf.positions(w) or self.alt_idx.positions(w))

    def pages_of(self, words: list[str], win: int = 24) -> set[int]:
        """Pages of a window holding every word, in either reading."""
        out = set(self.pdf.window_pages(words, win=win))
        idx = self.alt_idx
        ws = list(dict.fromkeys(words))
        w2 = max(win, 3 * len(ws))
        hits = sorted({(i, k) for k, w in enumerate(ws) for i in idx.positions(w)})
        for a, (i0, _) in enumerate(hits):
            inside = [(i, k) for i, k in hits[a:] if i < i0 + w2]
            if len({k for _, k in inside}) == len(ws):
                out |= {idx.page[i] for i, _ in inside}
        return out


# ---------------------------------------------------------------- 16: hallucinated words
# Words an answer uses in its own voice (paraphrase, summary, legal framing): never what decides a clause, so their absence from the
# PDF says nothing. Normalized (final letters plain) at load.
_FRAME = set("""
חריג חריגים מוחרג מוחרגים מוחרגת מוחרגות מוחרגה החרגה החרגת סייג סייגים כיסוי כיסויים מכוסה מכוסים מכוסות מכסה לכיסוי בכיסוי
אינו אינה אינם אינן נכלל נכללים כלול כלולה כלולים כוללים כולל כוללת כוללות לרבות ובכלל בכלל מסוים מסוימת מסוימים מסוימות מסויים מסויימים
מסויימות שונים שונות אחרים אחרות אחר אחרת נוסף נוספים נוספות נוספת בלבד במפורש מפורש מפורט מפורטים מפורטות פירוט צוין מצוין מצוינת
קיים קיימת קיימים קיימות אפשרות ניתן ניתנת הנספח נספח הפוליסה פוליסה המסמך מסמך תוכנית התוכנית תכנית התכנית במסגרת מסגרת
בסף סף בתנאים בתנאי בתנאי תנאי תנאים מוגבל מוגבלת מוגבלים הגבלה הגבלת מגבלה מגבלת תקרה תקרת מקסימום מירבי מרבי מרבית עליון
סכום סכומי הסכום תשלום תשלומים התשלום משולם משולמת ישולם תגמול תגמולי תגמולים פיצוי פיצויים החזר החזרים שיפוי השיפוי
מקרה מקרים מקרי במקרה במקרים הנובע הנובעים הנובעות הנובעת נובע נובעים כתוצאה תוצאה עקב בשל בגין בעקבות הקשור הקשורים הקשורות קשור קשורים
שארע שאירע אירע התרחש התרחשות התרחשה לאחר אחרי לפני טרם במהלך תוך בתקופת בתקופה תקופת תקופה התקופה מועד במועד
ניתוחים ניתוח טיפולים טיפול טיפולי שירות שירותים שירותי הוצאות הוצאה עלות עלויות רפואי רפואית רפואיים רפואיות
מבוטח המבוטח מבוטחת מבטח המבטח החברה חברה ביטוח הביטוח ביטוחי
אבחנה אבחון מאבחנה באבחנה אבחנת גילוי מחלה מחלות מצב מצבים
אחד אחת שניים שתיים שלושה שלוש ארבעה ארבע ארבעת חמישה חמש לפחות כגון למשל ועוד וכו חוסר היעדר העדר דרישה דורש חובה חייב חייבת מותנה מותנית
לעניין לענין עונה עונות להלן לעיל הקבועה הקבוע תאריך מדינת ישראל מוגדרת המוגדרת מוגדר פרקי מפרקי פרק חוזה בחוזה לפוליסת בריאות בסיסית הוראות בהוראות הפיקוח פיננסים התשפ התשמ התשס כהגדרתה כהגדרתו
מחליף מחליפי מחליפים המחליף בישראל בארץ אגב כששב חפיפה שבהם שבהמ קטנים קטנימ קטן למשך משך מופחת המופחת מופחתת תמצית מהתמצית עונה ומעלה פתוחה הרחבה הרחבות הרחבת סופו סיומו תומו בשקלים שקלים מנוכה מנוכים ניכוי עצמם עצמו עצמה נחשב נחשבים נספר נספרים
הערה רשימה הרשימה רשימת טבלה טבלת עמוד שבעמוד התשס התשנ התשמ חוק החוק תקנות
ישירות ישיר עקיף בעקיפין במישרין מלא מלאה במלואו במלואה חלקי חלקית לפי בהתאם עד מעל מתחת יותר פחות גבוה נמוך
מזכה שמזכה המזכה מזכים זכאות הזכאות זכאי נשמרת נשמר נשמרים שנעשו שנעשה שנעשית נעשו נעשה נעשית שבוצעו שבוצע בוצעו שנעשתה נעשתה נפגעת נפגע תיפגע ייפגע מבלי לשלול שולל שוללת לגרוע גורע יגרע תגרע פוגע פוגעת נדרש נדרשת במתן מתן יהא יהיה חייב הסובל סובל סובלת מבעיות בעיות בעיית
""".split())
_FRAME = {norm(w) for w in _FRAME}


def _framing(w: str) -> bool:
    if w in _FRAME:
        return True
    w2 = re.sub(r"^(?:וכש|כשה|כש|שכ)", "", w)
    return any(s in _FRAME for s in word_stems(w) | word_stems(w2)) or (w2 != w and len(w2) >= 3 and _framing_core(w2))


def _framing_core(w: str) -> bool:
    return w in _FRAME or any(s in _FRAME for s in word_stems(w))


_SPLIT = re.compile(r"\s*[;\n⁞]\s*|(?<!\d)\.(?!\d)\s*|(?<![\d])\s*,\s*(?=\D)")


def answer_items(d: dict, qs: tuple[str, ...]) -> list[tuple[str, str]]:
    """(question, item) of the answers' segments and short points."""
    out = []
    for q in qs:
        a = d["qa"].get(q)
        if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1]:
            continue
        for seg in _SPLIT.split(a[1]):
            seg = seg.strip(" .:")
            if len(seg) >= 6:
                out.append((q, seg))
        for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or []):
            out.append((q + " (short)", p))
    return out


def missing_words(src: Source, item: str) -> list[str]:
    """The item's content words (4 letters or more, not framing) that neither reading of the PDF has."""
    out = []
    for w in content_words(item):
        if len(w) < 4 or w.isdigit() or _framing(w):
            continue
        if not word_in(src, w):
            out.append(w)
    return out


# Spelling: full / defective spelling ("קונבנציונלי" / "קונבנציונאלי", "סוכרת" / "סכרת", "ראייה" / "ראיה") - the word without its
# vowel letters (ו י א) after its prefix.
_MATRES = str.maketrans("", "", "ויא")


def skeleton(w: str) -> str:
    return norm(w).translate(_MATRES)


# Words of one meaning: an answer may use any of the group when the PDF prints another one.
_EQUIV = [set(g.split()) for g in """
מוות מות פטירה נפטר נפטרה פטירת המוות למוות מותו
מותו ימות הישרדות שרידות
התאבדות התאבד איבוד דעת לדעת עצמית עצמי
איידס HIV חיסוני החיסוני
situ באתרו מקומי מקומית cis טרום
טרור איבה חבלני חבלה מלחמתית מלחמה
צבאי צבאית צבא ביטחוני בטחוני משטרתי
סמים סם משכרים שכרות אלכוהול אלכוהוליזמ מסוממ
אירוע מקרה התרחשות אירועימ
פנייה פניה לפנות פונה
הישרדות שרידות ישרוד שרד בחיימ חיימ
קיזוז לקזז יקוזז ניכוי לנכות ינוכה מנוכה
הפסקת הפסקה יפסק תסתיים פקיעת פוקע יפקע סיום
שיבה חזרה הטסה החזרה
שיתוף לשתף פעולה
חפיפה כפל במקביל
סיום תום סוף גמר פקיעת
השתלה השתלת השתלות איברים איבר
שיקום שחזור שיקומי לשיקום
סכרת סוכרת סוכר סכר סוכרתי
""".strip().split("\n")]
_EQUIV = [{norm(w) for w in g} for g in _EQUIV]


def _one_off(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:k] + b[k + 1:] == a for k in range(len(b)))


class SkeletonIndex:
    def __init__(self, pages: list[str]):
        self.sk = set()
        for t in pages:
            for tok in TOKEN.findall(t):
                for x in (tok, tok[::-1]):
                    for s in word_stems(x):
                        self.sk.add(skeleton(s))
                    self.sk.add(skeleton(x))


def word_in(src: "Source", w: str) -> bool:
    if src.has_word(w):
        return True
    if not hasattr(src, "_sk"):
        src._sk = SkeletonIndex(list(src.pages) + list(src.alt))
    # prefixes of two or three letters ("ולהתנגדות" = "התנגדות"): word_stems strips one
    for k in (2, 3):
        if len(w) - k >= 4 and re.match(r"^[ובלהמשכ]{%d}" % k, w) and src.has_word(w[k:]):
            return True
    sks = {skeleton(s) for s in word_stems(w)} | {skeleton(w)} | {skeleton(w[k:]) for k in (1, 2, 3) if len(w) - k >= 4 and re.match(r"^[ובלהמשכ]{%d}" % k, w)}
    if any(s in src._sk.sk or any(len(s) >= 3 and (x.startswith(s) and len(x) - len(s) <= 2) for x in src._sk.sk if x[:2] == s[:2])
           for s in sks):
        return True
    # a typo or an OCR slip in a long word ("קונבציונלי" in AIG's PDF, "כימוטרפיים" / "כימותרפיים"): one letter off
    for s in sks:
        if len(s) >= 6 and any(abs(len(x) - len(s)) <= 1 and _one_off(s, x) for x in src._sk.sk if x[:1] == s[:1]):
            return True
    for g in _EQUIV:
        if any(compat(s, x) for s in word_stems(w) for x in g):
            if any(src.has_word(x) for x in g):
                return True
    return False


_NEGATED = re.compile(r"^\s*(?:[^:]{0,40}:\s*)?(?:אין|לא|ללא|הנספח אינו|אינו)\s")


def ungrounded(src: "Source", item: str) -> list[str] | None:
    """The item's missing core words when they are half or more of its distinctive words (an item that only paraphrases one word of a
    clause it otherwise quotes - "ספורט מסוכן: אגרוף, היאבקות" for "פעילות מסוג אגרוף, היאבקות" - is grounded)."""
    if _NEGATED.match(item):
        return None  # "אין חריג מלחמה" says the PDF lacks it
    dw = [w for w in content_words(item) if len(w) >= 3 and not w.isdigit() and not _framing(w)]
    if not dw:
        return None
    miss = [w for w in dw if len(w) >= 4 and not word_in(src, w)]
    return miss if miss and len(miss) * 2 >= len(dw) else None


# ---------------------------------------------------------------- the numbered exclusions section (17, 18)
_HEAD_NUM = re.compile(r"(?<![\d.])\.?\s*(\d{1,2})\s*\.?\s*[-–]?\s*(?:ה)?(?:חריגים|סייגים|חריגי)(?![א-ת])")
_HEAD_CHAP = re.compile(r"פרק\s+[א-ת\d]{1,2}['׳\"]?\s*[-–:]?\s*(?:ה)?(?:חריגים|סייגים)(?![א-ת])")
_NUM = re.compile(r"(?<![\d])\.?\s?(\d{1,2}(?:(?: \.|\. |\.)\d{1,2}){0,3})\s?\.?(?=\s?[א-ת\"'(A-Za-z])")
_CARVE = re.compile(r"(?<![א-ת])(?:למעט|ואולם|אולם|פרט\s+ל|אלא\s+אם|יכוסה|יכוסו|תכוסה|על\s+אף\s+האמור|למרות\s+האמור|לא\s+יחול|לא\s+יחולו|מלבד)(?![א-ת])")
_BOILER = re.compile(r"לא\s+יחולו\s+החריגים|ובמקומם\s+יבואו|(?:חייב|אחראי|פטור)\S*\s+[^.]{0,160}(?:הבאים|שלהלן|להלן)\s*:?\s*$"
                     r"|^[^.]{0,200}(?:כדלקמן|המקרים\s+הבאים|מהמקרים\s+הבאים|מן\s+האירועים\s+הנקובים)\s*:?\s*$")


def _logical_pages(src: Source) -> list[str]:
    """The pipeline's pages (repaired glyphs, OCR on scanned pages); pdftotext's when they hold no exclusions heading."""
    return list(src.pages)


def _succ(prev: tuple[int, ...], nxt: tuple[int, ...]) -> bool:
    """nxt may follow prev in a numbered list: the next sibling, a first child, or the next sibling of an ancestor (same top)."""
    if len(nxt) == len(prev) + 1 and nxt[:-1] == prev and nxt[-1] == 1:
        return True
    for k in range(len(prev), 0, -1):
        if len(nxt) == k and nxt[:-1] == prev[:k - 1] and nxt[-1] == prev[k - 1] + 1:
            return True
    return False


def _clauses_from(flat: str, pos: int, top: int | None, page_at) -> list[dict]:
    nos: list[tuple[tuple[int, ...], int, int]] = []
    prev = None
    end_at = len(flat)
    for m in _NUM.finditer(flat, pos):
        t = tuple(int(x) for x in re.findall(r"\d+", m.group(1)))
        if top is not None:
            if t[0] != top:
                if t == (top + 1,) or t[:1] == (top + 1,) and len(t) >= 1 and m.start() > pos and re.match(r"\s?[א-ת]", flat[m.end():m.end() + 2]):
                    if prev is not None and t[0] == top + 1:
                        end_at = m.start()
                        break
                continue
            t = t[1:] or None
            if t is None:
                continue
        if prev is None:
            if t == (2,) and m.start() - pos < 500 and top is not None:
                # "8.1" lost in the reading (glued to the heading): the text from the heading to 8.2 is clause 8.1
                nos.append(((1,), pos, pos))
            elif t != (1,):
                continue
        elif not _succ(prev, t):
            if len(t) == 1 and top is None and t[0] == 1:
                continue
            continue
        if nos and m.start() - nos[-1][2] > 2500:
            break
        before = flat[max(0, m.start() - 10):m.start()]
        if re.search(r"(?:סעיף|סעיפים|בסעיף|לסעיף|ו-?)\s*$", before):
            continue
        nos.append((t, m.start(), m.end()))
        prev = t
        if len(nos) > 60:
            break
    out = []
    for k, (t, a, b) in enumerate(nos):
        end = nos[k + 1][1] if k + 1 < len(nos) else min(end_at, b + 700)
        text = flat[b:end].strip(" .")
        if k + 1 == len(nos):
            # the last clause read ends at the next numbered item of any kind ("... מ- 40 . 9.4 . ניתוח")
            nx = re.search(r"(?<![\d])\.?\s?\d{1,2}(?:\.\d{1,2}){1,3}\s?\.?\s?(?=[א-ת])", text[10:])
            if nx:
                text = text[:10 + nx.start()].strip(" .")
        no = ".".join(map(str, ((top,) if top is not None else ()) + t))
        parent = ".".join(no.split(".")[:-1]) if len(t) >= 2 else None
        out.append({"no": no, "page": page_at(a), "text": text[:700], "parent": parent})
    return out


def exclusion_clauses(src: Source) -> list[dict]:
    """The numbered clauses of the PDF's exclusions chapter ("5. חריגים לאחריות המבטח" ... 5.1, 5.2, 5.3.1 ...; "פרק ד' - סייגים
    לחבות המבטח" ... 1, 2, 3) up to the next chapter: {no, page, text, parent}. The numbers run in sequence (a cross-reference to
    another section is skipped). A PDF without a numbered exclusions chapter gives none."""
    best: list[dict] = []
    for pages in (list(src.pages), list(src.alt)):
        flat, starts = "", []
        for n, t in enumerate(pages, 1):
            starts.append((len(flat), n))
            flat += re.sub(r"\s+", " ", t) + " "
        page_at = lambda pos, starts=starts: max(n for st, n in starts if st <= pos)  # noqa: E731
        for h in list(_HEAD_NUM.finditer(flat)) + list(_HEAD_CHAP.finditer(flat)):
            if re.search(r"(?:סעיף|בסעיף|לסעיף|ראה)\s*\"?$", flat[max(0, h.start() - 12):h.start()]):
                continue
            top = int(h.group(1)) if h.re is _HEAD_NUM else None
            got = _clauses_from(flat, h.end(), top, page_at)
            if top is not None and not got:
                got = _clauses_from(flat, h.end(), None, page_at)
            # the first clause sits right after the heading (a TOC line or a cross-reference has none)
            if got and len(got) > len(best) and 0 <= flat.find(got[0]["text"][:30], h.end()) - h.end() < 700:
                best = got
    return best


def _clause_head(text: str) -> str:
    """The clause's own wording, before a definition ("לעניין זה") or a long list."""
    return re.split(r"לעניין\s+זה|לענין\s+זה|;\s|כהגדרתו|כהגדרתה|(?<!\d)\.(?!\d)", text, maxsplit=1)[0][:320]


_EXCL_KIND = re.compile(r"exclu|limitation|preexisting|congenital|war|waiting|qualifying|survival|exceptions|age_lim|termination|eligib")


def own_segments_all(d: dict, kind: re.Pattern | None = _EXCL_KIND) -> list[str]:
    """The segments and short points of the appendix's answers (of the exclusion-like questions by default)."""
    out = []
    for q, a in d["qa"].items():
        if kind is not None and not kind.search(q):
            continue
        if a and a[1]:
            out += [x for x in _SPLIT.split(a[1]) if x.strip()]
            # whole sentences too: "לפני תחילת הביטוח, לאחר תום תקופת הביטוח או במהלך תקופת האכשרה" is one item split by its commas
            out += [x for x in re.split(r"\s*[;\n⁞]\s*|(?<!\d)\.(?!\d)\s*", a[1]) if "," in x]
        out += list((((d.get("qs") or {}).get(q) or {}).get("pts") or []))
    return out


def _intro(clauses: list[dict], k: int) -> bool:
    """A clause that only opens its sub-list ("המבטח לא יהא חייב ... בגין אחד מן האירועים הנקובים בסעיפים שלהלן:")."""
    c = clauses[k]
    kids = k + 1 < len(clauses) and clauses[k + 1]["parent"] == c["no"]
    return bool(_BOILER.search(c["text"][:160])) or kids and bool(re.search(r"הבאים|שלהלן|להלן|כדלקמן|הנקובים", c["text"][:260]))


_PROCEDURAL = re.compile(r"^\s*(?:אין\s+באמור|למען\s+הסר\s+ספק|מובהר\s+בזאת|יובהר)")


def _garbled(text: str) -> bool:
    if _PROCEDURAL.match(text):
        return True
    he = re.findall(r"[א-ת]{2,}", text[:200])
    return len(he) < 3 or text.count("�") > 3 or text.count("#") > 2


def missing_clauses(d: dict, src: "Source") -> list[dict]:
    cl = exclusion_clauses(src)
    segs = own_segments_all(d)
    return [c for k, c in enumerate(cl) if not _intro(cl, k) and not _garbled(c["text"]) and not clause_named(d, c, segs)]


def _seg_hits(seg_stems: list[set[str]], words: list[str]) -> int:
    return sum(any(any(compat(a, b) or len(skeleton(a)) >= 4 and skeleton(a) == skeleton(b) for b in seg_stems) for a in word_stems(w))
               or _equiv_hit(w, seg_stems) for w in words)


_INTRO_HEAD = re.compile(r"^[^:]{0,240}(?:אחראי|חייב|פטור)[^:]{0,200}:\s*")


def clause_body(text: str) -> str:
    """The clause without an opening "החברה לא תהא אחראית ... :" (Menorah 709 §8.1, Direct 92/01 §8.1)."""
    m = _INTRO_HEAD.match(text)
    return text[m.end():] if m and len(text) - m.end() >= 15 else text


def clause_keywords(clause: dict) -> list[str]:
    kw = lambda t: list(dict.fromkeys(w for w in content_words(t) if len(w) >= 4 and not w.isdigit() and not _framing(w)))  # noqa: E731
    body = clause_body(clause["text"])
    head = kw(_clause_head(body))
    return head if len(head) >= 2 else kw(body[:300])


def _equiv_hit(w: str, seg_stems: set[str]) -> bool:
    for g in _EQUIV:
        if any(compat(s, x) for s in word_stems(w) for x in g):
            return any(compat(a, b) for a in g for b in seg_stems)
    return False


def clause_named(d: dict, clause: dict, segs: list[str] | None = None) -> bool:
    """One segment of the appendix's own answers holds two of the clause's key words (all of them when it has one or two)."""
    segs = segs if segs is not None else own_segments_all(d)
    # the post-termination exclusion ("לאחר תום תקופת הביטוח") is named only by its own words - a qualifying-period answer that says
    # "מתחילת הביטוח" is not it (client, 2026-12-28: "לאחר תום/סיום הביטוח")
    if re.search(r"(?:לאחר|אחרי)\s+(?:תום|סיום|תאריך\s+סיום)", clause["text"][:260]) and not any(
            re.search(r"(?:לאחר|אחרי)\s+(?:ה)?(?:תום|תומה|סיום|סיומה|סוף|סופה|סופו|תקופת|תקופה|גמר|פקיעת)|(?:תום|סיום|סוף)\s+(?:תקופת\s+)?(?:ה)?ביטוח", x) for x in segs):
        return False
    if re.search(r"מצב\s+(?:ה)?רפואי\s+(?:ה)?קודם|גורם\s+ממשי|לפני\s+הצטרפותו", clause["text"][:400]) and any(
            re.search(r"מצב\s+(?:ה)?(?:רפואי\s+)?(?:ה)?קודם|קודם", x) for x in segs):
        return True
    kw = clause_keywords(clause)
    if not kw:
        return True
    need = min(2, len(kw))
    for seg in segs:
        st = set().union(*(word_stems(t) for t in TOKEN.findall(seg))) if TOKEN.findall(seg) else set()
        if _seg_hits(st, kw) >= need:
            return True
    return False


# ---------------------------------------------------------------- 18: an exclusion point that is the PDF's covered carve-out
_EXCEPT_IN_ITEM = re.compile(r"(?<![א-ת])(?:למעט|פרט\s+ל|אלא\s+אם|מלבד|חוץ\s+מ|יכוסה|מכוסה|מכוסים|אינו\s+חל|לא\s+חל|החרגה\s+מהחרגה|חריג\s+לחריג)")


def _tokens(text: str) -> list[str]:
    return TOKEN.findall(text)


def _window_at(toks: list[str], words: list[str], win: int = 18) -> list[int]:
    """Start indices of windows of `toks` holding every word of `words`."""
    pos = {k: [i for i, t in enumerate(toks) if any(compat(a, b) for a in word_stems(w) for b in word_stems(t))] for k, w in enumerate(words)}
    if any(not v for v in pos.values()):
        return []
    out = []
    for i0 in sorted({i for v in pos.values() for i in v}):
        if all(any(i0 <= i < i0 + win for i in v) for v in pos.values()):
            out.append(i0)
    return out


def carve_out_only(d: dict, src: "Source", item: str) -> dict | None:
    """The exclusions-chapter clause that prints the item's words only after a carve-out word (למעט / ואולם / יכוסה ...) in the same
    sentence, or as a sub-clause of a parent that ends "למעט הניתוחים האלה:" (#31 d35 §5.3 / §5.3.2 bariatric), never as an exclusion."""
    if _EXCEPT_IN_ITEM.search(item):
        return None
    words = [w for w in content_words(item) if len(w) >= 3 and not _framing(w)]
    words = list(dict.fromkeys(words))[:4]
    if not words:
        return None
    cl = exclusion_clauses(src)
    by_no = {c["no"]: c for c in cl}
    plain, carve = False, None
    for c in cl:
        text = c["text"]
        ms = list(TOKEN.finditer(text))
        toks = [m.group(0) for m in ms]
        parent = by_no.get(c["parent"]) if c["parent"] else None
        parent_carve = bool(parent and _CARVE.search(parent["text"][-120:]))
        first_end = re.search(r"(?<!\d)[.;](?!\d)", text)
        for i0 in _window_at(toks, words):
            at = ms[i0].start()
            sent_start = max([m.end() for m in re.finditer(r"(?<!\d)[.;](?!\d)", text[:at])] or [0])
            seg = text[sent_start:at]
            m = None
            for m in _CARVE.finditer(seg):
                pass
            # a carve-out in brackets ends at its closing bracket ("טיסה בכלי טייס (למעט טיסה כנוסע ...), רחיפה, דאייה", Migdal 2146
            # §5.8): pdftotext may print the brackets reversed, so either bracket after the carve word closes it
            in_carve = bool(m) and not (re.search(r"[()]", seg[:m.start()][-3:] or "") and re.search(r"[()]", seg[m.end():]))
            if in_carve or parent_carve and (not first_end or at < first_end.start()):
                carve = carve or c
            else:
                plain = True
    return carve if carve and not plain else None


def sentence_items(d: dict, qs: tuple[str, ...]) -> list[tuple[str, str]]:
    """(question, sentence) of the answers split at ";" / "." / a line only (a "למעט" stays with its item), and the short points."""
    out = []
    for q in qs:
        a = d["qa"].get(q)
        if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1]:
            continue
        for seg in re.split(r"\s*[;\n⁞]\s*|(?<!\d)\.(?!\d)\s*", a[1]):
            if len(seg.strip(" .:")) >= 6:
                out.append((q, seg.strip(" .:")))
        for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or []):
            out.append((q + " (short)", p))
    return out


# ---------------------------------------------------------------- 19: "not covered" outside the network
_OUT_NET = (r"(?:נותן\s+שירות\s+(?:רפואי\s+)?(?:אחר|שאינו\s+(?:נותן\s+שירות\s+)?(?:שב)?(?:הסכם|הסדר)|שלא\s+(?:ב|מ)?(?:הסכם|הסדר)|שאינו\s+בהסדר)"
            r"|(?:רופא|מנתח|מוסד|ספק)\S*\s+(?:מומחה\s+)?(?:שאין\s+לגביו\s+הסדר|שאינו\s+(?:ב|מ)?(?:הסכם|הסדר)|שאינו\s+צד\s+להסכם|שלא\s+(?:ב|מ)?(?:הסכם|הסדר))"
            r"|שאין\s+לגביו\s+הסדר|ללא\s+הסדר|שלא\s+(?:ב|מ)?הסדר|מחוץ\s+ל(?:ה)?הסדר|שלא\s+באמצעות\s+(?:נותן\s+שירות\s+)?(?:שב)?(?:הסכם|הסדר))")
_PAYS = re.compile(r"תישא\s+החברה|תשלם\s+החברה|ישלם\s+המבטח|ישפה|תשפה|תחזיר|יוחזר|ישולמו?\s+(?:ל|את)|תכסה|יכוסו?|החזר\s+(?:ה)?הוצאות|עד\s+ל?(?:סך|סכום|תקרה)|שיפוי")
_NOT_COVERED = re.compile(
    r"(?:" + _OUT_NET + r")[^.;]{0,60}(?:אינ(?:ם|ו|ה|ן)\s+מכוס|לא\s+(?:יכוס|מכוס|ישולם|ישולמו)|אין\s+כיסוי|לא\s+ניתן)"
    r"|(?:רק|בלבד)\s+(?:אצל|באמצעות|דרך|ע\"י|על\s+ידי)\s+(?:נותני?\s+(?:ה)?שירות|רופאים|מנתחים|ספקים|מוסדות)\S*\s+(?:שב)?(?:הסדר|הסכם)"
    r"|(?:אצל|באמצעות|ע\"י|על\s+ידי)\s+(?:נותני?\s+(?:ה)?שירות|רופאים|מנתחים|ספקים|מוסדות)\S*\s+(?:שב)?(?:הסדר|הסכם)\s+(?:עם\s+(?:ה)?(?:חברה|מבטח)\s+)?בלבד")
_SUBJECT = {"substitute": re.compile(r"מחלי[פף]\S*\s+(?:ה)?ניתוח"), "consult": re.compile(r"התייעצ|ייעוץ"),
            "surgery": re.compile(r"(?<![א-ת])(?:[ובלה]?ה?ניתוח(?:ים)?)(?![א-ת])")}


def _subjects(text: str) -> set[str]:
    """The services a sentence is about: a consultation, a substitute treatment, a surgery ("הסדר ניתוח" names the arrangement, not
    a surgery: "רופא מומחה שאין לגביו הסדר ניתוח או הסדר התייעצות" is a consultation)."""
    t = re.sub(r"(?:הסדר|הסכם)(?:י)?\s+(?:ה)?(?:ניתוח|ניתוחים|התייעצות|התייעצויות)(?:\s*/\s*(?:מחליף\s+)?ניתוח)?", " ", text)
    t = re.sub(r"(?:ה)?התייעצות\s+(?:עם\s+רופא\s+מומחה\s+)?אגב\s+(?:ה)?ניתוח(?:\s+או\s+(?:ה)?טיפול\s+(?:ה)?מחליף\s+(?:ה)?ניתוח)?", " התייעצות ", t)
    if _SUBJECT["consult"].search(t) and not re.search(r"(?:ה)?ניתוח(?:ים)?\s+(?:ו|או\s+)(?:ה)?טיפול", t):
        return {"consult"}
    out = {k for k in ("substitute", "consult") if _SUBJECT[k].search(t)}
    rest = re.sub(r"(?:ה)?(?:טיפול|טיפולים)\s+(?:ה)?מחלי[פף]\S*\s+(?:ה)?ניתוח", " ", t)
    if _SUBJECT["surgery"].search(rest):
        out.add("surgery")
    return out


def out_of_network_paid(src: "Source") -> dict[str, tuple[int, str]]:
    """Subject -> (page, sentence) of a PDF sentence that pays a service done outside the network (§4.3.2 "בוצע הטיפול מחליף הניתוח ע"י
    נותן שירות אחר - תישא החברה ... עד לסכום הביטוח המירבי")."""
    out: dict[str, tuple[int, str]] = {}
    for n, t in enumerate(src.pages, 1):
        flat = re.sub(r"\s+", " ", t)
        for m in re.finditer(_OUT_NET, flat):
            a = max(flat.rfind(".", 0, m.start()), flat.rfind(";", 0, m.start()))
            b = re.search(r"(?<!\d)[.;](?!\d)", flat[m.end():])
            sent = flat[a + 1:m.end() + (b.start() if b else 250)]
            after = flat[m.end():m.end() + (b.start() if b else 250)]
            if not _PAYS.search(after) or re.search(r"(?<![א-ת])(?:לא|אין|אינ\S)\s+(?:\S+\s+){0,2}(?:תישא|ישולם|יכוס|תשלם)", after):
                continue
            near = flat[max(a + 1, m.start() - 120):m.end()]
            for k in _subjects(near) or _subjects(sent) or {"surgery"}:
                out.setdefault(k, (n, sent.strip()[:220]))
    return out


def wrong_not_covered(d: dict, src: "Source") -> list[tuple[str, str, str, int, str]]:
    """(question, segment, subject, page, PDF sentence) of an answer that says a service outside the network is not covered (or only in
    the network) when the PDF pays that service outside it."""
    if not d["cat"].startswith("health.surgeries") and not d["cat"].startswith("health.transplants"):
        return []
    paid = out_of_network_paid(src)
    if not paid:
        return []
    out = []
    for q, a in d["qa"].items():
        if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1]:
            continue
        segs = [x for x in re.split(r"\s*[;\n]\s*|(?<!\d)\.(?!\d)\s*", a[1]) if x.strip()]
        segs += [(p) for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or [])]
        for seg in segs:
            if not _NOT_COVERED.search(seg):
                continue
            for k in sorted(_subjects(seg) or {"surgery"}):
                if k in paid:
                    out.append((q, seg, k, *paid[k]))
                    break
    return out


# ---------------------------------------------------------------- 23: cited pages hold the answer
CITE_QS = EXCL_QS + COVER_QS + ("base.congenital_preexisting_exclusions", "base.qualifying_period_details", "base.qualifying_period_exists",
                                "base.waiting_period_details", "base.survival_period_details", "base.deductible_exists",
                                "surgeries.provider_restrictions", "base.benefit_type", "base.benefit_calculation", "base.cap_exists")


def segment_pages(src: "Source", seg: str, toc: set[int], disc: set[int]) -> set[int]:
    """The pages of the PDF that hold the segment's distinctive words together (all of up to three, three in four of more); the clause
    pages before a disclosure summary or a TOC page."""
    from core.matching.strict_words import distinctive  # noqa: PLC0415
    dw = [w for w in distinctive(seg) if len(w) >= 3 and not w.isdigit() and not _framing(w)]
    dw = list(dict.fromkeys(dw))
    if len(dw) < 2:
        return set()
    need = len(dw) if len(dw) <= 3 else -(-len(dw) * 3 // 4)
    # every subset of `need` words would be costly: the first `need` words that the PDF has
    held = [w for w in dw if word_in(src, w)]
    have = held[: max(need, 3)]
    if len(have) < need:
        return set()
    pages = src.pages_of(have[:need], win=max(24, 4 * need))
    if not pages:
        return set()
    clause = pages - toc - disc
    if not clause and len(held) > need:
        # only a summary / TOC page holds these words: the answer's gloss in parentheses need not stand on the clause page
        # (2026-12-31, Hachshara 178 §10 p.11 "סוכרת נעורים ... צהבת ... שנתגלו" without "(הפטיטיס)", which only the disclosure
        # summary p.18 prints next to them). Only a word inside parentheses is dropped - any other subset matches by chance.
        gloss = {w for g in re.findall(r"\(([^()]*)\)", seg) for w in distinctive(g)}
        for k in range(len(held)):
            if held[k] in gloss:
                sub = (held[:k] + held[k + 1:])[:need]
                clause |= src.pages_of(sub, win=max(24, 4 * need)) - toc - disc
    return clause or pages - toc


def citation_misses(d: dict, src: "Source") -> list[tuple[str, list[int], list[tuple[str, set[int]]]]]:
    """(question, cited pages, [(segment, its pages)]) of an answer none of whose locatable segments sits on a cited page, or whose
    cited page holds none of them (#31 §5.3 / §5.9 on p.4, cited p.3)."""
    from core.questions.evidence_page import disclosure_pages, toc_pages  # noqa: PLC0415
    toc, disc = toc_pages(list(src.pages)), disclosure_pages(list(src.pages))
    out = []
    for q in CITE_QS:
        a = d["qa"].get(q)
        if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1] or not isinstance(a[3], int) or d.get("partial"):
            continue
        cited = [a[3], *(a[4] if len(a) > 4 and isinstance(a[4], list) else [])]
        segs = [x.strip() for x in re.split(r"\s*[;\n]\s*|(?<!\d)\.(?!\d)\s*", a[1]) if len(x.strip()) >= 8]
        located = [(x, pg) for x in segs if (pg := segment_pages(src, x, toc, disc))]
        if not located:
            continue
        off = [(x, pg) for x, pg in located if not pg & set(cited)]
        # a term's figure ("90 ימים") is on a cited page, not only in the definition elsewhere (client, 2026-12-28 round 2: #24 Harel
        # 512 qualifying period cited §1.4 p.2, the 90 days are §5 p.3)
        if q in _TERM_QS:
            from core.questions.evidence_page import _figures  # noqa: PLC0415
            figs = _figures(a[1])
            pages = list(src.pages)
            if figs and not any(figs & _figures(pages[p - 1]) for p in cited if 1 <= p <= len(pages)):
                where = {p for p in range(1, len(pages) + 1) if figs & _figures(pages[p - 1]) and p not in toc}
                if where:
                    off.append((" / ".join(sorted(figs)) + " (figure)", where))
        if off:
            out.append((q, cited, off))
    return out


_TERM_QS = ("base.qualifying_period_details", "base.waiting_period_details", "base.survival_period_details")


# ---------------------------------------------------------------- 20: "✓ אין חריג כזה" opposite an exclusion the column's PDF prints
def exclusion_tokens(src: "Source") -> list[str]:
    """The tokens of the PDF's exclusion text: its numbered exclusions chapter and every exclusion span of the pipeline's index."""
    if not hasattr(src, "_excl_toks"):
        toks = [t for c in exclusion_clauses(src) for t in TOKEN.findall(c["text"])]
        idx = src.pdf.idx
        toks += ["|"] + [t if e else "|" for t, e in zip(idx.toks, idx.excl)]
        src._excl_toks = toks
    return src._excl_toks


def _alts(w: str) -> set[str]:
    out = set(word_stems(w))
    for g in _EQUIV:
        if any(compat(s, x) for s in out for x in g):
            out |= g
    return out


def excl_window(toks: list[str], words: list[str], win: int = 24) -> int | None:
    """Index of a window of the exclusion tokens that holds every word (or an equivalent: "סיום" = "תום", "השתלת איברים" = "השתלה")."""
    alts = [_alts(w) for w in words]
    pos = []
    for a in alts:
        p = [i for i, t in enumerate(toks) if t != "|" and any(compat(x, s) for x in a for s in word_stems(t))]
        if not p:
            return None
        pos.append(p)
    for i0 in sorted({i for p in pos for i in p}):
        if all(any(i0 <= i < i0 + max(win, 3 * len(words)) for i in p) for p in pos):
            return i0
    return None


def line_excluded(src: "Source", d: dict, line: str) -> str | None:
    """The column excludes the line: its words together in the PDF's exclusion text, or in one segment of its exclusion answers."""
    from core.matching.strict_words import distinctive, segments_hold  # noqa: PLC0415
    from export_review_data import _EXCEPT_TAIL, _synonyms  # noqa: PLC0415
    base = _EXCEPT_TAIL.sub("", line) or line
    for t in dict.fromkeys((base, _synonyms(base, point=True))):
        dw = [w for w in distinctive(t) if not _framing(w)] or distinctive(t)
        dw = list(dict.fromkeys(dw))
        if not dw or len(dw) > 6:
            continue
        toks = exclusion_tokens(src)
        if excl_window(toks, dw) is not None:
            return "its PDF's exclusions print it"
        if segments_hold(own_segments_all(d, re.compile(r"exclu|limitation|war")), dw):
            return "its extracted exclusions hold it"
    # one concept in other words (client, 2026-12-28: #1 Ayalon Mimonit "שירותו של המבוטח בצבא" = "פעילות צבאית"; #39 Phoenix 191
    # "טיפולים קוסמטיים" = "ניתוחי יופי או אסתטיקה"), and a generic exclusion's members (#18 Hachshara 49 "סרטני עור למיניהם" holds BCC)
    # a sentence of its own answers that denies the exclusion ("אין חריג מפורש ... לפגיעה בשירות צבאי", Direct 216/02) names nothing
    segs = own_segments_all(d, re.compile(r"exclu|limitation|war|excluded"))
    denied = [x for seg in segs for x in re.split(r"(?<=[.;])\s+|\n", seg) if _DENIAL.search(x)]
    own = [x for seg in segs for x in re.split(r"(?<=[.;])\s+|\n", seg)
           if not _DENIAL.search(x) and not any(x.strip(" ,.;") in y for y in denied)]  # nor a comma piece of such a sentence
    texts = [" ".join(c["text"] for c in exclusion_clauses(src))] + own
    for name, rx in _CONCEPT_EXCL.items():
        if rx.search(base) and any(rx.search(t) for t in texts):
            return f"its exclusions name it ({name})"
    from export_review_data import excl_family  # noqa: PLC0415
    fam = excl_family(base, texts)
    if fam:
        return f"its exclusions hold it generically ({fam})"
    return None


_DENIAL = re.compile(r"(?<!\S)(?:אין|לא\s+קיים|לא\s+נמצא|לא\s+מוחרג\S*|ללא)\s+(?:\S+\s+){0,3}?(?:חריג|סייג|החרגה)")
_CONCEPT_EXCL = {
    "military": re.compile(r"צבא|צה\"?ל|כוחות\s+(?:ה)?(?:ביטחון|בטחון)|משטרתי|(?:גוף|שירות)\s+(?:ב)?(?:ביטחוני|בטחוני)"),
    "cosmetic": re.compile(r"קוסמטי|אסתטי|אסטטי|(?:ניתוחי|ניתוח|למטרות|מטעמי)\s+יופי"),
}
