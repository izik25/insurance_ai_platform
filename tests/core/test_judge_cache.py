"""A pair whose judge request is unchanged must reuse the stored reply instead
of calling the model again. Runs against the real local PostgreSQL instance
(like test_answer_question_bank_protect.py) and cleans up its own row."""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import delete

from core.database.models import JudgeResponseCache
from core.database.session import init_db, session_scope
from core.matching.judge_cache import save_cached_responses
from core.matching.semantic_judge import (
    DocumentJudgeInfo,
    JudgeVerdict,
    judge_pairs_concurrent,
    judge_request_key,
)

_REPLY = json.dumps(
    {
        "core_insured_event": "same",
        "core_payment_mechanism": "same",
        "verdict": "same_coverage",
        "reasoning": "cache test",
        "material_differences": [],
    }
)


def test_request_key_changes_with_what_the_model_sees() -> None:
    a = DocumentJudgeInfo(company_id="harel", appendix_name="x")
    b = DocumentJudgeInfo(company_id="migdal", appendix_name="y")
    changed = DocumentJudgeInfo(company_id="migdal", appendix_name="y", exclusions=["new"])
    assert judge_request_key("m", a, b) == judge_request_key("m", a, b)
    assert judge_request_key("m", a, b) != judge_request_key("m", a, changed)
    assert judge_request_key("m", a, b) != judge_request_key("other", a, b)


def test_unchanged_pair_uses_stored_reply_without_calling_the_model() -> None:
    init_db()
    a = DocumentJudgeInfo(company_id="harel", appendix_name="cache-test-a")
    b = DocumentJudgeInfo(company_id="migdal", appendix_name="cache-test-b")
    key = judge_request_key("cache-test-model", a, b)
    save_cached_responses("cache-test-model", {key: _REPLY})
    results: dict[str, JudgeVerdict | None] = {}
    try:
        # An invalid api key: any real call would fail and yield None.
        aborted = asyncio.run(
            judge_pairs_concurrent(
                "cache-test-model", {"p": (a, b)}, 2, lambda pid, v: results.__setitem__(pid, v), "invalid"
            )
        )
    finally:
        with session_scope() as session:
            session.execute(delete(JudgeResponseCache).where(JudgeResponseCache.key == key))
    assert aborted is False
    assert results["p"] is not None and results["p"].verdict == "same_coverage"
