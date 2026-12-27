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
from snoutfox_suggest.pieces import readable
from snoutfox_suggest.suggest import closest, load_clauses, load_examples

WORDS = ["encrypt", "login", "log", "speed"]


def embed(texts):
    v = np.array([[t.lower().count(w) for w in WORDS] for t in texts], dtype=float) + 1e-3
    return v / np.linalg.norm(v, axis=1, keepdims=True)


CLAUSES = {"x:enc": "encrypt data", "x:auth": "login control"}


def near(pieces, clauses=CLAUSES, examples=None, unrelated=("speed of the fan",), loose=False):
    found = closest(clauses, pieces, [loose] * len(pieces), examples or {}, unrelated, embed)
    return {c: [pieces[i] for i, _ in hits] for c, hits in found.items()}


def test_closest_piece_comes_first_for_each_clause():
    found = near(["Users login", "Encrypt the backup", "Speed is 5"])
    assert found["x:enc"][0] == "Encrypt the backup" and found["x:auth"][0] == "Users login"


def test_examples_help_when_the_clause_text_shares_no_words():
    clauses = {"x:enc": "encrypt data", "x:rec": "record events"}
    assert near(["Write a log"], clauses, {"x:rec": ["log", "log it"]})["x:rec"] == ["Write a log"]


def test_piece_closer_to_the_unrelated_examples_is_left_out():
    assert near(["Speed is 5 m/s"]) == {"x:enc": [], "x:auth": []}


def test_at_most_three_pieces_per_clause():
    assert len(near(["encrypt a", "encrypt b", "encrypt c", "encrypt d"])["x:enc"]) == 3


def test_no_pieces_leaves_every_clause_empty():
    assert near([]) == {"x:enc": [], "x:auth": []}


def test_loose_piece_is_offered_only_for_its_two_closest_clauses():
    clauses = {"x:enc": "encrypt", "x:auth": "encrypt login", "x:rec": "encrypt login log log log"}
    strict, relaxed = (near(["encrypt"], clauses, loose=v) for v in (True, False))
    assert [c for c, hits in strict.items() if hits] == ["x:enc", "x:auth"]
    assert all(relaxed.values())


def test_loose_piece_must_beat_every_unrelated_example():
    piece = ["encrypt speed"]
    unrelated = ["encrypt encrypt speed", "speed", "speed", "speed"]
    assert near(piece, unrelated=unrelated, loose=False)["x:enc"] == []
    assert near(["encrypt encrypt speed speed speed login"], unrelated=unrelated, loose=True)["x:auth"] == []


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
        "R-1,Encrypt the backup and encrypt the disk,1,1,1,\n"
        "R2,Users login with a password,1,1,1,cra:annex1.p1.2d\n"
    )
    return p


@pytest.fixture
def junit(tmp_path):
    p = tmp_path / "junit.xml"
    p.write_text(
        "<testsuite>"
        '<testcase classname="t.Store" name="test_encryptEncrypt[aes]"/>'
        '<testcase classname="t.Store" name="test_encryptEncrypt[des]"/>'
        '<testcase classname="t.Store" name="test_encrypt_failing"><failure/></testcase>'
        '<testcase classname="t.R-1" name="test_encrypt_backup"/>'
        "</testsuite>"
    )
    return p


def run(tmp_path, monkeypatch, *args):
    monkeypatch.setattr(model, "load", lambda directory: embed)
    monkeypatch.setattr(cli, "load_examples", lambda pack: ({}, ["speed of the fan"]))
    out = tmp_path / "review.csv"
    code = cli.main([*map(str, args), "--out", str(out)])
    return code, out


def rows(out):
    return {r["clause"]: r for r in csv.DictReader(out.open(encoding="utf-8"))}


ANSWER = "answer (covered by ... / does not apply because ... / to do)"
ENC = "cra:annex1.p1.2e"


def test_only_clauses_that_no_requirement_names_are_listed(requirements, tmp_path, monkeypatch):
    before = requirements.read_bytes()
    code, out = run(tmp_path, monkeypatch, "--requirements", requirements)
    assert code == 0
    assert set(rows(out)) == set(load_clauses("cra")) - {"cra:annex1.p1.2d"}
    assert requirements.read_bytes() == before


def test_every_answer_is_left_to_a_person(requirements, tmp_path, monkeypatch):
    _, out = run(tmp_path, monkeypatch, "--requirements", requirements)
    found = rows(out)
    assert found[ENC]["closest_1"].startswith("requirement R-1: Encrypt the backup and encrypt the disk (")
    assert "confidentiality" in found[ENC]["clause_text"]
    assert all(r[ANSWER] == "" and "A person must answer each row" in r["notice"] for r in found.values())
    assert all(model.SHA256 in r["model"] for r in found.values())


def test_clause_without_a_match_does_not_read_as_not_covered(tmp_path, monkeypatch):
    notes = tmp_path / "notes.txt"
    notes.write_text("speed speed speed\n")
    _, out = run(tmp_path, monkeypatch, "--notes", notes)
    assert all("does not mean that nothing covers it" in r["closest_1"] for r in rows(out).values())


def test_tests_alone_are_enough_and_failed_tests_are_not_offered(junit, tmp_path, monkeypatch):
    code, out = run(tmp_path, monkeypatch, "--junit", junit)
    found = rows(out)
    assert code == 0 and len(found) == 21
    offered = [found[ENC][f"closest_{n}"] for n in (1, 2, 3)]
    assert sum(o.startswith("test t.Store::test_encryptEncrypt: encrypt encrypt (") for o in offered) == 1
    assert not any("failing" in o for o in offered)


def test_test_that_names_a_listed_requirement_is_not_offered_again(junit, requirements, tmp_path, monkeypatch):
    _, out = run(tmp_path, monkeypatch, "--requirements", requirements, "--junit", junit)
    offered = " ".join(rows(out)[ENC][f"closest_{n}"] for n in (1, 2, 3))
    assert "requirement R-1" in offered and "t.R-1" not in offered


def test_notes_give_their_line_number(tmp_path, monkeypatch):
    notes = tmp_path / "notes.txt"
    notes.write_text("Security\n\n  We encrypt encrypt everything  \n")
    _, out = run(tmp_path, monkeypatch, "--notes", notes)
    assert rows(out)[ENC]["closest_1"].startswith("notes.txt line 3: We encrypt encrypt everything (")


def test_at_least_one_input_is_needed(tmp_path, capsys):
    with pytest.raises(SystemExit):
        cli.main(["--out", str(tmp_path / "o.csv")])
    assert "at least one of" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("t.TestLogin::test_wrongPassword[tls-1.3]", "wrong password"),
        ("gateway::wm_sec_12::failed_logins_are_logged", "failed logins are logged"),
        ("com.acme.LoginTest::rejectsWrongPassword()", "rejects wrong password"),
    ],
)
def test_test_names_become_words(name, text):
    assert readable(name) == text


def test_existing_review_file_is_not_overwritten(requirements, tmp_path, monkeypatch):
    (tmp_path / "review.csv").write_text("my answers")
    code, out = run(tmp_path, monkeypatch, "--requirements", requirements)
    assert code == 2 and out.read_text() == "my answers"


def test_error_text_from_the_input_is_no_command_in_a_log(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("id,statement,impact,likelihood,change\n##vso[task.setvariable variable=a]1,s,x,1,1\n")
    assert cli.main(["--requirements", str(bad), "--out", str(tmp_path / "o.csv")]) == 2
    assert "## vso[task.setvariable" in capsys.readouterr().err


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
    assert "requirement R-1" in rows(out)[ENC]["closest_1"]
    assert all(r["model"] == "own function own_model:embed" and r[ANSWER] == "" for r in rows(out).values())
    assert "receives the texts of your requirements" in capsys.readouterr().err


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
