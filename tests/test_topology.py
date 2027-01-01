"""Synthetic mutations of the declared workspace form and its shape."""
import json
import re
from pathlib import Path

import pytest

from impacts_protocol import init_workspace, validate
from impacts_protocol.cli import main
from impacts_protocol.version import protocol_release
from .support import replace_context, write_context, write_hauptprozess

# The sections every level router carries since v0.8.0.
SECTIONS = "## What to load\n\n## Overview"


def workspace(tmp_path, declaration="Form: records/ Record Library per subject", *, linked=True):
    """Declare the given levels; linked=False leaves out the root links the route rule demands."""
    root = init_workspace(tmp_path / "workspace")
    (root / "records").mkdir()
    for name in ("foundations", "grundlagen", "legacy", "tools", "library"):
        if f"Form: {name}/" in declaration:
            (root / name).mkdir()
    links = [f"[{name}](<{name}/>)" for name in re.findall(r"^Form: ([^/\s]+)/ (?:Record Library|Knowledge Bundle|Context Map|Pipeline) per", declaration, re.M)] if linked else []
    router = root / "CONTEXT.md"
    router.write_text(router.read_text() + "\n" + "\n".join([declaration, *links]) + "\n")
    return root


def router(folder, body):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "CONTEXT.md").write_text(body + "\n\n" + SECTIONS + "\n")
    root_link(folder)


def root_link(folder):
    """A top-level level router is reachable from the root CONTEXT.md."""
    root = folder.parent / "CONTEXT.md"
    link = f"[{folder.name}](<{folder.name}/>)"
    if root.is_file() and "type: workspace" in root.read_text() and link not in root.read_text():
        with root.open("a") as handle:
            handle.write(f"\n{link}\n")


def link_entries(folder):
    """A Record Library level's CONTEXT.md links each of its entries."""
    context = folder / "CONTEXT.md"
    body = context.read_text() if context.is_file() else "# Records\n\n" + SECTIONS + "\n"
    for entry in sorted(path for path in folder.iterdir() if path.name != "CONTEXT.md"):
        link = f"[{entry.name}](<{entry.name}{'/' if entry.is_dir() else ''}>)"
        if link not in body:
            body += f"\n{link}\n"
    context.write_text(body)
    root_link(folder)


def assert_code(root, code):
    assert [issue.code for issue in validate(root).issues] == [code]


def test_clean_composed_workspace(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\nForm: orders/ Record Library per order")
    for kind in ("people", "orders"):
        for instance in ("one", "two"):
            (root / "records" / kind / instance).mkdir(parents=True)
    router(root / "grundlagen", "[rule](rule.md)\n[topic](topic/)")
    (root / "grundlagen/rule.md").touch()
    router(root / "grundlagen/topic", "Form: Knowledge Bundle per subtopic")
    router(root / "analyse", "# Captures")
    (root / "tools").mkdir()
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("Form: grundlagen/ Knowledge Bundle per topic\nForm: analyse/ Context Map per capture\nForm: tools/ Tool\n")
    assert validate(root).valid


def test_missing_root_row_ignores_dot_and_cache_folders(tmp_path):
    root = workspace(tmp_path, "")
    (root / ".git-like").mkdir()
    (root / "__pycache__").mkdir()
    (root / "records/data.csv").touch()
    assert_code(root, "topology.form_missing")


@pytest.mark.parametrize("declaration", [
    "Form: records/ Unknown per subject",
    "Form: records/ Record Library",
    "Form: records/nested/ Record Library per subject",
    "Form: legacy/ none: ; decided by human:fixture",
    "Form: legacy/ none: synthetic hold",
    "Form: legacy/ none: synthetic hold; decided by human::bad",
], ids=["unknown_token", "missing_unit", "two_segment_path", "held_without_reason", "held_without_decided_by", "held_invalid_human_id"])
def test_invalid_declaration(tmp_path, declaration):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\n" + declaration if "legacy/" in declaration else declaration)
    (root / "legacy").mkdir(exist_ok=True)
    (root / "legacy/old.md").touch()
    messages = [issue.message for issue in validate(root).issues if issue.code == "topology.form_invalid"]
    assert messages
    if "legacy/" in declaration:
        assert messages == [f"Form line for legacy/ is not valid: {declaration.split('legacy/ ', 1)[1]!r}; write a form with its unit, `Capability`, `Tool` or `Check` alone, or a held row with reason and decided by human:<id>"]


def test_code_token_in_non_root_router(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: child/ Tool")
    (root / "records/child").mkdir()
    issue, = validate(root).issues
    assert issue.code == "topology.form_invalid"
    assert issue.message == "top-level lines live only in the root CONTEXT.md; move this line there or use the parent's form"


def test_duplicate_parent_declaration(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: records/ Context Map per capture")
    assert_code(root, "topology.form_invalid")


def test_duplicate_own_and_parent_declaration(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: Record Library per subject")
    assert_code(root, "topology.form_invalid")


def test_declared_missing_folder(tmp_path):
    root = workspace(tmp_path, linked=False)
    (root / "records").rmdir()
    assert_code(root, "topology.form_invalid")


def test_declared_file_instead_of_folder(tmp_path):
    root = workspace(tmp_path, linked=False)
    (root / "records").rmdir()
    (root / "records").touch()
    assert_code(root, "topology.form_invalid")


def test_held_row_keeps_valid_and_prints_count(tmp_path, capsys):
    root = workspace(tmp_path, "Form: legacy/ none: synthetic hold; decided by human:fixture")
    report = validate(root)
    assert report.valid
    assert report.held == ({"path": "legacy/", "reason": "synthetic hold", "decided_by": "human:fixture"},)
    assert main(["validate", str(root)]) == 0
    assert "1 folders held without form\nheld: legacy/ (synthetic hold; decided by human:fixture)\n" in capsys.readouterr().out
    assert main(["validate", str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["held"] == list(report.held)


def test_removed_held_row_requires_form(tmp_path):
    root = workspace(tmp_path, "")
    (root / "records/data.csv").touch()
    assert_code(root, "topology.form_missing")


def test_file_beside_instance_folders(tmp_path):
    root = workspace(tmp_path)
    router(root / "records/one", "# Instance")
    link_entries(root / "records")
    (root / "records/table.csv").touch()
    assert_code(root, "topology.shape")


def test_file_beside_declared_sublevels(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    router(root / "records/people", "# Kind")
    (root / "records/table.csv").touch()
    [issue] = validate(root).issues
    assert issue.code == "topology.shape"
    assert "a level holds kinds or instances, not both: move it into its kind, or move the kinds to their own Record Library" in issue.message


def test_undeclared_folder_beside_declared_sublevel(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    router(root / "records/people", "# Kind")
    router(root / "records/other", "# Instance")
    assert_code(root, "topology.shape")


def test_single_table_file(tmp_path):
    root = workspace(tmp_path)
    (root / "records/table.csv").touch()
    assert validate(root).valid


def test_file_instances_keep_one_shape(tmp_path):
    root = workspace(tmp_path)
    (root / "records/one.md").touch()
    (root / "records/two.md").touch()
    assert validate(root).valid
    router(root / "records/three", "# Instance")
    findings = [issue.path for issue in validate(root).issues if issue.code == "topology.shape"]
    assert findings == ["records/three"]


def test_knowledge_bundle_unlinked_file(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "# Synthetic foundations")
    (root / "grundlagen/rule.md").touch()
    assert_code(root, "topology.link_missing")


def test_knowledge_bundle_missing_router(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    (root / "grundlagen/rule.md").touch()
    assert_code(root, "topology.link_missing")


def test_anchor_and_topic_context_links(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[rule](./rule.md#anchor)\n[topic](topic/CONTEXT.md#anchor)")
    (root / "grundlagen/rule.md").write_text("# Rule\n\n## Anchor\n")
    router(root / "grundlagen/topic", "Form: Knowledge Bundle per subtopic\n\n## Anchor\n")
    assert validate(root).valid


def test_held_folder_contents_never_listed(tmp_path, monkeypatch):
    root = workspace(tmp_path, "Form: legacy/ none: synthetic hold; decided by human:fixture")
    router(root / "legacy/broken", "---\nmalformed: [\nForm: nonsense")
    original = Path.iterdir
    def guarded(path):
        assert not path.is_relative_to(root / "legacy"), "Held contents were listed"
        return original(path)
    monkeypatch.setattr(Path, "iterdir", guarded)
    assert validate(root).valid


@pytest.mark.parametrize("token", ["Tool", "Capability", "Check"])
def test_code_folder_is_not_checked_for_topology(tmp_path, token):
    root = workspace(tmp_path, "Form: tools/ " + token)
    router(root / "tools/broken", "Form: nonsense")
    (root / "tools/loose.md").touch()
    assert not [issue for issue in validate(root).issues if issue.code.startswith("topology.")]


def test_hauptprozess_has_no_topology_or_held_text(tmp_path, capsys):
    root = write_hauptprozess(tmp_path / "video")
    assert validate(root).valid
    assert not validate(root).held
    assert main(["validate", str(root)]) == 0
    output = capsys.readouterr().out
    assert "topology." not in output and "held" not in output


@pytest.mark.parametrize("language", ["en", "de"])
def test_initialized_workspace_passes_unchanged(tmp_path, language):
    root = init_workspace(tmp_path / language, language=language)
    assert validate(root).valid


def test_fenced_and_indented_form_lines_are_ignored(tmp_path):
    root = workspace(tmp_path, "```text\nForm: missing/ Unknown\n```\n   Form: missing/ Unknown\nForm: records/ Record Library per subject")
    assert validate(root).valid


def test_own_sublevel_declaration(tmp_path):
    root = workspace(tmp_path)
    router(root / "records/people", "Form: Record Library per person\n[one](one/)")
    (root / "records/people/one").mkdir()
    link_entries(root / "records")
    assert validate(root).valid


@pytest.fixture
def protocol(tmp_path):
    source = tmp_path / "source"
    (source / "02_protocol").mkdir(parents=True)
    (source / "02_protocol/rule.md").write_text("# Terms\n")
    return source


def test_citation_coverage_distinguishes_empty_from_skipped(tmp_path, protocol):
    root = tmp_path / "workspace"
    metadata = {"type": "workspace", "protocol": protocol_release()}
    write_context(root / "CONTEXT.md", metadata, "<!-- `02_protocol/hidden.md` -->\n```\n`02_protocol/example.md`\n```")
    assert validate(root).protocol_citations_checked is None
    assert validate(root, protocol_source=protocol).protocol_citations_checked == 0
    assert validate(root, protocol_source=tmp_path / "missing").protocol_citations_checked is None
    write_context(root / "CONTEXT.md", dict(metadata, protocol="v7.0.0"), "`02_protocol/rule.md`")
    assert validate(root, protocol_source=protocol).protocol_citations_checked is None
    assert validate(root, protocol_source=protocol, preview_pin=True).protocol_citations_checked == 1


def test_citation_coverage_counts_visible_occurrences_once_per_file(tmp_path, protocol):
    root = tmp_path / "workspace"
    write_context(root / "CONTEXT.md", {"type": "workspace", "protocol": protocol_release()},
                  "Form: processes/ Pipeline per job\n[Jobs](processes/)\n`02_protocol/<path>`")
    # Explicitly naming Core as a Pipeline must not double-count its definitions.
    definition = write_hauptprozess(root / "processes/video")
    with (definition / "CONTEXT.md").open("a") as stream:
        stream.write("\n`02_protocol/rule.md#terms` and `02_protocol/rule.md#terms`\n"
                     "`02_protocol/missing.md` and `02_protocol/rule.md#absent`")
    for path in (root, definition):
        report = validate(path, protocol_source=protocol)
        assert report.protocol_citations_checked == 4
        assert [issue.code for issue in report.issues] == ["topology.link_broken"] * 2
        assert validate(path).valid


@pytest.fixture
def pipeline_root(tmp_path):
    root = tmp_path / "workspace"
    write_context(root / "CONTEXT.md", {"type": "workspace", "protocol": protocol_release()},
                  "Form: jobs/ Pipeline per job\n[Jobs](jobs/)")
    return root


def test_pipeline_counts_process_and_step_bodies_without_scanning_attachments(pipeline_root, protocol):
    root = pipeline_root
    ignoring(root, "jobs/write/03-ignored.md\n")
    process = root / "jobs/write"
    write_context(process / "CONTEXT.md", {"type": "pipeline"},
                  "`02_protocol/rule.md`\n[Read](01-read.md) [Read again](01-read.md) [Ship](02-ship/)")
    step = {"owner": "agent", "phase": "draft", "check": "Check text", "depends_on": []}
    write_context(process / "01-read.md", step, "# Brief\n[Brief](#brief)\n`02_protocol/rule.md:1-3#terms`")
    write_context(process / "02-ship/CONTEXT.md", dict(step, depends_on=["read"]), "`02_protocol/rule.md`")
    (process / "02-ship/detail.md").write_text("`02_protocol/missing.md`")
    (process / "03-ignored.md").write_text("`02_protocol/missing.md`")
    router(root / "jobs/plain", "`02_protocol/rule.md`")
    router(root / "jobs", "[Plain](plain/)")
    report = validate(root, protocol_source=protocol)
    issue, = report.issues
    assert (issue.code, issue.path) == ("topology.link_missing", "jobs/write")
    assert not report.plans
    router(root / "jobs", "[Plain](plain/) [Write](write/)")
    report = validate(root, protocol_source=protocol)
    assert report.valid and report.protocol_citations_checked == 4
    assert [plan["path"] for plan in report.plans] == ["jobs/write"]
    with (process / "01-read.md").open("a") as stream:
        stream.write("\n`02_protocol/rule.md#absent`")
    report = validate(root, protocol_source=protocol)
    issue, = report.issues
    assert (issue.code, issue.path) == ("topology.link_broken", "jobs/write/01-read.md")
    assert not report.plans and report.protocol_citations_checked == 5


def test_plan_must_link_the_actual_step_and_keeps_valid_siblings(pipeline_root):
    root = pipeline_root
    router(root / "jobs", "[One](one/) [Two](two/CONTEXT.md)")
    for folder in (root / "jobs/one", root / "jobs/two"):
        write_context(folder / "CONTEXT.md", {"type": "pipeline"}, "[First](01-first/)")
        write_context(folder / "01-first/CONTEXT.md", {"owner": "agent", "phase": "draft", "check": "Check text", "depends_on": []})
    (root / "jobs/one/01-first/detail.md").touch()
    write_context(root / "jobs/one/CONTEXT.md", {"type": "pipeline"}, "[Detail](01-first/detail.md)")
    report = validate(root)
    issue, = report.issues
    assert (issue.code, issue.path) == ("topology.link_missing", "jobs/one/01-first/CONTEXT.md")
    assert [plan["path"] for plan in report.plans] == ["jobs/two"]
    (root / "jobs/one/CONTEXT.md").write_text("---\ntype: pipeline\nwrong: [\n---\n")
    report = validate(root)
    issue, = report.issues
    assert (issue.code, issue.path) == ("topology.shape", "jobs/one")
    assert [plan["path"] for plan in report.plans] == ["jobs/two"]


@pytest.mark.parametrize("alias", ["folder", "router"])
def test_pipeline_rejects_symlinked_process_or_router(tmp_path, pipeline_root, protocol, alias):
    root = pipeline_root
    external = tmp_path / "external"
    router(external, "`02_protocol/missing.md`")
    process = root / "jobs/one"
    process.parent.mkdir()
    if alias == "folder":
        process.symlink_to(external, target_is_directory=True)
    else:
        process.mkdir()
        (process / "CONTEXT.md").symlink_to(external / "CONTEXT.md")
    report = validate(root, protocol_source=protocol)
    assert report.protocol_citations_checked == 0
    issue, = report.issues
    assert (issue.code, issue.path) == ("topology.shape", "jobs/one")


def test_code_home_symlink_cannot_expose_held_citations(tmp_path, protocol):
    root = tmp_path / "workspace"
    write_context(root / "CONTEXT.md", {"type": "workspace", "protocol": protocol_release()},
                  "Form: tools/ Tool\nForm: reserved/ none: parked; decided by human:fixture")
    router(root / "reserved", "`02_protocol/missing.md`")
    (root / "tools").symlink_to(root / "reserved", target_is_directory=True)
    report = validate(root, protocol_source=protocol)
    assert [issue.code for issue in report.issues] == ["topology.form_invalid", "topology.link_broken"]
    assert report.issues[1].path == "CONTEXT.md" and "held" in report.issues[1].message
    assert report.protocol_citations_checked == 0


@pytest.mark.parametrize("target", ["../../.alias/hidden.md#private", "01-first.md/", "01-first.md/../01-first.md", "#absent"])
def test_plan_links_reject_symlinks_invalid_paths_and_missing_anchors(tmp_path, pipeline_root, monkeypatch, target):
    root = pipeline_root
    router(root / "jobs", "[One](one/CONTEXT.md)")
    process = root / "jobs/one"
    write_context(process / "CONTEXT.md", {"type": "pipeline"}, "[First](01-first.md)")
    write_context(process / "01-first.md", {"owner": "agent", "phase": "draft", "check": "Check text", "depends_on": []},
                  f"[Link]({target})")
    external = tmp_path / "external"
    external.mkdir()
    (external / "hidden.md").write_text("# Private")
    (root / ".alias").symlink_to(external, target_is_directory=True)
    iterdir = Path.iterdir

    def safe_iterdir(path):
        assert path != root / ".alias"
        return iterdir(path)

    monkeypatch.setattr(Path, "iterdir", safe_iterdir)
    report = validate(root)
    issue, = report.issues
    assert (issue.code, issue.path) == ("topology.link_broken", "jobs/one/01-first.md")
    assert not report.plans


def test_file_based_process_home_holds_only_process_folders(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: prozesse/ Pipeline per recurring job")
    router(root / "prozesse/anlage", "# Process")
    router(root / "prozesse", "[Anlage](anlage/)")
    assert validate(root).valid
    (root / "prozesse/notiz.md").touch()
    assert_code(root, "topology.shape")


def test_plain_process_and_root_each_check_a_shared_anchor(pipeline_root):
    root = pipeline_root
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\n[Terms](terms.md#scope)\n")
    router(root / "jobs", "[Intake](intake/)")
    router(root / "jobs/intake", "[Terms](../../terms.md#scope)")
    terms = root / "terms.md"
    terms.write_text("# Scope\n")
    assert validate(root).valid
    terms.write_text("# Changed\n")
    assert [(issue.code, issue.path) for issue in validate(root).issues] == [
        ("topology.link_broken", "CONTEXT.md"),
        ("topology.link_broken", "jobs/intake/CONTEXT.md"),
    ]


def test_process_folder_without_router_breaks_pipeline_shape(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: prozesse/ Pipeline per recurring job")
    (root / "prozesse/anlage").mkdir(parents=True)
    (root / "prozesse/anlage/work.md").touch()
    assert_code(root, "topology.shape")


def test_pipeline_token_is_top_level_only(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: jobs/ Pipeline per job\n[jobs](jobs/)")
    (root / "grundlagen/jobs").mkdir()
    assert "topology.form_invalid" in [issue.code for issue in validate(root).issues]


@pytest.mark.parametrize(("form", "finding"), [("Knowledge Bundle per topic", True), ("Context Map per capture", False)])
def test_definition_outside_hauptprozesse_is_a_finding_unless_candidate(tmp_path, form, finding):
    folder = "foundations" if finding else "analysis"
    root = workspace(tmp_path, f"Form: records/ Record Library per subject\nForm: {folder}/ {form}")
    write_hauptprozess(root / folder / "video")
    router_file = root / folder / "CONTEXT.md"
    router_file.write_text("## What to load\n\n## Overview\n\n[video](video/)\n")
    root_link(router_file.parent)
    report = validate(root)
    assert ("topology.shape" in [issue.code for issue in report.issues]) is finding
    assert not report.not_judged


def bundle_beside_cases(tmp_path, entry_router="Form: Knowledge Bundle per topic"):
    root = workspace(tmp_path, "Form: records/ Record Library per case\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "records/fall-alpha", "# Case")
    router(root / "grundlagen", "[rule](rule.md)\n[alpha](fall-alpha/)")
    (root / "grundlagen/rule.md").touch()
    router(root / "grundlagen/fall-alpha", entry_router)
    link_entries(root / "records")
    return root


def test_undeclared_folder_in_bundle_is_a_finding(tmp_path):
    root = bundle_beside_cases(tmp_path, "# Case material")
    (root / "records/fall-alpha").rename(root / "records/another-case")
    (root / "records/CONTEXT.md").unlink()
    link_entries(root / "records")
    messages = [issue.message for issue in validate(root).issues if issue.code == "topology.shape"]
    assert any("fall-alpha/ is not a declared sub-level" in message for message in messages)


def test_dated_file_in_bundle_is_a_finding(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[run](2026-09-13-run.md)")
    (root / "grundlagen/2026-09-13-run.md").touch()
    messages = [issue.message for issue in validate(root).issues if issue.code == "topology.shape"]
    assert any("2026-09-13-run.md is dated work" in message for message in messages)


def test_dated_capture_in_context_map_is_valid(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: analyse/ Context Map per capture")
    router(root / "analyse", "# Captures")
    (root / "analyse/2026-09-13-capture.md").touch()
    router(root / "analyse", "[capture](2026-09-13-capture.md)")
    assert validate(root).valid


def test_unresolved_router_link_is_a_finding(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[rule](rule.md)\n[gone](gone.md)\n[web](https://example.invalid/x)")
    (root / "grundlagen/rule.md").touch()
    messages = [issue.message for issue in validate(root).issues if issue.code == "topology.link_broken"]
    assert messages == ["Link 'gone.md' does not resolve; correct or remove it"]


def test_each_offending_entry_is_named_once(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[rule](rule.md)")
    for name in ("rule.md", "a.md", "b.md"):
        (root / "grundlagen" / name).touch()
    paths = [issue.path for issue in validate(root).issues]
    assert paths == ["grundlagen/a.md", "grundlagen/b.md"]
    assert all("CONTEXT.md; link it" in issue.message for issue in validate(root).issues)


@pytest.mark.parametrize("link", ["<rule%20one.md>", "rule%20one.md", "<rule one.md>"])
def test_encoded_and_bracketed_links_resolve(tmp_path, link):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"[rule]({link})")
    (root / "grundlagen/rule one.md").touch()
    assert validate(root).valid


@pytest.mark.parametrize(("link", "text"), [("/etc/hosts", "is absolute"),
                                             ("../../outside/CONTEXT.md", "leaves the workspace")])
def test_absolute_and_escaping_links_are_findings(tmp_path, link, text):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"[rule](rule.md) [x]({link})")
    (root / "grundlagen/rule.md").touch()
    issue, = validate(root).issues
    assert issue.code == "topology.link_broken" and text in issue.message


def test_root_router_links_are_checked_inside_only(tmp_path):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[sibling](../sibling/02_protocol/SKILL.md)\n")
    assert validate(root).valid
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[gone](records/gone.md)\n")
    messages = [issue.message for issue in validate(root).issues]
    assert len(messages) == 1 and "does not resolve" in messages[0]


@pytest.mark.parametrize(("parent", "child"), [("Knowledge Bundle per topic", "Record Library per case"),
                                               ("Record Library per kind", "Knowledge Bundle per topic")])
def test_sub_level_keeps_its_parent_form(tmp_path, parent, child):
    root = workspace(tmp_path, f"Form: library/ {parent}")
    router(root / "library", "[sub](sub/)")
    router(root / "library/sub", f"Form: {child}")
    assert "topology.form_invalid" in [issue.code for issue in validate(root).issues]
    router(root / "library/sub", f"Form: {parent}")
    assert validate(root).valid


def test_definition_parked_in_code_folder_is_a_finding(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: tools/ Tool")
    write_hauptprozess(root / "tools" / "video")
    (root / "tools/broken.md").write_text("---\nmalformed: [\n")
    paths = [issue.path for issue in validate(root).issues]
    assert paths == ["tools/video/CONTEXT.md"]


def test_definition_in_held_folder_is_not_read(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: alt/ none: synthetic hold; decided by human:fixture")
    write_hauptprozess(root / "alt" / "video")
    report = validate(root)
    assert report.valid and not report.not_judged


@pytest.mark.parametrize(("form", "finding"), [("Record Library per kind", True), ("Context Map per capture", False)])
def test_definition_in_a_deeper_level_is_found(tmp_path, form, finding):
    root = workspace(tmp_path, f"Form: {'records' if finding else 'analyse'}/ {form}")
    router(root / ("records" if finding else "analyse"), "Form: kind/ Record Library per item\n[kind](kind/)" if form.startswith("Record") else "[kind](kind/)")
    write_hauptprozess(root / ("records" if finding else "analyse") / "kind" / "video")
    if finding:
        router(root / "records/kind", "[video](video/)")
    codes = [issue.code for issue in validate(root).issues]
    assert ("topology.shape" in codes) is finding


def test_two_segment_path_fails_even_when_the_folder_exists(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per kind\nForm: records/kind/ Record Library per item")
    router(root / "records", "[kind](kind/)")
    (root / "records/kind").mkdir()
    messages = [issue.message for issue in validate(root).issues if issue.code == "topology.form_invalid"]
    assert messages == ["Form path 'records/kind/' is not one folder; write one relative folder name with a trailing slash"]


@pytest.mark.parametrize(("name", "dated"), [("2024-02-29-work.md", True), ("2023-02-29-work.md", False), ("1000-10-99.md", False), ("2026-13-01.md", False)])
def test_dated_requires_real_calendar_date(tmp_path, name, dated):
    root = workspace(tmp_path, "Form: records/ Record Library per case\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"[x]({name})")
    (root / "grundlagen" / name).touch()
    issues = validate(root).issues
    if dated:
        issue, = issues
        assert issue.code == "topology.shape"
        assert "is dated work;" in issue.message
        assert "a rule's validity date goes inside the file or after its name" in issue.message
    else:
        assert issues == ()


@pytest.mark.parametrize(("name", "message"), [("2026-01-01", "is dated work"), ("topic", "is not a declared sub-level")])
def test_bundle_entry_emits_only_most_specific_finding(tmp_path, name, message):
    root = workspace(tmp_path, "Form: records/ Record Library per case\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "# Rules")
    router(root / "grundlagen" / name, "# Material")
    link_entries(root / "records")
    issue, = validate(root).issues
    assert issue.code == "topology.shape"
    assert message in issue.message


@pytest.mark.parametrize(("name", "form", "expected"), [("records", "Tool", "Record Library"), ("foundations", "Record Library per case", "Knowledge Bundle"), ("analysis", "Pipeline per job", "Context Map"), ("capabilities", "Check", "Capability")])
def test_fixed_homes_require_fixed_forms(tmp_path, name, form, expected):
    root = workspace(tmp_path, f"Form: {name}/ {form}")
    (root / name).mkdir(exist_ok=True)
    issue, = validate(root).issues
    assert issue.code == "topology.form_invalid"
    assert f"{name}/ must be {expected}; use its fixed form" == issue.message


def test_plain_process_can_link_context_map(tmp_path):
    root = workspace(tmp_path, "Form: jobs/ Pipeline per job\nForm: landscape/ Context Map per question")
    router(root / "landscape", "[Note](note.md)")
    (root / "landscape/note.md").write_text("A note.")
    router(root / "jobs", "[Review](review/)")
    router(root / "jobs/review", "[Evidence](../../landscape/note.md)")
    report = validate(root)
    assert report.valid and not report.plans, report.issues


def test_context_maps_can_coexist_with_different_units(tmp_path):
    root = workspace(tmp_path, "Form: analysis/ Context Map per capture\nForm: landscape/ Context Map per question")
    router(root / "analysis", "# Captures")
    router(root / "landscape", "[Pricing](pricing.md)")
    (root / "landscape/pricing.md").touch()
    report = validate(root)
    assert report.valid and report.top_level_forms == {"analysis": "Context Map", "landscape": "Context Map"}
    (root / "landscape/scope.md").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.link_missing", "landscape/scope.md")


@pytest.mark.parametrize("folder", ["analysis", "analyse", "landscape"])
def test_any_declared_context_map_exempts_candidate_definitions(tmp_path, folder):
    """P3 / P A-05: Context Map permits candidate definitions by form, not folder spelling."""
    root = workspace(tmp_path, f"Form: {folder}/ Context Map per question")
    router(root / folder, "[Video](video/)")
    write_hauptprozess(root / folder / "video")
    report = validate(root)
    assert report.valid, report.issues
    assert not report.not_judged


@pytest.mark.parametrize("folder", ["analysis", "analyse"])
def test_context_map_home_may_be_explicitly_held(tmp_path, folder):
    root = workspace(tmp_path, f"Form: {folder}/ none: historical drafts; decided by human:fixture")
    write_hauptprozess(root / folder / "video")
    report = validate(root)
    assert report.valid and not report.not_judged
    assert report.held == ({"path": f"{folder}/", "reason": "historical drafts", "decided_by": "human:fixture"},)


def test_context_map_router_links_every_entry(tmp_path):
    root = workspace(tmp_path, "Form: analyse/ Context Map per capture")
    router(root / "analyse", "# Captures")
    (root / "analyse/capture.md").touch()
    issue, = validate(root).issues
    assert issue.code == "topology.link_missing"
    assert "capture.md is not linked from analyse/CONTEXT.md;" in issue.message


def test_context_map_missing_router_is_one_level_finding(tmp_path):
    root = workspace(tmp_path, "Form: analyse/ Context Map per capture")
    (root / "analyse").mkdir()
    for name in ("a.md", "b.md"):
        (root / "analyse" / name).touch()
    issue, = validate(root).issues
    assert (issue.code, issue.path, issue.message) == ("topology.link_missing", "analyse", "analyse/ has no CONTEXT.md; add one that links every entry")


@pytest.mark.parametrize(("name", "form"), [("analyse", "Context Map per capture"), ("jobs", "Pipeline per job")])
def test_context_map_and_pipeline_cannot_have_sublevels(tmp_path, name, form):
    root = workspace(tmp_path, f"Form: {name}/ {form}")
    router(root / name, "Form: child/ Record Library per case\n[child](child/)")
    router(root / name / "child", "# Child")
    issue, = validate(root).issues
    assert issue.code == "topology.form_invalid"
    assert issue.message == f"{name}/child/ cannot be a sub-level of a {form.split(' per ')[0]}; remove the line or move the folder out"


@pytest.mark.parametrize("form", ["Record Library per case", "Knowledge Bundle per topic", "Context Map per capture"])
@pytest.mark.parametrize("router_shape", ["directory", "dangling_symlink"])
def test_context_directory_is_not_regular_router(tmp_path, form, router_shape):
    name = {"Record Library": "records", "Knowledge Bundle": "grundlagen", "Context Map": "analyse"}[form.split(" per ")[0]]
    root = workspace(tmp_path, f"Form: {name}/ {form}")
    (root / name).mkdir(exist_ok=True)
    if router_shape == "directory":
        (root / name / "CONTEXT.md").mkdir()
    else:
        (root / name / "CONTEXT.md").symlink_to("missing")
    issue, = validate(root).issues
    assert issue.code == "topology.shape"
    assert issue.message == f"{name}/CONTEXT.md is not a regular file; replace it with the level's router"


def test_dot_files_and_dot_folders_skipped_on_clean_tree(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "# Rules")
    for folder in (root, root / "grundlagen"):
        (folder / ".DS_Store").touch()
        router(folder / ".hidden", "---\ntype: hauptprozess\n---")
    assert validate(root).issues == ()


def test_empty_top_level_and_entry_folders_skipped(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "# Rules")
    for folder in (root / "empty/deep", root / "grundlagen/empty/deep"):
        folder.mkdir(parents=True)
        (folder / ".gitkeep").touch()
    assert validate(root).issues == ()


def test_comments_fences_and_inline_code_hide_forms_and_links(tmp_path):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write('\n<!--\nForm: missing/ Tool\n[x](missing.md)\n-->\n`Form: missing/ Tool`\n`[x](missing.md)`\n```text\n[x](missing.md)\nForm: missing/ Tool\n```\n')
    assert validate(root).issues == ()


def test_form_paths_support_spaces(tmp_path):
    root = workspace(tmp_path, "Form: 01 Grundlagen/ Knowledge Bundle per topic")
    router(root / "01 Grundlagen", "[rule](rule.md)")
    (root / "01 Grundlagen/rule.md").touch()
    assert validate(root).issues == ()


@pytest.mark.parametrize("declared", ["KUNDEN", "Ｋｕｎｄｅｎ", "kun\u200bden"])
def test_form_path_normalisation_reports_both_spellings_once(tmp_path, declared):
    root = workspace(tmp_path, f"Form: {declared}/ Record Library per customer", linked=False)
    router(root / "kunden", "# Customers")
    issue, = validate(root).issues
    assert issue.code == "topology.form_invalid"
    assert repr(declared + "/") in issue.message and "on-disk 'kunden/'" in issue.message
    assert "use the on-disk spelling" in issue.message


def test_prose_form_line_in_record_router_is_ignored(tmp_path):
    root = workspace(tmp_path)
    router(root / "records/customer", "Form: schriftlich (§ 126 BGB)")
    link_entries(root / "records")
    assert validate(root).issues == ()


@pytest.mark.parametrize("link", ['[x](rule.md "title")', '[x](<rule.md> "title")', '[x](../grundlagen/rule.md)', '[x](HTTPS://example.invalid)\n[x](rule.md)'])
def test_title_reference_same_level_and_uppercase_scheme_links(tmp_path, link):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", link)
    (root / "grundlagen/rule.md").touch()
    assert validate(root).issues == ()


def test_root_absolute_link_is_not_judged(tmp_path):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[x](/missing/absolute.md)\n")
    assert validate(root).issues == ()


@pytest.mark.parametrize("target", ["bad%00file.md", "x" * 300, "%FF"])
def test_bad_links_are_unresolved_without_aborting(tmp_path, target):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"[x]({target})\n[rule](rule.md)")
    (root / "grundlagen/rule.md").touch()
    issue, = validate(root).issues
    assert issue.code == "topology.link_broken"
    assert "does not resolve; correct or remove it" in issue.message


@pytest.mark.parametrize("depth", [2, 3])
def test_analyse_definition_exemption_at_any_depth(tmp_path, depth):
    root = workspace(tmp_path, "Form: analyse/ Context Map per capture")
    router(root / "analyse", "[capture](capture/)")
    definition = root / "analyse/capture"
    for _ in range(depth - 2):
        definition /= "nested"
    write_hauptprozess(definition)
    assert validate(root).issues == ()


@pytest.mark.parametrize("home", ["records/instance", "tools/implementation", "jobs/process"])
def test_definitions_found_at_depth_three_even_in_code_and_pipeline(tmp_path, home):
    top = home.split('/')[0]
    form = {"records": "Record Library per case", "tools": "Tool", "jobs": "Pipeline per job"}[top]
    root = workspace(tmp_path, f"Form: {top}/ {form}")
    router(root / home, "# Instance")
    write_hauptprozess(root / home / "hidden")
    if top == "records":
        link_entries(root / "records")
    if top == "jobs":
        router(root / "jobs", "[Process](process/)")
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.shape", home + "/hidden/CONTEXT.md")
    assert issue.message == "Process definition outside processes/ cannot be bound. Please report it to the owner."


def test_older_pin_first_text_line_says_not_judged(tmp_path, capsys):
    root = workspace(tmp_path)
    write_context(root / "CONTEXT.md", {"type": "workspace", "protocol": "v0.3.0"})
    assert main(["validate", str(root)]) == 1
    assert "workspace not judged" in capsys.readouterr().out.splitlines()[0]


@pytest.mark.parametrize("operation", ["iterdir", "is_file", "is_dir"])
def test_unreadable_entry_does_not_hide_sibling_findings(tmp_path, monkeypatch, operation):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: blocked/ Knowledge Bundle per topic\n[blocked](blocked/)")
    router(root / "grundlagen/blocked", "# Blocked")
    (root / "grundlagen/loose.md").touch()
    original = getattr(Path, operation)
    blocked = root / "grundlagen/blocked"
    def guarded(path, *args, **kwargs):
        if path == blocked:
            raise PermissionError("synthetic denied")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, operation, guarded)
    issues = validate(root).issues
    assert any(issue.code == "topology.shape" and issue.path == "grundlagen/blocked" and "cannot be read: synthetic denied; restore read access" in issue.message for issue in issues)
    assert any(issue.code == "topology.link_missing" and issue.path == "grundlagen/loose.md" and "is not linked from" in issue.message for issue in issues)
    assert not any(issue.code == "structure.level" for issue in issues)


def test_unreadable_definition_child_does_not_abort_scan(tmp_path, monkeypatch):
    root = workspace(tmp_path, "Form: tools/ Tool")
    router(root / "tools/blocked", "# Blocked")
    write_hauptprozess(root / "tools/good/deep")
    original = Path.iterdir
    def guarded(path):
        if path == root / "tools/blocked":
            raise PermissionError("synthetic denied")
        return original(path)
    monkeypatch.setattr(Path, "iterdir", guarded)
    issues = validate(root).issues
    assert any(issue.code == "topology.shape" and issue.path == "tools/blocked" and "restore read access" in issue.message for issue in issues)
    assert any(issue.code == "topology.shape" and issue.path == "tools/good/deep/CONTEXT.md" and "report it to the owner" in issue.message for issue in issues)


def test_missing_form_message_names_all_next_homes(tmp_path):
    root = workspace(tmp_path, "")
    (root / "records/case.md").touch()
    issue, = validate(root).issues
    assert issue.code == "topology.form_missing"
    assert issue.message == "records/ has no Form line; add `Form: records/ Record Library per <unit>` as a plain unindented line in the root CONTEXT.md; if it has no form, move its content to the case or record it serves or leave it to Git history; only a person may hold it"


def test_declared_symlink_names_regular_directory_repair(tmp_path):
    root = workspace(tmp_path, "Form: alias/ Record Library per case")
    (root / "alias").symlink_to("records", target_is_directory=True)
    issue, = validate(root).issues
    assert issue.code == "topology.form_invalid"
    assert issue.message == "alias/ is missing or a symlink; create a regular directory or correct its Form path"


def test_mixed_instance_message_splits_record_kinds(tmp_path):
    root = workspace(tmp_path)
    router(root / "records/one", "# Instance")
    for name in ("a.md", "b.md"):
        (root / "records" / name).touch()
    issue, = validate(root).issues
    assert issue.code == "topology.shape"
    assert issue.message == "one is a folder among the instance files of records/; split folders and files into separate record kinds, each with one shape"


def test_way_one_table_in_kind_router_beside_earned_folders(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "| Subject | Stage |\n|---|---|\n| small-1 | open |\n| [big](big/) | open |")
    router(root / "records/big", "# Big subject")
    assert validate(root).valid
    (root / "records/table.md").write_text("| Subject | Stage |\n")
    issue, = validate(root).issues
    assert issue.message == "table.md is a file among the instance folders of records/; if it is the kind's table, move it into records/CONTEXT.md; otherwise move it to the instance or record kind it belongs to"


def test_normalised_form_alias_does_not_add_duplicate_or_missing(tmp_path):
    root = workspace(tmp_path, "Form: kunden/ Record Library per customer\nForm: KUNDEN/ Record Library per customer", linked=False)
    router(root / "kunden", "# Customers")
    issue, = validate(root).issues
    assert issue.code == "topology.form_invalid"
    assert issue.message == "Form path 'KUNDEN/' differs from on-disk 'kunden/'; use the on-disk spelling"


def test_definition_scan_reads_type_only_from_frontmatter(tmp_path):
    root = workspace(tmp_path, "Form: tools/ Tool")
    router(root / "tools/implementation/ordinary", "# Example\ntype: hauptprozess\n```yaml\ntype: hauptprozess\n```")
    assert validate(root).issues == ()



def test_multiline_inline_code_hides_forms_and_links(tmp_path):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n``example\nForm: missing/ Tool\n[x](missing.md)\n``\n")
    assert validate(root).issues == ()



def test_loose_file_in_process_home_names_the_move(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: prozesse/ Pipeline per job")
    router(root / "prozesse/anlage", "# Process")
    router(root / "prozesse", "[Anlage](anlage/)")
    (root / "prozesse/notiz.md").touch()
    issue, = validate(root).issues
    assert issue.message == "notiz.md is loose in process home prozesse/; move it into its process folder or out of the process home"


NFC, NFD = "vertr\u00e4ge", "vertra\u0308ge"


@pytest.mark.parametrize(("home", "form"), [("grundlagen", "Knowledge Bundle per topic"), ("analyse", "Context Map per capture")])
def test_decomposed_file_linked_composed_is_linked(tmp_path, home, form):
    root = workspace(tmp_path, f"Form: records/ Record Library per subject\nForm: {home}/ {form}")
    router(root / home, f"[contracts]({NFC}.md)")
    (root / home / f"{NFD}.md").touch()
    assert validate(root).valid


def test_decomposed_folder_with_composed_form_path_is_entered(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"Form: {NFC}/ Knowledge Bundle per contract\n[contracts]({NFC}/)")
    router(root / "grundlagen" / NFD, "[rule](rule.md)")
    (root / "grundlagen" / NFD / "rule.md").touch()
    (root / "grundlagen" / NFD / "loose.md").touch()
    paths = [issue.path for issue in validate(root).issues]
    assert len(paths) == 1 and paths[0].endswith("loose.md")


def test_case_difference_in_form_path_is_still_reported(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: Vertraege/ Knowledge Bundle per contract\n[c](vertraege/)")
    router(root / "grundlagen/vertraege", "# contracts")
    messages = [issue.message for issue in validate(root).issues]
    assert any("differs from on-disk 'vertraege/'" in m for m in messages)


@pytest.mark.parametrize("target", ["nowhere.md", "geist.md"], ids=["dangling", "self_loop"])
def test_linked_broken_symlink_is_a_finding(tmp_path, target):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[ghost](geist.md)")
    (root / "grundlagen/geist.md").symlink_to(target)
    assert validate(root).issues


def test_locate_matches_composed_against_decomposed_listing(tmp_path, monkeypatch):
    from impacts_protocol import topology
    folder = tmp_path / "level"
    folder.mkdir()
    stored = folder / NFD
    stored.touch()
    real_exists = Path.exists
    monkeypatch.setattr(Path, "exists", lambda self: False if self.name == NFC else real_exists(self))
    assert topology._locate(folder, NFC) == stored


@pytest.mark.parametrize("definition", ['[r]: rule.md', '[^r]: rule.md', '[r]: missing.md "title"'])
def test_x1_reference_definitions_do_not_link_entries(tmp_path, definition):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", '[x][r]\n' + definition)
    (root / "grundlagen/rule.md").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.link_missing", "rule.md is not linked from grundlagen/CONTEXT.md; link it")


@pytest.mark.parametrize("name", ["records\u200b", "foundations\u200b", "analysis\u200b", "capabilities\u200b"])
def test_x3_fixed_homes_use_exact_disk_names(tmp_path, name):
    root = workspace(tmp_path, f"Form: {name}/ Tool")
    router(root / name, "# Code")
    assert validate(root).issues == ()


def test_x4_gitignored_entries_skipped_at_root_and_all_depths(tmp_path):
    import subprocess
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic\nForm: tools/ Tool")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("dist/\nbuild/\n*.tmp\n")
    router(root / "grundlagen", "Form: nested/ Knowledge Bundle per topic\n[nested](nested/)")
    router(root / "grundlagen/nested", "# Rules")
    for home in ("dist", "tools/build", "grundlagen/build", "grundlagen/nested/build"):
        (root / home).mkdir(parents=True)  # unlinked: a link to an ignored path is itself a finding
        (root / home / "CONTEXT.md").write_text("---\ntype: hauptprozess\n---\n")
    (root / "grundlagen/nested/scratch.tmp").touch()
    assert validate(root).issues == ()
    tracked = root / "grundlagen/tracked.tmp"
    tracked.touch()
    subprocess.run(["git", "-C", str(root), "add", "-f", "grundlagen/tracked.tmp"], check=True)
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.link_missing", "tracked.tmp is not linked from grundlagen/CONTEXT.md; link it")


def test_x4_git_failure_skips_nothing(tmp_path, monkeypatch):
    import subprocess
    from impacts_protocol.topology import check_topology
    root = workspace(tmp_path, "")
    (root / "records/item.md").touch()
    calls = []
    def unavailable(command, **kwargs):
        calls.append(command)
        raise subprocess.CalledProcessError(1, command)
    monkeypatch.setattr(subprocess, "run", unavailable)
    issues = check_topology(root, r"human:[^:\s][^\s]*").issues
    assert len(calls) == 1
    assert calls[0] == ["git", "-C", str(root), "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"]
    issue, = issues
    assert issue.code == "topology.form_missing" and issue.message.startswith("records/ has no Form line;")


@pytest.mark.parametrize("value", ["Checkliste, vom Kunden unterschrieben", "Tooling notes", "Knowledge Bundle draft", "child/ Checkliste, unterschrieben", "Pipeline draft"])
def test_x5_whole_form_value_required_below_root(tmp_path, value):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: " + value)
    assert validate(root).issues == ()


@pytest.mark.parametrize("value", ["Check", "Capability", "Tool", "Pipeline per job", "Context Map per idea", "child/ Context Map per idea", "none: pending", "child/ Check", "child/ Pipeline per job", "child/ none: pending"])
def test_x5_root_only_tokens_below_root_still_reported(tmp_path, value):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: " + value)
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.form_invalid", "top-level lines live only in the root CONTEXT.md; move this line there or use the parent's form")


@pytest.mark.parametrize(("home", "form"), [("analyse", "Context Map per capture"), ("jobs", "Pipeline per job")])
def test_x6_entry_routers_are_not_self_declarations(tmp_path, home, form):
    root = workspace(tmp_path, f"Form: {home}/ {form}")
    router(root / home, "[entry](entry/)")
    router(root / home / "entry", "Form: Knowledge Bundle per topic\nForm: Checkliste/ Knowledge Bundle per item\n[x](missing.md)")
    expected = ["topology.link_broken"] if home == "jobs" else []
    assert [issue.code for issue in validate(root).issues] == expected


@pytest.mark.parametrize("link", ["[x](Entwurf(final).md)", r"[x](Entwurf\(final\).md)", "[x](Entwurf%28final%29.md)", "[x](Entwurf(final).md (title))", "[x](<Entwurf(final).md> (title))"])
def test_x7_parentheses_in_destinations_and_titles(tmp_path, link):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", link)
    (root / "grundlagen/Entwurf(final).md").touch()
    assert validate(root).issues == ()


@pytest.mark.parametrize("value", ["knowledge bundle per topic", "Knowledge  Bundle per topic", "Knowledge Bundle pro topic", "Knowledge\tBundle per topic"])
def test_x8_readable_path_invalid_form_names_folder(tmp_path, value):
    root = workspace(tmp_path, f"Form: grundlagen/ {value}")
    (root / "grundlagen/rule.md").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.form_invalid", f"Form line for grundlagen/ is not valid: {value!r}; write a form with its unit, `Capability`, `Tool` or `Check` alone, or a held row with reason and decided by human:<id>")


def test_x9_rejected_sublevel_has_no_second_finding(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: child/ Record Library per case")
    router(root / "grundlagen/child", "# Child")
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.form_invalid", "grundlagen/child/ is a Record Library under the Knowledge Bundle grundlagen/; declare it as a Knowledge Bundle or move it")


def test_x10_missing_form_names_exact_plain_line(tmp_path):
    root = workspace(tmp_path, "")
    router(root / "plans", "# Plans")
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.form_missing", "plans/ has no Form line; add `Form: plans/ <form> per <unit>` (or `Form: plans/ <Capability|Tool|Check>` for a code folder) as a plain unindented line in the root CONTEXT.md; if it has no form, move its content to the case or record it serves or leave it to Git history; only a person may hold it")


@pytest.mark.parametrize("target", ["RULE.md", "ｒｕｌｅ.md", "ru\u2060le.md"])
def test_x11_alias_link_names_disk_spelling(tmp_path, target):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"[rule]({target})")
    (root / "grundlagen/rule.md").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.link_broken", f"rule.md is linked as {target!r}; use the on-disk spelling")


def test_x11_folder_alias_includes_entry_guidance(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "Form: topic/ Knowledge Bundle per topic\n[topic](TOPIC/CONTEXT.md)")
    router(root / "grundlagen/topic", "# Topic")
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.link_broken", "topic is linked as 'TOPIC/CONTEXT.md'; use the on-disk spelling; link the entry itself, not a file inside it")


def test_x12_invalid_line_names_exact_code_choices(tmp_path):
    root = workspace(tmp_path, "Form: tools/ Tool.")
    (root / "tools/code.py").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.form_invalid", "Form line for tools/ is not valid: 'Tool.'; write a form with its unit, `Capability`, `Tool` or `Check` alone, or a held row with reason and decided by human:<id>")


@pytest.mark.parametrize("name", ["bad\tname.md", "bad\nname.md", "bad\rname.md", "bad\x85name.md"])
def test_x13_control_characters_cannot_split_findings(tmp_path, name):
    from impacts_protocol.topology import check_topology
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "# Rules")
    (root / "grundlagen" / name).touch()
    issues = check_topology(root, r"human:[^:\s][^\s]*").issues
    issue, = issues
    escaped = repr(name)[1:-1]
    assert (issue.code, issue.path, issue.message) == ("topology.link_missing", f"grundlagen/{escaped}", f"{escaped} is not linked from grundlagen/CONTEXT.md; link it")


@pytest.mark.parametrize("name", ["\u20602026-11-16-plan.md", "2026\u201111\u201116-plan.md"])
def test_x14_format_and_dash_characters_do_not_hide_dates(tmp_path, name):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", f"[plan]({name})")
    (root / "grundlagen" / name).touch()
    issue, = validate(root).issues
    assert (issue.code, issue.message) == ("topology.shape", f"{name} is dated work; move it to its case or Git history; a rule's validity date goes inside the file or after its name")


@pytest.mark.parametrize("separator", ["\x85", "\u2028", "\u2029", "\v", "\f"])
def test_x16a_body_lines_split_on_cr_and_lf_only(separator):
    # Core's frontmatter reader may still split on these; that is a stated limit (fd, 10414f1 gate).
    from impacts_protocol.topology import body_lines
    assert not any("rule.md" in line for line in body_lines(f"```\nexample{separator}```\n[x](rule.md)\n```"))


@pytest.mark.parametrize("damage", ["id: one\nid: two", "name: [unclosed", "x: " + "[" * 3000])
@pytest.mark.parametrize("type_value", ["process", "'process'", '"process"', "hauptprozess"])
def test_x16b_broken_frontmatter_still_exposes_definition(tmp_path, damage, type_value):
    from impacts_protocol.topology import check_topology
    root = workspace(tmp_path, "Form: tools/ Tool")
    router(root / "tools/notes", f"---\ntype: {type_value}\n{damage}\n---")
    issues = check_topology(root, r"human:[^:\s][^\s]*").issues
    issue, = issues
    assert (issue.code, issue.path, issue.message) == ("topology.shape", "tools/notes/CONTEXT.md", "Process definition outside processes/ cannot be bound. Please report it to the owner.")


def test_x16c_unresolved_links_cache_directory_listing(tmp_path, monkeypatch):
    from impacts_protocol.topology import Topology, _locate
    folder = tmp_path / "level"
    folder.mkdir()
    (folder / "rule.md").touch()
    state = Topology(tmp_path, r"human:.*")
    original, listings = Path.iterdir, []
    def counted(path):
        listings.append(path)
        return original(path)
    monkeypatch.setattr(Path, "iterdir", counted)
    for index in range(1540):
        assert _locate(folder, f"missing-{index}.md", state) is None
    assert listings == [folder]


def test_x16c_1540_unresolved_links_stay_under_five_seconds(tmp_path):
    from time import perf_counter
    from impacts_protocol.topology import check_topology
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "\n".join(f"[x](missing-{i}.md)" for i in range(1540)))
    for index in range(1540):
        (root / "grundlagen" / f"rule-{index}.md").touch()
    start = perf_counter()
    issues = check_topology(root, r"human:[^:\s][^\s]*").issues
    assert perf_counter() - start < 5
    # 1540 unresolved links, 1540 unlinked entries and one oversized router.
    assert len(issues) == 3081 and sum(issue.code == "topology.router_size" for issue in issues) == 1
    assert sum(issue.code == "topology.link_broken" for issue in issues) == sum(issue.code == "topology.link_missing" for issue in issues) == 1540
    assert sum("does not resolve; correct or remove it" in issue.message for issue in issues) == 1540
    assert sum("is not linked from grundlagen/CONTEXT.md; link it" in issue.message for issue in issues) == 1540


def test_x4_ignored_router_and_declared_directory_are_not_read(tmp_path):
    import subprocess
    from impacts_protocol.topology import check_topology
    root = workspace(tmp_path, "Form: tools/ Tool\nForm: dist/ Unknown")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text("dist/\ntools/notes/CONTEXT.md\n")
    (root / "dist").mkdir()
    (root / "dist/CONTEXT.md").write_text("# Build\n")
    router(root / "tools/notes", "---\ntype: hauptprozess\nid: broken\nid: duplicate\n---")
    issues = check_topology(root, r"human:[^:\s][^\s]*").issues
    assert issues == []


def test_case_different_deep_link_is_a_finding(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[topic](topic/) [deep](topic/Regel.md)")
    router(root / "grundlagen/topic", "Form: Knowledge Bundle per rule\n[rule](regel.md)")
    (root / "grundlagen/topic/regel.md").touch()
    messages = [issue.message for issue in validate(root).issues]
    assert messages == ["Link 'topic/Regel.md' differs from the on-disk spelling 'grundlagen/topic/regel.md'; use the on-disk spelling"]


def test_e2_broken_symlink_entry_names_itself(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[a](a.md)")
    (root / "grundlagen/a.md").symlink_to("missing.md")
    messages = [issue.message for issue in validate(root).issues if issue.path == "grundlagen/a.md"]
    assert messages == ["a.md is a broken symlink; remove it or restore its target"]


def test_e3_no_break_space_after_root_path_is_accepted(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/\u00a0Knowledge Bundle per topic")
    router(root / "grundlagen", "# Rules")
    assert validate(root).valid


def test_e3_root_line_without_folder_is_quoted(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: Knowledge Bundle per topic")
    messages = [issue.message for issue in validate(root).issues]
    assert "Root Form line 'Knowledge Bundle per topic' names no folder; write Form: <folder>/ <form> per <unit> (or Form: <folder>/ <Capability|Tool|Check>)" in messages


def test_s4_code_folder_missing_and_root_form_without_folder_prescribe_bare_code_forms(tmp_path):
    root = workspace(tmp_path, "Form: Tool")
    for folder in ("capabilities", "tools", "checks"):
        (root / folder).mkdir()
        (root / folder / "op.py").write_text("# code\n", encoding="utf-8")
    by_path = {(i.code, i.path): i.message for i in validate(root).issues}
    assert "`Form: capabilities/ Capability`" in by_path[("topology.form_missing", "capabilities")]
    assert "per <unit>" not in by_path[("topology.form_missing", "capabilities")]
    assert "`Form: tools/ Tool`" in by_path[("topology.form_missing", "tools")]
    assert "`Form: checks/ Check`" in by_path[("topology.form_missing", "checks")]
    assert by_path[("topology.form_invalid", "CONTEXT.md")] == "Root Form line 'Tool' names no folder; write Form: <folder>/ Tool"


def test_e4_unit_with_slash_is_a_self_declaration(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[norms](normen/)")
    router(root / "grundlagen/normen", "Form: Knowledge Bundle per Norm/ Regel")
    assert validate(root).valid


def test_e5_unreadable_router_is_one_finding(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    (root / "grundlagen").mkdir(exist_ok=True)
    (root / "grundlagen/CONTEXT.md").write_bytes(b"---\ntype: \xff\n---\n")
    root_link(root / "grundlagen")
    assert len([issue for issue in validate(root).issues if "cannot be read" in issue.message]) == 1


def test_init_gitignore_keeps_office_leftovers_out_of_levels(tmp_path):
    import subprocess
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    router(root / "grundlagen", "[rule](rule.md)")
    for name in ("rule.md", "Thumbs.db", "desktop.ini", "~$rule.docx"):
        (root / "grundlagen" / name).touch()
    assert validate(root).valid


def test_table_beside_instance_folders_moves_into_the_router(tmp_path):
    root = workspace(tmp_path)
    (root / "records/one").mkdir()
    (root / "records/one/akte.md").touch()
    (root / "records/two").mkdir()
    (root / "records/two/akte.md").touch()
    (root / "records/table.md").touch()
    link_entries(root / "records")
    issue, = validate(root).issues
    assert issue.message == "table.md is a file among the instance folders of records/; if it is the kind's table, move it into records/CONTEXT.md; otherwise move it to the instance or record kind it belongs to"


def test_markdown_anchor_validation_cross_file_same_file_and_html_id(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    (root / "grundlagen/rule.md").write_text(
        '# Rule\n\n<a id="custom-id"></a>\n\n## Section\n\n## Section\n'
    )
    router(
        root / "grundlagen",
        "[first](rule.md#section)\n[second](rule.md#section-1)\n[html](rule.md#custom-id)\n[self](#local)\n\n## Local\n",
    )
    assert validate(root).valid

    router(root / "grundlagen", "[bad-cross](rule.md#missing)\n[bad-self](#no-such-heading)\n")
    messages = [issue.message for issue in validate(root).issues]
    assert any("unresolved anchor '#missing'" in m for m in messages)
    assert any("Anchor '#no-such-heading' does not resolve" in m for m in messages)


def test_non_markdown_fragment_is_not_checked_as_markdown_anchor(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    (root / "grundlagen/spec.pdf").write_bytes(b"%PDF-1.4\n")
    router(root / "grundlagen", "[spec](spec.pdf#page=2)")
    assert validate(root).valid


def test_unlinked_root_markdown_file_fails_while_linked_and_standard_docs_pass(tmp_path):
    root = workspace(tmp_path)
    (root / "README.md").write_text("# Workspace README\n")
    (root / "CLAUDE.md").write_text("@AGENTS.md\n")
    (root / "GEMINI.md").write_text("@AGENTS.md\n")
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n")
    assert validate(root).valid

    (root / "stray-notes.md").write_text("# Stray\n")
    issue, = validate(root).issues
    assert issue.code == "topology.link_missing"
    assert issue.path == "stray-notes.md"
    assert "sits unlinked at the workspace root" in issue.message

    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[Notes](stray-notes.md)\n")
    assert validate(root).valid


@pytest.mark.parametrize(("link", "reached"), [
    ("grundlagen/rule.md", False), (None, False), ("grundlagen/", True), ("grundlagen/CONTEXT.md", True),
], ids=["file_inside", "form_line_only", "folder", "router"])
def test_root_must_link_each_level_router(tmp_path, link, reached):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic", linked=False)
    (root / "grundlagen/CONTEXT.md").write_text("[rule](rule.md)\n\n" + SECTIONS + "\n")
    (root / "grundlagen/rule.md").touch()
    if link:
        with (root / "CONTEXT.md").open("a") as handle:
            handle.write(f"\n[Foundations]({link})\n")
    issues = [(issue.code, issue.path, issue.message) for issue in validate(root).issues]
    assert issues == ([] if reached else [("topology.link_missing", "grundlagen", "grundlagen/ is not linked from the root CONTEXT.md; link the folder or its CONTEXT.md from the route that serves its readers")])


def test_record_library_router_must_link_its_sublevels_not_files_inside_them(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[one](people/one.md)")
    (root / "records/people").mkdir()
    for name in ("one.md", "two.md"):
        (root / "records/people" / name).touch()
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.link_missing", "records/people")
    assert issue.message.startswith("people is not linked from records/CONTEXT.md; link it")
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    assert validate(root).valid


def test_record_kind_with_instance_folders_needs_a_router(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    for name in ("one", "two"):
        (root / "records/people" / name).mkdir(parents=True)
        (root / "records/people" / name / "card.md").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.path, issue.message) == ("topology.link_missing", "records/people", "records/people/ has no CONTEXT.md; add one that links every entry")
    router(root / "records/people", "[one](one/)\n[two](two/CONTEXT.md)")
    (root / "records/people/two/CONTEXT.md").write_text("# Two\n")
    assert validate(root).valid


def test_file_per_entry_record_kind_needs_no_router(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    (root / "records/people").mkdir()
    for name in ("one.md", "two.md"):
        (root / "records/people" / name).touch()
    assert validate(root).valid


def test_misspelt_link_to_a_record_instance_is_reported_once(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    router(root / "records/people", "[One](ONE/)\n[two](two/)")
    for name in ("one", "two"):
        (root / "records/people" / name).mkdir()
        (root / "records/people" / name / "card.md").touch()
    issue, = validate(root).issues
    assert issue.message.startswith("Link 'ONE/' differs from the on-disk spelling 'records/people/one'")


@pytest.mark.parametrize("body, entry", [
    ("Form: people/ Record Library per person\n[people](people/)\n[T](TABLE.csv)", "table.csv"),
    ("[a](a.md)\n[b](b.md)\n[X](ODD/)", "odd/x.md"),
], ids=["file_beside_sublevels", "minority_folder"])
def test_misspelt_link_to_a_misplaced_record_entry_is_still_reported(tmp_path, body, entry):
    root = workspace(tmp_path)
    router(root / "records", body)
    for name in ("people/CONTEXT.md", "a.md", "b.md") if "people" in body else ("a.md", "b.md"):
        (root / "records" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "records" / name).touch()
    (root / "records" / entry).parent.mkdir(parents=True, exist_ok=True)
    (root / "records" / entry).touch()
    assert any("differs from the on-disk spelling" in issue.message for issue in validate(root).issues)


def test_misspelt_root_link_to_a_level_is_reported_once(tmp_path):
    root = workspace(tmp_path, "Form: records/ Record Library per subject\nForm: grundlagen/ Knowledge Bundle per topic", linked=False)
    (root / "grundlagen/CONTEXT.md").write_text("[rule](rule.md)\n\n" + SECTIONS + "\n")
    (root / "grundlagen/rule.md").touch()
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[Foundations](GRUNDLAGEN/)\n")
    issue, = validate(root).issues
    assert "differs from the on-disk spelling" in issue.message


def test_stray_file_does_not_lift_the_router_duty_of_instance_folders(tmp_path):
    root = workspace(tmp_path)
    for name in ("one", "two", "three"):
        (root / "records" / name).mkdir()
        (root / "records" / name / "card.md").touch()
    (root / "records/stray.md").touch()
    messages = sorted(issue.message for issue in validate(root).issues)
    assert messages[0] == "records/ has no CONTEXT.md; add one that links every entry"
    assert len(messages) == 2 and messages[1].startswith("stray.md is a file among the instance folders")


def test_existing_router_of_a_file_kind_links_each_file(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: people/ Record Library per person\n[people](people/)")
    router(root / "records/people", "[one](one.md)")
    for name in ("one.md", "two.md"):
        (root / "records/people" / name).touch()
    issue, = validate(root).issues
    assert (issue.path, issue.message) == ("records/people/two.md", "two.md is not linked from records/people/CONTEXT.md; link it")


@pytest.mark.parametrize("declaration, folder, content", [
    ("Form: records/ Record Library per subject", "records", "data.csv"),
    ("Form: records/ Record Library per subject\nForm: ablauf/ Pipeline per run", "ablauf", "erster/CONTEXT.md"),
], ids=["record_library_without_router", "pipeline_home"])
def test_root_links_every_declared_level_even_without_router(tmp_path, declaration, folder, content):
    root = workspace(tmp_path, declaration, linked=False)
    if folder == "ablauf":
        (root / "records/data.csv").touch()
        with (root / "CONTEXT.md").open("a") as handle:
            handle.write("\n[records](records/)\n")
    target = root / folder / content
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# Step\n")
    if folder == "ablauf":
        (root / folder / "CONTEXT.md").write_text("[erster](erster/)\n")
    issue, = validate(root).issues
    assert (issue.path, issue.message) == (folder, f"{folder}/ is not linked from the root CONTEXT.md; link the folder or its CONTEXT.md from the route that serves its readers")


def test_every_emitted_topology_code_is_classified_once():
    from impacts_protocol.topology import NAVIGATION
    from .test_conformance import emitted_issue_codes
    structure = {"topology.shape", "topology.form_missing", "topology.form_invalid"}
    emitted = {code for code in emitted_issue_codes(Path(__file__).resolve().parents[1] / "src/impacts_protocol") if code.startswith("topology.")}
    assert not NAVIGATION & structure
    assert emitted == NAVIGATION | structure


@pytest.mark.parametrize("body,code", [
    ("[gone](missing.md)", "topology.link_broken"),
    ("[anchor](#nowhere)", "topology.link_broken"),
])
def test_unresolved_links_report_link_broken(tmp_path, body, code):
    root = workspace(tmp_path)
    (root / "CONTEXT.md").write_text((root / "CONTEXT.md").read_text() + "\n" + body + "\n")
    assert_code(root, code)


def test_level_without_router_reports_link_missing(tmp_path):
    root = workspace(tmp_path)
    for instance in ("one", "two"):
        (root / "records" / instance).mkdir()
        (root / "records" / instance / "x.md").touch()
    assert_code(root, "topology.link_missing")


def test_loose_file_in_process_home_stays_structure(tmp_path):
    root = workspace(tmp_path, "Form: ablauf/ Pipeline per process")
    (root / "ablauf").mkdir()
    (root / "ablauf" / "loose.md").touch()
    assert_code(root, "topology.shape")


IGNORED = "points to a path Git ignores, which a clean clone lacks; link a committed file or stop ignoring it"


def ignoring(root, patterns):
    import subprocess
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text(patterns)


@pytest.mark.parametrize("link", ["local.md", "local.md#part", "scratch/a.md", "scratch/", "../workspace/local.md"])
def test_root_link_to_ignored_path_is_broken_where_written(tmp_path, link):
    root = workspace(tmp_path, "")
    ignoring(root, "local.md\nscratch/\n")
    (root / "local.md").write_text("# Part\n")
    (root / "scratch").mkdir()
    (root / "scratch/a.md").touch()
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write(f"\n[local]({link})\n")
    issues = [(issue.code, issue.path, issue.message) for issue in validate(root).issues]
    assert issues == [("topology.link_broken", "CONTEXT.md", f"Link {link.partition('#')[0]!r} {IGNORED}")]


def test_root_link_outside_the_workspace_stays_unjudged_with_an_ignore_list(tmp_path):
    root = workspace(tmp_path, "")
    ignoring(root, "*.local\n")
    (tmp_path / "sibling.md").touch()
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[source](../sibling.md)\n")
    assert validate(root).valid


def test_level_link_to_ignored_file_is_broken(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    ignoring(root, "*.local.md\n")
    router(root / "grundlagen", "[rule](rule.md) [draft](draft.local.md)")
    (root / "grundlagen/rule.md").touch()
    (root / "grundlagen/draft.local.md").touch()
    issue, = validate(root).issues
    assert (issue.code, issue.path, issue.message) == ("topology.link_broken", "grundlagen/CONTEXT.md", f"Link 'draft.local.md' {IGNORED}")


def test_ignored_readme_does_not_index_a_linked_folder(tmp_path):
    root = workspace(tmp_path)
    ignoring(root, "records/one/raw/README.md\n")
    (root / "records/one/raw").mkdir(parents=True)
    (root / "records/one/raw/scan.md").touch()
    (root / "records/one/raw/README.md").touch()
    (root / "records/CONTEXT.md").write_text(f"# Records\n\n{SECTIONS}\n\n[one](one/)\n[raw](one/raw/)\n")
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.link_unindexed", "records/CONTEXT.md")


def test_ignored_level_router_is_missing(tmp_path):
    root = workspace(tmp_path)
    ignoring(root, "records/CONTEXT.md\n")
    (root / "records/one").mkdir()
    (root / "records/one/a.md").touch()
    (root / "records/CONTEXT.md").write_text(f"# Records\n\n{SECTIONS}\n\n[one](one/)\n")
    issue, = validate(root).issues
    assert (issue.code, issue.path, issue.message) == ("topology.link_missing", "records", "records/CONTEXT.md is ignored by Git, so a clean clone lacks it; stop ignoring it")


def test_untracked_link_target_that_git_would_carry_is_accepted(tmp_path):
    root = workspace(tmp_path, "")
    ignoring(root, "*.local\n")
    (root / "draft.md").touch()
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[draft](draft.md)\n")
    assert validate(root).valid


def test_link_to_force_added_file_under_ignored_pattern_is_accepted(tmp_path):
    import subprocess
    root = workspace(tmp_path, "")
    ignoring(root, "*.local.md\n")
    (root / "keep.local.md").touch()
    subprocess.run(["git", "-C", str(root), "add", "-f", "keep.local.md"], check=True)
    with (root / "CONTEXT.md").open("a") as handle:
        handle.write("\n[keep](keep.local.md)\n")
    assert validate(root).valid


def test_ignored_optional_router_of_a_file_kind_is_not_read(tmp_path):
    root = workspace(tmp_path)
    ignoring(root, "records/CONTEXT.md\n")
    for name in ("a.md", "b.md"):
        (root / "records" / name).touch()
    (root / "records/CONTEXT.md").write_text("[a](a.md)\n")
    assert validate(root).valid


def test_ignored_process_router_is_missing(tmp_path):
    root = workspace(tmp_path, "Form: jobs/ Pipeline per job")
    ignoring(root, "jobs/one/CONTEXT.md\n")
    router(root / "jobs", "[one](one/)")
    (root / "jobs/one").mkdir()
    (root / "jobs/one/step.md").touch()
    (root / "jobs/one/CONTEXT.md").write_text("# One\n")
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.shape", "jobs/one")


def test_level_holding_only_an_ignored_router_is_not_visited(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic", linked=False)
    ignoring(root, "grundlagen/CONTEXT.md\n")
    (root / "grundlagen/CONTEXT.md").write_text("# Rules\n")
    (root / "grundlagen/.keep").touch()
    assert validate(root).valid


def bundle_rule_beside(tmp_path, *records):
    """grundlagen/angebot.md is a linked rule file; records/ holds the given entries."""
    root = workspace(tmp_path, "Form: records/ Record Library per customer\nForm: grundlagen/ Knowledge Bundle per topic")
    router(root / "grundlagen", "[offer rules](angebot.md)")
    (root / "grundlagen/angebot.md").touch()
    for name in records:
        if name.endswith("/"):
            router(root / "records" / name, "# Instance")
        else:
            (root / "records" / name).touch()
    if any(name.endswith("/") for name in records):
        link_entries(root / "records")
    return root


@pytest.mark.parametrize("records", [("angebot.md", "bremen.md"), ("kunden.md", "angebot.md"), ("fall-1/", "angebot/")])
def test_record_growth_never_changes_a_bundle_entry(tmp_path, records):
    """A second record file or a new instance named like a bundle file leaves the bundle valid."""
    assert validate(bundle_rule_beside(tmp_path, records[0])).valid
    assert validate(bundle_rule_beside(tmp_path / "grown", *records)).issues == ()


def test_record_kind_split_by_period_keeps_the_link_chain(tmp_path):
    root = workspace(tmp_path)
    router(root / "records", "Form: offers/ Record Library per offer\n[offers](offers/)")
    router(root / "records/offers", "Form: 2025/ Record Library per offer\nForm: 2026/ Record Library per offer\n[2025](2025/)\n[2026](2026/)")
    for period, names in (("2025", ("o-1", "o-2", "o-3")), ("2026", ("o-4",))):
        router(root / "records/offers" / period, "\n".join(f"[{name}]({name}/)" for name in names))
        for name in names:
            (root / "records/offers" / period / name).mkdir()
            (root / "records/offers" / period / name / "CONTEXT.md").write_text(f"# {name}\n\nStage: sent\n")
    assert validate(root).valid
    (root / "records/offers/2026/o-5").mkdir()
    (root / "records/offers/2026/o-5/CONTEXT.md").write_text("# o-5\n")
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.link_missing", "records/offers/2026/o-5")


@pytest.mark.parametrize("label", ["Evidence [Q1]", r"Evidence \[Q1\]"])
@pytest.mark.parametrize("source", ["CONTEXT.md", "01-scope.md"])
def test_bracketed_pipeline_links_cannot_hide_context_map(tmp_path, label, source):
    from tests.test_plan import workspace as pipeline_workspace

    root, folder = pipeline_workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\nForm: analyse/ Context Map per study\n")
    router(root / "analyse", "[Study](study.md)")
    (root / "analyse/study.md").write_text("# Study\n")
    with (folder / source).open("a") as out:
        out.write(f"\n[{label}](../../analyse/study.md)\n")
    issue, = validate(root).issues
    assert (issue.code, issue.path) == ("topology.link_broken", (folder / source).relative_to(root).as_posix())
    assert "Context Map analyse/" in issue.message


def test_unbracketed_space_link_reports_link_broken_with_angle_bracket_hint(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    (root / "grundlagen/Die 21 Prinzipien.md").write_text("# Prinzipien\n")
    router(root / "grundlagen", "[Prinzipien](Die 21 Prinzipien.md)")
    issues = [(issue.code, issue.path, issue.message) for issue in validate(root).issues]
    assert issues == [
        ("topology.link_broken", "grundlagen/CONTEXT.md", "Link 'Die 21 Prinzipien.md' contains spaces without angle brackets; wrap the path in '<...>' or encode spaces as '%20'"),
        ("topology.link_missing", "grundlagen/Die 21 Prinzipien.md", "Die 21 Prinzipien.md is not linked from grundlagen/CONTEXT.md; link it"),
    ]
    router(root / "grundlagen", "[Prinzipien](<Die 21 Prinzipien.md>)")
    assert validate(root).valid
    router(root / "grundlagen", "[Prinzipien](Die%2021%20Prinzipien.md)")
    assert validate(root).valid


def test_unbracketed_space_link_with_parens_and_valid_titled_link_stay_distinct(tmp_path):
    root = workspace(tmp_path, "Form: grundlagen/ Knowledge Bundle per topic")
    (root / "grundlagen/rule.md").write_text("# Rule\n")
    (root / "grundlagen/note (1).md").write_text("# Note\n")
    router(root / "grundlagen", '[Rule](rule.md "Title with spaces")\n[Note](note (1).md)')
    issues = [(issue.code, issue.path) for issue in validate(root).issues]
    assert issues == [("topology.link_broken", "grundlagen/CONTEXT.md"), ("topology.link_missing", "grundlagen/note (1).md")]
    router(root / "grundlagen", '[Rule](rule.md "Title with spaces")\n[Note](<note (1).md> "Also titled")')
    assert validate(root).valid


def test_spaced_link_scan_stays_linear_on_adversarial_inputs():
    from time import perf_counter
    from impacts_protocol.topology import _scan_links
    for text in ("[" * 40000, "[x](" + " " * 40000, "[x](" * 40000, "[x](" + "a " * 40000, "[x](" + "(a) " * 40000):
        start = perf_counter()
        assert _scan_links(text) == ([], [])
        assert perf_counter() - start < 1


def test_top_level_forms_reported_in_validation_report_and_json(tmp_path, capsys):
    import json
    from impacts_protocol.cli import main
    root = workspace(
        tmp_path,
        "Form: records/ Record Library per subject\n"
        "Form: grundlagen/ Knowledge Bundle per topic\n"
        "Form: tools/ Tool\n"
        "Form: legacy/ none: awaiting split; decided by human:fixture",
    )
    (root / "grundlagen/CONTEXT.md").write_text(f"# Foundations\n\n{SECTIONS}\n")
    (root / "tools/run.py").write_text("# synthetic\n")
    (root / "legacy/old.md").write_text("# legacy\n")
    expected = {"grundlagen": "Knowledge Bundle", "legacy": "none", "records": "Record Library", "tools": "Tool"}
    report = validate(root)
    assert report.valid, report.issues
    assert report.top_level_forms == expected
    assert main(["validate", str(root), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["top_level_forms"] == expected
    assert list(payload["top_level_forms"]) == sorted(expected)
    # Standalone Hauptprozess and unjudged workspace emit empty top_level_forms.
    write_hauptprozess(root / "hauptprozesse/video")
    assert validate(root / "hauptprozesse/video").top_level_forms == {}
    context = root / "CONTEXT.md"
    replace_context(context, {"type": "workspace", "protocol": "v0.7.0"})
    unjudged = validate(root)
    assert not unjudged.workspace_judged and unjudged.top_level_forms == {}


def test_markdown_anchor_cannot_come_from_yaml(tmp_path):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\n[Anchor](target.md#policy)\n")
    target = root / "target.md"
    target.write_text("---\n# Policy\ntitle: Example\n---\n# Visible")
    assert_code(root, "topology.link_broken")
    target.write_text("# Policy")
    assert validate(root).valid


@pytest.mark.parametrize("tag", ["pre", "code"])
def test_unclosed_midline_html_raw_tag_does_not_swallow_following_markdown(tmp_path, tag):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as out:
        out.write(f"\nProse mentions an unclosed <{tag}> tag mid-line.\n")
        out.write("[Broken](missing.md)\n")
        out.write("Form: bad/ Unknown per item\n")
    codes = {issue.code for issue in validate(root).issues}
    assert "topology.link_broken" in codes
    assert "topology.form_invalid" in codes


def test_unclosed_block_start_pre_still_masks_to_eof(tmp_path):
    root = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\n<pre>\n[Ignored](missing.md)\nForm: bad/ Unknown per item\n")
    assert validate(root).valid
