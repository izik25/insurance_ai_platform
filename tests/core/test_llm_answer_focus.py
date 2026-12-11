"""Focused requests: list questions the model drops inside the full batch
(extensions, exceptions to exclusions) get their own request per document,
merged back into one answer set."""

from __future__ import annotations

from core.knowledge_base.schema import QuestionDef
from core.questions.llm_answer import FOCUS_QUESTION_IDS, _split_requests, merge_focus_results
from core.questions.schema import AdditionalFindingItem, QuestionAnswerBatch, QuestionAnswerItem


def _q(question_id: str) -> QuestionDef:
    return QuestionDef(question_id=question_id, text_he="?", expected_type="text")


def _a(question_id: str, text: str) -> QuestionAnswerItem:
    return QuestionAnswerItem(question_id=question_id, status="FOUND", answer_text=text)


def test_split_gives_each_focus_question_its_own_request() -> None:
    questions = [_q("base.insured_event"), _q("base.extensions_exist"), _q("base.exceptions_to_exceptions")]
    requests = _split_requests("doc1", questions)
    assert [(cid, [q.question_id for q in qs]) for cid, qs in requests] == [
        ("doc1", ["base.insured_event"]),
        ("doc1::focus::base.extensions_exist", ["base.extensions_exist"]),
        ("doc1::focus::base.exceptions_to_exceptions", ["base.exceptions_to_exceptions"]),
    ]
    assert set(FOCUS_QUESTION_IDS) == {"base.extensions_exist", "base.exceptions_to_exceptions"}


def test_merge_takes_focus_answers_and_keeps_main_findings() -> None:
    main = QuestionAnswerBatch(
        answers=[_a("base.insured_event", "ניתוח"), _a("base.extensions_exist", "should be replaced")],
        additional_findings=[AdditionalFindingItem(finding_text="x")],
    )
    focus = QuestionAnswerBatch(
        answers=[_a("base.extensions_exist", "שיפוי השתתפות עצמית בשב\"ן")],
        additional_findings=[AdditionalFindingItem(finding_text="dropped")],
    )
    merged = merge_focus_results({"doc1": main, "doc1::focus::base.extensions_exist": focus})
    assert list(merged) == ["doc1"]
    by_id = {a.question_id: a.answer_text for a in merged["doc1"].answers}
    assert by_id == {"base.insured_event": "ניתוח", "base.extensions_exist": "שיפוי השתתפות עצמית בשב\"ן"}
    assert [f.finding_text for f in merged["doc1"].additional_findings] == ["x"]


def test_merge_fails_document_when_any_request_failed() -> None:
    main = QuestionAnswerBatch(answers=[_a("base.insured_event", "ניתוח")])
    assert merge_focus_results({"doc1": main, "doc1::focus::base.extensions_exist": None}) == {"doc1": None}
    focus = QuestionAnswerBatch(answers=[_a("base.extensions_exist", "y")])
    assert merge_focus_results({"doc1": None, "doc1::focus::base.extensions_exist": focus}) == {"doc1": None}
