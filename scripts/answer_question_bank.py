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
       [--only-questions QID1,QID2]

--only-questions asks just those questions (e.g. ones newly added to the bank)
and replaces only their answers: every other answer and the document's
additional findings stay as they are. Use it with --force.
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
    has_omitted_answers,
    submit_question_batch,
    wait_for_batch,
)
from core.questions.evidence_page import checked_page  # noqa: E402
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
    chunk: list[tuple[str, str, str]],
    settings: Settings,
    ocr_engine: TesseractEngine,
    only_questions: set[str] | None = None,
) -> dict[str, tuple[str, list[QuestionDef]]]:
    documents: dict[str, tuple[str, list[QuestionDef]]] = {}
    for index, (document_id, file_path, category_id) in enumerate(chunk, start=1):
        logger.debug("Reading %d/%d: %s", index, len(chunk), document_id)
        absolute_path = settings.raw_documents_dir / file_path
        try:
            text, _method = get_document_text(absolute_path, ocr_engine)
            questions = get_questions_for_category(category_id)
            if only_questions is not None:
                questions = [q for q in questions if q.question_id in only_questions]
            if not questions:
                logger.info("No selected question applies to %s (%s); skipping", document_id, category_id)
            elif text.strip():
                documents[document_id] = (_category_header(category_id) + text, questions)
            else:
                logger.warning("No text extracted for %s; skipping", document_id)
        except (PdfProcessingError, OcrError) as exc:
            logger.warning("Failed to read %s: %s", document_id, exc)
        if index % 10 == 0:
            logger.info("Reading progress: %d/%d in this chunk", index, len(chunk))
    return documents


def _pdf_page_texts(session, document_id: str) -> list[str]:
    """The text layer of each PDF page ([] when the file cannot be read)."""
    import fitz  # noqa: PLC0415

    document = session.get(Document, document_id)
    if document is None:
        return []
    try:
        with fitz.open(get_settings().raw_documents_dir / document.file_path) as pdf:
            return [page.get_text() for page in pdf]
    except Exception:  # noqa: BLE001
        return []


def _save_result(
    document_id: str,
    result: QuestionAnswerBatch,
    questions: list[QuestionDef],
    validation_notes: dict[str, str] | None = None,
    only_questions: set[str] | None = None,
) -> None:
    scope_by_id = {}
    base_ids = {q.question_id for q in questions if q.question_id.startswith("base.")}
    for question in questions:
        scope_by_id[question.question_id] = "base" if question.question_id in base_ids else "category"

    with session_scope() as session:
        # A --force re-run replaces this document's earlier answers/findings;
        # appending would leave two answers per question for every reader.
        # Rows carrying a "manual_fix" note were corrected by hand against the
        # PDF (client review rounds); a re-run must not silently undo them.
        # They are kept, and the fresh model answer is stored beside them
        # only for inspection.
        protected = {
            row.question_id: row
            for row in session.query(DocumentQuestionAnswer).filter_by(document_id=document_id)
            if isinstance(row.raw_response, dict) and row.raw_response.get("manual_fix")
        }
        query = session.query(DocumentQuestionAnswer).filter_by(document_id=document_id)
        if protected:
            query = query.filter(DocumentQuestionAnswer.id.not_in([r.id for r in protected.values()]))
        if only_questions is not None:
            # A partial run (new questions only) replaces just those answers.
            query = query.filter(DocumentQuestionAnswer.question_id.in_(only_questions))
        query.delete(synchronize_session=False)
        if only_questions is None:
            session.query(DocumentAdditionalFinding).filter_by(document_id=document_id).delete()
        # Client QA 2026-12-22: a page past the end of the PDF is relocated from the quote or dropped.
        page_texts = _pdf_page_texts(session, document_id)
        for answer in result.answers:
            answer.evidence_page = checked_page(answer.evidence_page, answer.evidence_text, page_texts, answer.answer_text, answer.question_id)
            kept = protected.get(answer.question_id)
            if kept is not None:
                kept.raw_response = {
                    **kept.raw_response,
                    # answered_at lets scripts/eval_gold_set.py --since refuse an old shadow answer.
                    "latest_model_answer": {
                        "status": answer.status,
                        "answer_text": answer.answer_text,
                        "answered_at": datetime.now(UTC).isoformat(),
                    },
                }
                continue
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
        for finding in result.additional_findings if only_questions is None else []:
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


def _run_chunk(
    client: OpenAI,
    model: str,
    documents: dict[str, tuple[str, list[QuestionDef]]],
    only_questions: set[str] | None = None,
) -> tuple[int, int]:
    batch_id = submit_question_batch(client, model, documents)
    wait_for_batch(client, batch_id)
    expected = {doc_id: [q.question_id for q in questions] for doc_id, (_text, questions) in documents.items()}
    results = collect_question_results(client, batch_id, expected)

    # gpt-4.1 at temperature 0 now and then degenerates into a run of
    # "\u0000" until max_tokens (invalid JSON) - a different document each
    # run - or skips questions. One resubmission of just those documents
    # recovers them.
    retry = {
        doc_id: documents[doc_id]
        for doc_id in documents
        if results.get(doc_id) is None or has_omitted_answers(results[doc_id])
    }
    if retry:
        logger.info("Retrying %d document(s) whose answers failed: %s", len(retry), sorted(retry))
        retry_batch_id = submit_question_batch(client, model, retry)
        wait_for_batch(client, retry_batch_id)
        retried = collect_question_results(client, retry_batch_id, {d: expected[d] for d in retry})
        for doc_id, result in retried.items():
            if result is not None and (results.get(doc_id) is None or not has_omitted_answers(result)):
                results[doc_id] = result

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
        # _save_result replaces the document's earlier answers and findings
        # itself (idempotent re-run), keeping rows marked manual_fix. Deleting
        # them here first wiped every hand-verified correction on a --force
        # re-run (found 2026-12-10: 125 rows on the review-page documents).
        _save_result(document_id, result, questions, validation_notes, only_questions)
        saved += 1
    return saved, failed


def main() -> None:
    arg_parser = argparse.ArgumentParser(description=__doc__)
    arg_parser.add_argument("--limit", type=int, default=None)
    arg_parser.add_argument("--chunk-size", type=int, default=50)
    arg_parser.add_argument("--company", type=str, default=None, help="Comma-separated company_id list")
    arg_parser.add_argument("--category-prefix", type=str, default=None)
    arg_parser.add_argument(
        "--only-questions", type=str, default=None,
        help="Comma-separated question ids: ask only these and replace only their answers",
    )
    add_document_selection_args(arg_parser)
    args = arg_parser.parse_args()
    only_questions = {q.strip() for q in args.only_questions.split(",") if q.strip()} if args.only_questions else None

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
        documents = _read_texts(chunk, settings, ocr_engine, only_questions)

        if not documents:
            logger.warning("Chunk %d/%d: no extractable text; skipping.", chunk_index, len(chunks))
            continue

        logger.info("Chunk %d/%d: submitting batch for %d documents...", chunk_index, len(chunks), len(documents))
        saved, failed = _run_chunk(client, settings.extraction_model, documents, only_questions)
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
