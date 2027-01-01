"""Fix one immutable selection and turn it into page models.

A process is copied first, so Core and the view see the same bytes. A case is
drawn on the Git tree it binds. A workspace is the inventory of every entry under
processes/ and cases/ (plus preserved historical hauptprozesse/ and vorgaenge/ when present),
each its own selection, plus working files from declared Context Maps, Record Libraries and views.
If the inventory, an as-is process file, a record or HEAD changes while the view is generated,
nothing is written. Known limit: a case is validated on live workspace files; its whole folder
must be byte-identical before validation and after reading, but a change undone in between stays
undetected.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from .project import SUBJECT_HEADINGS
from impacts_protocol.generator import WORKSPACE_FOLDERS
from impacts_protocol.io import load_frontmatter, load_frontmatter_and_body
from impacts_protocol.hashing import _has_symlink_component
from impacts_protocol import topology as _topology
from impacts_protocol.topology import (
    NAVIGATION,
    blocks_cases,
    body_lines,
    git_ignored,
    is_ignored,
    parse_form_line,
)
from impacts_protocol.validator import OUTPUT_REF_PATH, SCHEMA_REGISTRY, validate

# Private on purpose: a bound revision must be materialized exactly as the validator does.
from impacts_protocol.validator import _materialize_tree

from . import project
from .read import Unreadable, issue_list, read_case, read_file, read_process

FORMAT = "impacts-view/6"
TREE = re.compile(r"git-tree:([0-9a-f]{40}|[0-9a-f]{64})")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
OUTPUT_TEXT_EXTS = frozenset({".md", ".txt", ".json", ".yaml", ".yml", ".csv"})
OUTPUT_PREVIEW_LIMIT = 12_000
VIEW_LINE = re.compile(r"^View:[ \t]+(.+?)(?:[ \t]+\|[ \t]+(.+?))?[ \t]*$")
BRIDGE_PREFIXES = (
    "reality and service blueprint bridge:",
    "realitäts- und service-blueprint-brücke:",
    "reality and leistungsstückliste bridge:",
    "realitäts- und leistungsstücklisten-brücke:",
)
PROCESS_COLLECTIONS = ("processes",)
CASE_COLLECTIONS = ("cases",)
RETIRED_CORE_COLLECTIONS = ("hauptprozesse", "vorgaenge")


def git(folder: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "--no-replace-objects", "-C", str(folder), *args], capture_output=True, text=True)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def workspace_of(folder: Path) -> Path | None:
    top = git(folder, "rev-parse", "--show-toplevel")
    return Path(top).resolve() if top else None


def kind_of(path: Path) -> str:
    """process, case or workspace, from the selected path and its frontmatter type."""
    path = path.resolve()
    if path.is_file():
        if path.name == "CONTEXT.md" and path.parent.parent.name in CASE_COLLECTIONS:
            return "case"
        raise SystemExit(f"{path}: select a process folder, a workspace folder or cases/<slug>/CONTEXT.md")
    try:
        kind = load_frontmatter(path / "CONTEXT.md").get("type")
    except (OSError, ValueError) as error:
        raise SystemExit(f"{path}: cannot read CONTEXT.md: {error}")
    if kind in ("workspace", "process"):
        return kind
    raise SystemExit(f"{path}: CONTEXT.md type must be workspace or process, found {kind!r}")


def refused(kind: str, selection: dict, issues: list[dict]) -> dict:
    return {"format": FORMAT, "kind": kind, "selection": selection, "issues": issues}


def unreadable(kind: str, selection: dict, path: str, error: Exception) -> dict:
    return refused(kind, selection, [{"code": "view.unreadable", "path": path, "message": str(error)}])


def tree_oid(folder: Path, algorithm: str) -> str:
    """The Git tree id these exact bytes would have, computed without touching any repository."""
    entries = []
    for child in folder.iterdir():
        if child.is_dir():
            if not any(child.iterdir()):
                continue
            entries.append((child.name + "/", "40000", child.name, bytes.fromhex(tree_oid(child, algorithm))))
        else:
            data = child.read_bytes()
            blob = hashlib.new(algorithm, b"blob %d\0" % len(data) + data).digest()
            mode = "100755" if os.stat(child).st_mode & 0o100 else "100644"
            entries.append((child.name, mode, child.name, blob))
    body = b"".join(f"{mode} {name}".encode() + b"\0" + oid for _, mode, name, oid in sorted(entries))
    return hashlib.new(algorithm, b"tree %d\0" % len(body) + body).hexdigest()


@contextmanager
def process_copy(root: Path):
    """Copy only what Core allows in a process tree: folders, CONTEXT.md and symlinks (which Core
    rejects). Any other entry is reported before its payload is copied."""
    with TemporaryDirectory(prefix="impacts-view-") as folder:
        copy, unknown = Path(folder) / root.name, []

        def skip(directory: str, names: list[str]) -> set[str]:
            odd = {n for n in names if n != "CONTEXT.md" and not Path(directory, n).is_symlink()
                   and not Path(directory, n).is_dir()}
            unknown.extend(Path(directory, n).relative_to(root).as_posix() for n in sorted(odd))
            return odd

        shutil.copytree(root, copy, symlinks=True, ignore=skip)
        yield copy, unknown


def digest(nodes: list[dict]) -> str:
    listing = "".join(f"{n['path']}\0{n['sha256']}\n" for n in sorted(nodes, key=lambda n: n["path"]))
    return "sha256:" + hashlib.sha256(listing.encode()).hexdigest()


def process_page(root: Path, algorithm: str | None = None, collection: str | None = None) -> dict:
    """`algorithm` is the workspace's Git object format; given, the page records the tree id of
    the bytes it actually read."""
    selection: dict[str, object] = {
        "process": root.name,
        "folder": root.name,
        "revision": None,
        "case": None,
        "tree": None,
    }
    if collection is not None:
        selection["collection"] = collection
    try:
        with process_copy(root.resolve()) as (copy, unknown):
            if unknown:
                return refused("process", selection, [{"code": "structure.level", "path": p,
                                                       "message": "Unknown process entry"} for p in unknown])
            issues, nodes = read_process(copy, root.name, check_slug=True)
            if algorithm and not issues:
                selection["tree"] = tree_oid(copy, algorithm)
    except (Unreadable, OSError, ValueError) as error:
        return unreadable("process", selection, root.name, error)
    if issues:
        return refused("process", selection, issues)
    rev = digest(nodes)
    project.annotate(nodes, revision=rev)
    selection.update(process=nodes[0]["id"], revision=rev)
    return {"format": FORMAT, "kind": "process", "selection": selection, "issues": [],
            "nodes": nodes, "case": None, "view": None, "stand": project.stand(nodes, None, None),
            "map": project.map_tree(nodes, None, None), "matrix": project.matrix_view(nodes, None, None)}


def case_issues(report, case_rel: str) -> list[dict]:
    """A bad workspace or case root can prevent discovery. Topology is independent."""
    return issue_list([
        issue for issue in report.issues
        if issue.path == case_rel or issue.path.startswith(case_rel + "/") or blocks_cases(issue)
    ])


def process_notes(report, rel: str) -> list[dict]:
    """Navigation findings inside one process folder, such as a broken body link: shown on
    its page as notes; they never refuse it."""
    return issue_list([i for i in report.issues if i.path.startswith(rel + "/") and i.code in NAVIGATION])


def bound_process(workspace: Path, revision: str, cache: dict) -> tuple[list[dict], list[dict]]:
    """A bound tree is immutable; read it once per generation."""
    if revision not in cache:
        with TemporaryDirectory(prefix="impacts-view-") as folder:
            if not _materialize_tree(workspace, TREE.fullmatch(revision).group(1), Path(folder)):
                raise Unreadable(f"cannot read {revision}")
            cache[revision] = read_process(Path(folder), revision, check_slug=False)
            project.annotate(cache[revision][1], revision=revision)
    return cache[revision]


def _peek_case_header(path: Path, workspace: Path) -> tuple[str | None, str | None]:
    """Extract `id` and `protocol` from frontmatter lines without expanding YAML aliases (`S3`)."""
    try:
        if path.is_symlink() or not path.is_file() or _has_symlink_component(path, workspace):
            return None, None
        with path.open("rb") as handle:
            head = handle.read(65536).decode("utf-8-sig", errors="replace")
    except OSError:
        return None, None
    lines = head.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, None
    found_id: str | None = None
    found_proto: str | None = None
    for line in lines[1:200]:
        if line.strip() == "---":
            break
        if found_id is None and (m := re.match(r"^id:[ \t]*['\"]?([^'\"\s#]+)['\"]?[ \t]*$", line)):
            found_id = m.group(1)
        elif found_proto is None and (m := re.match(r"^protocol:[ \t]*['\"]?([^'\"\s#]+)['\"]?[ \t]*$", line)):
            found_proto = m.group(1)
    return found_id, found_proto


def _incomplete_entry(
    path: Path,
    workspace: Path,
    rel_ctx: str,
    fallback_id: str,
    fallback_proto: str | None,
    default_reason: str,
    *,
    superseded: bool = False,
) -> dict[str, object]:
    peek_id, peek_proto = _peek_case_header(path, workspace)
    reason = default_reason
    try:
        if not path.is_symlink() and path.is_file() and not _has_symlink_component(path, workspace):
            read_file(path, rel_ctx)
    except Unreadable as error:
        reason = str(error)
    except (OSError, ValueError, yaml.YAMLError):
        pass
    return {
        "id": peek_id or fallback_id,
        "path": rel_ctx,
        "protocol": peek_proto or fallback_proto,
        "superseded": superseded,
        "reason": reason,
    }


def _read_output_preview(target: Path, case_dir: Path, workspace: Path) -> tuple[str | None, bool, str | None]:
    """Read a bounded UTF-8 text preview from a regular file inside `case_dir`, without symlinks."""
    try:
        if target.is_symlink() or not target.is_file() or _has_symlink_component(target, workspace):
            return None, False, None
        resolved = target.resolve()
        if not resolved.is_relative_to(case_dir.resolve()):
            return None, False, None
        raw = resolved.read_bytes()
        digest_hex = "sha256:" + hashlib.sha256(raw).hexdigest()
        if resolved.suffix.lower() not in OUTPUT_TEXT_EXTS:
            return None, False, digest_hex
        text = raw.decode("utf-8")
        truncated = len(text) > OUTPUT_PREVIEW_LIMIT
        return (text[:OUTPUT_PREVIEW_LIMIT] if truncated else text), truncated, digest_hex
    except (OSError, UnicodeError, RuntimeError):
        return None, False, None


def attempt_outputs(case_dir: Path, workspace: Path, attempts: list[dict]) -> list[list[dict]]:
    """Readable previews for declared `written` outputs and open-attempt drafts (labelled draft=True)."""
    all_outputs: list[list[dict]] = []
    for entry in attempts:
        items: list[dict] = []
        seen: set[str] = set()
        for ref in entry.get("written") or []:
            if not isinstance(ref, dict):
                continue
            rel = ref.get("path")
            if not isinstance(rel, str):
                continue
            seen.add(rel)
            preview, truncated, _ = _read_output_preview(workspace / rel, case_dir, workspace)
            items.append({
                "path": rel,
                "sha256": ref.get("sha256"),
                "draft": False,
                "preview": preview,
                "truncated": truncated,
            })
        if entry.get("status") in ("active", "waiting"):
            step_ref = str(entry.get("step_ref") or "")
            step_slug = step_ref.split(":", 1)[1] if ":" in step_ref else step_ref
            num = entry.get("number")
            if step_slug and isinstance(num, int):
                out_dir = case_dir / step_slug / f"{num:03d}" / "output"
                if out_dir.is_dir() and not out_dir.is_symlink() and not _has_symlink_component(out_dir, workspace):
                    for candidate in sorted(out_dir.rglob("*")):
                        if candidate.is_symlink() or not candidate.is_file():
                            continue
                        rel = candidate.relative_to(workspace).as_posix()
                        if rel in seen:
                            continue
                        seen.add(rel)
                        preview, truncated, digest_hex = _read_output_preview(candidate, case_dir, workspace)
                        items.append({
                            "path": rel,
                            "sha256": digest_hex,
                            "draft": True,
                            "preview": preview,
                            "truncated": truncated,
                        })
        all_outputs.append(items)
    return all_outputs


def case_page(path: Path, workspace: Path, report, before: dict | Exception, cache: dict) -> dict:
    """`report` is Core's validation of `workspace`; `before` is the case folder's state captured before it."""
    case_rel = path.parent.relative_to(workspace).as_posix()
    rel_ctx = f"{case_rel}/CONTEXT.md"
    superseded = rel_ctx in report.superseded
    selection = {"process": None, "revision": None, "case": case_rel}
    skipped = [item for item in report.not_judged if item.path == rel_ctx]
    if not skipped and not report.workspace_judged:
        skipped = [item for item in report.not_judged if item.path == "CONTEXT.md" and not item.reason]
    if skipped:
        item = skipped[0]
        direct_issues = case_issues(report, case_rel)
        return {
            "format": FORMAT,
            "kind": "case",
            "selection": selection,
            "issues": direct_issues,
            "not_judged": {
                "path": item.path,
                "protocol": item.protocol,
                "validator_protocol": item.validator_protocol,
                "message": item.message,
            },
            "incomplete_inventory": _incomplete_entry(
                path,
                workspace,
                rel_ctx,
                case_rel,
                item.protocol if item.path == rel_ctx else None,
                item.message,
                superseded=superseded,
            ),
        }

    def refused_case(issues: list[dict]) -> dict:
        out = refused("case", selection, issues)
        cause = issues[0]
        out["incomplete_inventory"] = _incomplete_entry(
            path, workspace, rel_ctx, case_rel, None,
            f"{cause['path']}: {cause['code']}: {cause['message']}", superseded=superseded,
        )
        return out

    issues = case_issues(report, case_rel)
    if issues:
        return refused_case(issues)
    try:
        if isinstance(before, Exception):
            raise before
        case = read_case(path, rel_ctx)
        upstream_issues = _upstream_producer_issues(report, case["meta"], case_rel, workspace)
        if upstream_issues:
            return refused_case(upstream_issues)
        if before.get("CONTEXT.md") != case["sha256"] or capture(path.parent) != before:
            raise Unreadable(f"{case_rel} changed during generation; generate the view again")
        revision = TREE.fullmatch(str(case["meta"].get("process_revision")))
        if revision is None:
            raise Unreadable("the validated case has no process_revision")
        issues, nodes = bound_process(workspace, revision.group(0), cache)
    except (Unreadable, OSError, ValueError) as error:
        peek_id, peek_proto = _peek_case_header(path, workspace)
        out = unreadable("case", selection, case_rel, error)
        out["incomplete_inventory"] = {
            "id": peek_id or case_rel,
            "path": rel_ctx,
            "protocol": peek_proto,
            "superseded": superseded,
            "reason": str(error),
        }
        return out
    if issues:
        return refused_case(issues)
    selection.update(process=nodes[0]["id"], revision=revision.group(0))
    project.annotate([case])
    entries = project._entries_of(case)
    view = project.phases(nodes, entries, superseded=superseded)
    subject = subject_record(path, workspace, report.top_level_forms)
    view["subject_stage"] = subject["stage"] if subject else "open"
    outputs = attempt_outputs(path.parent, workspace, entries)
    page = {
        "format": FORMAT,
        "kind": "case",
        "selection": selection,
        "issues": [],
        "nodes": nodes,
        "case": case,
        "subject": subject,
        "attempt_phases": [project.PHASE_BY_STATUS[e["status"]] for e in entries],
        "view": view,
        "stand": project.stand(nodes, case, view),
        "map": project.map_tree(nodes, case, view),
        "matrix": project.matrix_view(nodes, case, view),
    }
    if any(outputs):
        page["attempt_outputs"] = outputs
    return page


def _declared_record_units(workspace: Path) -> dict[str, str]:
    """Map normalized top-level Record Library folder names to their declared `per <unit>` noun."""
    context = workspace / "CONTEXT.md"
    units: dict[str, str] = {}
    try:
        if not context.is_file() or context.is_symlink():
            return units
        _, body = load_frontmatter_and_body(context, workspace)
    except (OSError, ValueError, yaml.YAMLError):
        return units
    for line in body_lines(body):
        folder, tok, unit, _ = parse_form_line(line)
        if folder is not None and tok == "Record Library" and unit:
            units.setdefault(_topology._normal(folder), unit)
    return units


_LEADING_FRONTMATTER_RE = re.compile(
    r"\A[ \t]*---[ \t]*\r?\n(?:.*?\r?\n)?[ \t]*---[ \t]*(?:\r?\n|\Z)",
    re.DOTALL,
)


def _strip_leading_frontmatter(text: str) -> str:
    cleaned = text.removeprefix("\ufeff")
    if match := _LEADING_FRONTMATTER_RE.match(cleaned):
        return cleaned[match.end():]
    return cleaned


def _record_sublevels_in_router(router_body: str) -> dict[str, str]:
    """Map `_topology._normal(name)` -> `unit` for `Form: <sub>/ Record Library per <unit>` lines."""
    sublevels: dict[str, str] = {}
    for line in body_lines(_strip_leading_frontmatter(router_body)):
        folder, tok, unit, _ = parse_form_line(line)
        if folder is not None and tok == "Record Library" and unit:
            sublevels.setdefault(_topology._normal(folder), unit)
    return sublevels


def _self_declared_record_unit(router_body: str) -> str | None:
    """Return `<unit>` when a child folder's own router declares `Form: Record Library per <unit>`."""
    for line in body_lines(_strip_leading_frontmatter(router_body)):
        folder, tok, unit, _ = parse_form_line(line)
        if folder is None and tok == "Record Library" and unit:
            return unit
    return None


def _resolve_authoritative_record_target(workspace: Path, rel_target: Path) -> tuple[bool, str | None]:
    """Verify `rel_target` is an authoritative record file (not an instance-folder attachment) and resolve its `<unit>`."""
    unit = _declared_record_units(workspace).get(_topology._normal(rel_target.parts[0]))
    cur = workspace / rel_target.parts[0]
    last_dir_idx = len(rel_target.parts) - 2
    for idx, part in enumerate(rel_target.parts[1:-1], start=1):
        parent_ctx = cur / "CONTEXT.md"
        refined: str | None = None
        if not parent_ctx.is_symlink() and parent_ctx.is_file():
            try:
                refined = _record_sublevels_in_router(parent_ctx.read_text(encoding="utf-8-sig")).get(
                    _topology._normal(part)
                )
            except (OSError, UnicodeError):
                refined = None
        child_dir = cur / part
        child_ctx = child_dir / "CONTEXT.md"
        if refined is None and not child_ctx.is_symlink() and child_ctx.is_file():
            try:
                refined = _self_declared_record_unit(child_ctx.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeError):
                refined = None
        if refined is not None:
            unit = refined
            cur = child_dir
            continue
        if idx != last_dir_idx or rel_target.name != "CONTEXT.md":
            return False, None
        return True, unit
    return True, unit


def subject_record(
    path: Path,
    workspace: Path,
    forms: dict[str, str],
    ignored: set[str] | None = None,
) -> dict | None:
    """Resolve the single Subject link; its address is navigation, not a domain identity mapping."""
    try:
        if workspace.is_symlink():
            return None
        ws_real = workspace.resolve()
        ws_abs = Path(os.path.abspath(workspace))
        path_abs = Path(os.path.abspath(path))
        if path_abs.is_relative_to(ws_abs):
            rel_case = path_abs.relative_to(ws_abs)
        elif path_abs.is_relative_to(ws_real):
            rel_case = path_abs.relative_to(ws_real)
        else:
            return None
        case_path = ws_real / rel_case
        if _has_symlink_component(case_path, ws_real) or not case_path.is_file():
            return None
        try:
            _, body = load_frontmatter_and_body(case_path, ws_real)
        except (ValueError, yaml.YAMLError, RecursionError):
            body = case_path.read_text(encoding="utf-8-sig")
        visible = "".join(
            seg_text if kind == "text"
            else re.sub(r"[^\n]", "\x00", seg_text) if kind in ("code", "html_raw")
            else ("\n" * seg_text.count("\n") or " ")
            for kind, seg_text in _topology.segments(body)
        )
        wanted = {name.casefold() for name in SUBJECT_HEADINGS}
        matching_sections: list[list[str]] = []
        current_section: list[str] | None = None
        for line in visible.split("\n"):
            match = _topology.HEADING.match(line)
            if match is not None and len(match[1]) <= 2:
                current_section = None
                if len(match[1]) == 2 and "\x00" not in match[2] and _topology._title(match[2]).casefold() in wanted:
                    current_section = []
                    matching_sections.append(current_section)
            elif current_section is not None:
                current_section.append(line)
        if len(matching_sections) != 1:
            return None
        links, spaced = _topology._scan_links("\n".join(matching_sections[0]))
        if spaced or len(links) != 1:
            return None
        relative, anchor = _topology._split_link(links[0])
        if not relative or _topology.SCHEME.match(relative) or Path(relative).is_absolute() or "\\" in relative:
            return None
        cur = case_path.parent
        for part in relative.split("/"):
            if part in ("", "."):
                continue
            cur = cur.parent if part == ".." else cur / part
            if not cur.is_relative_to(ws_real) or (cur != ws_real and cur.is_symlink()):
                return None
        target = cur
        if target == ws_real or target.name == "README.md" or not target.is_file() or _has_symlink_component(target, ws_real):
            return None
        rel_target = target.relative_to(ws_real)
        if forms.get(rel_target.parts[0]) != "Record Library":
            return None
        skipped = git_ignored(ws_real) if ignored is None else ignored
        if is_ignored(target, ws_real, skipped):
            return None
        authoritative, unit = _resolve_authoritative_record_target(ws_real, rel_target)
        if not authoritative:
            return None
        target_text = target.read_text(encoding="utf-8-sig")
        if anchor:
            stage = _linked_anchor_stage(target_text, anchor, unit=unit)
            if stage is None:
                return None
        else:
            stages = record_stages(target_text, unit=unit)
            if "" not in stages and (stages or _stage_tables(target_text)):
                return None
            stage = stages.get("", "open")
        return {"record": rel_target.as_posix() + ("#" + anchor if anchor else ""), "stage": stage}
    except (OSError, UnicodeError, RuntimeError, ValueError):
        return None


_PREDECESSOR_ROUTER_RE = re.compile(r"(cases/[a-z0-9]+(?:-[a-z0-9]+)*)/CONTEXT\.md\Z")


def _direct_upstream_cases(meta: dict, current_rel: str) -> set[str]:
    found: set[str] = set()
    pred = meta.get("predecessor")
    if isinstance(pred, str) and (pm := _PREDECESSOR_ROUTER_RE.fullmatch(pred)):
        if pm.group(1) != current_rel:
            found.add(pm.group(1))
    entries = meta.get("attempts")
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            reads = entry.get("read")
            if not isinstance(reads, list):
                continue
            for ref in reads:
                if not isinstance(ref, dict) or "store" in ref or ref.get("revision") is not None:
                    continue
                ref_path = ref.get("path")
                if isinstance(ref_path, str) and (om := OUTPUT_REF_PATH.fullmatch(ref_path)):
                    if om.group(1) == "cases":
                        producer_rel = f"cases/{om.group(2)}"
                        if producer_rel != current_rel:
                            found.add(producer_rel)
    return found


def _upstream_producer_issues(
    report,
    meta: dict,
    case_rel: str,
    workspace: Path | None = None,
) -> list[dict]:
    """Propagate upstream predecessor and unversioned attempt-output producer failures transitively."""
    initial = _direct_upstream_cases(meta, case_rel)
    if not initial:
        return []
    producers: set[str] = set(initial)
    queue: deque[str] = deque(sorted(initial))
    ws_real = workspace.resolve() if workspace is not None and not workspace.is_symlink() else None
    while queue and ws_real is not None:
        upstream_rel = queue.popleft()
        ctx = ws_real / upstream_rel / "CONTEXT.md"
        if not ctx.is_file() or _has_symlink_component(ctx, ws_real):
            continue
        try:
            up_meta, _ = load_frontmatter_and_body(ctx, ws_real)
        except (OSError, ValueError, yaml.YAMLError, RecursionError):
            continue
        if not isinstance(up_meta, dict):
            continue
        for nxt in sorted(_direct_upstream_cases(up_meta, upstream_rel)):
            if nxt != case_rel and nxt not in producers:
                producers.add(nxt)
                queue.append(nxt)
    matched = [
        i for i in report.issues
        if i.code not in NAVIGATION
        and any(i.path == p or i.path.startswith(p + "/") for p in producers)
    ]
    return issue_list(matched)


def _table_row_cells(line: str) -> list[str]:
    masked = "".join(
        t.replace("|", "\x00") if k == "code" else t
        for k, t in _topology.segments(line)
        if k in ("text", "code")
    )
    return [cell.replace("\x00", "|") for cell in _topology._cells(masked)]


_ROW_ANCHOR_RE = re.compile(r"<a\s+id=[\"']([^\"']+)[\"']\s*>\s*</a>")
_IDENTITY_COLUMN_HEADERS = frozenset({"id", "identity", "identitaet", "identität", "subject", "gegenstand"})
_UNIT_ID_SUFFIXES = frozenset({
    "id", "identifier", "identity", "identitaet", "identität",
    "number", "no", "no.", "nr", "nr.", "num", "nummer",
    "key", "code", "kennzeichen", "kennung", "ref", "reference",
})


def _is_decision_header(header: str) -> bool:
    folded = header.strip().casefold()
    if not folded:
        return False
    tokens = [tok for tok in re.split(r"[^\w]+", folded) if tok]
    return any(
        tok.startswith(("entscheidung", "freigabe", "decision", "approval"))
        for tok in tokens
    )


def _is_identity_header(header: str, unit: str | None) -> bool:
    folded = header.strip().casefold()
    if not folded or folded in ("stage", "stufe"):
        return False
    unit_is_decision = bool(unit and _is_decision_header(unit))
    if not unit_is_decision and _is_decision_header(folded):
        return False
    if folded in _IDENTITY_COLUMN_HEADERS:
        return True
    if unit:
        norm_unit = unit.strip().casefold()
        if norm_unit:
            if folded == norm_unit:
                return True
            if folded.startswith(norm_unit):
                tail = folded[len(norm_unit):]
                if tail.startswith("s") and len(tail) > 1 and (not tail[1].isalpha() or tail[1:] in _UNIT_ID_SUFFIXES):
                    tail = tail[1:]
                tail = tail.lstrip(" -_:/")
                if tail in _UNIT_ID_SUFFIXES:
                    return True
    return False


def _stage_tables(text: str) -> list[tuple[list[str], set[int], list[tuple[str, dict[int, list[str]]]]]]:
    tables: list[tuple[list[str], set[int], list[tuple[str, dict[int, list[str]]]]]] = []
    table_lines = _topology.visible_lines(_strip_leading_frontmatter(text))
    idx, total = 0, len(table_lines)
    while idx < total:
        row = table_lines[idx]
        if idx + 1 < total and "|" in row and "|" in table_lines[idx + 1]:
            headers = _table_row_cells(row)
            delim = _table_row_cells(table_lines[idx + 1])
            if len(headers) >= 2 and len(headers) == len(delim) and all(re.fullmatch(r":?-+:?", cell) for cell in delim):
                norm_headers = [cell.strip("`").strip().replace("\\|", "|") for cell in headers]
                stage_cols = [i for i, cell in enumerate(norm_headers) if cell in ("Stage", "Stufe")]
                stage_set = set(stage_cols)
                stage_idx = stage_cols[0] if len(stage_cols) == 1 else None
                idx += 2
                parsed_rows: list[tuple[str, dict[int, list[str]]]] = []
                while idx < total and "|" in table_lines[idx] and not _topology.HEADING.match(table_lines[idx]):
                    if stage_cols:
                        raw_cells = _table_row_cells(table_lines[idx])
                        cells = [cell.replace("\\|", "|") for cell in raw_cells]
                        stage = (cells[stage_idx] if stage_idx is not None and len(cells) == len(headers) else "open") or "open"
                        cell_anchors = {
                            col_i: anchors
                            for col_i, raw_cell in enumerate(raw_cells[: len(headers)])
                            if col_i not in stage_set
                            and (anchors := _ROW_ANCHOR_RE.findall(_topology._visible(raw_cell, mask_code=" ")))
                        }
                        parsed_rows.append((stage, cell_anchors))
                    idx += 1
                if stage_cols:
                    tables.append((norm_headers, stage_set, parsed_rows))
                continue
        idx += 1
    return tables


def _resolve_identity_column(
    norm_headers: list[str],
    stage_set: set[int],
    parsed_rows: list[tuple[str, dict[int, list[str]]]],
    unit: str | None,
) -> int | None:
    """Resolve the unique authoritative identity column for one Stage/Stufe table, or None if ambiguous."""
    non_stage_cols = [i for i in range(len(norm_headers)) if i not in stage_set]
    explicit_cols = [i for i in non_stage_cols if _is_identity_header(norm_headers[i], unit)]
    if len(explicit_cols) == 1:
        return explicit_cols[0]
    # Do not silently substitute a foreign key for a declared unit.
    if unit and not explicit_cols:
        return None
    anchored = [i for i in (explicit_cols or non_stage_cols)
                if any(cells.get(i) for _, cells in parsed_rows)]
    if len(anchored) != 1:
        return None
    only = anchored[0]
    if _is_decision_header(norm_headers[only]) and not (unit and _is_decision_header(unit)):
        return None
    return only


def _linked_anchor_stage(text: str, anchor: str, *, unit: str | None = None) -> str | None:
    """Resolve `#<anchor>` to the Stage/Stufe of the exact table row whose authoritative identity cell owns `<a id=anchor>`."""
    return record_stages(text, unit=unit).get(anchor)


def record_stages(text: str, *, unit: str | None = None) -> dict[str, str]:
    """W4's Stage/Stufe line or anchored Stage/Stufe column; repeated or ambiguous declarations stay open/empty."""
    body = _strip_leading_frontmatter(text)
    lines_list = list(body_lines(body))
    visible = "\n".join(lines_list)
    found: dict[str, list[str]] = {}
    lines = re.findall(r"(?m)^(?:Stage|Stufe):(.*?)$", visible)
    if lines:
        found[""] = [line.strip() or "open" for line in lines]
    for norm_headers, stage_set, parsed_rows in _stage_tables(body):
        id_col = _resolve_identity_column(norm_headers, stage_set, parsed_rows, unit)
        if id_col is not None:
            for stage, cell_anchors in parsed_rows:
                anchors = cell_anchors.get(id_col, ())
                if len(anchors) == 1:
                    found.setdefault(anchors[0], []).append(stage)
    return {anchor: values[0] if len(values) == 1 else "open" for anchor, values in found.items()}


def record_inventory(workspace: Path, forms: dict[str, str], ignored: set[str] | None = None) -> list[dict]:
    """Readable Stage/Stufe records across declared Record Libraries, without following symlinks.

    Recurse only into declared Record Library sub-levels; non-sublevel instance folders
    contribute only their own `CONTEXT.md`, never supporting `.md` attachments.
    The digest participates in the generation stability check, not in domain identity.
    """
    skipped = ignored or set()
    units = _declared_record_units(workspace)
    found: list[dict] = []

    def emit_record_file(path: Path, unit: str | None, preloaded: tuple[bytes, str] | None = None) -> None:
        try:
            if preloaded is not None:
                data, decoded = preloaded
            else:
                data = path.read_bytes()
                decoded = data.decode("utf-8-sig")
            stages = record_stages(decoded, unit=unit)
        except (OSError, UnicodeError) as error:
            raise SystemExit(f"cannot read record {path}: {error}") from error
        rel = path.relative_to(workspace).as_posix()
        found.extend(
            {
                "record": rel + ("#" + anchor if anchor else ""),
                "stage": stage,
                "sha256": hashlib.sha256(data).hexdigest(),
            }
            for anchor, stage in stages.items()
        )

    def walk_level(level_dir: Path, level_unit: str | None) -> None:
        try:
            entries = sorted(level_dir.iterdir(), key=lambda p: p.name)
        except OSError as error:
            raise SystemExit(f"cannot read record {level_dir}: {error}") from error
        declared_sublevels: dict[str, str] = {}
        router_path = level_dir / "CONTEXT.md"
        router_preloaded: tuple[bytes, str] | None = None
        if not router_path.is_symlink() and router_path.is_file() and not is_ignored(router_path, workspace, skipped):
            try:
                r_bytes = router_path.read_bytes()
                r_text = r_bytes.decode("utf-8-sig")
            except (OSError, UnicodeError) as error:
                raise SystemExit(f"cannot read record {router_path}: {error}") from error
            router_preloaded = (r_bytes, r_text)
            declared_sublevels = _record_sublevels_in_router(r_text)

        child_dirs: list[Path] = []
        for entry in entries:
            if entry.name.startswith(".") or entry.name == "README.md" or entry.is_symlink():
                continue
            if is_ignored(entry, workspace, skipped):
                continue
            if entry.is_dir():
                child_dirs.append(entry)
            elif entry.suffix == ".md" and entry.is_file():
                emit_record_file(
                    entry,
                    level_unit,
                    router_preloaded if entry.name == "CONTEXT.md" else None,
                )

        for child in child_dirs:
            norm_name = _topology._normal(child.name)
            if norm_name in declared_sublevels:
                walk_level(child, declared_sublevels[norm_name])
                continue
            child_ctx = child / "CONTEXT.md"
            if child_ctx.is_symlink() or not child_ctx.is_file() or is_ignored(child_ctx, workspace, skipped):
                continue
            try:
                c_bytes = child_ctx.read_bytes()
                c_text = c_bytes.decode("utf-8-sig")
            except (OSError, UnicodeError) as error:
                raise SystemExit(f"cannot read record {child_ctx}: {error}") from error
            if self_unit := _self_declared_record_unit(c_text):
                walk_level(child, self_unit)
            else:
                emit_record_file(child_ctx, level_unit, (c_bytes, c_text))

    for folder, form in sorted(forms.items()):
        root = workspace / folder
        if form != "Record Library" or root.is_symlink() or not root.is_dir() or is_ignored(root, workspace, skipped):
            continue
        walk_level(root, units.get(_topology._normal(folder)))
    return found


def declared_views(workspace: Path) -> list[tuple[str, str | None]]:
    """Column-zero `View: <relative-path> [| <title>]` declarations in root CONTEXT.md."""
    context = workspace / "CONTEXT.md"
    found: list[tuple[str, str | None]] = []
    try:
        if not context.is_file() or context.is_symlink():
            return found
        _, body = load_frontmatter_and_body(context, workspace)
    except (OSError, ValueError, yaml.YAMLError):
        return found
    for line in body_lines(body):
        if match := VIEW_LINE.match(line):
            found.append((match.group(1).strip(), match.group(2).strip() if match.group(2) else None))
    return found


def view_inventory(workspace: Path, forms: dict[str, str]) -> list[tuple[str, str | None, str]]:
    """Stability snapshot of declared `View:` entries."""
    items = []
    for rel, title in declared_views(workspace):
        target = workspace / rel
        parts = Path(rel).parts
        if rel.startswith("/") or ".." in parts or "\\" in rel:
            token = "invalid:View path must be relative inside the workspace"
        elif len(parts) > 1 and forms.get(parts[0]) in (None, "none"):
            token = "invalid:View points into a held or undeclared folder"
        elif _has_symlink_component(target, workspace) or not target.is_file():
            token = f"invalid:View file {rel} is missing, not a regular file, or crosses a symlink"
        else:
            token = entry_state(target)
        items.append((rel, title, token))
    return items


def system_view_pages(workspace: Path, entries: list[tuple[str, str | None, str]], used: set[str], pages: dict) -> list[dict]:
    """Build `s-*.html` system/market-topology view entries declared via `View:` in root CONTEXT.md."""
    summary = []
    for rel, explicit_title, state_token in entries:
        stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
        slug = re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "view"
        page = page_name("s", slug, used, source=rel)
        target = workspace / rel
        if state_token.startswith("invalid:"):
            model = refused("system-view", {"view": rel, "title": explicit_title or stem},
                            [{"code": "view.unreadable", "path": rel, "message": state_token.removeprefix("invalid:")}])
            pages[page] = model
            summary.append({"page": page, "file": rel, "title": explicit_title or stem, "source_kind": None, "issues": model["issues"]})
            continue
        ext = target.suffix.lower()
        if ext == ".html":
            raw = target.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            title = explicit_title
            if not title:
                m = re.search(r"<title>(.*?)</title>", raw.decode("utf-8", errors="replace"), re.I | re.S)
                title = re.sub(r"\s+", " ", m.group(1)).strip() if m else stem
            pages[page] = {
                "format": FORMAT, "kind": "system-view",
                "selection": {"view": rel, "title": title, "source_kind": "html", "sha256": sha},
                "issues": [],
            }
            summary.append({"page": page, "file": rel, "title": title, "source_kind": "html", "issues": []})
        elif ext == ".md":
            try:
                content = read_file(target, rel)
            except (Unreadable, OSError, ValueError, yaml.YAMLError) as error:
                model = unreadable("system-view", {"view": rel, "title": explicit_title or stem}, rel, error)
                pages[page] = model
                summary.append({"page": page, "file": rel, "title": explicit_title or stem, "source_kind": "markdown", "issues": model["issues"]})
                continue
            title = explicit_title or content.get("title") or stem
            node = {"id": rel, "kind": "system-view", "parent": None, "children": [], **content}
            pages[page] = {
                "format": FORMAT, "kind": "system-view",
                "selection": {"view": rel, "title": title, "source_kind": "markdown", "sha256": content["sha256"]},
                "issues": [], "nodes": [node],
            }
            summary.append({"page": page, "file": rel, "title": title, "source_kind": "markdown", "issues": []})
        else:
            model = refused("system-view", {"view": rel, "title": explicit_title or stem},
                            [{"code": "view.unreadable", "path": rel, "message": f"View file {rel} must end in .html or .md"}])
            pages[page] = model
            summary.append({"page": page, "file": rel, "title": explicit_title or stem, "source_kind": None, "issues": model["issues"]})
    return summary


def capture(folder: Path) -> dict | Exception:
    """Every entry of a case folder with its content hash or link target; the case's evidence included."""
    def fail(error: OSError):
        raise error  # an unreadable subfolder must not vanish from the state

    state = {}
    try:
        for top, dirs, files in os.walk(folder, onerror=fail):
            for name in dirs + files:
                path = Path(top, name)
                state[path.relative_to(folder).as_posix()] = entry_state(path)
    except OSError as error:
        return error
    return state


def entry_state(path: Path) -> str:
    """A link by target, a folder by kind, a regular file by streamed hash; a FIFO or other
    special file by kind only, never read, since reading it could block."""
    mode = os.lstat(path).st_mode
    if stat.S_ISLNK(mode):
        return "link:" + os.readlink(path)
    if stat.S_ISDIR(mode):
        return "dir"
    if not stat.S_ISREG(mode):
        return f"special:{stat.S_IFMT(mode):o}"
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(handle, "rb") as stream:
        if not stat.S_ISREG(os.fstat(handle).st_mode):  # swapped since lstat
            return "special:changed"
        return hashlib.file_digest(stream, "sha256").hexdigest()


def single_case(path: Path) -> dict:
    path = path.resolve()
    workspace = workspace_of(path.parent)
    if workspace is None or path.parent.parent != workspace / "cases":
        raise SystemExit("a case must be <git workspace>/cases/<slug>/CONTEXT.md; Core validates no other place")
    before = capture(path.parent)
    return case_page(path, workspace, validate(workspace), before, {})


def page_name(prefix: str, slug: str, used: set[str], *, source: str | None = None) -> str:
    readable = SLUG.fullmatch(slug) and len(slug) <= 200  # stay well below the usual 255-byte file name limit
    name = f"{prefix}-{slug}.html"
    if not readable or (source and name in used):
        name = f"{prefix}-{hashlib.sha256((source or slug).encode()).hexdigest()[:12]}.html"
    if name in used:
        raise SystemExit(f"two selections would share the page {name}")
    used.add(name)
    return name


def kind_of_entry(path: Path) -> str:
    mode = os.lstat(path).st_mode
    return "link" if stat.S_ISLNK(mode) else "dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode) else "special"


def _is_candidate_process(folder: Path) -> bool:
    context = folder / "CONTEXT.md"
    try:
        if not context.is_file() or context.is_symlink():
            return False
        return load_frontmatter(context).get("type") in ("process", "hauptprozess")
    except (OSError, ValueError, yaml.YAMLError):
        return False


def _is_bridge_content(path: Path, content: dict) -> bool:
    meta = content.get("meta") if isinstance(content.get("meta"), dict) else {}
    if meta.get("type") == "bridge":
        return True
    if meta.get("type") is not None:
        return False
    name = path.name.lower()
    title = (content.get("title") or "").strip().casefold()
    return name == "bridge.md" or name.endswith("-bridge.md") or title.startswith(BRIDGE_PREFIXES)


def _is_renderable_analysis(path: Path, rel: str) -> bool:
    try:
        content = read_file(path, rel)
    except (Unreadable, ValueError, yaml.YAMLError):
        return True
    except OSError:
        return False
    meta = content.get("meta") if isinstance(content.get("meta"), dict) else {}
    return meta.get("type") == "as-is-process" or _is_bridge_content(path, content)


def _nested_analysis_files(
    base: Path, folder: Path, *, workspace: Path | None = None, ignored: set[str] | None = None
) -> list[tuple[str, str, str]]:
    """Collect nested `as-is-process` or `bridge` Markdown files under a Context Map entry."""
    root = workspace or base.parent
    skipped = ignored or set()
    if is_ignored(folder, root, skipped) or _is_candidate_process(folder):
        return []
    found: list[tuple[str, str, str]] = []
    for directory, subdirs, files in os.walk(folder, followlinks=False):
        subdirs[:] = sorted(name for name in subdirs
                            if not name.startswith((".", "_"))
                            and not Path(directory, name).is_symlink()
                            and not is_ignored(Path(directory, name), root, skipped)
                            and not _is_candidate_process(Path(directory, name)))
        for name in sorted(files):
            if name.startswith(".") or not name.endswith(".md") or name == "CONTEXT.md":
                continue
            path = Path(directory, name)
            if path.is_symlink() or not path.is_file() or is_ignored(path, root, skipped):
                continue
            rel_in_ist = path.relative_to(base).as_posix()
            if _is_renderable_analysis(path, f"{base.name}/{rel_in_ist}"):
                found.append((rel_in_ist, "file", entry_state(path)))
    return found


def _declared_top_level_forms(workspace: Path) -> dict[str, str]:
    """Read top-level `Form:` declarations from root CONTEXT.md before validation for pre-render snapshots.
    Any `none:` hold line marks the folder held so pre-validation snapshots never open held material."""
    context = workspace / "CONTEXT.md"
    forms: dict[str, str] = {}
    held: set[str] = set()
    try:
        if not context.is_file() or context.is_symlink():
            return forms
        _, body = load_frontmatter_and_body(context, workspace)
    except (OSError, ValueError, yaml.YAMLError):
        return forms
    for line in body_lines(body):
        folder, token, _, is_hold = parse_form_line(line)
        if folder is None:
            continue
        norm_key = _topology._normal(folder)
        if is_hold:
            held.add(norm_key)
            forms[folder] = "none"
            continue
        if norm_key in held:
            continue
        if token is not None:
            forms.setdefault(folder, token)
    return forms


def _tree_snapshot(root: Path, workspace: Path, ignored: set[str]) -> dict[str, str]:
    """Snapshot every non-ignored, non-dotfile entry under `root` by content hash or link/dir kind."""
    if is_ignored(root, workspace, ignored):
        return {}
    if root.is_symlink() or not root.exists():
        return {".": entry_state(root)} if root.is_symlink() else {}
    if not root.is_dir():
        return {".": entry_state(root)}
    state: dict[str, str] = {}
    try:
        for directory, dirs, files in os.walk(root, followlinks=False):
            kept_dirs = []
            for name in sorted(dirs):
                if name.startswith("."):
                    continue
                path = Path(directory, name)
                if is_ignored(path, workspace, ignored):
                    continue
                rel = path.relative_to(root).as_posix()
                state[rel] = entry_state(path)
                if not path.is_symlink():
                    kept_dirs.append(name)
            dirs[:] = kept_dirs
            for name in sorted(files):
                if name.startswith(".") or name == "README.md":
                    continue
                path = Path(directory, name)
                if is_ignored(path, workspace, ignored):
                    continue
                rel = path.relative_to(root).as_posix()
                state[rel] = entry_state(path)
    except OSError as error:
        state["<error>"] = f"{type(error).__name__}:{error}"
    return state


def inventory(workspace: Path) -> dict[str, list[tuple[str, str]]]:
    """Inventory active and retired Core collections before validation, including malformed entries."""
    found = {}
    for folder in dict.fromkeys((*WORKSPACE_FOLDERS, *PROCESS_COLLECTIONS, *CASE_COLLECTIONS, *RETIRED_CORE_COLLECTIONS)):
        base = workspace / folder
        entries = sorted(base.iterdir()) if base.is_dir() and not base.is_symlink() else []
        found[folder] = [(p.name, "link" if p.is_symlink() else "dir" if p.is_dir() else "file") for p in entries]
    return found


def captures(base: Path, *, workspace: Path | None = None, ignored: set[str] | None = None) -> list[tuple[str, str, str]]:
    """Read only active Context Maps. Keep unbindable candidate trees, dotfiles and gitignored paths separate."""
    root = workspace or base.parent
    skipped = ignored or set()
    if is_ignored(base, root, skipped):
        return []
    if base.is_symlink() or not base.is_dir():
        return [(".", kind_of_entry(base), base.name)] if base.is_symlink() or base.exists() else []
    items: list[tuple[str, str, str]] = []
    for p in sorted(base.iterdir()):
        if p.name.startswith(".") or is_ignored(p, root, skipped):
            continue
        kind = kind_of_entry(p)
        if kind == "dir" and not p.name.startswith("_"):
            nested = _nested_analysis_files(base, p, workspace=root, ignored=skipped)
            if nested:
                items.extend(nested)
                continue
        items.append((p.name, kind, entry_state(p) if kind == "file" else ""))
    return items


SKIPPED = {"link", "dir", "special"}


def as_is_page(path: Path, rel: str) -> dict:
    """The page model of one as-is process or Bridge file, or why the file is not one."""
    selection = {"as_is_process": rel, "revision": "working-tree"}
    try:
        content = read_file(path, rel)
    except (Unreadable, OSError, ValueError, yaml.YAMLError) as error:
        return unreadable("as-is-process", selection, rel, error)
    kind = content["meta"].get("type") if isinstance(content["meta"], dict) else None
    is_bridge = _is_bridge_content(path, content)
    if kind != "as-is-process" and not is_bridge:
        return {"reason": "wrong-type", "type": kind} if kind is not None else {"reason": "missing-type"}
    node = {"id": rel, "kind": "as-is-process", "parent": None, "children": [], **content}
    model = {"format": FORMAT, "kind": "as-is-process", "selection": selection, "issues": [],
             "nodes": [node], "necessity": project.necessity(node)}
    if is_bridge:
        model["bridge"] = True
    return model


def as_is_pages(base: Path, listing: list[tuple[str, str, str]], used: set[str], pages: dict) -> list[dict]:
    """Each as-is process or Bridge file becomes its own page; every other entry is listed with its reason."""
    skipped = []
    for name, kind, third in listing:
        rel = third if name == "." else f"{base.name}/{name}"
        reason = kind if kind in SKIPPED else (None if name.endswith(".md") else "not-markdown")
        model = {"reason": reason} if reason else as_is_page(base / name, rel)
        if "reason" in model:
            skipped.append({"file": rel, **model})
        else:
            slug = rel.removesuffix(".md").replace("/", "-")
            pages[page_name("i", slug, used, source=rel)] = model
    return skipped


def entry_issues(report, rel: str, kind: str) -> list[dict]:
    issues = issue_list([i for i in report.issues if i.path == rel or i.path.startswith(rel + "/")])
    message = {"link": "is a symlink", "file": "is a file, not a folder"}[kind]
    return issues or [{"code": "structure.level", "path": rel, "message": message}]


def workspace_site(workspace: Path, only: set[str] | None = None) -> dict[str, dict]:
    """Every process and every case as its own page, plus an overview as index.html.
    With `only`, just the pages of those case entries, each equal to its page in the full site."""
    workspace = workspace.resolve()
    if workspace_of(workspace) != workspace:
        raise SystemExit(f"{workspace} must be the root of a Git repository; Core resolves bound cases there")
    algorithm = git(workspace, "rev-parse", "--show-object-format") or "sha1"

    def state():
        ignored = git_ignored(workspace)
        proc_trees = (
            {col: _tree_snapshot(workspace / col, workspace, ignored) for col in PROCESS_COLLECTIONS}
            if only is None else {}
        )
        return (inventory(workspace), git(workspace, "rev-parse", "--verify", "-q", "HEAD"),
                entry_state(workspace / "CONTEXT.md"), proc_trees)

    first = state()
    case_entries = [(col, name, kind) for col in CASE_COLLECTIONS for name, kind in first[0].get(col, ())]
    if only is not None:
        known_names = {name for _, name, _ in case_entries} | {f"{col}/{name}" for col, name, _ in case_entries}
        if unknown := sorted(only - known_names):
            raise SystemExit(f"no entry in cases/ is named {', '.join(unknown)}")
    chosen = lambda col, name: only is None or name in only or f"{col}/{name}" in only
    case_snapshots = {
        (col, name): capture(workspace / col / name)
        for col, name, kind in case_entries
        if kind == "dir" and chosen(col, name)
    }

    def snapshot_sources(forms: dict[str, str]):
        if only is not None:
            return {}, [], [], {}
        ignored = git_ignored(workspace)
        maps = {workspace / name: captures(workspace / name, workspace=workspace, ignored=ignored)
                for name, form in forms.items() if form == "Context Map"}
        pipelines = {workspace / name: _tree_snapshot(workspace / name, workspace, ignored)
                     for name, form in forms.items() if form == "Pipeline"}
        return maps, record_inventory(workspace, forms, ignored), view_inventory(workspace, forms), pipelines

    pre_forms = _declared_top_level_forms(workspace) if only is None else {}
    pre_maps, pre_records, pre_views, pre_pipelines = snapshot_sources(pre_forms)
    report = validate(workspace)
    maps, records, views, pipelines = snapshot_sources(report.top_level_forms)
    if only is None:
        changed_msg = (
            "the workspace inventory, an as-is process file, a record or HEAD changed while the view was generated; "
            "nothing was written"
        )
        if state() != first:
            raise SystemExit(changed_msg)
        if any(folder in pre_maps and items != pre_maps[folder] for folder, items in maps.items()):
            raise SystemExit(changed_msg)
        if any(folder in pre_pipelines and items != pre_pipelines[folder] for folder, items in pipelines.items()):
            raise SystemExit(changed_msg)
        pre_rec_folders = {k for k, v in pre_forms.items() if v == "Record Library"}
        post_rec_folders = {k for k, v in report.top_level_forms.items() if v == "Record Library"}
        if pre_rec_folders == post_rec_folders and records != pre_records:
            raise SystemExit(changed_msg)
        if len(views) != len(pre_views) or any(
            (r1 != r2 or t1 != t2 or (tok1 != tok2 and not tok2.startswith("invalid:View points into")))
            for (r1, t1, tok1), (r2, t2, tok2) in zip(pre_views, views)
        ):
            raise SystemExit(changed_msg)

    used, pages, cache, heads = {"index.html"}, {}, {}, {}
    proc_entries = [(col, name, kind) for col in PROCESS_COLLECTIONS for name, kind in first[0].get(col, ())]
    for col, name, kind in proc_entries if only is None else []:
        rel = f"{col}/{name}"
        page = page_name("a", name, used)
        pages[page] = process_page(workspace / rel, algorithm, col) if kind == "dir" else \
            refused("process", {"process": name, "folder": name, "collection": col, "revision": None, "case": None, "tree": None},
                    entry_issues(report, rel, kind))
        # Notes come from the workspace report, so only the workspace site carries them,
        # on a shown and on a refused page alike.
        if kind == "dir" and (notes := process_notes(report, rel)):
            pages[page]["notes"] = notes
        heads[rel] = git(workspace, "rev-parse", f"{first[1]}:{rel}") if first[1] else None

    for col, name, kind in case_entries:
        rel = f"{col}/{name}"
        page = page_name("v", name, used)  # named for every entry, so a selected page keeps its full-site name
        if not chosen(col, name):
            continue
        if kind == "dir":
            pages[page] = case_page(workspace / rel / "CONTEXT.md", workspace, report, case_snapshots[(col, name)], cache)
        else:
            entry_err = entry_issues(report, rel, kind)
            cause = entry_err[0]
            ref_page = refused("case", {"process": None, "revision": None, "case": rel}, entry_err)
            ref_page["incomplete_inventory"] = {
                "id": rel,
                "path": rel,
                "protocol": None,
                "superseded": False,
                "reason": f"{cause['path']}: {cause['code']}: {cause['message']}",
            }
            pages[page] = ref_page

    skipped = [item for base, items in maps.items()
               for item in as_is_pages(base, items, used, pages)] if maps else None
    system_views = system_view_pages(workspace, views, used, pages)
    if state() != first or snapshot_sources(report.top_level_forms) != (maps, records, views, pipelines):
        raise SystemExit("the workspace inventory, an as-is process file, a record or HEAD changed while the view was generated; "
                         "nothing was written")
    if only is None:
        active_collections = tuple(dict.fromkeys((*WORKSPACE_FOLDERS, *PROCESS_COLLECTIONS, *CASE_COLLECTIONS)))
        known = {f"{folder}/{name}" for folder in active_collections for name, _ in first[0].get(folder, ())}
        not_judged_cases = {
            "/".join(item.path.split("/")[:2])
            for item in report.not_judged
            if item.path.startswith("cases/")
        }
        member_issues: set[tuple[str, str]] = set()
        for model in pages.values():
            sel = model.get("selection") or {}
            folder_name = sel.get("folder") if project._is_process_kind(model.get("kind")) else None
            col = sel.get("collection") or "processes"
            prefix = f"{col}/{folder_name}" if folder_name else None
            for item in (*model.get("issues", ()), *model.get("notes", ())):
                norm_path = item["path"]
                if prefix and norm_path != prefix and not norm_path.startswith(prefix + "/"):
                    norm_path = prefix if norm_path in (".", folder_name) else f"{prefix}/{norm_path}"
                member_issues.add((item["code"], norm_path))
        workspace_issues = [
            i for i in issue_list(report.issues)
            if not i["path"].startswith(tuple(f + "/" for f in active_collections))
            or "/".join(i["path"].split("/")[:2]) not in known
            or "/".join(i["path"].split("/")[:2]) in not_judged_cases
            or (i["code"], i["path"]) not in member_issues
        ]
        root_not_judged = next(
            (
                {
                    "path": item.path,
                    "protocol": item.protocol,
                    "validator_protocol": item.validator_protocol,
                    "message": item.message,
                }
                for item in report.not_judged
                if item.path == "CONTEXT.md" and not item.reason
            ),
            None,
        )
        extra_incomplete = [
            _incomplete_entry(
                workspace / item.path,
                workspace,
                item.path,
                item.path.removesuffix("/CONTEXT.md"),
                item.protocol,
                item.message,
                superseded=False,
            )
            for item in report.not_judged
            if item.path != "CONTEXT.md" and not item.path.startswith("cases/")
        ]
        project.link_ist(pages)
        pages["index.html"] = project.overview(
            workspace.name, pages, heads, workspace_issues, bool(first[1]), skipped,
            SCHEMA_REGISTRY.schemas(), records=records, system_views=system_views,
            workspace_judged=report.workspace_judged, pin=report.pin, release=report.release,
            not_judged=root_not_judged, extra_incomplete=extra_incomplete,
        )
        if report.plans:
            pages["index.html"]["plans"] = list(report.plans)
    for name, model in pages.items():
        model["site"] = {"index": "index.html", "self": name}
    return pages
