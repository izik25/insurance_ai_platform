from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import validate_core  # noqa: E402

CAT = "health.surgeries.israel"


@pytest.fixture
def data(tmp_path, monkeypatch):
    approved = tmp_path / "approved.json"
    approved.write_text(json.dumps({"approved": {CAT: {"1": ["y3|out"]}}}), encoding="utf-8")
    monkeypatch.setattr(validate_core, "APPROVED", approved)
    return {
        "docs": [{"i": 1, "cat": CAT, "pg": 4}, {"i": 2, "cat": CAT, "pg": 8}],
        "core": {CAT: {
            "rows": [{"l": "a", "num": False}, {"l": "b", "num": True, "dir": "high"}],
            "idx": {"1": "2023-02", "2": None},
            "cells": {
                "1": [{"p": ["x (§1 עמ' 2)"], "s": "x"}, {"p": ["y (§2 עמ' 3–4)"], "n": 1500, "b": "y3|out", "ils": True, "s": "y"}],
                "2": [{"p": ["לא נמצא בנספח"], "k": "nf", "s": "לא נמצא בנספח"}, {"p": ["z (§3 עמ' 8)"], "n": 1300, "b": "y3|out", "ils": True, "s": "z"}],
            },
            "matrix": {"kind": "excl", "rows": ["m"], "cells": {"1": [{"s": "מוחרג", "c": "c", "ref": "§4 עמ' 1"}],
                                                                  "2": [{"s": "לא נמצא בנספח"}]}},
        }},
    }


def test_clean_data_passes(data):
    assert validate_core.validate(data) == []


@pytest.mark.parametrize(("break_it", "needle"), [
    (lambda d: d["core"][CAT]["cells"]["1"].pop(), "cells, 2 rows"),
    (lambda d: d["core"][CAT]["matrix"]["cells"]["2"].append({"s": "לא נמצא בנספח"}), "matrix d2"),
    (lambda d: d["core"][CAT]["cells"].pop("2"), "d2 has no core cells"),
    (lambda d: d["core"][CAT]["cells"]["2"][1].update(b="other"), "not in the approved list"),
    (lambda d: d["core"][CAT]["idx"].pop("1"), "no key in core.idx"),
    (lambda d: d["core"][CAT]["idx"].update({"2": "2023-13"}), "not null / YYYY-MM"),
    (lambda d: d["core"][CAT]["cells"]["1"][1]["p"].__setitem__(0, "y (§2 עמ' 3–5)"), "page 5 outside 1..4"),
    (lambda d: d["core"][CAT]["matrix"]["cells"]["1"][0].update(ref="§4 עמ' 9"), "page 9 outside 1..4"),
    (lambda d: d["core"][CAT]["cells"]["1"][0].pop("s"), "no short value s"),  # DISPLAY_PROMPT.md 2026-12-31
    (lambda d: d["core"][CAT]["cells"]["2"][1].update(s=""), "no short value s"),
])
def test_each_rule_fails(data, break_it, needle):
    bad = copy.deepcopy(data)
    break_it(bad)
    errs = validate_core.validate(bad)
    assert any(needle in e for e in errs), errs


# GT_PROMPT.md (2026-12-30): DATA.gt and the cells' g
@pytest.fixture
def gt_data(data, tmp_path, monkeypatch):
    (tmp_path / "pdf" / "gt").mkdir(parents=True)
    (tmp_path / "pdf" / "gt" / "f1.pdf").write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(validate_core, "SITE", tmp_path)
    d = copy.deepcopy(data)
    d["gt"] = {"files": {"f1": {"title": "t", "edition": "", "pdf": "pdf/gt/f1.pdf", "pg": 5,
                                "t": {"renewal": ["\"q\" (§5 עמ' 4–5)"]}}},
               "docs": {"1": {"gt": "f1"}, "2": {"missing": "לא אותרו"}}}
    d["core"][CAT]["cells"]["1"][0] = {"p": [], "g": ["renewal"], "s": "x"}
    return d


def test_gt_clean_passes(gt_data):
    assert validate_core.validate(gt_data) == []


@pytest.mark.parametrize(("break_it", "needle"), [
    (lambda d: d["core"][CAT]["cells"]["2"].__setitem__(0, {"p": ["x (§1 עמ' 2)"], "g": ["renewal"], "s": "x"}), "has no gt"),
    (lambda d: d["gt"]["docs"]["1"].update(gt="nope"), "not in DATA.gt.files"),
    (lambda d: d["core"][CAT]["cells"]["1"][0].update(g=["indexation"]), "missing or empty"),
    (lambda d: d["gt"]["files"]["f1"]["t"].update(renewal=[]), "missing or empty"),
    (lambda d: d["core"][CAT]["cells"]["1"][0].pop("g"), "empty p and no g"),
    (lambda d: d["core"][CAT]["cells"]["1"][0].update(k="nf"), "g together with k"),
    (lambda d: d["gt"]["files"]["f1"]["t"]["renewal"].append("\"r\" (§6 עמ' 6)"), "page 6 outside 1..5"),
    (lambda d: d["gt"]["files"]["f1"].update(pdf="pdf/gt/none.pdf"), "missing in"),
])
def test_each_gt_rule_fails(gt_data, break_it, needle):
    bad = copy.deepcopy(gt_data)
    break_it(bad)
    errs = validate_core.validate(bad)
    assert any(needle in e for e in errs), errs


# PROFILE_PROMPT.md (2026-12-31): DATA.profile from profile_data.json
@pytest.fixture
def prof_data(gt_data):
    d = copy.deepcopy(gt_data)
    d["profile"] = {CAT: {"rows": [{"key": "benefit_type", "l": "סוג התגמול"}], "cells": {
        "1": [{"s": "שיפוי", "src": "gt", "q": ["\"q\" (§5 עמ' 4)"], "ref": "§5 עמ' 4", "gt_id": "f1"}],
        "2": [{"s": "לא נמצא בנספח", "src": "nf", "q": ["לא נמצא בנספח"], "ref": ""}]}}}
    return d


def test_profile_clean_passes(prof_data):
    assert validate_core.validate(prof_data) == []


@pytest.mark.parametrize(("break_it", "needle"), [
    (lambda d: d["profile"].update({"life.mortgage_life": {"rows": [], "cells": {}}}), "not a core category"),
    (lambda d: d["profile"][CAT]["cells"].pop("2"), "docs differ"),
    (lambda d: d["profile"][CAT]["cells"]["2"].append({"s": "x", "src": "app", "q": ["x"], "ref": ""}), "2 cells, 1 rows"),
    (lambda d: d["profile"][CAT]["cells"]["1"][0].update(s=""), "no short value s"),
    (lambda d: d["profile"][CAT]["cells"]["1"][0].update(src="other"), "src 'other'"),
    (lambda d: d["profile"][CAT]["cells"]["2"][0].update(q=[]), "no quotes q"),
    (lambda d: d["profile"][CAT]["cells"]["2"][0].update(gt_id="f1"), "gt_id on a src 'nf' cell"),
    (lambda d: d["profile"][CAT]["cells"]["1"][0].update(gt_id="nope"), "is not in DATA.gt.files"),
])
def test_each_profile_rule_fails(prof_data, break_it, needle):
    bad = copy.deepcopy(prof_data)
    break_it(bad)
    errs = validate_core.validate(bad)
    assert any(needle in e for e in errs), errs
