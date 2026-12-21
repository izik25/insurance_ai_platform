from __future__ import annotations

from core.pdf_processing.reading_order import reconstruct_rtl_line_order


def test_reconstructs_confirmed_real_world_case() -> None:
    # Exact word bboxes read off a real Hachshara document (page 1, the
    # "מספר נספח 531" header). get_text()'s plain-text stream emits this as
    # "531 נספח מספר" - digits before "נספח" - even though these three
    # words share one y-band and read right-to-left visually.
    words = [
        (312.0, 112.0, 340.0, 127.0, "נספח", 0, 0, 0),
        (280.0, 112.0, 309.0, 127.0, "מספר", 0, 0, 1),
        (255.0, 112.0, 277.0, 127.0, "531", 0, 0, 2),
    ]
    assert reconstruct_rtl_line_order(words) == "נספח מספר 531"


def test_empty_input_returns_empty_string() -> None:
    assert reconstruct_rtl_line_order([]) == ""


def test_groups_multiple_lines_by_y_proximity() -> None:
    words = [
        # line 1 (y around 90)
        (100.0, 90.0, 130.0, 105.0, "world", 0, 0, 0),
        (140.0, 91.0, 170.0, 106.0, "hello", 0, 0, 1),
        # line 2 (y around 200, clearly separate)
        (100.0, 200.0, 130.0, 215.0, "two", 0, 1, 0),
        (140.0, 201.0, 170.0, 216.0, "line", 0, 1, 1),
    ]
    result = reconstruct_rtl_line_order(words)
    lines = result.split("\n")
    assert lines[0] == "hello world"
    assert lines[1] == "line two"


def test_y_tolerance_controls_line_clustering() -> None:
    words = [
        (100.0, 90.0, 130.0, 105.0, "a", 0, 0, 0),
        (100.0, 95.0, 130.0, 110.0, "b", 0, 0, 1),
    ]
    assert reconstruct_rtl_line_order(words, y_tolerance=10.0) == "a b"
    # With zero tolerance, a 5pt y-difference splits them into two lines.
    assert reconstruct_rtl_line_order(words, y_tolerance=0.0) == "a\nb"


def _w(x0: float, text: str) -> tuple:
    return (x0, 0.0, x0 + 10.0, 10.0, text, 0, 0, 0)


def test_hebrew_line_with_numbers_is_rebuilt_right_to_left() -> None:
    # Clal 2909 p.1: the stream had "50% יקטנו ... בשיעור של75 ועד לגיל70".
    from core.pdf_processing.reading_order import _visual_line

    words = [_w(10, "50%"), _w(40, "של"), _w(70, "בשיעור"), _w(100, "יקטנו"),
             _w(130, "75"), _w(160, "לגיל"), _w(190, "ועד"), _w(220, "70")]
    assert _visual_line(words) == "70 ועד לגיל 75 יקטנו בשיעור של 50%"


def test_latin_run_keeps_left_to_right_order() -> None:
    from core.pdf_processing.reading_order import _visual_line

    words = [_w(10, "Basal"), _w(60, "Cell"), _w(100, "Carcinoma"), _w(160, "מסוג"), _w(200, "עור"), _w(230, "סרטן")]
    assert _visual_line(words) == "סרטן עור מסוג Basal Cell Carcinoma"


def test_trailing_comma_attaches_to_its_word() -> None:
    from core.pdf_processing.reading_order import _visual_line

    words = [_w(10, "הסכום"), _w(40, ","), _w(50, "שרכשת"), _w(90, "15,000")]
    assert _visual_line(words) == "15,000 שרכשת, הסכום"


def _chars(spec: list[tuple[str, float, float]]) -> dict:
    return {"spans": [{"chars": [{"c": c, "bbox": (x0, 0.0, x1, 10.0)} for c, x0, x1 in spec]}]}


def test_zero_width_tab_between_digits_keeps_the_number_whole() -> None:
    """AIG Extra Care p.14: "פחות מ-65 שנים" is written "6\\t5\\t-" (zero-width tabs);
    split in two, the digits came out right to left as "5 6" and the model read 56."""
    from core.pdf_processing.reading_order import _line_text

    line = _chars([("ש", 190, 195), ("נ", 185, 190), ("ה", 180, 185), (" ", 178, 180),
                   ("6", 160.0, 164.7), ("\t", 164.7, 164.7), ("5", 164.9, 169.6), ("\t", 169.6, 169.6),
                   ("ת", 172, 177), (" ", 177, 178)])
    assert "65" in _line_text(line)
    # between words a zero-width tab still separates them
    words = _chars([("א", 50, 55), ("ב", 45, 50), ("\t", 45, 45), ("ג", 44.9, 39.9), ("1", 20, 25)])
    assert "אב" in _line_text(words) and "אבג" not in _line_text(words)


# --- two-column pages (agent audit 2026-12-21, Harel 541) -------------------

def _line(text: str, x_right: float, y: float, char_w: float = 5.0) -> dict:
    """A rawdict-like line whose characters are laid right to left from x_right."""
    chars = []
    x = x_right
    for ch in text:
        chars.append({"c": ch, "bbox": (x - char_w, y, x, y + 10)})
        x -= char_w
    return {"bbox": (x, y, x_right, y + 10), "spans": [{"chars": chars}]}


_RIGHT = "מקרה הביטוח אינו כולל גידולים שפירים כלל"  # 40 chars, 200 points wide
_LEFT = "הרחבת תשלום בגובה חמישה עשר אחוז מהסכום"


def _two_columns(right_x: float = 550, left_x: float = 260, rows: int = 12) -> list[dict]:
    lines = []
    for r in range(rows):
        y = 100 + r * 14
        lines.append(_line(f"{_RIGHT}", right_x, y))  # PyMuPDF emits them
        lines.append(_line(f"{_LEFT}", left_x, y))  # interleaved by y
    return lines


def test_two_column_page_reads_right_column_then_left() -> None:
    from core.pdf_processing.reading_order import _column_page_text, _find_gutter

    lines = _two_columns()
    lines[0] = _line("ימין ראשון " + _RIGHT[11:], 550, 100)
    lines[1] = _line("שמאל ראשון " + _LEFT[11:], 260, 100)
    gutter = _find_gutter(lines, 595, 842)
    assert gutter is not None and 260 < gutter < 350
    out = [ln for ln in _column_page_text(lines, gutter, 842).splitlines() if ln]
    assert out[0].startswith("ימין ראשון")
    assert out[12].startswith("שמאל ראשון")
    assert all(_RIGHT[11:] in ln for ln in out[:12])
    assert all(_LEFT[11:] in ln for ln in out[12:])


def test_unequal_columns_are_a_table_not_two_columns() -> None:
    # Direct 92/01: "סוג הוצאות | תגמולי הביטוח | אופן התשלום" - read row by row.
    from core.pdf_processing.reading_order import _find_gutter

    lines = []
    for r in range(14):
        y = 100 + r * 14
        lines.append(_line(_RIGHT, 550, y))
        lines.append(_line(_LEFT[:20], 260, y))  # 100 points wide vs 200
    assert _find_gutter(lines, 595, 842) is None


def test_single_column_page_has_no_gutter() -> None:
    from core.pdf_processing.reading_order import _find_gutter

    lines = [_line(_RIGHT + " " + _LEFT, 550, 100 + r * 14, char_w=6.0) for r in range(14)]
    assert _find_gutter(lines, 595, 842) is None
