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


def checked_page(page: int | None, quote: str | None, page_texts: list[str]) -> int | None:
    """The page to save: inside the PDF it stands unless the quote is clearly on another page; past the end it is
    located from the quote, else None."""
    n = len(page_texts)
    if page is None:
        return None
    if n == 0:  # page count unknown: only an impossible page is dropped
        return page if page >= 1 else None
    if 1 <= page <= n:
        return moved_page(page, quote, page_texts) or page
    return locate_page(quote, page_texts)
