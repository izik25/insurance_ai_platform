"""Hard Constraints: categorical disqualifiers evaluated BEFORE any
quantitative scoring or LLM call, per category matching profile
(core/matching/profiles/). Pure functions, no DB, no network - a candidate
pair either survives (empty list returned) or is dropped from
consideration entirely, never scored.

`FingerprintFeatures` is the shared, DB-independent data shape hard
constraints and core/matching/quantitative_score.py both operate on - a
plain dataclass so both modules (and their tests) never need a live
database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.matching.profiles.schema import HardConstraintRule


@dataclass(frozen=True)
class FingerprintFeatures:
    document_id: str
    company_id: str
    category_id: str
    main_category: str | None
    coverage_family: str | None
    coverage_subtype: str | None
    benefit_model: str | None
    target_population: str | None
    alternative_categories: list[str] = field(default_factory=list)

    waiting_period_days: int | None = None
    qualifying_period_days: int | None = None
    survival_period_days: int | None = None
    min_entry_age: int | None = None
    max_entry_age: int | None = None
    benefit_type: str | None = None
    benefit_amount_min: float | None = None
    benefit_amount_max: float | None = None
    maximum_benefit: float | None = None
    deductible_amount: float | None = None
    # Surgeries/transplants: "SHABAN_SUPPLEMENT" (pays after the HMO's
    # supplementary plan) or "FIRST_SHEKEL"; None when not stated. See
    # detect_shaban_mode().
    shaban_mode: str | None = None

    # code_category -> set of canonical codes (document_canonical_codes)
    codes: dict[str, set[str]] = field(default_factory=dict)


_FIRST_SHEKEL = re.compile(r"שקל\s*ה?ראשון")
_SHABAN_SUPPLEMENT = re.compile(r"משלים\s*(?:ל)?שב[\"״']?ן|לאחר\s+מיצוי|מיצוי\s+(?:ה)?(?:זכאות|זכויות)")


def detect_shaban_mode(title: str | None, texts: list[str | None] = ()) -> str | None:
    """The uniform surgery policies come in a first-shekel and an HMO-
    supplement (משלים שב"ן) edition of the same text (Ayalon 1329 vs
    1330/1331): only this tells them apart. The title decides when it names
    one edition; the answer texts are a fallback (a supplement policy's
    continuation clause mentions "first shekel" too, so they never override
    the title)."""
    for source in [title, " ".join(t for t in texts if t)]:
        if not source:
            continue
        first, supplement = bool(_FIRST_SHEKEL.search(source)), bool(_SHABAN_SUPPLEMENT.search(source))
        if first != supplement:
            return "FIRST_SHEKEL" if first else "SHABAN_SUPPLEMENT"
    return None


# Claim forms, underwriting questionnaires, health declarations and similar
# paperwork the crawlers picked up next to the appendices. Classified into a
# coverage category with almost nothing FOUND, they scored 1.0 against any
# appendix (empty-vs-empty dimensions drop out of the average) - e.g. "שאלון
# 28 - ניתוחים" and "טופס הגשת תביעה- ניתוח" topped Ayalon 1329's candidates.
# "טופס גילוי נאות" (a disclosure summary) and "עם טופס 17" are real coverage.
_NON_COVERAGE_TITLE = re.compile(
    r"^\W*(?:שאלון|טופס\s+(?:הגשת|בקשה|תביעה|שינוי|הצטרפות|ביטול|הודעה|מינוי|הרשאה|ויתור|הצהרת|הוראת|קבלת|עדכון)"
    r"|בקשה\s+ל|ביטול\s+פוליסת|הצהרת\s+(?:בריאות|המבוטח)|דף\s+נלווה|עדכון\s+כיסוי|הודעה\s+על|כתב\s+ויתור|ייפוי\s+כוח)"
)


def is_non_coverage_title(title: str | None) -> bool:
    return bool(title and _NON_COVERAGE_TITLE.search(title))


# Pairs of benefit_model/target_population values that are flatly
# incompatible (not just "different") - a lump-sum critical-illness payout
# can never be the same product as an in-kind service certificate, no
# matter how similar everything else looks. Deliberately short: only
# combinations that are unambiguously wrong belong here, since a false
# positive here silently drops a real candidate before it's ever scored.
_INCOMPATIBLE_BENEFIT_MODELS = {
    frozenset({"LUMP_SUM", "IN_KIND_SERVICE"}),
    frozenset({"REIMBURSEMENT", "IN_KIND_SERVICE"}),
    frozenset({"MONTHLY_ANNUITY", "IN_KIND_SERVICE"}),
}
_INCOMPATIBLE_TARGET_POPULATIONS = {
    frozenset({"CHILDREN", "FOREIGN_WORKERS"}),
}


def _rule_main_category_mismatch(a: FingerprintFeatures, b: FingerprintFeatures) -> bool:
    return bool(a.main_category and b.main_category and a.main_category != b.main_category)


def _rule_coverage_family_mismatch(a: FingerprintFeatures, b: FingerprintFeatures) -> bool:
    if not a.coverage_family or not b.coverage_family or a.coverage_family == b.coverage_family:
        return False
    # Don't reject a pair the taxonomy itself declared as plausibly related -
    # core/taxonomy/data/taxonomy.v1.yaml's alternative_categories exists
    # exactly to avoid a borderline classification silently dropping a real
    # candidate (req: "אם הסיווג אינו חד-משמעי, אפשר לשמור גם
    # alternative_categories כדי לא לפספס התאמה").
    if a.category_id in b.alternative_categories or b.category_id in a.alternative_categories:
        return False
    return True


def _rule_benefit_model_incompatible(a: FingerprintFeatures, b: FingerprintFeatures) -> bool:
    if not a.benefit_model or not b.benefit_model or a.benefit_model == b.benefit_model:
        return False
    return frozenset({a.benefit_model, b.benefit_model}) in _INCOMPATIBLE_BENEFIT_MODELS


def _rule_target_population_incompatible(a: FingerprintFeatures, b: FingerprintFeatures) -> bool:
    if not a.target_population or not b.target_population or a.target_population == b.target_population:
        return False
    return frozenset({a.target_population, b.target_population}) in _INCOMPATIBLE_TARGET_POPULATIONS


_RULE_DISPATCH = {
    "main_category_mismatch": _rule_main_category_mismatch,
    "coverage_family_mismatch": _rule_coverage_family_mismatch,
    "benefit_model_incompatible": _rule_benefit_model_incompatible,
    "target_population_incompatible": _rule_target_population_incompatible,
}


def evaluate_hard_constraints(
    source: FingerprintFeatures, candidate: FingerprintFeatures, rules: list[HardConstraintRule]
) -> list[str]:
    """Returns the ids of every rule that fired - a non-empty list means the
    pair is disqualified and must never reach quantitative_score or an LLM
    call. An unknown `rule.rule` id is skipped (logged nowhere - profile
    YAML validation is a config-authoring concern, not a runtime one)."""
    failed: list[str] = []
    for rule in rules:
        check = _RULE_DISPATCH.get(rule.rule)
        if check is not None and check(source, candidate):
            failed.append(rule.id)
    return failed
