"""Free checks of the review page against the PDFs themselves (no model calls).

Agent-style audit, 2026-12-20: on 10 sample pairs the verdicts were right but
4 pairs showed a difference that does not exist, and 2 showed numbers the PDF
does not print. Two causes can be checked mechanically:

1. Numbers. Every figure in an answer or a judge difference ("90 יום",
   "400 ₪", "50%", "גיל 70") must be printed in that appendix's PDF, next to
   the same kind of unit. Each PDF is read twice: its text layer (pdftotext)
   and OCR of the rendered pages. Migdal 2150's text layer maps digits wrongly
   (printed 90 days / 400 ₪ came out 40 / 100) - only OCR sees the print, so
   a figure found in the text layer but not in OCR is flagged as well.
   Neighbour check: the unit must sit beside the number in the PDF; Ayalon
   א"ל1's "100 ₪ a day, day 4 to day 14" was shown as "14 ₪ until day 100".

2. Differences. A judge difference says side A has X and side B does not (or
   has Y). If X's figures or key phrase are printed in B's own PDF, the
   difference is suspect: Clal 4154 "no entry-age limit" while its PDF says
   "המצטרפים לפוליסה עד גיל 70"; Hachshara 665 "loan balance only" while its
   §1.1.26 says "הגבוה מבין".

Each finding is a lead, not a verdict: OCR misreads digits too, and a figure
may legitimately be computed. Read every flag against the page image before
changing anything.

Usage:
  python scripts/check_review_page.py [PAGE.html] [--ocr-only] [--report OUT.json]
OCR is cached per document in data/processed/review_check_cache/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from core.config.settings import get_settings  # noqa: E402
from core.database.models import Document  # noqa: E402
from core.database.session import init_db, session_scope  # noqa: E402
from core.pdf_processing.rtl_repair import _pdftotext_binary  # noqa: E402

_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_PAGE = _ROOT / "frontend" / "public" / "review.html"
_CACHE = _ROOT / "data" / "processed" / "review_check_cache"
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)

# Unit classes. OCR writes ₪ as שייח / ש"ח / שיח, so all of them count.
_UNITS = {
    "money": r"₪|ש[\"״'׳]?[יי]?ח(?![א-ת])|שקל",
    "pct": r"%",
    "day": r"(?<![א-ת])(?:יום|ימים|ימי|היום|ליום)(?![א-ת])",
    "month": r"חודש",
    "year": r"(?<![א-ת])(?:שנה|שנים|שנות|שנתיים)(?![א-ת])",
    "age": r"גיל",
    "hour": r"שעות|שעה",
    "bmi": r"BMI",
}
_UNIT_RE = {k: re.compile(v) for k, v in _UNITS.items()}
_NUMBER = re.compile(r"(?<![\d.,/])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![\d,]*\d)(?!\.\d)")
_SECTION_BEFORE = re.compile(r"(?:סעיף|סעיפים|פרק|נספח|תקנה|מס['׳]?|תכנית|לתנאים)\s*$")
# Phrases whose presence decides a difference on their own (no number).
_KEY_PHRASES = ("הגבוה מבין", "הנמוך מבין", "מחצית", "ללא תקרה", "רשימה סגורה", "רשימת הניתוחים",
                "מחלה מלידה", "תורשתי", "תאונת דרכים", "תאונת עבודה", "פעולת איבה", "שב\"ן")
_ABSENT = re.compile(r"^\s*(?:לא מוזכר|לא נמצא|לא צוין|לא נקבע|לא קיים|אין(?:\s|$)|לא מכוס|ללא\s)")


@dataclass(frozen=True)
class Fact:
    value: str  # digits only, no commas
    unit: str
    shown: str


def _norm(n: str) -> str:
    n = n.replace(",", "")
    return n[:-2] if n.endswith(".0") else n


def facts(text: str) -> list[Fact]:
    """Number + unit pairs in a page text (answer or difference side)."""
    out: list[Fact] = []
    for m in _NUMBER.finditer(text or ""):
        before, after = text[max(0, m.start() - 14): m.start()], text[m.end(): m.end() + 14]
        if _SECTION_BEFORE.search(before) or re.match(r"\.\d", after):
            continue
        unit = None
        for name in ("pct", "money", "day", "month", "year", "hour"):
            if _UNIT_RE[name].match(after.lstrip(" -")) or _UNIT_RE[name].search(after[:9]):
                unit = name
                break
        if unit is None and re.search(r"(?:גיל|לגיל|מגיל|בגיל|הגיל)\s*-?\s*$", before):
            unit = "age"
        if unit is None and re.search(r"BMI[^\d]{0,10}$", before):
            unit = "bmi"
        if unit is None and re.search(r"₪\s*$", before):
            unit = "money"
        if unit:
            out.append(Fact(_norm(m.group(1)), unit, m.group(0)))
    return out


def _windows(ref: str, value: str) -> list[str]:
    pattern = re.compile(r"(?<![\d.,])" + r",?".join(re.escape(c) for c in value) + r"(?![\d]|[.,]\d)")
    return [ref[max(0, m.start() - 30): m.end() + 30] for m in pattern.finditer(ref)]


def presence(ref: str, fact: Fact) -> str:
    """'unit' when the number is printed beside the same kind of unit, 'bare' when only the number is, else 'no'."""
    wins = _windows(ref, fact.value)
    if not wins:
        return "no"
    unit_re = _UNIT_RE["year"] if fact.unit == "age" and not any(_UNIT_RE["age"].search(w) for w in wins) else _UNIT_RE[fact.unit]
    return "unit" if any(unit_re.search(w) for w in wins) else "bare"


_MARKS = re.compile(r"[\u200e\u200f\u202a-\u202e]")
_WORD = re.compile(r"[א-תA-Za-z]{2,}")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", _MARKS.sub(" ", s or ""))


def ocr_disagrees(ref: dict, fact: Fact) -> list[str]:
    """What OCR reads at the spot where the text layer prints this figure, when it is another number.

    The spot is found by the 2-3 words before the figure in the text layer. Migdal
    2150's digit font: text layer "במהלך 40 ימים", OCR of the print "במהלך 90 ימים".
    Empty when OCR agrees anywhere, or when the words cannot be found in OCR.
    """
    text, ocr = _clean(ref["text"]), _clean(ref["ocr"])
    if not ocr:
        return []
    pat = re.compile(r"(?<![\d.,])" + r",?".join(re.escape(c) for c in fact.value) + r"(?![\d]|[.,]\d)")
    other: list[str] = []
    for m in pat.finditer(text):
        words = _WORD.findall(text[max(0, m.start() - 40): m.start()])[-3:]
        if len(words) < 2:
            continue
        anchor = re.compile(r"[^א-תA-Za-z\d]{1,4}".join(re.escape(w) for w in words))
        if len(anchor.findall(text)) > 1:
            continue  # the same words precede several figures (a list of caps) - no single spot
        for a in anchor.finditer(ocr):
            n = _NUMBER.search(ocr[a.end(): a.end() + 12])
            if not n:
                continue
            got = _norm(n.group(1))
            if got == fact.value:
                return []
            # A mis-mapped digit font keeps the length and the unit (40 -> 90 ימים, 400 -> 100 ₪);
            # OCR noise drops digits ("0", "2" for 12) or garbles the unit ("50 ומי") - not counted.
            tail = ocr[a.end() + n.end(): a.end() + n.end() + 9]
            if len(got) != len(fact.value) or (fact.unit != "age" and not _UNIT_RE[fact.unit].search(tail)):
                continue
            other.append(ocr[max(0, a.start() - 10): a.end() + n.end() + 12])
    return other


# --- reference texts -----------------------------------------------------------------------

def _cache_file(doc_id: str) -> Path:
    return _CACHE / (hashlib.sha1(doc_id.encode("utf-8")).hexdigest()[:16] + ".json")


def reference_texts(doc_id: str, pdf: Path, do_ocr: bool = True) -> dict:
    cache = _cache_file(doc_id)
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    binary = _pdftotext_binary()
    text = subprocess.run([binary, "-enc", "UTF-8", str(pdf), "-"], capture_output=True).stdout.decode("utf-8", "ignore") if binary else ""
    ocr = ""
    if do_ocr:
        from core.ocr.engine import TesseractEngine  # noqa: PLC0415
        from core.pdf_processing.document import PdfDocument  # noqa: PLC0415

        engine = TesseractEngine(get_settings().tessdata_dir)
        with PdfDocument(pdf) as doc:
            ocr = "\n".join(engine.run(doc.render_page_to_image(i, dpi=300)).text for i in range(doc.page_count))
    data = {"doc_id": doc_id, "pdf": str(pdf), "text": text, "ocr": ocr}
    _CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _load_page(page: Path) -> dict:
    m = _DATA_LINE.search(page.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"{page}: no `const DATA = ...;` line")
    return json.loads(m.group(1))


def _pdf_paths(ids: list[str]) -> dict[str, Path]:
    raw = get_settings().raw_documents_dir
    with session_scope() as s:
        return {d.id: raw / d.file_path for d in s.scalars(select(Document).where(Document.id.in_(ids)))}


# --- checks --------------------------------------------------------------------------------

def check_numbers(label: str, text: str, ref: dict) -> list[dict]:
    """Figures of one page text that the appendix's own print does not show."""
    found = []
    for fact in facts(text):
        in_ocr, in_text = presence(ref["ocr"], fact), presence(ref["text"], fact)
        differs = ocr_disagrees(ref, fact) if in_text != "no" else []
        if differs:
            kind = "ocr_differs"  # the strong signal: same spot, another number in the print
        elif in_ocr == "unit" or (not ref["ocr"] and in_text == "unit"):
            continue
        elif in_text == "unit":
            # Hebrew OCR often loses the unit (BMI, %, ש"ח) but keeps the digits: only a figure
            # OCR does not show at all is suspect.
            if in_ocr == "bare":
                continue
            kind = "text_layer_only"
        else:
            kind = "no_unit_nearby" if "bare" in (in_ocr, in_text) else "not_in_pdf"
        found.append({"check": "number", "where": label, "kind": kind, "fact": fact.shown, "unit": fact.unit,
                      "ocr_reads": differs[:2],
                      "ocr_context": _windows(ref["ocr"], fact.value)[:2], "text_context": _windows(ref["text"], fact.value)[:2]})
    return found


_STOP = {"בגין", "עבור", "לגבי", "הנספח", "בנספח", "נספח", "במקרה", "מקרה", "הביטוח", "ביטוח", "סכום", "תקרת", "תקרה",
         "הגדרת", "תנאי", "תנאים", "כיסוי", "הכיסוי", "חריג", "השוואה", "שונה", "שונים", "קיום", "מוזכר",
         "פיצוי", "שיפוי", "החזר", "תקופת", "תקופה", "תקופות", "מקרים", "מסוימים", "מסוימות", "ייחודיות",
         "למחלות", "מחלות", "מחלה", "מסוים", "נוסף", "נוספים", "הוצאות", "תשלום", "סכומי", "גובה"}


def _topic_keys(topic: str) -> list[str]:
    """Stems (first 4 letters, ה/ב/ל/ו/מ prefix dropped) of a difference topic's content words."""
    keys = []
    for w in re.findall(r"[א-ת\"]{3,}", topic or ""):
        if w in _STOP:
            continue
        if len(w) > 4 and w[0] in "הבלומש":
            w = w[1:]
        keys.append(w[:4])
    return keys


def _near_topic(ref_text: str, value: str, keys: list[str], unit: str) -> list[str]:
    """Windows (+-90 chars) of B's PDF where the figure sits beside its unit and beside a topic word."""
    pattern = re.compile(r"(?<![\d.,])" + r",?".join(re.escape(c) for c in value) + r"(?![\d]|[.,]\d)")
    out = []
    for m in pattern.finditer(ref_text):
        w = ref_text[max(0, m.start() - 90): m.end() + 90]
        if _UNIT_RE[unit].search(ref_text[max(0, m.start() - 30): m.end() + 30]) and any(k in w for k in keys):
            out.append(w)
    return out


def check_difference(label: str, side_a: str, side_b: str, ref_b: dict, topic: str = "") -> list[dict]:
    """Side A's figures / key phrases that B's own PDF prints although the difference says B lacks them.

    A figure counts only where B's PDF prints it beside its unit and beside a word of the
    difference's topic ("5,000 ₪" near "השתתפות עצמית"): bare coincidences (a "20%" in the
    premium table) are not reported.
    """
    found = []
    keys = _topic_keys(topic)
    b_facts = {(f.value, f.unit) for f in facts(side_b)}
    claims_absent = bool(_ABSENT.match(side_b or ""))
    for fact in facts(side_a):
        if (fact.value, fact.unit) in b_facts or not keys:
            continue
        both = ref_b["ocr"] + "\n" + ref_b["text"]
        near = _near_topic(both, fact.value, keys, fact.unit)
        if near:
            found.append({"check": "difference", "where": label, "kind": "absent_claim" if claims_absent else "other_side_prints_it",
                          "fact": fact.shown, "unit": fact.unit, "side_b": side_b, "b_context": near[:2]})
    for phrase in _KEY_PHRASES:
        if phrase in (side_a or "") and phrase not in (side_b or ""):
            both = ref_b["ocr"] + "\n" + ref_b["text"]
            i = both.find(phrase)
            if i >= 0:
                found.append({"check": "difference", "where": label, "kind": "phrase_in_other_pdf", "fact": phrase,
                              "side_b": side_b, "b_context": [both[max(0, i - 60): i + 80]]})
    return found


def run(page: Path, ocr_only: bool, cached_only: bool = False) -> list[dict]:
    data = _load_page(page)
    docs = data["docs"]
    paths = _pdf_paths([d["id"] for d in docs])
    refs = {}
    for n, d in enumerate(docs, 1):
        pdf = paths.get(d["id"])
        if pdf is None or not pdf.exists():
            print(f"  [{n}/{len(docs)}] no PDF for {d['id']}")
            continue
        if cached_only and not _cache_file(d["id"]).exists():
            continue
        refs[d["i"]] = reference_texts(d["id"], pdf)
        print(f"  [{n}/{len(docs)}] {d['co']} {d['num']}: text {len(refs[d['i']]['text'])}, ocr {len(refs[d['i']]['ocr'])}", flush=True)
    if ocr_only:
        return []
    findings: list[dict] = []
    for d in docs:
        ref = refs.get(d["i"])
        if not ref:
            continue
        for qid, a in d["qa"].items():
            if a[0] == "FOUND" and a[1]:
                for f in check_numbers(f"{d['co']} {d['num']} | {qid}", a[1], ref):
                    findings.append({"doc": d["i"], **f})
    for k, o in enumerate(data["outcomes"]):
        a, b = docs[o["f"]], docs[o["t"]]
        if o["f"] not in refs or o["t"] not in refs:
            continue
        pair = f"{a['co']} {a['num']} -> {b['co']} {b['num']}"
        for x in o.get("diffs") or []:
            topic = x.get("topic", "")
            for side, doc, ref in (("document_a", a, refs[o["f"]]), ("document_b", b, refs[o["t"]])):
                for f in check_numbers(f"{pair} | diff [{topic}] {doc['co']}", x.get(side) or "", ref):
                    findings.append({"outcome": k, "doc": doc["i"], **f})
            for f in check_difference(f"{pair} | diff [{topic}] A->B", x.get("document_a") or "", x.get("document_b") or "", refs[o["t"]], topic):
                findings.append({"outcome": k, "doc": o["t"], **f})
            for f in check_difference(f"{pair} | diff [{topic}] B->A", x.get("document_b") or "", x.get("document_a") or "", refs[o["f"]], topic):
                findings.append({"outcome": k, "doc": o["f"], **f})
    return findings


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("page", nargs="?", type=Path, default=_DEFAULT_PAGE)
    p.add_argument("--ocr-only", action="store_true", help="only build the OCR cache")
    p.add_argument("--cached-only", action="store_true", help="check only documents whose OCR is already cached")
    p.add_argument("--report", type=Path, default=_ROOT / "data" / "processed" / "review_check_report.json")
    args = p.parse_args()
    init_db()
    findings = run(args.page, args.ocr_only, args.cached_only)
    if args.ocr_only:
        return
    args.report.write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")
    by_kind: dict[str, int] = {}
    for f in findings:
        by_kind[f"{f['check']}:{f['kind']}"] = by_kind.get(f"{f['check']}:{f['kind']}", 0) + 1
    print(f"{len(findings)} findings -> {args.report}")
    for k, v in sorted(by_kind.items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
