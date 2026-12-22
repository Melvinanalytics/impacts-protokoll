"""Public evidence must describe the tested bytes, never guessed or stale counts."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("test_evidence", ROOT / ".github/scripts/test_evidence.py")
evidence = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evidence)
SOURCE = "a" * 40
RUN = "https://github.com/example/protocol/actions/runs/123"
TAG = "v0.3.19"


def pass_line(case):
    repeat = case.get("repeat", 1)
    suffix = f" ({repeat} fresh processes)" if repeat > 1 else ""
    return f"PASS {case['id']}{suffix}"


def transcript(cases, unsupported):
    lines = []
    for case in cases:
        key = case["id"]
        lines.append(f"UNSUPPORTED {key}: {unsupported[key]}" if key in unsupported else pass_line(case))
    passed = len(cases) - len(unsupported)
    lines.append(
        f"Conformance summary: applicable={passed} passed={passed} "
        f"unsupported={len(unsupported)} failed=0 total={len(cases)}"
    )
    return "\n".join(lines)


def reports():
    interpreters = [{"report_version": 1, "source_commit": SOURCE, "run_url": RUN,
                     "run_attempt": 1, "python": version, "command": evidence.COMMAND,
                     "counts": {"tests": 25, "failures": 0, "errors": 0, "skipped": 1}}
                    for version in ("3.11.15", "3.14.6")]
    manifest, cases = evidence._corpus(ROOT)
    windows = {case["id"]: evidence.NON_POSIX for case in cases if "invalid_utf8_file" in case}
    native = [
        {
            "report_version": 1,
            "evidence_kind": "native-conformance",
            "source_commit": SOURCE,
            "tag": TAG,
            "run_url": RUN,
            "run_attempt": 1,
            "runner_os": runner_os,
            "os_platform": os_platform,
            "python_implementation": "CPython",
            "python_version": "3.12.10",
            **evidence.parse_conformance_output(transcript(cases, windows if runner_os == "Windows" else {}), ROOT),
        }
        for runner_os, os_platform in (
            ("Windows", "Windows-2025ServerDatacenter-10.0.26100-SP0"),
            ("macOS", "macOS-15.0-arm64-arm-64bit"),
        )
    ]
    assert native[0]["corpus_sha256"] == evidence.hashlib.sha256(manifest).hexdigest()
    return interpreters + native


def test_capture_whitelists_aggregate_counts_without_leaking_junit(tmp_path, monkeypatch):
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuites><testsuite tests="25" failures="0" errors="0" skipped="1" '
                   'hostname="private-host"><testcase name="private-name"><skipped/></testcase>'
                   + '<testcase/>' * 24 + '</testsuite></testsuites>')
    monkeypatch.setattr(evidence.platform, "python_version", lambda: "3.11.15")
    result = evidence.capture(xml, SOURCE, RUN, 1)
    assert result == reports()[0]
    assert "private" not in json.dumps(result)


def test_notes_preserve_generated_body_are_idempotent_and_support_publish_retry():
    draft = {"tag_name": TAG, "draft": True, "body": "## What's Changed\nExisting notes.\n"}
    patch = evidence.release_patch(draft, reports(), SOURCE, RUN, 2, TAG)
    assert patch["tag_name"] == TAG
    assert patch["body"].startswith(draft["body"])
    assert "| 3.14.6 | 24 | 1 | 0 | 0 |" in patch["body"]
    assert "include subtests" in patch["body"]
    assert "build attempt 1" in patch["body"]
    assert "### Windows and macOS conformance evidence" in patch["body"]
    assert "Windows-2025ServerDatacenter-10.0.26100-SP0" in patch["body"]
    assert "CPython 3.12.10" in patch["body"]
    assert "Corpus SHA-256" in patch["body"]
    assert "independent verification" in patch["body"]
    _, corpus_cases = evidence._corpus(ROOT)
    assert f"| {len(corpus_cases)} | {len(corpus_cases)} | 0 | none |" in patch["body"]
    assert evidence.release_patch({"draft": True, **patch}, reports(), SOURCE, RUN, 2, TAG) == patch


@pytest.mark.parametrize("change", [
    {"source_commit": "b" * 40}, {"run_url": RUN + "4"}, {"run_attempt": 3},
    {"python": "3.12.1"}, {"command": "pytest smoke"}, {"report_version": True},
    {"counts": {"tests": 25, "failures": 1, "errors": 0, "skipped": 1}},
    {"counts": {"tests": 25, "failures": 0, "errors": 1, "skipped": 1}},
    {"counts": {"tests": 1, "failures": 0, "errors": 0, "skipped": 1}},
    {"counts": {"tests": -1, "failures": 0, "errors": 0, "skipped": 0}},
    {"counts": {"tests": True, "failures": 0, "errors": 0, "skipped": 0}},
])
def test_notes_reject_unmatched_or_unsuccessful_evidence(change):
    values = reports()
    values[0].update(change)
    with pytest.raises(ValueError):
        evidence.release_patch({"tag_name": TAG, "draft": True}, values, SOURCE, RUN, 2, TAG)


@pytest.mark.parametrize("kind", ["missing", "duplicate", "mixed-attempts"])
def test_both_interpreters_must_be_tested_in_one_build(kind):
    values = reports()
    if kind == "missing":
        values.pop()
    elif kind == "duplicate":
        values[1] = copy.deepcopy(values[0])
    else:
        values[1]["run_attempt"] = 2
    with pytest.raises(ValueError):
        evidence.release_patch({"tag_name": TAG, "draft": True}, values, SOURCE, RUN, 2, TAG)


def test_release_notes_reject_missing_or_duplicate_native_reports():
    values = reports()
    with pytest.raises(ValueError, match="Windows and macOS"):
        evidence.release_patch({"tag_name": TAG, "draft": True}, values[:3], SOURCE, RUN, 2, TAG)
    duplicate = values[:3] + [copy.deepcopy(values[2])]
    with pytest.raises(ValueError, match="Windows and macOS"):
        evidence.release_patch({"tag_name": TAG, "draft": True}, duplicate, SOURCE, RUN, 2, TAG)


@pytest.mark.parametrize("change", [
    {"source_commit": "b" * 40}, {"tag": "v0.3.18"}, {"run_url": RUN + "4"},
    {"run_attempt": 3}, {"runner_os": "Linux"}, {"python_version": "3.11.15"},
    {"corpus_sha256": "b" * 64}, {"corpus_count": 1}, {"passed": 1},
    {"unsupported": 0}, {"failed": 1}, {"unsupported_cases": [{"id": "fake", "reason": "unsupported"}]},
])
def test_native_reports_reject_stale_or_inconsistent_evidence(change):
    values = reports()
    values[2].update(change)
    with pytest.raises(ValueError):
        evidence.release_patch({"tag_name": TAG, "draft": True}, values, SOURCE, RUN, 2, TAG)


def test_native_report_rejects_unsupported_case_that_corpus_does_not_mark_portable():
    values = reports()
    report = values[3]
    report["passed"] -= 1
    report["unsupported"] = 1
    report["unsupported_cases"] = [{"id": "application-valid", "reason": "host is not POSIX; arbitrary filename bytes are unavailable"}]
    with pytest.raises(ValueError, match="unknown or duplicate"):
        evidence.release_patch({"tag_name": TAG, "draft": True}, values, SOURCE, RUN, 2, TAG)


def test_dynamic_corpus_summary_keeps_unsupported_ids_and_reasons():
    _, cases = evidence._corpus(ROOT)
    eligible = next(case["id"] for case in cases if "invalid_utf8_file" in case)
    text = transcript(cases, {eligible: evidence.NON_POSIX})
    result = evidence.parse_conformance_output(text, ROOT)
    assert result["corpus_count"] == len(cases)
    assert result["passed"] == len(cases) - 1
    assert result["unsupported_cases"] == [{"id": eligible, "reason": "host is not POSIX; arbitrary filename bytes are unavailable"}]


@pytest.mark.parametrize("kind,capability,detail", [
    ("case-sensitive", "case-sensitive paths", "File exists"),
    ("path-component", "256-byte path components", "Filename too long"),
    ("unicode-distinct", "distinct Unicode spellings", "Illegal byte sequence"),
])
def test_probe_reasons_are_capability_specific(kind, capability, detail):
    _, cases = evidence._corpus(ROOT)
    case = next(c for c in cases if c.get("filesystem_probe", {}).get("kind") == kind)
    prefix = f"filesystem lacks {capability} capability"
    reason = f"{prefix} ({detail})"
    result = evidence.parse_conformance_output(transcript(cases, {case["id"]: reason}), ROOT)
    assert result["unsupported_cases"] == [{"id": case["id"], "reason": reason}]
    assert not evidence._unsupported_reason_allowed(case, f"{prefix} (Permission denied)")


@pytest.mark.parametrize("detail", ["No space left on device", "Permission denied", "Operation not permitted"])
def test_invalid_bytes_cannot_mask_host_errors(detail):
    _, cases = evidence._corpus(ROOT)
    key = next(c["id"] for c in cases if "invalid_utf8_file" in c)
    text = transcript(cases, {key: f"filesystem rejects non-UTF-8 filename ({detail})"})
    with pytest.raises(ValueError, match="portability boundary"):
        evidence.parse_conformance_output(text, ROOT)


def test_macos_accepts_verified_sibling_and_symlink_exclusions():
    _, cases = evidence._corpus(ROOT)
    key = next(c["id"] for c in cases if "invalid_utf8_file" in c)
    text = transcript(cases, {
        key: "filesystem rejects non-UTF-8 filename (Operation not permitted; valid sibling writable)",
        "w6-symlink": "host cannot create fixture symlinks",
    })
    report = reports()[3]
    report.update(evidence.parse_conformance_output(text, ROOT))
    evidence.validate_native(report, SOURCE, RUN, TAG, ROOT)


@pytest.mark.parametrize("index", [2, 3])
def test_non_posix_exclusions_must_match_runner(index):
    windows, macos = reports()[2:]
    report = windows if index == 2 else macos
    other = macos if index == 2 else windows
    report.update({key: other[key] for key in ("passed", "unsupported", "unsupported_cases")})
    with pytest.raises(ValueError, match="non-POSIX"):
        evidence.validate_native(report, SOURCE, RUN, TAG, ROOT)


@pytest.mark.parametrize("suffix", ["", " (3 fresh processes)"])
def test_repeated_pass_requires_exact_count(suffix):
    _, cases = evidence._corpus(ROOT)
    text = transcript(cases, {}).replace("PASS run-waiting (2 fresh processes)", "PASS run-waiting" + suffix)
    with pytest.raises(ValueError, match="repeat count"):
        evidence.parse_conformance_output(text, ROOT)


@pytest.mark.parametrize("children", [
    "", "<testcase/>" * 2, "<testcase><failure/></testcase>",
    "<testcase><error/></testcase>", "<testcase><skipped/></testcase>",
])
def test_capture_rejects_contradictory_children(tmp_path, monkeypatch, children):
    monkeypatch.setattr(evidence.platform, "python_version", lambda: "3.11.15")
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuites><testsuite tests="1" failures="0" errors="0" skipped="0">'
                   + children + '</testsuite></testsuites>')
    with pytest.raises(ValueError, match="JUnit"):
        evidence.capture(xml, SOURCE, RUN, 1)


def test_capture_counts_subtests_without_extra_testcases(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence.platform, "python_version", lambda: "3.11.15")
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuites><testsuite tests="5" failures="0" errors="0" skipped="0">'
                   + '<testcase/>' * 3 + '</testsuite></testsuites>')
    assert evidence.capture(xml, SOURCE, RUN, 1)["counts"]["tests"] == 5


@pytest.mark.parametrize("mutate", ["missing", "duplicate", "unknown", "failed-summary", "bad-reason"])
def test_native_output_rejects_missing_duplicate_or_inconsistent_case_results(mutate):
    _, cases = evidence._corpus(ROOT)
    lines = [pass_line(case) for case in cases]
    passed_count = len(cases)
    unsupported_count = 0
    if mutate == "missing":
        lines.pop(0)
        passed_count -= 1
    elif mutate == "duplicate":
        lines.append(lines[0])
    elif mutate == "unknown":
        lines[0] = "PASS ghost-case"
    elif mutate == "bad-reason":
        eligible = next(case["id"] for case in cases if "invalid_utf8_file" in case)
        index = lines.index(f"PASS {eligible}")
        lines[index] = f"UNSUPPORTED {eligible}: permission denied"
        passed_count -= 1
        unsupported_count = 1
    failed = 1 if mutate == "failed-summary" else 0
    lines.append(
        f"Conformance summary: applicable={passed_count} passed={passed_count} "
        f"unsupported={unsupported_count} failed={failed} total={len(cases)}"
    )
    with pytest.raises(ValueError):
        evidence.parse_conformance_output("\n".join(lines), ROOT)


@pytest.mark.parametrize("draft", [
    {"draft": False}, {"draft": True, "body": evidence.START},
    {"draft": True, "body": evidence.END + evidence.START},
])
def test_published_or_ambiguous_notes_are_not_overwritten(draft):
    with pytest.raises(ValueError):
        evidence.release_patch({"tag_name": TAG, **draft}, reports(), SOURCE, RUN, 1, TAG)


def test_notes_reject_a_draft_attached_to_a_different_tag():
    with pytest.raises(ValueError, match="draft tag"):
        evidence.release_patch(
            {"tag_name": "untagged-48312c7106a2a0522ebc", "draft": True},
            reports(), SOURCE, RUN, 2, TAG,
        )


def test_native_reports_allow_earlier_attempt_on_same_run_but_reject_future_attempt():
    values = reports()
    # Python 3.11 and 3.14 ran on build attempt 2; Windows/macOS native succeeded on attempt 1.
    values[0]["run_attempt"] = 2
    values[1]["run_attempt"] = 2
    patch = evidence.release_patch(
        {"tag_name": TAG, "draft": True, "body": "## Notes\n"},
        values, SOURCE, RUN, 2, TAG, ROOT,
    )
    assert "build attempt 2" in patch["body"]
    assert "| Windows (attempt 1) |" in patch["body"]
    assert "| macOS (attempt 1) |" in patch["body"]

    # Native attempt newer than build attempt must fail closed.
    values[2]["run_attempt"] = 3
    with pytest.raises(ValueError, match="later workflow attempt"):
        evidence.release_patch(
            {"tag_name": TAG, "draft": True}, values, SOURCE, RUN, 3, TAG, ROOT,
        )


def test_current_release_scope_is_included_in_actual_workflow_body_and_retry():
    tag = "v0.4.0"
    values = reports()
    for report in values:
        if "tag" in report:
            report["tag"] = tag
    patch = evidence.release_patch({"tag_name": tag, "draft": True, "body": "Generated changes."},
                                   values, SOURCE, RUN, 2, tag, ROOT)
    assert "](https://github.com/example/protocol/blob/v0.4.0/README.md#breaking-changes-from-v03)" in patch["body"]
    assert "](README.md#" not in patch["body"]
    assert "not judged" in patch["body"]
    assert "Astra" not in patch["body"] and "All 24" not in patch["body"]
    assert evidence.release_patch({"draft": True, **patch}, values, SOURCE, RUN, 2, tag, ROOT) == patch


def test_v0131_release_body_rebases_all_repo_relative_links_and_preserves_code(tmp_path):
    tag = "v0.13.1"
    values = reports()
    for report in values:
        if "tag" in report:
            report["tag"] = tag
    patch = evidence.release_patch(
        {"tag_name": tag, "draft": True, "body": "Generated changes."},
        values, SOURCE, RUN, 1, tag, ROOT,
    )
    body = patch["body"]
    scope_start = "<!-- impacts-release-scope:start -->"
    scope_end = "<!-- impacts-release-scope:end -->"
    scope = body[body.index(scope_start) + len(scope_start) : body.index(scope_end)]
    import re
    targets = re.findall(r"\[[^\]]+\]\(([^)]+)\)", scope)
    assert len(targets) == 15
    assert all(t.startswith("https://github.com/example/protocol/blob/v0.13.1/") for t in targets)

    # Synthetic check for directory links, titles, external/fragment links, inline code, and fenced code.
    (tmp_path / "dir").mkdir()
    sample = (
        "See [File](sub/../a.md#sec \"Title\"), [Dir](dir), [DirSlash](dir/), "
        "[`CodeLabel`](a.md#x), [Web](https://example.invalid/x), [Mail](mailto:a@b.invalid), "
        "[Local](#here), `[Inline](a.md)`.\n\n"
        "```markdown\n[Fenced](a.md)\n```\n"
        "~~~\n[Tilde](a.md)\n~~~\n"
    )
    rebased = evidence.rebase_markdown_links(sample, tmp_path, "https://github.com/o/r", "v1.2.3")
    assert '[File](https://github.com/o/r/blob/v1.2.3/a.md#sec "Title")' in rebased
    assert "[Dir](https://github.com/o/r/tree/v1.2.3/dir)" in rebased
    assert "[DirSlash](https://github.com/o/r/tree/v1.2.3/dir)" in rebased
    assert "[`CodeLabel`](https://github.com/o/r/blob/v1.2.3/a.md#x)" in rebased
    assert "[Web](https://example.invalid/x)" in rebased
    assert "[Mail](mailto:a@b.invalid)" in rebased
    assert "[Local](#here)" in rebased
    assert "`[Inline](a.md)`" in rebased
    assert "[Fenced](a.md)" in rebased
    assert "[Tilde](a.md)" in rebased


def test_ambiguous_release_scope_markers_block_workflow_body():
    tag = "v0.4.0"
    values = reports()
    for report in values:
        if "tag" in report:
            report["tag"] = tag
    with pytest.raises(ValueError, match="release scope"):
        evidence.release_patch({"tag_name": tag, "draft": True,
                                "body": "<!-- impacts-release-scope:start -->"}, values, SOURCE, RUN, 2, tag, ROOT)
