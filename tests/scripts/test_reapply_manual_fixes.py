from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from reapply_manual_fixes import parse_fingerprint_fix  # noqa: E402


@pytest.mark.parametrize(
    ("fix", "expected"),
    [
        ("survival_period_days=7: AIG Extracare survival is 7 days", ("survival_period_days", 7, "AIG Extracare survival is 7 days")),
        ("qualifying_period_days=None: Clal 1394 has none", ("qualifying_period_days", None, "Clal 1394 has none")),
        ("maximum_benefit=1500000.0: cap", ("maximum_benefit", 1500000.0, "cap")),
    ],
)
def test_fingerprint_fix_is_parsed(fix: str, expected: tuple) -> None:
    assert parse_fingerprint_fix(fix) == expected


@pytest.mark.parametrize("fix", ["set survival to 7", "coverage_family=X: no", "survival_period_days=: empty"])
def test_unreadable_fingerprint_fix_is_refused(fix: str) -> None:
    with pytest.raises(ValueError):
        parse_fingerprint_fix(fix)


def test_every_fingerprint_fix_in_the_audit_record_parses() -> None:
    record = json.loads((ROOT / "docs" / "agent_audit_2026-12-20_fixes.json").read_text(encoding="utf-8"))
    assert record["fingerprints"], "the record lost its fingerprint fixes"
    for entry in record["fingerprints"]:
        parse_fingerprint_fix(entry["fix"])


def test_refresh_dropped_verdicts_keeps_page_pairs_only() -> None:
    from refresh_dropped_verdicts import refresh

    side = [{"document_id": "a", "matched_document_id": "b", "status": "dropped", "auditor_reasoning": "old"},
            {"document_id": "a", "matched_document_id": "c", "status": "dropped", "auditor_reasoning": "old"}]
    audit = [
        {"document_id": "a", "matched_document_id": "b", "status": "pending_review", "saved": False, "auditor_reasoning": "new"},
        {"document_id": "a", "matched_document_id": "c", "status": "pending_review", "saved": True},
        {"document_id": "a", "matched_document_id": "x", "status": "pending_review", "saved": False},  # x is not on the page
        {"document_id": "b", "matched_document_id": "c", "status": "pending_review", "saved": False, "auditor_reasoning": "n2"},
    ]
    rows, stats = refresh(side, audit, {"a", "b", "c"})
    assert [(r["matched_document_id"], r["auditor_reasoning"], r["status"]) for r in rows] == [("b", "new", "dropped")]
    assert stats["removed_now_saved"] == 1
    rows, _ = refresh(side, audit, {"a", "b", "c"}, add_new=True)
    assert sorted((r["document_id"], r["matched_document_id"]) for r in rows) == [("a", "b"), ("b", "c")]
