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


def _resolve_link(name, link, folders):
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
        if path not in folders:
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
    bodies = {}
    malformed_frontmatter = []
    for name in sorted(files):
        data = files[name]
        try:
            _, body = parse_frontmatter(data.decode("utf-8-sig"))
        except (ValueError, UnicodeError, YAMLError, RecursionError) as error:
            malformed_frontmatter.append({"path": name, "error": str(error)})
            body = ""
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
    return {
        "entry": entry, "files": len(files), "bytes": sum(sizes.values()),
        "edges": sum(inbound.values()), "unreachable": len(files) - len(reads),
        "malformed_frontmatter": malformed_frontmatter,
        "broken_anchors": broken_anchors,
        "paths": {path: {"bytes": sizes[path], "depth": path.count("/"),
                         "in": inbound[path], "out": len(edges[path]),
                         "min_reads": reads.get(path), "min_bytes": costs.get(path)}
                  for path in sorted(files)},
    }


def snapshot(root, revision, entry):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args])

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
    return {"commit": commit, "skipped_markdown": skipped + len(names) - len(files),
            **measure(files, entry)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("revisions", nargs="*", default=["HEAD"])
    parser.add_argument("--entry", default=ROUTER)
    args = parser.parse_args()
    print(json.dumps([snapshot(args.workspace, ref, args.entry) for ref in args.revisions],
                     ensure_ascii=False, indent=2))
