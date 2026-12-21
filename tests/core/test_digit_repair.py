from __future__ import annotations

from core.pdf_processing.digit_repair import repair_lines, suspect_digits


def _char(c: str, x: float) -> dict:
    return {"c": c, "bbox": (x, 0.0, x + 5.0, 10.0)}


def _line(text: str, font: str = "Arial", x0: float = 0.0) -> dict:
    return {"spans": [{"font": font, "chars": [_char(c, x0 + 6 * i) for i, c in enumerate(text)]}]}


def _text(line: dict) -> str:
    return "".join(c["c"] for c in line["spans"][0]["chars"])


def _reader(answers: dict[int, str]):
    """Fake OCR: the same answer at every resolution unless keyed by dpi."""
    def read(page, rect, n, dpi=300):
        return answers.get(dpi, answers.get(0))
    return read


def test_suspect_digits_flags_a_digit_with_extra_glyphs() -> None:
    # Migdal 2150: two embedded copies of Arial (1-2 glyphs per digit), and
    # the 8 and 9 glyphs of one copy also mapped to "4".
    glyphs = {
        "Arial": {
            "0": {17, 19}, "1": {18, 20}, "2": {19, 21}, "3": {20, 22}, "4": {21, 23, 27, 28},
            "5": {22, 24}, "6": {23, 25}, "7": {24, 26}, "8": {25}, "9": {26},
        },
        "Healthy": {str(d): {10 + d} for d in range(10)},
        "FewDigits": {"1": {1, 2, 3, 4}, "2": {5}},
    }
    assert suspect_digits(glyphs) == {"Arial": {"4"}}


def test_suspect_digit_is_replaced_by_what_the_image_shows() -> None:
    line = _line("40 ימים")
    assert repair_lines(None, [line], {"Arial": {"4"}}, _reader({0: "90"})) == 1
    assert _text(line) == "90 ימים"


def test_separator_swapped_with_a_digit_is_fixed_by_position() -> None:
    # Clal 2145: "05.2015" read "05100.5" - the '.' glyph came out as "1".
    line = _line("05100.5")
    repair_lines(None, [line], {"Arial": {"0", "1"}}, _reader({0: "05.2015"}))
    assert _text(line) == "05.2015"


def test_sound_digit_changes_only_when_two_reads_agree() -> None:
    line = _line("0909")
    repair_lines(None, [line], {"Arial": {"0"}}, _reader({300: "2020", 200: "2020."}))
    assert _text(line) == "2020"  # the full stop in the crop is not part of the number
    line = _line("595")
    repair_lines(None, [line], {"Arial": {"4"}}, _reader({300: "995", 200: "595"}))
    assert _text(line) == "595"


def test_wrong_length_read_and_other_fonts_are_left_alone() -> None:
    line = _line("71")
    assert repair_lines(None, [line], {"Arial": {"1"}}, _reader({0: "7"})) == 0
    assert _text(line) == "71"
    other = _line("40", font="Times")
    assert repair_lines(None, [other], {"Arial": {"4"}}, _reader({0: "90"})) == 0
    assert _text(other) == "40"


def test_fixes_carry_into_another_reading_of_the_page() -> None:
    from core.pdf_processing.digit_repair import apply_fixes

    fixes = [("40", "90"), ("100", "400"), ("11", "12"), ("11", "13")]
    text = "במהלך 40 ימים, השתתפות 100 ₪, סעיף 11, 140 ו-4.40"
    # "11" was read two ways on the page, so it is left alone; 140 and 4.40 are other numbers
    assert apply_fixes(text, fixes) == "במהלך 90 ימים, השתתפות 400 ₪, סעיף 11, 140 ו-4.40"
