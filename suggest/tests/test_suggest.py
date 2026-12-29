"""The model is replaced by a word-count embedder or by a small one with made-up weights: no test needs a download."""

import csv
import hashlib
import json
import math
import re
import runpy
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest
from snoutfox_suggest import cli, model, suggest
from snoutfox_suggest.pieces import Piece, from_notes, from_tests, readable
from snoutfox_suggest.suggest import closest, load_clauses, load_examples

from snoutfox.junit import load_junit

ROOT = Path(__file__).parents[1]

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


def test_at_most_three_pieces_per_clause_and_equal_ones_in_their_order():
    pieces = [f"{word} {n}" for n in range(20) for word in ("speed", "encrypt")]
    assert near(pieces)["x:enc"] == ["encrypt 0", "encrypt 1", "encrypt 2"]


def test_score_is_the_cosine_to_the_average_of_wording_and_examples():
    rows = {"clause": [1, 0], "example": [0, 1], "piece": [1, 0], "unrelated": [0, 1]}

    def embed(texts):
        return np.array([rows[t] for t in texts])

    found = closest({"x:1": "clause"}, ["piece"], [False], {"x:1": ["example"]}, ["unrelated"], embed)
    assert found == {"x:1": [(0, pytest.approx(math.cos(math.radians(45))))]}


def test_no_pieces_leaves_every_clause_empty():
    assert near([]) == {"x:enc": [], "x:auth": []}


def test_loose_piece_is_offered_only_for_its_two_closest_clauses():
    clauses = {"x:enc": "encrypt", "x:auth": "encrypt login", "x:rec": "encrypt login log log log"}
    strict, relaxed = (near(["encrypt", "fan speed"], clauses, loose=v) for v in (True, False))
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
        '<testcase classname="t.Store" name="[aes]"/>'
        "</testsuite>"
    )
    return p


def run(tmp_path, monkeypatch, *args):
    monkeypatch.setattr(model, "load", {model.DEFAULT_DIR: embed}.__getitem__)  # no test here names a folder
    monkeypatch.setattr(cli, "load_examples", lambda pack: ({}, ["speed of the fan"]))
    out = tmp_path / "review.csv"
    code = cli.main([*map(str, args), "--out", str(out)])
    return code, out


def rows(out):
    return {r["clause"]: r for r in csv.DictReader(out.open(encoding="utf-8"))}


ANSWER = "answer (covered by ... / does not apply because ... / to do)"
ENC = "cra:annex1.p1.2e"
NOTICE = (
    "Suggestions only, from text similarity. A person must answer each row. They can be wrong or miss a better match. "
    "Informative, not legal advice."
)


def test_a_tool_export_gives_this_review_file_and_summary(tmp_path, monkeypatch, capsys):
    export, mapping = tmp_path / "export.csv", tmp_path / "mapping.toml"
    export.write_text(
        "Key,Text,Law\nK-1,Encrypt the log,\nK-2,Encrypt the backup,\nK-3,The fan has one speed,cra:annex1.p1.2a\n"
    )
    mapping.write_text(
        '[columns]\nid = "Key"\nstatement = "Text"\nclauses = "Law"\n'
        "[defaults]\nimpact = 1\nlikelihood = 1\nchange = 1\n"
    )
    _, out = run(tmp_path, monkeypatch, "--requirements", export, "--mapping", mapping)
    table = {row[0]: row for row in csv.reader(out.open(encoding="utf-8"))}
    assert ",".join(table["clause"]) == f"clause,clause_text,closest_1,closest_2,closest_3,{ANSWER},notice,model"
    assert table[ENC] == [
        ENC,
        "(e) protect the confidentiality of stored, transmitted or otherwise processed data, personal or other, such "
        "as by encrypting relevant data at rest or in transit by state of the art mechanisms, and by using other "
        "technical means;",
        "requirement K-2: Encrypt the backup (1.00)",
        "requirement K-1: Encrypt the log (0.71)",  # one of its two counted words fits: the cosine of 45 degrees
        "",
        "",
        NOTICE,
        "all-MiniLM-L6-v2 sha256:53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db",
    ]
    assert capsys.readouterr().out == (
        f"wrote {out}: 20 of 21 clauses open, compared with 3 requirements, tests and notes\n{NOTICE}\n"
    )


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
    assert "requirement R-1" in offered and "t.R-1" not in offered and "t.Store::test_encryptEncrypt" in offered


def test_only_passed_tests_with_words_in_their_name_are_compared(junit):
    tests = from_tests(load_junit(junit, {"R-1"}), {"R-1"})
    assert tests == [Piece("test t.Store::test_encryptEncrypt", "encrypt encrypt", loose=True)]


def test_a_note_has_at_least_three_words(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("Security notes\nWe encrypt backups\n")
    assert from_notes(notes) == [Piece("notes.txt line 2", "We encrypt backups", loose=True)]


@pytest.mark.parametrize(
    ("content", "message"),
    [(None, "No such file or directory: 'notes.txt'"), ("Złoty\n".encode("cp1250"), "'utf-8' codec can't decode")],
)
def test_notes_that_cannot_be_read_are_an_error_message(tmp_path, monkeypatch, capsys, content, message):
    monkeypatch.chdir(tmp_path)
    if content:
        Path("notes.txt").write_bytes(content)
    assert cli.main(["--notes", "notes.txt", "--out", "review.csv"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("invalid: ") and message in err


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
    ("args", "message"),
    [
        ([], "arguments are required: --out"),
        (["--out", "o.csv", "--pack", "ai-act"], "--pack: invalid choice: 'ai-act'"),
    ],
)
def test_out_is_required_and_cra_is_the_only_pack(args, message, capsys):
    with pytest.raises(SystemExit):
        cli.main(["--notes", "notes.txt", *args])
    assert message in capsys.readouterr().err


def test_help_has_the_notice_too(monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "500")  # else the lines are cut
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    assert out.startswith("usage: snoutfox-suggest ") and NOTICE in out


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("t.TestLogin::test_wrongPassword[tls-1.3]", "wrong password"),
        ("gateway::wm_sec_12::failed_logins_are_logged", "failed logins are logged"),
        ("com.acme.LoginTest::rejectsWrongPassword()", "rejects wrong password"),
        ("com.acme.LoginTest::rejectsWrongPassword(String)", "rejects wrong password"),
        ("t::tls13Handshake-with_test_key", "tls13 handshake with test key"),
    ],
)
def test_test_names_become_words(name, text):
    assert readable(name) == text


def test_existing_review_file_is_not_overwritten(requirements, tmp_path, monkeypatch, capsys):
    (tmp_path / "review.csv").write_text("my answers")
    code, out = run(tmp_path, monkeypatch, "--requirements", requirements)
    assert code == 2 and out.read_text() == "my answers"
    assert capsys.readouterr().err == f"invalid: {out} already exists and may hold answers; choose another name\n"


def test_error_text_from_the_input_is_no_command_in_a_log(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("id,statement,impact,likelihood,change\n##vso[task.setvariable variable=a]1,s,x,1,1\n")
    assert cli.main(["--requirements", str(bad), "--out", str(tmp_path / "o.csv")]) == 2
    assert "## vso[task.setvariable" in capsys.readouterr().err


def test_missing_model_says_which_files_to_copy_in(requirements, tmp_path, capsys):
    args = ["--requirements", str(requirements), "--out", str(tmp_path / "o.csv"), "--model-dir", str(tmp_path / "m")]
    assert cli.main(args) == 2
    err = capsys.readouterr().err
    assert f"no model.safetensors in {tmp_path / 'm'}. Download these files yourself and copy them there: " in err
    links = re.findall(r"\((https://huggingface\.co/.+?)\)", (ROOT / "README.md").read_text(encoding="utf-8"))
    assert re.findall(r"https://\S+", err) == links and len(links) == 2
    assert not (tmp_path / "o.csv").exists()


def test_the_default_folder_stays_where_people_have_put_the_model():
    assert model.DEFAULT_DIR == Path.home() / ".cache" / "snoutfox-suggest" / "1110a243fdf4"


@pytest.mark.parametrize("name", ["model.safetensors", "vocab.txt"])
def test_changed_model_file_is_refused(small_model, name):
    with (small_model / name).open("ab") as f:
        f.write(b"!")
    with pytest.raises(model.ModelError) as error:
        model.load(small_model)
    assert str(error.value) == f"{small_model / name} is not the expected file (SHA-256 differs)"


def test_no_module_that_can_open_a_connection_is_imported():
    code = (
        "import sys\n"
        "before = set(sys.modules)  # coverage itself brings socket\n"
        "import snoutfox_suggest.cli\n"
        "bad = {'socket', '_socket', 'ssl', 'http.client', 'urllib.request', 'subprocess'}\n"
        "print(sorted(bad & (set(sys.modules) - before)))"
    )
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert run.stdout.strip() == "[]"


def test_numpy_and_snoutfox_are_the_only_dependencies():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("TLS\t1.3\nand\u00a0(„a+b”) §5$ Łódź ½", "tls 1 . 3 and ( „ a + b ” ) § 5 $ łodz ½"),
        ("a\0b\ac\u200bd\ufffde", "abcde"),  # characters without a shape, and the mark of one that was lost
        ("a\u3400b\u4dbfc\u4e00d\u9fffe\ufa0ef", "a \u3400 b \u4dbf c \u4e00 d \u9fff e \ufa0e f"),  # Chinese
    ],
)
def test_words_are_those_of_the_official_tokenizer(text, expected):
    assert " ".join(model.words(text)) == expected  # from tokenizers 0.22.1 by Hugging Face


def test_token_ids_take_the_longest_known_piece():
    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "fire": 3, "firm": 4, "##ware": 5, "##w": 6, "##d": 7}
    assert model.token_ids("Firmware fire xyz", vocab) == [1, 4, 5, 3, 0, 2]
    assert model.token_ids("fired firmx", vocab) == [1, 3, 7, 0, 2]


def test_a_long_word_is_unknown_and_a_long_text_is_cut():
    vocab = {"[UNK]": 0, "[CLS]": 1, "[SEP]": 2, "a": 3, "##a": 4}
    assert model.token_ids("a" * 100, vocab) == [1, 3, *[4] * 99, 2]
    assert model.token_ids("a" * 101, vocab) == [1, 0, 2]
    assert model.token_ids("a " * 300, vocab) == [1, *[3] * 254, 2]


def test_tensors_are_read_from_the_safetensors_layout():
    header = json.dumps({"__metadata__": {}, "a": {"dtype": "F32", "shape": [1, 2], "data_offsets": [0, 8]}}).encode()
    data = len(header).to_bytes(8, "little") + header + np.array([1.5, -2], "<f4").tobytes()
    assert model.read_tensors(data)["a"].tolist() == [[1.5, -2.0]]


VOCAB = ["[UNK]", "[CLS]", "[SEP]", "log", "every", "##in", "fire"]


@pytest.fixture
def small_model(tmp_path, monkeypatch):
    """Both model files, with every layer of the real model, but few words, short rows and made-up weights."""
    row, inner = 24, 8
    layer = {
        "attention.self.query": (row, row),
        "attention.self.key": (row, row),
        "attention.self.value": (row, row),
        "attention.output.dense": (row, row),
        "attention.output.LayerNorm": (row,),
        "intermediate.dense": (inner, row),
        "output.dense": (row, inner),
        "output.LayerNorm": (row,),
    }
    shapes = {f"encoder.layer.{n}.{name}.weight": shape for n in range(6) for name, shape in layer.items()}
    shapes["embeddings.LayerNorm.weight"] = (row,)
    shapes |= {name.replace("weight", "bias"): shape[:1] for name, shape in shapes.items()}
    for kind, rows in (("word", len(VOCAB)), ("position", 9), ("token_type", 2)):
        shapes[f"embeddings.{kind}_embeddings.weight"] = (rows, row)
    header, values = {"embeddings.position_ids": {"dtype": "I64", "shape": [1], "data_offsets": [0, 8]}}, bytes(8)
    for n, (name, shape) in enumerate(shapes.items()):
        weights = np.sin(np.arange(math.prod(shape)) ** 2 * 0.7 + n) * (0.1 if name.endswith("bias") else 1)
        header[name] = {"dtype": "F32", "shape": shape, "data_offsets": [len(values), len(values) + 4 * weights.size]}
        values += weights.astype("<f4").tobytes()
    head = json.dumps(header).encode()
    files = {
        "model.safetensors": len(head).to_bytes(8, "little") + head + values,
        "vocab.txt": "\n".join(VOCAB).encode(),
    }
    folder = tmp_path / "model"
    folder.mkdir()
    for name, data in files.items():
        (folder / name).write_bytes(data)
    monkeypatch.setattr(model, "FILES", {name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    return folder


def test_the_model_gives_the_same_rows_as_hugging_faces_bert(small_model):
    rows = model.load(small_model)(["Log every login", "Fire!"])
    # From FlaxBertModel (transformers 4.46.3, in 64 bits) with these weights: the average over all tokens, at length 1
    expected = [
        [-0.031685, -0.072802, -0.162355, -0.013041, 0.108577],
        [0.051328, -0.209812, -0.075363, -0.037127, 0.419580],
    ]
    assert rows.shape == (2, 24) and np.abs(rows[:, :5] - expected).max() < 1e-5
    assert np.abs(np.linalg.norm(rows, axis=1) - 1).max() < 1e-6


def test_gelu_is_as_exact_as_its_comment_says():
    x = np.linspace(-6, 6, 1201)
    exact = [v / 2 * (1 + math.erf(v / math.sqrt(2))) for v in x]
    assert (np.abs(model._gelu(x) - exact) <= np.abs(x) / 2 * 1.5e-7 + 1e-15).all()


def own(tmp_path, monkeypatch, body):
    (tmp_path / "own_model.py").write_text(body)
    installed = tmp_path / "installed"
    installed.mkdir()
    (installed / "own_model.py").write_text("")  # the one in the current folder comes first
    monkeypatch.chdir(tmp_path)
    monkeypatch.delitem(sys.modules, "own_model", raising=False)
    monkeypatch.setattr(sys, "path", [str(installed), *sys.path])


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
    assert "your function own_model:embed receives the texts of your requirements" in capsys.readouterr().err


def test_rows_of_an_own_function_get_length_1(tmp_path, monkeypatch):
    own(tmp_path, monkeypatch, "def embed(texts): return [[3, 4], [0, 2]]")
    assert model.load_own("own_model:embed")(["a", "b"]).tolist() == [[0.6, 0.8], [0.0, 1.0]]


ONE_ROW = "own_model:embed must return one row per text, all of the same length"
NO_LENGTH = "own_model:embed returned a row that is not finite or is all zero"


@pytest.mark.parametrize(
    ("spec", "body", "message"),
    [
        ("own_model", OWN, "--embedder must be module:function, got 'own_model'"),
        (":embed", OWN, "--embedder must be module:function, got ':embed'"),
        ("no_such_module:embed", OWN, "cannot load no_such_module:embed: No module named 'no_such_module'"),
        ("own_model:nope", OWN, "cannot load own_model:nope: module 'own_model' has no attribute 'nope'"),
        ("own_model:embed", "def embed(texts): return [[1.0, 2.0]]", ONE_ROW),
        ("own_model:embed", "def embed(texts): return [1.0] * len(texts)", ONE_ROW),
        ("own_model:embed", "def embed(texts): return [['an answer']] * len(texts)", ONE_ROW),
        ("own_model:embed", "def embed(texts): return [[1.0], [1.0, 2.0]] * len(texts)", ONE_ROW),
        ("own_model:embed", "def embed(texts): return [[float('nan'), 1.0] for t in texts]", NO_LENGTH),
        ("own_model:embed", "def embed(texts): return [[0.0, 0.0] for t in texts]", NO_LENGTH),
    ],
)
def test_unusable_own_function_is_explained(requirements, tmp_path, monkeypatch, capsys, spec, body, message):
    own(tmp_path, monkeypatch, body)
    out = tmp_path / "review.csv"
    assert cli.main(["--requirements", str(requirements), "--out", str(out), "--embedder", spec]) == 2
    assert f"invalid: {message}\n" in capsys.readouterr().err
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


def test_the_command_finds_an_own_function_in_the_current_folder(requirements, tmp_path):
    (tmp_path / "own_model.py").write_text(OWN)
    (tmp_path / "notes.txt").write_text("We encrypt every backup")
    # With -P, Python itself doesn't look in the current folder, as for the installed command. The other options stop
    # the program where it leaves the encoding of a text file to the system: on Windows that isn't UTF-8
    command = [sys.executable, "-P", "-X", "warn_default_encoding", "-W", "error::EncodingWarning"]
    command += ["-m", "snoutfox_suggest.cli", "--requirements", "r.csv", "--notes", "notes.txt", "--out", "review.csv"]
    codes = [subprocess.run([*command, "--embedder", "own_model:embed"], cwd=tmp_path).returncode for _ in range(2)]
    assert codes == [0, 2]  # the second time, the review file is there already
    assert "requirement R-1" in rows(tmp_path / "review.csv")[ENC]["closest_1"]


def test_evaluate_counts_how_often_a_clause_finds_its_own_example(tmp_path):
    """The function knows the clause of each example, but takes the first four clauses for one, and one unrelated
    example for the last clause."""
    (tmp_path / "own_model.py").write_text("""
from snoutfox_suggest.suggest import load_clauses, load_examples

clauses, (examples, unrelated) = load_clauses("cra"), load_examples("cra")
group = {text: 0 for text in unrelated} | {unrelated[1]: 20}
for n, clause in enumerate(clauses):
    group |= {text: max(n, 3) for text in (clauses[clause], *examples[clause])}


def embed(texts):
    return [[float(group[text] == n) for n in range(21)] for text in texts]
""")
    command = [sys.executable, str(ROOT / "evaluate.py"), "--embedder", "own_model:embed"]
    done = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, check=True)
    # 21 clauses with 8 examples each. Of the four, one has its own example first, and one doesn't have it among three.
    # Nothing is closer to a clause than the unrelated example, so no test or note is offered
    assert done.stdout.splitlines() == [
        "matched as requirements: own example first for 144 of 168, among the three for 160",
        "matched as tests and notes: own example first for 0 of 168, among the three for 0",
    ]


@pytest.mark.parametrize(("args", "folder"), [([], model.DEFAULT_DIR), (["--model-dir", "m"], Path("m"))])
def test_evaluate_never_gives_away_what_is_to_be_found(monkeypatch, args, folder):
    calls = []

    def spy(clauses, pieces, loose, examples, unrelated, embed):
        calls.append((pieces, loose, [t for group in examples.values() for t in group], unrelated))
        return closest(clauses, pieces, loose, examples, unrelated, embed)

    monkeypatch.setattr(suggest, "closest", spy)
    monkeypatch.setattr(model, "load", {folder: embed}.__getitem__)
    monkeypatch.setattr(sys, "argv", ["evaluate.py", *args])
    runpy.run_path(str(ROOT / "evaluate.py"))
    assert len(calls) == 16  # each of the 8 examples per clause once as a requirement and once as a test or note
    for pieces, loose, examples, unrelated in calls:
        assert not {*pieces} & {*examples, *unrelated}
        assert (len(pieces), len(loose), len(examples), len(unrelated)) == (21 + 12, 21 + 12, 21 * 7, 12)
