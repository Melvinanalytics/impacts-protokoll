"""v0.13.0 schema, validator and generator hardening tests."""

from __future__ import annotations

from pathlib import Path
import pytest

from impacts_protocol.generator import init_workspace, template_text
from impacts_protocol.validator import validate
from tests import PIN


def _make_workspace(tmp_path: Path, step_frontmatter: str) -> Path:
    root = tmp_path / "ws"
    (root / "processes/demo/01-step").mkdir(parents=True)
    (root / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {PIN}\n---\n",
        encoding="utf-8",
    )
    (root / "processes/demo/CONTEXT.md").write_text(
        "---\ntype: process\nid: process:demo\nresult:\n"
        "  summary: Demo result\n  metric: Lead time\n  acceptance:\n    - Checked\n"
        "entry_ref: step:step\n---\n",
        encoding="utf-8",
    )
    (root / "processes/demo/01-step/CONTEXT.md").write_text(
        f"---\n{step_frontmatter.strip()}\n---\nBody\n",
        encoding="utf-8",
    )
    return root


def test_authority_bound_evidence_scalar_and_array_require_human_gate(tmp_path: Path):
    for label, evidence_yaml in (
        ("scalar", "evidence:\n  output/decision.md: Authority-bound"),
        ("array", "evidence:\n  output/decision.md:\n    - Environment-bound\n    - Authority-bound"),
    ):
        root = _make_workspace(
            tmp_path / label,
            f"""
type: step
id: step:step
inputs: [material/in.md]
outputs: [output/decision.md]
check: Checked
{evidence_yaml}
routes:
  done: end:done
""",
        )
        report = validate(root)
        assert not report.valid
        assert any(i.code == "process.gate" and "Authority-bound" in i.message for i in report.issues)


def test_composite_evidence_with_human_gate_and_human_owner_passes(tmp_path: Path):
    root = _make_workspace(
        tmp_path,
        """
type: step
id: step:step
inputs: [material/in.md]
outputs: [output/decision.md]
check: Checked
owner: human:release-lead
evidence:
  output/decision.md:
    - Environment-bound
    - Authority-bound
gate: human
routes:
  approved: end:done
  rejected: end:rejected
""",
    )
    report = validate(root)
    assert report.valid, report.issues


def test_human_owner_without_gate_and_sacred_preparation_remain_valid(tmp_path: Path):
    """Operational human work and sacred preparation steps need no human approval gate."""
    root = _make_workspace(
        tmp_path,
        """
type: step
id: step:step
inputs: [material/in.md]
outputs: [output/brief.md]
check: Checked
owner: human:advisor
evidence:
  output/brief.md: Artifact-bound
customer_touchpoint: sacred
routes:
  fertig: end:done
""",
    )
    report = validate(root)
    assert report.valid, report.issues


@pytest.mark.parametrize(
    "bad_owner",
    ["agent", "agent:drafter", "system:erp", "external:client", "human:", "human:   ", "human or agent"],
)
def test_human_gate_rejects_non_human_owner(tmp_path: Path, bad_owner: str):
    root = _make_workspace(
        tmp_path,
        f"""
type: step
id: step:step
inputs: [material/in.md]
outputs: [output/decision.md]
check: Checked
owner: "{bad_owner}"
gate: human
routes:
  approved: end:done
  rejected: end:rejected
""",
    )
    report = validate(root)
    assert not report.valid
    assert any(i.code == "process.gate" and "requires a human owner" in i.message for i in report.issues)


def test_undeclared_evidence_output_path_is_rejected(tmp_path: Path):
    root = _make_workspace(
        tmp_path,
        """
type: step
id: step:step
inputs: [material/in.md]
outputs: [output/actual.md]
check: Checked
evidence:
  output/ghost.md: Artifact-bound
routes:
  done: end:done
""",
    )
    report = validate(root)
    assert not report.valid
    assert any(i.code == "process.gate" and "output/ghost.md" in i.message for i in report.issues)


@pytest.mark.parametrize(
    "label,step_yaml",
    [
        (
            "id-newline",
            'type: step\nid: "step:step\\n"\ninputs: [material/in.md]\noutputs: [output/a.md]\ncheck: ok\nroutes:\n  done: end:done',
        ),
        (
            "outputs-newline",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs:\n  - "output/a.md\\n"\ncheck: ok\nroutes:\n  done: end:done',
        ),
        (
            "route-key-newline",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs: [output/a.md]\ncheck: ok\nroutes:\n  "done\\n": end:done',
        ),
        (
            "route-target-newline",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs: [output/a.md]\ncheck: ok\nroutes:\n  done: "end:done\\n"',
        ),
        (
            "outputs-unicode-line-sep",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs:\n  - "output/a.md\\u2028"\ncheck: ok\nroutes:\n  done: end:done',
        ),
        (
            "owner-newline",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs: [output/a.md]\ncheck: ok\nowner: "human\\nagent"\nroutes:\n  done: end:done',
        ),
        (
            "owner-embedded-nul",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs: [output/a.md]\ncheck: ok\nowner: "human:a\\u0000b"\ngate: human\nroutes:\n  approved: end:done\n  rejected: end:rejected',
        ),
        (
            "owner-embedded-del",
            'type: step\nid: step:step\ninputs: [material/in.md]\noutputs: [output/a.md]\ncheck: ok\nowner: "human:a\\u007fb"\ngate: human\nroutes:\n  approved: end:done\n  rejected: end:rejected',
        ),
    ],
)
def test_multiline_trailing_newlines_are_rejected_by_schema(tmp_path: Path, label: str, step_yaml: str):
    root = _make_workspace(tmp_path / label, step_yaml)
    report = validate(root)
    assert not report.valid
    assert any(i.code == "schema.invalid" for i in report.issues)


def test_valid_accented_and_supplementary_unicode_paths_remain_accepted(tmp_path: Path):
    root = _make_workspace(
        tmp_path,
        """
type: step
id: step:step
inputs: ["material/café.md"]
outputs: ["output/über-😀.md"]
check: Checked
owner: human:müller
routes:
  done: end:done
""",
    )
    report = validate(root)
    assert report.valid, report.issues


def test_opposing_gate_routes_sharing_terminal_pass_structure_only(tmp_path: Path):
    root = _make_workspace(
        tmp_path,
        """
type: step
id: step:step
inputs: [material/in.md]
outputs: [output/decision.md]
check: Checked
gate: human
routes:
  approved: end:logged
  rejected: end:logged
""",
    )
    report = validate(root)
    assert report.valid, report.issues


def test_german_templates_strip_internal_translation_marker_on_emit(tmp_path: Path):
    for kind in ("process", "step", "case", "provenance", "level"):
        rendered = template_text(kind, language="de")
        assert "<!-- Translation source:" not in rendered
    ws = init_workspace(tmp_path / "de-ws", language="de")
    assert "<!-- Translation source:" not in (ws / "CONTEXT.md").read_text(encoding="utf-8")
    assert "<!-- Translation source:" not in (ws / "AGENTS.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("line", [
    r'check: "\uD800"',
    r'check: "\uDC00"',
    r'inputs: ["material/\uD800.md"]',
    r'outputs: ["output/\uD800.md"]',
    r'owner: "human:\uDC00"',
    r'evidence: {"output/\uD800.md": Artifact-bound}',
])
def test_unencodable_frontmatter_is_rejected_at_decode(tmp_path, line):
    fields = {
        "type": "step", "id": "step:step",
        "inputs": "[material/in.md]", "outputs": "[output/a.md]",
        "check": "ok", "routes": "{done: end:done}",
    }
    key, value = line.split(": ", 1)
    fields[key] = value
    root = _make_workspace(tmp_path, "\n".join(f"{k}: {v}" for k, v in fields.items()))
    report = validate(root)
    assert not report.valid
    assert any(i.code == "format.invalid" and "UTF-8" in i.message for i in report.issues)
