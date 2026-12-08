from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

ROOT = Path(__file__).resolve().parents[1]

import impacts_protocol
from impacts_protocol.cli import main
from impacts_protocol.io import load_frontmatter


def _init_workspace(target: Path) -> Path:
    initializer = getattr(impacts_protocol, "init_workspace", None)
    if initializer is None:
        pytest.fail("public init_workspace is missing")
    return initializer(target)


def test_init_creates_only_minimal_workspace():
    with TemporaryDirectory() as directory:
        target = Path(directory) / "workspace"

        root = _init_workspace(target)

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
        assert load_frontmatter(root / "CONTEXT.md") == {"type": "workspace", "protocol": "v0.10.0"}


def test_cli_init_needs_no_customer_argument():
    with TemporaryDirectory() as directory:
        target = Path(directory) / "workspace"

        assert main(["init", str(target)]) == 0
        assert target.is_dir()


def test_init_is_atomic_when_target_exists():
    with TemporaryDirectory() as directory:
        target = Path(directory) / "workspace"
        target.mkdir()
        marker = target / "keep"
        marker.write_text("keep", encoding="utf-8")

        with pytest.raises(FileExistsError):
            _init_workspace(target)

        assert marker.read_text(encoding="utf-8") == "keep"
        assert list(target.iterdir()) == [marker]


def test_init_router_body_states_the_operating_contract():
    with TemporaryDirectory() as directory:
        root = _init_workspace(Path(directory) / "workspace")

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


def test_init_never_touches_an_existing_gitignore(tmp_path):
    target = tmp_path / "workspace"
    target.mkdir()
    (target / ".gitignore").write_text("mine\n")
    with pytest.raises(FileExistsError):
        _init_workspace(target)
    assert (target / ".gitignore").read_text() == "mine\n"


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
    import tomllib
    from impacts_protocol import validate

    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    text = (ROOT / "FIRST-WIN.md").read_text(encoding="utf-8")
    blocks = re.findall(r"`([^`\n]+\.md)`[^\n]*:\n\n```markdown\n(.*?)\n```", text, flags=re.S)
    assert len(blocks) == 6, [name for name, _ in blocks]
    for rel, content in blocks:
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if rel == "CONTEXT.md":
            content = f"---\ntype: workspace\nprotocol: v{version}\n---\n\n" + content
        dest.write_text(content + "\n", encoding="utf-8")
    report = validate(tmp_path)
    assert report.valid, [(i.code, i.path, i.message) for i in report.issues]


def test_first_win_starter_contract_and_handoff_preservation(tmp_path):
    import re
    import tomllib
    from impacts_protocol import validate

    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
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
    assert f"protocol: v{version}" in text
    assert "approved excerpt or an opaque reference" in text
    assert "git init" in text

    # Exercise a promoted starter-shaped folder with a spaced filename and a linked customer hold.
    (tmp_path / "grundlagen").mkdir()
    (tmp_path / "records" / "offer-o1").mkdir(parents=True)
    (tmp_path / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: v{version}\n---\n\n"
        "# Synthetic starter workspace\nWorking language: en\n\n"
        "Form: grundlagen/ Knowledge Bundle per topic\n"
        "Form: records/ Record Library per offer\n\n"
        "- [Foundations](grundlagen/CONTEXT.md)\n"
        "- [Offers](records/CONTEXT.md)\n"
        "- [Offer O-1 draft](records/offer-o1/draft.md)\n",
        encoding="utf-8",
    )
    (tmp_path / "grundlagen" / "CONTEXT.md").write_text(
        "# Foundations\n## What to load\nLoad price sheet.\n## Overview\n"
        "- [Price list 2026](<Price list 2026.md>)\n",
        encoding="utf-8",
    )
    (tmp_path / "grundlagen" / "Price list 2026.md").write_text(
        "# Synthetic price list (valid 2026-01-01)\nUnit P-10: EUR 50.\n",
        encoding="utf-8",
    )
    (tmp_path / "records" / "CONTEXT.md").write_text(
        "# Offers\n## What to load\nOpen named offer.\n## Overview\n"
        "- [Offer O-1](offer-o1/)\n",
        encoding="utf-8",
    )
    (tmp_path / "records" / "offer-o1" / "hold-note.md").write_text(
        "# Hold note\nDo not release O-1. Buyer approval withheld.\n",
        encoding="utf-8",
    )
    (tmp_path / "records" / "offer-o1" / "draft.md").write_text(
        "# Offer O-1 draft\n"
        "Hold: Do not release O-1. Buyer approval withheld ([hold note](hold-note.md)).\n"
        "Price basis: EUR 50 per [Price list 2026](<../../grundlagen/Price list 2026.md>) (valid 2026-01-01); total open until checked.\n",
        encoding="utf-8",
    )

    report = validate(tmp_path)
    assert report.valid, [(i.code, i.path, i.message) for i in report.issues]
    draft_text = (tmp_path / "records" / "offer-o1" / "draft.md").read_text(encoding="utf-8")
    assert "Buyer approval withheld" in draft_text
    assert "(hold-note.md)" in draft_text
    assert "(<../../grundlagen/Price list 2026.md>)" in draft_text


@pytest.mark.parametrize("pin", ["v0.10.0", "v0.10.1", "v0.10.99"])
def test_patch_pins_still_reject_undeclared_domain_folder(tmp_path, pin):
    from impacts_protocol import validate
    root = impacts_protocol.init_workspace(tmp_path / "workspace")
    router = root / "CONTEXT.md"
    router.write_text(router.read_text().replace("protocol: v0.10.0", f"protocol: {pin}"))
    assert load_frontmatter(router)["protocol"] == pin
    (root / "plans").mkdir()
    (root / "plans" / "item.md").write_text("Synthetic unclassified content\n")
    report = validate(root)
    assert not report.valid
    assert "topology.form_missing" in {issue.code for issue in report.issues}
