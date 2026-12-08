"""Regression tests for P0/P1 oracle hardening and protocol Markdown anchor integrity."""

from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
import re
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
    a_att = make_attempt(root / "vorgaenge" / "alpha", "start", 1, input_bytes="a")
    b_att = make_attempt(root / "vorgaenge" / "beta", "start", 1, input_bytes="b")
    a_dir = write_vorgang(root, "alpha", revision, [entry_active("start", 1, a_att)])
    b_dir = write_vorgang(root, "beta", revision, [entry_active("start", 1, b_att)])

    for folder, pred in ((a_dir, "vorgaenge/beta/CONTEXT.md"), (b_dir, "vorgaenge/alpha/CONTEXT.md")):
        meta = read_context(folder / "CONTEXT.md")
        meta["vorgaenger"] = pred
        replace_context(folder / "CONTEXT.md", meta)

    report = validate(root)
    assert not report.valid
    assert any("Cyclic vorgaenger chain" in i.message for i in report.issues)
    assert report.superseded == ()


def test_p0_3_cross_case_gelesen_cycle_is_rejected(tmp_path):
    root, revision = committed_workspace(tmp_path)
    a_att = make_attempt(root / "vorgaenge" / "alpha", "start", 1, input_bytes="a", output_bytes="from-a")
    b_att = make_attempt(root / "vorgaenge" / "beta", "start", 1, input_bytes="b", output_bytes="from-b")
    a_out = a_att / "output" / "ergebnis.md"
    b_out = b_att / "output" / "ergebnis.md"

    a_entry = entry_completed("start", 1, a_att, route="weiter")
    b_entry = entry_completed("start", 1, b_att, route="weiter")
    a_entry["gelesen"] = [
        {"eingabe": "input/auftrag.md", "pfad": b_out.relative_to(root).as_posix(), "sha256": file_sha256(b_out)}
    ]
    b_entry["gelesen"] = [
        {"eingabe": "input/auftrag.md", "pfad": a_out.relative_to(root).as_posix(), "sha256": file_sha256(a_out)}
    ]
    write_vorgang(root, "alpha", revision, [a_entry])
    write_vorgang(root, "beta", revision, [b_entry])

    report = validate(root)
    assert not report.valid
    assert any("Cyclic cross-case evidence dependency" in i.message for i in report.issues)


def test_p0_4_producer_digest_failure_propagates_to_consumer_view(tmp_path):
    root, revision = committed_workspace(tmp_path)
    prod_att = make_attempt(root / "vorgaenge" / "producer", "start", 1, input_bytes="in", output_bytes="out")
    prod_out = prod_att / "output" / "ergebnis.md"
    prod_entry = entry_completed("start", 1, prod_att, route="weiter")
    prod_entry["geschrieben"][0]["sha256"] = "sha256:" + "1" * 64
    write_vorgang(root, "producer", revision, [prod_entry])

    cons_att = make_attempt(root / "vorgaenge" / "consumer", "start", 1, input_bytes="in")
    cons_entry = entry_active("start", 1, cons_att)
    cons_entry["gelesen"] = [
        {"eingabe": "input/auftrag.md", "pfad": prod_out.relative_to(root).as_posix(), "sha256": file_sha256(prod_out)}
    ]
    write_vorgang(root, "consumer", revision, [cons_entry])

    pages = site_model(root, vorgaenge=["consumer"])
    consumer_page = pages["v-consumer.html"]
    assert consumer_page["issues"]
    assert any(i["code"] == "binding.reference_digest" for i in consumer_page["issues"])


def test_p0_5_newer_release_blocker_surfaces_in_case_and_workspace_views(tmp_path):
    root, revision = committed_workspace(tmp_path)
    att = make_attempt(root / "vorgaenge" / "newer", "start", 1, input_bytes="x")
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
        [{"arbeitsschritt_ref": [], "nummer": 1, "status": []}],
    )
    assert v_dir.is_dir()
    code = main(["validate", str(root), "--json"])
    out = capsys.readouterr().out
    assert code == 1
    payload = json.loads(out)
    assert payload["valid"] is False
    assert payload["issues"]


def _github_heading_slugs(text: str) -> set[str]:
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if re.match(r"^\s*(`{3,}|~{3,})", line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for html_id in re.findall(r"<a\s+id=[\"']([^\"']+)[\"']\s*>\s*</a>", line):
            slugs.add(html_id.lower())
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*$", line)
        if not match:
            continue
        raw = re.sub(r"`([^`]*)`", r"\1", match.group(1)).strip().lower()
        slug = re.sub(r"[^\w\s-]", "", raw)
        slug = re.sub(r"\s+", "-", slug)
        if slug in counts:
            counts[slug] += 1
            slugs.add(f"{slug}-{counts[slug]}")
        else:
            counts[slug] = 0
            slugs.add(slug)
    return slugs


def test_step_2b_protocol_markdown_anchor_links_resolve():
    """Mechanical lint: every local #anchor link across root and 02_protocol/ resolves."""
    sources = [ROOT / "AGENTS.md", ROOT / "CONTEXT.md"] + sorted(
        (ROOT / "02_protocol").rglob("*.md")
    )
    slug_cache: dict[Path, set[str]] = {}
    broken: list[str] = []
    link_re = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
    for src in sources:
        text = src.read_text(encoding="utf-8")
        in_fence = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if re.match(r"^\s*(`{3,}|~{3,})", line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for target in link_re.findall(line):
                if target.startswith(("http://", "https://", "mailto:")) or "#" not in target:
                    continue
                rel_file, anchor = target.split("#", 1)
                if not anchor or "<" in target or ">" in target:
                    continue
                dest = (src.parent / rel_file).resolve() if rel_file else src.resolve()
                if not dest.is_file():
                    broken.append(f"{src.relative_to(ROOT)}:{lineno} -> missing file {target}")
                    continue
                if dest not in slug_cache:
                    slug_cache[dest] = _github_heading_slugs(dest.read_text(encoding="utf-8"))
                if anchor.lower() not in slug_cache[dest]:
                    broken.append(f"{src.relative_to(ROOT)}:{lineno} -> missing anchor #{anchor} in {dest.relative_to(ROOT)}")
    assert broken == [], "Broken protocol anchor links:\n" + "\n".join(broken)


def test_p1_cli_init_prints_require_judged(tmp_path, capsys):
    target = tmp_path / "fresh-ws"
    assert main(["init", str(target)]) == 0
    out = capsys.readouterr().out
    assert "--require-judged" in out


def test_p1_conflicting_vorgaenger_fork_is_symmetric_and_never_supersedes(tmp_path):
    root, revision = committed_workspace(tmp_path)
    base_att = make_attempt(root / "vorgaenge" / "base", "start", 1, input_bytes="base")
    write_vorgang(root, "base", revision, [entry_active("start", 1, base_att)])

    for slug in ("beta", "gamma"):
        att = make_attempt(root / "vorgaenge" / slug, "start", 1, input_bytes=slug)
        v_dir = write_vorgang(root, slug, revision, [entry_active("start", 1, att)])
        meta = read_context(v_dir / "CONTEXT.md")
        meta["vorgaenger"] = "vorgaenge/base/CONTEXT.md"
        replace_context(v_dir / "CONTEXT.md", meta)

    report = validate(root)
    assert not report.valid
    assert report.superseded == ()
    issue_paths = {i.path for i in report.issues if i.code == "execution.attempt"}
    assert "vorgaenge/beta/CONTEXT.md" in issue_paths
    assert "vorgaenge/gamma/CONTEXT.md" in issue_paths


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

    att = make_attempt(root / "vorgaenge" / "case-1", "start", 1, input_bytes="x")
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
        "- Capability-Pfad: `capabilities/demo/CONTEXT.md`\n"
        f"- Capability-Revision: `git-tree:{'a' * 64}`\n"
    )
    cw._check_capability_revisions(body_64)

    # _render_report includes every required field and its finding
    call = cw.CapabilityCall("c1", "capabilities/demo/CONTEXT.md", "a" * 40, "op")
    report = cw._render_report(call, "b" * 40, res)
    assert "Name=vorhanden" in report and "Geburtsdatum=vorhanden" in report


def test_p0_3_duplicate_attempt_does_not_fabricate_cross_case_cycle(tmp_path):
    root, revision = committed_workspace(tmp_path)
    att = make_attempt(root / "vorgaenge" / "alpha", "start", 1, input_bytes="a", output_bytes="out")
    first = entry_completed("start", 1, att, route="weiter")
    dup = entry_active("start", 1, att)
    write_vorgang(root, "alpha", revision, [first, dup])

    report = validate(root)
    assert not report.valid
    assert any(i.code == "execution.attempt_duplicate" for i in report.issues)
    assert not any("Cyclic cross-case evidence dependency" in i.message for i in report.issues)

