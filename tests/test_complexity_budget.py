from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest
import yaml

from impacts_protocol.io import load_yaml_strict


ROOT = Path(__file__).resolve().parents[1]
CHECK_PATH = ROOT / "06_evaluations" / "complexity-budget" / "check.py"
BUDGET_PATH = ROOT / "06_evaluations" / "complexity-budget" / "budget.yaml"


def _check_module():
    spec = spec_from_file_location("impacts_complexity_budget", CHECK_PATH)
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_target_budget_is_five_five_fifteen():
    budget = load_yaml_strict(BUDGET_PATH.read_text(encoding="utf-8"))
    assert budget["version"] == 4
    assert budget["limits"] == {
        "root_dirs": 5,
        "protocol_schemas": 5,
        "max_total_required_fields_per_schema": 15,
    }
    assert budget["approvals"] == []
    assert budget["initial_release"] == {
        "tag": "v0.2.0",
        "approved_by": "human:melvin",
        "reason": "Human-confirmed V1 boundary for initial public V0.2 release",
        "limits": {
            "root_dirs": 5,
            "protocol_schemas": 5,
            "max_total_required_fields_per_schema": 15,
        },
    }


def test_repository_stays_within_target_budget():
    check = _check_module()
    with redirect_stdout(StringIO()) as output:
        exit_code = check.main()
    assert exit_code == 0, output.getvalue()
    assert "baseline   " in output.getvalue()


def test_required_counter_includes_nested_contracts():
    check = _check_module()
    assert check._required_count(
        {"required": ["root"], "properties": {"root": {"required": ["a", "b"]}}}
    ) == 3


def test_hypothesis_cache_is_ignored_but_untracked_root_directory_counts(tmp_path):
    check = _check_module()
    (tmp_path / ".hypothesis").mkdir()
    (tmp_path / "dist").mkdir()
    (tmp_path / ".venv").mkdir()
    (tmp_path / "user-created-untracked").mkdir()
    check.REPO = tmp_path

    measured = check.measure()

    assert measured["root_dirs"] == 1
    assert measured["root_dir_names"] == ["user-created-untracked"]


def test_budget_rejects_nonhuman_attribution():
    check = _check_module()
    with TemporaryDirectory() as directory:
        budget_path = Path(directory) / "budget.yaml"
        budget = load_yaml_strict(BUDGET_PATH.read_text(encoding="utf-8"))
        budget["approvals"] = [
            {
                "field": "root_dirs",
                "from": 5,
                "to": 6,
                "approved_by": "agent:codex",
                "reason": "self approval",
            }
        ]
        budget_path.write_text(yaml.safe_dump(budget), encoding="utf-8")
        check.BUDGET = budget_path
        with redirect_stdout(StringIO()) as output:
            exit_code = check.main()
    assert exit_code == 1
    assert "approved_by human:<id>" in output.getvalue()


def test_budget_rejects_duplicate_keys():
    check = _check_module()
    with TemporaryDirectory() as directory:
        budget_path = Path(directory) / "budget.yaml"
        source = BUDGET_PATH.read_text(encoding="utf-8")
        limits = (
            "limits:\n"
            "  root_dirs: 5\n"
            "  protocol_schemas: 5\n"
            "  max_total_required_fields_per_schema: 15\n"
        )
        assert source.count(limits) == 1
        budget_path.write_text(source.replace(limits, limits + limits, 1), encoding="utf-8")
        check.BUDGET = budget_path
        with redirect_stdout(StringIO()) as output:
            exit_code = check.main()

    assert exit_code == 1
    assert "duplicate key" in output.getvalue()


def test_joint_budget_and_fallback_increase_cannot_bypass_release_tag():
    check = _check_module()
    with TemporaryDirectory() as directory:
        temporary_root = Path(directory)
        history = temporary_root / "history"
        baseline_budget = history / "06_evaluations/complexity-budget/budget.yaml"
        baseline_budget.parent.mkdir(parents=True)
        baseline_budget.write_text(BUDGET_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        subprocess.run(["git", "init", "-b", "main", str(history)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(history), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(history), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(history), "add", "."], check=True)
        subprocess.run(["git", "-C", str(history), "commit", "-m", "v0.2 baseline"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(history), "tag", "v0.2.0"], check=True)
        (history / "marker").write_text("next", encoding="utf-8")
        subprocess.run(["git", "-C", str(history), "add", "marker"], check=True)
        subprocess.run(["git", "-C", str(history), "commit", "-m", "next release"], check=True, capture_output=True)

        mutated_path = temporary_root / "budget.yaml"
        mutated = load_yaml_strict(BUDGET_PATH.read_text(encoding="utf-8"))
        mutated["limits"]["root_dirs"] = 6
        mutated_path.write_text(yaml.safe_dump(mutated), encoding="utf-8")

        check.HISTORY_REPO = history
        check.BUDGET = mutated_path
        check.PORTABLE_BASELINE = {**getattr(check, "PORTABLE_BASELINE", {}), "root_dirs": 6}
        check.PORTABLE_LIMITS = {**getattr(check, "PORTABLE_LIMITS", {}), "root_dirs": 6}
        with redirect_stdout(StringIO()) as output:
            exit_code = check.main()

    assert exit_code == 1
    assert "Budget increase" in output.getvalue()


def test_root_dirs_count_tracked_folders_once_including_non_ascii_paths(tmp_path, monkeypatch):
    module = _check_module()
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for rel in ("alpha/über.md", "alpha/plain.md", "beta/x.md", "ignored/y.md", "top.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("ignored/\n", encoding="utf-8")
    monkeypatch.setattr(module, "REPO", tmp_path)
    assert module._root_dirs() == ["alpha", "beta"]


def test_navigation_separates_file_reads_and_bytes():
    from runpy import run_path
    measure = run_path(str(CHECK_PATH.with_name("navigation.py")))["measure"]
    files = {
        "CONTEXT.md": (b"---\ntitle: '[metadata](unlinked.md)'\n---\n"
                       b"[a](a.md) [`b`](b/) [twice](a.md#section) `[c](c.md)`"
                       b" ](unlinked.md) \\[escaped](unlinked.md) [ ](unlinked.md)"
                       b" <!--[hidden](unlinked.md)--> ![icon](unlinked.md)"
                       b" [bad](%FF) [x](a.md#%FF) [dir](unlinked.md/) [bad](a.md/../unlinked.md)"
                       b" [bad](ghost/../unlinked.md) [bad](../unlinked.md)"),
        "a.md": b"[end](result%20one.md)" + b"a" * 100,
        "b/CONTEXT.md": b"[c](../c.md)",
        "c.md": b"[end](<result one.md>)",
        "result one.md": b"[b](b/) [self](#local)",
        "unlinked.md": b"data",
    }
    result = measure(files, "CONTEXT.md")
    assert result["edges"] == 6 and result["unreachable"] == 1
    assert result["paths"]["unlinked.md"]["min_reads"] is None
    target = result["paths"]["result one.md"]
    assert target["min_reads"] == 3 and target["in"] == 2
    assert target["min_bytes"] == sum(len(files[name]) for name in ("CONTEXT.md", "b/CONTEXT.md", "c.md", "result one.md"))


def test_navigation_compares_commits_without_opening_held_content(tmp_path):
    from runpy import run_path
    snapshot = run_path(str(CHECK_PATH.with_name("navigation.py")))["snapshot"]
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), "-c", "user.name=Test",
                                        "-c", "user.email=test@example.invalid", *args])

    git("init", "-q")
    entry = tmp_path / "CONTEXT.md"
    entry.write_text("Form: Cafe\u0301/ none: synthetic; decided by human:example\n")
    for folder in ("Café", ".hidden"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "data.md").write_bytes(b"\xff")
    (tmp_path / "target.md").write_text("goal")
    git("add", "-f", ".")
    git("commit", "-qm", "closed")
    with entry.open("a") as out:
        out.write("[link](target.md)\n")
    git("commit", "-qam", "open")
    entry.write_bytes(b"\xff")
    before, after = [snapshot(tmp_path, ref, "CONTEXT.md") for ref in ("HEAD~1", "HEAD")]
    assert before["commit"] != after["commit"]
    assert before["unreachable"] == 1 and after["unreachable"] == 0
    assert before["skipped_markdown"] == after["skipped_markdown"] == 2


def test_navigation_consumer_audit_detects_throughput_risks_and_stays_clean_on_minimal_repo():
    from runpy import run_path
    consumer_audit = run_path(str(CHECK_PATH.with_name("navigation.py")))["consumer_audit"]

    bloated = {
        "AGENTS.md": b"Read [map](CONTEXT.md).\n",
        "CONTEXT.md": (
            b"---\ntype: workspace\nprotocol: v0.13.0\n---\n"
            b"Form: delivery/ Pipeline per unit\n"
            b"Form: grundlagen/ Knowledge Bundle per topic\n"
            b"Form: analyse/ Context Map per study\n"
            b"[Delivery](delivery/CONTEXT.md)\n"
        ),
        "delivery/CONTEXT.md": b"[Intake](intake/CONTEXT.md)\n",
        "delivery/intake/CONTEXT.md": b"---\ntype: pipeline\n---\n[Step 1](01-start.md)\n",
        "delivery/intake/01-start.md": (
            b"---\nowner: agent:researcher\nphase: Start\ndepends_on: []\ncheck: ok\n---\n"
            b"Read [wall](../../grundlagen/wall.md#sec) and [draft](../../analyse/study.md).\n"
        ),
        "grundlagen/CONTEXT.md": b"[Wall](wall.md)\n",
        "grundlagen/wall.md": b"# Wall\n## Sec\n" + (b"x" * 13_000),
        "analyse/CONTEXT.md": b"[Study](study.md)\n",
        "analyse/study.md": b"# Study\nNotes.\n",
    }
    report = consumer_audit(bloated, max_hops=3, max_linked_bytes=12_000, min_bundle_fan_in=2)
    assert report["entry"] == "AGENTS.md"
    assert report["summary"]["targets_over_max_hops"] == 1  # 4 hops (5 reads)
    assert report["cold_walk_targets"][0]["hops"] == 4
    assert report["summary"]["linked_monoliths"] == 1
    assert report["linked_monoliths"][0]["fragment"] == "sec"
    assert report["summary"]["context_map_leaks"] == 1
    assert report["context_map_leaks"][0]["target"] == "analyse/study.md"
    assert report["summary"]["low_fan_in_bundle_files"] == 1
    assert report["knowledge_bundle_fan_in"][0]["active_fan_in"] == 1

    # Configurable thresholds suppress monolith/hop warnings cleanly without code changes
    relaxed = consumer_audit(bloated, max_hops=4, max_linked_bytes=20_000, min_bundle_fan_in=1)
    assert relaxed["summary"]["targets_over_max_hops"] == 0
    assert relaxed["summary"]["linked_monoliths"] == 0
    assert relaxed["summary"]["low_fan_in_bundle_files"] == 0
    # Structural Context Map leak remains reported regardless of byte thresholds
    assert relaxed["summary"]["context_map_leaks"] == 1

    # Clean capability-only repo triggers zero false positives
    capability_repo = {
        "AGENTS.md": b"Read [CONTEXT.md](CONTEXT.md)\n",
        "CONTEXT.md": (
            b"---\ntype: workspace\nprotocol: v0.10.0\n---\n"
            b"Form: capabilities/ Capability\n"
            b"[Caps](capabilities/CONTEXT.md)\n"
        ),
        "capabilities/CONTEXT.md": b"[Tool](tool-a/CONTEXT.md)\n",
        "capabilities/tool-a/CONTEXT.md": b"# Tool A\nClean capability.\n",
    }
    clean = consumer_audit(capability_repo)
    assert clean["summary"]["targets_over_max_hops"] == 0
    assert clean["summary"]["linked_monoliths"] == 0
    assert clean["summary"]["context_map_leaks"] == 0
    assert clean["summary"]["low_fan_in_bundle_files"] == 0
    assert clean["summary"]["oversized_files"] == 0


def test_consumer_collects_mixed_operational_targets_only_in_declared_homes():
    from runpy import run_path
    audit = run_path(str(CHECK_PATH.with_name("navigation.py")))["consumer_audit"]
    files = {
        "CONTEXT.md": (
            b"Form: jobs/ Pipeline per unit\nForm: caps/ Capability\nForm: checks/ Check\n"
            b"Form: notes/ Context Map\nForm: invalid/ Context Map-ish\nForm: other/ Pipeline-ish\n"
        ),
        "hauptprozesse/task/01-start.md": b"---\ntype: arbeitsschritt\n---\n",
        "caps/run/CONTEXT.md": b"[Note](../../notes/item.md)",
        "checks/run/CONTEXT.md": b"[Note](../../notes/item.md)",
        "notes/item.md": b"# Item",
    }
    for home in ("jobs", "notes", "other", "06_evaluations/conformance/fixtures"):
        files[f"{home}/task/CONTEXT.md"] = b"---\ntype: pipeline\n---\n"
        files[f"{home}/task/01-start.md"] = b"[Note](../../notes/item.md)"
    report = audit(files)
    assert set(report["declared_forms"]) == {"jobs", "caps", "checks", "notes"}
    assert report["summary"]["pipelines"] == 1
    assert {item["path"] for item in report["cold_walk_targets"]} == {
        "jobs/task/01-start.md", "hauptprozesse/task/01-start.md", "caps/run/CONTEXT.md",
    }
    assert {item["source"] for item in report["context_map_leaks"]} == {
        "jobs/task/01-start.md", "caps/run/CONTEXT.md",
    }


def test_consumer_checks_all_relative_leaks_but_counts_only_resolving_bundle_links():
    from runpy import run_path
    audit = run_path(str(CHECK_PATH.with_name("navigation.py")))["consumer_audit"]
    files = {
        "CONTEXT.md": (
            b"Form: jobs/ Pipeline\nForm: notes/ Context Map per study\nForm: rules/ Knowledge Bundle\n"
            b"[Broken](rules/item.md#missing)\n"
        ),
        "jobs/task/CONTEXT.md": b"---\ntype: pipeline\n---\n[Evidence [Q1]](../../notes/item.schema.json)",
        "jobs/task/01-start.md": (
            rb"[Evidence \[Q1\]](../../NOTES/item.md) [Rule [Q1]](../../rules/item.md#absent) "
            rb"[Other](../../rules/item.md#wrong) [Source](../../notes/deep/data.bin) "
            rb"[External](urn:notes/item.md) `[Hidden](../../notes/hidden.md)`"
        ),
        "jobs/task/02-end.md": rb"[Rule \[Q1\]](../../rules/item.md#valid) [Missing](ghost/../../../large.md)",
        "large.md": b"x" * 13_000,
        "notes/item.md": b"# Item",
        "rules/item.md": b"# Valid\n",
    }
    report = audit(files)
    assert {item["target"] for item in report["context_map_leaks"]} == {
        "notes/item.schema.json", "NOTES/item.md", "notes/deep/data.bin",
    }
    assert report["summary"]["broken_anchors"] == 3
    assert report["linked_monoliths"] == []
    assert report["step_direct_linked_bytes"]["jobs/task/02-end.md"] == len(files["rules/item.md"])
    item, = report["knowledge_bundle_fan_in"]
    assert item["active_fan_in"] == item["external_fan_in"] == 1


def test_consumer_reports_unsafe_yaml_and_projects_only_string_fields():
    from runpy import run_path
    audit = run_path(str(CHECK_PATH.with_name("navigation.py")))["consumer_audit"]
    files = {
        "CONTEXT.md": b"Form: jobs/ Pipeline\n",
        "jobs/task/CONTEXT.md": b"---\ntype: pipeline\n---\n",
        "jobs/task/01-start.md": b"---\nowner: 2026-01-02\nphase: !!binary YQ==\n---\n",
        "jobs/task/02-next.md": b"---\nowner: [agent]\nphase: .nan\n---\n",
        "jobs/task/03-end.md": b"---\nowner: &loop [*loop]\nphase: 1.5\n---\n",
        "jobs/task/04-review.md": b"---\n- invalid\n---\n",
    }
    report = audit(files)
    assert {entry["path"] for entry in report["malformed_frontmatter"]} == {
        path for path in files if not path.endswith("CONTEXT.md")
    }
    assert len(report["cold_walk_targets"]) == 4
    assert all(item["owner"] is None and item["phase"] is None for item in report["cold_walk_targets"])
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize(("flag", "value"), [
    ("--max-hops", "-1"), ("--min-bundle-fan-in", "-1"),
    ("--max-linked-bytes", "-1"), ("--max-linked-bytes", "0"),
    ("--max-file-bytes", "-1"), ("--max-file-bytes", "0"),
])
def test_consumer_rejects_invalid_thresholds(flag, value):
    result = subprocess.run(
        [sys.executable, str(CHECK_PATH.with_name("navigation.py")), str(ROOT), "--consumer", flag, value],
        capture_output=True, text=True,
    )
    assert result.returncode == 2 and flag in result.stderr


@pytest.mark.parametrize("extra", [[], ["--consumer"]])
def test_navigation_cli_handles_non_git_directory_without_traceback(tmp_path, extra):
    result = subprocess.run(
        [sys.executable, str(CHECK_PATH.with_name("navigation.py")), str(tmp_path), *extra],
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Traceback" not in result.stderr
    assert "navigation:" in result.stderr
    assert "Git" in result.stderr
