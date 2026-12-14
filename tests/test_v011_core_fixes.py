"""Regression tests for v0.11 Core protocol, viewer, CLI JSON, leaf citations, and navigation fixes."""
import json
from pathlib import Path
from runpy import run_path
import subprocess

import pytest

from impacts_protocol import init_workspace, validate
from impacts_protocol.cli import main
from impacts_protocol.model import derive_progress
from impacts_protocol.view import selection, write
from tests import PIN
from tests.test_plan import workspace as plan_workspace, write as write_file
from tests.test_view import render_page, text_content

ROOT = Path(__file__).resolve().parents[1]
NAV_SCRIPT = ROOT / "06_evaluations" / "complexity-budget" / "navigation.py"


def test_viewer_version_mismatch_surfaces_unjudged_in_json_ui_and_noscript(tmp_path, capsys):
    root, _ = plan_workspace(tmp_path)
    context = root / "CONTEXT.md"
    text = context.read_text(encoding="utf-8")
    # Pin an older major.minor release so workspace_judged is False
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.startswith("protocol:"):
            lines[idx] = "protocol: v0.3.0"
            break
    context.write_text("\n".join(lines) + "\n", encoding="utf-8")

    pages = selection.workspace_site(root)
    index = pages["index.html"]
    assert index["workspace_judged"] is False
    assert index["protocol"]["pin"] == "v0.3.0"
    assert index["protocol"]["release"] is not None
    assert index["not_judged"]["path"] == "CONTEXT.md"
    assert "v0.3.0" in index["not_judged"]["message"]

    index["language"] = "en"
    html = write.page_html(index)
    assert "<noscript>" in html
    assert "v0.3.0" in html
    assert "workspace_judged: false" in html

    tree = render_page(tmp_path, html)["sheet"]
    rendered = text_content(tree)
    assert "Workspace not judged under this protocol release" in rendered
    assert "v0.3.0" in rendered

    out = tmp_path / "out"
    rc = main(["view", str(root), "--out", str(out), "--json"])
    assert rc == 0
    captured = capsys.readouterr()
    assert "workspace not judged" in captured.err


def test_noscript_fallback_escapes_hostile_strings_and_lists_links(tmp_path):
    root, _ = plan_workspace(tmp_path)
    pages = selection.workspace_site(root)
    index = pages["index.html"]
    index["language"] = "en"
    index["selection"]["workspace"] = "</script><script>alert(1)</script> __MODEL__ & <b>ws</b>"
    html = write.page_html(index)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<noscript>" in html
    assert "Plan: Site handoff" in html


def test_superseded_achievement_is_none_and_rendered_as_no_claim(tmp_path):
    steps = {"arbeitsschritt:a": {"routen": {"done": "end:ok"}}}
    entry = {"arbeitsschritt_ref": "arbeitsschritt:a", "nummer": 1, "status": "aktiv"}
    progress = derive_progress([entry], steps, {"erreicht": ["end:ok"]}, superseded=True)
    assert progress["status"] == "superseded"
    assert progress["erreicht"] is None

    # Render a superseded Vorgang page model in EN and DE
    model = {
        "format": "impacts-view/5",
        "kind": "vorgang",
        "language": "en",
        "selection": {"hauptprozess": "hauptprozess:p", "revision": "git-tree:" + "0" * 40, "vorgang": "vorgaenge/v1"},
        "issues": [],
        "nodes": [
            {"id": "hauptprozess:p", "kind": "hauptprozess", "title": "P", "parent": None, "children": ["teilprozess:t"],
             "path": "hauptprozesse/p/CONTEXT.md", "path_in_revision": "CONTEXT.md", "sha256": "a" * 64,
             "meta": {"id": "hauptprozess:p", "leistung": {"ergebnis": "Out", "kennzahl": "k", "abnahme": ["a"], "erreicht": ["end:ok"]}},
             "sections": []},
            {"id": "teilprozess:t", "kind": "teilprozess", "title": "T", "parent": "hauptprozess:p", "children": ["arbeitsschritt:a"],
             "path": "hauptprozesse/p/t/CONTEXT.md", "path_in_revision": "t/CONTEXT.md", "sha256": "b" * 64,
             "meta": {"id": "teilprozess:t"}, "sections": []},
            {"id": "arbeitsschritt:a", "kind": "arbeitsschritt", "title": "A", "parent": "teilprozess:t", "children": [],
             "path": "hauptprozesse/p/t/a/CONTEXT.md", "path_in_revision": "t/a/CONTEXT.md", "sha256": "c" * 64,
             "meta": {"id": "arbeitsschritt:a", "routen": {"done": "end:ok"}}, "routes": [["done", "end:ok", "ok", "end"]],
             "sections": []},
        ],
        "vorgang": {
            "id": "vorgang:v1", "kind": "vorgang", "title": "V1", "parent": None, "children": [],
            "path": "vorgaenge/v1/CONTEXT.md", "sha256": "d" * 64,
            "meta": {"id": "vorgang:v1", "hauptprozess_revision": "git-tree:" + "0" * 40, "laufpfad": [entry]},
            "sections": [],
        },
        "attempt_phases": ["current"],
        "view": progress,
        "stand": {"kind": "superseded", "entry": 1, "entries": 1, "stufe": "open", "erreicht": None},
        "map": {"label": "P", "kind": "hp", "phase": "", "ref": "hauptprozess:p", "children": []},
    }
    rendered_en = text_content(render_page(tmp_path, write.page_html(model))["head"])
    assert "No achievement claim / Superseded" in rendered_en
    assert "Process result not achieved" not in rendered_en

    model["language"] = "de"
    rendered_de = text_content(render_page(tmp_path, write.page_html(model))["head"])
    assert "Keine Leistungsaussage / Abgelöst" in rendered_de
    assert "Leistung nicht erreicht" not in rendered_de


def test_cli_validate_json_includes_plans(tmp_path, capsys):
    root, _ = plan_workspace(tmp_path)
    rc = main(["validate", str(root), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["plans"]) == 1
    plan = payload["plans"][0]
    assert plan["id"] == "site"
    assert plan["path"] == "delivery/site"
    steps = {s["id"]: s["depends_on"] for s in plan["steps"]}
    assert set(steps["review"]) == {"copy", "design"}


def test_leaf_protocol_citations_checked_in_declared_levels_respecting_gitignore_and_dotfiles(tmp_path):
    root = init_workspace(tmp_path / "ws")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    with (root / "CONTEXT.md").open("a", encoding="utf-8") as out:
        out.write(
            "\nForm: grundlagen/ Knowledge Bundle per topic\n[Foundations](grundlagen/CONTEXT.md)\n"
            "Form: analyse/ Context Map per topic\n[Analysis](analyse/CONTEXT.md)\n"
            "Form: records/ Record Library per record\n[Records](records/CONTEXT.md)\n"
        )
    baseline = validate(root, protocol_source=ROOT).protocol_citations_checked or 0
    write_file(root, ".gitignore", "grundlagen/ignored.md\n")
    write_file(root, "grundlagen/CONTEXT.md", "# Foundations\n\n## Overview\n\n## What to load\n\n[Ops](ops.md)\n")
    write_file(root, "grundlagen/ops.md", "# Ops\n\nValid: `02_protocol/binding.md#execution`\n")
    write_file(root, "grundlagen/ignored.md", "# Ignored\n\nBroken: `02_protocol/does-not-exist.md`\n")
    write_file(root, "grundlagen/.hidden.md", "# Hidden\n\nBroken: `02_protocol/does-not-exist.md`\n")
    write_file(root, "analyse/CONTEXT.md", "# Analysis\n\n## Overview\n\n## What to load\n\n[Pilot](pilot.md)\n")
    write_file(root, "analyse/pilot.md", "# Pilot\n\nBroken: `02_protocol/missing-active-doc.md`\n")
    write_file(root, "records/CONTEXT.md", "# Records\n\n## Overview\n\n## What to load\n\n[R1](r1.md)\n")
    write_file(root, "records/r1.md", "# R1\n\nBroken anchor: `02_protocol/binding.md#no-such-anchor`\n")

    report = validate(root, protocol_source=ROOT)
    assert report.protocol_citations_checked == baseline + 3
    broken = {(i.path, i.code) for i in report.issues}
    assert ("analyse/pilot.md", "topology.link_broken") in broken
    assert ("records/r1.md", "topology.link_broken") in broken
    assert not any(i.path in ("grundlagen/ignored.md", "grundlagen/.hidden.md") for i in report.issues)


def test_navigation_handles_malformed_frontmatter_and_validates_fragments():
    measure = run_path(str(NAV_SCRIPT))["measure"]
    files = {
        "CONTEXT.md": b"[good](target.md#real-heading) [bad-frag](only-bad.md#missing-heading) [dup](dup.md)\n",
        "target.md": b"# Real heading\nBody.\n",
        "only-bad.md": b"# Other heading\nBody.\n",
        "dup.md": b"---\nkey: 1\nkey: 2\n---\n# Dup\n",
    }
    result = measure(files, "CONTEXT.md")
    assert len(result["malformed_frontmatter"]) == 1
    assert result["malformed_frontmatter"][0]["path"] == "dup.md"
    assert len(result["broken_anchors"]) == 1
    assert result["broken_anchors"][0]["target"] == "only-bad.md"
    assert result["broken_anchors"][0]["fragment"] == "missing-heading"
    # Good fragment creates an edge; broken-only fragment does not make only-bad.md reachable
    assert result["paths"]["target.md"]["min_reads"] == 2
    assert result["paths"]["only-bad.md"]["min_reads"] is None


@pytest.mark.parametrize(
    "body",
    [
        "Accept\n======\n",
        "Accept\n------\n",
        "[ref]: https://example.com \"title\"\n",
        "Accept\n======\n\n[ref]: https://example.com\n",
    ],
    ids=["setext-h1", "setext-h2", "link-ref-only", "setext-plus-link-ref"],
)
def test_plan_step_rejects_setext_heading_and_link_ref_only_bodies(tmp_path, body):
    root, folder = plan_workspace(tmp_path)
    step = folder / "03-review.md"
    head = step.read_text(encoding="utf-8").split("---\n", 2)[:2]
    step.write_text("---\n".join(head) + "---\n\n" + body, encoding="utf-8")
    report = validate(root)
    assert not report.valid
    assert any(i.code == "topology.shape" and "visible instruction text" in i.message for i in report.issues)


@pytest.mark.parametrize("mutation", [
    "record-stage",
    "view-file",
    "pipeline-step",
    "hauptprozess-context",
])
def test_view_selection_catches_toctou_mutations_with_pipeline_and_check_forms(tmp_path, monkeypatch, mutation):
    import subprocess
    from impacts_protocol.view import selection

    root = tmp_path / "ws"
    (root / "delivery" / "site").mkdir(parents=True)
    (root / "checks").mkdir()
    (root / "records").mkdir()
    (root / "hauptprozesse" / "demo").mkdir(parents=True)
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    (root / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {PIN}\n---\n# Demo\n\n"
        "Form: delivery/ Pipeline per handoff\n"
        "Form: checks/ Check\n"
        "Form: records/ Record Library per case\n"
        "View: records/board.md | Board\n"
        "[Delivery](delivery/CONTEXT.md)\n"
        "[Records](records/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (root / "checks" / "CONTEXT.md").write_text("# Checks\n", encoding="utf-8")
    (root / "delivery" / "CONTEXT.md").write_text("# Delivery\n\n[Site](site/CONTEXT.md)\n", encoding="utf-8")
    (root / "delivery" / "site" / "CONTEXT.md").write_text(
        "---\ntype: pipeline\n---\n# Site\n\n[Step](01-step.md)\n", encoding="utf-8"
    )
    step_path = root / "delivery" / "site" / "01-step.md"
    step_path.write_text(
        "---\nowner: human:lead\nphase: step\ndepends_on: []\ncheck: manual\n---\n# Step\n\nDo the work.\n",
        encoding="utf-8",
    )
    (root / "records" / "CONTEXT.md").write_text(
        "# Records\n\n## Overview\n\n## What to load\n\n- [Board](board.md)\n- [Case](case.md)\n",
        encoding="utf-8",
    )
    (root / "records" / "case.md").write_text("# Case\n\nStage: draft\n", encoding="utf-8")
    (root / "records" / "board.md").write_text("# Board\n\nBEFORE_EDIT\n", encoding="utf-8")
    hp_context = root / "hauptprozesse" / "demo" / "CONTEXT.md"
    hp_context.write_text(
        "---\ntype: hauptprozess\nid: hauptprozess:demo\n"
        "leistung:\n  ergebnis: Demo\n  kennzahl: count\n  abnahme: [done]\n"
        "einstieg_ref: arbeitsschritt:do\n---\n# Demo\n\nOriginal description.\n",
        encoding="utf-8",
    )
    assert selection._declared_top_level_forms(root) == {
        "delivery": "Pipeline",
        "checks": "Check",
        "records": "Record Library",
    }

    orig_validate = selection.validate

    def mutate_during_validate(path):
        rep = orig_validate(path)
        if mutation == "record-stage":
            (root / "records" / "case.md").write_text("# Case\n\nStage: MUTATED_STAGE\n", encoding="utf-8")
        elif mutation == "view-file":
            (root / "records" / "board.md").write_text("# Board\n\nMUTATED_VIEW_CONTENT\n", encoding="utf-8")
        elif mutation == "pipeline-step":
            step_path.write_text(
                "---\nowner: human:lead\nphase: step\ndepends_on: []\ncheck: manual\n---\n# Step\n",
                encoding="utf-8",
            )
        elif mutation == "hauptprozess-context":
            hp_context.write_text(
                hp_context.read_text(encoding="utf-8").replace("Original description.", "MUTATED_HP."),
                encoding="utf-8",
            )
        return rep

    monkeypatch.setattr(selection, "validate", mutate_during_validate)
    with pytest.raises(SystemExit, match="nothing was written"):
        selection.workspace_site(root)


def test_record_stages_ignores_html_comments_and_indented_code():
    from impacts_protocol.view.selection import record_stages

    assert record_stages("<!--\nStage: hidden\n-->\n") == {}
    assert record_stages("# Rec\n\n<!--\nStage: hidden-in-comment\n-->\n") == {}
    assert record_stages("# Rec\n\n    Stage: hidden-in-indented-code\n") == {}
    assert record_stages("# Rec\n\nStage: active\n") == {"": "active"}
