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
                "1": [{"p": ["x (§1 עמ' 2)"]}, {"p": ["y (§2 עמ' 3–4)"], "n": 1500, "b": "y3|out", "ils": True}],
                "2": [{"p": ["לא נמצא בנספח"], "k": "nf"}, {"p": ["z (§3 עמ' 8)"], "n": 1300, "b": "y3|out", "ils": True}],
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
])
def test_each_rule_fails(data, break_it, needle):
    bad = copy.deepcopy(data)
    break_it(bad)
    errs = validate_core.validate(bad)
    assert any(needle in e for e in errs), errs
