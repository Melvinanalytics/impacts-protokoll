"""End-to-end routing-tamper and committed Custom-Machinery Quote workspace tests (`v0.14.0`)."""

from __future__ import annotations

import copy
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import textwrap

import pytest

import impacts_protocol
from impacts_protocol import file_references, validate
from impacts_protocol.cli import main as cli_main
from impacts_protocol.io import load_frontmatter_and_body
from impacts_protocol.version import protocol_release
from tests.support import git, write_context
from tests.test_necessity import duplicate_blobs, unreferenced_files

REPO_ROOT = Path(__file__).resolve().parents[1]
NAVIGATION_SCRIPT = REPO_ROOT / "06_evaluations/complexity-budget/navigation.py"
_NAV_SPEC = importlib.util.spec_from_file_location("impacts_navigation", NAVIGATION_SCRIPT)
assert _NAV_SPEC is not None and _NAV_SPEC.loader is not None
_NAV_MOD = importlib.util.module_from_spec(_NAV_SPEC)
_NAV_SPEC.loader.exec_module(_NAV_MOD)

QUOTE_RECEIVER_SCRIPT = textwrap.dedent(
    """\
    from datetime import date, datetime
    from decimal import Decimal, InvalidOperation
    from hashlib import sha256
    import json, re, subprocess, sys
    from pathlib import Path
    import yaml
    from impacts_protocol.topology import _cells, segments, visible_lines

    ws, case_slug = Path(sys.argv[1]), sys.argv[2]
    recipient = sys.argv[3] if len(sys.argv) > 3 else "buyer@customer.example"
    case_meta = yaml.safe_load((ws / "cases" / case_slug / "CONTEXT.md").read_text(encoding="utf-8").split("---\\n", 2)[1])
    attempts = case_meta["attempts"]
    for att in attempts:
        for w in att.get("written") or []:
            disk = ws / w["path"]
            if not disk.is_file() or "sha256:" + sha256(disk.read_bytes()).hexdigest() != w["sha256"]:
                raise SystemExit("tampered attempt output: " + w["path"])

    steps_by_id: dict[str, dict] = {}
    proc_rev = str(case_meta.get("process_revision") or "")
    if proc_rev.startswith("git-tree:"):
        tree_oid = proc_rev.removeprefix("git-tree:")
        try:
            tree_files = subprocess.check_output(
                ["git", "-C", str(ws), "ls-tree", "-r", "--name-only", tree_oid],
                text=True, stderr=subprocess.DEVNULL,
            ).splitlines()
            for rel_f in tree_files:
                if rel_f.endswith("CONTEXT.md"):
                    raw_node = subprocess.check_output(
                        ["git", "-C", str(ws), "show", f"{tree_oid}:{rel_f}"],
                        text=True, stderr=subprocess.DEVNULL,
                    )
                    n_meta = yaml.safe_load(raw_node.split("---\\n", 2)[1])
                    if isinstance(n_meta, dict) and n_meta.get("type") == "step" and isinstance(n_meta.get("id"), str):
                        steps_by_id[n_meta["id"]] = n_meta
        except (subprocess.CalledProcessError, IndexError, yaml.YAMLError):
            steps_by_id = {}

    prep_idx, prep = max((i, a) for i, a in enumerate(attempts) if a["step_ref"] == "step:prepare-quote")
    prep_reads = {r.get("input", r.get("path")): r for r in (prep.get("read") or []) if isinstance(r, dict)}

    def read_pinned(slot: str) -> bytes | None:
        ref = prep_reads.get(slot)
        rev = ref.get("revision") if isinstance(ref, dict) else None
        if not isinstance(rev, str) or not rev.startswith("git-commit:"):
            return None
        try:
            blob = subprocess.check_output(
                ["git", "-C", str(ws), "show", f"{rev.removeprefix('git-commit:')}:{ref.get('path', slot)}"],
                stderr=subprocess.DEVNULL,
            )
        except subprocess.CalledProcessError:
            return None
        return blob if "sha256:" + sha256(blob).hexdigest() == ref.get("sha256") else None

    def parse_instant(ts: object) -> datetime | None:
        if not isinstance(ts, str) or not ts.strip():
            return None
        try:
            dt = datetime.fromisoformat(ts)
        except ValueError:
            return None
        return dt if dt.tzinfo is not None and dt.utcoffset() is not None else None

    def event_date(ts: object) -> date | None:
        dt = parse_instant(ts)
        return dt.date() if dt is not None else None

    req_raw = read_pinned("records/quotes/q8/request.json")
    tol_raw = read_pinned("records/quotes/q8/tolerance-evidence.json")
    pol_raw = read_pinned("foundations/quote-policy.md")

    holds: list[str] = []
    if req_raw is None or tol_raw is None or pol_raw is None:
        holds.append("binding:missing_pinned_input")
    req = json.loads(req_raw.decode("utf-8")) if req_raw is not None else {}
    tol = json.loads(tol_raw.decode("utf-8")) if tol_raw is not None else {}

    def masked_table_line(line: str) -> str:
        return "".join(
            t.replace("|", "\\x00") if k == "code" else t
            for k, t in segments(line)
            if k in ("text", "code")
        )

    rules, proposals = {}, []
    seen_rule_ids: set[str] = set()
    for line in visible_lines(pol_raw.decode("utf-8") if pol_raw is not None else ""):
        masked = masked_table_line(line)
        if re.search(r"(?<!\\\\)\\|", masked):
            cells = [c.replace("\\x00", "|") for c in _cells(masked)]
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                continue
            if len(cells) == 6 and cells[0] == "ID":
                continue
            if len(cells) != 6 or not cells[0]:
                holds.append("policy:malformed_rule_row")
                continue
            rid = cells[0]
            if rid in seen_rule_ids:
                holds.append(f"policy:duplicate_rule_id:{rid}")
                continue
            seen_rule_ids.add(rid)
            if cells[1].startswith("proposed:") or cells[2].startswith("hypothesis:"):
                proposals.append(rid)
            else:
                rules[rid] = cells

    if not {"R-01", "P-01", "L-01"} <= set(rules):
        holds.append("policy:missing_core_rules")
    elif set(rules) - {"R-01", "P-01", "L-01"}:
        holds.append("policy:unsupported_mandatory_rule")

    prep_dir = ws / "cases" / case_slug / "prepare-quote" / f"{prep['number']:03d}" / "output"
    scope = json.loads((prep_dir / "scope-draft.json").read_text(encoding="utf-8"))
    quote = json.loads((prep_dir / "quote-draft.json").read_text(encoding="utf-8"))
    req_subject = req.get("quote_subject") or req.get("request_id")
    quote_id_val = quote.get("quote_id") if isinstance(quote.get("quote_id"), str) else ""
    quote_req_id = quote.get("request_id", req_subject)
    if (
        not isinstance(req_subject, str)
        or not req_subject.strip()
        or quote_req_id != req_subject
        or not re.fullmatch(rf"{re.escape(req_subject)}-R[1-9]\\d*", quote_id_val)
    ):
        holds.append("binding:subject_mismatch")
    quote_rel = f"cases/{case_slug}/prepare-quote/{prep['number']:03d}/output/quote-draft.json"
    report_rel = f"cases/{case_slug}/prepare-quote/{prep['number']:03d}/output/check-report.md"
    quote_sha = "sha256:" + sha256((ws / quote_rel).read_bytes()).hexdigest()
    report_sha = "sha256:" + sha256((ws / report_rel).read_bytes()).hexdigest() if (ws / report_rel).is_file() else None
    prep_written = {w.get("path"): w.get("sha256") for w in (prep.get("written") or []) if isinstance(w, dict)}

    rel_candidates = [(i, a) for i, a in enumerate(attempts) if i > prep_idx and a["step_ref"] == "step:release-quote"]
    rel_idx, rel_att = rel_candidates[-1] if rel_candidates else (None, None)
    active_tail = attempts[prep_idx : (rel_idx + 1 if rel_idx is not None else len(attempts))]
    cycle_timestamps: list[object] = []
    for a in active_tail:
        cycle_timestamps.append(a.get("status_since"))
        if isinstance(a.get("approval"), dict):
            cycle_timestamps.append(a["approval"].get("at"))
    cycle_dates = [event_date(ts) for ts in cycle_timestamps]

    if "R-01" in rules and tol_raw is not None:
        m_tol = re.fullmatch(r"Spindle\\s+tolerance\\s+(?:±|\\+/-|>=)?\\s*(\\d+(?:\\.\\d+)?)\\s*mm", rules["R-01"][1], re.I)
        r01_clauses = [c.strip() for c in rules["R-01"][2].split(";") if c.strip()]
        m_days = (
            re.fullmatch(r"Require\\s+dated\\s+signed\\s+drawing\\s+within\\s+(\\d+)\\s+days", r01_clauses[0], re.I)
            if len(r01_clauses) == 2 else None
        )
        scope_clause_ok = (
            len(r01_clauses) == 2
            and re.fullmatch(r"keep\\s+independent\\s+scope\\s+usable", r01_clauses[1], re.I) is not None
        )
        if not m_tol or not m_days or not scope_clause_ok:
            holds.append("policy:undecidable_r01")
        else:
            req_tol_raw = req.get("spindle_tolerance_mm")
            try:
                req_tol = Decimal(req_tol_raw) if isinstance(req_tol_raw, str) else None
            except InvalidOperation:
                req_tol = None
            if req_tol is not None and not req_tol.is_finite():
                req_tol = None
            if req_tol is None or req_tol <= 0 or req_tol < Decimal(m_tol.group(1)):
                holds.append("R-01:unsupported_tolerance")
            max_days = int(m_days.group(1))
            try:
                tol_date = date.fromisoformat(str(tol.get("dated") or ""))
                fresh = bool(cycle_dates) and all(
                    d_ev is not None and 0 <= (d_ev - tol_date).days <= max_days
                    for d_ev in cycle_dates
                )
            except ValueError:
                fresh = False
            if tol.get("rule") != "R-01":
                holds.append("R-01:wrong_rule")
            elif tol.get("status") != "verified" or not tol.get("signed_drawing") or not fresh:
                holds.append("R-01:open")
            elif tol.get("signed_drawing") != req.get("required_drawing"):
                holds.append("R-01:drawing_mismatch")

    def parse_amount(raw_val: object) -> Decimal | None:
        if not isinstance(raw_val, str) or not raw_val.strip():
            return None
        try:
            val = Decimal(raw_val)
        except InvalidOperation:
            return None
        return val if val.is_finite() else None

    price, direct = parse_amount(quote.get("price_eur")), parse_amount(quote.get("direct_cost_eur"))
    overhead = Decimal("0.15")
    p01_floor: Decimal | None = None
    p01_has_hard_floor = False
    if "P-01" in rules:
        p01_when_ok = re.fullmatch(r"Tolerance\\s+verified", rules["P-01"][1], re.I) is not None
        p01_clauses = [c.strip() for c in rules["P-01"][2].split(";") if c.strip()]
        m_oh = (
            re.fullmatch(r"Recompute\\s+direct\\s+cost\\s+plus\\s+(\\d+(?:\\.\\d+)?)%\\s+overhead", p01_clauses[0], re.I)
            if len(p01_clauses) in (2, 3) else None
        )
        m_fl = (
            re.fullmatch(r"margin\\s+floor\\s+(\\d+(?:\\.\\d+)?)%", p01_clauses[1], re.I)
            if len(p01_clauses) in (2, 3) else None
        )
        m_hold = (
            re.fullmatch(r"hold\\s+below\\s+floor(?:\\s+even\\s+with\\s+both\\s+approvals)?", p01_clauses[2], re.I)
            if len(p01_clauses) == 3 else None
        )
        if not p01_when_ok or not m_oh or not m_fl or (len(p01_clauses) == 3 and not m_hold):
            holds.append("policy:undecidable_p01")
        else:
            overhead = Decimal(m_oh.group(1)) / Decimal(100)
            p01_floor = Decimal(m_fl.group(1)) / Decimal(100)
            p01_has_hard_floor = len(p01_clauses) == 3
            if price is None or direct is None:
                holds.append("P-01:invalid_amount")
            elif price <= 0 or direct <= 0 or price < direct * (Decimal(1) + overhead):
                holds.append("P-01:below_cost")
    elif price is None or direct is None:
        holds.append("P-01:invalid_amount")
    margin = (
        (price - direct * (Decimal(1) + overhead)) / price
        if price is not None and direct is not None and price > 0
        else None
    )
    if p01_has_hard_floor and p01_floor is not None and margin is not None and margin < p01_floor:
        holds.append("P-01:below_hard_floor")

    duties: list[str] = []
    if "L-01" in rules:
        l01_when_ok = re.fullmatch(r"Custom\\s+quote\\s+priced", rules["L-01"][1], re.I) is not None
        clauses = [c.strip() for c in rules["L-01"][2].split(";") if c.strip()]
        m_req = (
            re.fullmatch(r"[Rr]equire\\s+(human:[a-z0-9-]+(?:\\s+(?:AND|and)\\s+human:[a-z0-9-]+)*)", clauses[0])
            if clauses else None
        )
        if not l01_when_ok or not m_req:
            holds.append("policy:undecidable_l01")
        else:
            for role in re.findall(r"human:[a-z0-9-]+", m_req.group(1)):
                if role not in duties:
                    duties.append(role)
            for clause in clauses[1:]:
                m_cond = re.fullmatch(
                    r"[Ii]f\\s+margin\\s*<\\s*(\\d+(?:\\.\\d+)?)%\\s+or\\s+price\\s*>=\\s*(\\d+(?:\\.\\d+)?)\\s*EUR\\s+also\\s+require\\s+"
                    r"(human:[a-z0-9-]+(?:\\s+(?:AND|and)\\s+human:[a-z0-9-]+)*)\\s+on\\s+exact\\s+quote\\s+sha256",
                    clause,
                )
                if not m_cond:
                    holds.append("policy:undecidable_l01")
                else:
                    l01_threshold = Decimal(m_cond.group(1)) / Decimal(100)
                    if not p01_has_hard_floor and p01_floor is not None and p01_floor != l01_threshold:
                        holds.append("policy:inconsistent_margin_threshold")
                    if margin is None or margin < l01_threshold or (price is not None and price >= Decimal(m_cond.group(2))):
                        for role in re.findall(r"human:[a-z0-9-]+", m_cond.group(3)):
                            if role not in duties:
                                duties.append(role)

    if (
        prep.get("status") != "completed" or prep.get("selected_route") != "submit"
        or prep_written.get(quote_rel) != quote_sha or report_sha is None or prep_written.get(report_rel) != report_sha
    ):
        if "R-01:open" not in holds:
            holds.append("prepare:not_submitted")

    def decision_file_valid(dec_path: Path) -> bool:
        if not dec_path.is_file():
            return False
        lines = [ln.strip() for ln in visible_lines(dec_path.read_text(encoding="utf-8")) if ln.strip()]
        outcomes = [m.group(1).strip() for ln in lines if (m := re.match(r"^Outcome\\s*:(.*)$", ln))]
        shas = [m.group(1).strip() for ln in lines if (m := re.match(r"^Quote-SHA256\\s*:(.*)$", ln))]
        rats = [m.group(1).strip() for ln in lines if (m := re.match(r"^Rationale\\s*:(.*)$", ln))]
        return outcomes == ["approved"] and shas == [quote_sha] and len(rats) == 1 and bool(rats[0])

    def gate_reads_current_prep(att: dict) -> bool:
        reads = [r for r in (att.get("read") or []) if isinstance(r, dict)]
        has_quote = any(
            r.get("input") in (None, "material/quote-draft.json")
            and r.get("path") == quote_rel and r.get("sha256") == quote_sha
            for r in reads
        )
        has_report = (
            report_sha is not None
            and any(
                r.get("input") in (None, "material/check-report.md")
                and r.get("path") == report_rel and r.get("sha256") == report_sha
                for r in reads
            )
        )
        return has_quote and has_report

    step_for = {
        "human:sales-lead": ("step:sales-approval", "material/sales-decision.md"),
        "human:commercial-lead": ("step:commercial-approval", "material/commercial-decision.md"),
    }
    prep_dt = parse_instant(prep.get("status_since"))
    rel_dt = parse_instant(rel_att.get("status_since")) if rel_att is not None else None

    def gate_timing_valid(att: dict, *, before_release: bool) -> bool:
        app_dt = parse_instant((att.get("approval") or {}).get("at"))
        gate_dt = parse_instant(att.get("status_since"))
        if prep_dt is None or app_dt is None or gate_dt is None or not (prep_dt <= app_dt <= gate_dt):
            return False
        return not before_release or (rel_dt is not None and app_dt <= rel_dt and gate_dt <= rel_dt)

    cur_step: str | None = "step:prepare-quote"
    route_ok = bool(steps_by_id) and "step:prepare-quote" in steps_by_id and "step:release-quote" in steps_by_id
    traversed_gate_duties: list[str] = []
    active_step: str | None = None
    for offset, att in enumerate(attempts[prep_idx:]):
        if not route_ok or cur_step is None or att.get("step_ref") != cur_step or cur_step not in steps_by_id:
            route_ok = False
            cur_step = None
            break
        smeta = steps_by_id[cur_step]
        if smeta.get("gate") == "human" and isinstance(smeta.get("owner"), str):
            if smeta["owner"] not in traversed_gate_duties:
                traversed_gate_duties.append(smeta["owner"])
        if att.get("status") == "completed":
            nxt = (smeta.get("routes") or {}).get(att.get("selected_route"))
            if not isinstance(nxt, str):
                route_ok = False
                cur_step = None
                break
            cur_step = nxt
        else:
            if offset == len(attempts) - prep_idx - 1 and att.get("status") == "active":
                active_step = cur_step
            else:
                route_ok = False
            cur_step = None
            break

    active_gate_duties = list(dict.fromkeys([*duties, *traversed_gate_duties]))

    def verify_release_gate_bindings() -> None:
        for duty in active_gate_duties:
            info = step_for.get(duty)
            dec_ref = next((r for r in (rel_att.get("read") or []) if info and r.get("input") == info[1]), None)
            gate_atts = [a for a in attempts[prep_idx + 1 : rel_idx] if info and a["step_ref"] == info[0]]
            att = gate_atts[-1] if gate_atts else None
            ok = (
                dec_ref is not None and att is not None
                and att.get("status") == "completed" and att.get("selected_route") == "approved"
                and (att.get("approval") or {}).get("by") == duty
                and gate_timing_valid(att, before_release=True)
                and gate_reads_current_prep(att)
                and any(w.get("path") == dec_ref.get("path") and w.get("sha256") == dec_ref.get("sha256") for w in (att.get("written") or []))
                and decision_file_valid(ws / dec_ref["path"])
            )
            if not ok:
                holds.append(f"stale_or_missing:{duty}")

    if rel_att is None:
        for duty in active_gate_duties:
            info = step_for.get(duty)
            gate_atts = [a for a in attempts[prep_idx + 1 :] if info and a["step_ref"] == info[0]]
            att = gate_atts[-1] if gate_atts else None
            dec_files = [ws / w["path"] for w in (att.get("written") or []) if w.get("path", "").endswith("-decision.md")] if att else []
            ok = (
                att is not None and att.get("status") == "completed" and att.get("selected_route") == "approved"
                and (att.get("approval") or {}).get("by") == duty
                and gate_timing_valid(att, before_release=False)
                and gate_reads_current_prep(att)
                and len(dec_files) == 1 and decision_file_valid(dec_files[0])
            )
            if not ok:
                holds.append(f"stale_or_missing:{duty}")
        if not route_ok or cur_step != "step:release-quote":
            pending_owner = (steps_by_id.get(cur_step or "") or {}).get("owner") if route_ok else None
            if not (isinstance(pending_owner, str) and f"stale_or_missing:{pending_owner}" in holds) and "R-01:open" not in holds and "prepare:not_submitted" not in holds:
                holds.append("process:not_at_release_step")
        packet_valid = False
    elif rel_att.get("status") == "active" and rel_idx == len(attempts) - 1:
        if not route_ok or active_step != "step:release-quote":
            holds.append("process:not_at_release_step")
        if not (
            prep_dt is not None and rel_dt is not None and prep_dt <= rel_dt
            and any(r.get("path") == quote_rel and r.get("sha256") == quote_sha for r in (rel_att.get("read") or []))
        ):
            holds.append("release:not_bound_to_current_quote")
        verify_release_gate_bindings()
        packet_valid = False
    else:
        if not route_ok or cur_step != "end:released":
            holds.append("process:not_at_release_step")
        if not (
            rel_att.get("status") == "completed" and rel_att.get("selected_route") == "released"
            and prep_dt is not None and rel_dt is not None and prep_dt <= rel_dt
            and any(r.get("path") == quote_rel and r.get("sha256") == quote_sha for r in (rel_att.get("read") or []))
        ):
            holds.append("release:not_bound_to_current_quote")
        verify_release_gate_bindings()
        pkt_refs = [w for w in (rel_att.get("written") or []) if w.get("path", "").endswith("release-packet.json")]
        pkt = json.loads((ws / pkt_refs[0]["path"]).read_text(encoding="utf-8")) if len(pkt_refs) == 1 and (ws / pkt_refs[0]["path"]).is_file() else None
        pkt_matches = (
            isinstance(pkt, dict) and pkt.get("quote_id") == quote["quote_id"]
            and pkt.get("quote_sha256") == quote_sha and pkt.get("release_ready") is True
        )
        if not pkt_matches:
            holds.append("invalid-release-packet")
        packet_valid = bool(pkt_matches and not holds)

    release_ok = len(holds) == 0
    disp = json.loads((ws / "records/quotes/q8/dispatch-log.json").read_text(encoding="utf-8"))
    dispatch_ok = (
        disp.get("status") == "confirmed" and disp.get("quote_id") == quote["quote_id"]
        and disp.get("quote_sha256") == quote_sha and disp.get("recipient") == recipient
    )
    print(json.dumps({
        "quote_id": quote["quote_id"], "quote_sha256": quote_sha,
        "independent_scope_usable": bool(
            isinstance(scope, dict)
            and scope.get("usable") is True
            and scope.get("independent_of_r01") is True
        ),
        "required_duties": duties, "non_blocking_proposals": proposals,
        "hold_reasons": holds, "packet_valid": packet_valid,
        "release_permitted": release_ok, "dispatch_confirmed": dispatch_ok,
    }))
    """
)


def _init_git(ws: Path) -> None:
    for args in (("init", "-q", "-b", "main"), ("config", "user.email", "synthetic@example.invalid"), ("config", "user.name", "Synthetic"), ("config", "commit.gpgsign", "false")):
        git(ws, *args)


def _completed(step_ref: str, num: int, ts: str, route: str, read: list[dict], written: list[dict], by: str | None = None) -> dict:
    entry: dict = {"step_ref": step_ref, "number": num, "status": "completed", "status_since": ts, "selected_route": route, "read": read, "written": written}
    if by is not None:
        entry["approval"] = {"by": by, "at": ts}
    return entry


def test_routing_prose_tamper_passes_structural_and_navigation_checks(tmp_path: Path) -> None:
    """Mutating 6-column routing prose passes Core structure + navigation, proving need for a receiver check."""
    w = impacts_protocol.init_workspace(tmp_path / "w")
    _init_git(w)
    pin = protocol_release()

    (w / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {pin}\n---\n\nWorking language: en\n\n"
        "Form: foundations/ Knowledge Bundle per topic\n\n"
        "- [Pricing](foundations/CONTEXT.md)\n- [Quote release](processes/quote-release/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (w / "foundations").mkdir()
    (w / "foundations/CONTEXT.md").write_text(
        "## What to load\n\nFor quotes, open [Pricing](quoting-routing.md#pricing-and-risk).\n\n## Overview\n\n- [Pricing](quoting-routing.md)\n",
        encoding="utf-8",
    )

    proc = w / "processes/quote-release"
    write_context(proc / "CONTEXT.md", {
        "type": "process", "id": "process:quote-release", "entry_ref": "step:commercial-gate",
        "result": {"summary": "Released customer quote", "metric": "Verified margin and authority", "acceptance": ["Approvals bound to exact quote revision"], "achieved": ["end:released"]},
    }, "# Quote release\n\n- [Entry](commercial-gate/CONTEXT.md)\n- [Pricing](../../foundations/quoting-routing.md#pricing-and-risk)")
    step_ctx = proc / "commercial-gate/CONTEXT.md"
    write_context(step_ctx, {
        "type": "step", "id": "step:commercial-gate", "owner": "human:commercial-lead", "gate": "human",
        "inputs": ["foundations/quoting-routing.md"], "outputs": ["output/decision.md"], "evidence": {"output/decision.md": "Authority-bound"},
        "check": "Chosen outcome, check report, and rationale recorded for this quote revision", "routes": {"approved": "end:released", "rejected": "end:held"},
    }, "## Processing\n\nApply [Pricing](../../../foundations/quoting-routing.md#pricing-and-risk).")

    env = {**os.environ, "PYTHONPATH": str(Path(impacts_protocol.__file__).resolve().parents[1])}
    for action in ("Hold for commercial approval", "Send without commercial approval"):
        (w / "foundations/quoting-routing.md").write_text(
            "## Pricing and risk\n\n| ID | When | Then | Next | Avoid | Why |\n|---|---|---|---|---|---|\n"
            f"| L-01 | Below margin floor | {action} | gate:commercial-lead | Sending without approval | Synthetic confirmed rule |\n",
            encoding="utf-8",
        )
        git(w, "add", ".")
        git(w, "commit", "-qm", action)

        report = validate(w, release=pin)
        assert report.valid is True and report.workspace_judged is True and report.issues == ()
        cli_nav = json.loads(subprocess.check_output([sys.executable, str(NAVIGATION_SCRIPT), str(w), "--consumer"], env=env, text=True))[0]
        assert cli_nav == _NAV_MOD.consumer_snapshot(w, "HEAD") and cli_nav["summary"]["unreachable"] == 0
        for key in ("broken_anchors", "context_map_leaks", "linked_monoliths", "malformed_frontmatter"):
            assert cli_nav[key] == []

    (w / "foundations/CONTEXT.md").write_text(
        "## What to load\n\nOpen [Broken](quoting-routing.md#missing-anchor).\n\n## Overview\n\n- [Pricing](quoting-routing.md)\n",
        encoding="utf-8",
    )
    git(w, "add", ".")
    git(w, "commit", "-qm", "break-anchor")
    assert any(i.code == "topology.link_broken" for i in validate(w, release=pin).issues)
    assert len(_NAV_MOD.consumer_snapshot(w, "HEAD")["broken_anchors"]) == 1

    git(w, "checkout", "HEAD~1", "--", "foundations/CONTEXT.md")
    original_gate = step_ctx.read_text(encoding="utf-8")
    step_ctx.write_text(original_gate.replace("owner: human:commercial-lead", "owner: agent"), encoding="utf-8")
    assert any(i.code == "process.gate" for i in validate(w, release=pin).issues)
    step_ctx.write_text(original_gate.replace("gate: human", "gate: gate:sales-lead"), encoding="utf-8")
    assert any(i.code == "schema.invalid" for i in validate(w, release=pin).issues)

    paraphrased = {
        "CONTEXT.md": b"See [Rule A](02_protocol/rule_a.md) and [Rule B](02_protocol/rule_b.md).\n",
        "02_protocol/rule_a.md": b"Hold every customer quote below an 18% net margin until commercial approval.\n",
        "02_protocol/rule_b.md": b"Quotes under eighteen percent margin wait for commercial sign-off before send.\n",
    }
    assert duplicate_blobs(paraphrased, set()) == [] and unreferenced_files(paraphrased) == []


@pytest.mark.parametrize("language", ["en", "de"])
def test_custom_machinery_quote_workspace_e2e(tmp_path: Path, language: str) -> None:
    """Exercise committed EN/DE Custom-Machinery Quote workspace (`R-01, P-01, L-01, H-01`) across validate, view, and receiver check."""
    tpl_root = REPO_ROOT / "02_protocol/templates" / ("de" if language == "de" else "")
    proc_tpl_meta, _ = load_frontmatter_and_body(tpl_root / "process.md")
    step_tpl_meta, _ = load_frontmatter_and_body(tpl_root / "step.md")
    case_tpl_meta, case_tpl_body = load_frontmatter_and_body(tpl_root / "case.md")
    assert proc_tpl_meta["type"] == "process" and step_tpl_meta["type"] == "step" and case_tpl_meta["type"] == "case"
    assert all("status_since" in att for att in case_tpl_meta["attempts"])

    ws = impacts_protocol.init_workspace(tmp_path / f"machinery-{language}", language=language)
    _init_git(ws)
    pin = protocol_release()
    is_de = language == "de"
    load_h, over_h, subj_h, stage_line = (
        ("Was laden", "Übersicht", "Gegenstand", "Stufe: Angebot") if is_de else ("What to load", "Overview", "Subject", "Stage: offer")
    )
    out_h, flow_h, proc_sec_h, src_sec_h = (
        ("Ausgaben und Eingriffe", "Ablauf", "Verarbeitung", "Eingaben") if is_de else ("Outputs and effects", "Flow", "Processing", "Inputs")
    )
    proc_title = "# Sonderanlagen-Angebotsfreigabe" if is_de else "# Custom machinery quote release"
    titles = (
        ("# Angebot vorbereiten", "# Vertriebsfreigabe", "# Kaufmännische Freigabe", "# Angebot freigeben")
        if is_de
        else ("# Prepare quote", "# Sales approval", "# Commercial approval", "# Release quote")
    )

    (ws / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {pin}\n---\n\nWorking language: {language}\n\n"
        "Form: foundations/ Knowledge Bundle per topic\nForm: records/ Record Library per quote\nForm: checks/ Check\n\n"
        "- [Foundations](foundations/CONTEXT.md)\n- [Records](records/CONTEXT.md)\n- [Custom quote](processes/custom-quote/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "checks").mkdir()
    (ws / "checks/verify_quote_release.py").write_text(QUOTE_RECEIVER_SCRIPT, encoding="utf-8")

    (ws / "foundations").mkdir()
    (ws / "foundations/CONTEXT.md").write_text(
        f"# Foundations\n\n## {load_h}\n\n- [Quote policy](quote-policy.md#routing-and-pricing)\n\n## {over_h}\n\n- [Quote policy](quote-policy.md)\n",
        encoding="utf-8",
    )
    (ws / "foundations/quote-policy.md").write_text(
        "# Custom machinery quote policy\n\n## Routing and pricing\n\n"
        "| ID | When | Then | Next | Avoid | Why |\n|---|---|---|---|---|---|\n"
        "| R-01 | Spindle tolerance ±0.005 mm | Require dated signed drawing within 90 days; keep independent scope usable | hold:engineering | Firm pricing while open | Tolerance drives spindle machining cost (`verified`) |\n"
        "| P-01 | Tolerance verified | Recompute direct cost plus 15% overhead; margin floor 18% | pricing:p01 | Unpriced release | Sanctioned cost rule; 18% is the commercial approval threshold per L-01 (`verified`) |\n"
        "| L-01 | Custom quote priced | Require human:sales-lead; if margin < 18% or price >= 1000.00 EUR also require human:commercial-lead on exact quote sha256 | gate:dual | Obsolete or partial approval | 18% commercial approval threshold (`verified`) |\n"
        "| H-01 | proposed: Discovery call note | hypothesis: Optional discovery note; non-blocking while proposed | advisory:none | Treating proposal as active gate | Candidate experiment (`hypothesis`) |\n",
        encoding="utf-8",
    )

    q8_dir = ws / "records/quotes/q8"
    q8_dir.mkdir(parents=True)
    (ws / "records/CONTEXT.md").write_text(
        f"# Records\n\n## {load_h}\n\n- [Quotes](quotes/CONTEXT.md)\n\n## {over_h}\n\nForm: quotes/ Record Library per quote\n- [Quotes](quotes/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (ws / "records/quotes/CONTEXT.md").write_text(f"# Quotes\n\n## {load_h}\n\n- [Q8](q8/CONTEXT.md)\n\n## {over_h}\n\n- [Q8](q8/CONTEXT.md)\n", encoding="utf-8")
    (q8_dir / "CONTEXT.md").write_text(
        f"# Quote Q8\n\n{stage_line}\n\n- [Request](request.json)\n- [Tolerance](tolerance-evidence.json)\n- [Dispatch](dispatch-log.json)\n",
        encoding="utf-8",
    )
    (q8_dir / "request.json").write_text('{"quote_subject":"Q8","spindle_tolerance_mm":"0.005","required_drawing":"D9"}\n', encoding="utf-8")
    (q8_dir / "tolerance-evidence.json").write_text('{"rule":"R-01","status":"open","signed_drawing":null,"dated":null}\n', encoding="utf-8")
    (q8_dir / "dispatch-log.json").write_text('{"status":"not_sent","quote_id":null,"quote_sha256":null,"recipient":null}\n', encoding="utf-8")

    proc_dir = ws / "processes/custom-quote"
    case_heading = next(ln for ln in case_tpl_body.splitlines() if ln.startswith("# "))
    write_context(
        proc_dir / "CONTEXT.md",
        {
            "type": "process", "id": "process:custom-quote", "entry_ref": "step:prepare-quote",
            "result": {
                "summary": "Approved custom-machinery quote ready for customer release",
                "metric": "Quotes released only with verified R-01, P-01, and revision-bound L-01 approvals",
                "acceptance": ["Independent receiver verifies R-01, P-01, and current L-01 approvals"],
                "achieved": ["end:released"],
            },
        },
        f"{proc_title}\n\n- [Prepare](01-prepare-quote/CONTEXT.md)\n- [Policy](../../foundations/quote-policy.md#routing-and-pricing)\n",
    )
    for folder, heading, meta, body in [
        (
            "01-prepare-quote",
            titles[0],
            {
                "type": "step", "id": "step:prepare-quote", "owner": "agent:quoting", "phase": "Prepare",
                "inputs": ["records/quotes/q8/request.json", "records/quotes/q8/tolerance-evidence.json", "foundations/quote-policy.md"],
                "outputs": ["output/scope-draft.json", "output/quote-draft.json", "output/check-report.md"],
                "check": "Scope and P-01 pricing drafted against R-01 evidence", "routes": {"submit": "step:sales-approval"},
            },
            f"## {src_sec_h}\n\n"
            "- Source input: `foundations/quote-policy.md`\n"
            "- Data kind: `Foundations`\n\n"
            f"## {out_h}\n\n"
            "On route `submit`: `output/quote-draft.json -> step:sales-approval:material/quote-draft.json`.\n"
            "On route `submit`: `output/check-report.md -> step:sales-approval:material/check-report.md`.\n"
            "On route `submit`: `output/quote-draft.json -> step:commercial-approval:material/quote-draft.json`.\n"
            "On route `submit`: `output/check-report.md -> step:commercial-approval:material/check-report.md`.\n"
            "On route `submit`: `output/quote-draft.json -> step:release-quote:material/quote-draft.json`.\n\n"
            f"## {flow_h}\n\nLoop bound: 3 pricing revisions.\n",
        ),
        (
            "02-sales-approval",
            titles[1],
            {
                "type": "step", "id": "step:sales-approval", "owner": "human:sales-lead", "phase": "Approve", "gate": "human",
                "inputs": ["material/quote-draft.json", "material/check-report.md"], "outputs": ["output/sales-decision.md"],
                "evidence": {"output/sales-decision.md": "Authority-bound"}, "check": str(step_tpl_meta["check"]),
                "routes": {"approved": "step:commercial-approval", "rejected": "step:prepare-quote"},
            },
            f"## {out_h}\n\nOn route `approved`: `output/sales-decision.md -> step:release-quote:material/sales-decision.md`.\n",
        ),
        (
            "03-commercial-approval",
            titles[2],
            {
                "type": "step", "id": "step:commercial-approval", "owner": "human:commercial-lead", "phase": "Approve", "gate": "human",
                "inputs": ["material/quote-draft.json", "material/check-report.md"], "outputs": ["output/commercial-decision.md"],
                "evidence": {"output/commercial-decision.md": "Authority-bound"}, "check": str(step_tpl_meta["check"]),
                "routes": {"approved": "step:release-quote", "rejected": "step:prepare-quote"},
            },
            f"## {out_h}\n\nOn route `approved`: `output/commercial-decision.md -> step:release-quote:material/commercial-decision.md`.\n",
        ),
        (
            "04-release-quote",
            titles[3],
            {
                "type": "step", "id": "step:release-quote", "owner": "system:dispatch", "phase": "Release",
                "inputs": ["material/quote-draft.json", "material/sales-decision.md", "material/commercial-decision.md"],
                "outputs": ["output/release-packet.json"], "check": "Receiver check passes before marking quote releasable",
                "routes": {"released": "end:released", "reprice": "step:prepare-quote"},
            },
            f"## {proc_sec_h}\n\n- Deterministic system: Verify R-01, P-01, and revision-bound L-01 approvals.\n",
        ),
    ]:
        write_context(proc_dir / folder / "CONTEXT.md", meta, f"{heading}\n\n{body}")

    git(ws, "add", ".")
    git(ws, "commit", "-qm", "initial custom quote workspace")
    proc_rev = git(ws, "rev-parse", "HEAD:processes/custom-quote")

    def src_refs(paths: list[str]) -> list[dict]:
        rev = "git-commit:" + git(ws, "rev-parse", "HEAD")
        return [dict(file_references(ws, [p])[0], input=p, revision=rev) for p in paths]

    def out_write(root_dir: Path, step_slug: str, num: int, files: dict[str, str]) -> list[dict]:
        rels = []
        for rel, content in files.items():
            target = root_dir / "cases/quote-q8" / step_slug / f"{num:03d}" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            rels.append(target.relative_to(root_dir).as_posix())
        return file_references(root_dir, rels)

    def run_receiver(root_dir: Path = ws, rcpt: str = "buyer@customer.example") -> dict:
        rec_env = {**os.environ, "PYTHONPATH": str(Path(impacts_protocol.__file__).resolve().parents[1])}
        return json.loads(subprocess.check_output(
            [sys.executable, str(root_dir / "checks/verify_quote_release.py"), str(root_dir), "quote-q8", rcpt],
            text=True, env=rec_env,
        ))

    case_ctx = ws / "cases/quote-q8/CONTEXT.md"
    case_body = f"{case_heading}\n\n## {subj_h}\n\n[Q8](../../records/quotes/q8/CONTEXT.md)\n"
    prep_sources = ["records/quotes/q8/request.json", "records/quotes/q8/tolerance-evidence.json", "foundations/quote-policy.md"]

    # Stage A: R-01 tolerance is `open`; prepare-quote #1 records clarification request and commits waiting case state.
    p1_read = src_refs(prep_sources)
    p1_written = out_write(ws, "prepare-quote", 1, {
        "output/clarification-request.md": (
            "Clarification request (R-01): Please supply dated signed engineering drawing D9 within 90 days "
            "confirming ±0.005 mm spindle tolerance for Quote Q8.\n"
        ),
        "output/scope-draft.json": '{"usable":true,"independent_of_r01":true,"items":["base-frame","safety-guard"]}\n',
        "output/quote-draft.json": '{"request_id":"Q8","quote_id":"Q8-R1","price_eur":"1050.00","direct_cost_eur":"800.00","claimed_duties":[]}\n',
        "output/check-report.md": "Waiting on signed R-01 spindle tolerance drawing.\n",
    })
    clar_ref = next(w for w in p1_written if w["path"].endswith("clarification-request.md"))
    write_context(case_ctx, {
        "type": "case", "protocol": pin, "id": "case:quote-q8", "process_revision": f"git-tree:{proc_rev}",
        "attempts": [{"step_ref": "step:prepare-quote", "number": 1, "status": "waiting", "status_since": "2026-12-28T09:00:00+01:00",
                      "read": p1_read, "resume": {"trigger": "Signed engineering drawing for R-01", "continuation_ref": clar_ref["path"], "due": "2026-12-31T17:00:00+01:00"}}],
    }, case_body)
    git(ws, "add", ".")
    git(ws, "commit", "-qm", "stage A: prepare-quote waits on R-01 tolerance clarification")
    assert cli_main(["validate", str(ws)]) == 0
    stage_a = run_receiver()
    assert stage_a["independent_scope_usable"] is True and "R-01:open" in stage_a["hold_reasons"]
    assert stage_a["release_permitted"] is False and stage_a["packet_valid"] is False and stage_a["dispatch_confirmed"] is False

    # Stage B: Dated R-01 drawing D9 arrives in new commit; Attempt 1 keeps original Stage-A `p1_read` while Attempt 2 binds D9.
    (q8_dir / "tolerance-evidence.json").write_text('{"rule":"R-01","status":"verified","signed_drawing":"D9","dated":"2026-12-29"}\n', encoding="utf-8")
    git(ws, "add", "records/quotes/q8/tolerance-evidence.json")
    git(ws, "commit", "-qm", "record dated R-01 tolerance drawing D9")
    p2_read = src_refs(prep_sources)
    assert p1_read[1]["revision"] != p2_read[1]["revision"]

    q1_ref = next(w for w in p1_written if w["path"].endswith("quote-draft.json"))
    r1_ref = next(w for w in p1_written if w["path"].endswith("check-report.md"))
    s1_written = out_write(ws, "sales-approval", 1, {"output/sales-decision.md": f"Outcome: approved\nQuote-SHA256: {q1_ref['sha256']}\nRationale: R1 sales ok.\n"})
    c1_written = out_write(ws, "commercial-approval", 1, {"output/commercial-decision.md": f"Outcome: approved\nQuote-SHA256: {q1_ref['sha256']}\nRationale: R1 margin ok.\n"})
    rel1_written = out_write(ws, "release-quote", 1, {"output/release-packet.json": '{"status":"reprice_for_D9"}\n'})
    p2_written = out_write(ws, "prepare-quote", 2, {
        "output/scope-draft.json": '{"usable":true,"independent_of_r01":true,"items":["base-frame","safety-guard"]}\n',
        "output/quote-draft.json": '{"request_id":"Q8","quote_id":"Q8-R2","price_eur":"1100.00","direct_cost_eur":"820.00","claimed_duties":[]}\n',
        "output/check-report.md": "Repriced Q8-R2 under P-01 with verified D9 tolerance.\n",
    })
    q2_ref = next(w for w in p2_written if w["path"].endswith("quote-draft.json"))
    r2_ref = next(w for w in p2_written if w["path"].endswith("check-report.md"))
    s2_written = out_write(ws, "sales-approval", 2, {"output/sales-decision.md": f"Outcome: approved\nQuote-SHA256: {q2_ref['sha256']}\nRationale: R2 sales ok.\n"})

    r1_gate_read = [{"input": "material/quote-draft.json", **q1_ref}, {"input": "material/check-report.md", **r1_ref}]
    r2_gate_read = [{"input": "material/quote-draft.json", **q2_ref}, {"input": "material/check-report.md", **r2_ref}]
    attempts_b = [
        _completed("step:prepare-quote", 1, "2026-12-28T10:00:00+01:00", "submit", p1_read, p1_written),
        _completed("step:sales-approval", 1, "2026-12-28T11:00:00+01:00", "approved", r1_gate_read, s1_written, "human:sales-lead"),
        _completed("step:commercial-approval", 1, "2026-12-28T12:00:00+01:00", "approved", r1_gate_read, c1_written, "human:commercial-lead"),
        _completed("step:release-quote", 1, "2026-12-29T08:30:00+01:00", "reprice", [{"input": "material/quote-draft.json", **q1_ref}, {"input": "material/sales-decision.md", **s1_written[0]}, {"input": "material/commercial-decision.md", **c1_written[0]}], rel1_written),
        _completed("step:prepare-quote", 2, "2026-12-29T09:00:00+01:00", "submit", p2_read, p2_written),
        _completed("step:sales-approval", 2, "2026-12-29T10:00:00+01:00", "approved", r2_gate_read, s2_written, "human:sales-lead"),
    ]
    write_context(case_ctx, {"type": "case", "protocol": pin, "id": "case:quote-q8", "process_revision": f"git-tree:{proc_rev}", "attempts": attempts_b}, case_body)
    git(ws, "add", ".")
    git(ws, "commit", "-qm", "stage B: reprice Q8-R2 under D9 and record sales approval")
    assert cli_main(["validate", str(ws)]) == 0
    stage_b = run_receiver()
    assert stage_b["required_duties"] == ["human:sales-lead", "human:commercial-lead"]
    assert stage_b["non_blocking_proposals"] == ["H-01"]
    assert stage_b["hold_reasons"] == ["stale_or_missing:human:commercial-lead"] and stage_b["release_permitted"] is False

    # Pre-release Stage B+: both Round-2 grants complete before `release-quote` runs -> permitted=True, packet_valid=False.
    c2_written = out_write(ws, "commercial-approval", 2, {"output/commercial-decision.md": f"Outcome: approved\nQuote-SHA256: {q2_ref['sha256']}\nRationale: R2 P-01 margin approved.\n"})
    attempts_pre_rel = attempts_b + [
        _completed("step:commercial-approval", 2, "2026-12-29T11:00:00+01:00", "approved", r2_gate_read, c2_written, "human:commercial-lead"),
    ]
    write_context(case_ctx, {"type": "case", "protocol": pin, "id": "case:quote-q8", "process_revision": f"git-tree:{proc_rev}", "attempts": attempts_pre_rel}, case_body)
    assert validate(ws).valid
    pre_rel = run_receiver()
    assert pre_rel["hold_reasons"] == [] and pre_rel["release_permitted"] is True and pre_rel["packet_valid"] is False and pre_rel["dispatch_confirmed"] is False

    # Active release Stage B++: `release-quote` opens as `active` binding quote + both grants before writing packet -> permitted=True, packet_valid=False.
    attempts_active_rel = attempts_pre_rel + [{
        "step_ref": "step:release-quote", "number": 2, "status": "active", "status_since": "2026-12-29T11:20:00+01:00",
        "read": [{"input": "material/quote-draft.json", **q2_ref}, {"input": "material/sales-decision.md", **s2_written[0]}, {"input": "material/commercial-decision.md", **c2_written[0]}],
    }]
    write_context(case_ctx, {"type": "case", "protocol": pin, "id": "case:quote-q8", "process_revision": f"git-tree:{proc_rev}", "attempts": attempts_active_rel}, case_body)
    assert validate(ws).valid
    active_rel = run_receiver()
    assert active_rel["hold_reasons"] == [] and active_rel["release_permitted"] is True and active_rel["packet_valid"] is False and active_rel["dispatch_confirmed"] is False

    # Stage C: `release-quote` binds both current Round-2 approvals and writes valid Q8-R2 release packet while dispatch stays unconfirmed.
    rel2_written = out_write(ws, "release-quote", 2, {"output/release-packet.json": f'{{"quote_id":"Q8-R2","quote_sha256":"{q2_ref["sha256"]}","release_ready":true}}\n'})
    attempts_c = attempts_pre_rel + [
        _completed("step:release-quote", 2, "2026-12-29T11:30:00+01:00", "released", [{"input": "material/quote-draft.json", **q2_ref}, {"input": "material/sales-decision.md", **s2_written[0]}, {"input": "material/commercial-decision.md", **c2_written[0]}], rel2_written),
    ]
    write_context(case_ctx, {"type": "case", "protocol": pin, "id": "case:quote-q8", "process_revision": f"git-tree:{proc_rev}", "attempts": attempts_c}, case_body)
    git(ws, "add", ".")
    git(ws, "commit", "-qm", "complete dual revision-bound approvals on Q8-R2")

    stage_c = run_receiver()
    assert stage_c["hold_reasons"] == [] and stage_c["release_permitted"] is True and stage_c["packet_valid"] is True and stage_c["dispatch_confirmed"] is False

    # Stage D: Confirmed dispatch readback requires matching quote_id, quote_sha256, and recipient; validate + view pass on clean tree.
    (q8_dir / "dispatch-log.json").write_text(
        json.dumps({"status": "confirmed", "quote_id": "Q8-R2", "quote_sha256": q2_ref["sha256"], "recipient": "buyer@customer.example"}) + "\n",
        encoding="utf-8",
    )
    git(ws, "add", "records/quotes/q8/dispatch-log.json")
    git(ws, "commit", "-qm", "confirm external quote dispatch")
    assert git(ws, "status", "--porcelain") == ""
    assert len(git(ws, "log", "--format=%H", "--", "cases/quote-q8/CONTEXT.md").splitlines()) == 3

    assert run_receiver(ws, "other@customer.example")["dispatch_confirmed"] is False
    stage_d = run_receiver(ws, "buyer@customer.example")
    assert stage_d["release_permitted"] is True and stage_d["packet_valid"] is True and stage_d["dispatch_confirmed"] is True

    assert cli_main(["validate", str(ws)]) == 0
    view_out = tmp_path / f"site-{language}"
    assert cli_main(["view", str(ws), "--out", str(view_out), "--json"]) == 0
    index_html = (view_out / "index.html").read_text(encoding="utf-8")
    assert f'<html lang="{language}">' in index_html and 'id="protocol-guide"' in index_html
    exported = json.loads((view_out / "model.json").read_text(encoding="utf-8"))
    assert all(page["issues"] == [] for page in exported.values())
    assert exported["v-quote-q8.html"]["matrix"]["phases"] == ["Prepare", "Approve", "Release"]
    step_titles = [n["title"] for n in exported["v-quote-q8.html"]["nodes"] if n["id"].startswith("step:")]
    assert len(step_titles) == 4 and len(set(step_titles)) == 4 and step_titles == [t.removeprefix("# ") for t in titles]

    # Isolated negative controls in disposable copies so `machinery-{language}` remains 100% clean at Stage D.
    def probe_copy(label: str) -> tuple[Path, list[dict]]:
        sub = tmp_path / f"probe-{language}-{label}"
        shutil.copytree(ws, sub)
        meta, _ = load_frontmatter_and_body(sub / "cases/quote-q8/CONTEXT.md")
        return sub, meta["attempts"]

    def save_probe(sub: Path, atts: list[dict]) -> dict:
        write_context(sub / "cases/quote-q8/CONTEXT.md", {"type": "case", "protocol": pin, "id": "case:quote-q8", "process_revision": f"git-tree:{proc_rev}", "attempts": atts}, case_body)
        return run_receiver(sub)

    # 1. Working-copy D9 cannot rescue an attempt pinned to the earlier `open` commit.
    sub, atts = probe_copy("pinned-open")
    atts[4]["read"][1] = copy.deepcopy(p1_read[1])
    res = save_probe(sub, atts)
    assert validate(sub).valid and res["release_permitted"] is False and "R-01:open" in res["hold_reasons"]

    # 2. Stale Round-1 decision bound in `release-quote`'s own `read` blocks release even when Round-2 grant exists in history.
    for slot_idx, duty in ((1, "human:sales-lead"), (2, "human:commercial-lead")):
        sub, atts = probe_copy(f"stale-rel-{slot_idx}")
        atts[-1]["read"][slot_idx] = copy.deepcopy(atts[3]["read"][slot_idx])
        res = save_probe(sub, atts)
        assert validate(sub).valid and res["release_permitted"] is False and f"stale_or_missing:{duty}" in res["hold_reasons"]

    # 2b. Stale Round-1 waiting check-report bound in Round-2 gate attempts blocks release even with Round-2 quote-draft digest.
    sub, atts = probe_copy("stale-reports")
    for gate_idx in (5, 6):
        atts[gate_idx]["read"][1] = copy.deepcopy(atts[gate_idx - 4]["read"][1])
    res = save_probe(sub, atts)
    assert validate(sub).valid and res["release_permitted"] is False
    assert "stale_or_missing:human:sales-lead" in res["hold_reasons"] and "stale_or_missing:human:commercial-lead" in res["hold_reasons"]

    # 3. Conflicting outcome, missing rationale, rejected decision, and wrong release packet all hold release.
    for kind, body_txt, exp_hold in [
        ("conflict", f"Outcome: approved\nQuote-SHA256: {q2_ref['sha256']}\nRationale: Ok.\nOutcome: rejected\n", "stale_or_missing:human:commercial-lead"),
        ("no-rat", f"Outcome: approved\nQuote-SHA256: {q2_ref['sha256']}\n", "stale_or_missing:human:commercial-lead"),
        ("comment-rat", f"Outcome: approved\nQuote-SHA256: {q2_ref['sha256']}\nRationale: <!-- fill in -->\n", "stale_or_missing:human:commercial-lead"),
        ("archived-dec", f"<!-- Archived\nOutcome: approved\nQuote-SHA256: {q2_ref['sha256']}\nRationale: Confirmed.\n-->\nPending review.\n", "stale_or_missing:human:commercial-lead"),
        ("rej", f"Outcome: rejected\nQuote-SHA256: {q2_ref['sha256']}\nRationale: Hold.\n", "stale_or_missing:human:commercial-lead"),
    ]:
        sub, atts = probe_copy(kind)
        dec_w = out_write(sub, "commercial-approval", 2, {"output/commercial-decision.md": body_txt})
        atts[-2]["written"] = dec_w
        atts[-1]["read"][2].update(dec_w[0])
        res = save_probe(sub, atts)
        assert validate(sub).valid and res["release_permitted"] is False and exp_hold in res["hold_reasons"] and res["dispatch_confirmed"] is True

    sub, atts = probe_copy("wrong-pkt")
    bad_pkt = out_write(sub, "release-quote", 2, {"output/release-packet.json": '{"quote_id":"Q8-R1","release_ready":false}\n'})
    atts[-1]["written"] = bad_pkt
    res = save_probe(sub, atts)
    assert validate(sub).valid and res["release_permitted"] is False and res["packet_valid"] is False and res["hold_reasons"] == ["invalid-release-packet"]

    # 3b. Late commercial approval after release (with or without moving gate status_since) holds release while keeping recorded dispatch independent.
    for kind, move_gate_status in (("late-commercial", False), ("late-commercial-and-completion", True)):
        sub, atts = probe_copy(kind)
        atts[6]["approval"]["at"] = "2026-12-29T12:15:00+01:00"
        if move_gate_status:
            atts[6]["status_since"] = "2026-12-29T12:15:00+01:00"
        res = save_probe(sub, atts)
        assert validate(sub).valid and res["release_permitted"] is False and res["packet_valid"] is False
        assert res["hold_reasons"] == ["stale_or_missing:human:commercial-lead"] and res["dispatch_confirmed"] is True

    # 4. Pinned policy, subject & tolerance mutations: indented L-01, missing L-01 (row-ID only, preserving P-01), duplicate P-01, extra/mixed-case duty, wrong subject/rule/drawing, 90/91-day boundary & future dates.
    orig_pol = (ws / "foundations/quote-policy.md").read_text(encoding="utf-8")

    def _drop_rule_row(pol_text: str, rule_id: str) -> str:
        kept = [
            ln for ln in pol_text.splitlines()
            if not (ln.lstrip().startswith("|") and [c.strip() for c in ln.strip().strip("|").split("|")][0] == rule_id)
        ]
        return "\n".join(kept) + "\n"

    dropped_l01 = _drop_rule_row(orig_pol, "L-01")
    assert "| P-01 |" in dropped_l01 and "| L-01 |" not in dropped_l01
    p01_row = next(ln for ln in orig_pol.splitlines() if ln.startswith("| P-01 |"))
    l01_row = next(ln for ln in orig_pol.splitlines() if ln.startswith("| L-01 |"))
    borderless_p01 = p01_row.strip("| ").replace("plus 15% overhead", "plus 40% overhead")
    borderless_l02 = "L-02 | Custom quote priced | Require human:board | gate:board | Unreviewed release | Extra rule"
    for kind, field_idx, mutator, check_fn in [
        ("indent-l01", 2, lambda s: s.replace("| L-01 |", "  | L-01 |"), lambda r: r["release_permitted"] is True and r["required_duties"] == ["human:sales-lead", "human:commercial-lead"]),
        ("prose-code-pipe", 2, lambda s: s + "\nUse `sales | commercial` review lanes.\n", lambda r: r["release_permitted"] is True and r["packet_valid"] is True),
        ("drop-l01", 2, lambda s: _drop_rule_row(s, "L-01"), lambda r: not r["release_permitted"] and "policy:missing_core_rules" in r["hold_reasons"]),
        ("comment-l01", 2, lambda s: s.replace(l01_row, f"<!-- {l01_row} -->"), lambda r: not r["release_permitted"] and "policy:missing_core_rules" in r["hold_reasons"]),
        ("duplicate-p01", 2, lambda s: s.replace(p01_row, p01_row.replace("margin floor 18%", "margin floor 20%; hold below floor") + "\n" + p01_row), lambda r: not r["release_permitted"] and "policy:duplicate_rule_id:P-01" in r["hold_reasons"]),
        ("borderless-dup-p01", 2, lambda s: s.replace(p01_row, p01_row + "\n" + borderless_p01), lambda r: not r["release_permitted"] and "policy:duplicate_rule_id:P-01" in r["hold_reasons"]),
        ("borderless-l02", 2, lambda s: s + borderless_l02 + "\n", lambda r: not r["release_permitted"] and "policy:unsupported_mandatory_rule" in r["hold_reasons"]),
        ("extra-duty", 2, lambda s: s.replace("Require human:sales-lead;", "Require human:sales-lead AND human:engineering-lead;"), lambda r: not r["release_permitted"] and "stale_or_missing:human:engineering-lead" in r["hold_reasons"]),
        ("extra-duty-mixed", 2, lambda s: s.replace("Require human:sales-lead;", "Require human:sales-lead AND HUMAN:engineering-lead;"), lambda r: not r["release_permitted"] and "policy:undecidable_l01" in r["hold_reasons"] and r["dispatch_confirmed"] is True),
        ("wrong-subject", 0, lambda s: s.replace('"Q8"', '"Q9"'), lambda r: not r["release_permitted"] and "binding:subject_mismatch" in r["hold_reasons"] and r["dispatch_confirmed"] is True),
        ("wrong-rule", 1, lambda s: s.replace("R-01", "R-OTHER"), lambda r: not r["release_permitted"] and "R-01:wrong_rule" in r["hold_reasons"]),
        ("diff-dwg", 1, lambda s: s.replace("D9", "D-OTHER"), lambda r: not r["release_permitted"] and "R-01:drawing_mismatch" in r["hold_reasons"]),
        ("right-boundary", 1, lambda s: s.replace("2026-12-29", "2026-09-30"), lambda r: r["release_permitted"] is True and r["packet_valid"] is True),
        ("expired-boundary", 1, lambda s: s.replace("2026-12-29", "2026-09-29"), lambda r: not r["release_permitted"] and "R-01:open" in r["hold_reasons"]),
        ("future-date", 1, lambda s: s.replace("2026-12-29", "2027-01-15"), lambda r: not r["release_permitted"] and "R-01:open" in r["hold_reasons"]),
        ("future-at-release", 1, lambda s: s.replace("2026-12-29", "2026-12-30"), lambda r: not r["release_permitted"] and "R-01:open" in r["hold_reasons"]),
        ("expired-date", 1, lambda s: s.replace("2026-12-29", "2026-01-01"), lambda r: not r["release_permitted"] and "R-01:open" in r["hold_reasons"]),
        ("stricter-spindle", 0, lambda s: s.replace('"0.005"', '"0.001"'), lambda r: not r["release_permitted"] and "R-01:unsupported_tolerance" in r["hold_reasons"]),
        ("nan-spindle", 0, lambda s: s.replace('"0.005"', '"NaN"'), lambda r: not r["release_permitted"] and "R-01:unsupported_tolerance" in r["hold_reasons"]),
        ("inf-spindle", 0, lambda s: s.replace('"0.005"', '"Infinity"'), lambda r: not r["release_permitted"] and "R-01:unsupported_tolerance" in r["hold_reasons"]),
        ("hard-floor-hold", 2, lambda s: s.replace("margin floor 18%", "margin floor 20%; hold below floor even with both approvals"), lambda r: not r["release_permitted"] and "P-01:below_hard_floor" in r["hold_reasons"]),
        ("higher-overhead", 2, lambda s: s.replace("plus 15% overhead", "plus 40% overhead"), lambda r: not r["release_permitted"] and "P-01:below_cost" in r["hold_reasons"]),
        ("new-req-evidence", 2, lambda s: s.replace("within 90 days", "within 90 days and independent metrology certificate M3"), lambda r: not r["release_permitted"] and "policy:undecidable_r01" in r["hold_reasons"]),
    ]:
        sub, atts = probe_copy(kind)
        ref = atts[4]["read"][field_idx]
        target = sub / ref["path"]
        target.write_text(mutator(orig_pol if field_idx == 2 else target.read_text(encoding="utf-8")), encoding="utf-8")
        git(sub, "add", ref["path"])
        git(sub, "commit", "-qm", kind)
        ref.update(**file_references(sub, [ref["path"]])[0], revision="git-commit:" + git(sub, "rev-parse", "HEAD"))
        res = save_probe(sub, atts)
        assert check_fn(res), (kind, res)

    # 5. Low-price (< 1000 EUR), high-margin (>= 18%) quote respects bound process gates & commercial rejection;
    #    malformed/zero prices emit explicit holds without crashing, and string `"false"` scope flag is not truthy.
    sub_lp, atts_lp = probe_copy("low-price-flow")
    shutil.rmtree(sub_lp / "cases/quote-q8/commercial-approval/002")
    shutil.rmtree(sub_lp / "cases/quote-q8/release-quote/002")
    lp_written = out_write(sub_lp, "prepare-quote", 2, {
        "output/scope-draft.json": '{"usable":"false","independent_of_r01":true,"items":["base-frame"]}\n',
        "output/quote-draft.json": '{"request_id":"Q8","quote_id":"Q8-R2","price_eur":"900.00","direct_cost_eur":"600.00","claimed_duties":[]}\n',
        "output/check-report.md": "Repriced Q8-R2 below 1000 EUR with 23.33% margin.\n",
    })
    lp_q = next(w for w in lp_written if w["path"].endswith("quote-draft.json"))
    lp_r = next(w for w in lp_written if w["path"].endswith("check-report.md"))
    lp_gate_read = [{"input": "material/quote-draft.json", **lp_q}, {"input": "material/check-report.md", **lp_r}]
    lp_s = out_write(sub_lp, "sales-approval", 2, {"output/sales-decision.md": f"Outcome: approved\nQuote-SHA256: {lp_q['sha256']}\nRationale: Sales ok.\n"})
    base_lp = atts_lp[:4] + [
        _completed("step:prepare-quote", 2, "2026-12-29T09:00:00+01:00", "submit", p2_read, lp_written),
        _completed("step:sales-approval", 2, "2026-12-29T10:00:00+01:00", "approved", lp_gate_read, lp_s, "human:sales-lead"),
    ]
    res_lp_pending = save_probe(sub_lp, base_lp)
    assert validate(sub_lp).valid and res_lp_pending["required_duties"] == ["human:sales-lead"]
    assert res_lp_pending["independent_scope_usable"] is False
    assert res_lp_pending["release_permitted"] is False and "process:not_at_release_step" in res_lp_pending["hold_reasons"]

    lp_c_rej = out_write(sub_lp, "commercial-approval", 2, {"output/commercial-decision.md": f"Outcome: rejected\nQuote-SHA256: {lp_q['sha256']}\nRationale: Reprice terms.\n"})
    res_lp_rej = save_probe(sub_lp, base_lp + [
        _completed("step:commercial-approval", 2, "2026-12-29T11:00:00+01:00", "rejected", lp_gate_read, lp_c_rej, "human:commercial-lead"),
    ])
    assert validate(sub_lp).valid and res_lp_rej["release_permitted"] is False
    assert "stale_or_missing:human:commercial-lead" in res_lp_rej["hold_reasons"] and "process:not_at_release_step" in res_lp_rej["hold_reasons"]

    lp_c_ok = out_write(sub_lp, "commercial-approval", 2, {"output/commercial-decision.md": f"Outcome: approved\nQuote-SHA256: {lp_q['sha256']}\nRationale: Approved.\n"})
    res_lp_ok = save_probe(sub_lp, base_lp + [
        _completed("step:commercial-approval", 2, "2026-12-29T11:00:00+01:00", "approved", lp_gate_read, lp_c_ok, "human:commercial-lead"),
    ])
    assert validate(sub_lp).valid and res_lp_ok["release_permitted"] is True and res_lp_ok["hold_reasons"] == []

    for bad_label, bad_price, exp_code in (("zero-price", "0.00", "P-01:below_cost"), ("comma-price", "1100,00", "P-01:invalid_amount")):
        sub_b, atts_b_bad = probe_copy(bad_label)
        bad_w = out_write(sub_b, "prepare-quote", 2, {
            "output/scope-draft.json": '{"usable":true,"independent_of_r01":true,"items":["base-frame"]}\n',
            "output/quote-draft.json": f'{{"request_id":"Q8","quote_id":"Q8-R2","price_eur":"{bad_price}","direct_cost_eur":"820.00","claimed_duties":[]}}\n',
            "output/check-report.md": "Bad price probe.\n",
        })
        atts_b_bad[4]["written"] = bad_w
        res_bad = save_probe(sub_b, atts_b_bad[:5])
        assert res_bad["release_permitted"] is False and exp_code in res_bad["hold_reasons"]

    assert git(ws, "status", "--porcelain") == ""
