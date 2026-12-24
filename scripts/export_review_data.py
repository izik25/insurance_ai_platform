"""Rebuild the DATA blob of the client review page (frontend/public/review.html)
from the database, for the same documents the page already lists.

The page embeds one JSON object (`const DATA = {...};`): per document its
question-bank answers, fingerprint and canonical codes, plus every saved
document_matches row between two listed documents (the judge's verdict,
reasoning and material differences). After re-running the pipeline on the
review sample, this script refreshes that blob in place - document order
(and so every `i` index the saved reviewer marks refer to) is kept.

Usage: python scripts/export_review_data.py PAGE.html [PAGE2.html ...] [--check]
       --check: only report what would change, write nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from core.config.settings import get_settings  # noqa: E402
from core.database.models import (  # noqa: E402
    Document,
    DocumentCanonicalCode,
    DocumentFingerprint,
    DocumentMatch,
    DocumentQuestionAnswer,
)
from core.database.session import init_db, session_scope  # noqa: E402
from core.knowledge_base.registry import get_question_bank  # noqa: E402

_DROPPED_FILE = Path(__file__).resolve().parent.parent / "data" / "processed" / "review_dropped_verdicts.json"
_CONDENSED_FILE = Path(__file__).resolve().parent.parent / "data" / "processed" / "review_condensed.json"
_POINTS_FILE = Path(__file__).resolve().parent.parent / "data" / "processed" / "review_summary_points.json"
# Hand-reviewed per-document tags (client QA 2026-12-22): coverage tier (the page prefers a parallel
# of the same tier) and disclosure / summary documents (badge; missing fields are "missing", not "none").
_TAGS_FILE = Path(__file__).resolve().parent.parent / "docs" / "review_doc_tags.json"
_DATA_LINE = re.compile(r"^const DATA = (\{.*\});\s*$", re.M)
_FP_KEYS = (
    "waiting_period_days", "qualifying_period_days", "survival_period_days", "min_entry_age",
    "max_entry_age", "termination_age", "benefit_type", "benefit_amount_max", "maximum_benefit",
    "deductible_amount", "target_population",
)
_FP_FULL_KEYS = (
    "main_category", "coverage_family", "coverage_subtype", "benefit_model", "target_population",
    "waiting_period_days", "waiting_period_raw", "qualifying_period_days", "qualifying_period_raw",
    "survival_period_days", "survival_period_raw", "min_entry_age", "max_entry_age", "termination_age",
    "age_raw", "benefit_type", "benefit_amount_min", "benefit_amount_max", "benefit_amount_currency",
    "maximum_benefit", "benefit_percentage", "deductible_amount", "amount_raw", "covered_event_count",
    "major_exclusion_count", "special_condition_count",
)


# One currency sign on the page: two appendices that both say 4,500 should
# not look different because one PDF writes ש"ח and the other ₪ (round 5).
_SHEKEL = re.compile(r'(?<=\d)\s*(?:ש["״\u201d]ח|שקלים(?:\s+חדשים)?)(?![א-ת])')


# Client round 5: never "וכו'" (Phoenix 191's caps answer had one). The
# insurer's gender (המבטחת / המבטח) is left as the PDF has it: changing the
# noun broke the verb ("המבטח תיאמה").
_ETC = re.compile(r",?\s*וכו['׳]?(?![א-ת])")


def _display(text: str | None) -> str | None:
    if not text:
        return text
    text = _ETC.sub("", _SHEKEL.sub(" ₪", text)).rstrip()
    # One-line answers end with a period, so two identical answers look identical.
    return text + "." if "\n" not in text and text[-1].isalpha() else text


def _page_count(path: Path) -> int | None:
    import fitz  # noqa: PLC0415

    try:
        with fitz.open(path) as pdf:
            return pdf.page_count
    except Exception:  # noqa: BLE001
        return None


def _num(v):
    return round(v, 3) if isinstance(v, float) else v


def _ranking_scores(session, ids: list[str], pairs: list[tuple[int, int]], index_ids: list[str]) -> dict:
    import importlib.util

    from core.matching.profiles.registry import get_profile_for_category
    from core.matching.quantitative_score import compute_quantitative_score

    spec = importlib.util.spec_from_file_location(
        "match_documents_v2", Path(__file__).resolve().parent / "match_documents_v2.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    features, _index = module._load_features_and_index(session, None, None, set(ids))
    scores = {}
    for f, t in pairs:
        a, b = features.get(index_ids[f]), features.get(index_ids[t])
        if a is not None and b is not None:
            result = compute_quantitative_score(a, b, get_profile_for_category(a.category_id))
            edition = next((d.score for d in result.dimensions if d.dimension == "edition"), None)
            scores[(f, t)] = (0.5 if edition is None else edition, result.final_score)
    return scores


def rebuild(data: dict) -> dict:
    docs = data["docs"]
    ids = [d["id"] for d in docs]
    index = {doc_id: i for i, doc_id in enumerate(ids)}
    with session_scope() as s:
        answers: dict[str, dict] = {i: {} for i in ids}
        for a in s.scalars(select(DocumentQuestionAnswer).where(DocumentQuestionAnswer.document_id.in_(ids))):
            answers[a.document_id][a.question_id] = [a.status, _display(a.answer_text), a.evidence_text, a.evidence_page]
        pages = {d.id: _page_count(get_settings().raw_documents_dir / d.file_path)
                 for d in s.scalars(select(Document).where(Document.id.in_(ids)))}
        for doc_id, qa in answers.items():
            for a in qa.values():
                if a[3] is not None and pages.get(doc_id) and not 1 <= a[3] <= pages[doc_id]:
                    a[3] = None  # a page the PDF does not have is never shown
        fps = {f.document_id: f for f in s.scalars(select(DocumentFingerprint).where(DocumentFingerprint.document_id.in_(ids)))}
        codes: dict[str, list] = {i: [] for i in ids}
        for c in s.scalars(
            select(DocumentCanonicalCode)
            .where(DocumentCanonicalCode.document_id.in_(ids))
            .order_by(DocumentCanonicalCode.code_category, DocumentCanonicalCode.code)
        ):
            codes[c.document_id].append([c.code_category, c.code])
        matches = list(s.scalars(
            select(DocumentMatch).where(DocumentMatch.document_id.in_(ids), DocumentMatch.matched_document_id.in_(ids))
        ))
        tags = json.loads(_TAGS_FILE.read_text(encoding="utf-8")) if _TAGS_FILE.exists() else {}
        rows = {r.id: r for r in s.scalars(select(Document).where(Document.id.in_(ids)))}
        raw = get_settings().raw_documents_dir
        paths = {doc_id: raw / r.file_path for doc_id, r in rows.items()}
        for d in docs:
            row = rows[d["id"]]
            d["name"] = row.appendix_name or d["name"]
            # The PDF's own page count: the page never links to a page past it (client QA 2026-12-22:
            # 41 citations pointed past the end of their PDF).
            d["pg"] = _page_count(raw / row.file_path)
            d.pop("tier", None)
            d.pop("partial", None)
            d.pop("tierLabel", None)
            if d["id"] in tags.get("tier", {}):
                d["tier"] = tags["tier"][d["id"]]
            # tier_label: what the page shows instead of the tier (the tier itself still picks the parallel) -
            # final QA 2026-12-23: Ayalon מימונית (pre-reform) is not labelled "שקל ראשון".
            if d["id"] in tags.get("tier_label", {}):
                d["tierLabel"] = tags["tier_label"][d["id"]]
            if d["id"] in tags.get("partial", {}):
                d["partial"] = tags["partial"][d["id"]]
            fp = fps.get(d["id"])
            if fp is None:
                raise SystemExit(f"no fingerprint for {d['id']}")
            d["fp"] = {k: _num(getattr(fp, k)) for k in _FP_KEYS}
            d["fpFull"] = {k: _num(getattr(fp, k)) for k in _FP_FULL_KEYS}
            d["adj"] = list((fp.raw_features or {}).get("sanity_adjustments") or [])
            d["cov"] = (fp.raw_features or {}).get("is_coverage_document", True)
            d["qa"] = dict(sorted(answers[d["id"]].items()))
            d["codes"] = codes[d["id"]]
        outcomes = []
        for m in sorted(matches, key=lambda m: (index[m.document_id], index[m.matched_document_id])):
            judge = (m.score_breakdown or {}).get("judge") or {}
            outcomes.append({
                "f": index[m.document_id], "t": index[m.matched_document_id],
                "s": round(m.final_score or m.similarity_score or 0, 3), "st": m.status,
                "v": m.auditor_verdict, "r": m.auditor_reasoning,
                "diffs": m.material_differences or [],
                "ev": judge.get("core_insured_event"), "pay": judge.get("core_payment_mechanism"),
            })
        # Several saved outcomes can point from one listed appendix to the
        # same company (the originally listed appendix and the exact-edition
        # twins added beside it); the page shows the first forward one, so
        # order them: confirmed first, then the same edition (deductible,
        # first-shekel vs HMO supplement), then fewer material differences,
        # then the ranking score. The score alone is code-overlap noise:
        # Harel 512 got Phoenix's 1992 appendix 191 (5 differences) over the
        # current twin 6788 (2 differences).
        rank = _ranking_scores(s, ids, [(o["f"], o["t"]) for o in outcomes], ids)
        outcomes.sort(key=lambda o: (
            o["f"], docs[o["t"]]["coId"], o["st"] != "auto_confirmed",
            -rank.get((o["f"], o["t"]), (0.5, 0.0))[0], len(o["diffs"]),
            -rank.get((o["f"], o["t"]), (0.5, 0.0))[1], o["t"],
        ))
        # Pairs the judge dropped are never saved to document_matches (the API
        # would serve them as matches). For appendices the client already
        # checked, their verdicts live in a side file so the page can show
        # "closest candidate, rejected because ..." instead of "not found".
        saved = {frozenset((o["f"], o["t"])) for o in outcomes}
        if _DROPPED_FILE.exists():
            for r in json.loads(_DROPPED_FILE.read_text(encoding="utf-8")):
                if r["status"] != "dropped" or r["document_id"] not in index or r["matched_document_id"] not in index:
                    continue
                f, t = index[r["document_id"]], index[r["matched_document_id"]]
                if frozenset((f, t)) in saved:
                    continue
                judge = r.get("judge") or {}
                outcomes.append({
                    "f": f, "t": t, "s": round(r.get("final_score") or 0, 3), "st": "dropped",
                    "v": r.get("auditor_verdict"), "r": r.get("auditor_reasoning"),
                    "diffs": r.get("material_differences") or [],
                    "ev": judge.get("core_insured_event"), "pay": judge.get("core_payment_mechanism"),
                })
        data["outcomes"] = outcomes
    # Question texts follow the bank, so a reworded or added question shows
    # its current text (a question id shared by two categories keeps the
    # first text; the page gives those rows their own short label).
    bank = get_question_bank()
    texts = {q.question_id: q.text_he for q in bank.base_questions}
    for questions in bank.category_questions.values():
        for q in questions:
            texts.setdefault(q.question_id, q.text_he)
    data["q"] = {**data.get("q", {}), **texts}
    attach_condensed(data)
    attach_full_text_mentions(data, paths)
    return data


# ---------- list points the other appendix's full text holds (PDF audit 2026-12-24, global the same day) ----------
# The page lines up the list rows (cover, covered events, extensions, early cancer, exclusions, limitations, war) point by
# point; a point the other side's extracted answers did not list showed "✗ אין" / "✓ אין חריג כזה" there and green / red
# "יש רק כאן" here - though the other PDF has it word for word (#27 Menorah 709: "שכר מנתח", "ציוד מתכלה" in all five
# parallels; #23 Harel 541: riots §8.1 and pre-existing condition §8.8 on page 4, Ayalon 529 drugs / suicide / nuclear
# §7.1-7.3, Direct 220/01 §7.2.1-7.2.3, Clal 2670 breast CIS §2.2.1).
# d.ft {question: {point: page}}: every point of a parallel appendix (same category or a judged pair) that this appendix's own
# PDF text holds - its words close together - and the page where they are. The page shows "כלול / נזכר בנוסח המלא" /
# "נזכר בנוסח המלא · עמוד N" there, never "✗ אין" / "✓ אין חריג כזה" / green / red. A mention is not a verdict (the clause can
# be a definition or a "לא ייחשב" list), so it only takes the false "none" away; it never marks a side better.
# Same word rules as the page (words / stems in review.html).
# Normalized matching (client, 2026-12-25 - the exact-wording lookup missed a clause worded a little differently or inside a
# longer sentence): words are split where Hebrew meets Latin (Direct 220/01 p.3 "סרטן שדCITU CARCINOMA IN"), lower-cased, a
# 3-letter word also counts without its one-letter prefix ("השד" / "בשד" = "שד"), and a word of a concept group counts as the
# group ("טרור" = "איבה", "מוות" = "פטירה", "in situ" = "CIS"). An exclusion naming one of the specific causes below (suicide,
# terror, riots, nuclear fission ...) is there when the other PDF names that cause anywhere. A cover a PDF names only outside
# a cover clause (Phoenix 5630 p.1: prostate up to Gleason 6 under "מקרה הביטוח אינו כולל") is a mention, d.fm - the page says
# "נזכר בנוסח המלא · עמוד N", never "כלול", never "✗ אין".
_GOOD_LIST_QS = ("base.covered_scope", "base.covered_events", "base.extensions_exist",
                 "critical_illness.partial_states_covered", "base.exceptions_to_exceptions")
_BAD_LIST_QS = ("base.exclusions", "base.limitations", "base.accident_war_military_exclusions")
_STOPW = set("של את על או עם לא אין כל גם רק אם עד מן בין לפי כמו אשר למעט כולל ללא הוא היא זה זו יש קיים קיימת מקרה מקרי "
             "ביטוח הביטוח המבוטח מבוטח תקופת תקופה פוליסה הפוליסה נספח הנספח כיסוי הכיסוי תגמול תגמולי סכום לאחר לפני "
             "במקרה בגין עקב".split())
# An exclusion point names its subject; "חריג" / "מוחרג" / "אלא אם" say nothing about which clause it is.
_BAD_STOPW = set("חריג חריגי חריגים החריג מוחרג מוחרגת מוחרגים מוחרגות סייג סייגים אלא".split())
_STOPW |= set("in of the and or to an with by for on as at is".split())
_FINAL = str.maketrans("םןץףך", "מנצפכ")
_WORD = re.compile(r"[\u05D0-\u05EA]+|[a-zA-Z]+|[0-9]+")
# One word for each spelling of the same thing (final letters as written - looked up after _FINAL).
_CONCEPT_WORDS = {
    "@cis": "situ citu cis insitu",
    "@gleason": "gleason גליסון",
    "@riot": "פרעות מהומות מהומה התפרעות התפרעויות",
    "@revolt": "מהפכה מרד מרידה התקוממות",
    "@terror": "טרור איבה חבלנות חבלני חבלנית חבלניות",
    "@suicide": "התאבדות התאבד להתאבד התאבדותו",
    "@death": "מוות פטירה פטירת פטירתו נפטר מותו",
}
_CONCEPT = {w.translate(_FINAL): c for c, ws in _CONCEPT_WORDS.items() for w in ws.split()}
# "הפרעות" (neurological disturbances, Ayalon 1346 / Direct 216/02) is not "ה" + "פרעות".
_NO_HE_PREFIX = {"@riot"}
# Exclusion causes that name one clause: an exclusion point naming one is held when the other PDF names it anywhere (no
# window - Migdal 2150 p.3 lists them in one long sentence, Ayalon 1346 has "פעולת איבה" on p.7). Over the words joined by
# single spaces, after _drop_nuclear_war; never a war word ("חומר גרעיני מלחמתי" is nuclear material).
_BAD_CAUSES = {k: re.compile(v) for k, v in {
    "suicide": r"(?<!\S)[ובלהמשכ]{0,2}התאבד\S*",
    "selfharm": r"(?<!\S)[ובלהמשכ]{0,2}(פגיעה|חבלה|פציעה) [ה]?עצמית|(?<!\S)עצמית (במתכוון|מכוונת)",
    "terror": r"(?<!\S)[ובלהמשכ]{0,2}(טרור|איבה|חבלנות|חבלני\S*)(?!\S)",
    "riot": r"(?<!\S)[ובלמשכ]{0,2}(פרעות|מהומות|מהומה|התפרעות|התפרעויות)(?!\S)",
    "revolt": r"(?<!\S)[ובלהמשכ]{0,2}(מהפכה|מרד|מרידה|התקוממות)(?!\S)",
    "sabotage": r"(?<!\S)[ובלהמשכ]{0,2}(מעשה|מעשי|פעולת|פעולות|פעילות) חבלה(?!\S)",
    "fission": r"(?<!\S)[ובלהמשכ]{0,2}ביקוע(?!\S)",
    "fusion": r"(?<!\S)[ובלהמשכ]{0,2}היתוך(?!\S)",
    "radioactive": r"(?<!\S)[ובלהמשכ]{0,2}רדיואקטיבי\S*",
    "nonconv": r"(?<!\S)(לא|בלתי) קונבנציונ\S*",
    "nuclear_waste": r"(?<!\S)[ובלהמשכ]{0,2}פסולת [ה]?גרעינית",
    "xray": r"(?<!\S)[ובלהמשכ]{0,2}(קרינת|קרני) [ה]?רנטגן(?!\S)",  # never "צילום רנטגן" (a test, Ayalon 1346 p.5)
    "ionizing": r"(?<!\S)[ובלהמשכ]{0,2}קרינה [ה]?מיי?ננת",
}.items()}
# A specific term is named where it sits next to its subject, though the words between are scrambled (two-column PDFs, Clal
# 2670 p.4 "גידול ממאיר בערמונית ... עד לGleason Score"): a point holding the trigger keys is mentioned in a PDF holding every
# key group within _NEAR words. A mention only (d.fm, "נזכר בנוסח המלא") - the same words sit in the cancer definition's
# exclusions (Phoenix 5630 p.1, AIG p.4) as in an early-cancer cover (Direct 220/01 §3.2.2.2).
_NEAR = 40
_COMMON = {"של", "את", "על", "או", "לא", "כל", "עם", "אם", "הביטוח", "המבוטח", "ביטוח", "פוליסה", "הפוליסה", "סעיף", "לפי"}
_NEAR_TERMS = (({"@gleason"}, (("@gleason",), ("ערמו",))), ({"@cis", "שד"}, (("@cis",), ("שד",))))
# A one-word item in a disease / cover list is held only when it is a long, specific term ("אנגיוגרפיה" in the definition of
# "ניתוח" of every uniform surgery policy) - never a short general one ("ניתוח").
_ONE_WORD_MIN = 8
# ...nor what the insured owes: "מיסים והיטלים ... בעל הפוליסה חייב בתשלום" (AIG / Menorah 128) is not a cover.
_NEG_WORDS = {"לא", "אין", "אינו", "אינה", "אינם", "למעט", "חריג", "חריגים", "החריגים", "מוחרג", "מוחרגים", "חייב", "חייבים"}
_WINDOW = 12
# Exclusion clauses: two-column PDFs interleave the columns line by line (Harel 541 §8.1: "במהפכה, / משטרתית, / מלחמתית,").
_WINDOW_BAD = 24
# A disease name inside "לא ייחשב / לא יכלול ..." or under the exclusions heading is not a cover (early cancer, covered events).
_EXCL_CTX = 30
_EXCL_HEAD = {"חריגים", "החריגים", "סייגים", "הסייגים"}
_EXCL_VERB = re.compile(r"^(ייחשב|יחשב|ייחשבו|יחשבו|תחשב|תיחשב|יכלול|יכללו|ייכלל|יכלל|תכלול|יכוסה|יכוסו|ישולם)$")
# A surgery cover that pays "all the medical expenses needed for the surgery" covers each expense item of it.
_ALL_EXPENSES = re.compile(r"כל ההוצאות הרפואיות|את כל ההוצאות")
# The coverage layer ("משלים שב"ן", "שקל ראשון") is its own row (tier), never a cover item found in a wording.
_LAYER_ITEM = re.compile(r'שב["״]?ן|משלים|שקל ראשון')
_EXPENSE_ITEM = re.compile(r"שכר (מנתח|רופא|מרדים)|רופא מרדים|חדר ניתוח|ציוד מתכלה|שתלים|תרופות|בדיקות")
# "חומר גרעיני מלחמתי" (Direct 220/01 §7.2.3) is nuclear material, not war: the adjective never counts as a war word.
_NUCLEAR = re.compile(r"^ה?גרעיני(ת|ים|ות)?$")
_PARTS = re.compile(r"\s*[,;/]\s*|\s+או\s+")
_WAR_ADJ = re.compile(r"^ה?מלחמתי(ת|ים|ות)?$")


def _concept(w: str) -> str | None:
    if w in _CONCEPT:
        return _CONCEPT[w]
    if len(w) > 3 and w[0] in "ובלמשה" and w[1:] in _CONCEPT:
        c = _CONCEPT[w[1:]]
        return None if w[0] == "ה" and c in _NO_HE_PREFIX else c
    return None


def _stems(w: str) -> list[str]:
    w = w.translate(_FINAL).lower()
    v = [w[:4]]
    if len(w) > 4 and w[0] in "והבלמשכ":
        v.append(w[1:5])
    elif len(w) == 3 and w[0] in "הבול":
        v.append(w[1:])
    c = _concept(w)
    if c:
        v.append(c)
    return v


def _item_words(p: str, bad: bool = False) -> list[str]:
    stop = _STOPW | _BAD_STOPW if bad else _STOPW
    return list(dict.fromkeys(w for w in (t.lower() for t in _drop_nuclear_war(_WORD.findall(p))) if len(w) > 1 and w not in stop))


def _causes(text: str) -> list[str]:
    """The specific exclusion causes (_BAD_CAUSES) a text names, in order."""
    return [k for k, rx in _BAD_CAUSES.items() if rx.search(text)]


def _drop_nuclear_war(toks: list[str]) -> list[str]:
    """'מלחמתי' right after (or, reversed Hebrew, right before) 'גרעיני' is part of 'nuclear material', not a war word."""
    out = list(toks)
    for i, t in enumerate(toks):
        if _WAR_ADJ.match(t) or _WAR_ADJ.match(t[::-1]):
            near = toks[max(0, i - 2):i] + toks[i + 1:i + 3]
            if any(_NUCLEAR.match(n) or _NUCLEAR.match(n[::-1]) for n in near):
                out[i] = "_"
    return out


class _FullText:
    """One PDF's words in reading order, with their page; each position also as the word spelled backwards (a page whose
    Hebrew comes out reversed, Migdal 2360: "חתנמ רכש")."""

    def __init__(self, pages: list[str]) -> None:
        toks: list[str] = []
        self.page: list[int] = []
        for n, text in enumerate(pages, 1):
            t = _WORD.findall(text)
            toks += t
            self.page += [n] * len(t)
        toks = [t.lower() for t in _drop_nuclear_war(toks)]
        self.toks = toks
        # Pages whose Hebrew comes out spelled backwards: more of the commonest words read backwards than forwards. A concept or
        # a cause is read backwards only there - "הביאו" (Migdal 541108103 p.7) backwards is "ואיבה", not terror.
        rev_pages = set()
        for n in sorted(set(self.page)):
            ws = [t for t, p in zip(toks, self.page) if p == n]
            if sum(w[::-1] in _COMMON for w in ws) > sum(w in _COMMON for w in ws):
                rev_pages.add(n)
        # Specific exclusion causes and the first page naming each, in the page's reading direction.
        self.causes: dict[str, int] = {}
        for n in sorted(set(self.page)):
            ws = [t for t, p in zip(toks, self.page) if p == n]
            flat = " ".join(w[::-1] for w in reversed(ws)) if n in rev_pages else " ".join(ws)
            for k in _causes(flat):
                self.causes.setdefault(k, n)
        self.neg = [t in _NEG_WORDS or t[::-1] in _NEG_WORDS for t in toks]
        self.at: dict[str, list[int]] = {}
        for i, t in enumerate(toks):
            fwd, back = _stems(t), _stems(t[::-1])
            if self.page[i] in rev_pages:
                fwd, back = back, fwd
            for s in {*fwd, *(s for s in back if not s.startswith("@"))}:
                self.at.setdefault(s, []).append(i)
        flat = " ".join(toks)
        rev = " ".join(t[::-1] for t in reversed(toks))
        self.all_expenses = bool(_ALL_EXPENSES.search(flat) or _ALL_EXPENSES.search(rev))

    def near(self, groups, win: int = _NEAR) -> int | None:
        """The page of the first place where a key of every group sits within win words of a key of the first group."""
        pos = [sorted({i for k in g for i in self.at.get(k, [])}) for g in groups]
        if not all(pos):
            return None
        for i in pos[0]:
            if all(any(abs(j - i) <= win for j in p) for p in pos[1:]):
                return self.page[i]
        return None

    def _excl_context(self, start: int) -> bool:
        before = self.toks[max(0, start - _EXCL_CTX):start]
        for k, t in enumerate(before):
            for w in (t, t[::-1]):
                if w in _EXCL_HEAD:
                    return True
                if _EXCL_VERB.match(w) and k and (before[k - 1] in ("לא", "אל") or before[k - 1][::-1] == "לא"):
                    return True
        return False

    def holds(self, p: str, surgeries: bool, kind: str = "good", strict: bool = False, parts: bool = True) -> int | None:
        pg = self._holds(p, surgeries, kind, strict)
        if pg is None and kind == "bad":
            flat = " ".join(t.lower() for t in _drop_nuclear_war(_WORD.findall(p)))
            pg = next((self.causes[k] for k in _causes(flat) if k in self.causes), None)
        if pg is None and kind == "bad":
            keys = {s for w in _item_words(p) for s in _stems(w)}
            pg = next((g for trig, groups in _NEAR_TERMS if trig <= keys and (g := self.near(groups)) is not None), None)
        if pg is None and kind == "bad" and parts:
            # An exclusion point that lists several causes ("חשיפה לקרינה מייננת, זיהום רדיואקטיבי, ... פסולת גרעינית",
            # Direct 220/01) is there when one of its causes is: Ayalon 529 §7.3 holds "זיהום רדיואקטיבי" and "פסולת
            # גרעינית" in other words around them. Only a cause of two words or more - one word ("תאונה") is everywhere.
            for part in _PARTS.split(p):
                if part != p and len(_item_words(part, True)) >= 2:
                    pg = self._holds(part, surgeries, kind, strict)
                    if pg is not None:
                        break
        return pg

    def _holds(self, p: str, surgeries: bool, kind: str = "good", strict: bool = False) -> int | None:
        """The page whose text holds the point, else None. kind "bad" (an exclusion): no negation test - exclusion clauses
        are worded "לא ישולם ... בשל" - and a wider window. strict (disease lists): not inside a "לא ייחשב" list / under the
        exclusions heading."""
        bad = kind == "bad"
        ws = _item_words(p, bad)
        if not ws or _LAYER_ITEM.search(p):
            return None
        if bad and len(ws) == 1 and len(ws[0]) < 4:  # one short word ("תום", "שכר") is everywhere
            return None
        if strict and len(ws) == 1 and len(ws[0]) < _ONE_WORD_MIN:  # "תגמולי ניתוח" is only "ניתוח": Clal 2670's prostate-surgery clause is not a surgery benefit
            return None
        if surgeries and not bad and self.all_expenses and _EXPENSE_ITEM.search(p):
            return 0
        # Every word of a short item, three in four of a long one: "פיצוי חודשי השתלת לב/כליה" is not held by a
        # transplant definition that only names "לב, כליה".
        need = len(ws) if len(ws) <= 3 else -(-len(ws) * 3 // 4)
        win = _WINDOW_BAD if bad else _WINDOW
        hits = sorted({(i, k) for k, w in enumerate(ws) for s in _stems(w) for i in self.at.get(s, [])})
        for a, (start, _) in enumerate(hits):
            got = {k for i, k in hits[a:] if i < start + win}
            if len(got) < need:
                continue
            if not bad and any(self.neg[start:start + win]):
                continue
            if strict and self._excl_context(start):
                continue
            return self.page[start]
        return None


def attach_full_text_mentions(data: dict, paths: dict[str, Path]) -> None:
    import fitz  # noqa: PLC0415

    docs = data["docs"]
    near: dict[int, set[int]] = {i: set() for i in range(len(docs))}
    for i, d in enumerate(docs):
        for j, e in enumerate(docs):
            if i != j and d["cat"] == e["cat"]:
                near[i].add(j)
    for o in data["outcomes"]:
        near[o["f"]].add(o["t"])
        near[o["t"]].add(o["f"])
    for i, d in enumerate(docs):
        d.pop("ft", None)
        d.pop("fm", None)
        path = paths.get(d["id"])
        if not path or not path.exists():
            continue
        with fitz.open(path) as pdf:
            full = _FullText([pg.get_text() for pg in pdf])
        surg = d["cat"].startswith("health.surgeries")
        pts = lambda e, q: ((e.get("qs") or {}).get(q) or {}).get("pts") or []  # noqa: E731
        ft, fm = {}, {}
        for group, kind in ((_GOOD_LIST_QS, "good"), (_BAD_LIST_QS, "bad")):
            # A point listed under another question of the same kind on the other side (an exclusion under "war and
            # military" there, under "exclusions" here) is looked up too: the page looks a point up in the whole group.
            own = {p for q in group for p in pts(d, q)}
            seen: set[str] = set()
            for q in group:
                found, weak = {}, {}
                for j in sorted(near[i]):
                    for p in pts(docs[j], q):
                        if p in own or p in seen:
                            continue
                        seen.add(p)
                        pg = full.holds(p, surg, kind, strict=kind == "good" and q != "base.covered_scope")
                        if pg is not None:
                            found[p] = pg
                        elif kind == "good":
                            # Named in the wording but not in a cover clause (a "לא ייחשב" list, the exclusions): a mention.
                            # Never by one of its parts: "מוות מניתוח ... או תוך 7 ימים" is not held by "תוך 7 ימים".
                            pg = full.holds(p, surg, "bad", parts=False)
                            if pg is not None:
                                weak[p] = pg
                if found:
                    ft[q] = dict(sorted(found.items()))
                if weak:
                    fm[q] = dict(sorted(weak.items()))
        if ft:
            d["ft"] = ft
        if fm:
            d["fm"] = fm


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def attach_condensed(data: dict) -> None:
    """Short forms (yes/no, numbers, points) beside the page's long texts - client, 2026-12-13.

    Made by scripts/condense_review_texts.py, keyed by a hash of the text, so
    a short form only shows while its source text is unchanged: an answer
    re-run since then falls back to its full wording until it is condensed again.
    """
    ok = json.loads(_CONDENSED_FILE.read_text(encoding="utf-8")).get("ok", {}) if _CONDENSED_FILE.exists() else {}
    for d in data["docs"]:
        d["qs"] = {q: ok[h] for q, a in d["qa"].items() if a[1] and (h := _sha(a[1])) in ok}
    for o in data["outcomes"]:
        o.pop("rs", None)
        if o.get("r") and _sha(o["r"]) in ok:
            o["rs"] = ok[_sha(o["r"])]
        for x in o.get("diffs") or []:
            for src, dst in (("document_a", "as"), ("document_b", "bs")):
                x.pop(dst, None)
                if x.get(src) and _sha(x[src]) in ok:
                    x[dst] = ok[_sha(x[src])]
    attach_summary_points(data)


def attach_summary_points(data: dict) -> None:
    """o.sp: the judge summary as side-by-side points {t, a, b} (b "=" when the same) - client, 2026-12-13.

    Made by scripts/split_review_summaries.py, keyed by a hash of the pair's
    summary and differences, so a re-judged pair falls back to the plain summary.
    """
    if not _POINTS_FILE.exists():
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from split_review_summaries import collect_key  # noqa: PLC0415

    ok = json.loads(_POINTS_FILE.read_text(encoding="utf-8")).get("ok", {})
    for o in data["outcomes"]:
        o.pop("sp", None)
        k = collect_key(data, o)
        if k and k in ok:
            o["sp"] = ok[k]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("pages", nargs="+", type=Path)
    p.add_argument("--check", action="store_true")
    p.add_argument("--ft-only", type=Path, metavar="PDF_DIR",
                   help="only recompute the full-text mentions (d.ft / d.fm) from the PDFs in PDF_DIR (the page's pdf/dN.pdf "
                        "names, e.g. the polydata-review copy) - no database")
    args = p.parse_args()
    if args.ft_only:
        for page in args.pages:
            html = page.read_text(encoding="utf-8")
            m = _DATA_LINE.search(html)
            data = json.loads(m.group(1))
            before = [(d.get("ft"), d.get("fm")) for d in data["docs"]]
            attach_full_text_mentions(data, {d["id"]: args.ft_only / Path(d["pdf"]).name for d in data["docs"]})
            changed = sum(b != (d.get("ft"), d.get("fm")) for b, d in zip(before, data["docs"]))
            print(f"{page}: full-text mentions changed in {changed}/{len(data['docs'])} documents")
            if not args.check:
                blob = json.dumps(data, ensure_ascii=False, separators=(", ", ": "))
                page.write_text(html[: m.start(1)] + blob + html[m.end(1):], encoding="utf-8", newline="")
        return
    init_db()
    for page in args.pages:
        html = page.read_text(encoding="utf-8")
        m = _DATA_LINE.search(html)
        if not m:
            raise SystemExit(f"{page}: no `const DATA = ...;` line")
        old = json.loads(m.group(1))
        new = rebuild(json.loads(m.group(1)))
        changed_docs = [d["id"] for d, o in zip(new["docs"], old["docs"]) if d != o]
        pairs_old = {(o["f"], o["t"]) for o in old["outcomes"]}
        pairs_new = {(o["f"], o["t"]) for o in new["outcomes"]}
        print(f"{page}: {len(changed_docs)}/{len(new['docs'])} documents changed; "
              f"outcomes {len(pairs_old)} -> {len(pairs_new)} "
              f"(+{len(pairs_new - pairs_old)} new, -{len(pairs_old - pairs_new)} gone)")
        if not args.check:
            blob = json.dumps(new, ensure_ascii=False, separators=(", ", ": "))
            html = html[: m.start(1)] + blob + html[m.end(1):]
            page.write_text(html, encoding="utf-8", newline="")


if __name__ == "__main__":
    main()
