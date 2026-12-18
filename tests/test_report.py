import json
import re
from pathlib import Path

from snoutfox.cli import main
from snoutfox.report import REPORT_SCHEMA, diff

ROOT = Path(__file__).resolve().parents[1]
RM = ROOT / "examples/rm-export"
BASE = [
    "check",
    "--requirements",
    str(RM / "requirements-export.csv"),
    "--mapping",
    str(RM / "mapping.toml"),
    "--junit",
    str(RM / "junit.xml"),
    "--pack",
    "example-ai-act",
]


def run(tmp_path, results_value, release, previous=None):
    res = tmp_path / f"res-{release}.json"
    res.write_text(
        json.dumps(
            {
                "schema": "evidence-results/0",
                "release": release,
                "generated_at": "2026-12-16T12:00:00Z",
                "commit": "abc1234",
                "results": [{"requirement": "SRS-101", "metric": "latency_p99_ms", "value": results_value}],
            }
        )
    )
    args = BASE + ["--results", str(res), "--report-dir", str(tmp_path / "out")]
    args += ["--previous", str(previous)] if previous else []
    code = main(args)
    out = tmp_path / "out"
    return (
        code,
        json.loads((out / f"evidence-{release}.json").read_text()),
        (out / f"evidence-{release}.md").read_text(),
    )


def test_report_contents(tmp_path):
    code, rep, md = run(tmp_path, 84, "1.0.0")
    assert code == 1
    assert rep["schema"] == REPORT_SCHEMA and rep["release"] == "1.0.0" and rep["commit"] == "abc1234"
    assert rep["summary"] == {"pass": 1, "fail": 1, "no result": 0, "untested": 1}
    assert rep["gaps"] == ["SRS-102", "SRS-103"]
    roles = [i["role"] for i in rep["inputs"]]
    assert roles == ["requirements", "mapping", "results", "junit", "pack"]
    assert all(len(i["sha256"]) == 64 for i in rep["inputs"])
    assert rep["inputs"][-1]["path"] == "bundled:example-ai-act"
    art15 = next(c for c in rep["clauses"] if c["id"] == "aia:art15")
    assert [q["id"] for q in art15["requirements"]] == ["SRS-101", "SRS-102"]
    assert rep["diff"] is None
    for heading in (
        "# Evidence report: 1.0.0",
        "## Gaps, highest risk first",
        "## All requirements",
        "## Clause coverage",
        "## Provenance",
        "not legal advice",
    ):
        assert heading in md
    assert "latency_p99_ms <= 100 | Control loop period is 100 ms | 84" in md


def test_diff_between_releases(tmp_path):
    _, first, _ = run(tmp_path, 84, "1.0.0")
    code, second, md = run(tmp_path, 130, "1.1.0", previous=tmp_path / "out/evidence-1.0.0.json")
    assert second["diff"]["previous_release"] == "1.0.0"
    assert second["diff"]["changed"] == [
        {"id": "SRS-101", "from": "pass", "to": "fail", "value_from": 84.0, "value_to": 130.0}
    ]
    assert "## Changes since 1.0.0" in md and "SRS-101: pass → fail" in md


def test_diff_added_and_removed():
    prev = {"release": "a", "requirements": [{"id": "X", "status": "pass", "value": None}]}
    cur = {"requirements": [{"id": "Y", "status": "pass", "value": None}]}
    d = diff(prev, cur)
    assert (d["added"], d["removed"], d["changed"]) == (["Y"], ["X"], [])


def test_previous_must_be_a_report(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"schema": "evidence-results/0"}')
    assert main(BASE + ["--report-dir", str(tmp_path), "--previous", str(bad)]) == 2
    assert main(BASE + ["--previous", str(bad)]) == 2
    assert "needs --report-dir" in capsys.readouterr().err


def test_markdown_escapes_pipes(tmp_path):
    reqs = tmp_path / "r.csv"
    reqs.write_text("id,statement,impact,likelihood,change\nR-1,a | b,1,1,1\n")
    main(["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "o")])
    md = (tmp_path / "o/evidence-unversioned.md").read_text()
    assert "a \\| b" in md


def test_requirements_by_component(tmp_path):
    tel = ROOT / "examples/telemetry"
    out = tmp_path / "out"
    code = main(
        [
            "check",
            "--requirements",
            str(tel / "requirements.csv"),
            "--results",
            str(tel / "real/results-speed-mph.json"),
            "--report-dir",
            str(out),
        ]
    )
    assert code == 1
    rep = json.loads(next(out.glob("*.json")).read_text())
    mon2 = next(q for q in rep["requirements"] if q["id"] == "REQ-MON-02")
    assert mon2["components"] == ["Speed signal"]
    md = next(out.glob("*.md")).read_text()
    assert "## Requirements by component" in md and "```mermaid" in md
    assert '("REQ-MON-02"):::gap' in md
    assert (
        "| Speed signal | REQ-DQ-02 (pass), REQ-DQ-04 (pass), REQ-DQ-05 (pass), "
        "REQ-MON-01 (pass), REQ-MON-02 (fail) | 1 |" in md
    )


def test_no_component_section_without_components(tmp_path):
    _, _, md = run(tmp_path, 84, "1.0.0")
    assert "Requirements by component" not in md


def test_html_report_is_self_contained(tmp_path):
    run(tmp_path, 84, "1.0.0")
    run(tmp_path, 130, "1.1.0", previous=tmp_path / "out/evidence-1.0.0.json")
    html = (tmp_path / "out/evidence-1.1.0.html").read_text()
    for part in (
        "<title>Evidence report: 1.1.0</title>",
        "Release 1.1.0",
        "open gap",
        "Gaps, highest risk first",
        'Changes since <span class="v">1.0.0</span>',
        "All requirements",
        "Clause coverage",
        "not legal advice",
        "Provenance",
        "bundled:example-ai-act",
        "prefers-color-scheme:dark",
        'id="theme-dark"',
        "@media print",
        "Snoutfox, powered by",
    ):
        assert part in html, part
    # nothing is fetched: no scripts, stylesheets, images, frames, fonts or CSS imports
    for fetch in ("<script", "<link", "<img", "<iframe", "src=", "url(", "@import"):
        assert fetch not in html, fetch
    bar = html.split('<div class="sbar">', 1)[1].split("</div>", 1)[0]
    assert re.findall(r'class="(\w+)"', bar) == ["untested", "fail", "fail"]  # fails at the right end


def test_html_escapes_input_text(tmp_path):
    reqs = tmp_path / "r.csv"
    reqs.write_text('id,statement,impact,likelihood,change\nR-1,"<script>x</script> & co",1,1,1\n')
    main(["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "o")])
    html = (tmp_path / "o/evidence-unversioned.html").read_text()
    assert "&lt;script&gt;x&lt;/script&gt; &amp; co" in html and "<script>" not in html
