"""Command line: `validate` checks the input files, `check` judges them and writes the report, `clauses` lists IDs,
`scan` finds tests that only look like a pass, and `recheck` compares a report with its input files."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from .formats import (
    FormatError,
    cross_check,
    load_links,
    load_mapping,
    load_pack,
    load_requirements,
    load_results,
    resolve_pack,
)
from .judge import GAPS, PASS, UNTESTED, judge, ranked_gaps
from .junit import NotJUnit, apply_links, find_junit, load_junit, look_alikes, unlinked_failures
from .recheck import SINGLE, compare_pages, differences, find_inputs, load_report
from .report import (
    build_report,
    link_in_checkout,
    load_previous,
    render_comment,
    requirement_changes,
    tool_version,
    write_report,
)

KNOWN_LIMITS = "https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#passed-failed-not-run"


def _say(text: str, file=None) -> None:
    """Print one line. CI services read `::x` at the start of a line and `##[x]`, `##vso[x]` or `##teamcity[x]` anywhere
    as commands. A terminal does the same with control characters."""
    line = re.sub(r"##(?=\w*\[)", "## ", re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", " ".join(text.splitlines())))
    print(re.sub(r"^(\s*)::", r"\1: :", line), file=file)


def _load(args: argparse.Namespace):
    """Load and cross-check all inputs.

    Returns (reqs, results, packs, tests, pack files), or None after printing problems."""
    if args.links and not args.junit:
        _say("invalid: --links needs --junit", file=sys.stderr)
        return None
    try:
        mapping = load_mapping(args.mapping) if args.mapping else None
        reqs = load_requirements(args.requirements, mapping)
        results = load_results(args.results) if args.results else None
        pack_files = list(dict.fromkeys(resolve_pack(p) for p in args.pack))  # each pack once
        packs = [load_pack(path) for path, _ in pack_files]
        links = load_links(args.links) if args.links else {}
        args.junit = find_junit(args.junit)
        tests = [t for j in args.junit for t in load_junit(j, {r.id for r in reqs})]
    except FormatError as e:
        _say(f"invalid: {e.path}", file=sys.stderr)
        for p in e.problems:
            _say(f"  - {p}", file=sys.stderr)
        return None
    problems = cross_check(reqs, results, packs)
    known = {r.id for r in reqs}
    problems += [f"links file: unknown requirement {i}" for i in links if i not in known]
    tests, unmatched = apply_links(tests, {i: names for i, names in links.items() if i in known})
    problems += unmatched
    unknown: dict[str, list[str]] = {}  # requirement ID -> tests that name it
    for t in tests:
        for i in {*t.requirements} - known:
            unknown.setdefault(i, []).append(t.name)
    problems += [f"{len(n)} test(s) name unknown requirement {i}, first: {n[0]}" for i, n in sorted(unknown.items())]
    if problems:
        _say("invalid: files do not agree", file=sys.stderr)
        for p in problems:
            _say(f"  - {p}", file=sys.stderr)
        return None
    return reqs, results, packs, tests, pack_files


def _validate(args: argparse.Namespace) -> int:
    loaded = _load(args)
    if loaded is None:
        return 2
    reqs, results, packs, tests, _ = loaded
    n_res = len(results.results) if results else 0
    _say(f"ok: {len(reqs)} requirements, {n_res} results, {len(tests)} tests, {len(packs)} clause pack(s)")
    return 0


def _check(args: argparse.Namespace) -> int:
    loaded = _load(args)
    if loaded is None:
        return 2
    reqs, results, packs, tests, pack_files = loaded
    if args.previous and not args.report_dir:
        _say("invalid: --previous needs --report-dir", file=sys.stderr)
        return 2
    if args.pr_comment and not args.report_dir:
        _say("invalid: --pr-comment needs --report-dir", file=sys.stderr)
        return 2
    if args.fail_on_requirement_change and not args.previous:
        _say("invalid: --fail-on-requirement-change needs --previous", file=sys.stderr)
        return 2
    for output in (args.report_dir, args.pr_comment):
        if output and (link := link_in_checkout(output)):
            _say(f"invalid: {output}: {link} is a link, and someone else's branch can bring one.", file=sys.stderr)
            _say(f"If it is yours, use {os.path.realpath(output)} instead", file=sys.stderr)
            return 2
    for name in ("release", "commit"):
        given, stated = getattr(args, name), getattr(results, name, None)
        if given and stated and given != stated:
            _say(f"invalid: --{name} says {given}, the results file says {stated}", file=sys.stderr)
            return 2
    verdicts = judge(reqs, results, tests)
    loose = unlinked_failures(tests)
    touched: dict[str, list[str]] = {}
    if args.report_dir:
        try:
            previous = load_previous(args.previous) if args.previous else None
        except FormatError as e:
            _say(f"invalid: {e.path}: {'; '.join(e.problems)}", file=sys.stderr)
            return 2
        files = [("requirements", args.requirements)]
        files += [("mapping", args.mapping)] if args.mapping else []
        files += [("results", args.results)] if args.results else []
        files += [("links", args.links)] if args.links else []
        files += [("junit", j) for j in args.junit]
        inputs = [(role, str(f), Path(f)) for role, f in files]
        inputs += [("pack", f"bundled:{path.stem}" if bundled else str(path), path) for path, bundled in pack_files]
        names = [t.name for t in loose]
        report = build_report(verdicts, results, packs, inputs, previous, args.release, args.commit, names)
        touched = requirement_changes(report["diff"]) if report["diff"] else {}
        for path in write_report(report, args.report_dir):
            _say(f"wrote {path}")
        if args.pr_comment:
            Path(args.pr_comment).write_text(render_comment(report), encoding="utf-8")
    counts = {s: sum(v.status == s for v in verdicts) for s in ("pass", *GAPS)}
    _say(", ".join(f"{n} {s}" for s, n in counts.items()))
    gaps = ranked_gaps(verdicts)
    if gaps:
        print()
        _say("Gaps, highest risk first:")
        for v in gaps:
            _say(f"  {v.requirement.risk:>2}  {v.status:<9}  {v.requirement.id}: {v.reason}")
            for t in v.tests:
                if t.outcome == "failed" or t.note:
                    what = {"failed": "failed test", "skipped": "not run", "passed": "passed test"}[t.outcome]
                    _say(f"      {what}: {t.name}" + (f": {t.note}" if t.note else ""))
    passed = [v for v in verdicts if v.status == PASS]
    noted = [f"{v.requirement.id}: {t.name}: {t.note}" for v in passed for t in v.tests if t.note]
    noted += [f"{v.requirement.id}: {n} linked test(s) count as not run" for v in passed if (n := v.tests_not_run)]
    if noted:
        print()
        _say("Passed, with a note, for a person to look at:")
        for line in noted:
            _say(f"  {line}")
    if loose:
        print()
        _say(f"{len(loose)} failed test(s) are linked to no requirement, so they change no verdict:")
        for t in loose:
            _say(f"  {t.name}" + (f": {t.note}" if t.note else ""))
    if tests and counts[UNTESTED] and not any(t.requirements for t in tests):
        print()
        _say(f"None of the {len(tests)} tests read is linked to a requirement. The first one is {tests[0].name!r}.")
        _say("Put the requirement ID in the test's name, use @pytest.mark.req (needs snoutfox where the tests run),")
        _say("or list the test names in a links file (--links). An ID that is only a number, a plain word, or one")
        _say("letter and a number needs one of the last two.")
    untested = {v.requirement.id for v in verdicts if v.status == UNTESTED}
    unclear = [group for group in look_alikes(r.id for r in reqs) if untested & {*group}]
    if tests and unclear:
        print()
        _say("A test's name can't tell these IDs apart, because capital letters, '-' and '_' make no difference there.")
        _say("So a passed test doesn't count for any of them. Use @pytest.mark.req or a links file (--links):")
        for group in unclear:
            _say(f"  {', '.join(group)}")
    if touched:
        print()
        _say("Requirements changed or removed since the previous report, for a person to check:")
        for i, what in touched.items():
            _say(f"  {i}: {', '.join(what)}")
    return 1 if gaps or (touched and args.fail_on_requirement_change) else 0


def _scan(args: argparse.Namespace) -> int:
    read, other = {}, []
    try:
        for f in find_junit(args.paths, "path"):
            try:
                read[f] = load_junit(f, set())
            except NotJUnit as e:
                other.append(e)
        if not read:
            raise other[0]
    except FormatError as e:
        _say(f"invalid: {e}", file=sys.stderr)
        return 2
    found = [(f, t) for f, tests in read.items() for t in tests]
    counts = [sum(t.outcome == o for _, t in found) for o in ("passed", "failed", "skipped")]
    _say("{} test(s) in {} file(s): {} passed, {} failed, {} not run".format(len(found), len(read), *counts))
    if other:
        _say(f"{len(other)} other file(s) left out, first: {other[0]}")
    what = {"failed": "failed test", "skipped": "not run"}
    listed = [f"{f}: no test in this file" for f, tests in read.items() if not tests]
    listed += [f"{f}: {what[t.outcome]}: {t.name}: {t.note}" for f, t in found if t.looks_fine and t.outcome in what]
    noted = [f"{f}: {t.name}: {t.note}" for f, t in found if t.outcome == "passed" and t.note]
    print()
    _say("Look fine in the results, but are not a pass:" if listed else "Found no test that only looks like a pass.")
    for line in listed:
        _say(f"  {line}")
    if noted:
        print()
        _say("Passed, with a note, for a person to look at:")
        for line in noted:
            _say(f"  {line}")
    print()
    _say(f"Some such tests can't be told from a real pass in a result file. The cases we know: {KNOWN_LIMITS}")
    return 1 if listed else 0


def _judge_again(report: dict, files: list[Path]) -> tuple[dict, list[str]] | None:
    """The report that its input files give now, and what they can't confirm. None after printing problems."""
    given = {role: None for role in SINGLE} | {"junit": [], "pack": []}
    for i, file in zip(report["inputs"], files):
        if i["role"] in SINGLE:
            given[i["role"]] = str(file)
        else:
            given[i["role"]].append(str(file))
    loaded = _load(argparse.Namespace(**given))
    if loaded is None:
        return None
    reqs, results, packs, tests, _ = loaded
    inputs = [(i["role"], i["path"], file) for i, file in zip(report["inputs"], files)]
    release, commit = report.get("release"), report.get("commit")  # the results file wins, if it has them
    loose = [t.name for t in unlinked_failures(tests)]
    again = build_report(judge(reqs, results, tests), results, packs, inputs, None, release, commit, loose)
    unsaid = ["date"] if results else ["date", "release"]
    unsaid += ["commit"] if commit and not (results and results.commit) else []
    unsaid += ["comparison with an earlier report"] if report.get("diff") else []
    return again, unsaid


def _same(what: str, detail: str, problems: list[str]) -> bool:
    _say(f"not the same {what}:" if problems else f"same {what}: {detail}")
    for p in problems:
        _say(f"  {p}")
    return not problems


def _recheck(args: argparse.Namespace) -> int:
    path = Path(args.report)
    try:
        report = load_report(path)
        files, problems = find_inputs(report, Path(args.folder))
        wrote, this = report["tool"]["version"], tool_version()
        n = len(files)
        if wrote != this:
            what = "its reasons, test lists, clause list, bundled packs and pages"
            _say(f"Snoutfox {wrote} wrote this report and this is {this}, so {what} are not compared.")
            n -= sum(i["path"].startswith("bundled:") for i in report["inputs"])
        if not _same("files", f"{n} of {n}, by SHA-256", problems):
            return 1
        judged = _judge_again(report, files)
        if judged is None:
            return 2
        again, unsaid = judged
        counts = ", ".join(f"{n} {s}" for s, n in again["summary"].items())
        same = _same("requirements and verdicts", counts, differences(report, again))
        if same and wrote == this and (pages := compare_pages(path, report)):
            same = _same("pages", ", ".join(pages), [name for name in pages if not pages[name]])
    except FormatError as e:
        _say(f"invalid: {e}", file=sys.stderr)
        return 2
    if same:
        _say(f"not checked, because the files don't say it: {', '.join(unsaid)}")
    return 0 if same else 1


def _clauses(args: argparse.Namespace) -> int:
    try:
        pack = load_pack(resolve_pack(args.pack)[0])
    except FormatError as e:
        _say(f"invalid: {e.path}: {'; '.join(e.problems)}", file=sys.stderr)
        return 2
    _say(f"{pack.title} ({pack.status}). Informative, not legal advice.")
    for c in pack.clauses:
        _say(f"{pack.id}:{c.id}  {c.ref}: {c.title}")
        if c.text:
            _say(f"    {c.text}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="snoutfox")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_text in (
        ("validate", _validate, "check the input files against the formats"),
        ("check", _check, "judge requirements against results and tests; exit 1 on any gap"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--requirements", required=True)
        p.add_argument("--mapping", help="column mapping (TOML) for a tool export")
        p.add_argument("--results", help="metric results (JSON)")
        p.add_argument(
            "--junit",
            action="extend",
            nargs="+",
            default=[],
            help="JUnit XML: files, folders or patterns such as 'reports/*.xml'; repeatable",
        )
        p.add_argument("--links", help="links file (TOML): requirement IDs and the names of their tests")
        p.add_argument(
            "--pack",
            action="append",
            default=[],
            help="clause pack: a TOML file or a bundled pack (ai-act, cra, example-ai-act); repeatable",
        )
        if name == "check":
            p.add_argument(
                "--report-dir",
                help="write evidence-<release>.json, .md and .html here, with the pack cra also .cra.html",
            )
            p.add_argument("--release", help="release name for the report, if there is no results file")
            p.add_argument("--commit", help="commit for the report, if the results file has none")
            p.add_argument("--previous", help="earlier report JSON to diff against (needs --report-dir)")
            p.add_argument("--pr-comment", help="write what changed since --previous here, as short Markdown")
            p.add_argument(
                "--fail-on-requirement-change",
                action="store_true",
                help="also exit 1 when a requirement in --previous was changed or removed",
            )
        p.set_defaults(func=func)
    p = sub.add_parser("scan", help="list tests that only look like a pass; needs no requirements; exit 1 on any")
    p.add_argument("paths", nargs="+", help="JUnit XML: files, folders or patterns such as 'reports/*.xml'")
    p.set_defaults(func=_scan)
    p = sub.add_parser("recheck", help="confirm that a report fits its input files; exit 1 if it does not")
    p.add_argument("report", help="the report as JSON, evidence-<release>.json")
    p.add_argument("folder", nargs="?", default=".", help="where its input files are, also in subfolders (default: .)")
    p.set_defaults(func=_recheck)
    p = sub.add_parser("clauses", help="list the clause IDs of a pack, for the requirements' clauses column")
    p.add_argument("pack", help="a TOML file or a bundled pack (ai-act, cra, example-ai-act)")
    p.set_defaults(func=_clauses)
    for stream in (sys.stdout, sys.stderr):  # a Windows console or log can't show every character
        stream.reconfigure(errors="backslashreplace")
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except OSError as e:  # missing or unreadable file: invalid input (exit 2), not a gap (exit 1)
        path = e.filename2 or e.filename  # the first one if a file can't be moved there; neither if the disk is full
        _say(f"invalid: {path}: {e.strerror}" if path else f"invalid: {e.strerror}", file=sys.stderr)
        return 2
    except UnicodeEncodeError as e:  # a file name or argument with a byte that is not UTF-8
        text = e.object[: e.end].split()[-1].strip("`")
        _say(f"invalid: a file name or argument is not UTF-8: {text!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
