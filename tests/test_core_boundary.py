from pathlib import Path
import json
import os
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]

import impacts_protocol
from impacts_protocol import init_workspace, validate
from impacts_protocol.version import protocol_release


def test_package_import_does_not_load_validator_dependencies():
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(ROOT / "src")
    process = subprocess.run(
        [sys.executable, "-c", "import impacts_protocol, sys, json; "
         "print(json.dumps(sorted(name for name in sys.modules if "
         "name == 'impacts_protocol.validator' or "
         "name == 'yaml' or name.startswith(('yaml.', 'jsonschema', 'referencing')))))"],
        cwd=ROOT, env=environment, capture_output=True, text=True,
    )
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout) == []


def test_public_validation_is_repeatable():
    with TemporaryDirectory() as directory:
        root = init_workspace(Path(directory) / "workspace")
        assert validate(root) == validate(root)


def test_public_api_contains_only_minimal_contract():
    assert set(impacts_protocol.__all__) == {
        "HashSurfaceError",
        "Issue",
        "ValidationReport",
        "init_workspace",
        "file_references",
        "validate",
    }
    for name in impacts_protocol.__all__:
        assert callable(getattr(impacts_protocol, name)), name


def test_missing_router_fails_closed():
    with TemporaryDirectory() as directory:
        root = init_workspace(Path(directory) / "workspace")
        (root / "CONTEXT.md").unlink()

        assert {issue.code for issue in validate(root).issues} == {"routing.missing"}


def test_invalid_frontmatter_fails_closed():
    with TemporaryDirectory() as directory:
        root = init_workspace(Path(directory) / "workspace")
        (root / "CONTEXT.md").write_text("---\ntype: [\n---\n", encoding="utf-8")

        assert "format.invalid" in {issue.code for issue in validate(root).issues}


def test_router_type_and_exclusive_frontmatter_are_enforced():
    with TemporaryDirectory() as directory:
        root = init_workspace(Path(directory) / "workspace")
        (root / "CONTEXT.md").write_text(
            "---\ntype: workspace\nname: duplicate-authority\n---\n",
            encoding="utf-8",
        )

        assert "routing.type" in {issue.code for issue in validate(root).issues}

        (root / "CONTEXT.md").write_text("---\ntype: unknown\n---\n", encoding="utf-8")
        assert "routing.type" in {issue.code for issue in validate(root).issues}

        (root / "CONTEXT.md").write_text(
            "---\ntype: [workspace]\n---\n", encoding="utf-8"
        )
        assert "routing.type" in {issue.code for issue in validate(root).issues}


def test_core_folder_symlink_fails_closed():
    with TemporaryDirectory() as directory:
        base = Path(directory)
        root = init_workspace(base / "workspace")
        (root / "processes").rmdir()
        (root / "processes").symlink_to(base, target_is_directory=True)

        assert "structure.symlink" in {issue.code for issue in validate(root).issues}


def test_workspace_root_symlink_fails_closed():
    with TemporaryDirectory() as directory:
        base = Path(directory)
        root = init_workspace(base / "workspace")
        alias = base / "workspace-alias"
        alias.symlink_to(root, target_is_directory=True)

        assert "structure.symlink" in {issue.code for issue in validate(alias).issues}


def test_customer_owned_context_map_contents_are_outside_core_validation():
    with TemporaryDirectory() as directory:
        root = init_workspace(Path(directory) / "workspace")
        (root / "analyse").mkdir()
        (root / "analyse" / "note.md").write_text("frei", encoding="utf-8")
        (root / "analyse" / "CONTEXT.md").write_text("## What to load\n\n## Overview\n\n[Note](note.md)\n", encoding="utf-8")
        with (root / "CONTEXT.md").open("a") as router:
            router.write("\nForm: analyse/ Context Map per capture\n[Analyse](analyse/CONTEXT.md)\n")

        assert validate(root).valid


def test_plain_pipeline_example_promotes_in_place_without_claiming_execution(tmp_path):
    """Run the synthetic Markdown example with only the workspace header added."""
    guide = ROOT / "02_protocol/impacts-architect/references/formwahl.md"
    section = guide.read_text().split("### Ordinary Pipeline\n", 1)[1].split("\n##", 1)[0]
    examples = re.findall(r"^`((?:[\w-]+/)*CONTEXT\.md)`\n\n```md\n(.*?)^```", section, re.M | re.S)
    assert examples
    for path, body in examples:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
    root = tmp_path / "CONTEXT.md"
    # Follow the reader's route before adding a header. Shape alone cannot prove reachability.
    home = tmp_path / "delivery/CONTEXT.md"
    process = home.parent / "brief/CONTEXT.md"
    for router, target in ((root, home), (home, process)):
        links = re.findall(r"\]\(([^)]+)\)", router.read_text())
        assert target.relative_to(router.parent).as_posix() in links
    assert process.read_text().strip()

    root.write_text(f"---\ntype: workspace\nprotocol: {protocol_release()}\n---\n" + root.read_text())
    report = validate(tmp_path)
    assert report.valid and report.workspace_judged, report.issues
    assert report.top_level_forms == {"delivery": "Pipeline"}
    assert report.judged == {"workspace": 1, "process": 0, "step": 0, "case": 0}

    # A missing process instruction must remain visible even without a Core definition.
    process.rename(process.with_name("notes.md"))
    assert "topology.shape" in {issue.code for issue in validate(tmp_path).issues}


def test_filesystem_scan_error_fails_closed(monkeypatch):
    with TemporaryDirectory() as directory:
        root = init_workspace(Path(directory) / "workspace")
        original = Path.iterdir

        def fail_for_processes(path):
            if path == root / "processes":
                raise PermissionError("denied")
            return original(path)

        monkeypatch.setattr(Path, "iterdir", fail_for_processes)

        assert "structure.level" in {issue.code for issue in validate(root).issues}
