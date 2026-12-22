from copy import deepcopy
import errno
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
from tests import PIN


ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "06_evaluations" / "conformance" / "run.py"


def _runner_module():
    name = "conformance_runner_tests"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _candidate(tmp_path: Path, source: str) -> Path:
    script = tmp_path / "candidate with spaces.py"
    script.write_text(source, encoding="utf-8")
    return script


def _run(tmp_path: Path, source: str, *, case: str | None = None, timeout: float = 10.0):
    script = _candidate(tmp_path, source)
    command = [
        sys.executable,
        str(RUNNER),
        "--command-json",
        json.dumps([sys.executable, str(script)]),
        "--timeout-seconds",
        str(timeout),
    ]
    if case is not None:
        command.extend(["--case", case])
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=20)


def _emit_report(
    *,
    valid: bool,
    exit_code: int = 0,
    issue_codes: tuple[str, ...] = (),
    mutation: str = "",
) -> str:
    issues = [
        {"code": code, "path": "CONTEXT.md", "message": "synthetic candidate diagnostic", "rule": "binding.md#validation-issue-codes"}
        for code in issue_codes
    ]
    references = next(c for c in json.loads((RUNNER.parent / "cases.json").read_text())["cases"] if c["id"] == "hash-fixed-vector")["expected"]["references"]
    return f"""import json
import sys
command = sys.argv[1]
report = {{
    "report_version": 3,
    "command": command,
    "tool": {{"name": "fake-candidate", "version": None, "version_source": "test stub"}},
    "issues": {issues!r},
}}
if command == "validate":
    report["root"] = sys.argv[2]
    report["valid"] = {valid!r}
    report["not_judged"] = []
    report["not_judged_counts"] = {{"vorgang": 0, "definition_tree": 0}}
    report["external_references_not_verified"] = 0
    report.update(release="v0.4.0", pin="v0.4.0", preview_pin=False, judged={{"hauptprozess": 1, "teilprozess": 1, "arbeitsschritt": 2, "vorgang": 0, "versuch": 0}}, superseded=[], external_references=[], held=[], top_level_forms={{}}, protocol_citations_checked=None, workspace_judged=True, plans=[])
else:
    report["attempt"] = sys.argv[2]
    report["surfaces"] = sys.argv[3:-1]
    report["references"] = {references!r}
payload = json.dumps(report, separators=(",", ":"))
{mutation}
sys.stdout.write(payload)
sys.exit({exit_code})
"""


def _emit_raw(stdout: str, exit_code: int = 0, delay: float = 0) -> str:
    return f"""import sys, time
time.sleep({delay!r})
sys.stdout.write({stdout!r})
sys.exit({exit_code})
"""


def test_runner_accepts_valid_reports_and_nullable_tool_version(tmp_path):
    result = _run(tmp_path, _emit_report(valid=True), case="application-valid")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS application-valid" in result.stdout


def test_runner_resolves_relative_candidate_path_once_and_keeps_bare_command(tmp_path):
    runner = _runner_module()
    assert runner._resolve_candidate(["impacts", "--flag"]) == ["impacts", "--flag"]
    resolved = runner._resolve_candidate(["./sub/impacts", "--flag"])
    assert Path(resolved[0]).is_absolute() and resolved[1:] == ["--flag"]

    if os.name == "posix":
        wrapper = tmp_path / "bin" / "relative-candidate.py"
        wrapper.parent.mkdir()
        wrapper.write_text(
            f"#!{sys.executable}\n" + _emit_report(valid=True),
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        result = subprocess.run(
            [
                sys.executable,
                str(RUNNER),
                "--command-json",
                json.dumps(["./bin/relative-candidate.py"]),
                "--case",
                "application-valid",
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "PASS application-valid" in result.stdout


def test_runner_preserves_relative_symlink_candidate_without_dereferencing(tmp_path, monkeypatch):
    runner = _runner_module()
    base = tmp_path.resolve()
    target = base / "real" / "candidate.py"
    target.parent.mkdir(parents=True)
    recorded = base / "argv0.txt"
    target.write_text(
        f"#!{sys.executable}\n"
        f"from pathlib import Path\n"
        f"import sys\n"
        f"Path({str(recorded)!r}).write_text(sys.argv[0], encoding='utf-8')\n"
        + _emit_report(valid=True),
        encoding="utf-8",
    )
    link = base / ".venv" / "bin" / "candidate"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")

    monkeypatch.chdir(base)
    resolved = runner._resolve_candidate([".venv/bin/candidate", "-B"])
    assert resolved == [str(link), "-B"]
    assert Path(resolved[0]).is_symlink()
    assert Path(resolved[0]) != target
    assert Path(resolved[0]).resolve() == target

    if os.name == "posix":
        target.chmod(0o755)
        manifest, cases = runner._load_manifest()
        case = next(c for c in cases if c["id"] == "application-valid")
        exit_code = runner.run_cases([".venv/bin/candidate"], [case], manifest, timeout=10.0)
        assert exit_code == 0
        assert recorded.read_text(encoding="utf-8") == str(link)
        assert recorded.read_text(encoding="utf-8") != str(target)


def test_runner_accepts_fixed_hash_vector_report(tmp_path):
    result = _run(tmp_path, _emit_report(valid=True), case="hash-fixed-vector")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS hash-fixed-vector" in result.stdout


def test_repeat_case_runs_candidate_in_fresh_processes(tmp_path):
    source = """import json
from pathlib import Path
import sys
counter = Path(__file__).with_suffix(".count")
count = int(counter.read_text()) if counter.exists() else 0
counter.write_text(str(count + 1))
report = {
    "report_version": 3,
    "command": sys.argv[1],
    "tool": {"name": "fake-candidate", "version": "test", "version_source": "test stub"},
    "root": sys.argv[2],
    "valid": True,
    "not_judged": [], "not_judged_counts": {"vorgang": 0, "definition_tree": 0}, "external_references_not_verified": 0, "release": "v0.4.0", "pin": "v0.4.0",
        "judged": {"hauptprozess": 1, "teilprozess": 1, "arbeitsschritt": 2, "vorgang": 0, "versuch": 0}, "held": [], "protocol_citations_checked": None, "top_level_forms": {}, "superseded": [], "external_references": [], "preview_pin": False, "workspace_judged": True, "plans": [],
    "issues": [],
}
print(json.dumps(report, separators=(",", ":")))
"""
    result = _run(tmp_path, source, case="run-waiting")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 fresh processes" in result.stdout
    assert (tmp_path / "candidate with spaces.count").read_text(encoding="utf-8") == "2"


def test_always_valid_candidate_fails_invalid_case(tmp_path):
    result = _run(tmp_path, _emit_report(valid=True))

    assert result.returncode == 1
    assert "FAIL application-unresolved-route" in result.stderr


def test_always_invalid_candidate_fails_valid_case(tmp_path):
    result = _run(
        tmp_path,
        _emit_report(valid=False, exit_code=1, issue_codes=("fake.invalid",)),
    )

    assert result.returncode == 1
    assert "FAIL application-valid" in result.stderr


def test_runner_requires_exact_issue_codes(tmp_path):
    result = _run(
        tmp_path,
        _emit_report(valid=False, exit_code=1, issue_codes=("fake.invalid",)),
        case="application-unresolved-route",
    )

    assert result.returncode == 1
    assert "issue codes differ" in result.stderr


def test_runner_rejects_duplicate_diagnostic_for_original_single_issue_case(tmp_path):
    result = _run(
        tmp_path,
        _emit_report(
            valid=False,
            exit_code=1,
            issue_codes=("reference.unresolved", "reference.unresolved"),
        ),
        case="application-unresolved-route",
    )

    assert result.returncode == 1
    assert "issue codes differ" in result.stderr
    assert "reference.unresolved" in result.stderr


def test_runner_requires_exact_frozen_issue_paths(tmp_path):
    result = _run(
        tmp_path,
        _emit_report(valid=False, exit_code=1, issue_codes=("structure.level",)),
        case="application-bad-folder",
    )

    assert result.returncode == 1
    assert "issue paths differ" in result.stderr
    assert "hauptprozesse/approval/Bad Folder" in result.stderr


def test_unicode_equivalent_folder_spellings_keep_distinct_issue_occurrences(tmp_path):
    runner = _runner_module()
    _, cases = runner._load_manifest()
    case = next(
        case for case in cases
        if case["id"] == "application-unicode-equivalent-folders"
    )
    root = tmp_path / "workspace"
    root.mkdir()
    report = {
        "report_version": 3,
        "command": "validate",
        "tool": {
            "name": "candidate",
            "version": None,
            "version_source": "test fixture",
        },
        "root": str(root),
        "valid": False,
        "not_judged": [], "not_judged_counts": {"vorgang": 0, "definition_tree": 0}, "external_references_not_verified": 0, "release": "v0.4.0", "pin": "v0.4.0",
        "judged": {"hauptprozess": 1, "teilprozess": 1, "arbeitsschritt": 2, "vorgang": 0, "versuch": 0}, "held": [], "protocol_citations_checked": None, "top_level_forms": {}, "superseded": [], "external_references": [], "preview_pin": False, "workspace_judged": True, "plans": [],
        "issues": [
            {
                "code": "structure.level",
                "path": path,
                "message": "folder name is invalid", "rule": "binding.md#hauptprozess-tree-rules",
            }
            for path in case["expected_issue_paths"]
        ],
    }

    runner._check_report(report, case, root, 1)

    report["issues"].pop()
    with pytest.raises(runner.ConformanceError, match="issue paths differ"):
        runner._check_report(report, case, root, 1)


@pytest.mark.parametrize(
    ("mutation", "valid", "issue_codes", "diagnostic"),
    [
        ("payload = payload.replace('\"report_version\":3', '\"report_version\":3,\"report_version\":3', 1)", True, (), "duplicate JSON key"),
        ("payload = payload.replace('\"report_version\":3', '\"report_version\":NaN', 1)", True, (), "non-standard JSON value"),
        ('report["report_version"] = True\npayload = json.dumps(report, separators=(",", ":"))', True, (), "report_version must be integer 3"),
        ('report["issues"] = {}\npayload = json.dumps(report, separators=(",", ":"))', True, (), "issues must be an array"),
        ('report["issues"][0]["code"] = 1\npayload = json.dumps(report, separators=(",", ":"))', False, ("reference.unresolved",), "issue code, path, and message must be non-empty strings"),
        ('report["issues"][0]["path"] = 1\npayload = json.dumps(report, separators=(",", ":"))', False, ("reference.unresolved",), "issue code, path, and message must be non-empty strings"),
        ('report["issues"][0]["message"] = 1\npayload = json.dumps(report, separators=(",", ":"))', False, ("reference.unresolved",), "issue code, path, and message must be non-empty strings"),
    ],
)
def test_runner_fails_closed_on_malformed_reports(tmp_path, mutation, valid, issue_codes, diagnostic):
    case = "application-valid" if valid else "application-unresolved-route"
    source = _emit_report(
        valid=valid,
        exit_code=0 if valid else 1,
        issue_codes=issue_codes,
        mutation=mutation,
    )
    result = _run(tmp_path, source, case=case)

    assert result.returncode == 1
    assert f"FAIL {case}" in result.stderr
    assert diagnostic in result.stderr


def test_runner_fails_closed_on_inconsistent_exit_code(tmp_path):
    result = _run(tmp_path, _emit_report(valid=True, exit_code=1), case="application-valid")

    assert result.returncode == 1
    assert "process exit 1; expected 0" in result.stderr


def test_runner_fails_closed_on_timeout(tmp_path):
    result = _run(tmp_path, _emit_raw("{}", delay=2), case="application-valid", timeout=0.05)

    assert result.returncode == 1
    assert "timed out" in result.stderr


def test_runner_rejects_non_array_command_json(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            str(RUNNER),
            "--command-json",
            json.dumps({"executable": sys.executable}),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 2
    assert "non-empty array" in result.stderr


@pytest.mark.parametrize(
    "raw",
    [
        '{"corpus_version":1,"corpus_version":1}',
        '{"corpus_version":NaN}',
    ],
)
def test_manifest_loader_rejects_duplicate_keys_and_non_finite_values(tmp_path, raw):
    namespace = _runner_module()
    manifest_path = tmp_path / "cases.json"
    manifest_path.write_text(raw, encoding="utf-8")

    with pytest.raises(namespace.ConformanceError):
        namespace._load_manifest(manifest_path)


@pytest.mark.parametrize(
    ("error_number", "is_unsupported"),
    [
        (errno.EINVAL, True),
        (errno.EILSEQ, True),
        (errno.EEXIST, False),
        (errno.EACCES, False),
        (errno.EPERM, False),
        (errno.ENOSPC, False),
    ],
)
def test_invalid_filename_setup_does_not_swallow_real_setup_errors(
    tmp_path, monkeypatch, error_number, is_unsupported
):
    runner = _runner_module()
    root = tmp_path / "workspace"
    root.mkdir()
    specification = {
        "parent": "attempt/input",
        "name_hex": "ff2e747874",
        "content_hex": "666978747572650a",
    }

    def fail_open(*_args, **_kwargs):
        raise OSError(error_number, "simulated filesystem result")

    monkeypatch.setattr(runner.sys, "platform", "darwin")
    monkeypatch.setattr(runner.os, "open", fail_open)
    if is_unsupported:
        with pytest.raises(runner.UnsupportedCase):
            runner._create_invalid_utf8_file(root, specification)
    else:
        with pytest.raises(runner.ConformanceError) as raised:
            runner._create_invalid_utf8_file(root, specification)
        assert not isinstance(raised.value, runner.UnsupportedCase)

        if error_number == errno.EPERM:
            assert str(raised.value).count("simulated filesystem result") == 2


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX filename bytes")
@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_invalid_filename_eperm_with_writable_sibling(tmp_path, monkeypatch, platform):
    runner = _runner_module()
    specification = {"parent": "input", "name_hex": "ff", "content_hex": "61"}
    original_open = os.open
    probes = []

    def reject_invalid(path, *args, **kwargs):
        if os.path.basename(path) == b"\xff":
            raise OSError(errno.EPERM, "Operation not permitted")
        if isinstance(path, bytes) and os.path.basename(path).startswith(b".impacts-utf8-probe-"):
            probes.append(os.path.dirname(path))
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(runner.sys, "platform", platform)
    monkeypatch.setattr(runner.os, "open", reject_invalid)
    if platform == "darwin":
        with pytest.raises(runner.UnsupportedCase, match="valid sibling writable"):
            runner._create_invalid_utf8_file(tmp_path, specification)
        assert probes == [os.fsencode(tmp_path / "input")]
    else:
        with pytest.raises(runner.ConformanceError) as raised:
            runner._create_invalid_utf8_file(tmp_path, specification)
        assert not isinstance(raised.value, runner.UnsupportedCase)
        assert not probes
    assert not list(tmp_path.rglob(".impacts-utf8-probe-*"))


@pytest.mark.parametrize(
    ("specification", "error_number", "fail_at", "is_unsupported"),
    [
        ({"kind": "case-sensitive"}, errno.EEXIST, 2, True),
        ({"kind": "case-sensitive"}, errno.EACCES, 1, False),
        ({"kind": "path-component", "length": 256}, errno.ENAMETOOLONG, 1, True),
        ({"kind": "path-component", "length": 256}, errno.ENOSPC, 1, False),
        ({"kind": "unicode-distinct"}, errno.EINVAL, 1, True),
        ({"kind": "unicode-distinct"}, errno.EILSEQ, 1, True),
        ({"kind": "unicode-distinct"}, errno.EEXIST, 2, True),
        ({"kind": "unicode-distinct"}, errno.EACCES, 1, False),
    ],
)
def test_filesystem_probes_skip_only_specific_capability_failures(
    tmp_path, monkeypatch, specification, error_number, fail_at, is_unsupported
):
    runner = _runner_module()
    root = tmp_path / "workspace"
    root.mkdir()
    real_open = runner.os.open
    calls = 0

    def fail_probe(path, flags, mode=0o777, **kwargs):
        nonlocal calls
        calls += 1
        if calls == fail_at:
            raise OSError(error_number, "simulated filesystem result")
        return real_open(path, flags, mode, **kwargs)

    monkeypatch.setattr(runner.os, "open", fail_probe)
    if is_unsupported:
        with pytest.raises(runner.UnsupportedCase):
            runner._probe_filesystem_capability(root, specification)
    else:
        with pytest.raises(runner.ConformanceError) as raised:
            runner._probe_filesystem_capability(root, specification)
        assert not isinstance(raised.value, runner.UnsupportedCase)


def test_windows_overlong_component_einval_is_unsupported_only_on_windows(
    tmp_path, monkeypatch
):
    runner = _runner_module()
    path = tmp_path / ("p" * 256)

    def fail_open(*_args, **_kwargs):
        raise OSError(errno.EINVAL, "simulated Windows component limit")

    monkeypatch.setattr(runner.os, "open", fail_open)
    with pytest.raises(runner.UnsupportedCase):
        runner._open_probe_file(
            path,
            "256-byte path components",
            runner._path_component_probe_unsupported_errnos("win32"),
        )
    with pytest.raises(runner.ConformanceError):
        runner._open_probe_file(
            path,
            "256-byte path components",
            runner._path_component_probe_unsupported_errnos("linux"),
        )


def test_all_unsupported_selection_is_not_reported_as_pass(monkeypatch, capsys):
    runner = _runner_module()
    manifest, cases = runner._load_manifest()

    def unsupported(*_args, **_kwargs):
        raise runner.UnsupportedCase("synthetic filesystem capability limit")

    monkeypatch.setattr(runner, "_prepare_workspace", unsupported)
    case = next(case for case in cases if case["id"] == "application-valid")
    exit_code = runner.run_cases(["unused"], [case], manifest, timeout=1.0)

    assert exit_code == 3
    output = capsys.readouterr().out
    assert "UNSUPPORTED application-valid:" in output
    assert "applicable=0 passed=0 unsupported=1 failed=0 total=1" in output


def test_invalid_utf8_vorgang_fixture_is_valid_before_filename_corruption(tmp_path):
    runner = _runner_module()
    manifest, cases = runner._load_manifest()
    case = next(case for case in cases if case["id"] == "run-invalid-utf8-filename")
    clean_case = {**case, "invalid_utf8_file": None}
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner._prepare_workspace(clean_case, manifest, workspace)

    env = os.environ.copy()
    source_path = str(ROOT / "src")
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_path, env.get("PYTHONPATH", "")) if part
    )
    result = subprocess.run(
        [sys.executable, "-m", "impacts_protocol.cli", "validate", str(workspace), "--json"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["valid"] is True
    assert report["issues"] == []


def test_reference_cli_passes_full_frozen_corpus():
    env = os.environ.copy()
    source_path = str(ROOT / "src")
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (source_path, env.get("PYTHONPATH", "")) if part
    )
    result = subprocess.run(
        [sys.executable, str(RUNNER)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    summary = next(
        line for line in result.stdout.splitlines() if line.startswith("Conformance summary: ")
    )
    match = re.fullmatch(
        r"Conformance summary: applicable=(\d+) passed=(\d+) unsupported=(\d+) failed=(\d+) total=(\d+)",
        summary,
    )
    assert match is not None
    applicable, passed, unsupported, failed, total = map(int, match.groups())
    assert passed == applicable
    assert failed == 0
    expected_total = len(_runner_module()._load_manifest()[1])
    assert applicable + unsupported == total == expected_total
    assert applicable >= 1
    assert unsupported <= expected_total


def test_runner_checks_frozen_issue_explanations():
    runner = _runner_module()
    case = {"command": "validate", "expected": {
        "exit_code": 1, "valid": False, "issue_codes": ["structure.level"],
        "not_judged": []}, "expected_issue_messages": [
            "a two-digit first segment is a display prefix; the ID must omit it"]}
    report = {"report_version": 3, "command": "validate", "tool": {
        "name": "synthetic", "version": None, "version_source": "test"},
        "root": "/synthetic", "valid": False, "not_judged": [], "not_judged_counts": {"vorgang": 0, "definition_tree": 0}, "external_references_not_verified": 0, "release": "v0.4.0", "pin": "v0.4.0",
        "judged": {"hauptprozess": 1, "teilprozess": 1, "arbeitsschritt": 2, "vorgang": 0, "versuch": 0}, "held": [], "protocol_citations_checked": None, "top_level_forms": {}, "superseded": [], "external_references": [], "preview_pin": False, "workspace_judged": True, "plans": [], "issues": [{
            "code": "structure.level", "path": "24-x",
            "message": "misleading numeric prefix diagnostic", "rule": "binding.md#hauptprozess-tree-rules"}]}
    with pytest.raises(runner.ConformanceError, match="frozen explanations"):
        runner._check_report(report, case, Path("/synthetic"), 1)
    report["issues"][0]["message"] = "ID mismatch; " + case["expected_issue_messages"][0]
    runner._check_report(report, case, Path("/synthetic"), 1)


def emitted_issue_codes(source):
    """Read literal emission sites, including hash errors forwarded by the validator."""
    import ast
    codes = set()
    for path in source.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            index = 1 if name == "_add" else 0 if name in {"Issue", "HashSurfaceError", "add"} else None
            if index is not None and len(node.args) > index:
                value = node.args[index]
                # A set's .add of an ordinary string is no issue code; codes are family.name.
                if isinstance(value, ast.Constant) and isinstance(value.value, str) and (name != "add" or re.fullmatch(r"[a-z]+\.[a-z_]+", value.value)):
                    codes.add(value.value)
    return codes


def require_frozen_codes(codes, cases):
    frozen = {code for case in cases for code in case["expected"]["issue_codes"]}
    assert not codes - frozen, f"Issue codes without frozen cases: {sorted(codes - frozen)}"


def test_every_emitted_issue_code_has_a_frozen_case():
    require_frozen_codes(emitted_issue_codes(ROOT / "src/impacts_protocol"),
                         _runner_module()._load_manifest()[1])


def test_new_emission_without_frozen_case_fails(tmp_path):
    (tmp_path / "validator.py").write_text('Issue("new.code", "path", "message")')
    with pytest.raises(AssertionError, match="new.code"):
        require_frozen_codes(emitted_issue_codes(tmp_path), _runner_module()._load_manifest()[1])


@pytest.mark.parametrize("link", [{"path": "../outside", "target": "records"},
                                   {"path": "analyse", "target": "/outside"}, {}])
def test_symlink_descriptor_rejects_unsafe_or_incomplete_paths(tmp_path, link):
    runner = _runner_module()
    manifest = json.loads((ROOT / "06_evaluations/conformance/cases.json").read_text())
    manifest["cases"] = [{**manifest["cases"][0], "symlink": link}]
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    with pytest.raises(runner.ConformanceError):
        runner._load_manifest(path)


@pytest.mark.parametrize(("mutation", "diagnostic"), [
    ('report["release"] = ""', "release must be a non-empty string"),
    ('report["pin"] = 42', "pin must be a string or null"),
    ('report["judged"].pop("versuch")', "judged must contain nonnegative counts"),
    ('report["judged"]["versuch"] = True', "judged must contain nonnegative counts"),
    ('report["not_judged_counts"]["vorgang"] = 1', "not_judged_counts must match"),
    ('report["not_judged_counts"]["vorgang"] = False', "not_judged_counts must match"),
    ('report["superseded"] = [None]', "superseded must list Vorgang paths"),
    ('report["external_references"] = [{}]', "external_references must list Vorgang paths"),
    ('report["external_references"] = [{"vorgang": "vorgaenge/test/CONTEXT.md", "pointer": {"ablage": "synthetic-store"}}]', "external_references must list Vorgang paths"),
    ('report["external_references"] = [{"vorgang": "vorgaenge/test/CONTEXT.md", "pointer": "/laufpfad/1/gelesen/-1"}]', "external_references must list Vorgang paths"),
    ('report["external_references_not_verified"] = 1', "external-store list and count disagree"),
])
def test_runner_rejects_malformed_status_fields(tmp_path, mutation, diagnostic):
    source = _emit_report(valid=True, mutation=mutation + '\npayload = json.dumps(report)')
    result = _run(tmp_path, source, case="application-valid")
    assert result.returncode == 1
    assert diagnostic in result.stderr


def test_runner_rejects_empty_issue_rule(tmp_path):
    source = _emit_report(
        valid=False, exit_code=1, issue_codes=("reference.unresolved",),
        mutation='report["issues"][0]["rule"] = ""\npayload = json.dumps(report)',
    )
    result = _run(tmp_path, source, case="application-unresolved-route")
    assert result.returncode == 1
    assert "issue rule must be a non-empty Markdown anchor" in result.stderr


@pytest.mark.parametrize("case_id", ["topology-navigation-vorgang-readable", "topology-structure-vorgang-refused"])
def test_frozen_topology_finding_preserves_the_independent_case(tmp_path, case_id):
    """The historical case IDs describe v0.10. The CLI corpus freezes validation, not view policy."""
    from impacts_protocol.view import selection
    runner = _runner_module()
    manifest, cases = runner._load_manifest()
    case, = [case for case in cases if case["id"] == case_id]
    root = tmp_path / "workspace"
    root.mkdir()
    runner._prepare_workspace(case, manifest, root)
    model = selection.single_vorgang(root / "vorgaenge" / "approval-001" / "CONTEXT.md")
    assert model["issues"] == [] and model["nodes"]


@pytest.mark.parametrize("skipped,field,value,reason", [
    (True, "workspace_judged", True, "workspace_judged"),
    (True, "workspace_judged", "false", "workspace_judged"),
    (True, "top_level_forms", {"records": "Record Library"}, "top_level_forms must be empty"),
    (False, "top_level_forms", [], "top_level_forms must map folder names"),
    (False, "top_level_forms", {"records": "UnknownForm"}, "top_level_forms must map folder names"),
    (False, "top_level_forms", {"": "Record Library"}, "top_level_forms must map folder names"),
    (False, "preview_pin", True, "preview_pin"),
    (False, "preview_pin", "false", "preview_pin"),
    (False, "preview_pin", None, "preview_pin"),
    (False, "protocol_citations_checked", 0, "protocol_citations_checked"),
    (True, "plans", [{"id": "x", "path": "x", "steps": []}], "plans must be empty"),
    (False, "plans", {}, "plans must be a list"),
])
def test_validate_report_distinguishes_skipped_from_checked(skipped, field, value, reason):
    runner = _runner_module()
    release = PIN
    pin = "v0.3.31" if skipped else release
    outside = [{"path": "CONTEXT.md", "protocol": pin}] if skipped else []
    case = {"command": "validate", "expected": {
        "exit_code": 0, "valid": True, "issue_codes": [], "not_judged": outside}}
    report = {
        "report_version": 3, "command": "validate",
        "tool": {"name": "synthetic", "version": None, "version_source": "test"},
        "root": "/synthetic", "valid": True, "not_judged": outside,
        "not_judged_counts": {"vorgang": 0, "definition_tree": 0},
        "external_references_not_verified": 0, "release": release, "pin": pin, "preview_pin": False,
        "judged": {"hauptprozess": 0, "teilprozess": 0, "arbeitsschritt": 0, "vorgang": 0, "versuch": 0},
        "held": [], "protocol_citations_checked": None, "top_level_forms": {}, "superseded": [],
        "external_references": [], "workspace_judged": not skipped, "plans": [], "issues": [],
    }
    runner._check_report(report, case, Path("/synthetic"), 0)
    with pytest.raises(runner.ConformanceError, match=reason):
        runner._check_report({**report, field: value}, case, Path("/synthetic"), 0)


def _validation_example(case_id):
    runner = _runner_module()
    _, cases = runner._load_manifest()
    case = next(c for c in cases if c["id"] == case_id)
    expected = case["expected"]
    report = {
        "report_version": 3, "command": "validate",
        "tool": {"name": "synthetic", "version": None, "version_source": "test"},
        "root": "/synthetic", "valid": True, "not_judged": [],
        "not_judged_counts": {"vorgang": 0, "definition_tree": 0},
        "external_references_not_verified": 0, "release": PIN, "pin": PIN, "preview_pin": False,
        "judged": {"hauptprozess": 0, "teilprozess": 0, "arbeitsschritt": 0, "vorgang": 0, "versuch": 0},
        "held": [], "protocol_citations_checked": None, "top_level_forms": {"delivery": "Pipeline"},
        "superseded": [], "external_references": [], "workspace_judged": True, "issues": [],
    }
    report["valid"] = expected["valid"]
    report["plans"] = deepcopy(expected.get("plans", []))
    report["issues"] = [
        {"code": code, "path": case["expected_issue_paths"][i],
         "message": case["expected_issue_messages"][i], "rule": "binding.md#layout"}
        for i, code in enumerate(expected["issue_codes"])
    ]
    runner._check_report(report, case, Path("/synthetic"), expected["exit_code"])
    return runner, case, report


def test_plan_review_join_distinguishes_full_join_from_single_dependency():
    runner, case, report = _validation_example("plan-review-join")
    review = next(step for step in report["plans"][0]["steps"] if step["id"] == "review")
    review["depends_on"].reverse()
    runner._check_report(report, case, Path("/synthetic"), 0)
    for partial_deps in (["text"], ["layout"], []):
        review["depends_on"] = partial_deps
        with pytest.raises(runner.ConformanceError, match="plans"):
            runner._check_report(report, case, Path("/synthetic"), 0)


@pytest.mark.parametrize("mutation", [
    lambda plans: plans.__setitem__(0, None),
    lambda plans: plans[0]["steps"].append(None),
    lambda plans: plans[0]["steps"].append(plans[0]["steps"][0]),
    lambda plans: plans[0]["steps"][0].update(depends_on=None),
    lambda plans: plans[0]["steps"][0].update(outputs=[]),
    lambda plans: plans[0]["steps"][0].update(on_exception={"": "draft"}),
])
def test_malformed_plans_rejected_without_frozen_plan(mutation):
    runner, case, report = _validation_example("plan-review-join")
    del case["expected"]["plans"]
    mutation(report["plans"])
    with pytest.raises(runner.ConformanceError, match="plans"):
        runner._check_report(report, case, Path("/synthetic"), 0)


@pytest.mark.parametrize("field,value", [
    ("owner", "agent"), ("source", "other.md"), ("phase", "Prepare"),
    ("check", None), ("check", "Other check"), ("on_exception", None),
    ("on_exception", {}), ("outputs", None), ("outcomes", ["ready"]),
])
def test_frozen_plan_step_fields(field, value):
    runner, case, report = _validation_example("plan-handoff-outputs-outcomes")
    step = next(step for step in report["plans"][0]["steps"] if step["id"] == "decide")
    if value is None:
        del step[field]
    else:
        step[field] = value
    with pytest.raises(runner.ConformanceError, match="plans"):
        runner._check_report(report, case, Path("/synthetic"), 0)


@pytest.mark.parametrize("case_id", ["plan-dependency-cycle", "plan-context-map-leak"])
def test_invalid_plan_cannot_return_stale_plan(case_id):
    runner, case, report = _validation_example(case_id)
    report["plans"] = _validation_example("plan-review-join")[2]["plans"]
    with pytest.raises(runner.ConformanceError, match="plans"):
        runner._check_report(report, case, Path("/synthetic"), 1)


def test_swapped_issue_paths_fail_even_when_codes_match():
    runner, case, report = _validation_example("topology-link-unbracketed-spaces")
    report["issues"].reverse()
    runner._check_report(report, case, Path("/synthetic"), 1)
    first, second = report["issues"]
    first["path"], second["path"] = second["path"], first["path"]
    with pytest.raises(runner.ConformanceError, match="issue paths differ"):
        runner._check_report(report, case, Path("/synthetic"), 1)


def test_overlapping_explanations_require_distinct_issues():
    runner = _runner_module()
    case = {"expected": {"issue_codes": ["x", "x"]}, "expected_issue_paths": ["a", "a"],
            "expected_issue_messages": ["missing", "missing link"]}
    issues = [{"code": "x", "path": "a", "message": msg} for msg in ("missing link", "missing")]
    runner._check_diagnostics(issues, case)
    issues[1]["message"] = "other"
    with pytest.raises(runner.ConformanceError, match="frozen explanations"):
        runner._check_diagnostics(issues, case)


@pytest.mark.parametrize("field", ["expected_issue_paths", "expected_issue_messages"])
def test_manifest_requires_one_entry_per_issue(tmp_path, field):
    runner = _runner_module()
    manifest, cases = runner._load_manifest()
    case = next(c for c in cases if c["id"] == "topology-link-unbracketed-spaces")
    case[field].pop()
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(runner.ConformanceError, match="align with issue_codes"):
        runner._load_manifest(path)
