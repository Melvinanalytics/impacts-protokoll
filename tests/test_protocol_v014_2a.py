"""Positive v0.14.0 protocol anchor, Morphological Oracle, Commitment record, and reader-inventory tests."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys

from impacts_protocol.cli import main as cli_main
from impacts_protocol.view import blocks, project, selection
from tests.test_public_release import anchors, prose

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "02_protocol"


def test_v014_protocol_anchors_and_human_view_surfaces() -> None:
    """Verify canonical v0.14.0 protocol anchors, outcome/commercial vocabularies, and `#human-view` documentation."""
    for canonical in ("impacts-method.md", "ontology.md", "binding.md"):
        assert (PROTOCOL / canonical).is_file()

    method_text = (PROTOCOL / "impacts-method.md").read_text(encoding="utf-8")
    method_anchors = anchors(method_text)
    intro = method_text.split("## Capture business meaning", 1)[0]
    linked_targets = set(re.findall(r"\]\(#([a-z0-9\-]+)\)", intro))
    for expected in (
        "identify",
        "reverse-engineer-a-product-or-service",
        "minimize",
        "perfect",
        "augment",
        "construct",
        "test",
        "scale",
    ):
        assert expected in linked_targets and expected in method_anchors

    for extra_anchor in ("emerging-projects", "pre-post-measurement", "reviewed-correction", "human-view"):
        assert extra_anchor in method_anchors

    human_view = method_text.split("## Human view", 1)[1].split("\n## ", 1)[0]
    assert "impacts-view/6" in human_view or "matrix" in human_view.lower()
    assert "guide.html" in human_view or "navigation guide" in human_view.lower()
    assert "legacy" in human_view.lower()

    ontology_text = (PROTOCOL / "ontology.md").read_text(encoding="utf-8")
    ontology_anchors = anchors(ontology_text)
    assert {"authority", "outcome-and-carrier", "commercial-relationships", "enforcement-and-completion"} <= ontology_anchors
    for noun in ("Determination", "Artifact", "Attestation", "Commitment", "Effect"):
        assert f"| {noun} |" in ontology_text
    for token in (
        "`prospect`",
        "`requester`",
        "`contracting buyer`",
        "`payer`",
        "`active recipient`",
        "`opportunity`",
        "`offer`",
        "`commitment`",
        "`shared readiness`",
        "`accepted fulfillment`",
    ):
        assert token in ontology_text

    binding_text = (PROTOCOL / "binding.md").read_text(encoding="utf-8")
    binding_anchors = anchors(binding_text)
    for expected_binding in (
        "process-tree-rules",
        "decision-results-and-triggers",
        "signals-and-human-gates",
        "visible-output-and-handoff",
        "dependency-plans",
        "waits",
    ):
        assert expected_binding in binding_anchors

    zuschnitt_text = (PROTOCOL / "impacts-architect/references/zuschnitt.md").read_text(encoding="utf-8")
    zuschnitt_anchors = anchors(zuschnitt_text)
    assert {"result", "process", "step", "choose-how-to-deliver", "automation-boundary"} <= zuschnitt_anchors
    for executor_label in ("`Deterministic system:`", "`Classifier:`", "`Agent:`", "`Human:`"):
        assert executor_label in zuschnitt_text


def test_morphological_oracle_section_order_and_sample_contract(tmp_path: Path) -> None:
    """Verify decision-first `Frame -> Compare -> Check` order and `sample-finish` CLI execution (`exact_count == 3`)."""
    skill_path = PROTOCOL / "morphological-oracle/SKILL.md"
    skill_text = skill_path.read_text(encoding="utf-8")
    clean = prose(skill_text)

    idx_frame = clean.index("## Frame the choice")
    idx_compare = clean.index("## Compare a change")
    idx_check = clean.index("## Check one choice")
    assert idx_frame < idx_compare < idx_check

    first_json = re.search(r"```json\n(.*?)\n```", skill_text, re.DOTALL)
    assert first_json is not None and '"id": "sample-finish"' in first_json.group(1)

    box_file = tmp_path / "box.json"
    box_file.write_text(first_json.group(1), encoding="utf-8")
    oracle_script = PROTOCOL / "morphological-oracle/scripts/oracle_run.py"
    run_proc = subprocess.run(
        [sys.executable, str(oracle_script), "--contract", str(box_file)],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(run_proc.stdout)
    assert payload["status"] == "ok" and payload["decision"]["exact_count"] == 3

    ctx_text = (PROTOCOL / "CONTEXT.md").read_text(encoding="utf-8")
    assert "[Morphological Oracle](morphological-oracle/SKILL.md)" in ctx_text


def test_commitment_record_data_kind_and_parser_labels_inventory(tmp_path: Path) -> None:
    """Verify `Commitment record` is the sole active commitment `DATA_KINDS` entry and `parse_declared_handoffs` is inventoried."""
    assert "Commitment record" in project.DATA_KINDS
    assert "Commitment" not in project.DATA_KINDS
    assert not hasattr(project, "LEGACY_DATA_KINDS")

    step_node = lambda body: {"sections": blocks.document(body, 1)[2]}
    assert project.source_kinds(
        step_node("## Inputs\n- Source input: `records/order.md`\n- Data kind: `Commitment record`\n")
    ) == [{"input": "records/order.md", "kind": "Commitment record"}]
    assert project.source_kinds(
        step_node("## Inputs\n- Source input: `records/legacy.md`\n- Data kind: `Commitment`\n")
    ) == [{"input": "records/legacy.md", "kind": None}]

    # Orphan `Data kind` after subheading, paragraph, `<pre>`, or HTML comment never inherits prior `Source input` (`S5`).
    assert project.source_kinds(
        step_node(
            "## Inputs\n"
            "- Source input: `records/order.md`\n\n"
            "Separate prose paragraph.\n\n"
            "- Data kind: `Foundations`\n\n"
            "<pre>\n- Source input: `records/pre.md`\n- Data kind: `Foundations`\n</pre>\n\n"
            "<!--\n## Archived\n- Source input: `records/old.md`\n- Data kind: `Foundations`\n-->\n"
        )
    ) == [{"input": None, "kind": "Foundations"}]

    formwahl_text = (PROTOCOL / "impacts-architect/references/formwahl.md").read_text(encoding="utf-8")
    assert "| Commitment record |" in formwahl_text

    parser_labels = (PROTOCOL / "impacts-architect/references/parser-labels.md").read_text(encoding="utf-8")
    assert "`Commitment record`" in parser_labels
    assert "src/impacts_protocol/view/project.py:parse_declared_handoffs" in parser_labels

    # Shipped flat `process.md` + `step.md` templates validate and project `Commitment record` cleanly.
    proc_dir = tmp_path / "processes/review-case"
    step_check_dir = proc_dir / "10-check"
    step_decide_dir = proc_dir / "20-decide"
    step_check_dir.mkdir(parents=True)
    step_decide_dir.mkdir(parents=True)
    (proc_dir / "CONTEXT.md").write_text((PROTOCOL / "templates/process.md").read_text(encoding="utf-8"), encoding="utf-8")

    step_tpl = (PROTOCOL / "templates/step.md").read_text(encoding="utf-8")
    proc_meta = (proc_dir / "CONTEXT.md").read_text(encoding="utf-8")
    entry_match = re.search(r"^entry_ref:\s*(step:[a-z0-9-]+)\s*$", proc_meta, re.M)
    assert entry_match is not None
    entry_id = entry_match.group(1)
    step_id_match = re.search(r"^id:\s*(step:[a-z0-9-]+)\s*$", step_tpl, re.M)
    assert step_id_match is not None
    raw_step_id = step_id_match.group(1)
    decide_id = "step:finalize" if raw_step_id == entry_id else raw_step_id
    decide_doc = step_tpl.replace(f"id: {raw_step_id}", f"id: {decide_id}", 1)

    check_doc = "\n".join(
        line for line in step_tpl.splitlines()
        if not line.startswith("gate:") and not line.startswith("owner:")
    )
    check_doc = re.sub(
        r"(?m)^routes:\n(?:  [^\n]+\n)+",
        f"routes:\n  checked: {decide_id}\n",
        check_doc.replace(f"id: {raw_step_id}", f"id: {entry_id}", 1),
        count=1,
    ).replace("`Foundations`", "`Commitment record`")
    (step_check_dir / "CONTEXT.md").write_text(check_doc, encoding="utf-8")
    (step_decide_dir / "CONTEXT.md").write_text(decide_doc, encoding="utf-8")

    assert cli_main(["validate", str(proc_dir)]) == 0
    page_fn = getattr(selection, "process_page", None) or selection.hauptprozess_page
    proc_page = page_fn(proc_dir)
    assert not proc_page["issues"]
    kinds_by_id = {n["id"]: n["source_kinds"][0]["kind"] for n in proc_page["nodes"] if n["kind"] in {"step", "arbeitsschritt"}}
    assert kinds_by_id[entry_id] == "Commitment record"
