"""W5 derived projections: Core execution state and linked record stages only."""
from copy import deepcopy
import json
from pathlib import Path

from jsonschema import Draft202012Validator
import pytest

from impacts_protocol.view import project, selection, write
from tests.support import read_context, write_context
from tests.test_view import CASE_COL, REVIEW_STEP, STEP_PREFIX, _workspace, render_page, text_content


def test_execution_projection_delegates_to_core(monkeypatch):
    calls = []
    sentinel = object()

    def core(*args, **kwargs):
        calls.append((args, kwargs))
        return sentinel

    monkeypatch.setattr(project, "derive_progress", core)
    nodes = [
        {"kind": "process", "meta": {"result": {"achieved": ["end:ok"]}}},
        {"kind": "step", "id": "step:a", "meta": {"routes": {}}},
    ]
    entries = [{"status": "waiting"}]
    assert project.phases(nodes, entries, superseded=True) is sentinel
    assert calls == [((entries, {"step:a": {"routes": {}}}, {"achieved": ["end:ok"]}), {"superseded": True})]


def projections(tmp_path):
    root = _workspace(tmp_path)
    model = selection.single_case(root / CASE_COL / "video-001/CONTEXT.md")
    assert not model["issues"]
    return root, model


def test_due_list_uses_core_wait_state_and_sorts_instants_and_unknown_due(tmp_path):
    _, base = projections(tmp_path)
    pages = {}
    for name, status, due in [
        ("tbd", "waiting", "TBD"),
        ("later", "waiting", "2026-11-10T09:30:00+00:00"),
        ("first", "waiting", "2026-11-10T10:00:00+01:00"),
        ("missing", "waiting", None),
        ("superseded", "superseded", None),
        ("ended", "ended", None),
        ("stopped", "aborted", None),
        ("between", "between", None),
        ("active", "active", None),
    ]:
        m = deepcopy(base)
        # Contradictory raw status is deliberate: only Core's result selects open waits.
        m["view"]["status"] = status
        m["case"]["meta"]["attempts"][-1]["status"] = "active"
        m["case"]["meta"]["attempts"][-1]["resume"] = {"due": due}
        pages[name] = m
    pages["refused"] = {"kind": "case", "issues": ["bad"]}
    pages["old"] = {"kind": "case", "issues": [], "not_judged": {"protocol": "v0.3.32"}}
    rows = project.due_list(pages)
    assert [r["page"] for r in rows] == ["first", "later", "tbd", "missing"]
    assert [r["step"] for r in rows] == ["step:review"] * 4
    assert rows[0]["unknown_due"] is False and rows[0]["missing_due"] is False
    assert rows[2]["due"] == "TBD" and rows[2]["unknown_due"] is True and rows[2]["missing_due"] is False
    assert rows[-1]["missing_due"] is True


def test_step_queues_keep_revision_status_and_unopened_successor(tmp_path):
    _, base = projections(tmp_path)
    pages = {}
    for name, status in [
        ("a", "active"),
        ("w", "waiting"),
        ("z", "between"),
        ("end", "ended"),
        ("stop", "aborted"),
        ("old", "superseded"),
    ]:
        m = deepcopy(base)
        m["view"]["status"] = status
        m["view"]["number"] = None if status == "between" else 1
        pages[name] = m
    other = deepcopy(pages["a"])
    other["selection"]["revision"] = "git-tree:" + "f" * 40
    pages["other-revision"] = other
    pages["refused"] = {"kind": "case", "issues": ["bad"]}
    pages["unjudged"] = {"kind": "case", "issues": [], "not_judged": {"protocol": None}}
    queues = project.step_queues(pages)
    review_id = f"{STEP_PREFIX}:{REVIEW_STEP}"
    start_id = f"{STEP_PREFIX}:start"
    current = next(
        q for q in queues if q["revision"] == base["selection"]["revision"] and q["step"] == review_id
    )
    assert [(r["page"], r["status"], r["number"]) for r in current["cases"]] == [
        ("a", "active", 1),
        ("w", "waiting", 1),
        ("z", "between", None),
    ]
    assert all(not q["cases"] for q in queues if q["step"] == start_id)
    assert (
        next(q for q in queues if q["revision"] == other["selection"]["revision"] and q["step"] == review_id)["cases"][0]["page"]
        == "other-revision"
    )


def test_funnel_counts_record_addresses_not_runs_or_execution(tmp_path):
    from impacts_protocol import validate

    root, base = projections(tmp_path)
    path = root / CASE_COL / "video-001/CONTEXT.md"
    if (root / "records/brief.md").is_file():
        (root / "records/brief.md").unlink()
    record = root / "records/lot/subject.md"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("Stage: submitted\n", encoding="utf-8")
    (root / "records/lot/CONTEXT.md").write_text(
        "# Lots\n\n## What to load\n\n- [Subject](subject.md)\n\n## Overview\n",
        encoding="utf-8",
    )
    (root / "records/CONTEXT.md").write_text(
        "# Records\n\n## What to load\n\n- [Lots](lot/CONTEXT.md)\n\n## Overview\n\n"
        "Form: lot/ Record Library per lot\n",
        encoding="utf-8",
    )
    root_ctx = root / "CONTEXT.md"
    if "Form: records/" not in root_ctx.read_text(encoding="utf-8"):
        with root_ctx.open("a", encoding="utf-8") as router:
            router.write("\nForm: records/ Record Library per record\n[Records](records/CONTEXT.md)\n")
    write_context(path, read_context(path), "## Subject\n\n[Lot](../../records/lot/subject.md)\n")
    assert validate(root).valid
    model = selection.single_case(path)
    assert model["subject"] == {"record": "records/lot/subject.md", "stage": "submitted"}
    ended = deepcopy(model)
    ended["view"]["status"] = "ended"
    second = deepcopy(model)
    second["subject"] = {"record": "records/lot/subject.md#second", "stage": "lost"}
    rows = project.funnel({"first": model, "same": ended, "second": second, "unlinked": base})
    assert rows == [
        {"stage": "lost", "count": 1, "records": ["records/lot/subject.md#second"]},
        {"stage": "submitted", "count": 1, "records": ["records/lot/subject.md"]},
    ]
    # A stage conflict is a gap; execution success never resolves it.
    ended["subject"]["stage"] = "awarded"
    assert project.funnel({"first": model, "same": ended})[0]["stage"] == "open"
    record.write_text("Stage: submitted\nStage: awarded\n", encoding="utf-8")
    assert selection.single_case(path)["subject"]["stage"] == "open"


def test_overview_renders_views_and_gate_none_is_schema_impossible(tmp_path):
    root, _ = projections(tmp_path)
    overview = selection.workspace_site(root)["index.html"]
    assert overview["step_queues"] and overview["due_list"] == []
    rendered = render_page(tmp_path, write.page_html({**overview, "language": "en"}))
    text = text_content(rendered["sheet"])
    assert "Due list" in text and "Subject stages" in text and "Queues per step" in text
    schema_path = Path("02_protocol/schemas/step.schema.json")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    gate = schema["properties"]["gate"]
    assert gate == {"const": "human"}
    assert "gate" not in schema["required"]
    assert Draft202012Validator(gate).is_valid("human")
    assert not Draft202012Validator(gate).is_valid("none")
    page = Path("src/impacts_protocol/view/page.html").read_text(encoding="utf-8")
    assert 'gate === "none"' not in page and "const STATUS =" not in page


def test_record_only_funnel_uses_stage_lines_and_anchored_rows(tmp_path):
    root, _ = projections(tmp_path)
    (root / "records").mkdir(exist_ok=True)
    if not (root / "records/CONTEXT.md").is_file():
        (root / "records/CONTEXT.md").write_text("# Records\n\n## What to load\n\n## Overview\n\n", encoding="utf-8")
    if "Form: records/" not in (root / "CONTEXT.md").read_text(encoding="utf-8"):
        with (root / "CONTEXT.md").open("a", encoding="utf-8") as router:
            router.write("\nForm: records/ Record Library per record\n[Records](records/CONTEXT.md)\n")
    (root / "records/unlinked.md").write_text("Stage: candidate\n", encoding="utf-8")
    (root / "records/lots.md").write_text(
        "| ID | Stage |\n|---|---|\n"
        '| <a id="A"></a> A | submitted |\n'
        '| <a id="B"></a> B | lost |\n'
        '| <a id="C"></a> C | awarded |\n'
        '| <a id="C"></a> C | awarded |\n',
        encoding="utf-8",
    )
    (root / "records/ignored.md").symlink_to(root / "records/unlinked.md")
    rows = selection.workspace_site(root)["index.html"]["funnel"]
    assert rows == [
        {"stage": "candidate", "count": 1, "records": ["records/unlinked.md"]},
        {"stage": "lost", "count": 1, "records": ["records/lots.md#B"]},
        {"stage": "open", "count": 1, "records": ["records/lots.md#C"]},
        {"stage": "submitted", "count": 1, "records": ["records/lots.md#A"]},
    ]


def test_record_change_during_generation_refuses_output(tmp_path, monkeypatch):
    root, _ = projections(tmp_path)
    (root / "records").mkdir(exist_ok=True)
    if not (root / "records/CONTEXT.md").is_file():
        (root / "records/CONTEXT.md").write_text("# Records\n\n## What to load\n\n## Overview\n\n", encoding="utf-8")
    if "Form: records/" not in (root / "CONTEXT.md").read_text(encoding="utf-8"):
        with (root / "CONTEXT.md").open("a", encoding="utf-8") as router:
            router.write("\nForm: records/ Record Library per record\n[Records](records/CONTEXT.md)\n")
    record = root / "records/unlinked.md"
    record.write_text("Stage: candidate\n", encoding="utf-8")
    original = selection.case_page

    def changing(*args, **kwargs):
        model = original(*args, **kwargs)
        record.write_text("Stage: submitted\n", encoding="utf-8")
        return model

    monkeypatch.setattr(selection, "case_page", changing)
    with pytest.raises(SystemExit, match="a record or HEAD changed"):
        selection.workspace_site(root)
