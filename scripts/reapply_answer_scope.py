"""Re-applies the answer-scope backstops (core/questions/answer_scope.py) to
answers already stored, without calling the LLM.

New answers get these rules through validate_answers; this script brings
stored answers in line after a rule is added or changed. Rows marked
raw_response["manual_fix"] (hand-verified against the PDF) are never
touched. A JSON backup of every changed row is written before any change.

Usage:
    python scripts/reapply_answer_scope.py --ids-file ids.txt [--apply]
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm.attributes import flag_modified  # noqa: E402

from core.database.models import DocumentQuestionAnswer  # noqa: E402
from core.database.session import init_db, session_scope  # noqa: E402
from core.questions.answer_scope import apply_scope_backstops  # noqa: E402
from core.questions.schema import QuestionAnswerBatch, QuestionAnswerItem  # noqa: E402

_BACKUP_DIR = Path(__file__).resolve().parents[1] / "data" / "processed"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ids-file", type=Path, required=True)
    p.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    args = p.parse_args()
    ids = [line.strip() for line in args.ids_file.read_text(encoding="utf-8").splitlines() if line.strip()]

    init_db()
    backup: dict[str, dict] = {}
    changed = 0
    with session_scope() as session:
        for document_id in ids:
            rows = {
                r.question_id: r
                for r in session.scalars(
                    select(DocumentQuestionAnswer).where(DocumentQuestionAnswer.document_id == document_id)
                )
            }
            batch = QuestionAnswerBatch(answers=[
                QuestionAnswerItem(
                    question_id=r.question_id, status=r.status, answer_text=r.answer_text,
                    evidence_text=r.evidence_text, evidence_page=r.evidence_page,
                    evidence_section=r.evidence_section,
                )
                for r in rows.values()
            ])
            reasons = apply_scope_backstops(batch)
            for item in batch.answers:
                row = rows[item.question_id]
                if item.question_id not in reasons or (row.raw_response or {}).get("manual_fix"):
                    continue
                if (item.status, item.answer_text, item.evidence_text) == (row.status, row.answer_text, row.evidence_text):
                    continue
                changed += 1
                print(f"{document_id} | {item.question_id} | {reasons[item.question_id]}")
                print(f"   OLD {row.status}: {(row.answer_text or '')[:300]!r}")
                print(f"   NEW {item.status}: {(item.answer_text or '')[:300]!r}")
                backup[f"{document_id}||{item.question_id}"] = {
                    "status": row.status, "answer_text": row.answer_text, "evidence_text": row.evidence_text,
                    "evidence_page": row.evidence_page, "raw_response": row.raw_response,
                }
                if not args.apply:
                    continue
                row.status, row.answer_text = item.status, item.answer_text
                row.evidence_text, row.evidence_page = item.evidence_text, item.evidence_page
                raw = copy.deepcopy(row.raw_response or {})
                raw.update(status=item.status, answer_text=item.answer_text)
                raw["validation"] = reasons[item.question_id]
                row.raw_response = raw
                flag_modified(row, "raw_response")
        if args.apply and backup:
            path = _BACKUP_DIR / f"backup_answer_scope_{datetime.now():%Y-%m-%d_%H%M%S}.json"
            path.write_text(json.dumps(backup, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            print(f"backup: {path}")
        if not args.apply:
            session.rollback()
    print(f"{'changed' if args.apply else 'would change'}: {changed} answers")


if __name__ == "__main__":
    main()
