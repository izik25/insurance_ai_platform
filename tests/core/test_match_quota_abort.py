"""An exhausted OpenAI balance mid-run must stop match_documents_v2 before it
writes anything: on 2026-12-11 the judge failed on its first request, every
pair was saved as an unjudged pending_review row and the scope's judged
matches had already been deleted."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from core.exceptions import QuotaExhaustedError
from core.matching.orchestrator import NEEDS_DEEP_VERIFICATION, MatchOutcome
from core.matching.semantic_judge import DocumentJudgeInfo

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "match_documents_v2.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("match_documents_v2_under_test", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _outcome(a: str, b: str) -> MatchOutcome:
    return MatchOutcome(
        document_id=a,
        matched_document_id=b,
        company_id=b.split(":")[0],
        final_score=0.9,
        score_breakdown={},
        critical_mismatches=[],
        missing_features=[],
        best_candidate_score=0.9,
        second_candidate_score=None,
        candidate_margin=None,
        match_stage=NEEDS_DEEP_VERIFICATION,
        status="pending_review",
        matching_profile_version="v1",
    )


def test_quota_exhausted_judge_raises_instead_of_saving_unjudged(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load_script()

    async def _drained(model, pairs, concurrency, on_result, api_key=None) -> bool:
        for pair_id in pairs:
            on_result(pair_id, None)
        return True

    monkeypatch.setattr(module, "judge_pairs_concurrent", _drained)
    info = {d: DocumentJudgeInfo(company_id=d.split(":")[0]) for d in ("harel:a", "migdal:b")}
    with pytest.raises(QuotaExhaustedError):
        module._run_deep_verification("m", "k", [_outcome("harel:a", "migdal:b")], info)
