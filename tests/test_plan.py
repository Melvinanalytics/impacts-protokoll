"""Synthetic dependency plans. A readable plan is never a recorded run."""
from pathlib import Path
import subprocess

import pytest

from impacts_protocol.plan import read_plan


def write(folder, name, text):
    target = folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def plan(root):
    folder = root / "delivery" / "site"
    write(folder, "CONTEXT.md", """---
type: pipeline
---
# Site handoff

[Scope](01-scope.md) · [Copy](02a-copy.md) · [Design](02b-design/CONTEXT.md) · [Review](03-review.md)
""")
    for name, owner, phase, needs in (
        ("01-scope.md", "external:client", "Prepare", "[]"),
        ("02a-copy.md", "agent:writer", "Build", "[scope]"),
        ("02b-design/CONTEXT.md", "agent:writer", "Build", "[scope]"),
        ("03-review.md", "human:lead", "Accept", "[copy, design]"),
    ):
        write(folder, name, f"""---
phase: {phase}
owner: {owner}
depends_on: {needs}
check: Compare with brief
---
# {Path(name).parts[0].split('-',1)[1].split('.')[0].title()}

Use the bound scope.
""")
    return folder


def test_file_and_package_have_equal_dependencies(tmp_path):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    original, = validate(root).plans
    assert (original["id"], original["title"]) == ("site", "Site handoff")
    steps = {step["id"]: step for step in original["steps"]}
    assert set(steps) == {"scope", "copy", "design", "review"}
    assert set(steps["review"]["depends_on"]) == {"copy", "design"}
    source = folder / "02a-copy.md"
    write(folder, "05-copy/CONTEXT.md", source.read_text())
    source.unlink()
    broken = validate(root)
    assert not broken.plans
    assert {issue.code for issue in broken.issues} == {"topology.link_broken", "topology.link_missing"}
    router = folder / "CONTEXT.md"
    router.write_text(router.read_text().replace("02a-copy.md", "05-copy/CONTEXT.md"))
    repaired = validate(root)
    assert repaired.valid, repaired.issues
    changed, = repaired.plans
    assert next(s for s in changed["steps"] if s["id"] == "copy")["source"] == "05-copy/CONTEXT.md"

    def semantic(p):
        return {s["id"]: {k: v for k, v in s.items() if k != "source"} for s in p["steps"]}
    assert semantic(original) == semantic(changed)


def test_optional_handoff_projection(tmp_path):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    source = folder / "03-review.md"
    source.write_text(source.read_text().replace(
        "check:", "outputs: [' Decision record ', Reasons]\noutcomes: [accept, needs-review]\ncheck:"
    ))
    report = validate(root)
    assert report.valid, report.issues
    projected, = report.plans
    steps = {step["id"]: step for step in projected["steps"]}
    assert steps["review"]["outputs"] == ["Decision record", "Reasons"]
    assert steps["review"]["outcomes"] == ["accept", "needs-review"]
    for slug in ("scope", "copy", "design"):
        assert set(steps[slug]) == {"id", "owner", "phase", "depends_on", "check", "on_exception", "source", "title"}


@pytest.mark.parametrize("field", [
    "outputs: []", "outputs: record", "outputs: [' ']", "outputs: [42]",
    'outputs: ["two\\nlines"]', "outputs: [record, ' record ']",
    "outputs: ['é', 'e\u0301']", "outputs: ['\uFE0F']",
    "outcomes: []", "outcomes: accept", "outcomes: [Bad_slug]", "outcomes: [accept, accept]",
])
def test_invalid_handoff_excludes_plan(tmp_path, field):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    source = folder / "03-review.md"
    source.write_text(source.read_text().replace("check:", f"{field}\ncheck:"))
    with pytest.raises(ValueError):
        read_plan(folder)
    report = validate(root)
    assert not report.plans
    assert [issue.code for issue in report.issues] == ["topology.shape"]


def test_boolean_outcomes_explain_yaml_quoting(tmp_path):
    folder = plan(tmp_path)
    source = folder / "03-review.md"
    source.write_text(source.read_text().replace("check:", "outcomes: [yes, no]\ncheck:"))
    with pytest.raises(ValueError, match=r"outcomes entries must be strings \(quote YAML booleans such as 'yes' or 'no'\)"):
        read_plan(folder)


@pytest.mark.parametrize(("name", "target"), [
    ("CONTEXT.md", "../../landscape/"),
    ("01-scope.md", "../../landscape/note.md"),
    ("02b-design/CONTEXT.md", "../../../landscape/note.md"),
])
def test_active_plan_requires_operative_sources(tmp_path, name, target):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\nForm: landscape/ Context Map per question\n[Sources](landscape/)\n")
    write(root, "landscape/CONTEXT.md", "## What to load\n\n[Note](note.md)\n\n## Overview\n\nSources.")
    write(root, "landscape/note.md", "A note.")
    with (folder / name).open("a") as out:
        out.write(f"\n[Source]({target})\n")
    report = validate(root)
    assert not report.valid and not report.plans
    issue, = report.issues
    assert issue.code == "topology.link_broken"
    assert "Context Map landscape/" in issue.message

    router = root / "CONTEXT.md"
    router.write_text(router.read_text().replace("Context Map per question", "Knowledge Bundle per topic"))
    report = validate(root)
    assert report.valid and len(report.plans) == 1, report.issues


def test_plain_process_keeps_plain_markdown(tmp_path):
    write(tmp_path, "CONTEXT.md", "# Just a checklist")
    write(tmp_path, "01-a.md", "notes")
    assert read_plan(tmp_path) is None


@pytest.mark.parametrize(("old", "new", "problem"), [
    ("[copy, design]", "[copy, ghost]", "ghost"),
    ("[copy, design]", "[copy, review]", "cycle"),
    ("[copy, design]", "[copy, copy]", "duplicate"),
    ("[copy, design]", "[step:copy, design]", "reference"),
    ("[copy, design]", "copy", "list"),
    ("human:lead", "'agent:'", "owner"),
    ("human:lead", "Finance department", "owner"),
    ("human:lead", "banana", "owner"),
    ("Accept", "false", "phase"),
    ("check:", "routes: {bestanden: end:done}\ncheck:", "routes"),
    ("check:", "routen: {bestanden: end:done}\ncheck:", "routen"),
    ("check:", "pruefung: first\ncheck:", "pruefung"),
    ("check:", "id: review\ncheck:", "id"),
    ("check:", "check: first\ncheck:", "duplicate"),
    ("check: Compare with brief", "check: []", "check"),
    ("check:", "type: step\ncheck:", "type"),
    ("check:", "on_exception: {pass: copy}\ncheck:", "pass"),
    ("check:", "on_exception: {ko: copy}\ncheck:", "ko"),
    ("check:", "on_exception: {rejected: ghost}\ncheck:", "ghost"),
])
def test_bad_plan_cannot_supply_a_partial_graph(tmp_path, old, new, problem):
    folder = plan(tmp_path)
    source = folder / "03-review.md"
    source.write_text(source.read_text().replace(old, new))
    with pytest.raises(ValueError, match=problem):
        read_plan(folder)


def test_plan_accepts_unified_role_qualified_owners(tmp_path):
    """P1: plan.py _OWNER shares the unified role-qualified owner grammar with step.schema.json."""
    for valid_owner in ("human:müller", "system:finance", "agent", "external:client"):
        folder = plan(tmp_path / valid_owner.replace(":", "_"))
        source = folder / "03-review.md"
        source.write_text(source.read_text().replace("human:lead", valid_owner))
        projected = read_plan(folder)
        assert next(s["owner"] for s in projected["steps"] if s["id"] == "review") == valid_owner


def test_nested_cycle_and_disconnected_branch(tmp_path):
    folder = plan(tmp_path)
    path = folder / "01-scope.md"
    path.write_text(path.read_text().replace("[]", "[design]"))
    with pytest.raises(ValueError, match="cycle"):
        read_plan(folder)


def test_duplicate_ids_after_prefix_normalization(tmp_path):
    folder = plan(tmp_path)
    write(folder, "09-scope/CONTEXT.md", (folder / "01-scope.md").read_text())
    with pytest.raises(ValueError, match="duplicate"):
        read_plan(folder)


def test_symlink_cannot_supply_a_step(tmp_path):
    folder = plan(tmp_path)
    original = folder / "01-scope.md"
    try:
        (folder / "09-extra.md").symlink_to(original)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="symlink"):
        read_plan(folder)


def workspace(tmp_path, root=None):
    from impacts_protocol import init_workspace

    if root is None:
        root = init_workspace(tmp_path / "workspace")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\nForm: delivery/ Pipeline per service\n[Delivery](delivery/CONTEXT.md)\n")
    folder = plan(root)
    write(folder.parent, "CONTEXT.md", """# Delivery

## What to load

[Site](site/CONTEXT.md)

## Overview

One site handoff.
""")
    return root, folder


@pytest.mark.parametrize(("language", "label"), [("en", "Requires all"), ("de", "Benötigt alle")])
def test_workspace_view_shows_one_design_without_manufacturing_a_case(tmp_path, language, label):
    from impacts_protocol import validate
    from impacts_protocol.view import selection, write
    from tests.test_view import elements, render_page, text_content

    root, folder = workspace(tmp_path)
    review = folder / "03-review.md"
    review.write_text(review.read_text().replace("check: Compare with brief", """on_exception: {rejected: copy}
check: Compare with </script><script>brief</script>"""))
    report = validate(root)
    assert report.valid, report.issues
    page = selection.workspace_site(root)["index.html"]
    assert page["plans"] == list(report.plans)
    assert page["plans"][0]["path"] == "delivery/site"
    pop = page["population"]
    assert pop.get("cases", pop.get("vorgaenge")) == pop.get("processes", pop.get("hauptprozesse")) == 0
    page["language"] = language
    html = write.page_html(page)
    assert "<script>brief" not in html
    tree = render_page(tmp_path, html)["sheet"]
    table, = [e for e in elements(tree) if e["tagName"] == "TABLE"]
    rows = [text_content(e) for e in elements(table) if e["tagName"] == "TR"]
    assert len(rows) == 4 and "PrepareBuildAccept" in rows[0]
    assert "external:clientScope" in rows[1]
    assert "agent:writerCopy" in rows[2] and "Design" in rows[2]
    assert label + " · copy, design" in rows[3] and "rejected → copy" in rows[3]
    assert "<script>brief</script>" in rows[3]


def test_broken_step_excluded_from_the_view(tmp_path):
    from impacts_protocol.view import selection

    root, folder = workspace(tmp_path)
    with (folder / "02a-copy.md").open("a") as out:
        out.write("\n[Missing](missing.md)\n")
    page = selection.workspace_site(root)["index.html"]
    assert "plans" not in page
    assert {issue["code"] for issue in page["issues"]} == {"topology.link_broken"}


@pytest.mark.parametrize("header", ["type: pipline", "type: false", "type: pipeline\nrouten: []", "type: ["])
def test_opt_in_spelling_cannot_silently_hide_a_broken_plan(tmp_path, header):
    folder = plan(tmp_path)
    write(folder, "CONTEXT.md", f"---\n{header}\n---\n")
    with pytest.raises(ValueError):
        read_plan(folder)


def test_unrelated_judged_cases_survive_bad_plan_and_ordinary_metadata(tmp_path):
    from impacts_protocol import validate
    from tests.test_view import _workspace, selection

    root, folder = workspace(tmp_path, _workspace(tmp_path, ("video", "radio"), (("one", "video"), ("two", "radio"))))
    baseline = selection.workspace_site(root)
    cases = {name: model for name, model in baseline.items() if model["kind"] in ("case", "vorgang")}
    assert len(cases) == 2 and all(model["nodes"] for model in cases.values())
    assert len(baseline["index.html"]["plans"]) == 1

    source = folder / "03-review.md"
    source.write_text(source.read_text().replace("copy, design", "copy, desgin"))
    report = validate(root)
    assert not report.valid and not report.plans
    pages = selection.workspace_site(root)
    issue, = pages["index.html"]["issues"]
    assert issue["code"] == "topology.shape" and "desgin" in issue["message"]
    assert "plans" not in pages["index.html"]
    assert {name: pages[name] for name in cases} == cases

    write(folder, "CONTEXT.md", "---\ntitle: Ordinary job\n---\n# Plain job")
    report = validate(root)
    assert report.valid and not report.plans
    assert {name: page for name, page in selection.workspace_site(root).items() if name in cases} == cases


def test_held_material_cannot_supply_a_link_or_anchor(tmp_path, monkeypatch):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    with (root / "CONTEXT.md").open("a") as out:
        out.write("\nForm: analyse/ none: historical drafts; decided by human:fixture\n")
    target = write(root, "analyse/bridge.md", "# Synthetic draft")
    with (folder / "03-review.md").open("a") as out:
        out.write("\n[Draft](../../analyse/bridge.md#synthetic-draft)\n")
    real = Path.iterdir

    def listed(path):
        assert not path.is_relative_to(target.parent)
        return real(path)

    monkeypatch.setattr(Path, "iterdir", listed)
    report = validate(root)
    issue, = report.issues
    assert (issue.path, issue.code) == ("delivery/site/03-review.md", "topology.link_broken")
    assert "held" in issue.message and not report.plans
    target.unlink()
    assert validate(root).issues == report.issues


def test_process_home_links_plain_work_and_plan_titles_come_from_visible_text(tmp_path):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    write(folder.parent, "plain/CONTEXT.md", "# Plain work")
    step = folder / "02a-copy.md"
    step.write_text(step.read_text().replace("# Copy", "<!--\n# Hidden instructions\n-->\n~~~\n# Example\n~~~\n  # `Copy` ##"))
    report = validate(root)
    issue, = report.issues
    assert (issue.path, issue.code) == ("delivery/plain", "topology.link_missing")
    assert next(s["title"] for s in report.plans[0]["steps"] if s["id"] == "copy") == "Copy"
    with (folder.parent / "CONTEXT.md").open("a") as out:
        out.write("\n[Plain work](plain/)\n")
    assert validate(root).valid

    router = folder / "CONTEXT.md"
    router.write_text(router.read_text().replace("[Copy](", "]("))
    report = validate(root)
    assert not report.plans
    assert [(i.path, i.code) for i in report.issues] == [("delivery/site/02a-copy.md", "topology.link_missing")]


@pytest.mark.parametrize("body", [
    "",
    "# Review\n",
    "# Review\n\n## Rules\n",
    "# Review\n\n<!-- hidden rule -->\n",
    "# Review\n\n```md\nnot visible prose\n```\n",
], ids=["empty", "h1-only", "headings-only", "comment-only", "fence-only"])
def test_empty_or_heading_only_step_body_fails_validation(tmp_path, body):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    review = folder / "03-review.md"
    front, _, _ = review.read_text().partition("\n# Review")
    review.write_text(front + "\n" + body)
    with pytest.raises(ValueError, match="visible instruction"):
        read_plan(folder)
    report = validate(root)
    assert not report.valid and not report.plans
    assert any(i.code == "topology.shape" and "visible instruction" in i.message for i in report.issues)


@pytest.mark.parametrize(("step_file", "target", "reason"), [
    ("03-review.md", "review", "self-loop"),
    ("02a-copy.md", "review", "downstream"),
    ("01-scope.md", "review", "downstream"),
], ids=["self-loop", "direct-downstream", "transitive-downstream"])
def test_broken_exception_routes_fail_validation(tmp_path, step_file, target, reason):
    from impacts_protocol import validate

    root, folder = workspace(tmp_path)
    step = folder / step_file
    step.write_text(step.read_text().replace(
        "check: Compare with brief",
        f"on_exception: {{rejected: {target}}}\ncheck: Compare with brief",
    ))
    with pytest.raises(ValueError, match=reason):
        read_plan(folder)
    report = validate(root)
    assert not report.valid and not report.plans
    assert any(i.code == "topology.shape" and reason in i.message for i in report.issues)


@pytest.mark.parametrize("body", [
    "# Accept\n\n> # Accept\n",
    '# Accept\n\n<a id="top"></a>\n',
    "# Accept\n\n<br/>\n",
    "# Accept\n\n<script></script>\n",
    "# Accept\n\n<style>body{display:none}</style>\n",
    "# Accept\n\n[foo]:\n  https://example.invalid\n",
    '# Accept\n\n[foo]: https://example.invalid\n"just a title"\n',
    "# Accept\n\n[](01-stage.md)\n",
    "# Accept\n\n\u200b\u200c\u200d\n",
    "# Accept\n\n---\n",
    "# Accept\n\n>\n",
    "# Accept\n    indented code without blank line\n",
    "# Accept\nSub\n---\n",
    "Line 1\nLine 2\n======\n",
    "# Accept\n\n<pre>example only</pre>\n",
], ids=[
    "blockquote-only-heading",
    "html-anchor-only",
    "html-br-only",
    "html-script-tag",
    "html-style-block",
    "multiline-link-ref-def",
    "link-ref-def-nextline-title",
    "empty-link-with-target",
    "zero-width-space-only",
    "thematic-break-only",
    "empty-blockquote-only",
    "indented-code-after-heading-no-blank",
    "setext-heading-after-atx-no-blank",
    "setext-heading-valid-multiline",
    "html-pre-block-empty-prose",
])
def test_non_instruction_step_bodies_are_rejected_e2e(tmp_path, body):
    from impacts_protocol import validate
    from impacts_protocol.plan import _has_instruction_body

    assert not _has_instruction_body(body)
    root, folder = workspace(tmp_path)
    review = folder / "03-review.md"
    front, _, _ = review.read_text().partition("\n# Review")
    review.write_text(front + "\n" + body)
    with pytest.raises(ValueError, match="visible instruction"):
        read_plan(folder)
    report = validate(root)
    assert not report.valid and not report.plans
    assert any(i.code == "topology.shape" and "visible instruction" in i.message for i in report.issues)


def test_concise_instruction_with_inline_code_passes():
    from impacts_protocol.plan import _has_instruction_body

    assert _has_instruction_body("# Accept\n\nRun `check.py` and record the digest.\n")
    assert _has_instruction_body("# Accept\n\n`x`\n")
    assert _has_instruction_body("# Accept\n\n[Run check](01-stage.md)\n")
