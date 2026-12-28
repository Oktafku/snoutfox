import math
import random
import re

import pytest

from snoutfox.checks import accuracy, mae, per_slice, psi, robustness_drop, worst_slice
from snoutfox.formats import load_results
from snoutfox.results import ResultsWriter


def test_basic_metrics():
    assert mae([1, 2, 3], [1, 2, 6]) == 1
    assert accuracy(["a", "b", "c", "d"], ["a", "b", "x", "d"]) == 0.75
    with pytest.raises(ValueError, match=r"non-empty and the same length, got \[1, 8\]"):
        mae([1] * 8, [1])
    with pytest.raises(ValueError, match="same length"):
        accuracy([1, 2], [1])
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
    for y_pred, slices in (([1], ["day", "night"]), ([1, 0], ["day"])):  # a row without its pair is not left out
        with pytest.raises(ValueError, match="same length"):
            per_slice([1, 1], y_pred, slices, accuracy)


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
def test_worst_slice_is_the_one_without_a_result(order):
    slices = ["dry", "snow", "rain"]
    shown = {"dry": 0.1, "snow": math.nan, "rain": 0.2}
    y_pred = [shown[slices[i]] for i in order]
    for higher_is_better in (True, False):
        label, value = worst_slice(
            [0] * 3, y_pred, [slices[i] for i in order], lambda t, p: p[0], higher_is_better=higher_is_better
        )
        assert label == "snow" and math.isnan(value)


def test_robustness_drop_sign():
    xs = [1.0, 2.0, 3.0]
    y = [2.0, 4.0, 6.0]
    model = lambda batch: [2 * x for x in batch]  # noqa: E731
    assert robustness_drop(model, xs, y, lambda x: x, mae, higher_is_better=False) == 0
    assert robustness_drop(model, xs, y, lambda x: x + 0.5, mae, higher_is_better=False) == 1.0
    assert robustness_drop(model, xs, [1, 3, 5], lambda x: x + 0.5, mae, higher_is_better=False) == 1.0  # from 1 to 2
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
    for reference, current in (([], [1.0]), ([1.0], [])):
        with pytest.raises(ValueError, match="must not be empty"):
            psi(reference, current)


def test_psi_worked_by_hand():
    """The sum over all bins of (current - reference) * ln(current / reference), with shares of at least 0.0001."""
    # Ten bins with a tenth of the rows each. Now the first one has three tenths, and the last two are empty
    current = [-1] * 20 + [*range(80)]
    assert psi(range(100), current) == pytest.approx(0.2 * math.log(3) + 2 * -0.0999 * math.log(0.001))
    # Two values with half of the rows each. Now two rows lie below them and two above: rare, so counted together
    current = [-1] * 2 + [0] * 48 + [1] * 48 + [2] * 2
    expected = 2 * -0.02 * math.log(0.48 / 0.5) + 0.0399 * math.log(0.04 / 0.0001)
    assert psi([0] * 50 + [1] * 50, current) == pytest.approx(expected)


def test_psi_sees_a_change_from_data_that_is_mostly_one_value():
    assert psi([0] * 100, [5] * 100) > 10
    assert psi([0] * 100, [-5] * 100) > 10
    assert psi([0] * 100, [0] * 100) == 0
    flag = [0] * 95 + [1] * 5  # a fault flag that was on in 5 % of the rows
    assert psi(flag, [1] * 100) > 10
    assert psi(flag, [0] * 94 + [1] * 6) < 0.01
    assert psi([1.0, 2.0, 3.0], [1.1, 2.1, 3.1]) == 0  # few rows, but no value that repeats
    rest = [*range(40), *range(60, 100)]
    assert psi([*rest, *[40] * 20], [*rest, *range(40, 60)]) > 0.2  # a fifth of the rows is enough for a bin of its own


def test_psi_does_not_take_a_handful_of_rows_for_a_change():
    def moved(percent, before, after):
        """PSI of two windows with so many rows, when that share of the rows went from one value to another."""

        def window(rows, value):
            some = rows * percent // 100
            return [value] * some + [1, 2] * ((rows - some) // 2)

        return psi(window(before, 0.5), window(after, 1.5))

    assert moved(4, 100, 100) == 0  # four rows
    assert moved(4, 1000, 100) == 0  # enough rows in one of the two is not enough
    assert moved(4, 125, 125) > 0.2  # five rows are enough
    assert moved(5, 200, 40) > 0.2  # half of the share that a bin usually has, so it counts on its own
    assert psi(range(100), range(50, 70)) > 0.2  # few rows, but none of the values is rare

    rng = random.Random(1)

    def window():  # four common values, and a tenth of the rows spread between and around them
        return [rng.uniform(-0.5, 3.5) if rng.random() < 0.1 else rng.randrange(4) for _ in range(100)]

    assert sum(psi(window(), window()) > 0.2 for _ in range(200)) < 30


def test_results_writer_round_trip(tmp_path):
    w = ResultsWriter(release="1.0", commit="abc")
    w.add("R-1", "mae", 4.5, source="eval.py")
    w.add("R-2", "psi", 0)
    for value in (math.nan, math.inf, True, "4.5", None):
        with pytest.raises(ValueError) as e:
            w.add("R-3", "x", value)
        assert str(e.value) == f"R-3: value must be a finite number, got {value!r}"
    path = w.write(str(tmp_path / "r.json"))
    res = load_results(path)
    assert (res.release, res.commit) == ("1.0", "abc")
    assert [(r.requirement, r.value, r.source) for r in res.results] == [("R-1", 4.5, "eval.py"), ("R-2", 0.0, None)]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", res.generated_at)
    assert (
        path.read_text(encoding="utf-8").replace(res.generated_at, "now")
        == """\
{
  "schema": "evidence-results/1",
  "release": "1.0",
  "generated_at": "now",
  "commit": "abc",
  "results": [
    {
      "requirement": "R-1",
      "metric": "mae",
      "value": 4.5,
      "source": "eval.py"
    },
    {
      "requirement": "R-2",
      "metric": "psi",
      "value": 0.0
    }
  ]
}
"""
    )
