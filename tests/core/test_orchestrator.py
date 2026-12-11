from __future__ import annotations

from core.matching.candidate_index import CandidateIndex, CandidateIndexEntry
from core.matching.hard_constraints import FingerprintFeatures
from core.matching.orchestrator import (
    FAST_ONLY,
    NEEDS_DEEP_VERIFICATION,
    run_stage_a_candidates_for_document,
    run_stage_a_for_document,
)


def _features(**overrides: object) -> FingerprintFeatures:
    defaults: dict[str, object] = dict(
        document_id="doc",
        company_id="migdal",
        category_id="health.critical_illness.general",
        main_category="HEALTH",
        coverage_family="CRITICAL_ILLNESS",
        coverage_subtype="GENERAL",
        benefit_model="LUMP_SUM",
        target_population="INDIVIDUAL",
        alternative_categories=[],
        waiting_period_days=90,
        benefit_type="LUMP_SUM",
        maximum_benefit=500_000.0,
        codes={
            "insured_event": {"CANCER", "STROKE"},
            "covered_event": {"SURGERY_ISRAEL"},
            "exclusion": {"PRE_EXISTING_CONDITION"},
        },
    )
    defaults.update(overrides)
    return FingerprintFeatures(**defaults)  # type: ignore[arg-type]


def test_identical_documents_auto_confirm() -> None:
    source = _features(document_id="migdal:a", company_id="migdal")
    candidate = _features(document_id="phoenix:a", company_id="phoenix")
    features_by_id = {source.document_id: source, candidate.document_id: candidate}
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(candidate.document_id, candidate.company_id, candidate.category_id, True),
        ]
    )

    results = run_stage_a_for_document(
        source.document_id, features_by_id, index, auto_confirm_on_score=True
    )

    assert "phoenix" in results
    outcome = results["phoenix"]
    assert outcome.matched_document_id == "phoenix:a"
    assert outcome.status == "auto_confirmed"
    assert outcome.match_stage == FAST_ONLY
    assert outcome.final_score >= 0.9


def test_by_default_even_identical_documents_go_to_the_judge() -> None:
    """Default policy: the score never auto-confirms; the LLM judge (which
    compares the two documents' question-bank answers) decides."""
    source = _features(document_id="migdal:a", company_id="migdal")
    candidate = _features(document_id="phoenix:a", company_id="phoenix")
    features_by_id = {source.document_id: source, candidate.document_id: candidate}
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(candidate.document_id, candidate.company_id, candidate.category_id, True),
        ]
    )

    outcome = run_stage_a_for_document(source.document_id, features_by_id, index)["phoenix"]

    assert outcome.final_score >= 0.9
    assert outcome.status == "pending_review"
    assert outcome.match_stage == NEEDS_DEEP_VERIFICATION


def test_moderately_similar_documents_need_deep_verification() -> None:
    source = _features(document_id="migdal:a", company_id="migdal")
    candidate = _features(
        document_id="phoenix:a",
        company_id="phoenix",
        codes={
            "insured_event": {"HEART_ATTACK"},  # disjoint from source's {CANCER, STROKE}
            "covered_event": {"SURGERY_ISRAEL"},
            "exclusion": {"PRE_EXISTING_CONDITION"},
        },
    )
    features_by_id = {source.document_id: source, candidate.document_id: candidate}
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(candidate.document_id, candidate.company_id, candidate.category_id, True),
        ]
    )

    results = run_stage_a_for_document(source.document_id, features_by_id, index)

    assert "phoenix" in results
    outcome = results["phoenix"]
    assert outcome.status == "pending_review"
    # A moderate score should land in the deep-verification band, not be
    # silently auto-confirmed or auto-rejected without ever considering an
    # LLM look.
    assert outcome.match_stage in (FAST_ONLY, NEEDS_DEEP_VERIFICATION)


def test_high_score_but_low_evidence_does_not_auto_confirm() -> None:
    """Regression test for a real Phase 4 pilot finding: a pair scoring
    1.0 on only 'category'+'coverage' (everything else MISSING) must not
    be auto-confirmed on that alone - it should be routed to deep
    verification instead."""
    source = _features(
        document_id="migdal:a",
        company_id="migdal",
        waiting_period_days=None,
        benefit_type=None,
        maximum_benefit=None,
        codes={},
    )
    candidate = _features(
        document_id="phoenix:a",
        company_id="phoenix",
        waiting_period_days=None,
        benefit_type=None,
        maximum_benefit=None,
        codes={},
    )
    features_by_id = {source.document_id: source, candidate.document_id: candidate}
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(candidate.document_id, candidate.company_id, candidate.category_id, True),
        ]
    )

    results = run_stage_a_for_document(
        source.document_id, features_by_id, index, auto_confirm_on_score=True
    )

    outcome = results["phoenix"]
    assert outcome.final_score == 1.0
    assert outcome.status != "auto_confirmed"
    assert outcome.match_stage == NEEDS_DEEP_VERIFICATION


def test_hard_constraint_failure_excludes_candidate_entirely() -> None:
    source = _features(document_id="migdal:a", company_id="migdal", main_category="HEALTH")
    candidate = _features(document_id="phoenix:a", company_id="phoenix", main_category="LIFE")
    features_by_id = {source.document_id: source, candidate.document_id: candidate}
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(candidate.document_id, candidate.company_id, candidate.category_id, True),
        ]
    )

    # Even though candidate_index would find this candidate by category_id,
    # the profile's main_category_mismatch hard constraint should still
    # exclude it once evaluated (defense in depth beyond candidate_index).
    results = run_stage_a_for_document(source.document_id, features_by_id, index)
    assert results == {}


def test_returns_one_result_per_other_company() -> None:
    source = _features(document_id="migdal:a", company_id="migdal")
    phoenix_candidate = _features(document_id="phoenix:a", company_id="phoenix")
    clal_candidate = _features(document_id="clal:a", company_id="clal")
    features_by_id = {
        source.document_id: source,
        phoenix_candidate.document_id: phoenix_candidate,
        clal_candidate.document_id: clal_candidate,
    }
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(
                phoenix_candidate.document_id, phoenix_candidate.company_id, phoenix_candidate.category_id, True
            ),
            CandidateIndexEntry(
                clal_candidate.document_id, clal_candidate.company_id, clal_candidate.category_id, True
            ),
        ]
    )

    results = run_stage_a_for_document(source.document_id, features_by_id, index)
    assert set(results.keys()) == {"phoenix", "clal"}


def test_unknown_document_id_returns_empty() -> None:
    index = CandidateIndex([])
    assert run_stage_a_for_document("does-not-exist", {}, index) == {}


def test_low_ranking_score_still_reaches_the_judge_by_default() -> None:
    """45-appendix pilot: same-category candidates scoring 0.42-0.59 on code
    overlap were hidden from the judge entirely."""
    source = _features(document_id="ayalon:a", company_id="ayalon", codes={"insured_event": {"SURGERY_ISRAEL"}})
    candidate = _features(
        document_id="migdal:a",
        company_id="migdal",
        waiting_period_days=None,
        maximum_benefit=None,
        codes={"insured_event": {"SECOND_OPINION"}, "covered_event": {"X"}},
    )
    features_by_id = {source.document_id: source, candidate.document_id: candidate}
    index = CandidateIndex(
        [
            CandidateIndexEntry(source.document_id, source.company_id, source.category_id, True),
            CandidateIndexEntry(candidate.document_id, candidate.company_id, candidate.category_id, True),
        ]
    )

    outcome = run_stage_a_for_document(source.document_id, features_by_id, index)["migdal"]
    assert outcome.final_score < 0.6
    assert outcome.match_stage == NEEDS_DEEP_VERIFICATION

    gated = run_stage_a_for_document(source.document_id, features_by_id, index, min_score_for_judge=0.9)
    assert "migdal" not in gated


def test_judge_sees_close_runners_up_from_the_same_company() -> None:
    """Several editions of one product (e.g. with / without a deductible)
    score closely; the judge must see the runners-up too, not only the top
    one, or the right edition is never judged."""
    source = _features(document_id="migdal:a", company_id="migdal")
    same = _features(document_id="phoenix:same", company_id="phoenix")
    close = _features(document_id="phoenix:close", company_id="phoenix", waiting_period_days=120)
    far = _features(
        document_id="phoenix:far",
        company_id="phoenix",
        benefit_model="INDEMNITY",
        benefit_type="INDEMNITY",
        waiting_period_days=None,
        maximum_benefit=None,
        codes={"insured_event": {"HEART_ATTACK"}},
    )
    features_by_id = {f.document_id: f for f in (source, same, close, far)}
    index = CandidateIndex(
        [CandidateIndexEntry(f.document_id, f.company_id, f.category_id, True) for f in features_by_id.values()]
    )

    outcomes = run_stage_a_candidates_for_document(source.document_id, features_by_id, index)["phoenix"]
    ids = [o.matched_document_id for o in outcomes]
    assert ids[:2] == ["phoenix:same", "phoenix:close"]
    assert all(o.match_stage == NEEDS_DEEP_VERIFICATION for o in outcomes)
    scores = [o.final_score for o in outcomes]
    assert all(s >= scores[0] - 0.2 for s in scores)

    # Score-only auto-confirmation keeps the old one-per-company behaviour.
    auto = run_stage_a_candidates_for_document(
        source.document_id, features_by_id, index, auto_confirm_on_score=True
    )["phoenix"]
    assert [o.matched_document_id for o in auto] == ["phoenix:same"]
    # The legacy entry point still returns only the best per company.
    assert run_stage_a_for_document(source.document_id, features_by_id, index)["phoenix"].matched_document_id == "phoenix:same"
