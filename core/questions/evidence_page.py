"""Keep an answer's evidence page inside its PDF (client QA 2026-12-22) and on the page that holds the quote (2026-12-23).

41 citations on the review page pointed past the end of their PDF (Phoenix 1609 cited
page 27 of 16, Ayalon א"ל1 cited pages 3-5 of 2). The model counts pages of the text it
was given, not of the PDF. Before an answer is saved its page is checked: a page that
exists is kept unless the quote is clearly on another page (moved_page); a page past the
end is replaced by the page whose text holds the quote, and when no single page clearly
holds it, the page is dropped - the page never links to a page that does not exist.
"""

from __future__ import annotations

import re

_FINAL = str.maketrans("םןץףך", "מנצפכ")
_WORD = re.compile(r"[\u05D0-\u05EA]{3,}")


def _words(text: str | None) -> list[str]:
    return [w.translate(_FINAL) for w in _WORD.findall(text or "")]


def locate_page(quote: str | None, page_texts: list[str]) -> int | None:
    """1-based page whose text holds the quote's words, when exactly one page clearly does."""
    words = _words(quote)
    if len(words) < 3 or not page_texts:
        return None
    sets = [set(_words(t)) for t in page_texts]
    scores = [sum(w in s for w in words) / len(words) for s in sets]
    ranked = sorted(range(len(scores)), key=lambda k: -scores[k])
    best = scores[ranked[0]]
    second = scores[ranked[1]] if len(ranked) > 1 else 0.0
    # Whole quote on one page, clearly ahead of the next page.
    if best >= 0.85 and best - second >= 0.15:
        return ranked[0] + 1
    # The quote may run over a page break: its first ten words decide, if only one page has them.
    head = words[:10]
    heads = [sum(w in s for w in head) / len(head) for s in sets]
    top = max(heads)
    if top >= 0.8 and heads.count(top) == 1:
        return heads.index(top) + 1
    return None


_CLAUSES = re.compile(r"\.\.\.|…|\n")


def _pairs(words: list[str]) -> set[frozenset[str]]:
    # Adjacent word pairs, order-free: the PDF text layer prints some Hebrew lines in reverse word order.
    return {frozenset(p) for p in zip(words, words[1:]) if p[0] != p[1]}


def moved_page(page: int, quote: str | None, page_texts: list[str]) -> int | None:
    """The page that clearly holds the quote when the cited page (inside the PDF) does not; None = the cited page stands.

    Client QA 2026-12-23: the model reads the appendix without page breaks, so its page is a guess - 420 of
    1,261 citations on the review page sat on a neighbouring page. A quote stitches clauses together ('...',
    line breaks); the cited page stands when it holds half the word pairs of any clause, or nearly as many
    as its best page. Otherwise the first clause that one page holds clearly (60% of its pairs, 30 points
    more than the cited page) gives the page. Pages without a text layer hold no pairs: never a reason to move.
    """
    sets = [_pairs(_words(t)) for t in page_texts]
    if not 1 <= page <= len(sets):
        return None
    clauses = [c for c in (_pairs(_words(f)) for f in _CLAUSES.split(quote or "")) if len(c) >= 4]
    scores = [[len(c & s) / len(c) for s in sets] for c in clauses]
    if not scores or any(sc[page - 1] >= 0.5 or sc[page - 1] >= max(sc) - 0.1 for sc in scores):
        return None
    for sc in scores:
        best = max(sc)
        if best >= 0.6 and best - sc[page - 1] >= 0.3:
            return sc.index(best) + 1
    return None


# A figure of the answer: a number with its unit (or an age) - not a section number ("4 תקופת אכשרה", "8.1").
_FIG = re.compile(r'(?:גיל\s*)?(\d[\d,]*(?:\.\d+)?)\s*(?=%|₪|ש["״]ח|ימים|יום|חודשים|חודש|שנים|שנה|שבועות|שבוע)|גיל\s*(\d+)')
_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _figures(text: str | None) -> set[str]:
    return {(m.group(1) or m.group(2)).replace(",", "") for m in _FIG.finditer(text or "")}


def _word_set(text: str) -> set[str]:
    """The page's words, each also spelled backwards: some PDF pages come out with every Hebrew word reversed
    (Migdal 2350 page 4: "תהרשכא תפוקת")."""
    raw = re.findall(r"[\u05D0-\u05EA]{3,}", text or "")
    return {w.translate(_FINAL) for w in raw} | {w[::-1].translate(_FINAL) for w in raw}


# Only the single-figure period questions (qualifying / waiting / survival): tried on every answer of the review page, the rule
# moved 39 citations of multi-clause answers (caps, renewal, exclusion lists), where a quote's figure clause is one of several.
_FACT_QUESTIONS = re.compile(r"^base\.(qualifying|waiting|survival)_period_(details|exists)$")


def fact_page(page: int, answer: str | None, quote: str | None, page_texts: list[str], question_id: str | None = None) -> int | None:
    """The page of the clause that holds the answer's figure, when the quote stitches clauses from several pages and the
    cited page does not hold it; None = the cited page stands.

    Global guardrails 2026-12-24 (#32 Migdal 2350 transplants): "תקופת האכשרה היא 90 ימים" cited page 1, where the quote's
    first clause - the general definition of a qualifying period - is; the 90 days are in §4 on page 4 (a page whose Hebrew
    words come out reversed, so moved_page's word pairs do not see it). Only a quote clause carrying a figure of the answer
    (a number with its unit) counts. A page is a candidate when it prints that number and holds half the clause's words; the
    citation moves only when the cited page is not one, and exactly one page is clearly the best."""
    want = _figures(answer)
    if question_id is not None and not _FACT_QUESTIONS.match(question_id):
        return None
    if not want or not 1 <= page <= len(page_texts):
        return None
    nums = [{n.replace(",", "") for n in _DIGITS.findall(t or "")} for t in page_texts]
    sets = [_word_set(t) for t in page_texts]
    found = set()
    for f in _CLAUSES.split(quote or ""):
        fig = _figures(f) & want or {n.replace(",", "") for n in _DIGITS.findall(f)} & want
        words = set(_words(f))
        if not fig or len(words) < 4:
            continue
        sc = [len(words & s) / len(words) if fig & nums[k] else 0.0 for k, s in enumerate(sets)]
        if sc[page - 1] >= 0.4:
            return None  # the cited page holds a clause with the answer's figure
        best = max(sc)
        if best >= 0.5 and sc.count(best) == 1 and best - sc[page - 1] >= 0.25:
            found.add(sc.index(best) + 1)
    return found.pop() if len(found) == 1 else None


# Client, 2026-12-27 (#47 AIG Extra Care, d3.pdf): a Table of Contents page is never a clause citation. PDF page 2 there is
# "תוכן הפוליסה" (chapter names with page ranges); "מה מכוסה", caps and the insured amount cited it, though the cover is in
# chapter ג' on pages 10-14 and renewal in §13 on page 18. A page whose text holds a TOC heading is a TOC page, in either
# reading direction (some text layers spell Hebrew backwards).
_TOC_HEAD = re.compile(r"תוכן\s+(?:ה)?(?:עניינים|ענינים|פוליסה|נספח|תכנית|תוכנית|פרקים)|table\s+of\s+contents", re.I)


# Client fix 3i, 2026-12-29 (#48 AIG mortgage MAX, d4.pdf p.2): a TOC whose heading the text layer scrambles ("תהסילופה ןכו") -
# a short page with a "עמודים" column head and at least five "פרק N" entries. Across all the review PDFs only d4 p.2 matches.
_TOC_PAGES_HEAD = re.compile(r"(?<![א-ת])עמודים?(?![א-ת])")
_TOC_CHAPTER = re.compile(r"פרק\s+\d{1,2}(?!\d)")


def is_toc_page(text: str | None) -> bool:
    t = re.sub(r"\s+", " ", text or "")
    if _TOC_HEAD.search(t) or _TOC_HEAD.search(t[::-1]):
        return True
    return len(t) < 2000 and bool(_TOC_PAGES_HEAD.search(t)) and len(_TOC_CHAPTER.findall(t)) >= 5


def toc_pages(page_texts: list[str]) -> set[int]:
    """1-based pages that hold a Table of Contents."""
    return {k + 1 for k, t in enumerate(page_texts) if is_toc_page(t)}


def off_toc_page(page: int, quote: str | None, page_texts: list[str]) -> int | None:
    """For a citation on a TOC page: the non-TOC page that holds most of the quote's words (at least half, clearly ahead of
    the next page), else None - the TOC page is dropped rather than shown."""
    toc = toc_pages(page_texts)
    words = _words(quote)
    if not words:
        return None
    sc = [(-1.0 if k + 1 in toc else sum(w in s for w in words) / len(words)) for k, s in enumerate(set(_words(t)) for t in page_texts)]
    order = sorted(range(len(sc)), key=lambda k: -sc[k])
    best = sc[order[0]]
    second = sc[order[1]] if len(order) > 1 else 0.0
    return order[0] + 1 if best >= 0.5 and best - second >= 0.1 else None


def checked_page(page: int | None, quote: str | None, page_texts: list[str], answer: str | None = None,
                 question_id: str | None = None) -> int | None:
    """The page to save: inside the PDF it stands unless the quote is clearly on another page - or the clause with the
    answer's figures is (fact_page); past the end it is located from the quote, else None. Never a TOC page (2026-12-27)."""
    n = len(page_texts)
    if page is None:
        return None
    if n == 0:  # page count unknown: only an impossible page is dropped
        return page if page >= 1 else None
    if 1 <= page <= n and is_toc_page(page_texts[page - 1]):
        return off_toc_page(page, quote, page_texts)
    if 1 <= page <= n:
        page = moved_page(page, quote, page_texts) or page
        if question_id is None or answer is None:
            return page
        return fact_page(page, answer, quote, page_texts, question_id) or page
    return locate_page(quote, page_texts)


# Disclosure summaries (client, 2026-12-27, #34 Migdal מזור מורחב p.16 "תמצית תנאי הביטוח - גילוי נאות"): "מה מכוסה" and "סוג
# תגמול" cite the policy clause, not the summary table that repeats it, when the appendix holds the policy text.
_DISCLOSURE_HEAD = re.compile(r"גילו\s?י\s+נאות|תמצית\s+תנאי\s+(?:ה)?ביטוח|תמצית\s+פרטי\s+(?:ה)?פוליסה|תמצית\s+תיאור\s+(?:ה)?כיסויים"
                              r"|תיאור\s+(?:ה)?כיסויים\s+בפוליסה|לוח\s+\d\s*-\s*תמצית|מה\s+הסכום\s+המקסימלי\s+שניתן\s+לתבוע"
                              r"|מחיר\s+(?:ה)?ביטוח\s+(?:ה)?חודשי|טבלת\s+(?:פירוט\s+)?דמי\s+(?:ה)?ביטוח"
                              # #11 Direct 92/01 (d15, 2026-12-28): p.1 "ריכוז תנאים - גילוי נאות", p.2-3 "ריכוז כיסויים ומאפייניהם" /
                              # "פירוט הכיסויים בפוליסה" - the policy clauses are §3-§8 on p.4-9
                              r"|ריכוז\s+(?:ה)?כיסויים\s+ומאפייניהם|ריכוז\s+תנאים|פירוט\s+(?:ה)?כיסויים\s+בפוליסה")


def is_disclosure_page(text: str | None) -> bool:
    t = re.sub(r"\s+", " ", text or "")
    return bool(_DISCLOSURE_HEAD.search(t) or _DISCLOSURE_HEAD.search(t[::-1]))


def disclosure_pages(page_texts: list[str]) -> set[int]:
    """1-based pages that hold a disclosure summary ("גילוי נאות" / "תמצית תנאי הביטוח")."""
    return {k + 1 for k, t in enumerate(page_texts) if is_disclosure_page(t)}


def off_disclosure_page(anchors: list[int | None], page_texts: list[str]) -> int | None:
    """For a cover / benefit citation on a disclosure-summary page: the first of `anchors` (the pages the same appendix's own
    policy-clause answers cite - the insured event, the benefit calculation) that is inside the PDF and neither a TOC nor a
    disclosure page, else None (kept)."""
    skip = toc_pages(page_texts) | disclosure_pages(page_texts)
    return next((p for p in anchors if isinstance(p, int) and 1 <= p <= len(page_texts) and p not in skip), None)


# Client, 2026-12-28 (#33 Migdal 2150, d37.pdf): the qualifying-period and deductible answers cited the disclosure summary (p.5-6,
# "תיאור הכיסויים בפוליסה ... אחרי כמה זמן מתחילת הביטוח ניתן לתבוע") though the clauses are on p.4 (§5 "בכפוף לתשלום השתתפות עצמית",
# §6 "תקופת אכשרה" §6.1-6.3). Those questions have no clause answer to borrow a page from: the clause page is a page outside the
# disclosure summary and the TOC that names the topic - a numbered heading of it first ("6 . תקופת אכשרה"), then the answer's figure
# (OCR may scramble it: p.4 prints "100 ₪" for 400), then how often it names it.
_TERM_TOPICS = {
    "deductible": re.compile(r"השתתפות\s+(?:ה)?עצמית|השתתפות\s+עצמי"),
    "qualifying": re.compile(r"(?:תקופת\s+)?(?:ה)?אכשרה"),
    "waiting": re.compile(r"(?:תקופת\s+)?(?:ה)?המתנה"),
    "survival": re.compile(r"(?:תקופת\s+)?(?:ה)?הישרדות"),
}
TERM_QUESTIONS = {
    "base.deductible_exists": "deductible", "base.qualifying_period_details": "qualifying", "base.qualifying_period_exists": "qualifying",
    "base.waiting_period_details": "waiting", "base.waiting_period_exists": "waiting", "base.survival_period_details": "survival",
    "base.survival_period_exists": "survival",
}


def clause_page(question_id: str, answer: str | None, page_texts: list[str]) -> int | None:
    """The page of the policy clause of a term question (TERM_QUESTIONS) outside the disclosure summary and the TOC; None = none."""
    topic = _TERM_TOPICS.get(TERM_QUESTIONS.get(question_id, ""))
    if not topic:
        return None
    skip = disclosure_pages(page_texts) | toc_pages(page_texts)
    want = _figures(answer)
    best, key = None, None
    for n, t in enumerate(page_texts, 1):
        flat = re.sub(r"\s+", " ", t or "")
        hits = list(topic.finditer(flat))
        if n in skip or not hits:
            continue
        heading = any(re.search(r"(?<![\d.])\d{1,2}(?:\s*\.\s*\d{1,2})?\s*\.?\s*$", flat[max(0, m.start() - 8):m.start()]) for m in hits)
        nums = {x.replace(",", "") for x in _DIGITS.findall(flat)}
        k = (heading, bool(want & nums), min(len(hits), 3))
        if key is None or k > key:
            best, key = n, k
    return best


def clause_quote(question_id: str, page_text: str) -> str | None:
    """The sentence of the clause on its page: from the topic's first numbered heading (else first mention), about 220 characters."""
    topic = _TERM_TOPICS.get(TERM_QUESTIONS.get(question_id, ""))
    flat = re.sub(r"\s+", " ", page_text or "")
    hits = list(topic.finditer(flat)) if topic else []
    if not hits:
        return None
    for m in hits:
        h = re.search(r"(?<![\d.])\d{1,2}(?:\s*\.\s*\d{1,2})?\s*\.?\s*$", flat[max(0, m.start() - 8):m.start()])
        if h:  # from the heading's number ("1.16 תקופת אכשרה", "6 . תקופת אכשרה")
            return flat[max(0, m.start() - 8) + h.start():m.end() + 220].strip()
    m = hits[0]
    start = max(flat.rfind(". ", 0, m.start()) + 2, m.start() - 80, 0)
    return flat[start:m.end() + 220].strip()
