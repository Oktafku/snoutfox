import json
import math
import random

import pytest

from evidence_engine.checks import accuracy, mae, per_slice, psi, robustness_drop, worst_slice
from evidence_engine.formats import load_results
from evidence_engine.results import ResultsWriter


def test_basic_metrics():
    assert mae([1, 2, 3], [1, 2, 6]) == 1
    assert accuracy(["a", "b", "c", "d"], ["a", "b", "x", "d"]) == 0.75
    with pytest.raises(ValueError, match="same length"):
        mae([1, 2], [1])
    with pytest.raises(ValueError, match="non-empty"):
        accuracy([], [])


def test_worst_slice_finds_the_bad_group_an_average_hides():
    y_true = [1] * 10
    y_pred = [1] * 9 + [0]
    slices = ["day"] * 8 + ["night"] * 2
    assert per_slice(y_true, y_pred, slices, accuracy) == {"day": 1.0, "night": 0.5}
    assert accuracy(y_true, y_pred) == 0.9
    assert worst_slice(y_true, y_pred, slices, accuracy, higher_is_better=True) == ("night", 0.5)
    assert worst_slice([0, 0, 0], [0, 3, 1], ["a", "b", "c"], mae, higher_is_better=False) == ("b", 3)


def test_robustness_drop_sign():
    xs = [1.0, 2.0, 3.0]
    y = [2.0, 4.0, 6.0]
    model = lambda batch: [2 * x for x in batch]  # noqa: E731
    assert robustness_drop(model, xs, y, lambda x: x, mae, higher_is_better=False) == 0
    assert robustness_drop(model, xs, y, lambda x: x + 0.5, mae, higher_is_better=False) == 1.0
    clf = lambda batch: [int(x > 1.5) for x in batch]  # noqa: E731
    assert robustness_drop(clf, xs, [0, 1, 1], lambda x: x - 1, accuracy, higher_is_better=True) == pytest.approx(1 / 3)


def test_psi():
    rng = random.Random(1)
    ref = [rng.gauss(0, 1) for _ in range(5000)]
    same = [rng.gauss(0, 1) for _ in range(5000)]
    shifted = [rng.gauss(1, 1) for _ in range(5000)]
    assert psi(ref, ref) == 0
    assert psi(ref, same) < 0.02
    assert psi(ref, shifted) > 0.25
    assert math.isfinite(psi(ref, [100.0] * 50))  # all current values in one bin
    with pytest.raises(ValueError):
        psi([], [1.0])


def test_results_writer_round_trip(tmp_path):
    w = ResultsWriter(release="1.0", commit="abc")
    w.add("R-1", "mae", 4.5, source="eval.py")
    w.add("R-2", "psi", 0)
    with pytest.raises(ValueError, match="finite number"):
        w.add("R-3", "x", float("nan"))
    with pytest.raises(ValueError, match="finite number"):
        w.add("R-3", "x", True)
    res = load_results(w.write(tmp_path / "r.json"))
    assert (res.release, res.commit) == ("1.0", "abc")
    assert [(r.requirement, r.value, r.source) for r in res.results] == [("R-1", 4.5, "eval.py"), ("R-2", 0.0, None)]
    assert json.loads((tmp_path / "r.json").read_text())["generated_at"].endswith("Z")
