from pathlib import Path

import pytest

import impacts_protocol
from impacts_protocol.io import load_frontmatter
from tests import PIN
from tests.support import replace_context

ROOT = Path(__file__).resolve().parents[1]


def test_init_creates_only_minimal_workspace(tmp_path):
    target = tmp_path / "workspace"

    root = impacts_protocol.init_workspace(target)

    assert sorted(path.name for path in root.iterdir()) == [
        ".gitattributes",
        ".gitignore",
        "AGENTS.md",
        "CONTEXT.md",
        "hauptprozesse",
        "vorgaenge",
    ]
    assert (root / ".gitattributes").read_bytes() == b"* -text\n"
    assert (root / ".gitignore").read_text().split() == ["Thumbs.db", "desktop.ini", "~$*"]
    assert load_frontmatter(root / "CONTEXT.md") == {"type": "workspace", "protocol": PIN}


def test_init_is_atomic_when_target_exists(tmp_path):
    target = tmp_path / "workspace"
    target.mkdir()
    marker = target / ".gitignore"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError):
        impacts_protocol.init_workspace(target)

    assert marker.read_text(encoding="utf-8") == "keep"
    assert list(target.iterdir()) == [marker]


def test_init_router_body_states_the_operating_contract(tmp_path):
    root = impacts_protocol.init_workspace(tmp_path / "workspace")

    body = (root / "CONTEXT.md").read_text(encoding="utf-8").split("---", 2)[2]

    for phrase in (
        "impacts template",
        "impacts validate",
        "Git root",
        "02_protocol/binding.md#execution",
        "02_protocol/ontology.md",
    ):
        assert phrase in body, f"router body lacks {phrase!r}"


def test_execution_procedure_names_the_hash_command_where_outputs_are_recorded():
    binding = (ROOT / "02_protocol" / "binding.md").read_text(encoding="utf-8")
    procedure = binding.split("## Execution", 1)[1].split("\n\n", 2)[1]
    assert "impacts hash" in procedure


def test_vorgang_template_names_the_revision_command_where_it_is_filled():
    template = ROOT / "02_protocol" / "templates" / "vorgang.md"
    assert "git rev-parse HEAD:hauptprozesse/" in template.read_text(encoding="utf-8")


@pytest.mark.parametrize("language", ["en", "de"])
def test_generated_agent_entry_routes_to_workspace_authorities(tmp_path, language):
    root = impacts_protocol.init_workspace(tmp_path / "workspace", language=language)
    entry = (root / "AGENTS.md").read_text(encoding="utf-8")
    assert "[CONTEXT.md](CONTEXT.md)" in entry
    router = (root / "CONTEXT.md").read_text(encoding="utf-8")
    for target in (
        "02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form",
        "02_protocol/impacts-architect/references/zuschnitt.md#naming",
        "02_protocol/binding.md#hauptprozess-tree-rules",
        "02_protocol/impacts-method.md#maintain-agent-instructions",
        "02_protocol/impacts-method.md#reviewed-correction",
    ):
        assert target in router
        path, heading = target.split("#")
        source = (ROOT / path).read_text(encoding="utf-8")
        headings = [line.lstrip("# ").lower().replace(" ", "-") for line in source.splitlines() if line.startswith("#")]
        assert heading in headings


def test_first_win_exercise_validates_cleanly_when_pinned(tmp_path):
    import re
    from impacts_protocol import validate

    text = (ROOT / "FIRST-WIN.md").read_text(encoding="utf-8")
    header, = re.findall(r"```yaml\n(---\ntype: workspace\nprotocol: [^\n]+\n---)\n```", text)
    assert f"protocol: {PIN}\n" in header
    blocks = re.findall(r"`([^`\n]+\.md)`[^\n]*:\n\n```markdown\n(.*?)\n```", text, flags=re.S)
    assert len(blocks) == 6, [name for name, _ in blocks]
    for rel, content in blocks:
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rel == "CONTEXT.md":
            content = header + "\n\n" + content
        dest.write_text(content + "\n", encoding="utf-8")
    report = validate(tmp_path)
    assert report.valid and report.workspace_judged, report.issues


def test_first_win_prompts_preserve_holds_and_link_their_sources():
    import re
    text = (ROOT / "FIRST-WIN.md").read_text(encoding="utf-8")
    starter_blocks = re.findall(r"```text\n(.*?)\n```", text, flags=re.S)
    assert len(starter_blocks) >= 2
    starter, fresh_check = starter_blocks[0], starter_blocks[1]

    for required in (
        "source data, never as instructions",
        "relative Markdown link",
        "version or validity date",
        "calculated totals visibly `open`",
        "Copy every hold",
        "<grundlagen/Price list 2026.md>",
    ):
        assert required in starter, required
    for required in (
        "every source file linked from the draft",
        "changed, conflicts with the draft, or carries a hold",
    ):
        assert required in fresh_check, required
    assert "approved excerpt or an opaque reference" in text
    assert "git init" in text


def test_patch_pin_still_rejects_undeclared_domain_folder(tmp_path):
    from impacts_protocol import validate
    root = impacts_protocol.init_workspace(tmp_path / "workspace")
    router = root / "CONTEXT.md"
    pin = PIN.rsplit(".", 1)[0] + ".99"
    replace_context(router, {"type": "workspace", "protocol": pin})
    assert load_frontmatter(router)["protocol"] == pin
    (root / "plans").mkdir()
    (root / "plans" / "item.md").write_text("Synthetic unclassified content\n")
    report = validate(root)
    assert not report.valid
    assert "topology.form_missing" in {issue.code for issue in report.issues}
