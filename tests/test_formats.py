import json
from pathlib import Path

import pytest

from snoutfox.cli import main
from snoutfox.formats import (
    FormatError,
    cross_check,
    load_pack,
    load_requirements,
    load_results,
)

ROOT = Path(__file__).resolve().parents[1]
REQS = ROOT / "examples/telemetry/requirements.csv"
RESULTS = ROOT / "examples/telemetry/results.json"
PACK = ROOT / "src/snoutfox/packs/example-ai-act.toml"
HEADER = "id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_examples_load_and_agree():
    reqs = load_requirements(REQS)
    results = load_results(RESULTS)
    pack = load_pack(PACK)
    assert len(reqs) == 11
    assert reqs[0].risk == reqs[0].impact * reqs[0].likelihood * reqs[0].change
    assert cross_check(reqs, results, [pack]) == []


def test_requirement_problems_are_all_reported(tmp_path):
    p = write(tmp_path, "r.csv", HEADER + "R-1,s,m,=>,abc,,4,1,1,\n" + "R-1,s,,<=,1,why,1,1,1,\n")
    with pytest.raises(FormatError) as e:
        load_requirements(p)
    text = " ".join(e.value.problems)
    for expected in (
        "comparator",
        "threshold is not a number",
        "rationale is empty",
        "impact must be",
        "duplicate id",
        "all or none",
    ):
        assert expected in text


def test_missing_columns(tmp_path):
    p = write(tmp_path, "r.csv", "id,metric\nR-1,m\n")
    with pytest.raises(FormatError, match="missing columns"):
        load_requirements(p)


@pytest.mark.parametrize("value", [None, "0.5", True, float("nan")])
def test_result_value_must_be_finite_number(tmp_path, value):
    doc = {
        "schema": "evidence-results/0",
        "release": "r",
        "generated_at": "t",
        "results": [{"requirement": "R-1", "metric": "m", "value": value}],
    }
    p = tmp_path / "res.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(FormatError, match="finite number"):
        load_results(p)


def test_wrong_schema_version(tmp_path):
    p = write(
        tmp_path, "res.json", '{"schema": "evidence-results/9", "release": "r", "generated_at": "t", "results": []}'
    )
    with pytest.raises(FormatError, match="schema must be"):
        load_results(p)


def test_cross_check_finds_mismatches(tmp_path):
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + "R-1,s,acc,>=,0.9,why,1,1,1,aia:art99\n"))
    res = load_results(
        write(
            tmp_path,
            "res.json",
            json.dumps(
                {
                    "schema": "evidence-results/0",
                    "release": "r",
                    "generated_at": "t",
                    "results": [
                        {"requirement": "R-1", "metric": "mae", "value": 1},
                        {"requirement": "R-2", "metric": "acc", "value": 1},
                    ],
                }
            ),
        )
    )
    problems = cross_check(reqs, res, [load_pack(PACK)])
    assert any("does not match" in p for p in problems)
    assert any("unknown requirement R-2" in p for p in problems)
    assert any("aia:art99" in p for p in problems)


def test_pack_needs_clauses(tmp_path):
    p = write(tmp_path, "p.toml", 'schema = "evidence-pack/0"\nid = "x"\ntitle = "t"\nstatus = "draft"\nsource = "s"\n')
    with pytest.raises(FormatError, match="no clauses"):
        load_pack(p)


def test_cli_validate(capsys, tmp_path):
    assert main(["validate", "--requirements", str(REQS), "--results", str(RESULTS), "--pack", str(PACK)]) == 0
    assert "ok: 11 requirements, 5 results, 0 tests, 1 clause pack(s)" in capsys.readouterr().out
    bad = write(tmp_path, "r.csv", HEADER + "R-1,s,m,<=,1,,1,1,1,\n")
    assert main(["validate", "--requirements", str(bad)]) == 2


def test_shipped_packs_load():
    from snoutfox.formats import load_pack, resolve_pack

    aia, cra = (load_pack(resolve_pack(name)[0]) for name in ("ai-act", "cra"))
    assert {"aia:art15", "aia:art15.4", "aia:art9.8", "aia:annex4.2"} <= aia.clause_ids()
    assert {"cra:annex1.p1.2a", "cra:annex1.p2.3", "cra:annex7.6"} <= cra.clause_ids()
    assert len(cra.clauses) == 31
    assert "aia:art10.5" not in aia.clause_ids()  # deleted by Regulation (EU) 2026/1744


def test_pack_argument_is_a_file_or_a_bundled_name(capsys):
    from snoutfox.formats import resolve_pack

    assert resolve_pack(str(PACK)) == (PACK, False)
    assert resolve_pack("cra")[1] is True
    assert main(["validate", "--requirements", str(REQS), "--pack", "no-such-pack"]) == 2
    assert "not a bundled pack (ai-act, cra, example-ai-act)" in capsys.readouterr().err


def test_missing_input_file_is_invalid_input(tmp_path, capsys):
    assert main(["check", "--requirements", str(tmp_path / "nope.csv")]) == 2
    assert main(["check", "--requirements", str(REQS), "--junit", str(tmp_path / "nope.xml")]) == 2
    assert "nope.xml: No such file or directory" in capsys.readouterr().err
