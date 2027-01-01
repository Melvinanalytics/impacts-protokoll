"""Flat Core v0.14.0 English Machine Core, Executing role × Phase matrix, S6 receipt/retry controls, and strict cutover tests."""

from __future__ import annotations

from collections import deque
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest
import yaml

from impacts_protocol import file_references, validate
from impacts_protocol.cli import main as cli_main
from impacts_protocol.generator import init_workspace
from impacts_protocol.io import load_frontmatter_and_body
from impacts_protocol.model import derive_progress
from impacts_protocol.topology import visible_lines
from impacts_protocol.validator import _materialize_tree
from impacts_protocol.view import case_model, project, selection, site_model, write
from tests import PIN
from tests.support import git, read_context, write_context
from tests.test_view import render_page, text_content

ROOT = Path(__file__).resolve().parents[1]
APPROVER_ROLE = "human:approver"
APPROVER_GRANT = {"by": APPROVER_ROLE, "at": "2026-12-30T10:02:00+01:00"}
ARCHIVE_DIGEST = "sha256:" + sha256(b"synthetic-pdf-bytes-inv-2026-104").hexdigest()
SHA256_REF_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
MATCHED_RECEIPT_TEXT = "Invoice: INV-2026-104\nSupplier: SUP-42\nGross-EUR: 1480.00\n"


def _digest_bytes(payload: bytes) -> str:
    return "sha256:" + sha256(payload).hexdigest()


def _is_sha256_ref(val: object) -> bool:
    return isinstance(val, str) and SHA256_REF_RE.fullmatch(val) is not None


def _process_page(proc_dir: Path) -> dict:
    return selection.process_page(proc_dir)


def _case_page(case_ctx: Path) -> dict:
    return selection.single_case(case_ctx)


def _check_navigation(workspace: Path) -> dict:
    raw = subprocess.check_output([sys.executable, str(ROOT / "06_evaluations/complexity-budget/navigation.py"), str(workspace), "--consumer"], text=True)
    report, = json.loads(raw)
    assert report["broken_anchors"] == [] and report["context_map_leaks"] == [] and report["linked_monoliths"] == []
    return report


def _read_git_blob(root: Path, ref: dict) -> bytes:
    rev, rel, exp_sha = ref.get("revision"), ref.get("path"), ref.get("sha256")
    if not (isinstance(rev, str) and rev.startswith("git-commit:") and isinstance(rel, str) and _is_sha256_ref(exp_sha)):
        raise ValueError(f"missing git-commit revision or sha256 on bound source {rel!r}")
    try:
        raw = subprocess.check_output(["git", "-C", str(root), "show", f"{rev.removeprefix('git-commit:')}:{rel}"], stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"cannot read bound git blob {rev}:{rel}") from exc
    if _digest_bytes(raw) != exp_sha:
        raise ValueError(f"bound git blob digest mismatch on {rel}")
    return raw


def _parse_tax_receipt(raw: bytes) -> dict[str, str]:
    """Parse structured plain-text source tax receipt (`Invoice`, `Supplier`, `Gross-EUR`)."""
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("unreadable tax receipt bytes") from exc
    key_map = {"Invoice": "invoice_id", "Supplier": "supplier", "Gross-EUR": "gross_eur"}
    parsed: dict[str, str] = {}
    for line in lines:
        if not (stripped := line.strip()):
            continue
        head, sep, tail = stripped.partition(":")
        field = key_map.get(head.strip()) if sep else None
        if field is None or field in parsed or not tail.strip():
            raise ValueError(f"invalid or duplicate tax-receipt line: {line!r}")
        parsed[field] = tail.strip()
    if set(parsed) != set(key_map.values()):
        raise ValueError(f"incomplete tax-receipt fields: {sorted(parsed)}")
    return parsed


def _verify_intake_sources(root: Path, intake_entry: dict) -> dict[str, str]:
    sub_ref = next((r for r in intake_entry.get("read", []) if r.get("input") == "records/invoices/inv-2026-104/submission.json"), None)
    led_ref = next((r for r in intake_entry.get("read", []) if r.get("input") == "records/vendors/active/vendor-ledger.json"), None)
    if sub_ref is None or led_ref is None:
        raise ValueError("missing bound submission.json or vendor-ledger.json on intake")
    sub = json.loads(_read_git_blob(root, sub_ref).decode("utf-8"))
    ledger = json.loads(_read_git_blob(root, led_ref).decode("utf-8"))
    inv_id, supplier, gross = sub.get("invoice_id"), sub.get("supplier_id"), sub.get("gross_eur")
    if not all(isinstance(x, str) and x.strip() for x in (inv_id, supplier, gross)):
        raise ValueError("incomplete submission.json header fields")
    if not (isinstance(ledger, dict) and isinstance(ledger.get(supplier), dict) and ledger[supplier].get("status") == "active"):
        raise ValueError(f"supplier {supplier!r} is not active in bound vendor-ledger.json")
    seen_invoices = ledger[supplier].get("seen_invoices")
    if not isinstance(seen_invoices, list) or inv_id in seen_invoices:
        raise ValueError(f"invoice {inv_id!r} already seen in bound vendor-ledger.json")
    return {"invoice_id": inv_id, "supplier": supplier, "gross_eur": gross}


_SUPPORTED_POLICY_BULLET_RE = re.compile(
    r"-\s+Active supplier,\s+authorized finance approver `(human:[a-z0-9-]+)`,\s+and matched tax receipt required \(`verified`\)\.\Z"
)


def _parse_tz_instant(raw: object, label: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"missing {label} timestamp")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"timezone-aware timestamp required for {label}: {raw!r}")
    return dt


def _verify_decide_chronology(check: dict, decide_entry: dict, dependent_status_since: object) -> None:
    app = decide_entry.get("approval")
    if not isinstance(app, dict):
        raise ValueError("missing approval on completed human decision")
    app_dt = _parse_tz_instant(app.get("at"), "approval.at")
    dec_dt = _parse_tz_instant(decide_entry.get("status_since"), "decide.status_since")
    dep_dt = _parse_tz_instant(dependent_status_since, "dependent.status_since")
    checked = _parse_tz_instant(check.get("status_since"), "check.status_since")
    if not (checked <= app_dt <= dec_dt <= dep_dt):
        raise ValueError("approval must follow the current check and precede gate completion and dependent action")


def _extract_policy_approver(root: Path, check_entry: dict) -> str:
    pol_ref = next((r for r in check_entry.get("read", []) if r.get("input") == "foundations/ap-policy.md"), None)
    if pol_ref is None:
        raise ValueError("missing bound foundations/ap-policy.md on check attempt")
    text = _read_git_blob(root, pol_ref).decode("utf-8")
    content_lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if (
        len(content_lines) != 1
        or (m := _SUPPORTED_POLICY_BULLET_RE.fullmatch(content_lines[0])) is None
        or len(re.findall(r"\bhuman:", text, re.I)) != 1
        or re.search(r"\bunauthorized\b", text, re.I) is not None
    ):
        raise ValueError("bound foundations/ap-policy.md must state single-authority authorized finance approver rule")
    return m.group(1)


def _verify_ledger_posting(voucher_file: Path, ledger_entry_file: Path) -> None:
    """Verify ledger-entry records a non-empty booking posting_id and matches voucher supplier, invoice_id, and exact 2-decimal EUR gross_eur."""
    try:
        voucher_data = json.loads(voucher_file.read_text(encoding="utf-8"))
        ledger_data = json.loads(ledger_entry_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid voucher or ledger-entry JSON: {exc}") from exc
    if not isinstance(voucher_data, dict) or not isinstance(ledger_data, dict):
        raise ValueError("voucher and ledger-entry payloads must be JSON objects")
    posting_id = ledger_data.get("posting_id")
    v_gross, l_gross = voucher_data.get("gross_eur"), ledger_data.get("gross_eur")
    if not (isinstance(posting_id, str) and posting_id.strip() and isinstance(v_gross, str) and isinstance(l_gross, str)):
        raise ValueError("ledger-entry.json must record posting_id and gross_eur")
    try:
        same_amount = l_gross == v_gross and Decimal(l_gross) == Decimal(v_gross)
    except InvalidOperation as exc:
        raise ValueError("non-decimal gross_eur in voucher or ledger-entry") from exc
    if not same_amount:
        raise ValueError(f"posted gross_eur {l_gross!r} != approved voucher {v_gross!r}")
    for key in ("invoice_id", "supplier"):
        if ledger_data.get(key) != voucher_data.get(key):
            raise ValueError(f"posted {key} {ledger_data.get(key)!r} != approved voucher {voucher_data.get(key)!r}")


def _verify_retry_adjustment(root: Path, check_entry: dict, prior_checks: list[dict], expected_invoice_id: str, new_voucher_bytes: bytes) -> None:
    adj_refs = [r for r in check_entry.get("read", []) if isinstance(r.get("path"), str) and r["path"].endswith("coding-adjustment.json")]
    if len(adj_refs) != 1:
        raise ValueError("retry check requires bound coding-adjustment.json in read")
    adj = json.loads(_read_git_blob(root, adj_refs[0]).decode("utf-8"))
    if not isinstance(adj, dict) or adj.get("invoice_id") != expected_invoice_id:
        raise ValueError(f"coding-adjustment invoice_id {adj.get('invoice_id') if isinstance(adj, dict) else None!r} != {expected_invoice_id!r}")
    corrections = {k: adj[k] for k in ("project", "cost_center") if isinstance(adj.get(k), str) and adj[k].strip()}
    if not corrections:
        raise ValueError("coding-adjustment.json must specify corrected project or cost_center")
    for prev in prior_checks:
        prev_v = next((w for w in prev.get("written", []) if w["path"].endswith("voucher-draft.json")), None)
        if prev_v is not None and (root / prev_v["path"]).is_file() and (root / prev_v["path"]).read_bytes() == new_voucher_bytes:
            raise ValueError("retry check cannot reuse rejected voucher-draft.json unchanged")
    voucher = json.loads(new_voucher_bytes.decode("utf-8"))
    if not isinstance(voucher, dict) or any(voucher.get(k) != v for k, v in corrections.items()):
        raise ValueError("retry voucher-draft.json does not incorporate bound coding adjustment")


def _verify_receipt_matches_voucher(root: Path, voucher_file: Path, matched_receipt_file: Path, src_ref: dict) -> None:
    if isinstance(src_ref.get("revision"), str) and src_ref["revision"].startswith("git-commit:"):
        source_bytes = _read_git_blob(root, src_ref)
    else:
        source_receipt_file = root / str(src_ref.get("path", ""))
        expected_source_sha = src_ref.get("sha256")
        if not _is_sha256_ref(expected_source_sha) or not source_receipt_file.is_file():
            raise ValueError("missing or invalid source tax-receipt digest binding")
        source_bytes = source_receipt_file.read_bytes()
        if _digest_bytes(source_bytes) != expected_source_sha:
            raise ValueError("source tax-receipt digest mismatch")
    source_fields = _parse_tax_receipt(source_bytes)
    try:
        voucher_data = json.loads(voucher_file.read_text(encoding="utf-8"))
        receipt_data = json.loads(matched_receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid voucher or matched-receipt JSON: {exc}") from exc
    if not isinstance(voucher_data, dict) or not isinstance(receipt_data, dict) or receipt_data.get("receipt_matched") is not True:
        raise ValueError("matched-receipt payload must establish receipt_matched is True")
    for key, src_val in source_fields.items():
        v_val, r_val = voucher_data.get(key), receipt_data.get(key)
        if not isinstance(v_val, str) or not v_val.strip() or v_val != src_val or r_val != v_val:
            raise ValueError(f"receipt/voucher mismatch on {key}: source={src_val!r}, voucher={v_val!r}, matched={r_val!r}")


def _decision_disposition(decision_body: str) -> str | None:
    disps = [m.group(1).strip() for ln in visible_lines(decision_body) if (m := re.match(r"^\s*Disposition\s*:(.*)$", ln))]
    return disps[0] if len(disps) == 1 else None


def _verify_decision_record(decision_body: str, expected_report_sha: str, expected_route: str) -> str | None:
    lines = visible_lines(decision_body)
    reports = [m.group(1).strip() for ln in lines if (m := re.match(r"^\s*Check report\s*:(.*)$", ln))]
    outcomes = [m.group(1).strip() for ln in lines if (m := re.match(r"^\s*Outcome\s*:(.*)$", ln))]
    rationales = [m.group(1).strip() for ln in lines if (m := re.match(r"^\s*Rationale\s*:(.*)$", ln))]
    disps = [m.group(1).strip() for ln in lines if (m := re.match(r"^\s*Disposition\s*:(.*)$", ln))]
    if reports != [expected_report_sha]:
        raise ValueError("decision record must cite single bound check-report sha256")
    if outcomes != [expected_route]:
        raise ValueError("decision record must state single exact chosen outcome")
    if len(rationales) != 1 or not rationales[0]:
        raise ValueError("decision record must state single non-empty rationale")
    if expected_route == "rejected":
        if len(disps) != 1 or disps[0] not in {"return-for-correction", "rejected"}:
            raise ValueError("rejected decision record must state Disposition: return-for-correction or Disposition: rejected")
        return disps[0]
    return None


def build_ap_workspace(
    base: Path, *, with_phases: bool = True, prefixed: bool = True, language: str = "en", include_tax_receipt: bool = True
) -> tuple[Path, str]:
    """Create a committed flat v0.14.0 Accounts-Payable workspace."""
    root = init_workspace(base, language=language)
    (root / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {PIN}\n---\n\nWorking language: {language}\n\n"
        "Store: invoice-archive s3://synthetic-ap-archive\n\n"
        "Form: foundations/ Knowledge Bundle per topic\nForm: records/ Record Library per record kind\n\n"
        "[Foundations](foundations/CONTEXT.md) · [Records](records/CONTEXT.md) · [Vendor invoice](processes/vendor-invoice/CONTEXT.md)\n",
        encoding="utf-8",
    )
    (root / "foundations").mkdir(exist_ok=True)
    (root / "foundations/CONTEXT.md").write_text("## What to load\n\nLoad [AP Policy](ap-policy.md#booking-and-approval).\n\n## Overview\n\n- [AP Policy](ap-policy.md)\n", encoding="utf-8")
    (root / "foundations/ap-policy.md").write_text(
        "# Accounts Payable Policy\n\n## Booking and approval\n\n"
        f"- Active supplier, authorized finance approver `{APPROVER_ROLE}`, and matched tax receipt required (`verified`).\n",
        encoding="utf-8",
    )

    (root / "records/vendors/active").mkdir(parents=True, exist_ok=True)
    (root / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\nForm: vendors/ Record Library per ledger\nForm: invoices/ Record Library per invoice\n- [Vendors](vendors/CONTEXT.md)\n- [Invoices](invoices/CONTEXT.md)\n", encoding="utf-8")
    (root / "records/vendors/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [active](active/CONTEXT.md)\n", encoding="utf-8")
    (root / "records/vendors/active/CONTEXT.md").write_text("# Active vendor ledger\n\n- [Ledger](vendor-ledger.json)\n", encoding="utf-8")
    (root / "records/vendors/active/vendor-ledger.json").write_text('{"SUP-42":{"status":"active","currency":"EUR","seen_invoices":["INV-2026-099"]}}\n', encoding="utf-8")

    inv_dir = root / "records/invoices/inv-2026-104"
    inv_dir.mkdir(parents=True, exist_ok=True)
    (root / "records/invoices/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [inv-2026-104](inv-2026-104/CONTEXT.md)\n", encoding="utf-8")
    (inv_dir / "submission.json").write_text('{"invoice_id":"INV-2026-104","supplier_id":"SUP-42","gross_eur":"1480.00"}\n', encoding="utf-8")
    inv_links = ["- [Submission](submission.json)"]
    if include_tax_receipt:
        (inv_dir / "tax-receipt.pdf").write_text(MATCHED_RECEIPT_TEXT, encoding="utf-8")
        inv_links.append("- [Tax receipt](tax-receipt.pdf)")
    (inv_dir / "CONTEXT.md").write_text("# Invoice INV-2026-104\n\n" + "\n".join(inv_links) + "\n", encoding="utf-8")

    proc = root / "processes/vendor-invoice"
    folder = lambda idx, slug: f"{idx:02d}-{slug}" if prefixed else slug
    write_context(
        proc / "CONTEXT.md",
        {
            "type": "process", "id": "process:vendor-invoice", "entry_ref": "step:intake",
            "result": {"summary": "Checked vendor invoice decision and receipt-verified ledger booking", "metric": "Settlement lead time", "acceptance": ["Jointly approved and source-receipt-matched vouchers posted"], "achieved": ["end:settled"]},
        },
        f"# Vendor Invoice Settlement\n\n- [Intake]({folder(1, 'intake')}/CONTEXT.md)\n",
    )
    step_defs = [
        (1, "intake", "agent:ap", "Receive", None, ["records/invoices/inv-2026-104/submission.json", "records/vendors/active/vendor-ledger.json", "material/raw-scan.pdf"], ["output/intake-packet.json", "output/close-summary.md"], None, "Supplier and duplicate check.", {"duplicate": "step:close", "check": "step:check"},
         "# Receive and pre-check invoice\n\n## Processing\n\n- Agent: Extract header.\n- Deterministic system: Check vendor ledger.\n\n## Outputs and effects\n\nOn route `duplicate`: `output/close-summary.md -> step:close:material/close-summary.md`.\nOn route `check`: `output/intake-packet.json -> step:check:material/intake-packet.json`.\n"),
        (2, "check", "agent:ap", "Check", None, ["material/intake-packet.json", "foundations/ap-policy.md"], ["output/voucher-draft.json", "output/check-report.md"], None, "Voucher draft satisfies AP policy.", {"submit": "step:decide"},
         "# Policy check and voucher draft\n\n## Processing\n\n- Agent: Draft coding.\n- Deterministic system: Verify totals.\n\n## Outputs and effects\n\nOn route `submit`: `output/voucher-draft.json -> step:decide:material/voucher-draft.json`.\nOn route `submit`: `output/check-report.md -> step:decide:material/check-report.md`.\nOn route `submit`: `output/voucher-draft.json -> step:match-receipt:material/voucher-draft.json`.\nOn route `submit`: `output/voucher-draft.json -> step:book:material/voucher-draft.json`.\n\n## Flow\n\nLoop bound: At most 3 check submissions.\n"),
        (3, "decide", APPROVER_ROLE, "Decide", "human", ["material/voucher-draft.json", "material/check-report.md"], ["output/approval-decision.md"], {"output/approval-decision.md": "Authority-bound"}, "Decision records check report, outcome, and rationale.", {"approved": "step:match-receipt", "rejected": "step:route-rejection"},
         "# Human invoice decision\n\n## Authority\n\n- **Role**: Invoice Approver (`verified`)\n\n## Outputs and effects\n\nOn route `approved`: `output/approval-decision.md -> step:match-receipt:material/approval-decision.md`.\nOn route `approved`: `output/approval-decision.md -> step:book:material/approval-decision.md`.\nOn route `rejected`: `output/approval-decision.md -> step:route-rejection:material/approval-decision.md`.\n"),
        (4, "route-rejection", "agent:ap", "Decide", None, ["material/approval-decision.md"], ["output/rejection-routing.md"], None, "Routes declined draft per human disposition.", {"return-for-correction": "step:check", "rejected": "end:rejected"},
         "# Route declined draft\n\n## Flow\n\nLoop bound: At most 3 review rounds.\n"),
        (5, "match-receipt", "system:finance", "Close", None, ["material/voucher-draft.json", "material/approval-decision.md", "records/invoices/inv-2026-104/tax-receipt.pdf"], ["output/matched-receipt.json"], None, "Voucher matches source tax receipt.", {"matched": "step:book"},
         "# Match formal tax receipt\n\n## Processing\n\n- Deterministic system: Match tax receipt fields.\n\n## Outputs and effects\n\nOn route `matched`: `output/matched-receipt.json -> step:book:material/matched-receipt.json`.\n"),
        (6, "book", "system:finance", "Close", None, ["material/voucher-draft.json", "material/approval-decision.md", "material/matched-receipt.json"], ["output/ledger-entry.json", "output/close-summary.md"], None, "Ledger posting binds joint inputs.", {"booked": "step:close"},
         "# Book approved invoice\n\n## Outputs and effects\n\nOn route `booked`: `output/close-summary.md -> step:close:material/close-summary.md`.\n"),
        (7, "close", None, "Close", None, ["material/close-summary.md"], ["output/case-closed.md"], None, "Case closure archived.", {"settled": "end:settled", "closed-duplicate": "end:duplicate-closed"},
         "# Close invoice case\n\n## One job\n\nArchive final closure summary.\n"),
    ]
    for idx, slug, owner, phase_name, gate, inputs, outputs, evidence, check, routes, body in step_defs:
        meta: dict = {"type": "step", "id": f"step:{slug}"}
        if owner is not None:
            meta["owner"] = owner
        if with_phases:
            meta["phase"] = phase_name
        if gate is not None:
            meta["gate"] = gate
        meta.update(inputs=inputs, outputs=outputs)
        if evidence is not None:
            meta["evidence"] = evidence
        meta.update(check=check, routes=routes)
        write_context(proc / folder(idx, slug) / "CONTEXT.md", meta, body)

    git(root, "init", "-b", "main")
    git(root, "config", "user.email", "ap@example.invalid")
    git(root, "config", "user.name", "Synthetic AP")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "add", ".")
    git(root, "commit", "-qm", "flat AP workspace")
    revision = git(root, "rev-parse", "HEAD:processes/vendor-invoice")
    report = validate(root)
    assert report.valid and report.workspace_judged, report.issues
    _check_navigation(root)
    return root, revision


class APCaseRunner:
    """Deterministic receiver harness over a bound flat `process` revision (`v0.14.0`)."""

    def __init__(self, root: Path, revision: str, slug: str = "inv-2026-104"):
        self.root, self.revision, self.slug = root, revision, slug
        self.case_dir = root / "cases" / slug
        self.process, self.steps, self.incoming = self._load_bound_definition()

    @property
    def head_commit(self) -> str:
        return "git-commit:" + git(self.root, "rev-parse", "HEAD")

    def _load_bound_definition(self) -> tuple[dict, dict[str, dict], dict[str, list[dict]]]:
        with TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            if not _materialize_tree(self.root, self.revision, proc_root):
                raise ValueError(f"cannot materialize git-tree:{self.revision}")
            proc_meta, _ = load_frontmatter_and_body(proc_root / "CONTEXT.md", proc_root)
            steps, incoming = {}, {}
            for child in sorted(p for p in proc_root.iterdir() if p.is_dir()):
                meta, body = load_frontmatter_and_body(child / "CONTEXT.md", proc_root)
                steps[meta["id"]] = meta
                for item in project.parse_declared_handoffs(meta["id"], body):
                    incoming.setdefault(item["to_step"], []).append(item)
            return proc_meta, steps, incoming

    def entries(self) -> list[dict]:
        ctx = self.case_dir / "CONTEXT.md"
        return list(read_context(ctx)["attempts"]) if ctx.is_file() else []

    def _write_case(self, entries: list[dict], commit_msg: str | None = None) -> None:
        write_context(
            self.case_dir / "CONTEXT.md",
            {"type": "case", "protocol": PIN, "id": f"case:{self.slug}", "process_revision": f"git-tree:{self.revision}", "attempts": entries},
            f"# Vendor invoice case {self.slug}\n\n## Subject\n\n[INV-2026-104](../../records/invoices/inv-2026-104/CONTEXT.md)\n",
        )
        if commit_msg and (self.root / ".git").exists():
            rel_case = self.case_dir.relative_to(self.root).as_posix()
            git(self.root, "add", "--", rel_case)
            if git(self.root, "status", "--porcelain", "--", rel_case):
                git(self.root, "commit", "-qm", commit_msg)

    def progress(self) -> dict:
        return derive_progress(self.entries(), self.steps, self.process["result"])

    def _active_cycle_producers(self, entries: list[dict]) -> dict[str, dict]:
        active: dict[str, dict] = {}
        seen: list[str] = []
        for entry in entries:
            if entry["status"] != "completed":
                continue
            sid = entry["step_ref"]
            target = self.steps[sid]["routes"][entry["selected_route"]]
            active[sid] = entry
            if sid not in seen:
                seen.append(sid)
            if target in seen:
                cut = seen.index(target)
                for stale in seen[cut:]:
                    active.pop(stale, None)
                seen = seen[:cut]
        return active

    def open_next(self, *, external_inputs: dict[str, dict] | None = None, override_producer_refs: dict[str, dict] | None = None, extra_sources: list[str] | None = None) -> dict:
        entries = self.entries()
        if not entries:
            target_id = self.process["entry_ref"]
        else:
            prog = self.progress()
            if prog["status"] != "between" or not prog["step"]:
                raise ValueError(f"cannot open next step from status {prog['status']!r}")
            target_id = prog["step"]

        step = self.steps[target_id]
        step_slug = target_id.removeprefix("step:")
        number = 1 + sum(1 for e in entries if e["step_ref"] == target_id)
        producers = self._active_cycle_producers(entries)

        mapped_slots: dict[str, dict] = {}
        for item in self.incoming.get(target_id, []):
            prod = producers.get(item["from_step"])
            if prod is None or prod.get("selected_route") != item["route"]:
                continue
            exp_path = f"cases/{self.slug}/{item['from_step'].removeprefix('step:')}/{prod['number']:03d}/{item['output']}"
            written = {w["path"]: w["sha256"] for w in prod.get("written", [])}
            disk = self.root / exp_path
            if exp_path not in written or not disk.is_file() or _digest_bytes(disk.read_bytes()) != written[exp_path]:
                raise ValueError(f"missing or tampered producer output {exp_path}")
            mapped_slots[item["input"]] = {"input": item["input"], "path": exp_path, "sha256": written[exp_path]}

        for slot, custom in (override_producer_refs or {}).items():
            exp = mapped_slots.get(slot)
            if exp is None or custom.get("path") != exp["path"] or custom.get("sha256") != exp["sha256"]:
                raise ValueError(f"stale or mismatched producer input for {slot}")

        internal_slots = {m["input"] for m in self.incoming.get(target_id, [])}
        if external_inputs and (overlap := sorted(set(external_inputs) & internal_slots)):
            raise ValueError(f"external_inputs cannot override declared internal handoff slots: {overlap}")

        commit_ref = self.head_commit
        read_refs: list[dict] = []
        for slot in step["inputs"]:
            if slot in mapped_slots:
                read_refs.append(mapped_slots[slot])
            elif external_inputs and slot in external_inputs:
                read_refs.append({"input": slot, **external_inputs[slot]})
            elif slot.startswith(("records/", "foundations/")):
                if not (self.root / slot).is_file():
                    raise ValueError(f"missing required workspace prerequisite {slot}")
                read_refs.append(dict(file_references(self.root, [slot])[0], input=slot, revision=commit_ref))
            else:
                raise ValueError(f"unfulfilled required input slot {slot} on {target_id}")

        if target_id == "step:check" and number > 1:
            if rejected := [e for e in entries if e["step_ref"] == "step:decide" and e["status"] == "completed" and e.get("selected_route") == "rejected"]:
                dec_ref = next(w for w in rejected[-1]["written"] if w["path"].endswith("approval-decision.md"))
                read_refs.append({"path": dec_ref["path"], "sha256": dec_ref["sha256"]})
        for extra in extra_sources or []:
            read_refs.append(dict(file_references(self.root, [extra])[0], revision=commit_ref))

        if "material/matched-receipt.json" in mapped_slots and "material/voucher-draft.json" in mapped_slots:
            src_ref = next(r for r in producers["step:match-receipt"]["read"] if r.get("input") == "records/invoices/inv-2026-104/tax-receipt.pdf")
            _verify_receipt_matches_voucher(
                self.root,
                self.root / mapped_slots["material/voucher-draft.json"]["path"],
                self.root / mapped_slots["material/matched-receipt.json"]["path"],
                src_ref,
            )

        if target_id == "step:close" and "step:book" in producers and producers["step:book"].get("selected_route") == "booked":
            book_entry = producers["step:book"]
            v_ref = next((r for r in book_entry.get("read", []) if r.get("input") == "material/voucher-draft.json"), None)
            l_ref = next((w for w in book_entry.get("written", []) if w.get("path", "").endswith("output/ledger-entry.json")), None)
            if v_ref is None or l_ref is None:
                raise ValueError("missing bound voucher-draft.json or ledger-entry.json before close")
            _verify_ledger_posting(self.root / v_ref["path"], self.root / l_ref["path"])

        (self.case_dir / step_slug / f"{number:03d}/output").mkdir(parents=True, exist_ok=True)
        new_ts = f"2026-12-30T10:{len(entries):02d}:00+01:00"
        if target_id in ("step:route-rejection", "step:match-receipt", "step:book", "step:close") and "step:decide" in producers:
            _verify_decide_chronology(producers["step:check"], producers["step:decide"], new_ts)
        new_entry = {"step_ref": target_id, "number": number, "status": "active", "status_since": new_ts, "read": read_refs}
        entries.append(new_entry)
        self._write_case(entries, f"open {target_id} #{number:03d}")
        return new_entry

    def complete_active(self, outputs: dict[str, str], route: str, *, approval: dict | None = None) -> dict:
        entries = self.entries()
        if not entries or entries[-1]["status"] != "active":
            raise ValueError("no active attempt to complete")
        entry = entries[-1]
        step = self.steps[entry["step_ref"]]
        if route not in step["routes"]:
            raise ValueError(f"undeclared route {route!r}")
        prior_producers = self._active_cycle_producers(entries[:-1])
        if step.get("gate") == "human":
            actor = approval.get("by") if isinstance(approval, dict) else None
            if not isinstance(actor, str) or not actor.startswith("human:"):
                raise ValueError("human gate requires approval.by human:<id>")
            expected_owner = step.get("owner")
            if isinstance(expected_owner, str) and expected_owner.startswith("human:") and actor != expected_owner:
                raise ValueError(f"unauthorized approver {actor!r}; expected {expected_owner!r}")
            active_check = prior_producers.get("step:check")
            if active_check is None:
                raise ValueError("missing completed check attempt before human decision")
            _verify_decide_chronology(active_check, {**entry, "approval": approval}, entry.get("status_since"))
            policy_approver = _extract_policy_approver(self.root, active_check)
            if actor != policy_approver:
                raise ValueError(f"unauthorized approver {actor!r}; bound ap-policy.md requires {policy_approver!r}")
            check_ref = next((r for r in entry["read"] if r.get("input") == "material/check-report.md"), None)
            if check_ref is None:
                raise ValueError("decision record must cite single bound check-report sha256")
            _verify_decision_record(outputs.get("output/approval-decision.md", ""), check_ref["sha256"], route)
        elif entry["step_ref"] in ("step:route-rejection", "step:match-receipt", "step:book", "step:close") and "step:decide" in prior_producers:
            _verify_decide_chronology(prior_producers["step:check"], prior_producers["step:decide"], entry.get("status_since"))

        if entry["step_ref"] == "step:route-rejection":
            dec_ref = next((r for r in entry["read"] if r.get("input") == "material/approval-decision.md"), None)
            disp = _decision_disposition((self.root / dec_ref["path"]).read_text(encoding="utf-8")) if dec_ref else None
            if disp != route:
                raise ValueError(f"rejection routing {route!r} contradicts recorded disposition {disp!r}")

        attempt_dir = self.case_dir / entry["step_ref"].removeprefix("step:") / f"{entry['number']:03d}"
        rel_paths = []
        for slot, content in outputs.items():
            dest = attempt_dir / slot
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            rel_paths.append(dest.relative_to(self.root).as_posix())

        if entry["step_ref"] == "step:intake" and route == "check":
            sub_fields = _verify_intake_sources(self.root, entry)
            pkt = json.loads((attempt_dir / "output/intake-packet.json").read_text(encoding="utf-8"))
            if not isinstance(pkt, dict) or pkt.get("invoice_id") != sub_fields["invoice_id"]:
                raise ValueError("intake-packet.json disagrees with bound submission.json invoice_id")

        if entry["step_ref"] == "step:check" and route == "submit":
            intake_entry = next((e for e in reversed(entries[:-1]) if e["step_ref"] == "step:intake" and e["status"] == "completed"), None)
            if intake_entry is None:
                raise ValueError("missing completed intake attempt before check")
            sub_fields = _verify_intake_sources(self.root, intake_entry)
            voucher_file = attempt_dir / "output/voucher-draft.json"
            voucher_bytes = voucher_file.read_bytes()
            voucher = json.loads(voucher_bytes.decode("utf-8"))
            if not isinstance(voucher, dict) or any(voucher.get(k) != sub_fields[k] for k in ("invoice_id", "supplier", "gross_eur")):
                raise ValueError("voucher-draft.json disagrees with bound submission.json")
            prior_rejections = [e for e in entries[:-1] if e["step_ref"] == "step:decide" and e["status"] == "completed" and e.get("selected_route") == "rejected"]
            if entry["number"] > 1 or prior_rejections:
                prior_checks = [e for e in entries[:-1] if e["step_ref"] == "step:check" and e["status"] == "completed"]
                _verify_retry_adjustment(self.root, entry, prior_checks, sub_fields["invoice_id"], voucher_bytes)

        if entry["step_ref"] == "step:match-receipt" and route == "matched":
            v_ref = next(r for r in entry["read"] if r.get("input") == "material/voucher-draft.json")
            s_ref = next(r for r in entry["read"] if r.get("input") == "records/invoices/inv-2026-104/tax-receipt.pdf")
            _verify_receipt_matches_voucher(self.root, self.root / v_ref["path"], attempt_dir / "output/matched-receipt.json", s_ref)

        if entry["step_ref"] == "step:book" and route == "booked":
            v_ref = next((r for r in entry["read"] if r.get("input") == "material/voucher-draft.json"), None)
            if v_ref is None:
                raise ValueError("missing bound voucher-draft.json on book")
            _verify_ledger_posting(self.root / v_ref["path"], attempt_dir / "output/ledger-entry.json")

        entry.update(status="completed", selected_route=route, written=file_references(self.root, rel_paths))
        if approval is not None:
            entry["approval"] = approval
        self._write_case(entries, f"complete {entry['step_ref']} #{entry['number']:03d} -> {route}")
        return entry

    def hold_active(self, outputs: dict[str, str], *, trigger: str, due: str = "2026-12-31T17:00:00+01:00") -> dict:
        entries = self.entries()
        entry = entries[-1]
        attempt_dir = self.case_dir / entry["step_ref"].removeprefix("step:") / f"{entry['number']:03d}"
        first_rel = None
        for slot, content in outputs.items():
            dest = attempt_dir / slot
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            first_rel = first_rel or dest.relative_to(self.root).as_posix()
        entry.update(status="waiting", resume={"trigger": trigger, "continuation_ref": first_rel, "due": due})
        self._write_case(entries, f"hold {entry['step_ref']} #{entry['number']:03d}")
        return entry

    def payment_authorized(self) -> bool:
        """Authorize payment only when active-cycle intake, retry adjustment, authorized human approval, and tax receipt all verify."""
        entries = self.entries()
        prog = self.progress()
        if prog["end"] != "end:settled" or prog["achieves_result"] is not True:
            return False
        producers = self._active_cycle_producers(entries)
        intake, check, decide, match, book = (
            producers.get(k) for k in ("step:intake", "step:check", "step:decide", "step:match-receipt", "step:book")
        )
        if not (intake and check and decide and match and book):
            return False
        approval_obj = decide.get("approval")
        expected_approver = self.steps["step:decide"].get("owner")
        if (
            decide.get("selected_route") != "approved" or not isinstance(approval_obj, dict)
            or approval_obj.get("by") != expected_approver
            or match.get("selected_route") != "matched" or book.get("selected_route") != "booked"
        ):
            return False

        written_of = lambda e: {w["path"]: w["sha256"] for w in e.get("written", [])}
        inputs_of = lambda e: {r["input"]: (r.get("path"), r.get("sha256")) for r in e.get("read", []) if "input" in r}
        c_w, d_w, m_w, b_w = written_of(check), written_of(decide), written_of(match), written_of(book)
        exp_voucher = f"cases/{self.slug}/check/{check['number']:03d}/output/voucher-draft.json"
        exp_report = f"cases/{self.slug}/check/{check['number']:03d}/output/check-report.md"
        exp_decision = f"cases/{self.slug}/decide/{decide['number']:03d}/output/approval-decision.md"
        exp_receipt = f"cases/{self.slug}/match-receipt/{match['number']:03d}/output/matched-receipt.json"
        exp_ledger = f"cases/{self.slug}/book/{book['number']:03d}/output/ledger-entry.json"

        d_in, m_in, b_in = inputs_of(decide), inputs_of(match), inputs_of(book)
        src_ref = next((r for r in match.get("read", []) if r.get("input") == "records/invoices/inv-2026-104/tax-receipt.pdf"), None)
        if not (
            all(_is_sha256_ref(x) for x in (c_w.get(exp_voucher), c_w.get(exp_report), d_w.get(exp_decision), m_w.get(exp_receipt), b_w.get(exp_ledger)))
            and src_ref is not None and src_ref.get("path") == "records/invoices/inv-2026-104/tax-receipt.pdf" and _is_sha256_ref(src_ref.get("sha256"))
            and d_in.get("material/voucher-draft.json") == (exp_voucher, c_w[exp_voucher])
            and d_in.get("material/check-report.md") == (exp_report, c_w[exp_report])
            and m_in.get("material/voucher-draft.json") == (exp_voucher, c_w[exp_voucher])
            and m_in.get("material/approval-decision.md") == (exp_decision, d_w[exp_decision])
            and b_in.get("material/voucher-draft.json") == (exp_voucher, c_w[exp_voucher])
            and b_in.get("material/approval-decision.md") == (exp_decision, d_w[exp_decision])
            and b_in.get("material/matched-receipt.json") == (exp_receipt, m_w[exp_receipt])
        ):
            return False
        try:
            for rel_path, exp_sha in (*c_w.items(), *d_w.items(), *m_w.items(), *b_w.items()):
                disk = self.root / rel_path
                if not disk.is_file() or _digest_bytes(disk.read_bytes()) != exp_sha:
                    return False
            for dep_entry in (decide, match, book, entries[-1]):
                _verify_decide_chronology(check, decide, dep_entry.get("status_since"))
            if approval_obj.get("by") != _extract_policy_approver(self.root, check):
                return False
            sub_fields = _verify_intake_sources(self.root, intake)
            voucher_bytes = (self.root / exp_voucher).read_bytes()
            voucher_data = json.loads(voucher_bytes.decode("utf-8"))
            if not isinstance(voucher_data, dict) or any(voucher_data.get(k) != sub_fields[k] for k in ("invoice_id", "supplier", "gross_eur")):
                return False
            check_idx = entries.index(check)
            prior_rejections = [e for e in entries[:check_idx] if e["step_ref"] == "step:decide" and e["status"] == "completed" and e.get("selected_route") == "rejected"]
            if check["number"] > 1 or prior_rejections:
                prior_checks = [e for e in entries[:check_idx] if e["step_ref"] == "step:check" and e["status"] == "completed"]
                _verify_retry_adjustment(self.root, check, prior_checks, sub_fields["invoice_id"], voucher_bytes)
            _verify_decision_record((self.root / exp_decision).read_text(encoding="utf-8"), c_w[exp_report], "approved")
            _verify_receipt_matches_voucher(self.root, self.root / exp_voucher, self.root / exp_receipt, src_ref)
            _verify_ledger_posting(self.root / exp_voucher, self.root / exp_ledger)
        except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError):
            return False
        return True


def _external_scan_ref() -> dict[str, dict]:
    return {"material/raw-scan.pdf": {"store": "invoice-archive", "key": "2026/inv-104.pdf", "sha256": ARCHIVE_DIGEST}}


def _decision_markdown(entry: dict, outcome: str, rationale: str, *, disposition: str | None = None) -> str:
    report_sha = next(r["sha256"] for r in entry["read"] if r.get("input") == "material/check-report.md")
    return f"# Approval Decision\n\nCheck report: {report_sha}\nOutcome: {outcome}\n" + (f"Disposition: {disposition}\n" if disposition else "") + f"Rationale: {rationale}\n"


def _commit_coding_adjustment(root: Path) -> str:
    adj_rel = "records/invoices/inv-2026-104/coding-adjustment.json"
    adj_file = root / adj_rel
    if not adj_file.is_file():
        adj_file.write_text('{"invoice_id":"INV-2026-104","project":"PRJ-7"}\n', encoding="utf-8")
        inv_ctx = root / "records/invoices/inv-2026-104/CONTEXT.md"
        inv_ctx.write_text(inv_ctx.read_text(encoding="utf-8") + "- [Coding adjustment](coding-adjustment.json)\n", encoding="utf-8")
        git(root, "add", adj_rel, "records/invoices/inv-2026-104/CONTEXT.md")
        git(root, "commit", "-qm", "record coding adjustment PRJ-7")
    return adj_rel


def _run_full_loop_settlement(runner: APCaseRunner) -> dict:
    runner.open_next(external_inputs=_external_scan_ref())
    try:
        runner.complete_active({"output/intake-packet.json": '{"invoice_id":"INV-2026-104","supplier":"SUP-42","gross_eur":"1480.00","duplicate":false}\n', "output/close-summary.md": "Not duplicate.\n"}, "check")
    except ValueError as reason:
        runner.hold_active({"output/intake-packet.json": json.dumps({"hold": str(reason)}) + "\n"}, trigger=f"Intake prerequisite hold: {reason}")
        return runner.progress()

    runner.open_next()
    try:
        runner.complete_active({"output/voucher-draft.json": '{"invoice_id":"INV-2026-104","supplier":"SUP-42","cost_center":"CC-100","gross_eur":"1480.00"}\n', "output/check-report.md": "Round 1: CC-100 needs project tag.\n"}, "submit")
    except ValueError as reason:
        runner.hold_active({"output/check-report.md": f"Hold: {reason}\n"}, trigger=f"Reconcile submitted invoice header: {reason}")
        return runner.progress()

    decide_1 = runner.open_next()
    try:
        runner.complete_active({"output/approval-decision.md": _decision_markdown(decide_1, "rejected", "Add project tag PRJ-7 on CC-100.", disposition="return-for-correction")}, "rejected", approval={"by": APPROVER_ROLE, "at": decide_1["status_since"]})
    except ValueError as reason:
        runner.hold_active({"output/approval-decision.md": f"Hold: {reason}\n"}, trigger=f"Authorized finance decision required: {reason}")
        return runner.progress()
    disp = _decision_disposition((runner.case_dir / "decide/001/output/approval-decision.md").read_text(encoding="utf-8"))
    runner.open_next()
    if disp == "rejected":
        runner.complete_active({"output/rejection-routing.md": "Terminally rejected.\n"}, "rejected")
        return runner.progress()
    runner.complete_active({"output/rejection-routing.md": "Return to check.\n"}, "return-for-correction")

    runner.open_next(extra_sources=[_commit_coding_adjustment(runner.root)])
    try:
        runner.complete_active({"output/voucher-draft.json": '{"invoice_id":"INV-2026-104","supplier":"SUP-42","cost_center":"CC-100","project":"PRJ-7","gross_eur":"1480.00"}\n', "output/check-report.md": "Round 2: PRJ-7 verified.\n"}, "submit")
    except ValueError as reason:
        runner.hold_active({"output/check-report.md": f"Hold: {reason}\n"}, trigger=f"Coding adjustment hold: {reason}")
        return runner.progress()

    decide_2 = runner.open_next()
    try:
        runner.complete_active({"output/approval-decision.md": _decision_markdown(decide_2, "approved", "Project tag PRJ-7 and totals verified.")}, "approved", approval={"by": APPROVER_ROLE, "at": decide_2["status_since"]})
    except ValueError as reason:
        runner.hold_active({"output/approval-decision.md": f"Hold: {reason}\n"}, trigger=f"Authorized finance approval required: {reason}")
        return runner.progress()

    match_entry = runner.open_next()
    v_ref = next(r for r in match_entry["read"] if r.get("input") == "material/voucher-draft.json")
    s_ref = next(r for r in match_entry["read"] if r.get("input") == "records/invoices/inv-2026-104/tax-receipt.pdf")
    voucher_data = json.loads((runner.root / v_ref["path"]).read_text(encoding="utf-8"))
    try:
        parsed_src = _parse_tax_receipt(_read_git_blob(runner.root, s_ref))
        if any(parsed_src[k] != voucher_data.get(k) for k in ("invoice_id", "supplier", "gross_eur")):
            raise ValueError("source tax-receipt disagrees with approved voucher")
    except ValueError as reason:
        runner.hold_active({"output/matched-receipt.json": json.dumps({"receipt_matched": False, "reason": str(reason)}) + "\n"}, trigger="Corrected formal tax receipt from supplier")
        return runner.progress()

    runner.complete_active({"output/matched-receipt.json": json.dumps({"receipt_matched": True, **parsed_src}) + "\n"}, "matched")
    runner.open_next()
    try:
        runner.complete_active(
            {
                "output/ledger-entry.json": '{"posting_id":"GL-2026-881","invoice_id":"INV-2026-104","supplier":"SUP-42","gross_eur":"1480.00"}\n',
                "output/close-summary.md": "Settled under GL-2026-881.\n",
            },
            "booked",
        )
    except ValueError as reason:
        runner.hold_active({"output/close-summary.md": f"Hold: {reason}\n"}, trigger=f"Ledger posting reconciliation hold: {reason}")
        return runner.progress()
    runner.open_next()
    runner.complete_active({"output/case-closed.md": "Closed after GL-2026-881.\n"}, "settled")
    return runner.progress()


def test_regrouping_with_and_without_phases_changes_tree_oid_only(tmp_path: Path) -> None:
    """Phase regrouping changes only the tree OID while keeping execution, multi-commit audit trail, retry bindings, and settlement identical."""
    grouped_root, grouped_oid = build_ap_workspace(tmp_path / "grouped", with_phases=True)
    flat_root, flat_oid = build_ap_workspace(tmp_path / "ungrouped", with_phases=False)
    assert grouped_oid != flat_oid

    grouped_runner, flat_runner = APCaseRunner(grouped_root, grouped_oid), APCaseRunner(flat_root, flat_oid)
    grouped_prog, flat_prog = _run_full_loop_settlement(grouped_runner), _run_full_loop_settlement(flat_runner)
    assert validate(grouped_root).valid and validate(flat_root).valid and grouped_prog == flat_prog
    assert grouped_prog["end"] == "end:settled" and grouped_prog["achieves_result"] is True
    assert grouped_runner.payment_authorized() is True and flat_runner.payment_authorized() is True
    assert len(git(grouped_root, "log", "--format=%H", "--", "cases/inv-2026-104/CONTEXT.md").splitlines()) >= 10

    entries = grouped_runner.entries()
    assert entries[1]["read"] != entries[4]["read"]
    retry_paths = [r.get("path") for r in entries[4]["read"]]
    assert "cases/inv-2026-104/decide/001/output/approval-decision.md" in retry_paths
    assert "records/invoices/inv-2026-104/coding-adjustment.json" in retry_paths
    assert case_model(grouped_runner.case_dir / "CONTEXT.md")["issues"] == []
    assert site_model(grouped_root, cases=["inv-2026-104"])["v-inv-2026-104.html"]["issues"] == []


@pytest.mark.parametrize(("label", "tampered_receipt"), [
    ("wrong-id", "Invoice: INV-OTHER\nSupplier: SUP-42\nGross-EUR: 1480.00\n"),
    ("wrong-supplier", "Invoice: INV-2026-104\nSupplier: SUP-OTHER\nGross-EUR: 1480.00\n"),
    ("wrong-amount", "Invoice: INV-2026-104\nSupplier: SUP-42\nGross-EUR: 7.00\n"),
    ("unreadable-prose", "Synthetic tax receipt for INV-OTHER, supplier SUP-OTHER, gross EUR 7.00.\n"),
])
def test_s6_source_receipt_mismatch_and_unreadable_controls_hold_and_deny_payment(tmp_path: Path, label: str, tampered_receipt: str) -> None:
    """S6: varying source receipt ID, supplier, or amount singly (or unreadable text) holds booking and denies payment even with equal generated JSON."""
    root, revision = build_ap_workspace(tmp_path / label)
    (root / "records/invoices/inv-2026-104/tax-receipt.pdf").write_text(tampered_receipt, encoding="utf-8")
    git(root, "add", "records/invoices/inv-2026-104/tax-receipt.pdf")
    git(root, "commit", "-qm", f"tamper receipt: {label}")

    runner = APCaseRunner(root, revision)
    held_prog = _run_full_loop_settlement(runner)
    assert held_prog["status"] == "waiting" and held_prog["end"] is None
    assert validate(root).valid and runner.payment_authorized() is False

    meta = read_context(runner.case_dir / "CONTEXT.md")
    meta["attempts"][-1].pop("resume", None)
    meta["attempts"][-1]["status"] = "active"
    write_context(runner.case_dir / "CONTEXT.md", meta, "# Case\n")
    plausible_json = '{"receipt_matched":true,"invoice_id":"INV-2026-104","supplier":"SUP-42","gross_eur":"1480.00"}\n'
    with pytest.raises(ValueError):
        runner.complete_active({"output/matched-receipt.json": plausible_json}, "matched")

    m_out = runner.case_dir / "match-receipt/001/output/matched-receipt.json"
    m_out.write_text(plausible_json, encoding="utf-8")
    b_dir, c_dir = runner.case_dir / "book/001/output", runner.case_dir / "close/001/output"
    b_dir.mkdir(parents=True, exist_ok=True)
    c_dir.mkdir(parents=True, exist_ok=True)
    (b_dir / "ledger-entry.json").write_text(
        '{"posting_id":"GL-1","invoice_id":"INV-2026-104","supplier":"SUP-42","gross_eur":"1480.00"}\n',
        encoding="utf-8",
    )
    (b_dir / "close-summary.md").write_text("Booked.\n", encoding="utf-8")
    (c_dir / "case-closed.md").write_text("Closed.\n", encoding="utf-8")

    v_ref = next(r for r in meta["attempts"][-1]["read"] if r.get("input") == "material/voucher-draft.json")
    d_ref = next(r for r in meta["attempts"][-1]["read"] if r.get("input") == "material/approval-decision.md")
    m_w = file_references(root, [m_out.relative_to(root).as_posix()])
    b_w = file_references(root, [(b_dir / "ledger-entry.json").relative_to(root).as_posix(), (b_dir / "close-summary.md").relative_to(root).as_posix()])
    c_w = file_references(root, [(c_dir / "case-closed.md").relative_to(root).as_posix()])
    meta["attempts"][-1].update(status="completed", selected_route="matched", written=m_w)
    meta["attempts"].extend([
        {"step_ref": "step:book", "number": 1, "status": "completed", "status_since": "2026-12-30T11:00:00+01:00", "selected_route": "booked", "read": [v_ref, d_ref, {"input": "material/matched-receipt.json", **m_w[0]}], "written": b_w},
        {"step_ref": "step:close", "number": 1, "status": "completed", "status_since": "2026-12-30T11:05:00+01:00", "selected_route": "settled", "read": [{"input": "material/close-summary.md", **next(w for w in b_w if w["path"].endswith("close-summary.md"))}], "written": c_w},
    ])
    write_context(runner.case_dir / "CONTEXT.md", meta, "# Case\n")
    assert validate(root).valid and runner.progress()["end"] == "end:settled" and runner.payment_authorized() is False


def test_s6_retry_adjustment_disposition_signer_and_intake_controls(tmp_path: Path) -> None:
    """S6 + P5: missing/conflicting adjustment, reused voucher, terminal rejection, wrong signer/policy conflict, wrong amount/posting, seen invoice, or inactive supplier deny payment."""
    for kind in ("missing_adj", "conflict_adj", "uncorrected", "terminal_rej", "wrong_signer", "late_approval", "stale_approval", "policy_conflict", "unauthorized_policy", "second_role_policy", "wrong_sub_amount", "inactive_sup", "already_seen", "wrong_posting"):
        root, revision = build_ap_workspace(tmp_path / kind)
        if kind == "wrong_sub_amount":
            sub_f = root / "records/invoices/inv-2026-104/submission.json"
            sub_f.write_text(sub_f.read_text(encoding="utf-8").replace("1480.00", "7.00"), encoding="utf-8")
            git(root, "add", "."); git(root, "commit", "-qm", kind)
        elif kind == "inactive_sup":
            led_f = root / "records/vendors/active/vendor-ledger.json"
            led_f.write_text(led_f.read_text(encoding="utf-8").replace("active", "inactive"), encoding="utf-8")
            git(root, "add", "."); git(root, "commit", "-qm", kind)
        elif kind == "already_seen":
            led_f = root / "records/vendors/active/vendor-ledger.json"
            led_f.write_text(led_f.read_text(encoding="utf-8").replace('["INV-2026-099"]', '["INV-2026-099","INV-2026-104"]'), encoding="utf-8")
            git(root, "add", "."); git(root, "commit", "-qm", kind)
        elif kind == "policy_conflict":
            pol_f = root / "foundations/ap-policy.md"
            pol_f.write_text(pol_f.read_text(encoding="utf-8").replace("human:approver", "human:finance-director"), encoding="utf-8")
            git(root, "add", "."); git(root, "commit", "-qm", kind)
        elif kind == "unauthorized_policy":
            pol_f = root / "foundations/ap-policy.md"
            pol_f.write_text(pol_f.read_text(encoding="utf-8").replace("authorized finance approver", "unauthorized finance approver"), encoding="utf-8")
            git(root, "add", "."); git(root, "commit", "-qm", kind)
        elif kind == "second_role_policy":
            pol_f = root / "foundations/ap-policy.md"
            pol_f.write_text(pol_f.read_text(encoding="utf-8").replace("finance approver `human:approver`", "finance approver `human:approver` and `human:finance-director`"), encoding="utf-8")
            git(root, "add", "."); git(root, "commit", "-qm", kind)
        elif kind == "conflict_adj":
            rel = _commit_coding_adjustment(root)
            (root / rel).write_text('{"invoice_id":"INV-OTHER","project":"PRJ-OTHER"}\n', encoding="utf-8")
            git(root, "add", rel); git(root, "commit", "-qm", kind)

        runner = APCaseRunner(root, revision)
        if kind == "missing_adj":
            orig_open = runner.open_next
            runner.open_next = lambda **kw: (kw.pop("extra_sources", None), orig_open(**kw))[1]  # type: ignore[method-assign]
        elif kind in ("uncorrected", "terminal_rej", "wrong_signer", "late_approval", "stale_approval", "wrong_posting"):
            orig_close = runner.complete_active

            def wrap_close(outputs: dict[str, str], route: str, _orig=orig_close, _r=runner, _k=kind, **kw: object) -> dict:
                if _k == "uncorrected" and route == "submit" and len(_r.entries()) > 2:
                    outputs = {name: (_r.case_dir / "check/001" / name).read_text(encoding="utf-8") for name in outputs}
                elif _k == "terminal_rej" and route == "rejected":
                    outputs = {name: txt.replace("Disposition: return-for-correction", "Disposition: rejected") for name, txt in outputs.items()}
                elif _k == "wrong_signer" and route == "approved":
                    kw["approval"] = {**dict(kw["approval"]), "by": "human:other"}  # type: ignore[arg-type]
                elif _k == "late_approval" and route == "approved":
                    kw["approval"] = {**dict(kw["approval"]), "at": "2026-12-30T10:15:00+01:00"}  # type: ignore[arg-type]
                elif _k == "stale_approval" and route == "approved":
                    kw["approval"] = {**dict(kw["approval"]), "at": _r.entries()[2]["approval"]["at"]}  # type: ignore[arg-type]
                elif _k == "wrong_posting" and route == "booked":
                    outputs = {**outputs, "output/ledger-entry.json": outputs["output/ledger-entry.json"].replace("1480.00", "14800.00")}
                return _orig(outputs, route, **kw)  # type: ignore[arg-type]

            runner.complete_active = wrap_close  # type: ignore[method-assign]

        prog = _run_full_loop_settlement(runner)
        assert validate(root).valid and runner.payment_authorized() is False
        if kind == "terminal_rej":
            assert prog["end"] == "end:rejected" and len(runner.entries()) == 4
        else:
            assert prog["status"] == "waiting" and prog["end"] is None


def test_colocated_steps_missing_receipt_and_phase_transition_boundaries(tmp_path: Path) -> None:
    """Co-located (`system:finance`, `Close`) steps preserve intra-cell dependency; phase transitions invent 0 gates or handoffs."""
    root, revision = build_ap_workspace(tmp_path / "cell-bounds", with_phases=True, include_tax_receipt=False)
    runner = APCaseRunner(root, revision)
    runner.open_next(external_inputs=_external_scan_ref())
    runner.complete_active({"output/intake-packet.json": '{"invoice_id":"INV-2026-104"}\n', "output/close-summary.md": "ok\n"}, "check")
    check_entry = runner.open_next()
    assert "approval" not in check_entry and runner.steps["step:check"].get("gate") is None
    runner.complete_active({"output/voucher-draft.json": '{"invoice_id":"INV-2026-104","supplier":"SUP-42","gross_eur":"1480.00"}\n', "output/check-report.md": "Checked.\n"}, "submit")
    decide = runner.open_next()
    runner.complete_active({"output/approval-decision.md": _decision_markdown(decide, "approved", "Subject to formal receipt.")}, "approved", approval=APPROVER_GRANT)

    with pytest.raises(ValueError, match="missing required workspace prerequisite records/invoices/inv-2026-104/tax-receipt.pdf"):
        runner.open_next()
    assert runner.payment_authorized() is False and validate(root).valid

    page = _case_page(runner.case_dir / "CONTEXT.md")
    finance_row = next(r for r in page["matrix"]["rows"] if r["owner"] == "system:finance")
    close_cell = next(c for c in finance_row["cells"] if c["phase"] == "Close")
    assert [s["id"] for s in close_cell["steps"]] == ["step:match-receipt", "step:book"]
    intra = next(h for h in close_cell["steps"][1]["incoming_handoffs"] if h["from_step"] == "step:match-receipt")
    assert intra["output"] == "output/matched-receipt.json" and intra["input"] == "material/matched-receipt.json"
    rendered_en = text_content(render_page(tmp_path, write.page_html({**page, "language": "en"}))["head"])
    assert "Declared output-to-input dependency: match-receipt (matched: output/matched-receipt.json → material/matched-receipt.json)" in rendered_en

    no_ho = tmp_path / "no-handoff"
    write_context(no_ho / "CONTEXT.md", {"type": "process", "id": "process:no-handoff", "result": {"summary": "Note", "metric": "time", "acceptance": ["done"]}, "entry_ref": "step:first"}, "# No handoff\n")
    write_context(no_ho / "01-first/CONTEXT.md", {"type": "step", "id": "step:first", "owner": "agent:ap", "phase": "Phase A", "inputs": ["records/in.md"], "outputs": ["output/a.md"], "check": "ok", "routes": {"next": "step:second"}},
                  "# First\n\n```markdown\nOn route `next`: `output/a.md -> step:second:material/in.md`.\n```\n\n<!-- On route `next`: `output/a.md -> step:second:material/in.md`. -->\n")
    write_context(no_ho / "02-second/CONTEXT.md", {"type": "step", "id": "step:second", "owner": "agent:ap", "phase": "Phase B", "inputs": ["records/in.md"], "outputs": ["output/b.md"], "check": "ok", "routes": {"done": "end:done"}}, "# Second\n")
    no_ho_page = _process_page(no_ho)
    assert no_ho_page["issues"] == [] and no_ho_page["matrix"]["handoffs"] == []

    proc_page = _process_page(root / "processes/vendor-invoice")
    assert [item["kind"] for item in next(n for n in proc_page["nodes"] if n["id"] == "step:intake")["execution"]] == ["agent", "deterministic"]
    decide_file = root / "processes/vendor-invoice/03-decide/CONTEXT.md"
    write_context(decide_file, {**read_context(decide_file), "owner": "system:finance"}, "# Decide\n")
    assert "process.gate" in {i.code for i in validate(root).issues}


def test_returned_draft_between_state_fresh_binding_and_rejection_gate(tmp_path: Path) -> None:
    """Between 2nd submission and 2nd review displays `next (derived)`, refuses stale Round-1 draft, and enforces L-1 rejection fields."""
    root, revision = build_ap_workspace(tmp_path / "between-check")
    runner = APCaseRunner(root, revision)
    runner.open_next(external_inputs=_external_scan_ref())
    runner.complete_active({"output/intake-packet.json": '{"invoice_id":"INV-2026-104"}\n', "output/close-summary.md": "ok\n"}, "check")
    runner.open_next()
    runner.complete_active({"output/voucher-draft.json": '{"round":1,"invoice_id":"INV-2026-104","supplier":"SUP-42","gross_eur":"1480.00"}\n', "output/check-report.md": "Round 1.\n"}, "submit")
    decide_1 = runner.open_next()

    for bad_doc, err in [
        ("Outcome: rejected\nRationale: Bad.\n", "bound check-report sha256"),
        (_decision_markdown(decide_1, "approved", "Mismatch."), "exact chosen outcome"),
        (_decision_markdown(decide_1, "rejected", "   ", disposition="return-for-correction"), "non-empty rationale"),
        (_decision_markdown(decide_1, "rejected", "<!-- enter reason -->", disposition="return-for-correction"), "non-empty rationale"),
        (_decision_markdown(decide_1, "rejected", "Missing disposition.") + "<!--\nDisposition: return-for-correction\n-->\n", "Disposition"),
        (_decision_markdown(decide_1, "rejected", "Missing disposition."), "Disposition"),
    ]:
        with pytest.raises(ValueError, match=err):
            runner.complete_active({"output/approval-decision.md": bad_doc}, "rejected", approval=APPROVER_GRANT)

    runner.complete_active({"output/approval-decision.md": _decision_markdown(decide_1, "rejected", "Missing PRJ-7.", disposition="return-for-correction")}, "rejected", approval=APPROVER_GRANT)
    runner.open_next()
    with pytest.raises(ValueError, match="contradicts recorded disposition"):
        runner.complete_active({"output/rejection-routing.md": "Wrongly terminate.\n"}, "rejected")
    runner.complete_active({"output/rejection-routing.md": "Return to check.\n"}, "return-for-correction")
    runner.open_next(extra_sources=[_commit_coding_adjustment(root)])
    runner.complete_active({"output/voucher-draft.json": '{"round":2,"invoice_id":"INV-2026-104","supplier":"SUP-42","project":"PRJ-7","gross_eur":"1480.00"}\n', "output/check-report.md": "Round 2.\n"}, "submit")

    prog = runner.progress()
    assert prog["status"] == "between" and prog["step"] == "step:decide" and prog["number"] is None
    page = _case_page(runner.case_dir / "CONTEXT.md")
    en_text = text_content(render_page(tmp_path, write.page_html({**page, "language": "en"}))["head"])
    de_text = text_content(render_page(tmp_path, write.page_html({**page, "language": "de"}))["head"])
    assert "next (derived)" in en_text and "ready" not in en_text.lower() and "als Nächstes (abgeleitet)" in de_text

    with pytest.raises(ValueError, match="external_inputs cannot override declared internal handoff slots"):
        runner.open_next(external_inputs={"material/voucher-draft.json": {"store": "invoice-archive", "key": "x", "sha256": ARCHIVE_DIGEST}})
    stale_v1 = runner.case_dir / "check/001/output/voucher-draft.json"
    with pytest.raises(ValueError, match="stale or mismatched producer input"):
        runner.open_next(override_producer_refs={"material/voucher-draft.json": {"path": "cases/inv-2026-104/check/001/output/voucher-draft.json", "sha256": _digest_bytes(stale_v1.read_bytes())}})

    decide_2 = runner.open_next()
    assert {r["input"]: r["path"] for r in decide_2["read"]} == {
        "material/voucher-draft.json": "cases/inv-2026-104/check/002/output/voucher-draft.json",
        "material/check-report.md": "cases/inv-2026-104/check/002/output/check-report.md",
    }
    runner.complete_active({"output/approval-decision.md": _decision_markdown(decide_2, "rejected", "Surcharge declined.", disposition="rejected")}, "rejected", approval={**APPROVER_GRANT, "at": decide_2["status_since"]})
    runner.open_next()
    runner.complete_active({"output/rejection-routing.md": "Terminally rejected.\n"}, "rejected")
    assert validate(root).valid and runner.progress()["end"] == "end:rejected" and runner.progress()["achieves_result"] is False and runner.payment_authorized() is False


def test_early_close_loop_matrix_dom_and_tamper_controls(tmp_path: Path) -> None:
    """Matrix preserves `Decide` before `Close`, trailing `None` lane, repeated attempts, German `<noscript>` localization, and tamper denial."""
    root, revision = build_ap_workspace(tmp_path / "matrix-dom", with_phases=True, prefixed=True)
    proc_page = _process_page(root / "processes/vendor-invoice")
    steps_by_id = {n["id"]: n["meta"] for n in proc_page["nodes"] if n["kind"] == "step"}
    bfs_order, queue = [], deque(["step:intake"])
    while queue:
        if (cur := queue.popleft()) not in bfs_order:
            bfs_order.append(cur)
            queue.extend(t for t in steps_by_id[cur]["routes"].values() if t in steps_by_id)
    bfs_phases = list(dict.fromkeys(steps_by_id[s]["phase"] for s in bfs_order))
    assert bfs_phases.index("Close") < bfs_phases.index("Decide")
    assert proc_page["matrix"]["phases"] == ["Receive", "Check", "Decide", "Close"]
    assert proc_page["matrix"]["owners"] == ["agent:ap", APPROVER_ROLE, "system:finance", None]

    early = APCaseRunner(root, revision, slug="inv-duplicate")
    early.open_next(external_inputs=_external_scan_ref())
    early.complete_active({"output/intake-packet.json": '{"duplicate":true}\n', "output/close-summary.md": "Duplicate.\n"}, "duplicate")
    early.open_next()
    early.complete_active({"output/case-closed.md": "Closed duplicate.\n"}, "closed-duplicate")
    early_page = _case_page(early.case_dir / "CONTEXT.md")
    phase_by_step = {s["id"]: (s["execution_phase"], len(s["attempts"])) for r in early_page["matrix"]["rows"] for c in r["cells"] for s in c["steps"]}
    assert phase_by_step["step:intake"] == ("done", 1) and phase_by_step["step:close"] == ("done", 1)
    assert phase_by_step["step:decide"] == ("future", 0) and phase_by_step["step:book"] == ("future", 0)

    loop_case = APCaseRunner(root, revision, slug="inv-loop")
    _run_full_loop_settlement(loop_case)
    loop_page = _case_page(loop_case.case_dir / "CONTEXT.md")
    en_html, de_html = write.page_html({**loop_page, "language": "en"}), write.page_html({**loop_page, "language": "de"})
    en_head, de_head = text_content(render_page(tmp_path, en_html)["head"]), text_content(render_page(tmp_path, de_html)["head"])

    assert "#2 · Attempt 1 · done, route “submit”" in en_head and "#5 · Attempt 2 · done, route “submit”" in en_head
    assert "#3 · Attempt 1 · done, route “rejected”" in en_head and "#6 · Attempt 2 · done, route “approved”" in en_head
    assert "#2 · Versuch 1 · erledigt, Route „submit“" in de_head
    assert "External store reference (bytes not checked by Core): invoice-archive:2026/inv-104.pdf" in en_head
    assert "Externe Ablagereferenz (Bytes nicht von Core geprüft): invoice-archive:2026/inv-104.pdf" in de_head

    de_noscript = de_html.split("<noscript>", 1)[1].split("</noscript>", 1)[0]
    assert all(tok not in de_noscript for tok in ("(current)", "(done)", "(waiting)", "(future)", "(looped)"))
    step_sheet_de = text_content(render_page(tmp_path, de_html, "#step:intake")["sheet"])
    assert "Ausführungagent:ap" in step_sheet_de and "PhaseReceive" in step_sheet_de

    voucher_v2 = loop_case.case_dir / "check/002/output/voucher-draft.json"
    orig_bytes = voucher_v2.read_bytes()
    voucher_v2.write_bytes(orig_bytes.replace(b'"1480.00"', b'"9480.00"'))
    assert loop_case.payment_authorized() is False
    voucher_v2.write_bytes(orig_bytes)
    assert loop_case.payment_authorized() is True

    loop_ctx = loop_case.case_dir / "CONTEXT.md"
    orig_meta, loop_body = load_frontmatter_and_body(loop_ctx)
    late_meta = json.loads(json.dumps(orig_meta))
    late_meta["attempts"][5]["approval"]["at"] = "2026-12-30T10:15:00+01:00"
    late_meta["attempts"][5]["status_since"] = "2026-12-30T10:15:00+01:00"
    write_context(loop_ctx, late_meta, loop_body)
    assert validate(root).valid and loop_case.payment_authorized() is False
    utc_equal_meta = json.loads(json.dumps(orig_meta))
    utc_equal_meta["attempts"][5]["approval"]["at"] = "2026-12-30T09:04:00+00:00"
    write_context(loop_ctx, utc_equal_meta, loop_body)
    assert validate(root).valid and loop_case.payment_authorized() is True
    stale_check_meta = json.loads(json.dumps(orig_meta))
    stale_check_meta["attempts"][5]["approval"]["at"] = "2026-12-30T10:02:00+01:00"
    write_context(loop_ctx, stale_check_meta, loop_body)
    assert validate(root).valid and loop_case.payment_authorized() is False

    dec_v2 = loop_case.case_dir / "decide/002/output/approval-decision.md"
    orig_dec_bytes = dec_v2.read_bytes()
    rep_v2_sha = orig_meta["attempts"][4]["written"][1]["sha256"]
    for bad_dec in (
        f"Pending review.\n<!--\nCheck report: {rep_v2_sha}\nOutcome: approved\nRationale: Confirmed.\n-->\n",
        f"# Approval Decision\n\nCheck report: {rep_v2_sha}\nOutcome: approved\nRationale: <!-- enter reason -->\n",
    ):
        dec_v2.write_text(bad_dec, encoding="utf-8")
        bad_sha = _digest_bytes(dec_v2.read_bytes())
        tampered_dec_meta = json.loads(json.dumps(orig_meta))
        tampered_dec_meta["attempts"][5]["written"][0]["sha256"] = bad_sha
        for dep_idx in (6, 7):
            for r_item in tampered_dec_meta["attempts"][dep_idx]["read"]:
                if r_item.get("input") == "material/approval-decision.md":
                    r_item["sha256"] = bad_sha
        write_context(loop_ctx, tampered_dec_meta, loop_body)
        assert validate(root).valid and loop_case.payment_authorized() is False
    dec_v2.write_bytes(orig_dec_bytes)
    write_context(loop_ctx, orig_meta, loop_body)
    assert loop_case.payment_authorized() is True


@pytest.mark.parametrize("bad_phase", ["", "   ", "Line1\nLine2", "Null\x00Byte", 42, ["Receive"]])
def test_nested_layout_slug_and_phase_schema_diagnostics(tmp_path: Path, bad_phase: object) -> None:
    """Rejects obsolete 3-level definitions (`structure.level`), two-digit post-prefix slugs (`structure.slug`), and invalid `phase` values."""
    en_tpl = (ROOT / "02_protocol/templates/step.md").read_text(encoding="utf-8")
    de_tpl = (ROOT / "02_protocol/templates/de/step.md").read_text(encoding="utf-8")
    assert "check report" in en_tpl.lower() and "rationale" in en_tpl.lower()
    assert f"sha256: {sha256(en_tpl.encode('utf-8')).hexdigest()} -->" in de_tpl

    nested_ws = init_workspace(tmp_path / f"nested-{type(bad_phase).__name__}")
    proc = nested_ws / "processes/legacy"
    write_context(proc / "CONTEXT.md", {"type": "process", "id": "process:legacy", "result": {"summary": "Out", "metric": "k", "acceptance": ["a"]}, "entry_ref": "step:start"}, "# Legacy\n")
    write_context(proc / "group/start/CONTEXT.md", {"type": "step", "id": "step:start", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": {"done": "end:done"}}, "# Start\n")
    rep = validate(nested_ws)
    assert not rep.valid and any(i.code == "structure.level" and "group" in i.path for i in rep.issues)

    slug_proc = tmp_path / f"slug-{hash(str(bad_phase))}"
    write_context(slug_proc / "CONTEXT.md", {"type": "process", "id": "process:slug-check", "result": {"summary": "Out", "metric": "k", "acceptance": ["a"]}, "entry_ref": "step:start"}, "# Slug\n")
    write_context(slug_proc / "start/CONTEXT.md", {"type": "step", "id": "step:start", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": {"next": "step:24-check"}}, "# Start\n")
    write_context(slug_proc / "01-24-check/CONTEXT.md", {"type": "step", "id": "step:24-check", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": {"done": "end:done"}}, "# Two-digit\n")
    assert any(i.code in {"structure.slug", "structure.level"} for i in validate(slug_proc).issues)

    phase_proc = tmp_path / f"phase-{hash(repr(bad_phase))}"
    write_context(phase_proc / "CONTEXT.md", {"type": "process", "id": "process:phase-check", "result": {"summary": "Out", "metric": "k", "acceptance": ["a"]}, "entry_ref": "step:start"}, "# Phase\n")
    write_context(phase_proc / "start/CONTEXT.md", {"type": "step", "id": "step:start", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": {"done": "end:done"}}, "# Start\n")
    raw = (phase_proc / "start/CONTEXT.md").read_text(encoding="utf-8")
    (phase_proc / "start/CONTEXT.md").write_text(raw.replace("id: step:start\n", f"id: step:start\nphase: {json.dumps(bad_phase)}\n", 1), encoding="utf-8")
    assert "schema.invalid" in {i["code"] for i in _process_page(phase_proc)["issues"]}


def test_pin_mismatch_cutover_and_historical_predecessor_migration(tmp_path: Path) -> None:
    """Verify P3 `binding.protocol_mismatch`, strict `v0.14` foreign-case refusal, diagnostic `--preview-pin`, same-line multi-revision continuity, and duplicate IDs."""
    for pin_value in ("v0.13.1", "v9.9.9", None):
        ws = init_workspace(tmp_path / f"pin-{pin_value}")
        meta = read_context(ws / "CONTEXT.md")
        meta.pop("protocol", None) if pin_value is None else meta.update(protocol=pin_value)
        write_context(ws / "CONTEXT.md", meta, "Working language: en\n")

        buf = StringIO()
        with redirect_stdout(buf), redirect_stderr(StringIO()):
            rc = cli_main(["validate", "--json", str(ws)])
        payload = json.loads(buf.getvalue())
        assert rc == 1 and payload["valid"] is False and validate(ws).valid is False
        if pin_value is not None:
            assert payload["workspace_judged"] is False and "binding.protocol_mismatch" in {i["code"] for i in payload["issues"]}
            preview_rep = validate(ws, preview_pin=True)
            assert preview_rep.preview_pin is True and preview_rep.superseded == ()
            with redirect_stdout(StringIO()):
                assert cli_main(["validate", "--preview-pin", str(ws)]) == 0

    with redirect_stderr(StringIO()), pytest.raises(SystemExit) as exc:
        cli_main(["validate", "--require-judged", str(tmp_path / "pin-v9.9.9")])
    assert exc.value.code == 2

    # Strict single-grammar v0.14 cutover: retired `vorgaenge/` fails validation even when closed, and never sets `superseded`.
    ws, rev = build_ap_workspace(tmp_path / "cutover-ws")
    write_context(
        ws / "vorgaenge/legacy-closed/CONTEXT.md",
        {"type": "vorgang", "protocol": "v0.13.1", "id": "vorgang:legacy-closed", "hauptprozess_revision": f"git-tree:{rev}", "laufpfad": [{"arbeitsschritt_ref": "arbeitsschritt:close", "nummer": 1, "status": "abgebrochen"}]},
        "# Closed legacy case\n",
    )
    closed_rep = validate(ws)
    assert not closed_rep.valid and closed_rep.superseded == () and bool(closed_rep.issues)
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        assert cli_main(["validate", str(ws)]) == 1

    shared_gelesen = [{"eingabe": "records/invoices/inv-2026-104/submission.json", "sha256": ARCHIVE_DIGEST}]
    alias_yaml = yaml.safe_dump(
        {
            "type": "vorgang", "protocol": "v0.13.1", "id": "vorgang:legacy-open-wait", "hauptprozess_revision": f"git-tree:{rev}",
            "laufpfad": [
                {"arbeitsschritt_ref": "arbeitsschritt:check", "nummer": 1, "status": "abgeschlossen", "gewaehlte_route": "submit", "gelesen": shared_gelesen},
                {"arbeitsschritt_ref": "arbeitsschritt:decide", "nummer": 1, "status": "wartend", "gelesen": shared_gelesen, "wiedereinstieg": {"ausloeser": "Supplier credit note", "faellig": "2026-12-31T16:00:00+01:00", "continuation_ref": "records/invoices/inv-2026-104/submission.json"}},
            ],
        },
        sort_keys=False, allow_unicode=True,
    )
    assert "*id001" in alias_yaml
    (ws / "vorgaenge/legacy-open-wait").mkdir(parents=True)
    (ws / "vorgaenge/legacy-open-wait/CONTEXT.md").write_text(f"---\n{alias_yaml}---\n\n# Legacy open wait\n", encoding="utf-8")

    open_rep = validate(ws)
    assert not open_rep.valid and open_rep.superseded == () and bool(open_rep.issues)
    assert validate(ws, preview_pin=True).superseded == ()
    with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
        assert cli_main(["validate", str(ws)]) == 1

    # Same-line `v0.14` multi-revision route continuity (`tree_a`: `advance -> step-b` vs HEAD `tree_b`: `advance -> step-c`):
    mig = init_workspace(tmp_path / "pred-mig")
    (mig / "records").mkdir()
    (mig / "records/CONTEXT.md").write_text("## What to load\n\n## Overview\n\n- [in](in.md)\n", encoding="utf-8")
    (mig / "records/in.md").write_text("Payload.\n", encoding="utf-8")
    (mig / "CONTEXT.md").write_text(
        (mig / "CONTEXT.md").read_text(encoding="utf-8")
        + "\nForm: records/ Record Library per item\n[Records](records/CONTEXT.md)\n[Routing](processes/routing-case/CONTEXT.md)\n",
        encoding="utf-8",
    )
    proc_dir = mig / "processes/routing-case"
    write_context(proc_dir / "CONTEXT.md", {"type": "process", "id": "process:routing-case", "result": {"summary": "Routed", "metric": "t", "acceptance": ["ok"]}, "entry_ref": "step:step-a"}, "# Flat\n\n- [A](01-step-a/CONTEXT.md)\n")
    for idx, (s_slug, r_map) in enumerate([("step-a", {"advance": "step:step-b", "alt": "step:step-c"}), ("step-b", {"done": "end:b"}), ("step-c", {"done": "end:c"})], 1):
        write_context(proc_dir / f"{idx:02d}-{s_slug}/CONTEXT.md", {"type": "step", "id": f"step:{s_slug}", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": r_map}, f"# {s_slug}\n")
    git(mig, "init", "-b", "main")
    git(mig, "config", "user.email", "m@example.invalid")
    git(mig, "config", "user.name", "Migration")
    git(mig, "config", "commit.gpgsign", "false")
    git(mig, "add", ".")
    git(mig, "commit", "-qm", "v0.14.0 process revision A")
    tree_a = git(mig, "rev-parse", "HEAD:processes/routing-case")

    write_context(proc_dir / "01-step-a/CONTEXT.md", {"type": "step", "id": "step:step-a", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": {"advance": "step:step-c", "manual": "step:step-b"}}, "# step-a\n")
    git(mig, "add", ".")
    git(mig, "commit", "-qm", "v0.14.0 process revision B")
    tree_b = git(mig, "rev-parse", "HEAD:processes/routing-case")
    assert tree_a != tree_b
    in_ref = [dict(file_references(mig, ["records/in.md"])[0], input="records/in.md", revision="git-commit:" + git(mig, "rev-parse", "HEAD"))]

    prior_out_dir = mig / "cases/prior-case/step-a/001/output"
    prior_out_dir.mkdir(parents=True)
    (prior_out_dir / "out.md").write_text("Prior step-a output.\n", encoding="utf-8")
    prior_written = file_references(mig, ["cases/prior-case/step-a/001/output/out.md"])
    write_context(
        mig / "cases/prior-case/CONTEXT.md",
        {"type": "case", "protocol": PIN, "id": "case:prior-case", "process_revision": f"git-tree:{tree_a}", "attempts": [{"step_ref": "step:step-a", "number": 1, "status": "completed", "status_since": "2026-12-30T11:00:00+01:00", "selected_route": "advance", "read": in_ref, "written": prior_written}]},
        "# Prior v0.14 case\n",
    )

    # Foreign `vorgaenge/...` predecessor edge is rejected even with no `vorgaenge/` directory on disk.
    (mig / "cases/foreign-pred/step-b/001/output").mkdir(parents=True)
    write_context(mig / "cases/foreign-pred/CONTEXT.md", {"type": "case", "protocol": PIN, "id": "case:foreign-pred", "predecessor": "vorgaenge/old-case/CONTEXT.md", "process_revision": f"git-tree:{tree_b}", "attempts": [{"step_ref": "step:step-b", "number": 1, "status": "active", "status_since": "2026-12-30T12:00:00+01:00", "read": in_ref}]}, "# Foreign pred\n")
    assert not validate(mig).valid
    shutil.rmtree(mig / "cases/foreign-pred")

    (mig / "cases/wrong-c/step-c/001/output").mkdir(parents=True)
    write_context(mig / "cases/wrong-c/CONTEXT.md", {"type": "case", "protocol": PIN, "id": "case:wrong-c", "predecessor": "cases/prior-case/CONTEXT.md", "process_revision": f"git-tree:{tree_b}", "attempts": [{"step_ref": "step:step-c", "number": 1, "status": "active", "status_since": "2026-12-30T12:00:00+01:00", "read": in_ref}]}, "# Wrong C\n")
    assert any(i.code == "execution.attempt" and "wrong-c" in i.path for i in validate(mig).issues)
    shutil.rmtree(mig / "cases/wrong-c")

    (mig / "cases/right-b/step-b/001/output").mkdir(parents=True)
    write_context(mig / "cases/right-b/CONTEXT.md", {"type": "case", "protocol": "v0.14.1", "id": "case:right-b", "predecessor": "cases/prior-case/CONTEXT.md", "process_revision": f"git-tree:{tree_b}", "attempts": [{"step_ref": "step:step-b", "number": 1, "status": "active", "status_since": "2026-12-30T12:00:00+01:00", "read": in_ref}]}, "# Right B\n")
    git(mig, "add", ".")
    git(mig, "commit", "-qm", "record same-line v0.14 continuation")
    valid_rep = validate(mig)
    assert valid_rep.valid and valid_rep.superseded == ("cases/prior-case/CONTEXT.md",)
    assert case_model(mig / "cases/right-b/CONTEXT.md")["issues"] == []
    assert site_model(mig, cases=["right-b"])["v-right-b.html"]["issues"] == []

    # Incompatible case pins (`v0.15.0` or missing `protocol`) fail validation cleanly.
    for bad_pin in ("v0.15.0", None):
        meta_b = read_context(mig / "cases/right-b/CONTEXT.md")
        meta_b.pop("protocol", None) if bad_pin is None else meta_b.update(protocol=bad_pin)
        write_context(mig / "cases/right-b/CONTEXT.md", meta_b, "# Right B\n")
        bad_rep = validate(mig)
        assert not bad_rep.valid and bad_rep.superseded == ()
    write_context(mig / "cases/right-b/CONTEXT.md", {**read_context(mig / "cases/right-b/CONTEXT.md"), "protocol": PIN}, "# Right B\n")
    assert validate(mig).valid

    # Both folder orderings (`a-fork` before `right-b` and `z-fork` after `right-b`) reject forks with `superseded == ()`.
    for fork_slug in ("a-fork", "z-fork"):
        (mig / "cases" / fork_slug / "step-b/001/output").mkdir(parents=True)
        write_context(mig / "cases" / fork_slug / "CONTEXT.md", {"type": "case", "protocol": PIN, "id": f"case:{fork_slug}", "predecessor": "cases/prior-case/CONTEXT.md", "process_revision": f"git-tree:{tree_b}", "attempts": [{"step_ref": "step:step-b", "number": 1, "status": "active", "status_since": "2026-12-30T12:05:00+01:00", "read": in_ref}]}, "# Fork\n")
        fork_rep = validate(mig)
        assert not fork_rep.valid and fork_rep.superseded == () and any(i.code == "execution.attempt" for i in fork_rep.issues)
        shutil.rmtree(mig / "cases" / fork_slug)

    dup_ws = init_workspace(tmp_path / "dup-proc")
    for folder_name in ("video", "02-video"):
        write_context(dup_ws / "processes" / folder_name / "CONTEXT.md", {"type": "process", "id": "process:video", "result": {"summary": "V", "metric": "t", "acceptance": ["ok"]}, "entry_ref": "step:start"}, "# V\n")
        write_context(dup_ws / "processes" / folder_name / "start/CONTEXT.md", {"type": "step", "id": "step:start", "inputs": ["records/in.md"], "outputs": ["output/out.md"], "check": "ok", "routes": {"done": "end:done"}}, "# S\n")
    git(dup_ws, "init", "-b", "main")
    git(dup_ws, "config", "user.email", "d@example.invalid")
    git(dup_ws, "config", "user.name", "Dup")
    git(dup_ws, "config", "commit.gpgsign", "false")
    git(dup_ws, "add", ".")
    git(dup_ws, "commit", "-qm", "dup")
    assert any(i.code == "structure.duplicate_id" for i in validate(dup_ws).issues)
    assert cli_main(["view", str(dup_ws), "--out", str(tmp_path / "dup-out")]) == 1
