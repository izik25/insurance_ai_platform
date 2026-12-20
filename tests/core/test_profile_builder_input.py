from __future__ import annotations

from core.canonical.profile_builder import build_profile_input
from core.database.models import Document, DocumentExtraction, DocumentQuestionAnswer


def _answer(qid: str, text: str, evidence: str, raw: dict) -> DocumentQuestionAnswer:
    return DocumentQuestionAnswer(
        document_id="d", question_bank_version="v1", question_id=qid, question_scope="base",
        status="FOUND", answer_text=text, evidence_text=evidence, raw_response=raw,
    )


def test_hand_fixed_answer_drops_its_stale_quote() -> None:
    # Menorah 319 (2026-12-20 audit): hand-fixed answer "30 חודשים" kept the
    # model's old quote "12 חודשים" - the profile model saw both.
    fixed = _answer("base.qualifying_period_details", "תקופת אכשרה של 30 חודשים", "12 חודשים מתחילת הביטוח",
                    {"manual_fix": "2026-12-20 page audit round 3"})
    plain = _answer("base.waiting_period_details", "אין תקופת המתנה", "לא תחול תקופת המתנה", {})
    text = build_profile_input(DocumentExtraction(document_id="d"), Document(id="d"), [fixed, plain], [])
    assert "30 חודשים" in text and "12 חודשים" not in text
    assert 'ציטוט: "לא תחול תקופת המתנה"' in text
