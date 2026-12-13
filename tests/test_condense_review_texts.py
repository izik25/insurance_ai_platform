"""The review page's short forms must add no figure and drop none (scripts/condense_review_texts.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from condense_review_texts import check, source_numbers  # noqa: E402


def test_faithful_short_form_passes():
    text = "תקופת האכשרה היא 90 ימים, למעט הריון ולידה שהם 12 חודשים."
    assert check(text, {"has": True, "nums": [{"l": "אכשרה", "v": 90, "u": "ימים"}, {"l": "הריון ולידה", "v": 12, "u": "חודשים"}]}) is None


def test_invented_number_is_rejected():
    assert check("השתתפות עצמית של 5,000 ₪.", {"nums": [{"l": "השתתפות", "v": 500, "u": "₪"}]})


def test_dropped_number_is_rejected():
    text = "עד 1,500 ₪ להתייעצות ועד 30 ימי אשפוז."
    assert "dropped" in check(text, {"nums": [{"l": "התייעצות", "v": 1500, "u": "₪"}]})


def test_yes_on_a_negative_answer_is_rejected():
    assert check("אין השתתפות עצמית.", {"has": True})


def test_number_words_millions_ordinals_and_labels_count():
    assert check("עד 1 מיליון ש\"ח", {"nums": [{"l": "תקרה", "v": 1000000, "u": "₪"}]}) is None
    assert check("החל מהיום הרביעי לאשפוז", {"nums": [{"l": "מתחיל", "v": 4, "u": "ימים"}]}) is None
    assert check("7,500 ₪ עד גיל 69", {"nums": [{"l": "עד גיל 69", "v": 7500, "u": "₪"}]}) is None


def test_list_markers_and_section_references_are_not_figures():
    assert source_numbers("1. התייעצות\n2. ניתוח לפי סעיף 2.3 ו-50% מהסכום") == {"50"}
