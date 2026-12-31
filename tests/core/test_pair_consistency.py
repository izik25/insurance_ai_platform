"""Pair-consistency checks (core/matching/pair_consistency.py) - cases from page audit round 12 (2026-12-22)."""
from core.matching.pair_consistency import _age_reduction, check_fingerprint, check_page, said


def _doc(i, co, cat="health.critical_illness", qa=None, fp=None):
    return {"i": i, "co": co, "cat": cat, "qa": {k: ["FOUND", v, None, None] for k, v in (qa or {}).items()},
            "fpFull": fp or {}}


def _pair(f, t, r="", diffs=(), sp=(), rs=None, st="auto_confirmed"):
    return {"f": f, "t": t, "r": r, "st": st, "rs": rs or {},
            "diffs": [{"topic": a, "document_a": b, "document_b": c} for a, b, c in diffs],
            "sp": [{"t": a, "a": b, "b": c} for a, b, c in sp]}


def _kinds(data):
    return sorted(x.kind for x in check_page(data))


# ---------------------------------------------------------------- said()

def test_said_cover_topic_excluded_means_no():
    # Clal 2909 vs Migdal 2146: "לא מכוסה - צנתור כלילי מוחרג במפורש" was read as "has catheterization"
    assert said("לא מכוסה - צנתור כלילי מוחרג במפורש.", r"צנתור") is False


def test_said_exclusion_topic_excluded_means_yes():
    assert said("מקרה ביטוח בשירות צבאי מוחרג.", r"צבא", exclusion=True) is True
    assert said("אין חריג לשירות צבאי.", r"צבא", exclusion=True) is False


def test_said_parentheses_and_except_are_exceptions():
    assert said("10 ימים (למעט סרטן - אין תקופת הישרדות)", r"הישרדות") is None
    assert said("תקופת הישרדות 10 ימים, למעט סרטן שבו אין תקופת הישרדות", r"הישרדות") is True


# ---------------------------------------------------------------- age reduction

def test_age_reduction_none_when_age_answer_names_none():
    # Direct 220/01 style: the age question was answered and names no reduction
    d = _doc(0, "AIG", qa={"base.age_limitations": "הכיסוי מסתיים בגיל 75."})
    assert _age_reduction(d) is False
    assert _age_reduction(_doc(0, "AIG")) is None
    d = _doc(0, "מגדל", qa={"base.age_limitations": "סכום הביטוח מופחת ל-50% למקרה ביטוח שאירע בגיל 70 ומעלה."})
    assert _age_reduction(d) is True


def test_one_sided_reduction_both_halve_at_70():
    # Migdal 2150 vs Phoenix 5630: "Migdal halves at 70" shown for Migdal only, Phoenix halves at 70 too
    half = "סכום הביטוח מופחת ב-50% מגיל 70."
    docs = [_doc(0, "מגדל", qa={"base.age_limitations": half}), _doc(1, "הפניקס", qa={"base.age_limitations": half})]
    o = _pair(0, 1, r="בשניהם 50% מגיל 70.", diffs=[("הפחתת סכום הביטוח", half, "לא צוין.")])
    found = [x for x in check_page({"docs": docs, "outcomes": [o]}) if x.kind == "one_sided"]
    assert len(found) == 1 and found[0].doc == 1


def test_one_sided_not_when_ages_differ():
    docs = [_doc(0, "מגדל", qa={"base.age_limitations": "סכום הביטוח מופחת ב-50% מגיל 70."}),
            _doc(1, "הראל", qa={"base.age_limitations": "מגיל 65 סכום הביטוח מופחת ב-5% בכל שנה."})]
    o = _pair(0, 1, r="הפחתה מגיל 70 / 65.", diffs=[("הפחתת סכום הביטוח", "מופחת ב-50% מגיל 70.", "לא צוין.")])
    assert "one_sided" not in _kinds({"docs": docs, "outcomes": [o]})


def test_missing_reduction_difference():
    # Direct 220/01 never reduces the sum; Clal 2670 halves at 70 - and the pair said nothing about it
    docs = [_doc(0, "ביטוח ישיר", qa={"base.age_limitations": "הכיסוי מסתיים בתום שנת הביטוח שבה מלאו למבוטח 75."}),
            _doc(1, "כלל", qa={"base.age_limitations": "החל מגיל ביטוחי 70 ועד גיל 85 יופחתו תגמולי הביטוח בשיעור 50%."})]
    o = _pair(0, 1, r="בשניהם פיצוי חד-פעמי.")
    found = [x for x in check_page({"docs": docs, "outcomes": [o]}) if x.kind == "missing"]
    assert any(x.claim == "הפחתת סכום לפי גיל" for x in found)
    o["diffs"] = [{"topic": "הפחתת סכום הביטוח לפי גיל", "document_a": "אין הפחתה.",
                   "document_b": "סכום הביטוח מופחת ל-50% מגיל 70."}]
    assert not [x for x in check_page({"docs": docs, "outcomes": [o]}) if x.kind == "missing" and x.claim == "הפחתת סכום לפי גיל"]


def test_same_row_for_differing_reduction():
    docs = [_doc(0, "ביטוח ישיר", qa={"base.age_limitations": "הכיסוי מסתיים בגיל 75."}),
            _doc(1, "מגדל", qa={"base.age_limitations": "סכום הביטוח מופחת ל-50% מגיל 70."})]
    o = _pair(0, 1, r="הפחתה מגיל 70 רק במגדל.", sp=[("הפחתת סכום הביטוח", "50% מגיל 70", "=")])
    assert "same" in _kinds({"docs": docs, "outcomes": [o]})


# ---------------------------------------------------------------- polarity

def test_polarity_war_row_against_own_answer():
    # a row giving one side no war exclusion while its own answer has one
    war = "חריג למקרה ביטוח שאירע בשירות צבאי פעיל או מפעולה מלחמתית."
    docs = [_doc(0, "מנורה", qa={"base.accident_war_military_exclusions": war}),
            _doc(1, "ביטוח ישיר", qa={"base.accident_war_military_exclusions": "אין חריג למלחמה או לשירות צבאי."})]
    o = _pair(0, 1, r="", diffs=[("חריג מלחמה ושירות צבאי", "אין חריג למלחמה בנספח.", "אין חריג כזה.")])
    found = [x for x in check_page({"docs": docs, "outcomes": [o]}) if x.kind == "polarity"]
    assert len(found) == 1 and found[0].doc == 0


def test_polarity_catheter_excluded_row_is_consistent():
    docs = [_doc(0, "כלל", qa={"critical_illness.excluded_states": "צנתור כלילי מוחרג במפורש."}),
            _doc(1, "מגדל", qa={"base.covered_events": "צנתור כלילי טיפולי - 10% מסכום הביטוח."})]
    o = _pair(0, 1, diffs=[("פיצוי בגין צנתור כלילי טיפולי", "לא מכוסה - צנתור כלילי מוחרג במפורש.",
                            "צנתור כלילי טיפולי - 10% מסכום הביטוח.")])
    assert "polarity" not in _kinds({"docs": docs, "outcomes": [o]})


# ---------------------------------------------------------------- numbers / fingerprints

def test_number_from_another_section():
    # "אכשרה 7 ימים" written for Ayalon 1346 whose own answers say 90 days
    docs = [_doc(0, "איילון", qa={"base.qualifying_period_details": "90 ימים למקרה ביטוח ראשון."}),
            _doc(1, "ביטוח ישיר", qa={"base.qualifying_period_details": "90 ימים."})]
    o = _pair(0, 1, diffs=[("תקופת אכשרה", "7 ימים.", "90 ימים.")])
    found = [x for x in check_page({"docs": docs, "outcomes": [o]}) if x.kind == "number"]
    assert len(found) == 1 and found[0].doc == 0


def test_fingerprint_minor_end_age():
    # Ayalon א"ל1: lifelong cover, a child's cover ends at 21 - not the cover's end age
    d = _doc(5, "איילון", cat="health.surgeries.israel",
             qa={"base.age_limitations": "הכיסוי לילד מסתיים בגיל 21."}, fp={"termination_age": 21})
    assert [x.detail for x in check_fingerprint(d)] == ["a minors' end age shown as the cover's end age"]
    d["fpFull"] = {"termination_age": None}
    assert check_fingerprint(d) == []


def test_fingerprint_period_not_in_answers():
    d = _doc(8, "איילון", qa={"base.qualifying_period_details": "90 ימים."}, fp={"qualifying_period_days": 7})
    assert [x.where for x in check_fingerprint(d)] == ["fp:qualifying_period_days"]


def test_general_terms_note_is_unknown() -> None:
    # 2026-12-25: an appendix that defers its general exclusions to the general terms says nothing about them.
    from core.matching.pair_consistency import said  # noqa: PLC0415
    assert said("אין אכשרה לתאונה. חריגי מלחמה, איבה ושירות צבאי: כפוף לתנאים הכלליים (לא מפורט בנספח).", r"מלחמה", exclusion=True) is None


def test_leading_denial_covers_the_whole_list() -> None:
    # 2026-12-31, AIG Extra Care d3 (client fix 5): "אין חריג ... לתאונת דרכים" is no road-accident exclusion
    from core.matching.pair_consistency import said
    rx = r"תאונ(?:ת|ות) (?:דרכים|עבודה)"
    assert said("אין חריג לנשק גרעיני או לקרינה, לתאונת דרכים או לתאונת עבודה.", rx, exclusion=True) is False
    assert said("שימוש בסמים לא רפואיים, תאונת דרכים", rx, exclusion=True) is True
    assert said("אין חריג לנשק גרעיני; חריג לתאונת דרכים", rx, exclusion=True) is True
