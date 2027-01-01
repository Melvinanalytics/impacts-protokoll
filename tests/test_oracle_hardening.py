"""Regression tests for P0/P1 oracle hardening and protocol Markdown anchor integrity."""

from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

from impacts_protocol import validate
from impacts_protocol.cli import main
from impacts_protocol.hashing import file_sha256
from impacts_protocol.io import load_yaml_strict
from impacts_protocol.view import site_model
from impacts_protocol.view.selection import record_stages
from tests.support import (
    committed_workspace,
    entry_active,
    entry_completed,
    make_attempt,
    read_context,
    replace_context,
    write_vorgang,
)

ROOT = Path(__file__).resolve().parents[1]
CHECK_PATH = ROOT / "06_evaluations" / "complexity-budget" / "check.py"
BUDGET_PATH = ROOT / "06_evaluations" / "complexity-budget" / "budget.yaml"


def _check_module():
    spec = spec_from_file_location("impacts_complexity_budget_hardening", CHECK_PATH)
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_p0_1_budget_initial_release_tag_cannot_bypass_git_release_tag():
    check = _check_module()
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        history = tmp / "history"
        baseline = history / "06_evaluations/complexity-budget/budget.yaml"
        baseline.parent.mkdir(parents=True)
        baseline.write_text(BUDGET_PATH.read_text(encoding="utf-8"), encoding="utf-8")
        subprocess.run(["git", "init", "-b", "main", str(history)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(history), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(history), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(history), "add", "."], check=True)
        subprocess.run(["git", "-C", str(history), "commit", "-m", "v0.3 baseline"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(history), "tag", "v0.3.21"], check=True)
        (history / "marker").write_text("next", encoding="utf-8")
        subprocess.run(["git", "-C", str(history), "add", "marker"], check=True)
        subprocess.run(["git", "-C", str(history), "commit", "-m", "next"], check=True, capture_output=True)

        mutated = load_yaml_strict(BUDGET_PATH.read_text(encoding="utf-8"))
        mutated["limits"]["root_dirs"] = 6
        mutated["initial_release"]["tag"] = "v999.0.0"
        mutated["initial_release"]["limits"]["root_dirs"] = 6
        mutated_path = tmp / "budget.yaml"
        mutated_path.write_text(yaml.safe_dump(mutated), encoding="utf-8")

        check.HISTORY_REPO = history
        check.BUDGET = mutated_path
        with redirect_stdout(StringIO()) as output:
            exit_code = check.main()

    assert exit_code == 1
    assert "Budget increase" in output.getvalue()


def test_p1_budget_rejects_null_reason_and_ignores_schema_examples():
    check = _check_module()
    assert check._required_count(
        {
            "required": ["a"],
            "examples": [{"required": ["fake1", "fake2", "fake3"]}],
            "default": {"required": ["ignored"]},
        }
    ) == 1

    with TemporaryDirectory() as directory:
        mutated = load_yaml_strict(BUDGET_PATH.read_text(encoding="utf-8"))
        mutated["approvals"] = [
            {
                "field": "root_dirs",
                "from": 5,
                "to": 6,
                "approved_by": "human:fixture",
                "reason": None,
            }
        ]
        mutated_path = Path(directory) / "budget.yaml"
        mutated_path.write_text(yaml.safe_dump(mutated), encoding="utf-8")
        check.BUDGET = mutated_path
        with redirect_stdout(StringIO()) as output:
            exit_code = check.main()

    assert exit_code == 1
    assert "requires a metric and reason" in output.getvalue()


def test_p0_2_mutual_vorgaenger_cycle_is_rejected(tmp_path):
    root, revision = committed_workspace(tmp_path)
    a_att = make_attempt(root / "cases" / "alpha", "start", 1, input_bytes="a")
    b_att = make_attempt(root / "cases" / "beta", "start", 1, input_bytes="b")
    a_dir = write_vorgang(root, "alpha", revision, [entry_active("start", 1, a_att)])
    b_dir = write_vorgang(root, "beta", revision, [entry_active("start", 1, b_att)])

    for folder, pred in ((a_dir, "cases/beta/CONTEXT.md"), (b_dir, "cases/alpha/CONTEXT.md")):
        meta = read_context(folder / "CONTEXT.md")
        meta["predecessor"] = pred
        replace_context(folder / "CONTEXT.md", meta)

    report = validate(root)
    assert not report.valid
    assert any("Cyclic predecessor chain" in i.message for i in report.issues)
    assert report.superseded == ()


def test_p0_3_cross_case_gelesen_cycle_is_rejected(tmp_path):
    root, revision = committed_workspace(tmp_path)
    a_att = make_attempt(root / "cases" / "alpha", "start", 1, input_bytes="a", output_bytes="from-a")
    b_att = make_attempt(root / "cases" / "beta", "start", 1, input_bytes="b", output_bytes="from-b")
    a_out = a_att / "output" / "ergebnis.md"
    b_out = b_att / "output" / "ergebnis.md"

    a_entry = entry_completed("start", 1, a_att, route="weiter")
    b_entry = entry_completed("start", 1, b_att, route="weiter")
    a_entry["read"] = [
        {"input": "input/auftrag.md", "path": b_out.relative_to(root).as_posix(), "sha256": file_sha256(b_out)}
    ]
    b_entry["read"] = [
        {"input": "input/auftrag.md", "path": a_out.relative_to(root).as_posix(), "sha256": file_sha256(a_out)}
    ]
    write_vorgang(root, "alpha", revision, [a_entry])
    write_vorgang(root, "beta", revision, [b_entry])

    report = validate(root)
    assert not report.valid
    assert any("Cyclic cross-case evidence dependency" in i.message for i in report.issues)


def test_p0_4_producer_digest_failure_propagates_to_consumer_view(tmp_path):
    root, revision = committed_workspace(tmp_path)
    prod_att = make_attempt(root / "cases" / "producer", "start", 1, input_bytes="in", output_bytes="out")
    prod_out = prod_att / "output" / "ergebnis.md"
    prod_entry = entry_completed("start", 1, prod_att, route="weiter")
    prod_entry["written"][0]["sha256"] = "sha256:" + "1" * 64
    write_vorgang(root, "producer", revision, [prod_entry])

    cons_att = make_attempt(root / "cases" / "consumer", "start", 1, input_bytes="in")
    cons_entry = entry_active("start", 1, cons_att)
    cons_entry["read"] = [
        {"input": "input/auftrag.md", "path": prod_out.relative_to(root).as_posix(), "sha256": file_sha256(prod_out)}
    ]
    write_vorgang(root, "consumer", revision, [cons_entry])

    pages = site_model(root, cases=["consumer"])
    consumer_page = pages["v-consumer.html"]
    assert consumer_page["issues"]
    assert any(i["code"] == "binding.reference_digest" for i in consumer_page["issues"])


def test_p0_5_newer_release_blocker_surfaces_in_case_and_workspace_views(tmp_path):
    root, revision = committed_workspace(tmp_path)
    att = make_attempt(root / "cases" / "newer", "start", 1, input_bytes="x")
    v_dir = write_vorgang(root, "newer", revision, [entry_active("start", 1, att)])
    meta = read_context(v_dir / "CONTEXT.md")
    meta["protocol"] = "v1.0.0"
    replace_context(v_dir / "CONTEXT.md", meta)

    pages = site_model(root)
    assert any(i["code"] == "binding.revision" for i in pages["v-newer.html"]["issues"])
    assert any(i["code"] == "binding.revision" for i in pages["index.html"]["issues"])


def test_p0_6_fenced_code_blocks_do_not_create_stage_counts():
    sample = (
        "# Example Record\n\n"
        "```markdown\n"
        "Stage: awarded\n"
        "```\n"
    )
    assert record_stages(sample) == {}

    with_real = "Stage: lost\n\n```markdown\nStage: awarded\n```\n"
    assert record_stages(with_real) == {"": "lost"}


def test_p1_malformed_yaml_list_emits_json_without_crashing(tmp_path, capsys):
    root, revision = committed_workspace(tmp_path)
    v_dir = write_vorgang(
        root,
        "broken",
        revision,
        [{"step_ref": [], "number": 1, "status": [], "status_since": "2026-08-30T08:00:00+02:00", "read": []}],
    )
    assert v_dir.is_dir()
    code = main(["validate", str(root), "--json"])
    out = capsys.readouterr().out
    assert code == 1
    payload = json.loads(out)
    assert payload["valid"] is False
    assert payload["issues"]


def test_p1_cli_init_prints_fail_closed_validate_command(tmp_path, capsys):
    target = tmp_path / "fresh-ws"
    assert main(["init", str(target)]) == 0
    out = capsys.readouterr().out
    assert "impacts validate" in out and "--require-judged" not in out


def test_p1_conflicting_vorgaenger_fork_is_symmetric_and_never_supersedes(tmp_path):
    root, revision = committed_workspace(tmp_path)
    base_att = make_attempt(root / "cases" / "base", "start", 1, input_bytes="base")
    write_vorgang(root, "base", revision, [entry_active("start", 1, base_att)])

    for slug in ("beta", "gamma"):
        att = make_attempt(root / "cases" / slug, "start", 1, input_bytes=slug)
        v_dir = write_vorgang(root, slug, revision, [entry_active("start", 1, att)])
        meta = read_context(v_dir / "CONTEXT.md")
        meta["predecessor"] = "cases/base/CONTEXT.md"
        replace_context(v_dir / "CONTEXT.md", meta)

    report = validate(root)
    assert not report.valid
    assert report.superseded == ()
    issue_paths = {i.path for i in report.issues if i.code == "execution.attempt"}
    assert "cases/beta/CONTEXT.md" in issue_paths
    assert "cases/gamma/CONTEXT.md" in issue_paths


def test_p1_hash_rejects_invalid_reference_path_spellings(tmp_path):
    from impacts_protocol.hashing import HashSurfaceError, file_references

    for bad_name in ("price:net", "back\\slash", "line\nbreak"):
        (tmp_path / bad_name).write_text("x", encoding="utf-8")
        try:
            file_references(tmp_path, [bad_name])
        except HashSurfaceError as err:
            assert err.code == "binding.reference_missing"
        else:
            raise AssertionError(f"Expected HashSurfaceError for {bad_name!r}")


def test_p1_missing_subject_anchor_does_not_inflate_funnel(tmp_path):
    root, revision = committed_workspace(tmp_path)
    (root / "records" / "lot.md").parent.mkdir(parents=True, exist_ok=True)
    (root / "records" / "lot.md").write_text("# Lot\n\nStage: lost\n", encoding="utf-8")
    (root / "records" / "CONTEXT.md").write_text(
        "# Records\n\n## What to load\n\n## Overview\n\n- [lot](lot.md)\n",
        encoding="utf-8",
    )
    with (root / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per lot\n\n[Records](records/CONTEXT.md)\n")

    att = make_attempt(root / "cases" / "case-1", "start", 1, input_bytes="x")
    v_dir = write_vorgang(root, "case-1", revision, [entry_active("start", 1, att)])
    ctx = v_dir / "CONTEXT.md"
    ctx.write_text(
        ctx.read_text(encoding="utf-8") + "\n## Subject\n\n[Lot](../../records/lot.md#nonexistent)\n",
        encoding="utf-8",
    )

    pages = site_model(root)
    funnel = pages["index.html"]["funnel"]
    assert funnel == [{"stage": "lost", "count": 1, "records": ["records/lot.md"]}]


def test_p1_cold_walk_bom_duplicates_64hex_datenart_and_per_field_findings():
    run_spec = spec_from_file_location(
        "cold_walk_cap_run",
        ROOT / "06_evaluations/cold-walk/beispiel/capabilities/vollstaendigkeitsgrad/run.py",
    )
    cap_run = module_from_spec(run_spec)
    run_spec.loader.exec_module(cap_run)

    # BOM stripped cleanly and duplicate requirements deduplicated
    res = cap_run.calculate("\ufeffPflichtfelder: Name, Name, Geburtsdatum.\n", "\ufeffName: A\nGeburtsdatum: 2000-01-01\n")
    assert res["required"] == ["Name", "Geburtsdatum"]
    assert res["percent"] == 100

    # Contradictory duplicate values fail closed instead of order-dependent pass
    try:
        cap_run.calculate("Pflichtfelder: Name, Geburtsdatum.\n", "Name: A\nGeburtsdatum:\nGeburtsdatum: 2000-01-01\n")
    except ValueError as err:
        assert "Widersprüchliche" in str(err)
    else:
        raise AssertionError("Expected ValueError on contradictory duplicate fields")

    cw_spec = spec_from_file_location("cold_walk_check_p1", ROOT / "06_evaluations/cold-walk/check.py")
    cw = module_from_spec(cw_spec)
    sys.modules[cw_spec.name] = cw
    cw_spec.loader.exec_module(cw)

    # 64-hex SHA-256 tree OID accepted by _check_capability_revisions
    body_64 = (
        "- Capability path: `capabilities/demo/CONTEXT.md`\n"
        f"- Capability revision: `git-tree:{'a' * 64}`\n"
    )
    cw._check_capability_revisions(body_64)

    # _render_report includes every required field and its finding
    call = cw.CapabilityCall("c1", "capabilities/demo/CONTEXT.md", "a" * 40, "op")
    report = cw._render_report(call, "b" * 40, res)
    assert "Name=vorhanden" in report and "Geburtsdatum=vorhanden" in report


def test_p0_3_duplicate_attempt_does_not_fabricate_cross_case_cycle(tmp_path):
    root, revision = committed_workspace(tmp_path)
    att = make_attempt(root / "cases" / "alpha", "start", 1, input_bytes="a", output_bytes="out")
    first = entry_completed("start", 1, att, route="weiter")
    dup = entry_active("start", 1, att)
    write_vorgang(root, "alpha", revision, [first, dup])

    report = validate(root)
    assert not report.valid
    assert any(i.code == "execution.attempt_duplicate" for i in report.issues)
    assert not any("Cyclic cross-case evidence dependency" in i.message for i in report.issues)


def test_mixed_predecessor_and_output_read_cycle_is_rejected(tmp_path):
    from impacts_protocol import file_references
    from impacts_protocol.view import selection
    from tests.support import git, write_context

    root, _ = committed_workspace(tmp_path)
    m_start = read_context(root / "processes/video/start/CONTEXT.md")
    m_start["inputs"] = ["input/auftrag.md"]
    write_context(root / "processes/video/start/CONTEXT.md", m_start, "## Processing\n\nWork.\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "update start")
    revision = git(root, "rev-parse", "HEAD:processes/video")

    att_b = make_attempt(root / "cases/b", "start", 1, output_bytes="Output from B.\n")
    e_b = {
        "step_ref": "step:start", "number": 1, "status": "completed", "status_since": "2026-12-31T10:05:00+01:00",
        "selected_route": "weiter",
        "read": [{"input": "input/auftrag.md", "store": "synthetic-store", "key": "k1", "sha256": "sha256:" + "1" * 64}],
        "written": file_references(root, ["cases/b/start/001/output/ergebnis.md"]),
    }
    write_vorgang(root, "b", revision, [e_b])
    replace_context(root / "cases/b/CONTEXT.md", {**read_context(root / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})

    att_a = make_attempt(root / "cases/a", "start", 1)
    (att_a / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_a = {
        "step_ref": "step:start", "number": 1, "status": "waiting", "status_since": "2026-12-31T10:00:00+01:00",
        "read": [{"input": "input/auftrag.md", **file_references(root, ["cases/b/start/001/output/ergebnis.md"])[0]}],
        "resume": {"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md"},
    }
    write_vorgang(root, "a", revision, [e_a])

    report = validate(root)
    assert not report.valid
    assert [(i.code, i.path) for i in report.issues] == [
        ("binding.reference_missing", "cases/a/CONTEXT.md"),
        ("binding.reference_missing", "cases/b/CONTEXT.md"),
    ]


def test_record_stages_subject_record_and_historical_chain_supersession(tmp_path):
    from impacts_protocol.view import selection
    from tests.support import write_context

    assert record_stages('| ID | Stage | Note |\n|---|---|---|\n|<a id="A"></a>A|won||\n') == {"A": "won"}
    assert record_stages('| ID | Stage | Note |\n|---|---|---|\n|<a id="A"></a>A|won|a\\|b|\n') == {"A": "won"}
    assert record_stages('|ID|Stage|Note|\n|---|---|---|\n|<a id="A"></a>A|won|Stage|\n|<a id="B"></a>B|lost|cancelled|\n') == {
        "A": "won", "B": "lost",
    }
    assert record_stages("\ufeffStage: sent\n") == {"": "sent"}

    ws, rev = committed_workspace(tmp_path, "subj-ws")
    with (ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per offer\n[Records](records/CONTEXT.md)\n")
    (ws / "records/o-old").mkdir(parents=True, exist_ok=True)
    (ws / "records/o-live").mkdir(parents=True, exist_ok=True)
    (ws / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [old](o-old/CONTEXT.md)\n- [live](o-live/CONTEXT.md)\n", encoding="utf-8")
    (ws / "records/o-old/CONTEXT.md").write_text("# Old\n\nStage: cancelled\n", encoding="utf-8")
    (ws / "records/o-live/CONTEXT.md").write_text("\ufeff# Live\n\nStage: won\n", encoding="utf-8")
    att = make_attempt(ws / "cases/c3", "start", 1, input_bytes="in", output_bytes="out")
    write_vorgang(ws, "c3", rev, [entry_completed("start", 1, att, "weiter")])
    c3_ctx = ws / "cases/c3/CONTEXT.md"
    mc3 = read_context(c3_ctx)

    write_context(c3_ctx, mc3, "## Subject\n\n<!-- [Old](../../records/o-old/CONTEXT.md) -->\n")
    assert selection.subject_record(c3_ctx, ws, {"records": "Record Library"}) is None
    write_context(c3_ctx, mc3, "## Subject\n\n<!-- [Old](../../records/o-old/CONTEXT.md) -->\n[Live](../../records/o-live/CONTEXT.md)\n")
    assert selection.subject_record(c3_ctx, ws, {"records": "Record Library"}) == {"record": "records/o-live/CONTEXT.md", "stage": "won"}
    write_context(c3_ctx, mc3, "## Subject\n\n[Live](<../../records/o-live/CONTEXT.md>)\n")
    assert selection.subject_record(c3_ctx, ws, {"records": "Record Library"}) == {"record": "records/o-live/CONTEXT.md", "stage": "won"}

    # Same-line v0.14 chain A (waiting) -> B (aborted) marks A superseded in both validate and view.
    ws_chain, rev_chain = committed_workspace(tmp_path, "active-chain")
    att_a = make_attempt(ws_chain / "cases/a", "start", 1, input_bytes="in a")
    (att_a / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_a = entry_active("start", 1, att_a)
    e_a.update(status="waiting", resume={"trigger": "ev", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws_chain, "a", rev_chain, [e_a])

    att_b = make_attempt(ws_chain / "cases/b", "start", 1, input_bytes="in b", output_bytes="Owner stop.\n")
    e_b = {
        "step_ref": "step:start", "number": 1, "status": "aborted", "status_since": "2026-12-30T13:00:00+01:00",
        "approval": {"by": "human:owner", "at": "2026-12-30T13:00:00+01:00"},
        "read": entry_active("start", 1, att_b)["read"],
        "written": [{"path": "cases/b/start/001/output/ergebnis.md", "sha256": file_sha256(att_b / "output/ergebnis.md")}],
    }
    write_vorgang(ws_chain, "b", rev_chain, [e_b])
    replace_context(ws_chain / "cases/b/CONTEXT.md", {**read_context(ws_chain / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})

    rep_chain = validate(ws_chain)
    assert rep_chain.valid and rep_chain.superseded == ("cases/a/CONTEXT.md",)
    mod_chain = site_model(ws_chain)
    assert mod_chain["index.html"]["due_list"] == []
    assert mod_chain["v-a.html"]["view"]["status"] == "superseded"

    # Borderless tables and backticked `Stage` headers resolve cleanly in record_stages.
    assert record_stages('Entry | Stage | Writer\n--- | --- | ---\n<a id="one"></a>one | won | team\n') == {"one": "won"}
    assert record_stages('| Entry | `Stage` | Writer |\n| --- | --- | --- |\n| <a id="one"></a>one | won | `a|b` |\n') == {"one": "won"}

    # Populated retired vorgaenge/ chain fails closed and never supersedes.
    ws_down, rev_down = committed_workspace(tmp_path, "hist-downgrade")
    write_context(
        ws_down / "vorgaenge/a/CONTEXT.md",
        {"type": "vorgang", "protocol": "v0.13.1", "id": "vorgang:a", "hauptprozess_revision": f"git-tree:{rev_down}",
         "laufpfad": [{"arbeitsschritt_ref": "arbeitsschritt:start", "nummer": 1, "status": "wartend",
                       "wiedereinstieg": {"ausloeser": "ev", "continuation_ref": "records/r.md", "faellig": "2026-12-30T12:00:00+01:00"}}]},
        "# A\n",
    )
    rep_down = validate(ws_down)
    assert not rep_down.valid and rep_down.superseded == ()
    assert any(i.code == "binding.protocol_mismatch" and i.path == "vorgaenge/a/CONTEXT.md" for i in rep_down.issues)


def test_upstream_producer_issues_traverse_predecessors_and_chains_without_tainting_committed_sources(tmp_path):
    from impacts_protocol import file_references
    from impacts_protocol.view import case_model
    from tests.support import HUMAN, git, write_context

    # 1. Predecessor missing gate approval blocks single case_model(successor).
    ws1, _ = committed_workspace(tmp_path, "up-pred")
    write_context(
        ws1 / "processes/video/start/CONTEXT.md",
        {"type": "step", "id": "step:start", "gate": "human", "inputs": ["input/auftrag.md"],
         "outputs": ["output/ergebnis.md"], "check": "Gate 1", "routes": {"approved": "step:pruefen", "rejected": "end:abgelehnt"}},
        "## Processing\n\nDecide.\n",
    )
    git(ws1, "add", ".")
    git(ws1, "commit", "-qm", "gate start")
    rev1 = git(ws1, "rev-parse", "HEAD:processes/video")
    att_a = make_attempt(ws1 / "cases/a", "start", 1, input_bytes="req A", output_bytes="dec A")
    write_vorgang(ws1, "a", rev1, [entry_completed("start", 1, att_a, "approved")])
    att_b = make_attempt(ws1 / "cases/b", "pruefen", 1, input_bytes="req B", output_bytes="dec B")
    write_vorgang(ws1, "b", rev1, [entry_completed("pruefen", 1, att_b, "approved", approval=HUMAN)])
    replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})
    assert any(i["code"] == "trust.invalid" for i in case_model(ws1 / "cases/b/CONTEXT.md")["issues"])

    # 2. Transitive output read A -> B -> C propagates A's tamper to C, while versioned _sources in A stays clean on D.
    ws2, rev2 = committed_workspace(tmp_path, "up-trans")
    att2_a = make_attempt(ws2 / "cases/a", "start", 1, input_bytes="in a", output_bytes="good a")
    write_vorgang(ws2, "a", rev2, [entry_completed("start", 1, att2_a, "weiter")])
    (ws2 / "cases/a/start/001/output/ergebnis.md").write_text("TAMPERED A", encoding="utf-8")

    att2_b = make_attempt(ws2 / "cases/b", "start", 1, output_bytes="out b")
    write_vorgang(ws2, "b", rev2, [{
        "step_ref": "step:start", "number": 1, "status": "completed", "status_since": "2026-12-31T10:00:00+01:00",
        "selected_route": "weiter",
        "read": [{"input": "input/auftrag.md", **file_references(ws2, ["cases/a/start/001/output/ergebnis.md"])[0]}],
        "written": file_references(ws2, ["cases/b/start/001/output/ergebnis.md"]),
    }])
    att2_c = make_attempt(ws2 / "cases/c", "start", 1)
    write_vorgang(ws2, "c", rev2, [{
        "step_ref": "step:start", "number": 1, "status": "active", "status_since": "2026-12-31T10:05:00+01:00",
        "read": [{"input": "input/auftrag.md", **file_references(ws2, ["cases/b/start/001/output/ergebnis.md"])[0]}],
    }])
    assert any(i["code"] == "binding.reference_digest" for i in case_model(ws2 / "cases/c/CONTEXT.md")["issues"])

    (ws2 / "cases/a/_sources").mkdir(parents=True, exist_ok=True)
    (ws2 / "cases/a/_sources/snap.md").write_text("Immutable snapshot.\n", encoding="utf-8")
    git(ws2, "add", "cases/a/_sources/snap.md")
    git(ws2, "commit", "-qm", "commit snapshot")
    snap_rev = "git-commit:" + git(ws2, "rev-parse", "HEAD")
    att2_d = make_attempt(ws2 / "cases/d", "start", 1)
    write_vorgang(ws2, "d", rev2, [{
        "step_ref": "step:start", "number": 1, "status": "active", "status_since": "2026-12-31T10:06:00+01:00",
        "read": [{"input": "input/auftrag.md", "revision": snap_rev, **file_references(ws2, ["cases/a/_sources/snap.md"])[0]}],
    }])
    assert case_model(ws2 / "cases/d/CONTEXT.md")["issues"] == []


def test_malformed_predecessor_type_empty_legacy_successor_and_table_subject_guards(tmp_path):
    from impacts_protocol.view import selection
    from tests.support import write_context

    # 1. Mistyped predecessor type emits execution.attempt instead of raising UnboundLocalError.
    ws1, rev1 = committed_workspace(tmp_path, "bad-pred-type")
    write_context(ws1 / "cases/old/CONTEXT.md", {"type": "cases", "protocol": "v0.14.0", "id": "case:old"}, "# Bad\n")
    att_new = make_attempt(ws1 / "cases/new", "pruefen", 1, input_bytes="in")
    write_vorgang(ws1, "new", rev1, [entry_active("pruefen", 1, att_new)])
    replace_context(ws1 / "cases/new/CONTEXT.md", {**read_context(ws1 / "cases/new/CONTEXT.md"), "predecessor": "cases/old/CONTEXT.md"})
    rep1 = validate(ws1)
    assert not rep1.valid and any(i.code == "execution.attempt" and i.path == "cases/new/CONTEXT.md" for i in rep1.issues)

    # 2. Empty successor never hides predecessor's live wait from due_list.
    ws2, rev2 = committed_workspace(tmp_path, "empty-succ")
    att2_a = make_attempt(ws2 / "cases/a", "start", 1, input_bytes="in a")
    (att2_a / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e2_a = entry_active("start", 1, att2_a)
    e2_a.update(status="waiting", resume={"trigger": "ev", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws2, "a", rev2, [e2_a])
    write_context(
        ws2 / "cases/b/CONTEXT.md",
        {"type": "case", "protocol": "v0.14.0", "id": "case:b", "process_revision": f"git-tree:{rev2}",
         "predecessor": "cases/a/CONTEXT.md", "attempts": []},
        "# B empty\n",
    )
    rep2 = validate(ws2)
    assert not rep2.valid and rep2.superseded == ()
    assert [r["id"] for r in site_model(ws2)["index.html"]["due_list"]] == ["case:a"]

    # 3. Unanchored link to anchored table and duplicate ## Subject sections return None without inflating funnel.
    ws3, rev3 = committed_workspace(tmp_path, "subj-table")
    with (ws3 / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per order\n[Records](records/CONTEXT.md)\n")
    (ws3 / "records").mkdir(parents=True, exist_ok=True)
    (ws3 / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [Orders](orders.md)\n", encoding="utf-8")
    (ws3 / "records/orders.md").write_text(
        '# Orders\n\n| ID | Stage |\n|---|---|\n| <a id="A"></a>Order A | won |\n| <a id="B"></a>Order B | cancelled |\n',
        encoding="utf-8",
    )
    att3 = make_attempt(ws3 / "cases/c3", "start", 1, input_bytes="in", output_bytes="out")
    write_vorgang(ws3, "c3", rev3, [entry_completed("start", 1, att3, "weiter")])
    c3_ctx = ws3 / "cases/c3/CONTEXT.md"
    mc3 = read_context(c3_ctx)
    write_context(c3_ctx, mc3, "## Subject\n\n[Orders](../../records/orders.md)\n")
    assert selection.subject_record(c3_ctx, ws3, {"records": "Record Library"}) is None
    assert sum(row["count"] for row in site_model(ws3)["index.html"]["funnel"]) == 2
    write_context(c3_ctx, mc3, "## Subject\n\n[Old](../../records/orders.md#A)\n\n## Subject\n\n[New](../../records/orders.md#B)\n")
    assert selection.subject_record(c3_ctx, ws3, {"records": "Record Library"}) is None


def test_r4_historical_attempt_admissibility_non_stage_table_nested_analysis_and_pin_shape(tmp_path):
    from impacts_protocol.view import write
    from tests.support import HUMAN, write_context

    # 1. Retired vorgaenge/ entries always fail closed with binding.protocol_mismatch + structure.level.
    for slug, bad_laufpfad in (
        ("list-status", [{"arbeitsschritt_ref": "arbeitsschritt:start", "nummer": 1, "status": ["abgebrochen"]}]),
        ("wait-then-abort", [
            {"arbeitsschritt_ref": "arbeitsschritt:start", "nummer": 1, "status": "wartend"},
            {"arbeitsschritt_ref": "arbeitsschritt:start", "nummer": 2, "status": "abgebrochen", "freigabe": HUMAN},
        ]),
        ("no-step-ref", [{"nummer": 1, "status": "abgebrochen", "freigabe": HUMAN}]),
    ):
        ws, rev = committed_workspace(tmp_path, f"hist-{slug}")
        write_context(
            ws / "vorgaenge/bad/CONTEXT.md",
            {"type": "vorgang", "protocol": "v0.13.1", "id": "vorgang:bad", "hauptprozess_revision": f"git-tree:{rev}", "laufpfad": bad_laufpfad},
            "# Bad historical\n",
        )
        rep = validate(ws)
        assert not rep.valid and [i.code for i in rep.issues] == ["binding.protocol_mismatch"], slug

    # 2. Non-Stage Markdown table with `<a id="..."></a>` never creates spurious `open` stage rows.
    assert record_stages('Stage: submitted\n\n| Contact | Role |\n|---|---|\n| <a id="buyer"></a>Pat | Buyer |\n') == {"": "submitted"}
    assert record_stages('| ID | Stage | Stage |\n|---|---|---|\n| <a id="amb"></a>X | won | lost |\n') == {"amb": "open"}

    # 3. Malformed nested `analysis/<case>/kaputt.md` surfaces `view.unreadable` on `i-analysis-study-kaputt.html`.
    ws_an, _ = committed_workspace(tmp_path, "nested-kaputt")
    with (ws_an / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: analysis/ Context Map per study\n[Analysis](analysis/CONTEXT.md)\n")
    (ws_an / "analysis/study").mkdir(parents=True)
    (ws_an / "analysis/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [Study](study/)\n", encoding="utf-8")
    (ws_an / "analysis/study/kaputt.md").write_text("---\ntype: [as-is-process\n---\n\n# Broken\n", encoding="utf-8")
    pages = site_model(ws_an)
    assert "i-analysis-study-kaputt.html" in pages
    assert any(i["code"] == "view.unreadable" for i in pages["i-analysis-study-kaputt.html"]["issues"])

    # 4. Malformed root `protocol: v0.14` omits `#protocol-guide` on `impacts view`.
    ws_pin, _ = committed_workspace(tmp_path, "bad-pin-guide")
    replace_context(ws_pin / "CONTEXT.md", {"type": "workspace", "protocol": "v0.14"})
    out_dir = tmp_path / "bad-pin-site"
    assert main(["view", str(ws_pin), "--out", str(out_dir)]) == 1
    assert 'id="protocol-guide"' not in (out_dir / "index.html").read_text(encoding="utf-8")
    assert write._has_protocol_pin({"protocol": "v0.14"}) is False
    assert write._has_protocol_pin({"protocol": "v0.14.0 "}) is False
    assert write._has_protocol_pin({"protocol": "v0.14.0"}) is True


def test_r5_historical_continuation_tree_eligibility_readme_records_and_quoted_plan_code(tmp_path):
    import shutil
    from impacts_protocol.plan import _has_instruction_body
    from impacts_protocol.view import working_language
    from tests.support import HUMAN, git, write_context

    # 1. R5 P1-1: judged v0.14 continuation cannot supersede a foreign vorgaenge/ path.
    ws, rev = committed_workspace(tmp_path, "r5-p1-1-foreign")
    write_context(
        ws / "vorgaenge/old/CONTEXT.md",
        {"type": "vorgang", "protocol": "v0.13.1", "id": "vorgang:old", "hauptprozess_revision": f"git-tree:{rev}",
         "laufpfad": [{"arbeitsschritt_ref": "arbeitsschritt:start", "nummer": 1, "status": "wartend"}]},
        "# Old\n",
    )
    att = make_attempt(ws / "cases/cont", "pruefen", 1, input_bytes="in")
    write_vorgang(ws, "cont", rev, [entry_active("pruefen", 1, att)])
    replace_context(ws / "cases/cont/CONTEXT.md", {**read_context(ws / "cases/cont/CONTEXT.md"), "predecessor": "vorgaenge/old/CONTEXT.md"})
    rep = validate(ws)
    assert not rep.valid and rep.superseded == ()
    assert {"schema.invalid", "execution.attempt", "binding.protocol_mismatch"} <= {i.code for i in rep.issues}

    # 2. R5 P1-2: ineligible Git subtree outside `processes/` cannot supply a continuation route on v0.14 cases.
    ws_tree, rev_tree = committed_workspace(tmp_path, "r5-p1-2")
    with (ws_tree / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: analysis/ Context Map per candidate\n[Analysis](analysis/CONTEXT.md)\n")
    (ws_tree / "analysis/CONTEXT.md").parent.mkdir(parents=True, exist_ok=True)
    (ws_tree / "analysis/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [cand](cand/)\n", encoding="utf-8")
    shutil.copytree(ws_tree / "processes/video", ws_tree / "analysis/cand")
    (ws_tree / "analysis/cand/CONTEXT.md").unlink()
    git(ws_tree, "add", ".")
    git(ws_tree, "commit", "-qm", "commit unbound candidate subtree")
    unbound_oid = git(ws_tree, "rev-parse", "HEAD:analysis/cand")
    att_old = make_attempt(ws_tree / "cases/old", "start", 1, input_bytes="in old", output_bytes="out old")
    write_vorgang(ws_tree, "old", unbound_oid, [entry_completed("start", 1, att_old, "weiter")])
    att_t = make_attempt(ws_tree / "cases/cont", "pruefen", 1, input_bytes="in")
    write_vorgang(ws_tree, "cont", rev_tree, [entry_active("pruefen", 1, att_t)])
    replace_context(ws_tree / "cases/cont/CONTEXT.md", {**read_context(ws_tree / "cases/cont/CONTEXT.md"), "predecessor": "cases/old/CONTEXT.md"})
    rep_tree = validate(ws_tree)
    assert not rep_tree.valid and rep_tree.superseded == ()
    assert any(i.code == "binding.revision" and i.path == "cases/old/CONTEXT.md" for i in rep_tree.issues)

    # 3. R5 P1-3: invalid successor `aborted` with leftover `resume` never supersedes predecessor's live wait.
    ws_s, rev_s = committed_workspace(tmp_path, "r5-p1-3")
    att_sa = make_attempt(ws_s / "cases/a", "start", 1, input_bytes="in a")
    (att_sa / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_sa = entry_active("start", 1, att_sa)
    e_sa.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws_s, "a", rev_s, [e_sa])
    att_sb = make_attempt(ws_s / "cases/b", "start", 1, input_bytes="in b")
    e_sb = entry_active("start", 1, att_sb)
    e_sb.update(status="aborted", approval=HUMAN, resume={"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws_s, "b", rev_s, [e_sb])
    replace_context(ws_s / "cases/b/CONTEXT.md", {**read_context(ws_s / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})
    rep_s = validate(ws_s)
    assert not rep_s.valid and rep_s.superseded == ()
    assert [r["id"] for r in site_model(ws_s)["index.html"]["due_list"]] == ["case:a"]

    # 4. R5 P1-4 (+ inline-code anchor + commented Working language): level README.md in Record Library never inflates funnel.
    ws_r, _ = committed_workspace(tmp_path, "r5-p1-4")
    (ws_r / "CONTEXT.md").write_text(
        "---\ntype: workspace\nprotocol: v0.14.0\n---\n\n<!-- Working language: de -->\nWorking language: en\n"
        "Form: records/ Record Library per deal\n[Records](records/CONTEXT.md)\n",
        encoding="utf-8",
    )
    assert working_language(ws_r) == "en"
    (ws_r / "records").mkdir(exist_ok=True)
    (ws_r / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [d1](d1.md)\n", encoding="utf-8")
    (ws_r / "records/d1.md").write_text("Stage: sent\n", encoding="utf-8")
    (ws_r / "records/README.md").write_text("# How to enter a record\n\nStage: won\n", encoding="utf-8")
    assert validate(ws_r).valid
    assert site_model(ws_r)["index.html"]["funnel"] == [{"stage": "sent", "count": 1, "records": ["records/d1.md"]}]
    assert record_stages('| ID | Stage |\n|---|---|\n| <a id="A"></a>A (`<a id="example"></a>`) | won |\n') == {"A": "won"}

    # 5. R5 P1-5: quoted fenced or indented example code in a plan step has no operative instruction text.
    assert not _has_instruction_body("# Review\n\n> ```txt\n> Example output\n> ```\n")
    assert not _has_instruction_body("# Review\n\n>     Example output\n")
    assert not _has_instruction_body("# Review\n>     Example output\n")
    assert _has_instruction_body("# Review\n\n> Check the invoice total against the purchase order.\n")


def test_r6_list_contained_fences_historical_chain_route_eligibility_and_readme_subject(tmp_path):
    from impacts_protocol.plan import _has_instruction_body
    from impacts_protocol.view import selection, working_language
    from tests.support import HUMAN, entry_completed, git, write_context
    from tests.test_plan import workspace as plan_workspace

    # 1. R6 P0-01: bulleted/numbered/quoted fenced examples never swallow subsequent Context Map leaks, code-only plan checks, or records.
    p_ws, p_folder = plan_workspace(tmp_path / "r6-plan")
    with (p_ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: analysis/ Context Map per study\n[Analysis](analysis/CONTEXT.md)\n")
    (p_ws / "analysis").mkdir()
    (p_ws / "analysis/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [study](study.md)\n", encoding="utf-8")
    (p_ws / "analysis/study.md").write_text("# Study\n", encoding="utf-8")
    review_md = p_folder / "03-review.md"
    front, _, _ = review_md.read_text(encoding="utf-8").partition("\n# Review")
    for prefix in (
        "- ```yaml\n  amount: 100\n  ```",
        "1. ~~~yaml\n   amount: 100\n   ~~~",
        "> - ```yaml\n>   amount: 100\n>   ```",
        "- > ```yaml\n  > amount: 100\n  > ```",
        "1.\n   ```yaml\n   amount: 100\n   ```",
    ):
        assert not _has_instruction_body(f"# Review\n\n{prefix}\n")
        review_md.write_text(f"{front}\n# Review\n\n{prefix}\n\nFollow [Study](../../analysis/study.md).\n", encoding="utf-8")
        rep_plan = validate(p_ws)
        assert not rep_plan.valid and rep_plan.plans == (), prefix
        assert any(i.code == "topology.link_broken" for i in rep_plan.issues), prefix

    assert record_stages("- ```markdown\n  Stage: won\n  ```\n\nStage: sent\n") == {"": "sent"}
    assert record_stages('| ID | Stage |\n|---|---|\n| <a id="A"></a>A (`` `<a id="example"></a>` ``) | won |\n') == {"A": "won"}
    (p_ws / "CONTEXT.md").write_text(
        "---\ntype: workspace\nprotocol: v0.14.0\n---\n\n- ```md\n  Working language: de\n  ```\nWorking language: en\n",
        encoding="utf-8",
    )
    assert working_language(p_ws) == "en"

    # 2. R6 P1-01 & P1-02: completed case with unavailable tree in A -> B -> C chain never supersedes A's dated wait.
    ws_h, rev_h = committed_workspace(tmp_path, "r6-chain")
    missing_tree = "f" * 40
    att_ha = make_attempt(ws_h / "cases/a", "start", 1, input_bytes="in a")
    (att_ha / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_ha = entry_active("start", 1, att_ha)
    e_ha.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws_h, "a", rev_h, [e_ha])

    att_hb = make_attempt(ws_h / "cases/b", "start", 1, input_bytes="in b", output_bytes="out b")
    write_vorgang(ws_h, "b", missing_tree, [entry_completed("start", 1, att_hb, "weiter")])
    replace_context(ws_h / "cases/b/CONTEXT.md", {**read_context(ws_h / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})

    att_hc = make_attempt(ws_h / "cases/c", "start", 1, input_bytes="in c", output_bytes="abort c")
    e_hc = {
        "step_ref": "step:start", "number": 1, "status": "aborted", "status_since": "2026-12-30T13:00:00+01:00",
        "approval": HUMAN, "read": entry_active("start", 1, att_hc)["read"],
        "written": [{"path": "cases/c/start/001/output/ergebnis.md", "sha256": file_sha256(att_hc / "output/ergebnis.md")}],
    }
    write_vorgang(ws_h, "c", rev_h, [e_hc])
    replace_context(ws_h / "cases/c/CONTEXT.md", {**read_context(ws_h / "cases/c/CONTEXT.md"), "predecessor": "cases/b/CONTEXT.md"})

    rep_h = validate(ws_h)
    assert not rep_h.valid and "cases/a/CONTEXT.md" not in rep_h.superseded
    assert [r["id"] for r in site_model(ws_h)["index.html"]["due_list"]] == ["case:a"]

    # Whitespace-only route and unresolvable prefix route fail closed on v0.14 cases.
    ws_w, rev_w = committed_workspace(tmp_path, "r6-ws-route")
    att_ws = make_attempt(ws_w / "cases/ws", "start", 1, input_bytes="in ws", output_bytes="out ws")
    e_ws1 = entry_completed("start", 1, att_ws, "   ")
    write_vorgang(ws_w, "ws", rev_w, [e_ws1])
    assert not validate(ws_w).valid
    e_ws2 = entry_completed("start", 1, att_ws, "bogus")
    write_vorgang(ws_w, "ws", rev_w, [e_ws2])
    assert not validate(ws_w).valid

    # 3. Subject link to `records/README.md` returns None and never enters funnel.
    ws_sub, rev_sub = committed_workspace(tmp_path, "r6-readme-subj")
    with (ws_sub / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per deal\n[Records](records/CONTEXT.md)\n")
    (ws_sub / "records").mkdir(exist_ok=True)
    (ws_sub / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [d1](d1.md)\n", encoding="utf-8")
    (ws_sub / "records/d1.md").write_text("Stage: sent\n", encoding="utf-8")
    (ws_sub / "records/README.md").write_text("# Guide\n\nStage: won\n", encoding="utf-8")
    att_s = make_attempt(ws_sub / "cases/c1", "start", 1, input_bytes="in", output_bytes="out")
    c1 = write_vorgang(ws_sub, "c1", rev_sub, [entry_completed("start", 1, att_s, "weiter")])
    write_context(c1 / "CONTEXT.md", read_context(c1 / "CONTEXT.md"), "## Subject\n\n[Guide](../../records/README.md)\n")
    assert selection.subject_record(c1 / "CONTEXT.md", ws_sub, {"records": "Record Library"}) is None
    assert site_model(ws_sub)["index.html"]["funnel"] == [{"stage": "sent", "count": 1, "records": ["records/d1.md"]}]


def test_r7_wrong_step_successor_preserves_predecessor_wait_while_entry_restart_supersedes(tmp_path):
    from tests.support import HUMAN

    ws1, rev1 = committed_workspace(tmp_path, "r7-p0-1")
    att_a1 = make_attempt(ws1 / "cases/a", "start", 1, input_bytes="in a")
    (att_a1 / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_a1 = entry_active("start", 1, att_a1)
    e_a1.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws1, "a", rev1, [e_a1])

    att_b_wrong = make_attempt(ws1 / "cases/b", "pruefen", 1, input_bytes="in b", output_bytes="abort b")
    e_b_wrong = {
        "step_ref": "step:pruefen", "number": 1, "status": "aborted", "status_since": "2026-12-30T13:00:00+01:00",
        "approval": HUMAN, "read": entry_active("pruefen", 1, att_b_wrong)["read"],
        "written": [{"path": "cases/b/pruefen/001/output/ergebnis.md", "sha256": file_sha256(att_b_wrong / "output/ergebnis.md")}],
    }
    write_vorgang(ws1, "b", rev1, [e_b_wrong])
    replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})
    rep1 = validate(ws1)
    assert not rep1.valid and rep1.superseded == ()
    assert [r["id"] for r in site_model(ws1)["index.html"]["due_list"]] == ["case:a"]

    # Restart at entry_ref (`start`) when A waits at `pruefen` succeeds per binding.md#execution.
    att_a_s = make_attempt(ws1 / "cases/a", "start", 1, input_bytes="in a", output_bytes="out a")
    att_a_p = make_attempt(ws1 / "cases/a", "pruefen", 1, input_bytes="rev a")
    (att_a_p / "output/wait.md").write_text("Waiting at pruefen.\n", encoding="utf-8")
    e_ap = entry_active("pruefen", 1, att_a_p)
    e_ap.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/pruefen/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws1, "a", rev1, [entry_completed("start", 1, att_a_s, "weiter"), e_ap])

    import shutil
    shutil.rmtree(ws1 / "cases/b")
    att_b_ok = make_attempt(ws1 / "cases/b", "start", 1, input_bytes="in b", output_bytes="abort b")
    e_b_ok = {
        "step_ref": "step:start", "number": 1, "status": "aborted", "status_since": "2026-12-30T13:00:00+01:00",
        "approval": HUMAN, "read": entry_active("start", 1, att_b_ok)["read"],
        "written": [{"path": "cases/b/start/001/output/ergebnis.md", "sha256": file_sha256(att_b_ok / "output/ergebnis.md")}],
    }
    write_vorgang(ws1, "b", rev1, [e_b_ok])
    replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})
    rep_restart = validate(ws1)
    assert rep_restart.valid and rep_restart.superseded == ("cases/a/CONTEXT.md",)


def test_r7_quoted_nested_list_fences_do_not_hide_context_map_links(tmp_path):
    from tests.test_plan import workspace as plan_workspace

    p_ws, p_folder = plan_workspace(tmp_path / "r7-plan")
    with (p_ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: analysis/ Context Map per study\n[Analysis](analysis/CONTEXT.md)\n")
    (p_ws / "analysis").mkdir()
    (p_ws / "analysis/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [study](study.md)\n", encoding="utf-8")
    (p_ws / "analysis/study.md").write_text("# Study\n", encoding="utf-8")
    review_md = p_folder / "03-review.md"
    front, _, _ = review_md.read_text(encoding="utf-8").partition("\n# Review")
    for body in (
        "Check the draft.\n\n> - Review\n>   - ```yaml\n>     amount: 10\n>     ```\n>     Follow [Study](../../analysis/study.md).\n",
        "Check the draft.\n\n> 10. ```yaml\n>     amount: 10\n>     ```\n>     Follow [Study](../../analysis/study.md).\n",
    ):
        review_md.write_text(f"{front}\n# Review\n\n{body}", encoding="utf-8")
        rep_p = validate(p_ws)
        assert not rep_p.valid and rep_p.plans == (), body
        assert any(i.code == "topology.link_broken" for i in rep_p.issues), body


def test_r7_interleaved_list_quote_headings_and_ref_defs_fail_instruction_body():
    from impacts_protocol.plan import _has_instruction_body

    assert not _has_instruction_body("# Title\n\n- > # Review\n")
    assert not _has_instruction_body("# Title\n\n- > [ref]: demo.md\n")
    assert not _has_instruction_body("# Title\n\n> - # Review\n")
    assert _has_instruction_body("# Title\n\n- > Check the draft.\n")


def test_r7_gitignored_record_never_enters_funnel_or_subject_record(tmp_path):
    from impacts_protocol.view import selection
    from tests.support import write_context

    ws3, rev3 = committed_workspace(tmp_path, "r7-gitignore")
    with (ws3 / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per deal\n[Records](records/CONTEXT.md)\n")
    (ws3 / "records").mkdir()
    (ws3 / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [d1](d1.md)\n", encoding="utf-8")
    (ws3 / "records/d1.md").write_text("Stage: sent\n", encoding="utf-8")
    (ws3 / ".gitignore").write_text("records/scratch.md\n", encoding="utf-8")
    (ws3 / "records/scratch.md").write_text("Stage: won\n", encoding="utf-8")
    att3 = make_attempt(ws3 / "cases/c1", "start", 1, input_bytes="in", output_bytes="out")
    c1 = write_vorgang(ws3, "c1", rev3, [entry_completed("start", 1, att3, "weiter")])
    write_context(c1 / "CONTEXT.md", read_context(c1 / "CONTEXT.md"), "## Subject\n\n[Scratch](../../records/scratch.md)\n")
    assert selection.subject_record(c1 / "CONTEXT.md", ws3, {"records": "Record Library"}) is None
    assert site_model(ws3)["index.html"]["funnel"] == [{"stage": "sent", "count": 1, "records": ["records/d1.md"]}]


def test_r7_retired_vorgaenge_entries_fail_closed_and_surface_in_incomplete_inventory(tmp_path):
    from tests.support import write_context

    ws3, rev3 = committed_workspace(tmp_path, "r7-retired")
    write_context(
        ws3 / "vorgaenge/v03/CONTEXT.md",
        {"type": "vorgang", "protocol": "v0.3.31", "id": "vorgang:v03", "application_revision": f"git-tree:{rev3}",
         "laufpfad": [{"arbeitsschritt_ref": "arbeitsschritt:start", "versuch": 1, "status": "abgeschlossen", "gewaehlte_route": "weiter"}]},
        "# V03\n",
    )
    rep3 = validate(ws3)
    assert not rep3.valid and rep3.superseded == ()
    assert any(i.code == "binding.protocol_mismatch" and i.path == "vorgaenge/v03/CONTEXT.md" for i in rep3.issues)
    mod3 = site_model(ws3)
    assert [r["path"] for r in mod3["index.html"]["incomplete_inventory"]] == ["vorgaenge/v03/CONTEXT.md"]


def test_r8_removed_step_in_redesigned_process_blocks_restart_and_preserves_deadline(tmp_path):
    import shutil
    from tests.support import HUMAN, git, write_step

    ws1, _ = committed_workspace(tmp_path, "r8-p0-1")
    write_step(ws1 / "processes/video", "nachfordern", routes={"weiter": "step:pruefen"})
    s_ctx = ws1 / "processes/video/start/CONTEXT.md"
    sm = read_context(s_ctx)
    sm["routes"] = {"klaeren": "step:nachfordern", "weiter": "step:pruefen"}
    replace_context(s_ctx, sm)
    git(ws1, "add", "processes")
    git(ws1, "commit", "-qm", "v1 with nachfordern")
    rev_v1 = git(ws1, "rev-parse", "HEAD:processes/video")

    shutil.rmtree(ws1 / "processes/video/nachfordern")
    sm["routes"] = {"weiter": "step:pruefen"}
    replace_context(s_ctx, sm)
    git(ws1, "add", "-A", "processes")
    git(ws1, "commit", "-qm", "v2 without nachfordern")
    rev_v2 = git(ws1, "rev-parse", "HEAD:processes/video")

    att_a1 = make_attempt(ws1 / "cases/a", "start", 1, input_bytes="in a1", output_bytes="out a1")
    att_a2 = make_attempt(ws1 / "cases/a", "nachfordern", 1, input_bytes="in a2")
    (att_a2 / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_a2 = entry_active("nachfordern", 1, att_a2)
    e_a2.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/nachfordern/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws1, "a", rev_v1, [entry_completed("start", 1, att_a1, "klaeren"), e_a2])

    att_b = make_attempt(ws1 / "cases/b", "start", 1, input_bytes="in b", output_bytes="abort b")
    e_b = {
        "step_ref": "step:start", "number": 1, "status": "aborted", "status_since": "2026-12-30T13:00:00+01:00",
        "approval": HUMAN, "read": entry_active("start", 1, att_b)["read"],
        "written": [{"path": "cases/b/start/001/output/ergebnis.md", "sha256": file_sha256(att_b / "output/ergebnis.md")}],
    }
    write_vorgang(ws1, "b", rev_v2, [e_b])
    replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})

    rep = validate(ws1)
    assert not rep.valid and rep.superseded == ()
    assert any(i.code == "execution.attempt" and i.path == "cases/b/CONTEXT.md" for i in rep.issues)
    assert [r["id"] for r in site_model(ws1)["index.html"]["due_list"]] == ["case:a"]

    # Control: when both positions (`nachfordern` and `pruefen`) exist in B's bound tree (`rev_v1`), entry restart succeeds.
    replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "process_revision": f"git-tree:{rev_v1}"})
    rep_ok = validate(ws1)
    assert rep_ok.valid and rep_ok.superseded == ("cases/a/CONTEXT.md",)


def test_r8_html_headings_hidden_blocks_and_templates_fail_instruction_body():
    from impacts_protocol.plan import _has_instruction_body

    for snippet in (
        "<h2>Review</h2>",
        "- > <h3>Review</h3>",
        "- > <h2>\n  >   Review\n  > </h2>",
        "<div hidden>TODO</div>",
        "<div hidden><div>Inner</div>Outer</div>",
        "<div hidden>\n\nTODO\n</div>",
        "<template>Draft goes here</template>",
    ):
        assert not _has_instruction_body(f"# Draft\n\n{snippet}\n"), snippet
    assert _has_instruction_body("# Draft\n\nCompare the <strong>totals</strong>.\n")
    assert _has_instruction_body('# Draft\n\nCheck <a href="guide.md" title="hidden costs">totals</a>.\n')


def test_r8_stage_table_extracts_at_most_one_identity_from_identity_column():
    assert record_stages(
        '| ID | Stage | Decision |\n|---|---|---|\n'
        '| <a id="D1"></a>D1 | won | <a id="decision-7"></a>Approved |\n'
        '| (amendment) | won | <a id="decision-8"></a>Amended |\n'
    ) == {"D1": "won"}
    assert record_stages('| ID | Stage |\n|---|---|\n| <a id="D1"></a><a id="D2"></a>D | won |\n') == {}


def test_r9_invalid_waiting_successor_preserves_predecessor_deadline_across_chain(tmp_path):
    from tests.support import HUMAN

    ws1, rev1 = committed_workspace(tmp_path, "r9-p1-1")
    att_a = make_attempt(ws1 / "cases/a", "start", 1, input_bytes="in a")
    (att_a / "output/wait.md").write_text("Waiting.\n", encoding="utf-8")
    e_a = entry_active("start", 1, att_a)
    e_a.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-30T12:00:00+01:00"})
    write_vorgang(ws1, "a", rev1, [e_a])

    att_c = make_attempt(ws1 / "cases/c", "start", 1, input_bytes="in c", output_bytes="abort c")
    e_c = {
        "step_ref": "step:start", "number": 1, "status": "aborted", "status_since": "2026-12-30T14:00:00+01:00",
        "approval": HUMAN, "read": entry_active("start", 1, att_c)["read"],
        "written": [{"path": "cases/c/start/001/output/ergebnis.md", "sha256": file_sha256(att_c / "output/ergebnis.md")}],
    }
    write_vorgang(ws1, "c", rev1, [e_c])
    replace_context(ws1 / "cases/c/CONTEXT.md", {**read_context(ws1 / "cases/c/CONTEXT.md"), "predecessor": "cases/b/CONTEXT.md"})

    att_b = make_attempt(ws1 / "cases/b", "start", 1, input_bytes="in b")
    (att_b / "output/wait.md").write_text("Followup.\n", encoding="utf-8")
    base_b = entry_active("start", 1, att_b)
    for bad_res in (
        None,
        {},
        {"trigger": "   ", "continuation_ref": "cases/b/start/001/output/wait.md"},
        {"trigger": "reply", "continuation_ref": "cases/b/start/001/output/wait.md", "due": None},
    ):
        e_b = {**base_b, "status": "waiting"}
        if bad_res is not None:
            e_b["resume"] = bad_res
        write_vorgang(ws1, "b", rev1, [e_b])
        replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})
        rep = validate(ws1)
        assert not rep.valid and "cases/a/CONTEXT.md" not in rep.superseded, bad_res
        due_ids = [r["id"] for r in site_model(ws1)["index.html"]["due_list"]]
        assert "case:a" in due_ids, bad_res

    import shutil
    shutil.rmtree(ws1 / "cases/c")
    e_b_ok = {
        **base_b, "status": "waiting",
        "resume": {"trigger": "followup", "continuation_ref": "cases/b/start/001/output/wait.md", "due": "2026-12-31T12:00:00+01:00"},
    }
    write_vorgang(ws1, "b", rev1, [e_b_ok])
    replace_context(ws1 / "cases/b/CONTEXT.md", {**read_context(ws1 / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})
    rep_valid_wait = validate(ws1)
    assert rep_valid_wait.valid and rep_valid_wait.superseded == ("cases/a/CONTEXT.md",)
    assert [(r["id"], r["due"]) for r in site_model(ws1)["index.html"]["due_list"]] == [("case:b", "2026-12-31T12:00:00+01:00")]


def test_r9_reordered_decision_and_unit_columns_preserve_subject_stage_and_case_link(tmp_path):
    """S4b: decision anchors never override identity/unit columns or break linked subject rows."""
    from tests.support import write_context

    assert record_stages(
        '| Decision | ID | Stage |\n|---|---|---|\n'
        '| <a id="decision-7"></a>Approved | <a id="D1"></a>D1 | won |\n'
        '| pending | <a id="D2"></a>D2 | pending |\n'
    ) == {"D1": "won", "D2": "pending"}
    assert record_stages(
        '| Entscheidung | Deal | Stufe |\n|---|---|---|\n'
        '| <a id="e-7"></a>Freigegeben | <a id="D1"></a>D1 | gewonnen |\n'
        '| <a id="e-8"></a>Offen | <a id="D2"></a>D2 | offen |\n',
        unit="deal",
    ) == {"D1": "gewonnen", "D2": "offen"}
    # Unlinked D1 in explicit ID column must not inherit #approval-7 from Decision column.
    assert record_stages(
        '| Decision | ID | Stage |\n|---|---|---|\n'
        '| <a id="approval-7"></a>Approved | D1 | won |\n'
    ) == {}
    # Two genuinely tied non-Stage, non-Decision columns without identity/unit match resolve to {} rather than guessing leftmost.
    assert record_stages(
        '| LeftRef | RightRef | Stage |\n|---|---|---|\n'
        '| <a id="L1"></a>L1 | <a id="R1"></a>R1 | won |\n'
    ) == {}
    # Sparse or missing anchors under a declared unit never transfer stage ownership onto a foreign key column.
    assert record_stages(
        '| Approval request ID | Customer ID | Stage |\n|---|---|---|\n'
        '| <a id="R1"></a>R1 | <a id="C1"></a>C1 | approved |\n'
        '| R2 | <a id="C2"></a>C2 | rejected |\n',
        unit="request",
    ) == {}
    assert record_stages(
        '| Approval request ID | Customer ID | Stage |\n|---|---|---|\n'
        '| R1 | <a id="C1"></a>C1 | approved |\n'
        '| R2 | <a id="C2"></a>C2 | rejected |\n',
        unit="request",
    ) == {}
    assert record_stages(
        '| Request ID | Customer ID | Stage |\n|---|---|---|\n'
        '| <a id="R1"></a>R1 | <a id="C1"></a>C1 | approved |\n'
        '| R2 | <a id="C2"></a>C2 | rejected |\n',
        unit="request",
    ) == {"R1": "approved"}

    # End-to-end workspace check: adding #e-8 to D2's Entscheidung cell keeps case subject #D1 -> gewonnen.
    ws, rev = committed_workspace(tmp_path, "s4b-german-deal")
    (ws / "CONTEXT.md").write_text(
        "---\ntype: workspace\nprotocol: v0.14.0\n---\n\nWorking language: de\n"
        "Form: records/ Record Library per deal\n\n[Processes](processes/video/CONTEXT.md)\n[Records](records/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "records").mkdir(exist_ok=True)
    (ws / "records/CONTEXT.md").write_text(
        "# Deals\n\n## Was laden\n\n## Übersicht\n\n"
        "| Entscheidung | Deal | Stufe |\n|---|---|---|\n"
        '| <a id="e-7"></a>Freigegeben | <a id="D1"></a>D1 | gewonnen |\n'
        '| <a id="e-8"></a>Offen | <a id="D2"></a>D2 | offen |\n',
        encoding="utf-8",
    )
    att = make_attempt(ws / "cases/c1", "start", 1, input_bytes="in")
    c1 = write_vorgang(ws, "c1", rev, [entry_active("start", 1, att)])
    write_context(c1 / "CONTEXT.md", read_context(c1 / "CONTEXT.md"), "# Fall\n\n## Gegenstand\n\n[Deal D1](../../records/CONTEXT.md#D1)\n")
    pages = site_model(ws)
    assert pages["v-c1.html"]["subject"] == {"record": "records/CONTEXT.md#D1", "stage": "gewonnen"}
    assert {r["stage"]: r["records"] for r in pages["index.html"]["funnel"]} == {
        "gewonnen": ["records/CONTEXT.md#D1"],
        "offen": ["records/CONTEXT.md#D2"],
    }


def test_r9_html_whitespace_entities_and_metadata_tags_fail_plan_step_instruction_body(tmp_path):
    """R9 P1-03 + P5a: HTML whitespace entities and metadata-only <title>/<svg>/<style>/<script>/<head> fail topology.shape."""
    from impacts_protocol.plan import _has_instruction_body
    from tests.test_plan import workspace as plan_workspace

    for non_instruction in (
        "&nbsp;",
        "&#160;",
        "&#xA0;",
        "<template><template>Task</template>TODO</template>",
        "<title>heading</title>",
        "<svg><title>heading</title></svg>",
        "<style>body { color: red; }</style>",
        "<script>alert(1)</script>",
        "<head><title>doc</title></head>",
    ):
        assert not _has_instruction_body(f"# Draft\n\n{non_instruction}\n"), non_instruction
    assert _has_instruction_body("# Draft\n\n`<h2>` must be replaced by Markdown `##` headings.\n")
    assert not _has_instruction_body("# Draft\n\n<h2>`code_in_heading`</h2>\n")

    p_ws, p_folder = plan_workspace(tmp_path / "p5a-plan")
    review_md = p_folder / "03-review.md"
    front, _, _ = review_md.read_text(encoding="utf-8").partition("\n# Review")
    for body, expect_valid in (
        ("<title>heading</title>", False),
        ("<svg><title>heading</title></svg>", False),
        ("Check.", True),
    ):
        review_md.write_text(f"{front}\n# Review\n\n{body}\n", encoding="utf-8")
        rep = validate(p_ws)
        assert rep.valid is expect_valid, body
        assert len(rep.plans) == (1 if expect_valid else 0), body
        if not expect_valid:
            assert any(i.code == "topology.shape" for i in rep.issues), body


def test_s4a_upstream_cross_case_producer_failure_preserves_predecessor_deadline(tmp_path):
    """S4a: when B replaces waiting A and reads C with a broken written digest, A's deadline stays in due_list."""
    from impacts_protocol import file_references
    from tests.support import HUMAN

    ws, rev = committed_workspace(tmp_path, "s4a-abc")
    att_a = make_attempt(ws / "cases/a", "start", 1, input_bytes="in a")
    (att_a / "output/wait.md").write_text("Request sent.\n", encoding="utf-8")
    e_a = entry_active("start", 1, att_a)
    e_a.update(status="waiting", resume={"trigger": "reply", "continuation_ref": "cases/a/start/001/output/wait.md", "due": "2026-12-31T18:00:00+01:00"})
    write_vorgang(ws, "a", rev, [e_a])

    att_c = make_attempt(ws / "cases/c", "start", 1, input_bytes="in c", output_bytes="producer bytes\n")
    c_out = att_c / "output/ergebnis.md"
    e_c = entry_completed("start", 1, att_c, "weiter")
    e_c["written"][0]["sha256"] = "sha256:" + "0" * 64
    write_vorgang(ws, "c", rev, [e_c])

    att_b = make_attempt(ws / "cases/b", "start", 1, output_bytes="abort b\n")
    e_b = {
        "step_ref": "step:start", "number": 1, "status": "aborted", "status_since": "2026-12-31T12:00:00+01:00",
        "approval": HUMAN,
        "read": [{"input": "input/auftrag.md", **file_references(ws, [c_out.relative_to(ws).as_posix()])[0]}],
        "written": file_references(ws, ["cases/b/start/001/output/ergebnis.md"]),
    }
    write_vorgang(ws, "b", rev, [e_b])
    replace_context(ws / "cases/b/CONTEXT.md", {**read_context(ws / "cases/b/CONTEXT.md"), "predecessor": "cases/a/CONTEXT.md"})

    rep_broken = validate(ws)
    assert not rep_broken.valid and rep_broken.superseded == ()
    pages_broken = site_model(ws)
    assert pages_broken["v-a.html"]["view"]["status"] == "waiting"
    assert [(r["id"], r["due"]) for r in pages_broken["index.html"]["due_list"]] == [("case:a", "2026-12-31T18:00:00+01:00")]
    assert bool(pages_broken["v-b.html"]["issues"]) is True

    # Repairing C's written digest lets healthy B supersede A cleanly.
    e_c["written"] = file_references(ws, [c_out.relative_to(ws).as_posix()])
    write_vorgang(ws, "c", rev, [e_c])
    rep_ok = validate(ws)
    assert rep_ok.valid and rep_ok.superseded == ("cases/a/CONTEXT.md",)
    pages_ok = site_model(ws)
    assert pages_ok["v-a.html"]["view"]["status"] == "superseded"
    assert pages_ok["index.html"]["due_list"] == []


def test_p1a_owner_role_normalization_aligned_between_plan_and_core_step(tmp_path):
    """P1a: trailing spaces and Unicode format chars fail both plan and Core step, while Unicode letters pass both."""
    from tests.support import git, write_context
    from tests.test_plan import workspace as plan_workspace

    for owner_val, expect_valid in (
        ("agent:reviewer ", False),
        ("agent:\u200b", False),
        ("human:müller", True),
    ):
        p_ws, p_folder = plan_workspace(tmp_path / f"plan-{hash(owner_val) & 0xffff}")
        step_md = p_folder / "03-review.md"
        meta = read_context(step_md)
        meta["owner"] = owner_val
        write_context(step_md, meta, "# Review\n\nCheck the draft.\n")
        rep_plan = validate(p_ws)
        assert rep_plan.valid is expect_valid, ("plan", owner_val, rep_plan.issues)

        c_ws, _ = committed_workspace(tmp_path, f"core-{hash(owner_val) & 0xffff}")
        s_ctx = c_ws / "processes/video/start/CONTEXT.md"
        s_meta = read_context(s_ctx)
        s_meta["owner"] = owner_val
        replace_context(s_ctx, s_meta)
        git(c_ws, "add", "processes")
        git(c_ws, "commit", "-qm", "owner probe")
        rep_core = validate(c_ws)
        assert rep_core.valid is expect_valid, ("core", owner_val, rep_core.issues)


def test_pinless_competing_successor_triggers_fork_and_preserves_predecessor_deadline(tmp_path):
    """P1-01: a competing successor omitting `protocol` still triggers fork detection and preserves A's waiting deadline."""
    import json
    import subprocess
    import sys

    for valid_slug, pinless_slug in (("b", "c"), ("c", "b")):
        ws, rev = committed_workspace(tmp_path, f"fork-{valid_slug}-{pinless_slug}")
        att_a = make_attempt(ws / "cases/a", "start", 1, input_bytes="in a")
        (att_a / "output/wait.md").write_text("Waiting on customer.\n", encoding="utf-8")
        e_a = entry_active("start", 1, att_a)
        e_a.update(
            status="waiting",
            resume={
                "trigger": "customer reply",
                "continuation_ref": "cases/a/start/001/output/wait.md",
                "due": "2026-12-31T18:00:00+01:00",
            },
        )
        write_vorgang(ws, "a", rev, [e_a])

        att_v = make_attempt(ws / f"cases/{valid_slug}", "start", 1, input_bytes="in valid")
        write_vorgang(ws, valid_slug, rev, [entry_active("start", 1, att_v)])
        v_ctx = ws / f"cases/{valid_slug}/CONTEXT.md"
        replace_context(v_ctx, {**read_context(v_ctx), "predecessor": "cases/a/CONTEXT.md"})

        att_p = make_attempt(ws / f"cases/{pinless_slug}", "start", 1, input_bytes="in pinless")
        write_vorgang(ws, pinless_slug, rev, [entry_active("start", 1, att_p)])
        p_ctx = ws / f"cases/{pinless_slug}/CONTEXT.md"
        p_meta = read_context(p_ctx)
        p_meta.pop("protocol", None)
        p_meta["predecessor"] = "cases/a/CONTEXT.md"
        replace_context(p_ctx, p_meta)

        rep = validate(ws)
        assert not rep.valid
        assert rep.not_judged == ()
        assert rep.superseded == ()
        fork_paths = {i.path for i in rep.issues if i.code == "execution.attempt"}
        assert fork_paths == {f"cases/{valid_slug}/CONTEXT.md", f"cases/{pinless_slug}/CONTEXT.md"}
        assert any(i.code == "schema.invalid" and i.path == f"cases/{pinless_slug}/CONTEXT.md" for i in rep.issues)

        pages = site_model(ws)
        assert pages["v-a.html"]["view"]["status"] == "waiting"
        assert [(r["id"], r["due"]) for r in pages["index.html"]["due_list"]] == [
            ("case:a", "2026-12-31T18:00:00+01:00")
        ]

        single = json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "impacts_protocol.cli", "view", str(ws / "cases/a/CONTEXT.md"), "--json-stdout"],
                text=True,
            )
        )
        assert single["view"]["status"] == "waiting"


def test_multi_explicit_identity_headers_resolve_unique_anchored_column(tmp_path):
    """P1-02: `| ID | Deal | Stage |` under `Record Library per deal` selects the unique anchored identity column."""
    from impacts_protocol import init_workspace
    from tests.support import git, write_context

    ws, rev = committed_workspace(tmp_path, "multi-id-cols")
    with (ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: deals/ Record Library per deal\n[Deals](deals/CONTEXT.md)\n")
    (ws / "deals").mkdir()
    (ws / "deals/CONTEXT.md").write_text(
        "# Deals\n\n## What to load\n\n- [Pipeline](deals.md)\n\n## Overview\n\n- [Pipeline](deals.md)\n",
        encoding="utf-8",
    )
    att = make_attempt(ws / "cases/c1", "start", 1, input_bytes="in", output_bytes="out")
    write_vorgang(ws, "c1", rev, [entry_completed("start", 1, att, "weiter")])
    c1_ctx = ws / "cases/c1/CONTEXT.md"
    write_context(c1_ctx, read_context(c1_ctx), "# Case\n\n## Subject\n\n[Deal A](../../deals/deals.md#A)\n")
    git(ws, "add", ".")
    git(ws, "commit", "-qm", "deals setup")

    for hdr in ("| ID | Deal | Stage |", "| ID | Subject | Stage |"):
        (ws / "deals/deals.md").write_text(f"{hdr}\n|---|---|---|\n| <a id=\"A\"></a>A | Renewal | won |\n", encoding="utf-8")
        assert validate(ws).valid
        pages = site_model(ws)
        assert pages["index.html"]["funnel"] == [{"stage": "won", "count": 1, "records": ["deals/deals.md#A"]}]
        assert pages["v-c1.html"]["subject"] == {"record": "deals/deals.md#A", "stage": "won"}

    # Tied single-anchor coverage across two explicit identity columns stays ambiguous (empty funnel, unresolved link).
    (ws / "deals/deals.md").write_text(
        "| ID | Deal | Stage |\n|---|---|---|\n| <a id=\"A\"></a>A | <a id=\"deal-a\"></a>Renewal | won |\n",
        encoding="utf-8",
    )
    pages_tied = site_model(ws)
    assert pages_tied["index.html"]["funnel"] == []
    assert pages_tied["v-c1.html"]["subject"] is None

    # Decision anchor with unlinked ID cell still stays out of funnel.
    (ws / "deals/deals.md").write_text(
        "| Decision | ID | Stage |\n|---|---|---|\n| <a id=\"approval-7\"></a>Approved | D1 | won |\n",
        encoding="utf-8",
    )
    assert site_model(ws)["index.html"]["funnel"] == []


def test_record_library_instance_attachments_and_frontmatter_do_not_inflate_funnel(tmp_path):
    """P1-03: supporting `.md` files inside Record Library instance folders and YAML frontmatter `Stage:` never enter funnel."""
    from impacts_protocol import init_workspace
    from tests.support import git

    ws = init_workspace(tmp_path / "inst-attach")
    git(ws, "init", "-q")
    with (ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write(
            "\nForm: delivery/ Record Library per deal\n"
            "Form: archive/ Record Library per record kind\n"
            "[Delivery](delivery/CONTEXT.md)\n"
            "[Archive](archive/CONTEXT.md)\n"
        )
    (ws / "delivery/edition").mkdir(parents=True)
    (ws / "delivery/CONTEXT.md").write_text(
        "# Delivery\n\n## What to load\n\n- [Edition](edition/CONTEXT.md)\n\n## Overview\n\n- [Edition](edition/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "delivery/edition/CONTEXT.md").write_text(
        "---\ntitle: Edition\nStage: won\n---\n# Edition\n\nStage: lost\n\n- [Supporting text](01-text.md)\n",
        encoding="utf-8",
    )
    (ws / "delivery/edition/01-text.md").write_text(
        "---\nStage: won\n---\n# Draft\n\nStage: won\n\n| ID | Stage |\n|---|---|\n| <a id=\"P1\"></a>P1 | won |\n",
        encoding="utf-8",
    )

    (ws / "archive/offers/2026/o-1").mkdir(parents=True)
    (ws / "archive/CONTEXT.md").write_text(
        "# Archive\n\n## What to load\n\n- [Offers](offers/CONTEXT.md)\n\n## Overview\n\n"
        "Form: offers/ Record Library per offer\n- [Offers](offers/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "archive/offers/CONTEXT.md").write_text(
        "# Offers\n\n## What to load\n\n- [2026](2026/CONTEXT.md)\n\n## Overview\n\n- [2026](2026/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "archive/offers/2026/CONTEXT.md").write_text(
        "# 2026\n\nForm: Record Library per offer\n\n## What to load\n\n- [o-1](o-1/CONTEXT.md)\n\n## Overview\n\n- [o-1](o-1/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "archive/offers/2026/o-1/CONTEXT.md").write_text("# Offer 1\n\nStage: sent\n\n- [Note](note.md)\n", encoding="utf-8")
    (ws / "archive/offers/2026/o-1/note.md").write_text("# Historical note\n\nStage: won\n", encoding="utf-8")

    rep = validate(ws)
    assert rep.valid, rep.issues
    assert site_model(ws)["index.html"]["funnel"] == [
        {"stage": "lost", "count": 1, "records": ["delivery/edition/CONTEXT.md"]},
        {"stage": "sent", "count": 1, "records": ["archive/offers/2026/o-1/CONTEXT.md"]},
    ]


def test_valid_for_rejects_preview_pin_and_missing_case_paths(tmp_path):
    """`valid_for` / `can_continue` require a non-preview report and an actual case router on disk."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_reference_files", "06_evaluations/reference_files.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ws, rev = committed_workspace(tmp_path, "valid-for-probe")
    att = make_attempt(ws / "cases/real", "start", 1, input_bytes="in")
    write_vorgang(ws, "real", rev, [entry_active("start", 1, att)])

    rep = validate(ws)
    assert mod.can_continue(rep, "cases/real") is True
    assert mod.can_continue(rep, "cases/ghost") is False
    assert mod.valid_for(rep, "vorgaenge/real") is False

    rep_preview = validate(ws, preview_pin=True)
    assert rep_preview.valid and rep_preview.preview_pin is True
    assert mod.can_continue(rep_preview, "cases/real") is False
    assert mod.valid_for(rep_preview, "cases/real", allow_superseded=True) is False


def test_approval_and_hold_human_attribution_reject_invisible_format_characters(tmp_path):
    """`approval.by` and `none:` hold attribution reject invisible Unicode format chars while retaining Unicode letters."""
    import shutil
    from tests.support import git

    for actor, expect_valid in (("human:\u200b", False), ("human:lead ", False), ("human:müller", True)):
        ws, _ = committed_workspace(tmp_path, f"actor-{hash(actor) & 0xffff}")
        shutil.rmtree(ws / "processes/video/pruefen")
        p_ctx = ws / "processes/video/start/CONTEXT.md"
        p_meta = read_context(p_ctx)
        p_meta.update(owner="human:lead", gate="human", evidence={"output/ergebnis.md": "Authority-bound"}, routes={"approved": "end:done", "rejected": "end:no"})
        replace_context(p_ctx, p_meta)
        v_ctx = ws / "processes/video/CONTEXT.md"
        replace_context(v_ctx, {**read_context(v_ctx), "result": {**read_context(v_ctx)["result"], "achieved": ["end:done"]}})
        (ws / "scratch").mkdir()
        (ws / "scratch/note.txt").write_text("parked\n", encoding="utf-8")
        with (ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
            handle.write(f"\nForm: scratch/ none: parked; decided by {actor}\n")
        git(ws, "add", ".")
        git(ws, "commit", "-qm", "gate + hold setup")
        rev = git(ws, "rev-parse", "HEAD:processes/video")

        att = make_attempt(ws / "cases/c", "start", 1, input_bytes="in", output_bytes="approved\n")
        e = entry_completed("start", 1, att, "approved", approval={"by": actor, "at": "2026-12-31T12:00:00+01:00"})
        write_vorgang(ws, "c", rev, [e])

        rep = validate(ws)
        assert rep.valid is expect_valid, (actor, rep.issues)
        if not expect_valid:
            codes = {i.code for i in rep.issues}
            expected_codes = (
                {"schema.invalid", "trust.invalid", "topology.form_invalid"}
                if "\u200b" in actor
                else {"schema.invalid", "trust.invalid"}
            )
            assert expected_codes <= codes, (actor, codes)


def test_p1_upstream_producer_failure_populates_incomplete_inventory_and_withholds_due_list(tmp_path):
    """P1: upstream digest or direct producer-byte failure withholds untrusted due_list and names the case in incomplete_inventory."""
    from impacts_protocol import file_references
    from impacts_protocol.view import case_model, write
    from tests.support import entry_waiting, write_case
    from tests.test_view import elements, render_page, text_content

    def put_case(ws, rev, name, kind="active", pred=None, src=None):
        att = make_attempt(
            ws / "cases" / name,
            "start",
            1,
            input_bytes="in-" + name,
            output_bytes="out-" + name if kind == "completed" else None,
        )
        if kind == "waiting":
            entry = entry_waiting("start", 1, att)
            entry["resume"]["due"] = "2027-01-02T18:00:00+01:00"
        elif kind == "completed":
            entry = entry_completed("start", 1, att, "weiter")
        else:
            entry = entry_active("start", 1, att)
        if src:
            entry["read"] = [
                {
                    "input": "input/auftrag.md",
                    **file_references(ws, [f"cases/{src}/start/001/output/ergebnis.md"])[0],
                }
            ]
        router = write_case(ws, name, rev, [entry]) / "CONTEXT.md"
        if pred:
            meta = read_context(router)
            meta["predecessor"] = f"cases/{pred}/CONTEXT.md"
            replace_context(router, meta)
        return router

    ws, rev = committed_workspace(tmp_path, "p1-producer")
    d = put_case(ws, rev, "d", "completed")
    put_case(ws, rev, "c", "completed", src="d")
    put_case(ws, rev, "a", "waiting", src="c")

    healthy = site_model(ws)["index.html"]
    assert [[q["id"], q["due"]] for q in healthy["due_list"]] == [["case:a", "2027-01-02T18:00:00+01:00"]]
    assert healthy["incomplete_inventory"] == []

    d_meta = read_context(d)
    d_meta["attempts"][0]["written"][0]["sha256"] = "sha256:" + "1" * 64
    replace_context(d, d_meta)

    for with_successor in (False, True):
        if with_successor:
            put_case(ws, rev, "b", "active", pred="a")
        rep = validate(ws)
        assert not rep.valid and rep.superseded == ()
        pages = site_model(ws)
        ov = pages["index.html"]
        assert ov["due_list"] == []
        inc_paths = {item["path"]: item for item in ov["incomplete_inventory"]}
        assert "cases/a/CONTEXT.md" in inc_paths
        assert "binding.reference_digest" in inc_paths["cases/a/CONTEXT.md"]["reason"]

    for lang, empty_label in (("en", "0 · No waiting due items"), ("de", "0 · Keine fälligen Wartepunkte")):
        empty_dom = render_page(tmp_path, write.page_html({**healthy, "due_list": [], "incomplete_inventory": [], "language": lang}))
        assert empty_label in text_content(empty_dom["sheet"])
        dom = render_page(tmp_path, write.page_html({**pages["index.html"], "language": lang}))
        shown = text_content(dom["sheet"])
        assert empty_label not in shown
        first_sec = next(text_content(e) for e in elements(dom["sheet"]) if e["tagName"] == "SECTION")
        assert "cases/a/CONTEXT.md" in first_sec and "binding.reference_digest" in first_sec

    # Direct edit to producer output bytes on disk uses the same incomplete_inventory refusal across overview, selected, and single views.
    ws_direct, rev_direct = committed_workspace(tmp_path, "p1-direct-bytes")
    put_case(ws_direct, rev_direct, "c", "completed")
    a_direct = put_case(ws_direct, rev_direct, "a", "waiting", src="c")
    put_case(ws_direct, rev_direct, "h", "waiting")
    (ws_direct / "cases/c/start/001/output/ergebnis.md").write_text("revised synthetic output", encoding="utf-8")
    assert not validate(ws_direct).valid
    direct_pages = site_model(ws_direct)
    direct_ov = direct_pages["index.html"]
    assert [q["id"] for q in direct_ov["due_list"]] == ["case:h"]
    direct_inc = {item["path"]: item["reason"] for item in direct_ov["incomplete_inventory"]}
    assert "binding.reference_digest" in direct_inc.get("cases/a/CONTEXT.md", "")
    assert direct_pages["v-a.html"]["incomplete_inventory"]["path"] == "cases/a/CONTEXT.md"
    assert site_model(ws_direct, cases=["a"])["v-a.html"]["incomplete_inventory"]["path"] == "cases/a/CONTEXT.md"
    assert case_model(a_direct)["incomplete_inventory"]["path"] == "cases/a/CONTEXT.md"
    for lang, empty_label in (("en", "0 · No waiting due items"), ("de", "0 · Keine fälligen Wartepunkte")):
        ov_only_a = {**direct_ov, "due_list": [], "language": lang}
        assert empty_label not in text_content(render_page(tmp_path, write.page_html(ov_only_a))["sheet"])

    ws2, rev2 = committed_workspace(tmp_path, "p1-cross")
    put_case(ws2, rev2, "a", "waiting")
    d2 = put_case(ws2, rev2, "d", "completed")
    put_case(ws2, rev2, "c", "completed", src="d")
    put_case(ws2, rev2, "b", "active", pred="a", src="c")
    put_case(ws2, rev2, "x", "waiting")
    put_case(ws2, rev2, "y", "active", pred="x")
    d2_meta = read_context(d2)
    d2_meta["attempts"][0]["written"][0]["sha256"] = "sha256:" + "1" * 64
    replace_context(d2, d2_meta)

    rep2 = validate(ws2)
    assert not rep2.valid
    assert rep2.superseded == ("cases/x/CONTEXT.md",)
    ov2 = site_model(ws2)["index.html"]
    assert [[q["id"], q["due"]] for q in ov2["due_list"]] == [["case:a", "2027-01-02T18:00:00+01:00"]]
    assert "cases/b/CONTEXT.md" in {q["path"] for q in ov2["incomplete_inventory"]}


def test_p2_mixed_scope_binding_113_and_not_judged_case_counts(tmp_path):
    """P2: incompatible scope always emits superseded == () in normal & preview, keeps A/B view consistent, and counts pinless retired cases."""
    from impacts_protocol.view import case_model
    from tests.support import entry_waiting, write_case

    ws, rev = committed_workspace(tmp_path, "p2-mixed")
    att_a = make_attempt(ws / "cases/a", "start", 1, input_bytes="a")
    wait_a = entry_waiting("start", 1, att_a)
    wait_a["resume"]["due"] = "2027-01-02T18:00:00+01:00"
    a = write_case(ws, "a", rev, [wait_a]) / "CONTEXT.md"
    att_b = make_attempt(ws / "cases/b", "start", 1, input_bytes="b")
    b = write_case(ws, "b", rev, [entry_active("start", 1, att_b)]) / "CONTEXT.md"
    replace_context(b, {**read_context(b), "predecessor": "cases/a/CONTEXT.md"})
    assert validate(ws).superseded == ("cases/a/CONTEXT.md",)

    att_c = make_attempt(ws / "cases/c", "start", 1, input_bytes="c")
    wait_c = entry_waiting("start", 1, att_c)
    c = write_case(ws, "c", rev, [wait_c]) / "CONTEXT.md"
    replace_context(c, {**read_context(c), "protocol": "v0.13.1"})

    def assert_mixed_scope():
        rep = validate(ws)
        prev = validate(ws, preview_pin=True)
        assert not rep.valid and rep.superseded == () and prev.superseded == ()
        full = site_model(ws)
        sel = site_model(ws, cases=["a", "b"])
        assert full["v-a.html"]["view"]["status"] == sel["v-a.html"]["view"]["status"] == case_model(a)["view"]["status"] == "waiting"
        assert full["v-b.html"].get("view") is None and sel["v-b.html"].get("view") is None and case_model(b).get("view") is None
        assert full["v-b.html"]["issues"] and sel["v-b.html"]["issues"] and case_model(b)["issues"]
        return prev

    p_sep = assert_mixed_scope()
    assert p_sep.not_judged_counts == {"case": 1}

    # Giving unjudged C predecessor A must not flip B's status in full, selected, or single views.
    replace_context(c, {**read_context(c), "predecessor": "cases/a/CONTEXT.md"})
    assert_mixed_scope()

    # Missing pin in cases/c/CONTEXT.md -> schema error, not_judged_counts['case'] == 0, still mixed scope.
    meta_no_pin = read_context(c)
    meta_no_pin.pop("predecessor")
    meta_no_pin.pop("protocol")
    replace_context(c, meta_no_pin)
    p_no_pin = assert_mixed_scope()
    assert p_no_pin.not_judged_counts == {"case": 0}

    # Pinless retired router vorgaenge/c/CONTEXT.md -> counted in not_judged_counts['case'] == 1.
    (ws / "vorgaenge").mkdir()
    (ws / "cases/c").rename(ws / "vorgaenge/c")
    p_ret = assert_mixed_scope()
    assert p_ret.not_judged_counts == {"case": 1}

    # Empty vorgaenge/, empty hauptprozesse/, and populated hauptprozesse/ all obey Binding 113.
    import shutil
    shutil.rmtree(ws / "vorgaenge/c")
    assert_mixed_scope()
    (ws / "vorgaenge").rmdir()
    (ws / "hauptprozesse").mkdir()
    assert_mixed_scope()
    (ws / "hauptprozesse/file.md").write_text("retired\n", encoding="utf-8")
    assert_mixed_scope()

    # Stray file in cases/ emits structure.level without breaking judged chain supersession or reviving superseded deadlines;
    # root-only pin mismatch fails closed by default while remaining diagnostically previewable via --preview-pin.
    ws_chain, rev_chain = committed_workspace(tmp_path, "p2-chain-stray")
    for slug, status, pred in (("a", "waiting", None), ("b", "waiting", "a"), ("c", "active", "b")):
        att = make_attempt(ws_chain / f"cases/{slug}", "start", 1, input_bytes=slug)
        ent = entry_waiting("start", 1, att) if status == "waiting" else entry_active("start", 1, att)
        if status == "waiting":
            ent["resume"]["due"] = "2027-01-02T18:00:00+01:00"
        c_ctx = write_case(ws_chain, slug, rev_chain, [ent]) / "CONTEXT.md"
        if pred:
            replace_context(c_ctx, {**read_context(c_ctx), "predecessor": f"cases/{pred}/CONTEXT.md"})
    chain = {"cases/a/CONTEXT.md", "cases/b/CONTEXT.md"}
    assert validate(ws_chain).valid and set(validate(ws_chain).superseded) == chain
    stray = ws_chain / "cases/stray.txt"
    stray.write_text("synthetic folder noise", encoding="utf-8")
    r_stray = validate(ws_chain)
    assert not r_stray.valid and [(i.path, i.code) for i in r_stray.issues] == [("cases/stray.txt", "structure.level")]
    assert set(r_stray.superseded) == chain and site_model(ws_chain)["index.html"]["due_list"] == []
    stray.unlink()
    root_ctx = ws_chain / "CONTEXT.md"
    replace_context(root_ctx, {**read_context(root_ctx), "protocol": "v0.13.1"})
    r_mis = validate(ws_chain)
    prev_mis = validate(ws_chain, preview_pin=True)
    assert not r_mis.valid and not r_mis.workspace_judged and r_mis.superseded == ()
    assert prev_mis.preview_pin and prev_mis.valid and prev_mis.judged["case"] == 3 and not prev_mis.not_judged
    att_x = make_attempt(ws_chain / "cases/x", "start", 1, input_bytes="x")
    x_ctx = write_case(ws_chain, "x", rev_chain, [entry_active("start", 1, att_x)]) / "CONTEXT.md"
    replace_context(x_ctx, {**read_context(x_ctx), "protocol": "v0.13.1"})
    prev_mixed = validate(ws_chain, preview_pin=True)
    assert not prev_mixed.valid and prev_mixed.superseded == ()
    assert any(item.path == "cases/x/CONTEXT.md" for item in prev_mixed.not_judged)


def test_p3_record_identity_spaces_attachments_and_decision_id_headers(tmp_path):
    """P3: Record Library folders with spaces, supporting attachment notes, and Decision ID secondary anchors resolve cleanly."""
    import shutil
    from impacts_protocol import init_workspace
    from impacts_protocol.view import case_model
    from tests.support import entry_waiting, git, write_case

    ws, rev = committed_workspace(tmp_path, "p3-deals")
    att = make_attempt(ws / "cases/c1", "start", 1, input_bytes="in")
    wait = entry_waiting("start", 1, att)
    wait["resume"]["due"] = "2027-01-03T11:00:00+01:00"
    case = write_case(ws, "c1", rev, [wait]) / "CONTEXT.md"
    base_ctx = case.read_text(encoding="utf-8")
    with (ws / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: deals/ Record Library per deal\n[Deals](deals/CONTEXT.md)\n")
    (ws / "deals/edition").mkdir(parents=True)
    (ws / "deals/CONTEXT.md").write_text(
        "# Deals\n\n## What to load\n\n- [Edition](edition/CONTEXT.md)\n\n## Overview\n", encoding="utf-8"
    )
    (ws / "deals/edition/CONTEXT.md").write_text(
        "# Edition\n\nStage: lost\n\n- [Note](note.md)\n", encoding="utf-8"
    )
    (ws / "deals/edition/note.md").write_text("# Historical note\n\nStage: won\n", encoding="utf-8")

    case.write_text(base_ctx + "\n## Subject\n\n[Edition](../../deals/edition/note.md)\n", encoding="utf-8")
    assert validate(ws).valid
    m_note = site_model(ws)
    assert m_note["v-c1.html"]["subject"] is None and case_model(case)["subject"] is None
    assert m_note["index.html"]["funnel"] == [{"stage": "lost", "count": 1, "records": ["deals/edition/CONTEXT.md"]}]
    (ws / "deals/edition/CONTEXT.md").unlink()
    m_missing_router = site_model(ws)
    assert m_missing_router["v-c1.html"]["subject"] is None and case_model(case)["subject"] is None
    assert m_missing_router["index.html"]["funnel"] == []

    shutil.rmtree(ws / "deals/edition")
    case.write_text(base_ctx + "\n## Subject\n\n[Edition](../../deals/deals.md#D1)\n", encoding="utf-8")
    (ws / "deals/CONTEXT.md").write_text(
        "# Deals\n\n## What to load\n\n- [Deals](deals.md)\n\n## Overview\n", encoding="utf-8"
    )
    for hdr in ("Decision", "Decision ID", "Freigabe-ID"):
        (ws / "deals/deals.md").write_text(
            f"| Deal number | {hdr} | Stage |\n|---|---|---|\n"
            "| <a id=\"D1\"></a>D1 | <a id=\"A1\"></a>Approved | won |\n"
            "| <a id=\"D2\"></a>D2 | <a id=\"A2\"></a>Approved | lost |\n",
            encoding="utf-8",
        )
        assert validate(ws).valid
        m_tbl = site_model(ws)
        assert m_tbl["v-c1.html"]["subject"] == {"record": "deals/deals.md#D1", "stage": "won"}
        assert m_tbl["index.html"]["funnel"] == [
            {"stage": "lost", "count": 1, "records": ["deals/deals.md#D2"]},
            {"stage": "won", "count": 1, "records": ["deals/deals.md#D1"]},
        ]

    ws_sp = init_workspace(tmp_path / "p3-spaces")
    git(ws_sp, "init", "-q")
    with (ws_sp / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per category\n[Records](records/CONTEXT.md)\n")
    (ws_sp / "records/paid orders").mkdir(parents=True)
    (ws_sp / "records/CONTEXT.md").write_text(
        "# Records\n\n## What to load\n\n- [Orders](<paid orders/CONTEXT.md>)\n\n## Overview\n\n"
        "Form: paid orders/ Record Library per order\n",
        encoding="utf-8",
    )
    (ws_sp / "records/paid orders/CONTEXT.md").write_text(
        "# Orders\n\n## What to load\n\n- [Orders](orders.md)\n\n## Overview\n", encoding="utf-8"
    )
    (ws_sp / "records/paid orders/orders.md").write_text(
        "| ID | Stage |\n|---|---|\n| <a id=\"D1\"></a>D1 | won |\n| <a id=\"D2\"></a>D2 | lost |\n",
        encoding="utf-8",
    )
    assert validate(ws_sp).valid
    assert site_model(ws_sp)["index.html"]["funnel"] == [
        {"stage": "lost", "count": 1, "records": ["records/paid orders/orders.md#D2"]},
        {"stage": "won", "count": 1, "records": ["records/paid orders/orders.md#D1"]},
    ]

    # Approval request ID beside Customer ID never assigns request stage to Customer ID (#C1);
    # spaced/non-ASCII Context Map folder pairs keep distinct rendered page filenames (S3).
    ws_req, rev_req = committed_workspace(tmp_path, "p3-request-vs-customer")
    att_r = make_attempt(ws_req / "cases/a", "start", 1, input_bytes="in")
    wait_r = entry_waiting("start", 1, att_r)
    wait_r["resume"]["due"] = "2027-01-03T11:00:00+01:00"
    a_req = write_case(ws_req, "a", rev_req, [wait_r]) / "CONTEXT.md"
    with (ws_req / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: requests/ Record Library per request\n[Requests](requests/CONTEXT.md)\n")
    (ws_req / "requests").mkdir()
    (ws_req / "requests/CONTEXT.md").write_text(
        "# Requests\n\n## What to load\n\n[Requests](requests.md)\n\n## Overview\n", encoding="utf-8"
    )
    a_req.write_text(a_req.read_text(encoding="utf-8") + "\n## Subject\n\n[Request](../../requests/requests.md#C1)\n", encoding="utf-8")
    for title in ("Request ID", "Approval request ID"):
        (ws_req / "requests/requests.md").write_text(
            f"| {title} | Customer ID | Stage |\n|---|---|---|\n| <a id=\"R1\"></a>R1 | <a id=\"C1\"></a>C1 | approved |\n",
            encoding="utf-8",
        )
        assert validate(ws_req).valid
        f_rows = [r for s in site_model(ws_req)["index.html"]["funnel"] for r in s["records"]]
        assert case_model(a_req)["subject"] is None
        assert f_rows == ["requests/requests.md#R1"] or (title != "Request ID" and f_rows == [])

    # P1-01, P1-02, P2-02: 2-column foreign-ID table under `per request`, unfragmented link to unresolved table, and `## Subject <code>example</code>` all abstain.
    base_req_ctx = a_req.read_text(encoding="utf-8").split("\n## Subject", 1)[0]
    (ws_req / "requests/requests.md").write_text(
        "| Customer ID | Stage |\n|---|---|\n| <a id=\"C1\"></a>C1 | approved |\n",
        encoding="utf-8",
    )
    assert record_stages((ws_req / "requests/requests.md").read_text(encoding="utf-8"), unit="request") == {}
    assert validate(ws_req).valid and case_model(a_req)["subject"] is None and site_model(ws_req)["index.html"]["funnel"] == []

    (ws_req / "requests/requests.md").write_text(
        "| Request ID | Customer ID | Stage |\n|---|---|---|\n| R1 | C1 | approved |\n| R2 | C2 | rejected |\n",
        encoding="utf-8",
    )
    a_req.write_text(base_req_ctx + "\n## Subject\n\n[Request](../../requests/requests.md)\n", encoding="utf-8")
    assert validate(ws_req).valid and case_model(a_req)["subject"] is None and site_model(ws_req)["index.html"]["funnel"] == []

    for empty_hdr in ("| Request ID | Stage |\n|---|---|\n", "| Anfrage-ID | Stufe |\n|---|---|\n"):
        (ws_req / "requests/requests.md").write_text(empty_hdr, encoding="utf-8")
        assert validate(ws_req).valid and case_model(a_req)["subject"] is None and site_model(ws_req)["index.html"]["funnel"] == []

    (ws_req / "requests/requests.md").write_text(
        "| Request ID | Stage |\n|---|---|\n| <a id=\"R1\"></a>R1 | approved |\n",
        encoding="utf-8",
    )
    a_req.write_text(base_req_ctx + "\n## Subject <code>example</code>\n\n[Request](../../requests/requests.md#R1)\n", encoding="utf-8")
    assert validate(ws_req).valid and case_model(a_req)["subject"] is None
    a_req.write_text(base_req_ctx + "\n## Subject <!-- note -->\n\n[Request](../../requests/requests.md#R1)\n", encoding="utf-8")
    assert validate(ws_req).valid and case_model(a_req)["subject"] == {"record": "requests/requests.md#R1", "stage": "approved"}

    for idx, prefix in enumerate(("team reports", "büro")):
        ws_cm = init_workspace(tmp_path / f"s3-pages-{idx}")
        git(ws_cm, "init", "-q")
        for folder, fname in ((prefix, "customer-request.md"), (f"{prefix}-customer", "request.md")):
            with (ws_cm / "CONTEXT.md").open("a", encoding="utf-8") as handle:
                handle.write(f"\nForm: {folder}/ Context Map per capture\n[Analysis](<{folder}/CONTEXT.md>)\n")
            (ws_cm / folder).mkdir()
            (ws_cm / folder / "CONTEXT.md").write_text(f"# Study\n\n## What to load\n\n[Review]({fname})\n\n## Overview\n", encoding="utf-8")
            (ws_cm / folder / fname).write_text(f"---\ntype: as-is-process\n---\n\n# Review {folder}\n", encoding="utf-8")
        assert validate(ws_cm).valid
        cm_pages = [p["page"] for p in site_model(ws_cm)["index.html"]["as_is"]["pages"]]
        assert len(cm_pages) == 2 and len(set(cm_pages)) == 2


def test_p4_archived_blocks_on_heading_or_table_lines_and_matrix_versioned_source(tmp_path):
    """P4: archived comment/raw HTML blocks never leak source pairs or hide level-2 headings, and matrix summarizes Git-bound sources."""
    import shutil
    from impacts_protocol import file_references, init_workspace
    from impacts_protocol.reference_files import parse_handoff_mappings
    from impacts_protocol.view import project, write
    from tests.support import git, write_case
    from tests.test_view import render_page, text_content

    line = "On route `weiter`: `output/ergebnis.md -> step:pruefen:input/auftrag.md`."
    archived = "- Source input: `records/old.md`\n- Data kind: `Foundations`\n\n" + line.replace("ergebnis", "archive") + "\n"
    for lang in ("en", "de"):
        ws = init_workspace(tmp_path / f"hand-{lang}", language=lang)
        git(ws, "init", "-q")
        proc = shutil.copytree(ROOT / "06_evaluations/conformance/fixtures/base/processes/approval", ws / "processes/approval")
        step_path = proc / "start/CONTEXT.md"
        raw = step_path.read_text(encoding="utf-8")
        heading = "Inputs" if lang == "en" else "Eingaben"
        for prefix in ("Archived.", "### Archived", "## Archived", "- Archived.", "| Archived |", ""):
            containers = (
                (("<!--", "-->"), ("<pre>", "</pre>"), ("<template>", "</template>"), ("<code>", "</code>"), ("<textarea>", "</textarea>"), ('<pre class="sample">', "</pre>"))
                if prefix == "Archived."
                else (("<!--", "-->"), ("<pre>", "</pre>"))
            )
            for opening, closing in containers:
                body = (
                    f"\n## {heading}\n\n"
                    "- Source input: `input/auftrag.md`\n"
                    "- Data kind: `Received source`\n\n"
                    f"{prefix} {opening}\n{archived}\n{closing}\n\n{line}\n"
                )
                full_text = raw + body
                step_path.write_text(full_text, encoding="utf-8")
                expected_line = next(i for i, l in enumerate(full_text.splitlines(), 1) if l == line)
                assert validate(ws).valid
                page = site_model(ws)["a-approval.html"]
                out = page["nodes"][1]["handoffs"]
                inc = page["nodes"][2]["incoming_handoffs"]
                assert len(parse_handoff_mappings(body)) == len(out) == len(inc) == 1
                assert out[0]["source_line"] == expected_line
                assert page["nodes"][1]["source_kinds"] == [{"input": "input/auftrag.md", "kind": "Received source"}]

        proc_name, authority, act = (
            ("Processing", "Authority", "Human: Approve.")
            if lang == "en"
            else ("Verarbeitung", "Befugnis", "Mensch: Genehmigen.")
        )
        step_path.write_text(
            raw + f"\n## {proc_name}\n\n- Agent: Draft.\n\n## {authority} <!--\nold\n-->\n\n- {act}\n",
            encoding="utf-8",
        )
        assert validate(ws).valid
        node = site_model(ws)["a-approval.html"]["nodes"][1]
        assert [r["kind"] for r in project.step_refs(node)["execution"]] == ["agent"]
        assert authority in [s["heading"] for s in node["sections"]]

        for unclosed in ("<!--", "<template>", "    <!--", "    <template>", "    <pre>"):
            closing = "\n-->" if unclosed == "    <!--" else ""
            step_path.write_text(
                raw
                + f"\n## {proc_name}\n\n- Agent: Draft.\n\n{unclosed}\n"
                + "- Source input: `records/old.md`\n- Data kind: `Foundations`\n\n"
                + f"- Owner: Former finance reviewer\n- {act}{closing}\n",
                encoding="utf-8",
            )
            assert validate(ws).valid
            u_node = site_model(ws)["a-approval.html"]["nodes"][1]
            assert [r["kind"] for r in project.step_refs(u_node)["execution"]] == ["agent"]
            assert project.step_owners(u_node) == [] and u_node["source_kinds"] == []

        for opener, closer in (("<!--", "-->"), ("<template>", "</template>"), ("<pre>", "</pre>")):
            step_path.write_text(
                raw
                + f"\n## {proc_name}\n\n- Agent: Draft.\n\n    Archive below.\n    {opener}\n"
                + "- Source input: `records/old.md`\n- Data kind: `Foundations`\n"
                + f"- Owner: Former finance reviewer\n- {act}\n{closer}\n- Agent: Continue.\n",
                encoding="utf-8",
            )
            assert validate(ws).valid
            c_node = site_model(ws)["a-approval.html"]["nodes"][1]
            assert [r["kind"] for r in project.step_refs(c_node)["execution"]] == ["agent", "agent"]
            assert project.step_owners(c_node) == [] and c_node["source_kinds"] == []

    from impacts_protocol.view import blocks as view_blocks

    for ver in ("v1", "v2"):
        title, _, secs = view_blocks.document(
            f"# Release <code>{ver}</code> <!-- note -->\n"
            f"## Changes to <code>{ver}</code> <!-- note -->\n"
            "<code>## Fake</code>\n"
            f"### Remove <code>{ver}</code> <!-- note -->",
            1,
        )
        assert title == f"Release <code>{ver}</code>"
        assert [s["heading"] for s in secs] == [f"Changes to <code>{ver}</code>"]
        assert secs[0]["blocks"][-1] == {"type": "heading", "spans": [["t", f"Remove <code>{ver}</code>", ""]], "line": 4}

    # Matrix summarizes Git-bound versioned_source alongside attempt_output and renders it in DOM.
    ws_m = init_workspace(tmp_path / "matrix-src", language="en")
    git(ws_m, "init", "-q")
    git(ws_m, "config", "user.name", "Test")
    git(ws_m, "config", "user.email", "test@example.invalid")
    proc_m = shutil.copytree(ROOT / "06_evaluations/conformance/fixtures/base/processes/approval", ws_m / "processes/approval")
    (proc_m / "start/CONTEXT.md").write_text(
        (proc_m / "start/CONTEXT.md").read_text(encoding="utf-8").replace("check:", "owner: agent:intake\ncheck:")
        + "\n## Outputs and effects\n\nOn route `weiter`: `output/ergebnis.md -> step:pruefen:input/auftrag.md`.\n",
        encoding="utf-8",
    )
    (proc_m / "pruefen/CONTEXT.md").write_text(
        (proc_m / "pruefen/CONTEXT.md").read_text(encoding="utf-8").replace("gate: human", "gate: human\nowner: human:reviewer"),
        encoding="utf-8",
    )
    with (ws_m / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per request\n[Records](records/CONTEXT.md)\n")
    (ws_m / "records").mkdir()
    (ws_m / "records/CONTEXT.md").write_text("# Records\n\n## What to load\n\n[Req](request.md)\n\n## Overview\n", encoding="utf-8")
    (ws_m / "records/request.md").write_text("# Request\nStage: pending\n", encoding="utf-8")
    git(ws_m, "add", ".")
    git(ws_m, "commit", "-qm", "init")
    tree = git(ws_m, "rev-parse", "HEAD:processes/approval")
    commit_rev = "git-commit:" + git(ws_m, "rev-parse", "HEAD")

    packet = ws_m / "cases/review/start/001/output/ergebnis.md"
    packet.parent.mkdir(parents=True)
    packet.write_text("Reviewed.\n", encoding="utf-8")
    followup = ws_m / "cases/review/pruefen/001/output/request.md"
    followup.parent.mkdir(parents=True)
    followup.write_text("Pending.\n", encoding="utf-8")
    out_ref = file_references(ws_m, [packet.relative_to(ws_m).as_posix()])[0]
    src_ref = file_references(ws_m, ["records/request.md"])[0]
    write_case(ws_m, "review", tree, [
        {
            "step_ref": "step:start", "number": 1, "status": "completed",
            "status_since": "2027-01-01T10:00:00+01:00",
            "read": [{**src_ref, "revision": commit_rev, "input": "input/auftrag.md"}],
            "written": [out_ref], "selected_route": "weiter",
        },
        {
            "step_ref": "step:pruefen", "number": 1, "status": "waiting",
            "status_since": "2027-01-01T11:00:00+01:00",
            "read": [{**out_ref, "input": "input/auftrag.md"}],
            "resume": {"trigger": "gate: human", "continuation_ref": followup.relative_to(ws_m).as_posix(), "due": "2027-01-03T10:00:00+01:00"},
        },
    ])
    assert validate(ws_m).valid
    c_page = site_model(ws_m)["v-review.html"]
    by_step = {
        s["id"]: s["attempts"][0]["bound_inputs"]
        for row in c_page["matrix"]["rows"]
        for cell in row["cells"]
        for s in cell["steps"]
    }
    assert by_step["step:start"] == [{
        "kind": "versioned_source",
        "input": "input/auftrag.md",
        "path": "records/request.md",
        "revision": commit_rev,
        "sha256": src_ref["sha256"],
    }]
    rendered_case = text_content(render_page(tmp_path, write.page_html({**c_page, "language": "en"}))["head"])
    assert "records/request.md" in rendered_case and commit_rev[len("git-commit:") : len("git-commit:") + 8] in rendered_case
