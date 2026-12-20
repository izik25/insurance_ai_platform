"""A --force re-run of answer_question_bank must keep rows corrected by hand
(raw_response["manual_fix"]). Runs against the real local PostgreSQL
instance, same approach as test_extraction_matching_tables.py; the test
cleans up its own rows."""

from __future__ import annotations

import importlib.util
import uuid
from collections.abc import Generator
from pathlib import Path

import pytest

from core.database.models import (
    Company,
    Document,
    DocumentAdditionalFinding,
    DocumentPipelineStatus,
    DocumentQuestionAnswer,
)
from core.database.session import init_db, session_scope
from core.questions.schema import QuestionAnswerBatch

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "answer_question_bank.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("answer_question_bank_under_test", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Question:
    def __init__(self, question_id: str) -> None:
        self.question_id = question_id


@pytest.fixture
def document_id() -> Generator[str, None, None]:
    init_db()
    company_id = f"test_company_{uuid.uuid4().hex[:8]}"
    doc_id = str(uuid.uuid4())
    with session_scope() as session:
        session.add(Company(id=company_id, display_name="Test Co"))
        session.add(
            Document(
                id=doc_id,
                company_id=company_id,
                original_file_name=f"{doc_id}.pdf",
                file_path=f"health/{doc_id}.pdf",
                domain="health",
                extraction_method="text",
            )
        )
        session.flush()
        for question_id, text, raw in (
            ("base.cap_exists", "fixed by hand", {"manual_fix": "verified in PDF"}),
            ("base.exclusions", "old model answer", {}),
        ):
            session.add(
                DocumentQuestionAnswer(
                    document_id=doc_id,
                    question_bank_version="v1",
                    question_id=question_id,
                    question_scope="base",
                    status="FOUND",
                    answer_text=text,
                    raw_response=raw,
                )
            )
    yield doc_id
    with session_scope() as session:
        session.query(DocumentQuestionAnswer).filter_by(document_id=doc_id).delete()
        session.query(DocumentAdditionalFinding).filter_by(document_id=doc_id).delete()
        session.query(DocumentPipelineStatus).filter_by(document_id=doc_id).delete()
        session.query(Document).filter_by(id=doc_id).delete()
        session.query(Company).filter_by(id=company_id).delete()


def test_force_rerun_keeps_manual_fix_rows(document_id: str) -> None:
    module = _load_script()
    batch = QuestionAnswerBatch.model_validate(
        {
            "answers": [
                {"question_id": "base.cap_exists", "status": "FOUND", "answer_text": "new model cap"},
                {"question_id": "base.exclusions", "status": "FOUND", "answer_text": "new model exclusions"},
            ],
            "additional_findings": [],
        }
    )
    module._save_result(document_id, batch, [_Question("base.cap_exists"), _Question("base.exclusions")])

    with session_scope() as session:
        rows = {
            r.question_id: r
            for r in session.query(DocumentQuestionAnswer).filter_by(document_id=document_id)
        }
        assert len(rows) == 2
        assert rows["base.cap_exists"].answer_text == "fixed by hand"
        assert rows["base.cap_exists"].raw_response["manual_fix"] == "verified in PDF"
        assert rows["base.cap_exists"].raw_response["latest_model_answer"]["answer_text"] == "new model cap"
        assert rows["base.exclusions"].answer_text == "new model exclusions"


def test_run_chunk_keeps_manual_fix_rows(document_id: str, monkeypatch) -> None:
    # The real path: _run_chunk used to delete every row of the document
    # before _save_result ran, so the protection above never applied.
    module = _load_script()
    batch = QuestionAnswerBatch.model_validate(
        {
            "answers": [
                {"question_id": "base.cap_exists", "status": "FOUND", "answer_text": "new model cap"},
                {"question_id": "base.exceptions_to_exceptions", "status": "NOT_FOUND", "answer_text": None},
                {"question_id": "base.exclusions", "status": "FOUND", "answer_text": "new model exclusions"},
            ],
            "additional_findings": [],
        }
    )
    monkeypatch.setattr(module, "submit_question_batch", lambda *a, **k: "batch")
    monkeypatch.setattr(module, "wait_for_batch", lambda *a, **k: None)
    monkeypatch.setattr(module, "collect_question_results", lambda *a, **k: {document_id: batch})
    questions = [_Question(q) for q in ("base.cap_exists", "base.exceptions_to_exceptions", "base.exclusions")]
    saved, failed = module._run_chunk(None, "model", {document_id: ("text", questions)})
    assert (saved, failed) == (1, 0)

    with session_scope() as session:
        rows = {
            r.question_id: r
            for r in session.query(DocumentQuestionAnswer).filter_by(document_id=document_id)
        }
        assert rows["base.cap_exists"].answer_text == "fixed by hand"
        assert rows["base.exclusions"].answer_text == "new model exclusions"
        assert rows["base.exceptions_to_exceptions"].status == "NOT_FOUND"


def test_only_questions_replaces_just_those_answers(document_id: str) -> None:
    # --only-questions (new questions added to the bank, 2026-12-20) must not
    # delete the document's other answers or its additional findings.
    with session_scope() as session:
        session.add(DocumentAdditionalFinding(document_id=document_id, finding_text="kept finding"))
    module = _load_script()
    batch = QuestionAnswerBatch.model_validate(
        {
            "answers": [{"question_id": "base.events_limit", "status": "FOUND", "answer_text": "one event"}],
            "additional_findings": [{"finding_text": "should not be added", "related_field": None, "evidence_page": None}],
        }
    )
    module._save_result(document_id, batch, [_Question("base.events_limit")], None, {"base.events_limit"})
    module._save_result(document_id, batch, [_Question("base.events_limit")], None, {"base.events_limit"})

    with session_scope() as session:
        rows = {r.question_id: r for r in session.query(DocumentQuestionAnswer).filter_by(document_id=document_id)}
        assert set(rows) == {"base.cap_exists", "base.exclusions", "base.events_limit"}
        assert rows["base.exclusions"].answer_text == "old model answer"
        assert rows["base.events_limit"].answer_text == "one event"
        findings = [f.finding_text for f in session.query(DocumentAdditionalFinding).filter_by(document_id=document_id)]
        assert findings == ["kept finding"]
