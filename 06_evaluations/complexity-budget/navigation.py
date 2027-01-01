"""Measure committed Markdown navigation. No writes, worktree reads or pass threshold."""
import argparse
from collections import Counter
import heapq
import json
import posixpath
import re
import subprocess

from yaml import YAMLError

from impacts_protocol.io import parse_frontmatter
from impacts_protocol.plan import _NAME as STEP_NAME
from impacts_protocol.topology import (
    ROUTER,
    SCHEME,
    _links,
    _markdown_anchors,
    _nfc,
    _normal,
    _split_link,
    body_lines,
)

_FORM_LINE = re.compile(
    r"Form:\s*([^/]+)/\s+(Pipeline|Knowledge Bundle|Context Map|Record Library|Capability|Tool|Check)(?=\s|$)"
)


def distances(edges, weights, start):
    """Minimum whole-file cost, paying also for the entry document."""
    costs = {start: weights[start]}
    queue = [(costs[start], start)]
    while queue:
        cost, here = heapq.heappop(queue)
        if costs[here] != cost:
            continue
        for other in edges[here]:
            candidate = cost + weights[other]
            if other not in costs or candidate < costs[other]:
                costs[other] = candidate
                heapq.heappush(queue, (candidate, other))
    return costs


def _resolve_link(name, link, folders, *, require_folders=True):
    """Resolve within this tree. Returns (target_path_or_none, fragment) or (None, None) on invalid link."""
    try:
        target, fragment = _split_link(link)
    except UnicodeError:
        return None, None
    if not target:
        return (name, fragment) if fragment else (None, None)
    if target.startswith("/") or SCHEME.match(target):
        return None, None
    path = posixpath.dirname(name)
    for part in _nfc(target).split("/"):
        if require_folders and path not in folders:
            return None, None
        if part == "..":
            if not path:
                return None, None
            path = posixpath.dirname(path)
        elif part not in {"", "."}:
            path = posixpath.join(path, part)
    resolved = posixpath.join(path, ROUTER) if path in folders else path
    return resolved, fragment


def measure(files, entry):
    return _measure(files, entry)[0]


def _measure(files, entry):
    entry = _nfc(entry)
    if entry not in files:
        raise ValueError(f"missing entry: {entry}")
    sizes = {name: len(data) for name, data in files.items()}
    edges = {name: set() for name in files}
    folders = {""}
    for name in files:
        parent = posixpath.dirname(name)
        while parent not in folders:
            folders.add(parent)
            parent = posixpath.dirname(parent)
    metas, bodies = {}, {}
    malformed_frontmatter = []
    for name in sorted(files):
        data = files[name]
        try:
            meta, body = parse_frontmatter(data.decode("utf-8-sig"))
        except (ValueError, UnicodeError, YAMLError, RecursionError) as error:
            malformed_frontmatter.append({"path": name, "error": str(error)})
            meta, body = {}, ""
        metas[name] = meta
        bodies[name] = body
    anchor_cache = {}

    def anchors_of(path):
        if path not in anchor_cache:
            anchor_cache[path] = _markdown_anchors(bodies.get(path, ""))
        return anchor_cache[path]

    broken_anchors = []
    inbound = Counter()
    for name in sorted(files):
        body = bodies[name]
        for link in _links(body):
            path, fragment = _resolve_link(name, link, folders)
            if path is None or path not in files:
                continue
            if fragment and _nfc(fragment) not in anchors_of(path):
                broken_anchors.append({"source": name, "link": link, "target": path, "fragment": fragment})
                continue
            if path != name:
                edges[name].add(path)
        inbound.update(edges[name])
    reads = distances(edges, dict.fromkeys(files, 1), entry)
    costs = distances(edges, sizes, entry)
    report = {
        "entry": entry, "files": len(files), "bytes": sum(sizes.values()),
        "edges": sum(inbound.values()), "unreachable": len(files) - len(reads),
        "malformed_frontmatter": malformed_frontmatter,
        "broken_anchors": broken_anchors,
        "paths": {path: {"bytes": sizes[path], "depth": path.count("/"),
                         "in": inbound[path], "out": len(edges[path]),
                         "min_reads": reads.get(path), "min_bytes": costs.get(path)}
                  for path in sorted(files)},
    }
    return report, metas, bodies, folders, edges


def _snapshot_files(root, revision):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.PIPE)

    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    names = {}
    skipped = 0
    for row in git("ls-tree", "-rz", commit).split(b"\0"):
        if not row:
            continue
        meta, raw = row.split(b"\t", 1)
        if not raw.endswith(b".md"):
            continue
        mode, _, oid = meta.split()
        name = _nfc(raw.decode())
        if mode not in (b"100644", b"100755") or any(p.startswith(".") or p == "__pycache__" for p in name.split("/")):
            skipped += 1
        elif name in names:
            raise ValueError(f"ambiguous spelling: {name}")
        else:
            names[name] = oid.decode()
    if ROUTER not in names:
        raise ValueError(f"missing root {ROUTER}")
    router = git("cat-file", "blob", names[ROUTER])
    try:
        _, body = parse_frontmatter(router.decode("utf-8-sig"))
    except (ValueError, UnicodeError, YAMLError, RecursionError):
        body = ""
    held = {_normal(m[1]) for line in body_lines(body)
            if (m := re.match(r"Form:\s*([^/]+)/\s+none:", line))}
    files = {path: router if path == ROUTER else git("cat-file", "blob", oid)
             for path, oid in names.items() if _normal(path.split("/")[0]) not in held}
    return commit, skipped + len(names) - len(files), files


def snapshot(root, revision, entry):
    commit, skipped, files = _snapshot_files(root, revision)
    return {"commit": commit, "skipped_markdown": skipped, **measure(files, entry)}


def _declared_forms(router_body):
    forms = {}
    for line in body_lines(router_body):
        match = _FORM_LINE.match(line)
        if match:
            forms[_normal(match[1])] = match[2]
    return forms


def consumer_audit(
    files,
    entry=None,
    *,
    max_hops=3,
    max_linked_bytes=12_000,
    min_bundle_fan_in=2,
    max_file_bytes=35_000,
):
    """Measure consumer-repo throughput risks with configurable thresholds. Read-only."""
    selected_entry = _nfc(entry) if entry else ("AGENTS.md" if "AGENTS.md" in files else ROUTER)
    base, metas, bodies, folders, edges = _measure(files, selected_entry)
    for name, meta in metas.items():
        try:
            json.dumps(meta, allow_nan=False)
        except (TypeError, ValueError, RecursionError) as error:
            base["malformed_frontmatter"].append({"path": name, "error": str(error)})

    forms = _declared_forms(bodies.get(ROUTER, ""))
    pipeline_dirs = sorted(
        posixpath.dirname(path)
        for path, meta in metas.items()
        if path.count("/") == 2 and posixpath.basename(path) == ROUTER
        and forms.get(_normal(path.split("/", 1)[0])) == "Pipeline" and meta.get("type") == "pipeline"
    )
    active_targets = []
    active_sources = {posixpath.join(pdir, ROUTER) for pdir in pipeline_dirs}
    step_set = set()

    def add_target(path, home, phase):
        owner = metas[path].get("owner")
        metrics = base["paths"][path]
        reads = metrics["min_reads"]
        hops = None if reads is None else reads - 1
        active_sources.add(path)
        active_targets.append({
            "pipeline": home,
            "path": path,
            "owner": owner if isinstance(owner, str) else None,
            "phase": phase if isinstance(phase, str) else None,
            "bytes": metrics["bytes"],
            "min_reads": reads,
            "hops": hops,
            "min_bytes": metrics["min_bytes"],
            "exceeds_max_hops": hops is None or hops > max_hops,
        })

    for pdir in pipeline_dirs:
        prefix = pdir + "/"
        for path, meta in metas.items():
            if not path.startswith(prefix):
                continue
            parts = path[len(prefix):].split("/")
            is_flat = len(parts) == 1 and parts[0].endswith(".md") and STEP_NAME.fullmatch(parts[0][:-3])
            is_pkg = len(parts) == 2 and parts[1] == ROUTER and STEP_NAME.fullmatch(parts[0])
            if is_flat or is_pkg:
                step_set.add(path)
                add_target(path, pdir, meta.get("phase"))

    # Capability homes route to their operational entries. Checks are not operational.
    for path, meta in metas.items():
        top = _normal(path.split("/", 1)[0]) if "/" in path else ""
        if top == "processes" and meta.get("type") == "step":
            add_target(path, top, meta.get("phase") or "step")
        elif top == "hauptprozesse" and meta.get("type") == "arbeitsschritt":
            add_target(path, top, "arbeitsschritt")
        elif forms.get(top) == "Capability" and posixpath.basename(path) == ROUTER:
            active_sources.add(path)
            if path.count("/") >= 2:
                add_target(path, top, meta.get("type") or "Capability")

    linked_monoliths = []
    step_linked_bytes = {}
    context_map_leaks = []
    for src in sorted(active_sources):
        seen = set()
        leaks = {}
        linked_bytes = 0
        for link in _links(bodies[src]):
            target, fragment = _resolve_link(src, link, folders)
            # Even a missing, differently cased or non-Markdown path can cross a form boundary.
            relative = target
            if relative is None:
                relative, fragment = _resolve_link(src, link, folders, require_folders=False)
            if relative and forms.get(_normal(relative.split("/", 1)[0])) == "Context Map":
                leaks.setdefault(relative, {
                    "source": src, "target": relative, "fragment": fragment,
                    "bytes": len(files[relative]) if relative in files else None,
                })
            if target not in files or target == src or target in seen or target in step_set:
                continue
            seen.add(target)
            size = len(files[target])
            linked_bytes += size
            if size > max_linked_bytes:
                linked_monoliths.append({"source": src, "target": target, "bytes": size, "fragment": fragment})
        context_map_leaks.extend(leaks.values())
        if src in step_set:
            step_linked_bytes[src] = linked_bytes

    bundle_roots = {root for root, kind in forms.items() if kind == "Knowledge Bundle"}
    bundle_inbound_active = Counter()
    bundle_inbound_external = Counter()
    for src, targets in edges.items():
        src_root = _normal(src.split("/", 1)[0]) if "/" in src else ""
        for target in targets:
            target_root = _normal(target.split("/", 1)[0]) if "/" in target else ""
            if target_root not in bundle_roots or posixpath.basename(target) == ROUTER:
                continue
            if src_root != target_root:
                bundle_inbound_external[target] += 1
            if src in active_sources:
                bundle_inbound_active[target] += 1

    knowledge_bundle_fan_in = []
    for path in sorted(files):
        root_dir = _normal(path.split("/", 1)[0]) if "/" in path else ""
        if root_dir not in bundle_roots or posixpath.basename(path) == ROUTER:
            continue
        active_in = bundle_inbound_active[path]
        ext_in = bundle_inbound_external[path]
        knowledge_bundle_fan_in.append({
            "path": path,
            "bytes": len(files[path]),
            "active_fan_in": active_in,
            "external_fan_in": ext_in,
            "low_fan_in": active_in < min_bundle_fan_in,
        })

    oversized_files = [
        {"path": path, "bytes": len(files[path])}
        for path in sorted(files)
        if len(files[path]) > max_file_bytes
    ]
    reachable_hops = [item["hops"] for item in active_targets if item["hops"] is not None]
    return {
        "entry": selected_entry,
        "thresholds": {
            "max_hops": max_hops,
            "max_linked_bytes": max_linked_bytes,
            "min_bundle_fan_in": min_bundle_fan_in,
            "max_file_bytes": max_file_bytes,
        },
        "declared_forms": forms,
        "summary": {
            "files": base["files"],
            "bytes": base["bytes"],
            "unreachable": base["unreachable"],
            "broken_anchors": len(base["broken_anchors"]),
            "malformed_frontmatter": len(base["malformed_frontmatter"]),
            "pipelines": len(pipeline_dirs),
            "active_targets": len(active_targets),
            "max_target_hops": max(reachable_hops) if reachable_hops else None,
            "targets_over_max_hops": sum(1 for item in active_targets if item["exceeds_max_hops"]),
            "linked_monoliths": len(linked_monoliths),
            "context_map_leaks": len(context_map_leaks),
            "low_fan_in_bundle_files": sum(1 for item in knowledge_bundle_fan_in if item["low_fan_in"]),
            "oversized_files": len(oversized_files),
        },
        "cold_walk_targets": active_targets,
        "step_direct_linked_bytes": step_linked_bytes,
        "linked_monoliths": linked_monoliths,
        "context_map_leaks": context_map_leaks,
        "knowledge_bundle_fan_in": knowledge_bundle_fan_in,
        "oversized_files": oversized_files,
        "broken_anchors": base["broken_anchors"],
        "malformed_frontmatter": base["malformed_frontmatter"],
    }


def consumer_snapshot(root, revision, entry=None, **thresholds):
    commit, skipped, files = _snapshot_files(root, revision)
    report = consumer_audit(files, entry, **thresholds)
    report["summary"]["skipped_markdown"] = skipped
    return {"commit": commit, **report}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("revisions", nargs="*", default=["HEAD"])
    parser.add_argument("--entry", default=None)
    parser.add_argument("--consumer", action="store_true", help="Run consumer-repo throughput audit")
    parser.add_argument("--max-hops", type=int, default=3)
    parser.add_argument("--max-linked-bytes", type=int, default=12_000)
    parser.add_argument("--min-bundle-fan-in", type=int, default=2)
    parser.add_argument("--max-file-bytes", type=int, default=35_000)
    args = parser.parse_args()
    for flag, minimum in (("max-hops", 0), ("max-linked-bytes", 1), ("min-bundle-fan-in", 0), ("max-file-bytes", 1)):
        if getattr(args, flag.replace("-", "_")) < minimum:
            parser.error(f"--{flag} must be >= {minimum}")
    try:
        if args.consumer:
            reports = [
                consumer_snapshot(
                    args.workspace,
                    ref,
                    args.entry,
                    max_hops=args.max_hops,
                    max_linked_bytes=args.max_linked_bytes,
                    min_bundle_fan_in=args.min_bundle_fan_in,
                    max_file_bytes=args.max_file_bytes,
                )
                for ref in args.revisions
            ]
        else:
            entry = args.entry or ROUTER
            reports = [snapshot(args.workspace, ref, entry) for ref in args.revisions]
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.output or b"").decode("utf-8", errors="replace").strip()
        raise SystemExit(
            f"navigation: {args.workspace!r} requires a readable Git repository and revision"
            + (f" ({detail})" if detail else "")
        ) from error
    except (OSError, ValueError) as error:
        raise SystemExit(f"navigation: {error}") from error
    print(json.dumps(reports, ensure_ascii=False, indent=2, allow_nan=False))
