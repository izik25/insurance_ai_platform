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
from core.questions.validation import (  # noqa: E402
    claims_deduction,
    GENERAL_TERMS_NOTE,
    TERMINATION_ITEM,
    apply_global_guardrails,
    inferred_denial,
    defers_to_general_terms,
    document_deducts,
    drop_segments,
    fix_bcc_spread,
    fix_unlimited_preexisting,
    fix_survival_label,
    fix_survival_nums,
    preexisting_duration_unstated,
    SCHEDULE_DEDUCTIBLE,
    survival_only_days,
    deductible_in_schedule,
    fix_schedule_deductible,
    subject_to_general_terms,
)
from core.questions.validation import _SEGMENT  # noqa: E402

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
            answers[a.document_id][a.question_id] = row = [a.status, _display(a.answer_text), a.evidence_text, a.evidence_page]
            # More pages a hand-checked answer cites (raw_response.pages; client 2026-12-25 #17: caps p.2-3, exclusions p.3-4).
            more = (a.raw_response or {}).get("pages") if isinstance(a.raw_response, dict) else None
            if more:
                row.append(sorted({int(x) for x in more} - {a.evidence_page}))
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
    print("global guardrails:", apply_text_guardrails(data, paths))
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
    "@death": "מוות מות פטירה פטירת פטירתו נפטר מותו",  # "במות המבוטח" = "מוות" (global guardrails 2026-12-25, #40)
    # Israeli insurance synonyms (client, 2026-12-25, #4): "תשישות נפש" = dementia / Alzheimer (Hachshara 178 §17 p.8 says "דמנציה").
    "@dementia": "דמנציה דמנטיה דמנטית dementia alzheimer alzheimers אלצהיימר אלצהיימר",
}
# Synonyms (client, 2026-12-25, #4). "תשישות נפש" is dementia: a point's "תשישות נפש" becomes the one concept word, and a PDF's
# gets it added (Hachshara 178 §17 p.8 says only "דמנציה"). "סרטן שד / ערמונית מקומי" and "סרטן מוקדם" are Carcinoma in Situ
# (Clal 2909 §2.3 p.10-11 "סרטן שד CARCINOMA IN SITU", Migdal 2146 §3.6 p.10): "מקומי" / "מוקדם" right after "שד" / "ערמונית" /
# "סרטן" also counts as "in situ" (_EARLY_WORD / _EARLY_CTX, word by word, so a point needs no more words than before and
# "סרטן ערמונית בשלבים מוקדמים" is still held by "סרטן מוקדם"). "מקומי" alone is never in situ ("כריתה מקומית").
_PDF_DEMENTIA = re.compile(r"(תשישות\s+(?:ה)?נפש(?:ית)?)")
_PDF_DEMENTIA_REV = re.compile(r"((?:תי)?שפנ(?:ה)?\s+תושישת)")
_POINT_DEMENTIA = re.compile(r"תשישות\s+(?:ה)?נפש(?:ית)?")
_EARLY_WORD = re.compile(r"^(?:ה)?(?:מקומי|מקומית|מקומיים|מוקדם|מוקדמת|מוקדמים)$")
_EARLY_CTX = re.compile(r"^[ובהלמש]{0,2}(?:שד|ערמונית|סרטן|הערמונית|השד)$")


# Bariatric surgery (client, 2026-12-26, #21): "ניתוח לקיצור קיבה" (Harel 462 §4.3.2) = "ניתוח בריאטרי" (Direct 200/01 §7.3.2,
# Migdal 2356 §8.3.2, Phoenix 6786 §6.3): the phrase gets the word "בריאטרי" added, in points and PDFs alike.
_STOMACH_STAPLING = re.compile(r"(קיצור\s+(?:ה)?קיבה)")


# Client, 2026-12-27 (#47 AIG Extra Care): "איבוד לדעת" / "איבוד דעת" is suicide (Hachshara 178 p.11, Harel 466 §8.5, Phoenix 5282
# §4.3.5 write "התאבדות"); a recurrent cancer = a second cancer = another malignant tumour (Hachshara 178 §1.4 covers "סרטן שני" after
# 60 months, AIG §3 "סרטן חוזר" after 5 years). The concept word is added to the phrase, in points and PDFs alike: "התאבדות" for the
# first, the token "recurcancer" for the second (the page's SYN_PHRASES add the same).
_SELF_KILL = re.compile(r"((?<![\u05D0-\u05EA])[ובלהמש]{0,2}א(?:י)?בוד\s+(?:ל)?(?:ה)?דעת)")
_RECUR_CANCER = re.compile(
    r"((?<![\u05D0-\u05EA])[ובלהמש]{0,2}(?:סרטן\s+(?:ה)?(?:חוזר|שני|נוסף)|גידול\s+(?:ה)?ממאיר\s+(?:ה)?(?:נוסף|חוזר|שני)"
    r"|מחלת\s+(?:ה)?סרטן\s+(?:ה)?(?:נוספת|חוזרת|השנייה|שנייה|השניה|שניה)|הישנות\s+(?:של\s+)?(?:ה)?(?:סרטן|מחלת\s+(?:ה)?סרטן|גידול)))")


def _synonyms(text: str, point: bool = False) -> str:
    text = _STOMACH_STAPLING.sub(r"\1 בריאטרי", text)
    text = _SELF_KILL.sub(r"\1 התאבדות", text)
    text = _RECUR_CANCER.sub(r"\1 recurcancer", text)
    if point:
        return _POINT_DEMENTIA.sub("דמנציה", text)
    return _PDF_DEMENTIA_REV.sub(r"היצנמד \1", _PDF_DEMENTIA.sub(r"\1 דמנציה", text))


_PROSTATE = re.compile(r"^[ובהלמש]{0,2}ערמונית$")


def _early_alts(prev: str, w: str) -> list[str]:
    """The concept keys of `w` when it is "מקומי" / "מוקדם" right after a breast / prostate / cancer word: in situ, and for the
    prostate also Gleason (Clal 2909 §2.3.2 / Migdal 2146 §3.6.2 cover it as surgery for "Gleason Score עד 6")."""
    if not (_EARLY_WORD.match(w) and _EARLY_CTX.match(prev)):
        return []
    # "carcinoma" too: a "Carcinoma in Situ" point is held by "סרטן ערמונית מקומי" (the word alone is not a concept - BCC is one)
    return ["@cis", *_stems("carcinoma"), "@gleason"] if _PROSTATE.match(prev) else ["@cis", *_stems("carcinoma")]


_CONCEPT = {w.translate(_FINAL): c for c, ws in _CONCEPT_WORDS.items() for w in ws.split()}
# "הפרעות" (neurological disturbances, Ayalon 1346 / Direct 216/02) is not "ה" + "פרעות".
_NO_HE_PREFIX = {"@riot"}
# Exclusion causes that name one clause: an exclusion point naming one is held when the other PDF names it anywhere (no
# window - Migdal 2150 p.3 lists them in one long sentence, Ayalon 1346 has "פעולת איבה" on p.7). Over the words joined by
# single spaces, after _drop_nuclear_war; never a war word ("חומר גרעיני מלחמתי" is nuclear material).
_BAD_CAUSES = {k: re.compile(v) for k, v in {
    "suicide": r"(?<!\S)[ובלהמשכ]{0,2}התאבד\S*|(?<!\S)[ובלהמשכ]{0,2}א(י)?בוד (ל)?(ה)?דעת(?!\S)",  # "איבוד לדעת" (2026-12-27, #47)
    # "לאחר תום תקופת הביטוח" is held by "לפני מועד תחילת תקופת הביטוח, או לאחר תום תקופת הביטוח" (client, 2026-12-27, #47: Harel
    # 466 §8.10 p.5 was "✓ אין חריג כזה" opposite AIG's "מקרה ביטוח לאחר תום תקופת הביטוח"). Only "לאחר / אחרי תום": "בתום" is the
    # end of cover, not this exclusion.
    # "סיום" / "סוף" is the same end (client, 2026-12-28: "לאחר תום/סיום הביטוח" - #21 Ayalon 1329 §4.1 against "מקרה לאחר סיום הביטוח")
    "after_end": r"(?<!\S)[ו]?(ל)?(אחר|אחרי) (תום|סיום|סוף) (תקופת )?(ה)?ביטוח(?!\S)",
    "selfharm": r"(?<!\S)[ובלהמשכ]{0,2}(פגיעה|חבלה|פציעה) [ה]?עצמית|(?<!\S)עצמית (במתכוון|מכוונת)",
    "terror": r"(?<!\S)[ובלהמשכ]{0,2}(טרור|איבה|חבלנות|חבלני\S*)(?!\S)",
    "riot": r"(?<!\S)[ובלמשכ]{0,2}(פרעות|מהומות|מהומה|התפרעות|התפרעויות)(?!\S)",
    "revolt": r"(?<!\S)[ובלהמשכ]{0,2}(מהפכה|מרד|מרידה|התקוממות)(?!\S)",
    "sabotage": r"(?<!\S)[ובלהמשכ]{0,2}(מעשה|מעשי|פעולת|פעולות|פעילות) חבלה(?!\S)",
    "fission": r"(?<!\S)[ובלהמשכ]{0,2}ביקוע(?!\S)",
    "fusion": r"(?<!\S)[ובלהמשכ]{0,2}היתוך(?!\S)",
    "radioactive": r"(?<!\S)[ובלהמשכ]{0,2}רדיואקטיבי\S*",
    "nonconv": r"(?<!\S)(לא|בלתי) קונבנציונ\S*",
    # A nuclear weapon is war-time nuclear material (client, 2026-12-27, #29 Menorah 903 vs Direct 216/02): Direct §11.4.3 p.15
    # "חומר גרעיני מלחמתי / תהליכים גרעיניים" holds Menorah's "נשק לא קונבנציונלי (גרעיני, כימי או ביולוגי)" - never "✓ אין חריג
    # כזה". Over the words after _drop_nuclear_war ("מלחמתי" after "גרעיני" is gone): "נשק ... גרעיני" / "חומר / תהליכים גרעיניים".
    # A bare "(חריג ל)נשק לא קונבנציונלי" line is the same family (#29 Direct 216/02 in #4 / #14 / #19 / #22 / #29 / #34 / #36 / #47).
    "nukeweapon": r"(?<!\S)[ובלהמשכ]{0,2}נשק (?:[ה]?גרעיני\S*|(?:לא|בלתי) קונבנציונ\S*)"
                  r"|(?<!\S)[ובלהמשכ]{0,2}(?:חומר|חומרי|תהליכים|תהליך) [ה]?גרעיני\S*",
    "nuclear_waste": r"(?<!\S)[ובלהמשכ]{0,2}פסולת [ה]?גרעינית",
    "xray": r"(?<!\S)[ובלהמשכ]{0,2}(קרינת|קרני) [ה]?רנטגן(?!\S)",  # never "צילום רנטגן" (a test, Ayalon 1346 p.5)
    "ionizing": r"(?<!\S)[ובלהמשכ]{0,2}קרינה [ה]?מיי?ננת",
    # Fraudulent concealment is the statutory disclosure duty every policy holds ("בכוונת מרמה", #40 Ayalon 1120 / Menorah 319
    # were "✓ אין חריג כזה" opposite Phoenix 9629's "הסתרה בכוונת מרמה").
    "fraud": r"(?<!\S)[ובלה]{0,2}מרמה(?!\S)",
    # Service in a security / police body and taking part in military activity are one exclusion (client, 2026-12-26, #21: Harel
    # 462 §4.7 "שירות המבוטח בגוף ביטחוני או משטרתי" was "✓ אין חריג כזה" + green against Ayalon 1331 §6.7, Clal 4154 §6.2.1 and AIG
    # §10.7, which all exclude "פעילות (ישירה) בעלת אופי צבאי"). Never the administrative notice "בעת שירות צבאי ... כפוף להנחיות".
    "military": r"(?<!\S)[ובלהמשכ]{0,2}(פעילות|פעולה|פעולות)( ישירה)?( בעלת (אופי|אופן))? צבאי(ת|ות)?(?!\S)|(?<!\S)(אופי|אופן) צבאי(?!\S)"
                r"|(?<!\S)[ובלהמשכ]{0,2}גוף (ביטחוני|בטחוני)(?!\S)|(?<!\S)(ביטחוני|בטחוני) או משטרתי(?!\S)"
                # "חריג שירות ביטחוני" is the same exclusion (client, 2026-12-28, #3 Harel 541 / Migdal 2150 "פעילות בעלת אופי צבאי")
                r"|(?<!\S)[ובלהמשכ]{0,2}שירות (ב)?(ביטחוני|בטחוני)(?!\S)"
                # service in the army / IDF / security forces, a police action (client, 2026-12-28: #1 Ayalon Mimonit "שירותו של המבוטח
                # בצבא", #39 Phoenix 191 "שרותו של המבוטח בצה"ל" / "פעולה מלחמתית, צבאית, משטרתית" were "✓ אין חריג כזה")
                r"|(?<!\S)[ו]?(שירות|שרות)(ו)? (של )?(ה)?מבוטח (ב)?(צבא|צה ל|כוחות)(?!\S)|(?<!\S)[ו]?(שירות|שרות)(ו)? (ב)?(צבא|צה ל)(?!\S)"
                r"|(?<!\S)[ובלהמשכ]{0,2}כוחות (ה)?(ביטחון|בטחון)(?!\S)|(?<!\S)[ו]?צבאי(ת|ות|ים)? (או )?[ו]?משטרתי(ת|ות|ים)?(?!\S)"
                r"|(?<!\S)[ו]?שירות צבאי פעיל(?!\S)|(?<!\S)[ו]?משטרתי(ת|ות|ים)?(?!\S)",
    # cosmetic = aesthetic = "יופי" (client, 2026-12-28, #39 Phoenix 191 §9.1 "ניתוחים ו/או טיפולים קוסמטיים" against "ניתוחי יופי או
    # אסתטיקה")
    "cosmetic": r"(?<!\S)[ובלהמשכ]{0,2}(קוסמטי|קוסמטיים|קוסמטית|קוסמטיות|קוסמטיקה|אסתטי|אסתטיים|אסתטית|אסתטיות|אסתטיקה|אסטטי\S*)(?!\S)"
                 r"|(?<!\S)[ובלהמשכ]{0,2}(ניתוחי|ניתוח|למטרות|לצורכי|לצרכי|מטעמי) יופי(?!\S)",
}.items()}
# A generic exclusion holds its members (client, 2026-12-28, #18 Hachshara 49 §3ב p.1: "סרטני עור למיניהם, למעט מלנומה ממארת בעומק של
# יותר מ-0.75 מ"מ; גידולים או תופעות טרום סרטניות; סרטן מקומי (in situ) של צוואר הרחם; גידולים ... מהכשל החיסוני הנרכש" was "✓ אין חריג
# כזה" opposite BCC, SCC, Hyperkeratosis, thin melanoma, skin T-cell lymphoma, Kaposi / AIDS sarcoma, CIN1). (line member, generic
# wording in the appendix's own exclusions or its PDF); one way only - a "BCC" exclusion never holds "SCC".
_EXCL_FAMILIES = {k: (re.compile(a, re.I), re.compile(b, re.I)) for k, (a, b) in {
    "skin": (r"basal|bcc|squamous|scc|hyperkeratosis|היפרקרטוזיס|סרט[ןנ]\S* (ה)?עור|t ?-?cell\S*\s+lymphoma\S*\s+(של\s+)?(ה)?עור"
             r"|לימפומה\S*\s+(של\s+)?(ה)?עור|(ה)?עור\S*\s+(מסוג\s+)?t ?-?cell|(מלנומה|melanoma)\S*[^.;\n]{0,60}(פחות|עד|בעובי|בעומק|דק|מיטוזה|0[.,]75|1[.,]0|t1)"
             r"|מיטוזה|אולצרציה|אולצרציות",
             r"(סרטן|סרטני) (ה)?עור (למיניהם|לסוגיהם|לסוגיו|מכל (ה)?סוג\S*)|כל סוגי (ה)?סרטן (ה)?עור"),
    "precancer": (r"hyperkeratosis|היפרקרטוזיס|cin ?-?[12](?!\d)|דיספלזי\S*|dysplasia|טרום[ -]?סרטני\S*|קדם[ -]?סרטני\S*|pre-?malignan\S*"
                  r"|lgsil|(?<![a-z])v?ain(?![a-z])|(?<![a-z])vin(?![a-z])",
                  r"טרום[ -]?סרטני\S*|קדם[ -]?סרטני\S*|pre-?malignan\S*"),
    "cervix_situ": (r"cin ?-?[123](?!\d)|(in ?situ|מקומי|באתרו)[^.;\n]{0,40}צוואר (ה)?רחם|צוואר (ה)?רחם[^.;\n]{0,40}(in ?situ|מקומי|באתרו|cin)",
                    r"(in ?situ|מקומי|באתרו)[^.;\n]{0,40}צוואר (ה)?רחם|צוואר (ה)?רחם[^.;\n]{0,40}(in ?situ|מקומי|באתרו)"),
    "aids_tumor": (r"קפושי|kaposi|(סרקומה|גידול\S*|לימפומה|סרטן)[^.;\n]{0,40}(aids|איידס|hiv|הכשל החיסוני)|(aids|איידס|hiv)[^.;\n]{0,40}(סרקומה|גידול)",
                   r"(גידול\S*|סרטן\S*|סרקומה)[^.;\n]{0,80}(איידס|aids|הכשל החיסוני)|(איידס|aids)[^.;\n]{0,40}(גידול\S*|סרטן\S*)"),
}.items()}


def excl_family(line: str, texts: list[str]) -> str | None:
    """The family whose member the exclusion line names while one of the texts (the appendix's exclusions) names it generically."""
    for k, (member, generic) in _EXCL_FAMILIES.items():
        if member.search(line) and any(generic.search(t) for t in texts):
            return k
    return None
# Carve-outs of an exclusion ("מקרים שבהם חריג לא חל") by their subject (client, 2026-12-26, #21): bariatric surgery under the
# aesthetic exclusion is in every uniform surgery policy, worded "קיצור קיבה" / "ניתוח בריאטרי" / by the BMI - a carve-out point
# naming it is held by a PDF naming it anywhere ("כלול" when every BMI figure of the point is on that page, else "נזכר": Migdal
# 2356 writes BMI 30 where the others write 40).
_CARVE_CAUSES = {k: re.compile(v) for k, v in {
    "bariatric": r"(?<!\S)[ובלהמשכ]{0,2}בריאטרי\S*|(?<!\S)[ובלהמשכ]{0,2}קיצור (ה)?קיבה(?!\S)|(?<!\S)bmi(?!\S)",
}.items()}
# A specific term is named where it sits next to its subject, though the words between are scrambled (two-column PDFs, Clal
# 2670 p.4 "גידול ממאיר בערמונית ... עד לGleason Score"): a point holding the trigger keys is mentioned in a PDF holding every
# key group within _NEAR words. A mention only (d.fm, "נזכר בנוסח המלא") - the same words sit in the cancer definition's
# exclusions (Phoenix 5630 p.1, AIG p.4) as in an early-cancer cover (Direct 220/01 §3.2.2.2).
_GOOD_CONCEPTS = {"recurcancer"}
_BUNDLE = re.compile(r"^\s*(?:ה)?(?:מקרה|מקרי)\s+(?:ה)?ביטוח\s+(?:ה)?(?:מיוחד|מיוחדים)\S*\s*[:\-–]\s*(.+)$")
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
_DEDUCT_TAIL = re.compile(r"\s*,?\s*(?:ב|ל)?(?:ניכוי|אחרי ניכוי|לאחר ניכוי)\s+(?:ה)?השתתפות\s+(?:ה)?עצמית\s*$")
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
    return list(dict.fromkeys(w for w in (t.lower() for t in _drop_nuclear_war(_WORD.findall(_synonyms(p, point=True)))) if len(w) > 1 and w not in stop))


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


# ---------- exclusion sections (client, 2026-12-25: #7 Clal 2670 showed CIN3 "נזכר בנוסח המלא · עמוד 3" as early-cancer cover -
# p.3 lists it under "מקרה הביטוח אינו כולל") ----------
# A cover / definition point is looked up only outside the exclusion sections. A section HEADING ("מקרה הביטוח אינו כולל:",
# "חריגים", "סייגים", "החברה לא תהא אחראית", "תהיה פטורה") opens a section that runs until the text turns to a cover again
# ("ייחשב לעניין זה", "בנוסף לאמור", "זכאי ל", "התחייבות המבטח", "מכוסה" ...) or _EXCL_MAX characters; an inline exclusion
# inside a definition ("לא ייחשבו ...", "מוחרג") masks only its own sentence (at most _EXCL_INLINE characters) - a 1,800
# character mask from every "לא ייחשב" hid the disease list of AIG Extra Care and Ayalon 307. Pages read backwards are never
# masked (the phrases do not match there).
_EXCL_HEADING = re.compile(
    r"(?:אינו|אינה|אינם|אינן|לא)\s+(?:כולל|כוללת|כוללים|יכלול|יכללו|מכסה|מכסים|תכסה|יכסה)\s*:"
    r"|(?<![א-ת])(?:ה)?(?:חריגים|סייגים)(?:\s+(?:ה)?כלליים)?(?:\s*[:\n]|\s+\d|\s*$)"
    r"|לא\s+(?:תהא|תהיה|יהיה|יהא)\s+(?:ה)?(?:אחראי|אחראית|חייב|חייבת)|(?:תהא|תהיה|יהיה|יהא)\s+פטור(?:ה)?\s+מ")
_EXCL_START = re.compile(
    r"(?:אינו|אינה|אינם|אינן|לא)\s+(?:כולל|כוללת|כוללים|יכלול|יכללו|ייכלל|ייחשב|יחשב|ייחשבו|יחשבו|תחשב|תיחשב|יכוסה|יכוסו|מכסה|מכסים|תכסה)(?![א-ת])"
    r"|(?<![א-ת])(?:מוחרג|מוחרגים|מוחרגת|מוחרגות)(?![א-ת])")
_EXCL_END = re.compile(
    r"(?:ייחשב|יחשב)\s+לעניין\s+זה|בנוסף\s+לאמור|התחייבות\s+(?:ה)?מבטח|זכאי(?:ם|ת)?\s+ל|מקרה\s+(?:ה)?ביטוח\s+(?:הינו|הוא)"
    r"|תיאור\s+(?:ה)?כיסוי|(?<![א-ת])(?:יכוסה|יכוסו|תכוסה|מכוסה|מכוסים|מכוסות)(?![א-ת])|(?<![א-ת])כיסוי\s+(?:ל|בגין)|יפצה|ישפה|תשלם\s+את")
_SENTENCE_END = re.compile(r"\.(?!\d)|;|\n\s*\d{1,2}(?:\.\d{1,2})*[.)]?\s")
_EXCL_MAX = 1800
_NONE_PT = re.compile(r"[–:\-]\s*(?:אין|לא|ללא)\s*\.?$")
_EARLY_CANCER_PT = re.compile(
    r"in\s*situ|(?<![A-Za-z])(?:CIS|CIN\d?|BCC|SCC|MGUS|CLL|DCIS|LCIS)(?![A-Za-z])|gleason|גליסון|טרום[- ]?סרטני|סרטן\s+מוקדם"
    r"|מקומי|דיספלזי|מלנומ|בזאלי|קשקשי|ערמונית|פוליפ|לימפומ|קפוסי|קפושי|בלוטת\s+התריס|תירואיד|ממאיר", re.I)
_EXCL_INLINE = 300


def exclusion_spans(text: str) -> list[tuple[int, int]]:
    """Character spans of the exclusion sections of a (logical-order) text."""
    found = []
    for m in _EXCL_HEADING.finditer(text):
        end = _EXCL_END.search(text, m.end(), m.end() + _EXCL_MAX)
        found.append((m.start(), end.start() if end else min(len(text), m.end() + _EXCL_MAX)))
    for m in _EXCL_START.finditer(text):
        end = _SENTENCE_END.search(text, m.end(), m.end() + _EXCL_INLINE)
        found.append((m.start(), end.start() if end else min(len(text), m.end() + _EXCL_INLINE)))
    spans: list[tuple[int, int]] = []
    for a, b in sorted(found):
        if spans and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    return spans


class _FullText:
    """One PDF's words in reading order, with their page; each position also as the word spelled backwards (a page whose
    Hebrew comes out reversed, Migdal 2360: "חתנמ רכש")."""

    def __init__(self, pages: list[str]) -> None:
        self.raw = list(pages)  # the pages as read (medical subjects, strict_words.subject_page)
        pages = [_synonyms(t) for t in pages]
        toks: list[str] = []
        self.page: list[int] = []
        starts: list[int] = []
        full = "\n".join(pages)
        off = 0
        for n, text in enumerate(pages, 1):
            ms = list(_WORD.finditer(text))
            toks += [m.group(0) for m in ms]
            starts += [off + m.start() for m in ms]
            self.page += [n] * len(ms)
            off += len(text) + 1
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
        # Carve-out subjects (_CARVE_CAUSES) and the first page naming each, with that page's words.
        self.carve: dict[str, int] = {}
        self.page_words: dict[int, set[str]] = {}
        for n in sorted(set(self.page)):
            ws = [t for t, p in zip(toks, self.page) if p == n]
            flat = " ".join(w[::-1] for w in reversed(ws)) if n in rev_pages else " ".join(ws)
            self.page_words[n] = set(flat.split())
            for k, rx in _CARVE_CAUSES.items():
                if rx.search(flat):
                    self.carve.setdefault(k, n)
        self.neg = [t in _NEG_WORDS or t[::-1] in _NEG_WORDS for t in toks]
        # Tokens inside an exclusion section (logical-order pages only).
        spans = exclusion_spans(re.sub(r"[\u0591-\u05C7]", "", full))
        self.excl = [False] * len(toks)
        k = 0
        for i, st in enumerate(starts):
            while k < len(spans) and spans[k][1] <= st:
                k += 1
            self.excl[i] = k < len(spans) and spans[k][0] <= st < spans[k][1] and self.page[i] not in rev_pages
        self.at: dict[str, list[int]] = {}
        for i, t in enumerate(toks):
            fwd, back = _stems(t), _stems(t[::-1])
            if self.page[i] in rev_pages:
                fwd, back = back, fwd
                fwd = [*fwd, *(_early_alts(toks[i + 1][::-1], t[::-1]) if i + 1 < len(toks) else []),
                       *(_early_alts(toks[i - 1][::-1], t[::-1]) if i else [])]
            elif i:
                fwd = [*fwd, *_early_alts(toks[i - 1], t)]
            for s in {*fwd, *(s for s in back if not s.startswith("@"))}:
                self.at.setdefault(s, []).append(i)
        flat = " ".join(toks)
        rev = " ".join(t[::-1] for t in reversed(toks))
        self.all_expenses = bool(_ALL_EXPENSES.search(flat) or _ALL_EXPENSES.search(rev))

    def near(self, groups, win: int = _NEAR, cover: bool = False) -> int | None:
        """The page of the first place where a key of every group sits within win words of a key of the first group
        (cover: never inside an exclusion section)."""
        pos = [sorted({i for k in g for i in self.at.get(k, []) if not (cover and self.excl[i])}) for g in groups]
        if not all(pos):
            return None
        for i in pos[0]:
            if all(any(abs(j - i) <= win for j in p) for p in pos[1:]):
                return self.page[i]
        return None

    def carve_out(self, p: str) -> tuple[int, bool] | None:
        """(page, every figure of the point on it) when the point names a carve-out subject this PDF names too."""
        flat = " ".join(t.lower() for t in _WORD.findall(_synonyms(p, point=True)))
        for k, rx in _CARVE_CAUSES.items():
            if rx.search(flat) and k in self.carve:
                pg = self.carve[k]
                figs = set(re.findall(r"\d+", p))
                return pg, figs <= self.page_words.get(pg, set())
        return None

    def good_concept(self, p: str) -> int | None:
        """A cover point naming a cover concept (_GOOD_CONCEPTS: a recurrent / second cancer) is held where this PDF names that
        concept outside an exclusion section (client, 2026-12-27, #47: Hachshara 178 §1.4 "סרטן שני" after 60 months showed "✗ אין"
        opposite AIG's "סרטן חוזר אחרי 5 שנים")."""
        words = set(_WORD.findall(_synonyms(p, point=True).lower()))
        for c in _GOOD_CONCEPTS & words:
            pos = [i for i in self.at.get(c[:4], []) if self.toks[i] == c and not self.excl[i]]
            if pos:
                return self.page[pos[0]]
        return None

    def bundle_part(self, p: str, surgeries: bool) -> int | None:
        """A named bundle of covers ("מקרה ביטוח מיוחד: מפרצת מוחית, הוצאת גלגל עין, צנתור כלילי טיפולי") is mentioned where this PDF
        holds one of its items (client, 2026-12-27, #47: Menorah 903 calls therapeutic catheterization a "מקרה ביטוח מיוחד"; AIG
        Extra Care §22 covers it as a full claim - never "✗ אין" there)."""
        m = _BUNDLE.match(p)
        if not m:
            return None
        for part in _PARTS.split(m.group(1)):
            if len(_item_words(part)) >= 2 and (pg := self._holds(part, surgeries, "good", strict=True)) is not None:
                return pg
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

    def holds(self, p: str, surgeries: bool, kind: str = "good", strict: bool = False, parts: bool = True,
              cover: bool = False) -> int | None:
        """cover: a cover / definition point - never found inside an exclusion section (global guardrails 2026-12-25)."""
        pg = self._holds(p, surgeries, kind, strict, cover)
        if pg is None and kind == "bad" and not cover:
            flat = " ".join(t.lower() for t in _drop_nuclear_war(_WORD.findall(p)))
            pg = next((self.causes[k] for k in _causes(flat) if k in self.causes), None)
        if pg is None and kind == "bad":
            iw = _item_words(p)
            keys = {s for k, w in enumerate(iw) for s in [*_stems(w), *(_early_alts(iw[k - 1], w) if k else [])]}
            pg = next((g for trig, groups in _NEAR_TERMS if trig <= keys and (g := self.near(groups, cover=cover)) is not None), None)
        if pg is None and kind == "bad" and parts:
            # An exclusion point that lists several causes ("חשיפה לקרינה מייננת, זיהום רדיואקטיבי, ... פסולת גרעינית",
            # Direct 220/01) is there when one of its causes is: Ayalon 529 §7.3 holds "זיהום רדיואקטיבי" and "פסולת
            # גרעינית" in other words around them. Only a cause of two words or more - one word ("תאונה") is everywhere.
            for part in _PARTS.split(p):
                if part != p and len(_item_words(part, True)) >= 2:
                    pg = self._holds(part, surgeries, kind, strict, cover)
                    if pg is not None:
                        break
        return pg

    def _holds(self, p: str, surgeries: bool, kind: str = "good", strict: bool = False, cover: bool = False) -> int | None:
        """The page whose text holds the point, else None. kind "bad" (an exclusion): no negation test - exclusion clauses
        are worded "לא ישולם ... בשל" - and a wider window. strict (disease lists): not inside a "לא ייחשב" list / under the
        exclusions heading."""
        bad = kind == "bad"
        ws = _item_words(p, bad)
        if not ws or _LAYER_ITEM.search(p):
            return None
        if bad and len(ws) == 1 and len(ws[0]) < 4:  # one short word ("תום", "שכר") is everywhere
            return None
        if strict and len(ws) == 1 and len(ws[0]) < _ONE_WORD_MIN and not _concept(ws[0].translate(_FINAL)):  # "תגמולי ניתוח" is only "ניתוח": Clal 2670's prostate-surgery clause is not a surgery benefit
            return None
        if surgeries and not bad and self.all_expenses and _EXPENSE_ITEM.search(p):
            return 0
        # Every word of a short item, three in four of a long one: "פיצוי חודשי השתלת לב/כליה" is not held by a
        # transplant definition that only names "לב, כליה".
        need = len(ws) if len(ws) <= 3 else -(-len(ws) * 3 // 4)
        win = _WINDOW_BAD if bad else _WINDOW
        alt = [[*_stems(w), *(_early_alts(ws[k - 1], w) if k else [])] for k, w in enumerate(ws)]
        hits = sorted({(i, k) for k, w in enumerate(ws) for s in alt[k] for i in self.at.get(s, [])})
        for a, (start, _) in enumerate(hits):
            got = {k for i, k in hits[a:] if i < start + win}
            if len(got) < need:
                continue
            if not bad and any(self.neg[start:start + win]):
                continue
            if strict and self._excl_context(start):
                continue
            if cover and any(self.excl[i] for i, k in hits[a:] if i < start + win):
                continue
            return self.page[start]
        return None


# ---------- strict line statuses (client, 2026-12-27: systemic QA, check 3 - "tighten 'נזכר בנוסח המלא'") ----------
# Every list line a parallel shows is looked up in this appendix: its distinctive words as whole words, together
# (core/matching/strict_words). d.ft {q: {line: page}}: its PDF holds the line in a cover clause (an exclusion: anywhere) -
# "כלול / נזכר בנוסח המלא · עמוד N"; d.fm: a documented concept only (Gleason / CIS near terms) - "נזכר"; d.fo {q: {line: 1}}: one
# sentence / point of its own answers holds it - "נזכר בנוסח המלא"; d.fp: some of the line's words are there but not together
# ("פגיעה פסיכולוגית" for "טיפולים פסיכולוגיים") - neutral "לא מפורט בנספח", no green either side; d.fn: none of it - "✗ אין" /
# "✓ אין חריג כזה" (the general-terms rules still come first). A cover line the PDF names only inside an exclusions section is not
# held by it. Concept rules that stay (each documented in CLAUDE.md): exclusion causes (_BAD_CAUSES), a surgery's "כל ההוצאות
# הרפואיות", the synonym words (_synonyms), a bundle's items, a carve-out's subject, a recurrent cancer. Pages: never a Table of
# Contents page. Text: the pipeline's own reading (core/pdf_processing/page_text_cache: OCR for scanned PDFs, RTL repair).
_KIND_Q = {"bad": re.compile(r"exclu|limitation|preexisting|congenital|war|waiting|qualifying"),
           "good": re.compile(r"cover|extension|partial|event|benefit|scope|repeat|second|compensation|exceptions|calculation")}
_EXCEPT_TAIL = re.compile(r"\s+(?:למעט|פרט\s+ל|אלא\s+אם|מלבד)\s.*$")


def _own_segments(d: dict, kind: str) -> list[str]:
    out = []
    for q, a in d["qa"].items():
        if _KIND_Q[kind].search(q) and a and a[1]:
            out.append(" ".join(x for x in re.split(r"(?<=[.;\n])", a[1]) if GENERAL_TERMS_NOTE not in x))
            out += [x for x in (((d.get("qs") or {}).get(q) or {}).get("pts") or []) if GENERAL_TERMS_NOTE not in x]
    return out


# A cover line "<head>: <items>" whose head concept the appendix covers (client, 2026-12-28, #33 vs Clal 2670 "סרטן מוקדם: ...", d11
# §2.2 15% up to 50,000 ₪; Menorah 903 §2.1.3 "השתלת איברים"): "נזכר בנוסח המלא" with the page, never "לא מפורט בנספח". The head needs two
# distinctive words besides generic ones ("פיצוי מיוחד", "מקרה ראשון", "קבוצה ראשונה", "למלווה" are no concept), and an acronym
# ("בחו"ל") stands as it is printed.
_HEAD_OF_LINE = re.compile(r"^\s*(?:כיסוי|פיצוי|תגמול)?\s*([^:]{4,40}):\s*\S")
_HEAD_GENERIC = re.compile(r"^(?:[ובלהמש]{0,2})(?:מיוחד\S*|ראשו\S*|שני\S*|שלישי\S*|רביעי\S*|קבוצ\S*|מקר\S*|הרחב\S*|מלווה|כיסוי\S*|פיצוי\S*|"
                           r"תגמול\S*|נוס\S*|כללי\S*|בסיס\S*|מוגדל\S*|מורחב\S*|ביטוח\S*|בנספח|לנספח)$")


def head_concept(p: str) -> list[str]:
    """The distinctive words of a cover line's head concept, [] when the line has no head of two such words."""
    from core.matching.strict_words import distinctive  # noqa: PLC0415
    m = _HEAD_OF_LINE.match(p or "")
    if not m or re.search(r"[\"'״׳]", m.group(1)):
        return []
    dw = [w for w in distinctive(m.group(1)) if len(w) >= 3 and not _HEAD_GENERIC.match(w)]
    return dw if len(dw) >= 2 else []


_TRANSPLANT_ITEM = re.compile(r"השתלת\s+איברים|השתלות\s+איברים|השתלת\s+איבר(?!\S)|השתלה\s+של\s+איבר\S*"
                             # "השתלה כהגדרת הפיקוח" is the transplant exclusion by the regulator's definition (#37 vs d35 §5.5)
                             r"|השתלה\s+[כל]?הגדרת\S*(?:\s+(?:ב|ל)?(?:ה)?(?:פיקוח|הוראות|המפקח|חוזר|חוק)\S*)+")

_TRANSPLANT_DEF = re.compile(r"(?<!\S)[ובלהמשכ]{0,2}(מח|עצם|עצמות|מתורם|לב|מלאכותי|איבר|איברים|לפי|הגדרת\S*|כהגדרת\S*|פיקוח|הפיקוח|הוראות|חוק|בחוק|מוחרג\S*|חריג|כולל|אחר|ו)(?!\S)")


def bare_transplant(line: str) -> bool:
    """The line is the transplant exclusion itself ("השתלה כהגדרת הפיקוח", "השתלת איברים, מח עצם מתורם, לב מלאכותי"), with no
    condition of its own ("השתלה רק לפי חוק השתלת איברים", "תנאים מיוחדים לאישור השתלת איברים" are restrictions of a transplant cover)."""
    if not _TRANSPLANT_ITEM.search(line or ""):
        return False
    rest = _TRANSPLANT_DEF.sub(" ", re.sub(r"[^\w\s]", " ", _TRANSPLANT_ITEM.sub(" ", line)))
    return not re.sub(r"(?<!\S)[ובל]?השתל\S*", " ", rest).strip()


def line_status(p: str, kind: str, q: str, idx, full: "_FullText", own: list[str], surg: bool) -> tuple[str, int]:
    """(status, page) of one parallel's line in this appendix: ft / fm / fo / fp / fn (see above)."""
    from core.matching.strict_words import distinctive, line_subjects, segments_hold, subject_held, subjects_page  # noqa: PLC0415
    good = kind == "good"
    look = _DEDUCT_TAIL.sub("", p) if good else p
    looks = [look or p]
    if _synonyms(looks[0], point=True) != looks[0]:
        looks.append(_synonyms(looks[0], point=True))
    if not good:
        core = _EXCEPT_TAIL.sub("", looks[0])  # an exclusion is its subject: "אלכוהוליזם / סמים למעט בהוראת רופא"
        if core != looks[0]:
            looks.append(core)
    strict_list = good and q not in ("base.covered_scope", "base.exceptions_to_exceptions")
    win = 14 if good else 24
    for t in looks:
        dw = distinctive(t)
        if not dw or _LAYER_ITEM.search(p):
            continue
        if strict_list and len(dw) == 1 and len(dw[0]) < _ONE_WORD_MIN and not _concept(dw[0].translate(_FINAL)):
            continue
        pg = idx.find(dw, cover=good and q != "base.exceptions_to_exceptions", win=win, no_neg=good and q != "base.exceptions_to_exceptions")
        if pg is not None:
            return "ft", pg
    # documented concepts
    if surg and good and full.all_expenses and _EXPENSE_ITEM.search(p):
        return "ft", 0
    if not good:
        flat = " ".join(t.lower() for t in _drop_nuclear_war(_WORD.findall(p)))
        pg = next((full.causes[k] for k in _causes(flat) if k in full.causes), None)
        if pg:
            return "ft", pg
        for part in _PARTS.split(_EXCEPT_TAIL.sub("", p)):
            dw = distinctive(part)
            if part != p and len(dw) >= 2 and (pg := idx.find(dw, win=win)) is not None:
                return "ft", pg
        # a generic exclusion of its own (#18 Hachshara 49: "סרטני עור למיניהם" holds "Basal Cell Carcinoma")
        if excl_family(p, full.raw):
            pg = next((n for n, t in enumerate(full.raw, 1) if excl_family(p, [t])), None)
            if pg:
                return "fm", pg
        if excl_family(p, own):
            return "fo", 1
        iw = _item_words(p)
        keys = {s for k, w in enumerate(iw) for s in [*_stems(w), *(_early_alts(iw[k - 1], w) if k else [])]}
        pg = next((g for trig, groups in _NEAR_TERMS if trig <= keys and (g := full.near(groups)) is not None), None)
        if pg:
            return "fm", pg
    else:
        pg = full.good_concept(p) or full.bundle_part(p, surg)
        if pg:
            return "ft", pg
        if q == "base.exceptions_to_exceptions":
            carve = full.carve_out(p)
            if carve is not None:
                return ("ft" if carve[1] else "fm"), carve[0]
    # medical subjects in another spelling / wording (client, 2026-12-28, #33 Migdal 2150 / #3 Ayalon 1346): "לויקמיה" in the cancer
    # definition, "CARCINOMA IN SITU של סרטן שד" for "סרטן שד מקומי", "C.L.L" in the exclusions. Every subject the line names must be
    # there - a cover in a cover clause, an exclusion in an exclusions section - else one sentence of its own answers names them all.
    keys = line_subjects(p)
    if keys:
        pg = subjects_page(p, full.raw, exclusion_spans, "excl" if not good else "any" if q == "base.exceptions_to_exceptions" else "cover")
        if pg:
            return "fm", pg
        if all(subject_held(k, own) for k in keys):
            return "fo", 1
    if good and (hw := head_concept(p)):
        pg = idx.find(hw, cover=True, win=14, no_neg=True)
        if pg is not None:
            return "fm", pg
    # one sub-clause of the PDF holds the line, "בחו"ל" = "מחוץ לישראל"; an exclusion "השתלת איברים" is §5.4 "השתלה" (client, 2026-12-28
    # round 2: Harel 512 §4.2.2-4.2.3, Ayalon 1330 §5.4)
    from core.matching.strict_words import abroad, clause_page  # noqa: PLC0415
    subs = [abroad(t) for t in looks]
    if not good:
        subs += [_TRANSPLANT_ITEM.sub(w, t) for t in subs if _TRANSPLANT_ITEM.search(t) for w in ("השתלה", "השתלת")]
        # the whole term anywhere: an exclusions chapter can run on past its heading's page (#37 vs d35 §5.5 p.4, heading p.3)
        if bare_transplant(p):
            pg = (clause_page(full.raw, ["השתלת", "איברים"], exclusion_spans, "any")
                  or clause_page(full.raw, ["השתלה"], exclusion_spans, "excl", min_words=1)  # Ayalon 1330 §5.4 "השתלה כהגדרתה בהוראות"
                  or clause_page(full.raw, ["השתלת"], exclusion_spans, "excl", min_words=1))
            if pg:
                return "fm", pg
    mode = "cover" if good and q != "base.exceptions_to_exceptions" else "excl" if not good else "any"
    for t in dict.fromkeys(subs):
        dw = distinctive(t)
        # a bare "השתלה" only in an exclusions section: a transplant policy covers it
        pg = clause_page(full.raw, dw, exclusion_spans, "excl" if not good else mode, min_words=1 if dw in (["השתלה"], ["השתלת"]) else 2)
        if pg:
            return "fm", pg
    # its own answers
    for t in looks:
        if segments_hold(own, distinctive(t)):
            return "fo", 1
    # partly there
    dw = distinctive(looks[-1] if not good else looks[0])
    if dw and (idx.share(dw, cover=good) >= 0.5 or any(segments_hold(own, [w]) for w in dw) and
               sum(segments_hold(own, [w]) for w in dw) / len(dw) >= 0.5):
        return "fp", 1
    if not good:
        # a bariatric restriction among the exclusions ("ניתוח בריאטרי רק עם BMI מעל 36"): this PDF names it too ("קיצור קיבה ...
        # אלא אם נובע מצורך רפואי", #11 Direct 92/01 §8.2.15) - a mention, never "✓ אין חריג כזה"
        carve = full.carve_out(p)
        if carve is not None:
            return "fm", carve[0]
        # an unconventional / nuclear weapon against a PDF excluding nuclear fission, fusion or radioactive contamination (#11 Direct
        # 92/01 §8.2.10 p.8): the same family in other words - neutral "לא מפורט בנספח", never "✓ אין חריג כזה"
        flat = " ".join(t.lower() for t in _drop_nuclear_war(_WORD.findall(p)))
        if re.search(r"נשק", p) and {"nonconv", "nukeweapon"} & set(_causes(flat)) and \
                any(k in full.causes for k in ("fission", "fusion", "radioactive")):
            return "fp", 1
    return "fn", 1


_EXCL_Q = re.compile(r"exclu|preexisting|congenital|war|excluded_states")
_LIMIT_Q = re.compile(r"limitation")


def _own_tagged(d: dict) -> list[tuple[str, str]]:
    """The appendix's own profile as (text, tag): "x" an exclusion-like question, "l" its limitations, "c" otherwise; short points
    first, then answer sentences. Statements only - never "לא מפורט בנספח" / "כפוף לתנאים הכלליים" (topics.usable_own)."""
    from core.matching.topics import usable_own  # noqa: PLC0415
    tag = lambda q: "x" if _EXCL_Q.search(q) else "l" if _LIMIT_Q.search(q) else "c"  # noqa: E731
    out = []
    for q, sh in (d.get("qs") or {}).items():
        out += [(p, tag(q)) for p in sh.get("pts") or [] if usable_own(p)]
    for q, a in (d.get("qa") or {}).items():
        if a and a[1] and a[0] in ("FOUND", "AMBIGUOUS"):
            out += [(x.strip(), tag(q)) for x in re.split(r"(?<=[.;])\s+|\n", a[1]) if 6 < len(x.strip()) <= 160 and usable_own(x)]
    return out


def topic_clause(p: str, kind: str, d: dict, body: list[str], own: list[tuple[str, str]]) -> tuple[int, str, str] | None:
    """(page or 0, the appendix's own wording, source) for a line whose topics (core/matching/topics.py) the appendix holds: its own
    point / answer sentence ("own-x" exclusions, "own-l" limitations, "own-c" otherwise), else its PDF clause ("cover" / "excl"). An
    exclusion line looks in exclusions first, a cover line in cover first; a PDF clause that reads garbled is shown as its page only."""
    from core.matching import topics as T  # noqa: PLC0415
    need = T.line_need(p)
    if not need:
        return None
    rxs = [r for t, _, r in T.COMPILED if t in need]
    own_hit = {tag: next((x for x, tg in own if tg == tag and all(r.search(x) for r in rxs)), None) for tag in ("x", "l", "c")}
    order = (("own", "x"), ("pdf", "excl"), ("own", "l"), ("own", "c")) if kind == "bad" else \
            (("own", "c"), ("own", "l"), ("pdf", "cover"), ("own", "x"), ("pdf", "excl"))
    for where, k in order:
        if where == "own" and own_hit[k]:
            return 0, own_hit[k][:160], f"own-{k}"
        if where == "pdf" and (h := T.find_all_in_pages(need, body, exclusion_spans, k)):
            return h[0], ("" if T.garbled(h[1]) else h[1]), k
    return None


def topic_table(d: dict, body: list[str]) -> dict[str, list]:
    """Where the appendix holds each topic (core/matching/topics.py), for a row the page builds from a question or a fallback, not
    from a list line (client, 2026-12-29, A1: Harel 515 "חסר במסמך" on the deductible rows though it says "אין השתתפות עצמית"):
    {topic: [own point / answer sentence, cover page, cover clause, exclusion page, exclusion clause]} ("" / 0 when none; a garbled
    clause is "" and only its page shows)."""
    from core.matching import topics as T  # noqa: PLC0415
    pts, sents = T.own_texts(d)
    out: dict[str, list] = {}
    for t, _, _ in T.TOPICS:
        own = T.own_point(t, pts) or T.own_point(t, sents)
        c = T.find_in_pages(t, body, exclusion_spans, "cover")
        x = T.find_in_pages(t, body, exclusion_spans, "excl")
        if own or c or x:
            clean = lambda h: "" if not h or T.garbled(h[1]) else h[1]  # noqa: E731
            out[t] = [(own or "")[:160], c[0] if c else 0, clean(c), x[0] if x else 0, clean(x)]
    return out


def attach_full_text_mentions(data: dict, paths: dict[str, Path]) -> None:
    from core.matching.strict_words import WordIndex  # noqa: PLC0415
    from core.pdf_processing.page_text_cache import page_texts  # noqa: PLC0415
    from core.questions.evidence_page import toc_pages  # noqa: PLC0415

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
        for k in ("ft", "fm", "fo", "fp", "fn", "fc", "tc"):
            d.pop(k, None)
        path = paths.get(d["id"])
        if not path or not path.exists():
            continue
        pages = page_texts(path)
        toc = toc_pages(pages)
        body = ["" if n in toc else t for n, t in enumerate(pages, 1)]  # never a Table of Contents page (guardrail 13)
        full = _FullText(body)
        idx = WordIndex(body, exclusion_spans)
        surg = d["cat"].startswith("health.surgeries")
        deducts = d.get("deducts", True)
        own_segs = {k: _own_segments(d, k) for k in ("good", "bad")}
        pts = lambda e, q: ((e.get("qs") or {}).get(q) or {}).get("pts") or []  # noqa: E731
        res: dict[str, dict] = {k: {} for k in ("ft", "fm", "fo", "fp", "fn", "fc")}
        own_tagged = _own_tagged(d)
        for group, kind in ((_GOOD_LIST_QS, "good"), (_BAD_LIST_QS, "bad")):
            own = {p for q in group for p in pts(d, q)}
            seen: set[str] = set()
            for q in group:
                # every appendix: a view of one company alone pairs documents of other categories too (QA check 3, 2026-12-27:
                # Menorah 762 had no status for Migdal 2150's "הסכום מנוכה מסכום הביטוח לסרטן" and fell back to the word bag)
                for j in [*sorted(near[i]), *(j for j in range(len(docs)) if j != i and j not in near[i])]:
                    for p in pts(docs[j], q):
                        if p in own or p in seen:
                            continue
                        seen.add(p)
                        if kind == "good" and not deducts and claims_deduction(p):
                            # a deduction this PDF never states: neutral "לא מפורט בנספח", never the old word-bag "נזכר" (#3 Migdal 2150)
                            res["fp"].setdefault(q, {})[p] = 1
                            continue
                        if _NONE_PT.search(p):
                            continue
                        st, pg = line_status(p, kind, q, idx, full, own_segs[kind], surg)
                        res[st].setdefault(q, {})[p] = pg
                        if st != "ft":
                            # the line's topic in the appendix's own profile or PDF (client, 2026-12-29, A1): its own point or clause,
                            # never "לא מפורט בנספח" / "✗ אין" / "חסר במסמך" (d15 §3 consultations, d15 §8.2.5 fertility, d32 §2.2.3)
                            hit = topic_clause(p, kind, d, body, own_tagged)
                            if hit:
                                res["fc"].setdefault(q, {})[p] = list(hit)
        for k, v in res.items():
            if v:
                d[k] = {q: dict(sorted(m.items())) for q, m in v.items()}
        d["tc"] = topic_table(d, body)
    _index_lines(data)


def _index_lines(data: dict) -> None:
    """Each line once (data.lines); d.ft / d.fm are {q: {line index: page}}, d.fo / d.fp / d.fn {q: [line index]} (their page is 1).
    Every appendix is looked up against every other's lines - written out in full the page grew from 8 to 15 MB."""
    table: dict[str, int] = {}
    for d in data["docs"]:
        if "tc" in d:  # {topic: [own, cover page, clause, exclusion page, clause]} -> the strings as indices (-1: none)
            ix = lambda t: table.setdefault(t, len(table)) if t else -1  # noqa: E731
            d["tc"] = {t: [ix(v[0]), v[1], ix(v[2]), v[3], ix(v[4])] for t, v in d["tc"].items()}
        if "fc" in d:  # {q: {line: [page, clause, src]}} -> {q: {line index: [page, clause index, src]}}
            d["fc"] = {q: {str(table.setdefault(p, len(table))): [v[0], table.setdefault(v[1], len(table)), v[2]]
                           for p, v in sorted(m.items())} for q, m in d["fc"].items()}
        for k in ("ft", "fm", "fo", "fp", "fn"):
            if k not in d:
                continue
            out = {}
            for q, m in d[k].items():
                ids = {table.setdefault(p, len(table)): pg for p, pg in m.items()}
                out[q] = {str(n): pg for n, pg in sorted(ids.items())} if k in ("ft", "fm") else sorted(ids)
            d[k] = out
    data["lines"] = list(table)
    from core.matching.topics import FAMILIES, SOFT_TOPICS, topics_js  # noqa: PLC0415
    data["topics"] = topics_js()
    data["softTopics"] = sorted(SOFT_TOPICS)
    data["topicFamilies"] = [sorted(f) for f in FAMILIES]


# ---------- global guardrails over the page's texts (client, 2026-12-25: #7 Clal 2670, #40 Phoenix 9629) ----------
# The same rules as validate_answers (core/questions/validation.apply_global_guardrails), applied to the texts already in the
# DB - answers, their short forms and both sides of every pair - against each appendix's own PDF:
#   d.gt: the appendix sends its exclusions to the general terms, which are not in the PDF - its general exclusions are
#         "כפוף לתנאים הכלליים (לא מפורט בנספח)", never "אין חריג" (the page shows that wording, neutral, never green);
#   d.deducts false: the PDF states no deduction of a benefit - "מנוכה מהפיצוי המלא" is dropped wherever it is said of it;
#   exclusion lists lose termination events (non-payment, cancellation, loan payoff); "הפוליסה מתחדשת" goes when the only
#   renewal is reinstating a cancelled policy.
_GT_TOPIC = re.compile(r"חריג|סייג|החרג|התאבד|סמים|אלכוהול|קרינ|מלחמ|איבה|מלידה|תורשת|מצב (?:רפואי )?קודם")
_GT_NONE = re.compile(r"^(?:[^:]{0,60}:\s*)?(?:אין|לא|ללא|הנספח(?: עצמו)? אינו|לא פורט|לא קיימ|אין פירוט)"
                      r"|לא פורטו חריגים|אין חריג|אינו כולל חריג|לא קיים חריג|אין פירוט")
# d.gtr (client, 2026-12-25, #4 Ayalon 1346 p.1 "ובתנאים הכלליים (נספח 512)"): own exclusions, and general terms it lacks - only
# an exclusion of the general kind is unknown there ("אין חריג מלחמה / מהומות / מלידה" -> the note).
_GTR_TOPIC = re.compile(r"התאבד|סמים|אלכוהול|שכרות|קרינ|גרעינ|מלחמ|איבה|טרור|מהומ|פרעות|אלימ|פלילי|מלידה|תורשת|מצב (?:רפואי )?קודם")
_RENEW_PT = re.compile(r"^(?:ה)?(?:פוליסה|ביטוח|כיסוי)\s+מתחדש")
_CONGENITAL_PT = re.compile(r"מלידה|מולד|תורשת")
_PREEXIST_PT = re.compile(r"מצב (?:ה)?רפואי (?:ה)?קודם|מצב קודם")
_GTR_NONE_PT = re.compile(r"^(?:אין|לא|ללא)\s")
# A pair side of a d.gtr appendix that says the exclusion is absent - only a "none" about the exclusion itself, with no "יש / קיים"
# part ("קיים חריג למצב רפואי קודם: לא מכוסה ..." and "ללא הגבלת זמן מפורשת" keep their wording).
_GTR_NONE = re.compile(r"^(?:[^:]{0,60}:\s*)?(?:(?:אין|לא|ללא)\s+(?:ה)?(?:חריג|סייג|החרג|אזכור|מידע|פירוט)|לא\s+(?:מוזכר|נמצא|צוינ|צוין|פורט|מופיע|קיים\s+חריג))"
                       r"|לא פורטו חריגים")
_GTR_POSITIVE = re.compile(r"(?:^|[.;:]\s*)(?:יש|קיים|קיימת|קיימים)\s")


def _pdf_text(path: Path) -> str:
    """The PDF's text as the pipeline reads it (OCR for a scanned page): a scanned appendix (Phoenix 1541) had no text here."""
    from core.pdf_processing.page_text_cache import page_texts  # noqa: PLC0415
    return "\n".join(page_texts(path))


# A pair's exclusions list naming termination events (#40: "אי תשלום פרמיה, הסתרה במרמה, ביטול הפוליסה, פירעון ההלוואה").
_EXCL_TOPIC = re.compile(r"חריג|סייג|החרג")
_TERMINATION_SEG = re.compile(
    r"(?:ו)?(?:אי[- ]תשלום(?:\s+(?:ה)?פרמי\S*)?(?:\s+במועד)?|ביטול(?:\s+(?:ה)?(?:פוליסה|ביטוח))?"
    r"|(?:פירעון|פרעון)(?:\s+(?:ה)?הלוואה(?:\s+(?:ה)?מבוטחת)?)?)")


_PREEXIST_TOPIC = re.compile(r"מצב\s+(?:ה)?(?:רפואי\s+)?(?:ה)?(?:קודם|קיים)|preexist|congenital")


_DED_TOPIC = re.compile(r"השתתפות")
_DED_REFUND_TOPIC = re.compile(r"החזר|שב.ן|ויתור")


_DED_NONE = re.compile(r"^\s*(?:✓\s*)?(?:אין|ללא|לא\s+קיימת|לא\s+קיים)(?!\S)")


def _sched_doc(d: dict) -> bool:
    """The appendix's own deductible answer sends the amount to the policy schedule (#11 Direct 92/01 d15)."""
    a = ((d.get("qa") or {}).get("base.deductible_exists") or [None, ""])[1] or ""
    return bool(d.get("dedSched")) or a.startswith(SCHEDULE_DEDUCTIBLE) or deductible_in_schedule(a)


def _guard_side(text, sh, topic: str, d: dict):
    """One side of a pair (a judge's text and its short form) under the guardrails; (text, sh) unchanged when nothing applies."""
    text, sh = _guard_side0(text, sh, topic, d)
    surv = d.get("_surv")
    if surv and text and text != "=":  # a survival figure labeled "אכשרה" / "המתנה" (#6 Clal 2909)
        text = fix_survival_label(text, surv)
        if sh:
            sh1 = {**sh, "pts": [fix_survival_label(x, surv) for x in sh.get("pts") or []]} if sh.get("pts") else dict(sh)
            if sh.get("nums"):
                sh1["nums"] = fix_survival_nums(sh["nums"], surv)
            sh = sh1 if sh1 != sh else sh
    return text, sh


def _guard_side0(text, sh, topic: str, d: dict):
    if not text or text == "=":
        return text, sh
    # a deductible sent to the policy schedule is unknown (client, 2026-12-28, #11 Direct 92/01): never "קיימת", no "has"
    if _DED_TOPIC.search(topic or "") and not _DED_REFUND_TOPIC.search(topic or "") and deductible_in_schedule(text):
        return fix_schedule_deductible(text), {"pts": [SCHEDULE_DEDUCTIBLE]}
    # ...also a bare "קיימת השתתפות עצמית" (a summary point) of an appendix whose own deductible answer defers to the schedule
    if (_DED_TOPIC.search(topic or "") and not _DED_REFUND_TOPIC.search(topic or "") and _sched_doc(d)
            and not re.search(r"\d", text) and not _DED_NONE.search(text)):
        return SCHEDULE_DEDUCTIBLE + ".", {"pts": [SCHEDULE_DEDUCTIBLE]}
    new = fix_bcc_spread(text, d.get("_text") or "") if d.get("_text") is not None else text
    if d.get("_text") is not None:  # 5c: no inferred "ללא הגבלת זמן" for a pre-existing condition (#34 Migdal 2146)
        new = fix_unlimited_preexisting(new, d["_text"], about_preexisting=bool(_PREEXIST_TOPIC.search(topic or "")))
    if d.get("gt") and _GT_TOPIC.search(topic or "") and _GT_NONE.search(text) and GENERAL_TERMS_NOTE not in text:
        return GENERAL_TERMS_NOTE, None
    if (d.get("gtr") and _GTR_TOPIC.search(topic or "") and _GTR_NONE.search(text) and not _GTR_POSITIVE.search(text)
            and GENERAL_TERMS_NOTE not in text):
        return GENERAL_TERMS_NOTE, None
    if d.get("gtr") and _GTR_TOPIC.search(topic or "") and d.get("_text") is not None:
        # QA check 1 (2026-12-27, #39 Clal 4152 / Migdal 2350): "קיים חריג מצב קודם; לא נמצא חריג מלידה" kept its "אין חריג למחלה
        # מלידה" points - the none part of a mixed side is inferred from silence too.
        g = apply_global_guardrails("base.congenital_preexisting_exclusions", new, d["_text"])
        if g != new:
            new, bad = g, inferred_denial(d["_text"])
            if sh:
                # its points under 5c too (QA check 12, 2026-12-28: "בהרחבת נכות ... חריג מצב רפואי קודם ללא הגבלת זמן", AIG mortgage MAX)
                pts = [fix_unlimited_preexisting(x, d["_text"], about_preexisting=bool(_PREEXIST_TOPIC.search(topic or "")))
                       for x in sh.get("pts") or [] if not bad(x)]
                note = f"חריג מחלה מלידה / תורשתית: {GENERAL_TERMS_NOTE}"
                sh = {**sh, "pts": pts + ([note] if note not in pts else [])}
            return new, sh
    if not d.get("deducts", True) and claims_deduction(new):
        new = drop_segments(new, claims_deduction) or "הנספח אינו קובע ניכוי מתשלום אחר"
    excl = bool(_EXCL_TOPIC.search(topic or ""))
    if excl and any(_TERMINATION_SEG.fullmatch(seg.strip(" ,;.")) for seg in _SEGMENT.findall(new)):
        new = drop_segments(new, lambda seg: bool(_TERMINATION_SEG.fullmatch(seg.strip(" ,;.")))) or text
    if sh and d.get("_text") is not None:
        pts0 = sh.get("pts") or []
        pts1 = [fix_unlimited_preexisting(x, d["_text"], about_preexisting=bool(_PREEXIST_TOPIC.search(topic or ""))) for x in pts0]
        if pts1 != pts0:
            sh = {**sh, "pts": pts1}
            if new == text:
                return text, sh
    if new == text:
        return text, sh
    if sh:
        sh = {**sh, "pts": [x for x in sh.get("pts") or [] if not claims_deduction(x)
                            and not (excl and _TERMINATION_SEG.fullmatch(x.strip(" ,;.")))]}
        if not sh["pts"] and not sh.get("nums"):
            sh = None
    return new, sh


# ---------- a deductible sent to the schedule in a pair summary (client, 2026-12-28, #11 Direct 92/01 vs Clal 4055 / Hachshara 536) ----------
# The judge's summary of a pair one of whose appendices sends its deductible to the policy schedule (d.dedSched) must not say that
# appendix "has" one ("בביטוח ישיר קיימת השתתפות עצמית", "ובביטוח ישיר יש", "דורש השתתפות עצמית", "בשני הנספחים קיימת"). A claim
# belongs to the company named nearest before it (else after it); the other company's own deductible stays.
SCHED_SUMMARY = "ההשתתפות העצמית כמפורט בדף פרטי הביטוח (הסכום לא מפורט בנספח)"
DED_CLAIM = re.compile(r"(?:קיימת|קיים|ישנה|יש|דורש(?:ת)?|נדרשת)\s+(?:גם\s+)?(?:ה)?השתתפות\s+(?:ה)?עצמית(?:\s*\((?:כמפורט|לפי)[^)]*\))?")
_BOTH = re.compile(r"(?<![א-ת])(?:ב|ו|וב)?שני(?:הם|\s+הנספחים|\s+המסמכים)(?![א-ת])")


def co_name(d: dict) -> re.Pattern:
    """The company as a summary names it: "ביטוח ישיר" / "בישיר" / "ישיר:", "הפניקס" / "בפניקס", "ב-AIG"."""
    w = (d.get("co") or "").split()[-1]
    w = w[1:] if w.startswith("ה") and len(w) > 3 else w
    return re.compile(r"(?<![א-תA-Za-z])(?:[ובלמשהכ]{0,3}-?)(?:ה)?" + re.escape(w) + r"(?![א-תA-Za-z])")


def _claim_owner(t: str, at: int, names: dict) -> str | None:
    """Who a claim at offset `at` of sentence `t` is about: the nearest company name (or "both") before it, else the first after."""
    marks = sorted([(m.start(), k) for k, rx in names.items() for m in rx.finditer(t)])
    before = [k for pos, k in marks if pos < at]
    after = [k for pos, k in marks if pos > at]
    return before[-1] if before else (after[0] if after else None)


def sched_summary_fix(t: str, S: dict, O: dict, point: bool = False) -> str:
    """The pair summary text (o.r) or one of its short points (point=True) with no deductible claimed for S (a schedule appendix)."""
    if not t or "השתתפות" not in t:
        return t
    names = {"S": co_name(S), "O": co_name(O), "both": _BOTH}
    out = []
    for sent in re.split(r"(?<=[.;\n])", t):
        ms = [m for m in DED_CLAIM.finditer(sent) if "החזר" not in sent[max(0, m.start() - 12):m.start()]]
        owners = [_claim_owner(sent, m.start(), names) for m in ms]
        if point and not ms and "השתתפות" in sent and not re.search(r"אין|ללא|החזר|שב.ן|פטור|הבדל|דף פרטי", sent) \
                and _claim_owner(sent, sent.find("השתתפות"), names) in ("S", "both"):
            ms, owners = [None], [_claim_owner(sent, sent.find("השתתפות"), names)]
        if "both" in owners:  # "בשני הנספחים קיימת השתתפות עצמית, אך גובהה שונה" - only O's is known
            lead = re.match(r"\s*", sent).group(0)
            end = sent[len(sent.rstrip(".;\n ")):]
            out.append(f"{lead}ב{O['co']} קיימת השתתפות עצמית; ב{S['co']} {SCHED_SUMMARY}{end or '.'}" if not point
                       else f"{O['co']}: השתתפות עצמית; {S['co']}: כמפורט בדף פרטי הביטוח")
            continue
        if point and "S" in owners:
            out.append(f"{S['co']}: ההשתתפות העצמית כמפורט בדף פרטי הביטוח")
            continue
        for m, who in sorted(zip(ms, owners), key=lambda x: -x[0].start()):
            if who == "S":
                sent = sent[:m.start()] + SCHED_SUMMARY + sent[m.end():]
        # "ב-AIG אין השתתפות עצמית ובביטוח ישיר יש," - the claim word right after S's name, its object elided
        sent = re.sub(r"(" + names["S"].pattern + r")\s+(?:יש|קיימת)(?=\s*[,;.]|\s*$)",
                      lambda m: m.group(1) + " " + SCHED_SUMMARY, sent)
        out.append(sent)
    return "".join(out)


# ---------- completeness guardrails (client, 2026-12-27, #29 / #28 / #33 / #34) ----------
# A deductible only on an ancillary / optional service (second or pathology opinion, psychological support, screening, medical
# research and case management, consultation) is no deductible of the benefit itself: d.dedAnc, and the page shows no green on
# either side of its deductible row (Menorah 903 "בכיסויים הנוספים בלבד", Menorah 762 "רק בחוות דעת שניה פתולוגית", Migdal 2150
# "400 ₪ לביצוע בדיקות סקר").
_ANCILLARY_DED = re.compile(r"חוות\s+(?:ה)?דעת|פתולוג|בדיק(?:ות|ה)\s+(?:ה)?סקר|סקר|ליווי|ניהול\s+(?:ה)?מקרה|התייעצ|פסיכולוג|חקר\s+(?:ה)?רפואי"
                           r"|טיפול(?:ים)?\s+פסיכו|רפואה\s+משלימה|ייעוץ|אבחון\s+מהיר|כיסויים\s+(?:ה)?נוספים|שירות(?:י)?\s+(?:ה)?(?:חקר|ליווי)"
                           # one specific service (client, 2026-12-28, #46 AIG Medicare / #39: 300 ₪ per prescription of drugs outside the basket)
                           r"|תרופ(?:ות|ה)\s+(?:ש)?(?:אינ(?:ן|ה)|לא|מחוץ)\s*(?:כלול\S*\s+)?(?:ב|ל)?(?:ה)?סל|למרשם")
_ANCILLARY_ONLY = re.compile(r"(?:ב|ל)?כיסויים\s+(?:ה)?נוספים\s+בלבד|רק\s+(?:ב|ל)(?:חוות|בדיק|שירות|טיפול|ליווי|התייעצ|ייעוץ|כיסויים\s+(?:ה)?נוספים)")
_NO_DED = re.compile(r"^\s*(?:לא\s+קיימת|אין|ללא)\s+השתתפות")


def ancillary_only_deductible(d: dict) -> bool:
    """The appendix's deductible (base.deductible_exists) sits only on ancillary services - never on the core benefit."""
    a = d["qa"].get("base.deductible_exists")
    if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1] or _NO_DED.search(a[1]) or d["cat"].startswith("health.surgeries"):
        return False
    if _ANCILLARY_ONLY.search(a[1]):
        return True
    # a date is no segment: "400 ₪ לביצוע בדיקות סקר (לפי המדד הידוע ב-15.12.2018)" (#33 Migdal 2150 §5 p.4)
    segs = [x for x in re.split(r"[;\n]\s*|(?<!\d)\.(?!\d)\s*|,\s*(?=\D)", a[1]) if re.search(r"\d", x)]
    # "למעט תרופות שעלותן ... 5,000 ₪ שבהן אין השתתפות" / "אין השתתפות ... לניתוחים" carry no deductible of their own
    segs = [x for x in segs if not re.match(r"\s*(?:למעט|אין|ללא|לא\s)", x)]
    return bool(segs) and all(_ANCILLARY_DED.search(x) for x in segs)


# Exclusion families an appendix prints in its own exclusions that its extracted list must name (#34 Migdal 2146 §5.9 p.14 suicide was
# in the quote, not in the answer). Major causes only - a flight inside an extreme-sports list is that list's item.
EXCL_FAMILIES = {
    "suicide": r"התאבד|(?:פגיעה|חבלה|פציעה)\s+עצמית|איבוד\s+(?:ל)?דעת",
    "drugs": r"(?<![א-ת])[ובלה]?סמים|אלכוהול|שכרות|משקאות\s+משכרים",
    "nuclear": r"גרעיני|רדיואקטיב|קרינה\s+מיי?ננת|ביקוע|היתוך|לא\s+קונבנציונ",
    "war": r"מלחמה(?!תי)|מלחמתית|(?<![א-ת])[ובלה]?איבה(?![א-ת])|טרור",
    "crime": r"פלילי|עבירה|מעשה\s+פשע",
    "military": r"שירות\s+צבאי|אופי\s+צבאי|פעילות\s+צבאית",
}
EXCL_QUESTIONS = ("base.exclusions", "base.accident_war_military_exclusions", "base.limitations",
                  "base.congenital_preexisting_exclusions", "critical_illness.excluded_states")
_ITEM_NO = re.compile(r"(?<![\d.])(\d{1,2}(?:\s*\.\s*\d{1,2}){1,3})\s*\.?\s")


def exclusion_section_text(pages: list[str]) -> str:
    """The PDF's exclusion sections (exclusion_spans of each page), whitespace-flattened."""
    return " ".join(re.sub(r"\s+", " ", t[a:b]) for t in pages for a, b in exclusion_spans(t))


def missing_exclusions(d: dict, text: str, pages: list[str] | None = None) -> list[tuple[str, str, str]]:
    """(family, point, clause number) of each EXCL_FAMILIES cause the PDF's exclusions (or the answer's quote) print and none of the
    appendix's exclusion answers name. The point is the PDF's own clause, cut before "בין ש..." and at 80 characters."""
    a = d["qa"].get("base.exclusions")
    if not a or a[0] not in ("FOUND", "AMBIGUOUS") or not a[1]:
        return []
    quote = re.sub(r"\s+", " ", a[2] or "")
    excl = exclusion_section_text(pages if pages is not None else [text])
    own = " ".join([(d["qa"].get(q) or [0, ""])[1] or "" for q in EXCL_QUESTIONS]
                   + [p for q in EXCL_QUESTIONS for p in (((d.get("qs") or {}).get(q) or {}).get("pts") or [])])
    flat = re.sub(r"\s+", " ", text or "")
    out = []
    for k, rx in EXCL_FAMILIES.items():
        if re.search(rx, own) or not (re.search(rx, quote) or re.search(rx, excl)):
            continue
        m = re.search(rx, excl) or re.search(rx, flat)
        src = excl if re.search(rx, excl) else flat
        if not m:
            continue
        nos = [x for x in _ITEM_NO.finditer(src[:m.start()])]
        start = nos[-1].end() if nos and m.start() - nos[-1].end() < 120 else max(0, src.rfind(" ", 0, max(0, m.start() - 20)))
        nxt = _ITEM_NO.search(src, m.end())
        clause = src[start:nxt.start() if nxt and nxt.start() - m.end() < 200 else m.end() + 120]
        clause = re.split(r"\s+בין\s+(?:ש|אם)|[.;]", clause.strip(" .,;:"), maxsplit=1)[0].strip(" .,;:")
        clause = re.sub(r"\s*ו/או\s*", " או ", clause)
        if len(clause) > 80:
            clause = clause[:80].rsplit(" ", 1)[0]
        no = re.sub(r"\s+", "", nos[-1].group(1)) if nos and m.start() - nos[-1].end() < 120 else ""
        if clause and re.search(rx, clause):
            out.append((k, clause, no))
    return out


def _held(item: str, pts: list[str]) -> bool:
    """A list item is named by one of `pts`: every word of a two-word item, two in three of a longer one, in one point."""
    from core.matching.strict_words import compat, content_words, word_stems  # noqa: PLC0415
    ws = list(dict.fromkeys(content_words(re.sub(r"\([^)]*\)", " ", item)) or content_words(item)))
    if not ws:
        return True
    need = len(ws) if len(ws) <= 2 else -(-len(ws) * 2 // 3)
    iw = [s for w in content_words(item) for s in word_stems(w)]
    for p in pts:
        pw = [s for w in content_words(p) for s in word_stems(w)]
        pws = content_words(p)
        # a broader name already listed ("שיתוק" for "שיתוק פרפלגיה / קוודריפלגיה", Phoenix 5282)
        if pws and len(pws) < len(ws) and all(any(compat(q, s) for q in word_stems(w) for s in iw) for w in pws) \
                and re.match(r"\s*" + re.escape(p.strip().split()[0]), item):
            return True
        if sum(any(compat(q, s) for q in word_stems(w) for s in pw) for w in ws) >= need:
            return True
    return False


def complete_lists(d: dict, text: str | None) -> None:
    """d.dedAnc; an exclusion family the PDF prints added to base.exclusions; a disease of the full list added to the covered-events
    summary; a cover / benefit citation on a disclosure-summary page moved to the policy clause. Idempotent."""
    d.pop("dedAnc", None)
    if ancillary_only_deductible(d):
        d["dedAnc"] = True
    # a deductible sent to the policy schedule: unknown, no green "אין" opposite it (client, 2026-12-28, #11 Direct 92/01)
    d.pop("dedSched", None)
    if deductible_in_schedule((d["qa"].get("base.deductible_exists") or [None, ""])[1]):
        d["dedSched"] = True
    if text is None:
        return
    qs = d.setdefault("qs", {})
    # 1. exclusions the PDF prints that the answer drops
    add = missing_exclusions(d, text, d.get("_pages"))
    if add:
        a = d["qa"]["base.exclusions"]
        extra = ", ".join(f"{c}" + (f" (סעיף {no})" if no else "") for _, c, no in add)
        a[1] = re.sub(r"\.?\s*$", "", a[1]) + f", וכן {extra}."
        sh = qs.get("base.exclusions")
        if sh is not None:
            sh["pts"] = list(dict.fromkeys([*(sh.get("pts") or []), *(c for _, c, _ in add)]))
    # 2. covered events: every disease of the appendix's own full list (#34: עמילואידוזיס ראשונית, ניוון שרירים Limb Girdle / Becker
    #    Duchenne were in full_event_list only)
    full = (qs.get("critical_illness.full_event_list") or {}).get("pts") or []
    cov = qs.get("base.covered_events")
    ca = d["qa"].get("base.covered_events")
    if d["cat"].startswith("health.critical_illness") and cov and len(cov.get("pts") or []) >= 8 and len(full) >= 8 and ca and ca[1]:
        pts = list(cov["pts"])
        added = []
        for k, x in enumerate(full):
            if _held(x, pts):
                continue
            prev = next((j for y in reversed(full[:k]) for j, p in enumerate(pts) if _held(y, [p])), len(pts) - 1)
            pts.insert(prev + 1, x)
            added.append(x)
        if added:
            cov["pts"] = pts
            if not all(_held(x, [ca[1]]) for x in added):
                ca[1] = re.sub(r"\.?\s*$", "", ca[1]) + ", וכן " + ", ".join(x for x in added if not _held(x, [ca[1]])) + "."
    # 3. citations of the cover / benefit questions on a disclosure-summary page
    from core.questions.evidence_page import (TERM_QUESTIONS, _figures, clause_page, clause_quote, disclosure_pages, moved_page,  # noqa: PLC0415
                                              off_disclosure_page)
    pages = d.get("_pages")
    if pages:
        disc = disclosure_pages(pages)
        for q in _CLAUSE_CITED:
            a = d["qa"].get(q)
            if not a or a[0] not in ("FOUND", "AMBIGUOUS") or d.get("partial"):
                continue
            src = [d["qa"][x] for x in _CLAUSE_CITED[q] if (d["qa"].get(x) or ["NOT_FOUND"])[0] in ("FOUND", "AMBIGUOUS")]
            if a[3] in disc:
                pg = off_disclosure_page([b[3] for b in src], pages)
                if not pg:
                    continue
                a[3] = pg
                if len(a) > 4 and isinstance(a[4], list):
                    a[4] = [x for x in a[4] if x not in disc and x != pg]
            # The quote is the clause of the cited page, never the disclosure summary's wording (regression check 9 "cited page holds the
            # quote"): the quote of the clause answer that cites this page, when that one holds on it. Idempotent.
            was = moved_page(a[3], a[2], pages) if a[2] else None
            if was in disc:
                b = next((b for b in src if b[3] == a[3] and b[2] and not moved_page(b[3], b[2], pages)), None)
                if b:
                    a[2] = b[2]
        # the term questions (deductible, qualifying / waiting / survival period) cite their own clause, quote from it (client, 2026-12-28,
        # #33 Migdal 2150: deductible p.5 -> §5 p.4, qualifying period p.6 -> §6 p.4)
        for q in TERM_QUESTIONS:
            a = d["qa"].get(q)
            if not a or a[0] not in ("FOUND", "AMBIGUOUS") or a[3] not in disc or d.get("partial"):
                continue
            pg = clause_page(q, a[1], pages)
            quote = clause_quote(q, pages[pg - 1]) if pg else None
            if pg and quote:
                old = a[3]
                a[2], a[3] = quote, pg
                more = [x for x in (a[4] if len(a) > 4 and isinstance(a[4], list) else []) if x not in disc and x != pg]
                # the summary stays an extra page when only it prints the answer's figure (QA check 23, 2026-12-28: Hachshara 710 "9
                # חודשים" in the summary p.19, the clause p.20 sends the length to the details page)
                if (_figures(a[1]) - _figures(pages[pg - 1])) & _figures(pages[old - 1]):
                    more = sorted({*more, old})
                if len(a) > 4:
                    a[4] = more
                elif more:
                    a.append(more)


# The cover / benefit answer cites the policy clause the appendix's own clause answers cite (#34: "מה מכוסה" p.16 -> §2 "מקרה הביטוח"
# p.2; "סוג תגמול" p.16 -> §3 "הכיסוי הביטוחי ותשלום תגמולי הביטוח").
_CLAUSE_CITED = {"base.covered_scope": ("base.insured_event", "base.covered_events", "critical_illness.full_event_list"),
                 "base.benefit_type": ("base.benefit_calculation", "base.insurance_amount_details", "base.insured_event")}


def apply_text_guardrails(data: dict, paths: dict[str, Path]) -> dict:
    """Sets d.gt / d.deducts from each PDF and rewrites the page's texts by the global guardrails. Idempotent."""
    docs, n = data["docs"], {"answers": 0, "short": 0, "pairs": 0}
    texts = {}
    for d in docs:
        path = paths.get(d["id"])
        d.pop("gt", None)
        d.pop("gtr", None)
        d.pop("deducts", None)
        if not path or not path.exists():
            continue
        texts[d["id"]] = t = _pdf_text(path)
        d["_text"] = t
        from core.pdf_processing.page_text_cache import page_texts  # noqa: PLC0415
        d["_pages"] = page_texts(path)
        if defers_to_general_terms(t):
            d["gt"] = True
        elif subject_to_general_terms(t):
            d["gtr"] = True
        if not document_deducts(t):
            d["deducts"] = False
    for d in docs:
        t = texts.get(d["id"])
        if t is None:
            continue
        qs = d.get("qs") or {}
        # survival vs qualifying / waiting (client, 2026-12-28, #6 Clal 2909 "אכשרה: 14 ימים", #7 Clal 2670 "המתנה לאחר גילוי")
        d["_surv"] = surv = survival_only_days(d["qa"])
        for q, a in d["qa"].items():
            if a[0] in ("FOUND", "AMBIGUOUS") and a[1]:
                new = fix_survival_label(apply_global_guardrails(q, a[1], t), surv)
                if new != a[1]:
                    n["answers"] += 1
                    a[1] = new or None
                    if not new:
                        a[0] = "NOT_FOUND"
            if len(a) > 2 and a[2]:  # a quote the model re-worded ("BCC ו SCC אלא אם כן התפשטו", Harel 541) - not the PDF's
                a[2] = fix_bcc_spread(a[2], t)
            sh = qs.get(q)
            if not sh:
                continue
            pts = [fix_unlimited_preexisting(fix_bcc_spread(x, t), t, about_preexisting=q == "base.congenital_preexisting_exclusions")
                   for x in sh.get("pts") or []]
            pts = [fix_survival_label(x, surv) for x in pts]
            if sh.get("nums") and fix_survival_nums(sh["nums"], surv) != sh["nums"]:
                sh = {**sh, "nums": fix_survival_nums(sh["nums"], surv)}
                qs[q] = sh
                n["short"] += 1
            if q == "base.exclusions":
                pts = [x for x in pts if not TERMINATION_ITEM.match(x)]
            if not d.get("deducts", True):
                pts = [x for x in pts if not claims_deduction(x)]
            if q == "base.congenital_preexisting_exclusions" and d.get("gt") and GENERAL_TERMS_NOTE in (a[1] or ""):
                pts = [x for x in pts if not _CONGENITAL_PT.search(x)] + [f"חריג מחלה מלידה / תורשתית: {GENERAL_TERMS_NOTE}"]
                pts = list(dict.fromkeys(pts))
            elif q == "base.congenital_preexisting_exclusions" and d.get("gtr") and GENERAL_TERMS_NOTE in (a[1] or ""):
                # Only the inferred "none" points go (a positive "חריג ... ללא הגבלת זמן" stays); the note is the answer's own.
                m = re.search(r"חריג (?:מחלה מלידה / תורשתית|מצב רפואי קודם / מחלה מלידה): " + re.escape(GENERAL_TERMS_NOTE), a[1])
                note = m.group(0) if m else None
                pts = [x for x in pts if not (_GTR_NONE_PT.match(x) and (_CONGENITAL_PT.search(x) or _PREEXIST_PT.search(x)))
                       and GENERAL_TERMS_NOTE not in x] + ([note] if note else [])
                pts = list(dict.fromkeys(pts))
                if sh.get("has") is False:
                    sh = {k: v for k, v in sh.items() if k != "has"}
                    qs[q] = sh
            if q == "base.deductible_exists" and a[1] and a[1].strip().rstrip(".") == SCHEDULE_DEDUCTIBLE:
                pts = [SCHEDULE_DEDUCTIBLE]
                if "has" in sh or "nums" in sh:
                    sh = {k: v for k, v in sh.items() if k not in ("has", "nums")}
                    qs[q] = sh
                    n["short"] += 1
            if q == "base.policy_term_renewal" and a[1] and "חידוש רק לאחר ביטול" in a[1]:
                pts = [x for x in pts if not _RENEW_PT.match(x)]
                if not any("ביטול" in x for x in pts):
                    pts.append("חידוש רק לאחר ביטול (החזרה לתוקף), לא חידוש אוטומטי")
            if pts != list(sh.get("pts") or []):
                n["short"] += 1
                if pts or sh.get("nums") or sh.get("has") is not None:
                    qs[q] = {**sh, "pts": pts}
                else:
                    del qs[q]
            if not a[1]:
                qs.pop(q, None)
    for o in data["outcomes"]:
        A, B = docs[o["f"]], docs[o["t"]]
        changed = False
        for x in o.get("diffs") or []:
            for src, dst, d in (("document_a", "as", A), ("document_b", "bs", B)):
                new, sh = _guard_side(x.get(src), x.get(dst), x.get("topic"), d)
                if new != x.get(src) or sh != x.get(dst):
                    x[src] = new
                    changed = True
                    if sh:
                        x[dst] = sh
                    else:
                        x.pop(dst, None)
        for pt in o.get("sp") or []:
            a0 = pt.get("a")
            na, _ = _guard_side(a0, None, pt.get("t"), A)
            nb, _ = _guard_side(pt.get("b"), None, pt.get("t"), B)
            if na != a0 and pt.get("b") == "=":
                nb, _ = _guard_side(a0, None, pt.get("t"), B)  # "=" stood for the old wording: the parallel keeps it, under its own rules
            if (na, nb) != (a0, pt.get("b")):
                pt["a"], pt["b"] = na, nb
                changed = True
        # The pair summary and its points (o.r / o.rs: "חריג מצב רפואי קודם ללא הגבלת זמן מגדל") under 5c, each clause by the
        # company it names (both when it names neither).
        def side_fix(t: str, A=A, B=B) -> str:
            who = [x for x in (A, B) if x["co"] in t] or [A, B]
            if all(x.get("_text") is not None and preexisting_duration_unstated(x["_text"]) for x in who):
                return fix_unlimited_preexisting(t, who[0]["_text"])
            return t
        S, O = (A, B) if _sched_doc(A) else (B, A) if _sched_doc(B) else (None, None)
        if S is not None and not _sched_doc(O):
            if o.get("r") and sched_summary_fix(o["r"], S, O) != o["r"]:
                o["r"], changed = sched_summary_fix(o["r"], S, O), True
            if (o.get("rs") or {}).get("pts"):
                pts1 = list(dict.fromkeys(sched_summary_fix(x, S, O, point=True) for x in o["rs"]["pts"]))
                if pts1 != o["rs"]["pts"]:
                    o["rs"] = {**o["rs"], "pts": pts1}
                    changed = True
        if o.get("r"):
            r1 = "".join(side_fix(seg) for seg in re.split(r"(?<=[.;\n])", o["r"]))
            if r1 != o["r"]:
                o["r"], changed = r1, True
        if (o.get("rs") or {}).get("pts"):
            pts1 = [side_fix(x) for x in o["rs"]["pts"]]
            if pts1 != o["rs"]["pts"]:
                o["rs"] = {**o["rs"], "pts": pts1}
                changed = True
        n["pairs"] += changed
    n.update(apply_paircard_layer(data))
    for d in docs:
        complete_lists(d, d.get("_text"))
        d.pop("_text", None)
        d.pop("_pages", None)
        d.pop("_surv", None)
    return n


def apply_paircard_layer(data: dict) -> dict:
    """The pair-card layer by construction (client, 2026-12-29, gate scripts/qa_paircards.py): first-event waiting labels (A2),
    claims the PDF does not make (A5) and the pages that hold an answer's clause numbers and ₪ figures (A6), on the answers, their
    short forms, both sides of every pair, its points and its summary. Needs d._text / d._pages (apply_text_guardrails). Idempotent."""
    from core.matching import paircard_layer as L  # noqa: PLC0415
    from core.questions.evidence_page import disclosure_pages, toc_pages  # noqa: PLC0415
    docs = data["docs"]
    n = {"waiting": 0, "claims": 0, "cites": 0}
    info = {}
    for i, d in enumerate(docs):
        if d.get("_text") is None:
            continue
        info[i] = (L.first_waiting(d), L.second_days(d), L.unsupported(d["_text"]))
    def fix(t, i, point=False):
        if i not in info or not t:
            return t
        first, second, bad = info[i]
        t1 = L.fix_first_waiting_text(t, first, second)
        t1 = L.drop_unsupported(t1, bad, point=point)
        return t1
    for i, d in enumerate(docs):
        if i not in info:
            continue
        first, second, bad = info[i]
        pages = d.get("_pages") or []
        skip = toc_pages(pages) | disclosure_pages(pages)
        from core.matching.strict_words import WordIndex  # noqa: PLC0415
        idx = WordIndex(["" if k in toc_pages(pages) else t for k, t in enumerate(pages, 1)], exclusion_spans) if pages else None
        for q, a in d["qa"].items():
            if a[1]:
                new = fix(a[1], i)
                if new != a[1]:
                    n["waiting" if L.fix_first_waiting_text(a[1], first, second) != a[1] else "claims"] += 1
                    a[1] = new
                    if not new:
                        a[0] = "NOT_FOUND"
        for q, sh in list((d.get("qs") or {}).items()):
            nums = L.fix_first_waiting_nums(sh.get("nums"), first, second)
            pts = [y for x in sh.get("pts") or [] if (y := fix(x, i, point=True))]
            if nums != sh.get("nums") or pts != list(sh.get("pts") or []):
                n["waiting"] += 1
                d["qs"][q] = {**sh, **({"nums": nums} if nums else {}), "pts": pts}
                if not nums:
                    d["qs"][q].pop("nums", None)
        # the citations after the text and chip fixes: a chip relabeled "אכשרה מקרה שני" is looked up by its final label
        for q, a in d["qa"].items():
            if a[1] and len(a) > 3 and isinstance(a[3], int) and pages:
                extra = list(a[4]) if len(a) > 4 and a[4] else []
                sh = (d.get("qs") or {}).get(q) or {}
                money = " ".join(f"{n['v']:,.0f} ₪" for n in sh.get("nums") or [] if n.get("u") == "₪" and isinstance(n.get("v"), (int, float)))
                add = L.citation_pages(f"{a[1]} {money}", [a[3], *extra], pages, skip)
                if idx is not None:
                    # what the cell shows: its short points, its figure chips' labels, its answer sentences
                    chips = [f"{n['l']}: {n.get('v', '')} {n.get('u', '')}" for n in sh.get("nums") or [] if n.get("l")]
                    sents = [x for x in re.split(r"(?<=[.;])\s+|\n", a[1]) if len(x) > 8]
                    # each group the page may show alone (the list row's tail shows only the chips, a short view only the points)
                    # and its opening statement (a clamped cell shows it first: Clal 1394's term on p.2, its reinstatement on p.4)
                    # each figure chip on its own (Phoenix 5282 "אכשרה מקרה שני: 180 ימים" is on p.7, its other chips on p.5)
                    for pieces in (sh.get("pts") or [], chips, sents, sents[:1], *([c] for c in chips)):
                        add += [x for x in L.piece_pages(pieces, [a[3], *extra, *add], idx, len(pages), skip) if x not in add]
                if add:
                    while len(a) < 5:
                        a.append(None)
                    a[4] = sorted(set(extra + add))
                    n["cites"] += 1
    for o in data["outcomes"]:
        A, B = o["f"], o["t"]
        for x in o.get("diffs") or []:
            for side, sk, i in (("document_a", "as", A), ("document_b", "bs", B)):
                if i not in info:
                    continue
                first, second, _ = info[i]
                new = fix(x.get(side), i)
                if new != x.get(side):
                    x[side] = new
                    n["waiting"] += 1
                sh = x.get(sk)
                if sh:
                    nums = L.fix_first_waiting_nums(sh.get("nums"), first, second)
                    pts = [y for p in sh.get("pts") or [] if (y := fix(p, i, point=True))]
                    if nums != sh.get("nums") or pts != list(sh.get("pts") or []):
                        x[sk] = {**sh, **({"nums": nums} if nums else {}), "pts": pts}
        for p in o.get("sp") or []:
            for side, i in (("a", A), ("b", B)):
                if p.get(side) and p.get(side) != "=":
                    new = fix(p[side], i, point=True)
                    if new != p[side]:
                        p[side] = new or "—"
                        n["claims"] += 1
        # the summary: each claim by the company named nearest before it (both when it names neither)
        names = {"S": co_name(docs[A]), "O": co_name(docs[B]), "both": _BOTH}

        def sfix(t, point=False):
            out = []
            for seg in re.split(r"(?<=[.;\n])", t):
                for name, rx, _ in L.CLAIMS:
                    m = rx.search(seg)
                    if not m:
                        continue
                    own = _claim_owner(seg, m.start(), names)
                    who = [A] if own == "S" else [B] if own == "O" else [A, B]
                    if any(i in info and any(nm == name for nm, _ in info[i][2]) for i in who):
                        seg = L.drop_unsupported(seg, [(name, rx)], point=point) or ""
                out.append(seg)
            return re.sub(r"\s{2,}", " ", "".join(out)).strip()
        if o.get("r"):
            r1 = sfix(o["r"])
            if r1 != o["r"]:
                o["r"] = r1
                n["claims"] += 1
        if (o.get("rs") or {}).get("pts"):
            pts1 = [y for x in o["rs"]["pts"] if (y := sfix(x, point=True))]
            if pts1 != o["rs"]["pts"]:
                o["rs"] = {**o["rs"], "pts": pts1}
                n["claims"] += 1
    return n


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
            pdfs = {d["id"]: args.ft_only / Path(d["pdf"]).name for d in data["docs"]}
            print("global guardrails:", apply_text_guardrails(data, pdfs))
            attach_full_text_mentions(data, pdfs)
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
