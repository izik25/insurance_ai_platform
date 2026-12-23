"""Keep an answer's evidence page inside its PDF (client QA 2026-12-22).

41 citations on the review page pointed past the end of their PDF (Phoenix 1609 cited
page 27 of 16, Ayalon א"ל1 cited pages 3-5 of 2). The model counts pages of the text it
was given, not of the PDF. Before an answer is saved its page is checked: a page that
exists is kept; otherwise the page whose text holds the quote is used, and when no single
page clearly holds it, the page is dropped - the page never links to a page that does
not exist, and never to a guessed one.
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


def checked_page(page: int | None, quote: str | None, page_texts: list[str]) -> int | None:
    """The page to save: kept when it exists in the PDF, else located from the quote, else None."""
    n = len(page_texts)
    if page is None:
        return None
    if n == 0:  # page count unknown: only an impossible page is dropped
        return page if page >= 1 else None
    if 1 <= page <= n:
        return page
    return locate_page(quote, page_texts)
