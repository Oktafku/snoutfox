"""The model is replaced by a word-count embedder, so these tests need no download."""

import csv
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest
from snoutfox_suggest import cli, model
from snoutfox_suggest.suggest import load_clauses, load_examples, rank

WORDS = ["encrypt", "login", "log", "speed"]


def embed(texts):
    v = np.array([[t.lower().count(w) for w in WORDS] for t in texts], dtype=float) + 1e-3
    return v / np.linalg.norm(v, axis=1, keepdims=True)


CLAUSES = {"x:enc": "encrypt data", "x:auth": "login control"}


def test_best_matching_clause_comes_first():
    [found] = rank(["Encrypt the backup"], CLAUSES, {}, ["speed of the fan"], embed)
    assert found[0][0] == "x:enc"


def test_examples_help_when_the_clause_text_shares_no_words():
    clauses = {"x:enc": "encrypt data", "x:rec": "speed"}
    [found] = rank(["Write a log"], clauses, {"x:rec": ["log", "log it"]}, [], embed)
    assert found[0][0] == "x:rec"


def test_requirement_closer_to_the_unrelated_examples_gets_no_suggestion():
    assert rank(["Speed is 5 m/s"], CLAUSES, {}, ["speed of the fan"], embed) == [[]]


def test_at_most_three_suggestions():
    clauses = {f"x:{i}": "encrypt data" for i in range(5)}
    [found] = rank(["encrypt"], clauses, {}, ["speed"], embed)
    assert len(found) == 3


def test_cra_examples_name_only_clauses_in_the_pack():
    clauses = load_clauses("cra")
    examples, unrelated = load_examples("cra")
    assert set(examples) == set(clauses)
    assert unrelated


def test_cra_covers_annex_i_points_and_not_the_intro_or_annex_vii():
    ids = set(load_clauses("cra"))
    assert len(ids) == 21
    assert "cra:annex1.p1.2" not in ids and "cra:annex7.6" not in ids


@pytest.fixture
def requirements(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text(
        "id,statement,impact,likelihood,change,clauses\n"
        "R1,Encrypt the backup and encrypt the disk,1,1,1,cra:annex1.p1.2e\n"
        "R2,The speed is 5,1,1,1,\n"
    )
    return p


def run(requirements, tmp_path, monkeypatch):
    monkeypatch.setattr(model, "load", lambda directory: embed)
    out = tmp_path / "review.csv"
    code = cli.main(["--requirements", str(requirements), "--out", str(out)])
    return code, out


def test_review_file_leaves_every_decision_to_a_person(requirements, tmp_path, monkeypatch):
    before = requirements.read_bytes()
    code, out = run(requirements, tmp_path, monkeypatch)
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert code == 0
    assert requirements.read_bytes() == before
    assert {r["requirement"] for r in rows} == {"R1", "R2"}
    assert all(r["decision"] == "" for r in rows)
    assert all("A person must accept or reject each one" in r["notice"] for r in rows)
    assert all(model.SHA256 in r["model"] for r in rows)
    e = next(r for r in rows if r["suggested_clause"] == "cra:annex1.p1.2e")
    assert e["already_mapped"] == "yes" and "confidentiality" in e["clause_text"]


def test_no_suggestion_does_not_read_as_no_clause(requirements, tmp_path, monkeypatch):
    _, out = run(requirements, tmp_path, monkeypatch)
    [r2] = [r for r in csv.DictReader(out.open(encoding="utf-8")) if r["requirement"] == "R2"]
    assert r2["suggested_clause"] == ""
    assert "does not mean that no clause fits" in r2["clause_text"]


def test_existing_review_file_is_not_overwritten(requirements, tmp_path, monkeypatch):
    (tmp_path / "review.csv").write_text("my decisions")
    code, out = run(requirements, tmp_path, monkeypatch)
    assert code == 2 and out.read_text() == "my decisions"


def test_missing_model_says_which_files_to_copy_in(requirements, tmp_path, capsys):
    args = ["--requirements", str(requirements), "--out", str(tmp_path / "o.csv"), "--model-dir", str(tmp_path / "m")]
    assert cli.main(args) == 2
    err = capsys.readouterr().err
    assert all(name in err for name in model.FILES)
    assert not (tmp_path / "o.csv").exists()


def test_changed_model_file_is_refused(tmp_path):
    for name in model.FILES:
        (tmp_path / name).write_text("something else")
    with pytest.raises(model.ModelError, match="SHA-256 differs"):
        model.load(tmp_path)


def test_no_module_that_can_open_a_connection_is_imported():
    code = (
        "import sys, snoutfox_suggest.cli\n"
        "bad = {'socket', '_socket', 'ssl', 'http.client', 'urllib.request', 'subprocess'} & set(sys.modules)\n"
        "print(sorted(bad))"
    )
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "[]"


def test_numpy_and_snoutfox_are_the_only_dependencies():
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert [re.split("[<>=]", d)[0] for d in project["dependencies"]] == ["numpy", "snoutfox"]


def test_words_follow_the_uncased_bert_split():
    assert model.words("Node-to-broker: caf\u00e9, 1 kHz!") == [
        "node",
        "-",
        "to",
        "-",
        "broker",
        ":",
        "cafe",
        ",",
        "1",
        "khz",
        "!",
    ]


def test_token_ids_take_the_longest_known_piece():
    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "fire": 3, "firm": 4, "##ware": 5, "##w": 6}
    assert model.token_ids("Firmware fire xyz", vocab) == [1, 4, 5, 3, 0, 2]


def test_tensors_are_read_from_the_safetensors_layout():
    header = json.dumps({"__metadata__": {}, "a": {"dtype": "F32", "shape": [1, 2], "data_offsets": [0, 8]}}).encode()
    data = len(header).to_bytes(8, "little") + header + np.array([1.5, -2], "<f4").tobytes()
    assert model.read_tensors(data)["a"].tolist() == [[1.5, -2.0]]


def own(tmp_path, monkeypatch, body):
    (tmp_path / "own_model.py").write_text(body)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delitem(sys.modules, "own_model", raising=False)
    monkeypatch.setattr(sys, "path", list(sys.path))


OWN = """
def embed(texts):
    return [[t.lower().count(w) + 0.001 for w in ("encrypt", "confidential", "speed")] for t in texts]
"""


def test_own_function_is_used_and_named_in_the_review_file(requirements, tmp_path, monkeypatch, capsys):
    own(tmp_path, monkeypatch, OWN)
    monkeypatch.setattr(model, "load", lambda directory: pytest.fail("built-in model used"))
    out = tmp_path / "review.csv"
    assert cli.main(["--requirements", str(requirements), "--out", str(out), "--embedder", "own_model:embed"]) == 0
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert any(r["suggested_clause"] == "cra:annex1.p1.2e" for r in rows if r["requirement"] == "R1")
    assert all(r["model"] == "own function own_model:embed" and r["decision"] == "" for r in rows)
    assert "receives your requirement texts" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("spec", "body", "message"),
    [
        ("own_model", OWN, "module:function"),
        ("no_such_module:embed", OWN, "no_such_module"),
        ("own_model:nope", OWN, "nope"),
        ("own_model:embed", "def embed(texts): return [[1.0, 2.0]]", "one row per text"),
        ("own_model:embed", "def embed(texts): return [[1.0], [1.0, 2.0]] * len(texts)", "one row per text"),
        ("own_model:embed", "def embed(texts): return [[float('nan'), 1.0] for t in texts]", "finite"),
        ("own_model:embed", "def embed(texts): return [[0.0, 0.0] for t in texts]", "zero"),
    ],
)
def test_unusable_own_function_is_explained(requirements, tmp_path, monkeypatch, capsys, spec, body, message):
    own(tmp_path, monkeypatch, body)
    out = tmp_path / "review.csv"
    assert cli.main(["--requirements", str(requirements), "--out", str(out), "--embedder", spec]) == 2
    assert message in capsys.readouterr().err
    assert not out.exists()


def test_error_inside_the_own_function_is_not_hidden(requirements, tmp_path, monkeypatch):
    own(tmp_path, monkeypatch, "def embed(texts): raise KeyError('their bug')")
    with pytest.raises(KeyError, match="their bug"):
        cli.main(
            ["--requirements", str(requirements), "--out", str(tmp_path / "o.csv"), "--embedder", "own_model:embed"]
        )


def test_model_dir_and_embedder_exclude_each_other(requirements, tmp_path):
    args = ["--requirements", str(requirements), "--out", str(tmp_path / "r.csv"), "--embedder", "a:b"]
    with pytest.raises(SystemExit):
        cli.main([*args, "--model-dir", str(tmp_path)])
