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
