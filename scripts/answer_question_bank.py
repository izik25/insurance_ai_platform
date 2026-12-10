"""Phase 2: run the Question Bank (base + category-specific questions) over
every classified document.

For each `Document` that has a `DocumentClassification` but hasn't had its
question bank answered yet at the current question_bank_version (per
`document_pipeline_status`): reads the full document text (same
embedded-text/OCR-fallback path as scripts/extract_documents.py - question
answers need real page/evidence citations, unlike classification which
works off already-extracted fields), asks ONE Batch API call for the
document's entire applicable question set (base questions +
core/knowledge_base's category_questions for its category_id), and persists
FOUND/NOT_FOUND/NOT_APPLICABLE/AMBIGUOUS answers with evidence + additional
findings. Chunked + checkpointed like extract_documents.py.

Usage: python scripts/answer_question_bank.py [--limit N] [--chunk-size N]
       [--company migdal,phoenix] [--category-prefix health.critical_illness]
       [--document-ids ID1,ID2 | --document-ids-file ids.txt] [--force]
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import OpenAI  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from core.config.settings import Settings, get_settings  # noqa: E402
from core.database.models import (  # noqa: E402
    Document,
    DocumentAdditionalFinding,
    DocumentClassification,
    DocumentPipelineStatus,
    DocumentQuestionAnswer,
)
from core.database.session import init_db, session_scope  # noqa: E402
from core.exceptions import ConfigurationError, OcrError, PdfProcessingError  # noqa: E402
from core.extraction.text_extraction import get_document_text  # noqa: E402
from core.knowledge_base.registry import DEFAULT_VERSION as QUESTION_BANK_VERSION  # noqa: E402
from core.knowledge_base.registry import get_questions_for_category  # noqa: E402
from core.knowledge_base.schema import QuestionDef  # noqa: E402
from core.taxonomy.registry import get_category  # noqa: E402
from core.ocr.engine import TesseractEngine  # noqa: E402
from core.questions.llm_answer import (  # noqa: E402
    collect_question_results,
    submit_question_batch,
    wait_for_batch,
)
from core.questions.schema import QuestionAnswerBatch  # noqa: E402
from core.questions.validation import validate_answers  # noqa: E402
from core.utils.document_selection import (  # noqa: E402
    add_document_selection_args,
    read_document_ids,
)
from core.utils.logging import configure_logging, get_logger  # noqa: E402

logger = get_logger(__name__)


def _pending_documents(
    session: Session,
    companies: list[str] | None,
    category_prefix: str | None,
    document_ids: set[str] | None = None,
    force: bool = False,
) -> list[tuple[str, str, str]]:
    """Returns (document_id, file_path, category_id) for documents classified
    but not yet answered at the current question_bank_version."""
    already_current = set() if force else set(
        session.scalars(
            select(DocumentPipelineStatus.document_id).where(
                DocumentPipelineStatus.question_bank_version == QUESTION_BANK_VERSION
            )
        )
    )

    query = select(Document, DocumentClassification).join(
        DocumentClassification, DocumentClassification.document_id == Document.id
    )
    if companies:
        query = query.where(Document.company_id.in_(companies))
    if document_ids is not None:
        query = query.where(Document.id.in_(document_ids))

    pending = []
    for document, classification in session.execute(query):
        if document.id in already_current:
            continue
        if category_prefix and not classification.category_id.startswith(category_prefix):
            continue
        pending.append((document.id, document.file_path, classification.category_id))
    return pending


def _category_header(category_id: str) -> str:
    """One line naming the coverage the document was classified as, so a
    booklet of several coverages is answered for that one (AIG Medicare's
    transplant appendix mixed drugs and surgery amounts, review round 5)."""
    try:
        name = get_category(category_id).display_name_he
    except ConfigurationError:
        return ""
    return f"[סוג הכיסוי שהמסמך סווג אליו: {name}]\n\n"


def _read_texts(
    chunk: list[tuple[str, str, str]], settings: Settings, ocr_engine: TesseractEngine
) -> dict[str, tuple[str, list[QuestionDef]]]:
    documents: dict[str, tuple[str, list[QuestionDef]]] = {}
    for index, (document_id, file_path, category_id) in enumerate(chunk, start=1):
        logger.debug("Reading %d/%d: %s", index, len(chunk), document_id)
        absolute_path = settings.raw_documents_dir / file_path
        try:
            text, _method = get_document_text(absolute_path, ocr_engine)
            if text.strip():
                questions = get_questions_for_category(category_id)
                documents[document_id] = (_category_header(category_id) + text, questions)
            else:
                logger.warning("No text extracted for %s; skipping", document_id)
        except (PdfProcessingError, OcrError) as exc:
            logger.warning("Failed to read %s: %s", document_id, exc)
        if index % 10 == 0:
            logger.info("Reading progress: %d/%d in this chunk", index, len(chunk))
    return documents


def _save_result(
    document_id: str,
    result: QuestionAnswerBatch,
    questions: list[QuestionDef],
    validation_notes: dict[str, str] | None = None,
) -> None:
    scope_by_id = {}
    base_ids = {q.question_id for q in questions if q.question_id.startswith("base.")}
    for question in questions:
        scope_by_id[question.question_id] = "base" if question.question_id in base_ids else "category"

    with session_scope() as session:
        # A --force re-run replaces this document's earlier answers/findings;
        # appending would leave two answers per question for every reader.
        session.query(DocumentQuestionAnswer).filter_by(document_id=document_id).delete()
        session.query(DocumentAdditionalFinding).filter_by(document_id=document_id).delete()
        for answer in result.answers:
            row = DocumentQuestionAnswer(
                document_id=document_id,
                question_bank_version=QUESTION_BANK_VERSION,
                question_id=answer.question_id,
                question_scope=scope_by_id.get(answer.question_id, "category"),
                status=answer.status,
                answer_text=answer.answer_text,
                evidence_text=answer.evidence_text,
                evidence_page=answer.evidence_page,
                evidence_section=answer.evidence_section,
                raw_response={
                    **answer.model_dump(),
                    **(
                        {"validation": validation_notes[answer.question_id]}
                        if validation_notes and answer.question_id in validation_notes
                        else {}
                    ),
                },
            )
            session.add(row)
        for finding in result.additional_findings:
            session.add(
                DocumentAdditionalFinding(
                    document_id=document_id,
                    finding_text=finding.finding_text,
                    related_field=finding.related_field,
                    evidence_page=finding.evidence_page,
                )
            )
        status = session.get(DocumentPipelineStatus, document_id)
        if status is None:
            status = DocumentPipelineStatus(document_id=document_id)
        status.questions_answered_at = datetime.now(UTC)
        status.question_bank_version = QUESTION_BANK_VERSION
        session.merge(status)


def _run_chunk(client: OpenAI, model: str, documents: dict[str, tuple[str, list[QuestionDef]]]) -> tuple[int, int]:
    batch_id = submit_question_batch(client, model, documents)
    wait_for_batch(client, batch_id)
    expected = {doc_id: [q.question_id for q in questions] for doc_id, (_text, questions) in documents.items()}
    results = collect_question_results(client, batch_id, expected)

    saved = 0
    failed = 0
    for document_id, result in results.items():
        if result is None:
            failed += 1
            continue
        text, questions = documents[document_id]
        # Rule-based check against the text the model actually read: a FOUND
        # answer citing a number that isn't in the document, or a "quote"
        # that isn't in it, is downgraded to AMBIGUOUS (core/questions/validation.py).
        validation_notes = validate_answers(result, text)
        if validation_notes:
            logger.info("Document %s: %d answer(s) downgraded by text validation", document_id, len(validation_notes))
        # DocumentQuestionAnswer has a unique (document_id, question_bank_version,
        # question_id) index - delete any prior rows for this doc+version
        # first (idempotent re-run of a partially-saved chunk after a crash).
        with session_scope() as session:
            session.query(DocumentQuestionAnswer).filter_by(
                document_id=document_id, question_bank_version=QUESTION_BANK_VERSION
            ).delete()
            # Findings are written by this same step, so a re-run replaces
            # them too instead of appending a second copy.
            session.query(DocumentAdditionalFinding).filter_by(document_id=document_id).delete()
        _save_result(document_id, result, questions, validation_notes)
        saved += 1
    return saved, failed


def main() -> None:
    arg_parser = argparse.ArgumentParser(description=__doc__)
    arg_parser.add_argument("--limit", type=int, default=None)
    arg_parser.add_argument("--chunk-size", type=int, default=50)
    arg_parser.add_argument("--company", type=str, default=None, help="Comma-separated company_id list")
    arg_parser.add_argument("--category-prefix", type=str, default=None)
    add_document_selection_args(arg_parser)
    args = arg_parser.parse_args()

    settings = get_settings()
    configure_logging(settings)
    init_db()

    if not settings.openai_api_key:
        raise ConfigurationError("OPENAI_API_KEY is not set")

    companies = [c.strip() for c in args.company.split(",")] if args.company else None

    with session_scope() as session:
        pending = _pending_documents(
            session, companies, args.category_prefix, read_document_ids(args), args.force
        )

    if args.limit is not None:
        pending = pending[: args.limit]

    if not pending:
        logger.info("Nothing to answer - all matching documents already processed.")
        return

    chunk_size = args.chunk_size
    chunks = [pending[i : i + chunk_size] for i in range(0, len(pending), chunk_size)]
    logger.info(
        "%d documents pending question-bank answering, split into %d chunks of up to %d.",
        len(pending),
        len(chunks),
        chunk_size,
    )

    ocr_engine = TesseractEngine(
        settings.tessdata_dir, lang=settings.ocr_language, timeout_seconds=settings.ocr_timeout_seconds
    )
    client = OpenAI(api_key=settings.openai_api_key)

    total_saved = 0
    total_failed = 0
    for chunk_index, chunk in enumerate(chunks, start=1):
        logger.info("Chunk %d/%d: reading text for %d documents...", chunk_index, len(chunks), len(chunk))
        documents = _read_texts(chunk, settings, ocr_engine)

        if not documents:
            logger.warning("Chunk %d/%d: no extractable text; skipping.", chunk_index, len(chunks))
            continue

        logger.info("Chunk %d/%d: submitting batch for %d documents...", chunk_index, len(chunks), len(documents))
        saved, failed = _run_chunk(client, settings.extraction_model, documents)
        total_saved += saved
        total_failed += failed
        logger.info(
            "Chunk %d/%d done. saved=%d failed=%d (running total: saved=%d failed=%d)",
            chunk_index,
            len(chunks),
            saved,
            failed,
            total_saved,
            total_failed,
        )

    logger.info("All chunks done. total_saved=%d total_failed=%d", total_saved, total_failed)


if __name__ == "__main__":
    main()
