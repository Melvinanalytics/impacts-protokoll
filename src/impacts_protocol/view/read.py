"""Read one immutable selection that Core accepts into plain nodes; refuse anything else."""
from __future__ import annotations

import hashlib
import math
import re
from collections import deque
from pathlib import Path

from impacts_protocol import validator as _validator
from impacts_protocol.io import load_yaml_strict

from .blocks import document
from .project import parse_declared_handoffs


class Unreadable(ValueError):
    """Core accepts the selection, but the view cannot show it without changing its text."""


def issue_list(issues) -> list[dict]:
    return [{"code": i.code, "path": i.path, "message": i.message} for i in issues]


def check_metadata(value) -> None:
    """Refuse non-JSON sets, recursive YAML cycles and exponential alias expansions."""
    pending: list[tuple[object, int, frozenset[int]]] = [(value, 0, frozenset())]
    count = 0
    while pending:
        item, depth, ancestors = pending.pop()
        count += 1
        if count > 20000 or depth > 64:
            raise Unreadable("metadata exceeds the viewer's bounded JSON projection")
        if isinstance(item, float) and not math.isfinite(item):
            raise Unreadable("nonfinite YAML numbers cannot be represented in the viewer JSON model")
        if isinstance(item, (set, frozenset)):
            raise Unreadable("YAML sets cannot be represented faithfully in the viewer's JSON model")
        if isinstance(item, (dict, list)):
            obj_id = id(item)
            if obj_id in ancestors:
                raise Unreadable("recursive YAML alias cycles cannot be expanded into the viewer's JSON model")
            next_ancestors = ancestors | {obj_id}
            pending.extend((v, depth + 1, next_ancestors) for v in (item.values() if isinstance(item, dict) else item))


def read_file(path: Path, shown: str) -> dict:
    """Read the bytes once. Metadata follows Core's frontmatter rule; body and line numbers
    split only at LF. Where the two splits disagree, refuse instead of guessing."""
    data = path.read_bytes()
    text = data.decode("utf-8-sig")
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    core = text.splitlines()
    metadata, first, meta_lines = {}, 1, None
    if core and core[0].strip() == "---":
        core_close = next((i for i, line in enumerate(core[1:], 1) if line.strip() == "---"), None)
        close = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
        if core_close is None or close is None or lines[0].strip() != "---" or lines[1:close] != core[1:core_close]:
            raise Unreadable(f"{shown}: frontmatter contains a Unicode line separator; "
                             "Core and the view would read different lines")
        metadata = load_yaml_strict("\n".join(core[1:core_close])) or {}
        first, meta_lines = close + 2, ([2, close] if close >= 2 else None)  # YAML lines between the markers
    elif lines[0].strip() == "---":
        raise Unreadable(f"{shown}: Core and the view disagree where the frontmatter starts")
    check_metadata(metadata)
    raw_body = "\n".join(lines[first - 1:])
    title, title_line, parts = document(raw_body, first)
    meta_field_lines = {match.group(2): number for number, line in enumerate(lines[:first - 1], 1)
                        if (match := re.match(r"^(['\"]?)([A-Za-z_]\w*)\1\s*:", line)) and match.group(2) in metadata}
    result = {"path": shown, "path_in_revision": re.sub(r"^git-tree:[0-9a-f]+/", "", shown),
              "sha256": hashlib.sha256(data).hexdigest(), "meta_lines": meta_lines,
              "meta": metadata, "meta_field_lines": meta_field_lines, "title": title,
              "title_line": title_line, "sections": parts}
    if isinstance(metadata, dict) and metadata.get("type") == "step" and isinstance(metadata.get("id"), str):
        result["handoffs"] = parse_declared_handoffs(metadata["id"], raw_body, first_line=first, source_path=shown)
    return result


def _routes_of(meta: dict) -> dict:
    routes = meta.get("routes")
    return routes if isinstance(routes, dict) else {}


def _graph_order(process: dict, steps: dict) -> list[str]:
    """Deterministic graph order from `entry_ref` without consulting `NN-` display prefixes."""
    adj: dict[str, list[str]] = {
        sid: list(dict.fromkeys(t for t in _routes_of(meta).values() if t in steps and t != sid))
        for sid, (_, meta) in steps.items()
    }

    def reach(start: str, blocked: set[str]) -> set[str]:
        if start in blocked:
            return set()
        seen, queue = {start}, deque([start])
        while queue:
            for nxt in adj.get(queue.popleft(), ()):
                if nxt not in blocked and nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return seen

    visited: set[str] = set()
    in_stack: set[str] = set()
    discovery: dict[str, int] = {}
    back_edges: set[tuple[str, str]] = set()

    def visit(root_id: str) -> None:
        stack: list[tuple[str, list[str]]] = []

        def push(sid: str) -> None:
            visited.add(sid)
            in_stack.add(sid)
            discovery[sid] = len(discovery)
            unvisited = [nxt for nxt in adj[sid] if nxt not in visited]
            for nxt in adj[sid]:
                if nxt in in_stack:
                    back_edges.add((sid, nxt))
            cand_set = set(unvisited)
            ordered = [
                t for _, t in sorted(
                    enumerate(unvisited),
                    key=lambda pair: (
                        -len(reach(pair[1], visited | (cand_set - {pair[1]}))),
                        -len(reach(pair[1], visited)),
                        any(str(r).startswith("end:") for r in _routes_of(steps[pair[1]][1]).values()),
                        pair[0],
                    ),
                )
            ]
            stack.append((sid, ordered))

        push(root_id)
        while stack:
            cur, targets = stack[-1]
            if targets:
                nxt = targets.pop(0)
                if nxt not in visited:
                    push(nxt)
                elif nxt in in_stack:
                    back_edges.add((cur, nxt))
            else:
                stack.pop()
                in_stack.remove(cur)

    entry = process.get("entry_ref")
    for root_id in [entry, *sorted(steps, key=lambda sid: steps[sid][0].name)]:
        if isinstance(root_id, str) and root_id in steps and root_id not in visited:
            visit(root_id)

    in_deg = {sid: 0 for sid in steps}
    dag_out: dict[str, list[str]] = {sid: [] for sid in steps}
    for u in steps:
        for v in adj[u]:
            if (u, v) not in back_edges:
                dag_out[u].append(v)
                in_deg[v] += 1

    emitted: list[str] = []
    remaining = set(steps)
    while remaining:
        ready = [sid for sid in remaining if in_deg[sid] == 0]
        pick = min(ready or remaining, key=lambda sid: (discovery.get(sid, len(steps)), steps[sid][0].name))
        emitted.append(pick)
        remaining.remove(pick)
        for nxt in dag_out[pick]:
            if nxt in remaining:
                in_deg[nxt] -= 1
    return emitted


def definition_order(process: dict, steps: dict) -> list[str]:
    """Stable display order of steps: complete `NN-` display prefixes order columns while breaking
    equal-prefix ties by graph order from `entry_ref` rather than folder spelling."""
    if not steps:
        return []
    graph_seq = _graph_order(process, steps)
    graph_idx = {sid: idx for idx, sid in enumerate(graph_seq)}
    prefix_num = {
        sid: int(m.group(1))
        for sid, (folder, _) in steps.items()
        if (m := re.match(r"^([0-9]{2})-", folder.name))
    }
    if len(prefix_num) == len(steps):
        return sorted(steps, key=lambda sid: (prefix_num[sid], graph_idx[sid], steps[sid][0].name))
    return graph_seq


def read_process(root: Path, shown: str, *, check_slug: bool) -> tuple[list[dict], list[dict]]:
    """Validate an immutable flat process tree once; return its issues, or its process and step nodes."""
    found: list = []
    validated = _validator._validate_process(root, found, check_slug=check_slug)
    if validated is None or found:
        return issue_list(found) or [{"code": "structure.level", "path": ".", "message": "Process cannot be read"}], []

    proc_meta = validated.process
    steps_map = validated.steps

    def node(folder: Path, kind: str, parent: str | None) -> dict:
        relative = folder.relative_to(root).as_posix()
        content = read_file(folder / "CONTEXT.md", f"{shown}/CONTEXT.md" if relative == "." else f"{shown}/{relative}/CONTEXT.md")
        return {"id": content["meta"]["id"], "kind": kind, "parent": parent, "children": [], **content}

    proc = node(root, "process", None)
    graph_seq = _graph_order(proc_meta, steps_map)
    graph_idx = {sid: idx for idx, sid in enumerate(graph_seq)}
    nodes = {proc["id"]: proc}
    for step_id in definition_order(proc_meta, steps_map):
        folder = steps_map[step_id][0]
        step = nodes[step_id] = node(folder, "step", proc["id"])
        m = re.match(r"^([0-9]{2})-", folder.name)
        step["prefix_rank"] = int(m.group(1)) if m else None
        step["graph_rank"] = graph_idx[step_id]
        # JavaScript reorders integer-like object keys; an ordered list keeps the file's order.
        step["routes"] = list(_routes_of(step["meta"]).items())
        proc["children"].append(step_id)
    return [], list(nodes.values())


def read_case(path: Path, shown: str) -> dict:
    case = read_file(path, shown)
    return {"id": case["meta"]["id"], "kind": "case", "parent": None, "children": [], **case}
