"""Fix one immutable selection and turn it into page models.

A Hauptprozess is copied first, so Core and the view see the same bytes. A Vorgang is
drawn on the Git tree it binds. A workspace is the inventory of every entry under
hauptprozesse/ and vorgaenge/, each its own selection, plus working files from declared
Context Maps, Record Libraries and views. If the
inventory, an Ist-Prozess file or HEAD changes while the view is generated, nothing is written. Known limit: a Vorgang is validated on
live workspace files; its whole folder must be byte-identical before validation and after
reading, but a change undone in between stays undetected.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from .project import SUBJECT_HEADINGS
from impacts_protocol.generator import WORKSPACE_FOLDERS
from impacts_protocol.io import load_frontmatter, load_frontmatter_and_body
from impacts_protocol.hashing import _has_symlink_component
from impacts_protocol.topology import (
    NAVIGATION,
    blocks_vorgaenge,
    body_lines,
    git_ignored,
    is_ignored,
    parse_form_token,
)
from impacts_protocol.validator import SCHEMA_REGISTRY, validate

# Private on purpose: a bound revision must be materialized exactly as the validator does.
from impacts_protocol.validator import _materialize_tree

from . import project
from .read import Unreadable, issue_list, read_hauptprozess, read_file, read_vorgang

FORMAT = "impacts-view/5"
TREE = re.compile(r"git-tree:([0-9a-f]{40}|[0-9a-f]{64})")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
OUTPUT_TEXT_EXTS = frozenset({".md", ".txt", ".json", ".yaml", ".yml", ".csv"})
OUTPUT_PREVIEW_LIMIT = 12_000
VIEW_LINE = re.compile(r"^View:[ \t]+(.+?)(?:[ \t]+\|[ \t]+(.+?))?[ \t]*$")
BRIDGE_PREFIXES = ("Reality and Leistungsstückliste bridge:", "Realitäts- und Leistungsstücklisten-Brücke:")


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
    """hauptprozess, vorgang or workspace, from the selected path and its frontmatter type."""
    path = path.resolve()
    if path.is_file():
        if path.name == "CONTEXT.md" and path.parent.parent.name == "vorgaenge":
            return "vorgang"
        raise SystemExit(f"{path}: select a Hauptprozess folder, a workspace folder or vorgaenge/<slug>/CONTEXT.md")
    try:
        kind = load_frontmatter(path / "CONTEXT.md").get("type")
    except (OSError, ValueError) as error:
        raise SystemExit(f"{path}: cannot read CONTEXT.md: {error}")
    if kind in ("workspace", "hauptprozess"):
        return "workspace" if kind == "workspace" else "hauptprozess"
    raise SystemExit(f"{path}: CONTEXT.md type must be workspace or hauptprozess, found {kind!r}")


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
def hauptprozess_copy(root: Path):
    """Copy only what Core allows in a Hauptprozess tree: folders, CONTEXT.md and symlinks (which Core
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


def hauptprozess_page(root: Path, algorithm: str | None = None) -> dict:
    """`algorithm` is the workspace's Git object format; given, the page records the tree id of
    the bytes it actually read."""
    selection = {"hauptprozess": root.name, "folder": root.name, "revision": None, "vorgang": None, "tree": None}
    try:
        with hauptprozess_copy(root.resolve()) as (copy, unknown):
            if unknown:
                return refused("hauptprozess", selection, [{"code": "structure.level", "path": p,
                                                           "message": "Unknown Hauptprozess entry"} for p in unknown])
            issues, nodes = read_hauptprozess(copy, root.name, check_slug=True)
            if algorithm and not issues:
                selection["tree"] = tree_oid(copy, algorithm)
    except (Unreadable, OSError, ValueError) as error:
        return unreadable("hauptprozess", selection, root.name, error)
    if issues:
        return refused("hauptprozess", selection, issues)
    project.annotate(nodes)
    selection.update(hauptprozess=nodes[0]["id"], revision=digest(nodes))
    return {"format": FORMAT, "kind": "hauptprozess", "selection": selection, "issues": [],
            "nodes": nodes, "vorgang": None, "view": None, "stand": project.stand(nodes, None, None),
            "map": project.map_tree(nodes, None, None)}


def vorgang_issues(report, vorgang_rel: str) -> list[dict]:
    """A bad workspace or case root can prevent discovery. Topology is independent."""
    return issue_list([
        issue for issue in report.issues
        if issue.path == vorgang_rel or issue.path.startswith(vorgang_rel + "/") or blocks_vorgaenge(issue)
    ])


def hauptprozess_notes(report, rel: str) -> list[dict]:
    """Navigation findings inside one Hauptprozess folder, such as a broken body link: shown on
    its page as notes; they never refuse it."""
    return issue_list([i for i in report.issues if i.path.startswith(rel + "/") and i.code in NAVIGATION])


def bound_hauptprozess(workspace: Path, revision: str, cache: dict) -> tuple[list[dict], list[dict]]:
    """A bound tree is immutable; read it once per generation."""
    if revision not in cache:
        with TemporaryDirectory(prefix="impacts-view-") as folder:
            if not _materialize_tree(workspace, TREE.fullmatch(revision).group(1), Path(folder)):
                raise Unreadable(f"cannot read {revision}")
            cache[revision] = read_hauptprozess(Path(folder), revision, check_slug=False)
            project.annotate(cache[revision][1])
    return cache[revision]


def legacy_vorgang_projection(path: Path, workspace: Path, forms: dict[str, str]) -> dict | None:
    """Best-effort read projection for a `not_judged` Vorgang (`binding.md#snapshot-and-provenance`).
    Never adds Core issues and never counts as checked by this release."""
    rel = path.relative_to(workspace).as_posix()
    try:
        if path.is_symlink() or not path.is_file() or _has_symlink_component(path, workspace):
            return None
        content = read_file(path, rel)
    except (Unreadable, OSError, ValueError, yaml.YAMLError):
        return None
    meta = content["meta"] if isinstance(content.get("meta"), dict) else {}
    raw_entries = meta.get("laufpfad") if isinstance(meta.get("laufpfad"), list) else []
    entries = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        item = {key: entry[key] for key in ("arbeitsschritt_ref", "nummer", "status", "gewaehlte_route", "status_seit")
                if key in entry}
        if isinstance(entry.get("wiedereinstieg"), dict):
            item["wiedereinstieg"] = {k: entry["wiedereinstieg"][k]
                                      for k in ("ausloeser", "faellig", "continuation_ref")
                                      if k in entry["wiedereinstieg"]}
        if isinstance(entry.get("geschrieben"), list):
            item["geschrieben"] = [ref for ref in entry["geschrieben"] if isinstance(ref, dict) and "pfad" in ref]
        entries.append(item)
    return {
        "id": meta.get("id") if isinstance(meta.get("id"), str) else None,
        "title": content.get("title"),
        "protocol": meta.get("protocol") if isinstance(meta.get("protocol"), str) else None,
        "hauptprozess_revision": meta.get("hauptprozess_revision") if isinstance(meta.get("hauptprozess_revision"), str) else None,
        "subject": subject_record(path, workspace, forms),
        "laufpfad": entries,
        "sections": content.get("sections", []),
        "path": rel,
        "sha256": content.get("sha256"),
    }


def _read_output_preview(target: Path, vorgang_dir: Path, workspace: Path) -> tuple[str | None, bool, str | None]:
    """Read a bounded UTF-8 text preview from a regular file inside `vorgang_dir`, without symlinks."""
    try:
        if target.is_symlink() or not target.is_file() or _has_symlink_component(target, workspace):
            return None, False, None
        resolved = target.resolve()
        if not resolved.is_relative_to(vorgang_dir.resolve()):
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


def attempt_outputs(vorgang_dir: Path, workspace: Path, laufpfad: list[dict]) -> list[list[dict]]:
    """Readable previews for declared `geschrieben` outputs and open-attempt drafts (labelled draft=True)."""
    all_outputs: list[list[dict]] = []
    for entry in laufpfad:
        items: list[dict] = []
        seen: set[str] = set()
        for ref in entry.get("geschrieben") or []:
            if not isinstance(ref, dict) or not isinstance(ref.get("pfad"), str):
                continue
            rel = ref["pfad"]
            seen.add(rel)
            preview, truncated, _ = _read_output_preview(workspace / rel, vorgang_dir, workspace)
            items.append({
                "pfad": rel,
                "sha256": ref.get("sha256"),
                "draft": False,
                "preview": preview,
                "truncated": truncated,
            })
        if entry.get("status") in ("aktiv", "wartend"):
            step_ref = str(entry.get("arbeitsschritt_ref") or "")
            step_slug = step_ref.split(":", 1)[1] if ":" in step_ref else step_ref
            nummer = entry.get("nummer")
            if step_slug and isinstance(nummer, int):
                out_dir = vorgang_dir / step_slug / f"{nummer:03d}" / "output"
                if out_dir.is_dir() and not out_dir.is_symlink() and not _has_symlink_component(out_dir, workspace):
                    for candidate in sorted(out_dir.rglob("*")):
                        if candidate.is_symlink() or not candidate.is_file():
                            continue
                        rel = candidate.relative_to(workspace).as_posix()
                        if rel in seen:
                            continue
                        seen.add(rel)
                        preview, truncated, digest_hex = _read_output_preview(candidate, vorgang_dir, workspace)
                        items.append({
                            "pfad": rel,
                            "sha256": digest_hex,
                            "draft": True,
                            "preview": preview,
                            "truncated": truncated,
                        })
        all_outputs.append(items)
    return all_outputs


def vorgang_page(path: Path, workspace: Path, report, before: dict | Exception, cache: dict) -> dict:
    """`report` is Core's validation of `workspace`; `before` is the Vorgang folder's state captured before it."""
    vorgang_rel = path.parent.relative_to(workspace).as_posix()
    selection = {"hauptprozess": None, "revision": None, "vorgang": vorgang_rel}
    skipped = [item for item in report.not_judged if item.path == f"{vorgang_rel}/CONTEXT.md"]
    if not skipped and not report.workspace_judged:
        skipped = [item for item in report.not_judged if item.path == "CONTEXT.md" and not item.reason]
    if skipped:
        item = skipped[0]
        direct_issues = vorgang_issues(report, vorgang_rel)
        model = {"format": FORMAT, "kind": "vorgang", "selection": selection, "issues": direct_issues,
                 "not_judged": {"path": item.path, "protocol": item.protocol,
                                "validator_protocol": item.validator_protocol, "message": item.message}}
        legacy = legacy_vorgang_projection(path, workspace, report.top_level_forms)
        if legacy is not None:
            model["legacy"] = legacy
        return model
    issues = vorgang_issues(report, vorgang_rel)
    if issues:
        return refused("vorgang", selection, issues)
    try:
        if isinstance(before, Exception):
            raise before
        vorgang = read_vorgang(path, f"{vorgang_rel}/CONTEXT.md")
        upstream_issues = _upstream_producer_issues(report, vorgang["meta"], vorgang_rel)
        if upstream_issues:
            return refused("vorgang", selection, upstream_issues)
        if before.get("CONTEXT.md") != vorgang["sha256"] or capture(path.parent) != before:
            raise Unreadable(f"{vorgang_rel} changed during generation; generate the view again")
        revision = TREE.fullmatch(str(vorgang["meta"]["hauptprozess_revision"]))
        if revision is None:
            raise Unreadable("the validated Vorgang has no hauptprozess_revision")
        issues, nodes = bound_hauptprozess(workspace, revision.group(0), cache)
    except (Unreadable, OSError, ValueError) as error:
        return unreadable("vorgang", selection, vorgang_rel, error)
    if issues:
        return refused("vorgang", selection, issues)
    selection.update(hauptprozess=nodes[0]["id"], revision=revision.group(0))
    project.annotate([vorgang])
    superseded = f"{vorgang_rel}/CONTEXT.md" in report.superseded
    view = project.phases(nodes, vorgang["meta"]["laufpfad"], superseded=superseded)
    subject = subject_record(path, workspace, report.top_level_forms)
    view["subject_stage"] = subject["stage"] if subject else "open"
    outputs = attempt_outputs(path.parent, workspace, vorgang["meta"]["laufpfad"])
    page = {"format": FORMAT, "kind": "vorgang", "selection": selection, "issues": [], "nodes": nodes, "vorgang": vorgang,
            "subject": subject, "attempt_phases": [project.ATTEMPT_PHASE[e["status"]] for e in vorgang["meta"]["laufpfad"]],
            "view": view, "stand": project.stand(nodes, vorgang, view), "map": project.map_tree(nodes, vorgang, view)}
    if any(outputs):
        page["attempt_outputs"] = outputs
    return page


def subject_record(path: Path, workspace: Path, forms: dict[str, str]) -> dict | None:
    """Resolve the single Subject link; its address is navigation, not a domain identity mapping."""
    try:
        body = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None
    headings = "|".join(re.escape(name) for name in SUBJECT_HEADINGS)
    section = re.search(r"(?ms)^## (?:" + headings + r")\n(.*?)(?=^## |\Z)", body)
    links = re.findall(r"\[[^\]]*\]\(([^)]+)\)", section[1]) if section else []
    if len(links) != 1:
        return None
    relative, _, anchor = links[0].partition("#")
    original = path.parent / relative
    try:
        target = Path(os.path.abspath(original))
        if not target.is_relative_to(workspace) or target == workspace:
            return None
        if forms.get(target.relative_to(workspace).parts[0]) != "Record Library":
            return None
        if _has_symlink_component(original, workspace) or not target.is_file():
            return None
        text = target.read_text(encoding="utf-8")
        stages = record_stages(text)
        if anchor and anchor not in stages:
            return None
        stage = stages.get(anchor, "open")
    except (OSError, UnicodeError, RuntimeError):
        return None
    return {"record": target.relative_to(workspace.resolve()).as_posix() + ("#" + anchor if anchor else ""),
            "stage": stage}


def _upstream_producer_issues(report, meta: dict, vorgang_rel: str) -> list[dict]:
    """Propagate producer binding/execution/structure failures to any consumer reading its output."""
    producers: set[str] = set()
    entries = meta.get("laufpfad")
    if isinstance(entries, list):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            gelesen = entry.get("gelesen")
            if not isinstance(gelesen, list):
                continue
            for ref in gelesen:
                if not isinstance(ref, dict):
                    continue
                pfad = ref.get("pfad")
                if isinstance(pfad, str) and pfad.startswith("vorgaenge/"):
                    parts = pfad.split("/")
                    if len(parts) >= 2:
                        producer_rel = f"vorgaenge/{parts[1]}"
                        if producer_rel != vorgang_rel:
                            producers.add(producer_rel)
    if not producers:
        return []
    matched = [
        i for i in report.issues
        if i.code not in NAVIGATION
        and any(i.path == p or i.path.startswith(p + "/") for p in producers)
    ]
    return issue_list(matched)


def record_stages(text: str) -> dict[str, str]:
    """W4's Stage/Stufe line or anchored Stage/Stufe column; repeated declarations stay open."""
    lines_list = list(body_lines(text))
    visible = "\n".join(lines_list)
    found = {}
    lines = re.findall(r"(?m)^(?:Stage|Stufe):(.*?)$", visible)
    if lines:
        found[""] = [line.strip() or "open" for line in lines]
    headers = []
    stage_idx = None
    for row in lines_list:
        if not row.startswith("|"):
            headers = []
            stage_idx = None
            continue
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        stage_cols = [i for i, cell in enumerate(cells) if cell in ("Stage", "Stufe")]
        if stage_cols:
            headers = cells
            stage_idx = stage_cols[0] if len(stage_cols) == 1 else None
        elif headers:
            for anchor in re.findall(r"<a id=[\"']([^\"']+)[\"']></a>", row):
                stage = (cells[stage_idx] if stage_idx is not None and len(cells) == len(headers) else "open")
                found.setdefault(anchor, []).append(stage or "open")
    return {anchor: values[0] if len(values) == 1 else "open" for anchor, values in found.items()}


def record_inventory(workspace: Path, forms: dict[str, str], ignored: set[str] | None = None) -> list[dict]:
    """Readable Stage/Stufe records across declared Record Libraries, without following symlinks.

    The digest participates in the generation stability check, not in domain identity.
    """
    skipped = ignored or set()
    found = []
    for folder, form in forms.items():
        root = workspace / folder
        if form != "Record Library" or root.is_symlink() or not root.is_dir() or is_ignored(root, workspace, skipped):
            continue
        for directory, folders, files in os.walk(root, followlinks=False):
            folders[:] = sorted(
                name for name in folders
                if not name.startswith(".")
                and not Path(directory, name).is_symlink()
                and not is_ignored(Path(directory, name), workspace, skipped)
            )
            for name in sorted(files):
                if name.startswith("."):
                    continue
                path = Path(directory, name)
                if path.suffix != ".md" or path.is_symlink() or not path.is_file() or is_ignored(path, workspace, skipped):
                    continue
                try:
                    data = path.read_bytes()
                    stages = record_stages(data.decode("utf-8"))
                except (OSError, UnicodeError) as error:
                    raise SystemExit(f"cannot read record {path}: {error}") from error
                rel = path.relative_to(workspace).as_posix()
                found.extend({"record": rel + ("#" + anchor if anchor else ""), "stage": stage,
                              "sha256": hashlib.sha256(data).hexdigest()} for anchor, stage in stages.items())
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
        page = page_name("s", slug, used)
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
    """Every entry of a Vorgang folder with its content hash or link target; the Vorgang's evidence included."""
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


def single_vorgang(path: Path) -> dict:
    path = path.resolve()
    workspace = workspace_of(path.parent)
    if workspace is None or path.parent.parent != workspace / "vorgaenge":
        raise SystemExit("a Vorgang must be <git workspace>/vorgaenge/<slug>/CONTEXT.md; Core validates no other place")
    before = capture(path.parent)
    return vorgang_page(path, workspace, validate(workspace), before, {})


def page_name(prefix: str, slug: str, used: set[str]) -> str:
    readable = SLUG.fullmatch(slug) and len(slug) <= 200  # stay well below the usual 255-byte file name limit
    name = f"{prefix}-{slug}.html" if readable else f"{prefix}-{hashlib.sha256(slug.encode()).hexdigest()[:12]}.html"
    if name in used:
        raise SystemExit(f"two selections would share the page {name}")
    used.add(name)
    return name


def kind_of_entry(path: Path) -> str:
    mode = os.lstat(path).st_mode
    return "link" if stat.S_ISLNK(mode) else "dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode) else "special"


def _is_candidate_hauptprozess(folder: Path) -> bool:
    context = folder / "CONTEXT.md"
    try:
        if not context.is_file() or context.is_symlink():
            return False
        return load_frontmatter(context).get("type") == "hauptprozess"
    except (OSError, ValueError, yaml.YAMLError):
        return False


def _is_bridge_content(path: Path, content: dict) -> bool:
    meta = content.get("meta") if isinstance(content.get("meta"), dict) else {}
    if meta.get("type") == "bridge":
        return True
    if meta.get("type") is not None:
        return False
    name = path.name.lower()
    title = (content.get("title") or "").strip()
    return name == "bridge.md" or name.endswith("-bridge.md") or title.startswith(BRIDGE_PREFIXES)


def _is_renderable_analysis(path: Path, rel: str) -> bool:
    try:
        content = read_file(path, rel)
    except (Unreadable, OSError, ValueError, yaml.YAMLError):
        return False
    meta = content.get("meta") if isinstance(content.get("meta"), dict) else {}
    return meta.get("type") == "ist-prozess" or _is_bridge_content(path, content)


def _nested_analysis_files(
    base: Path, folder: Path, *, workspace: Path | None = None, ignored: set[str] | None = None
) -> list[tuple[str, str, str]]:
    """Collect nested `ist-prozess` or `bridge` Markdown files under a Context Map entry without following symlinks."""
    root = workspace or base.parent
    skipped = ignored or set()
    if is_ignored(folder, root, skipped) or _is_candidate_hauptprozess(folder):
        return []
    found: list[tuple[str, str, str]] = []
    for directory, subdirs, files in os.walk(folder, followlinks=False):
        subdirs[:] = sorted(name for name in subdirs
                            if not name.startswith((".", "_"))
                            and not Path(directory, name).is_symlink()
                            and not is_ignored(Path(directory, name), root, skipped)
                            and not _is_candidate_hauptprozess(Path(directory, name)))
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
        if not line.startswith("Form:"):
            continue
        match = re.match(r"Form:[ \t]+([^/\s\\]+)/[ \t]+(.+?)[ \t]*$", line)
        if not match:
            continue
        folder, rest = match.group(1), match.group(2)
        if folder in {".", ".."}:
            continue
        if rest.startswith("none:"):
            held.add(folder.casefold())
            forms[folder] = "none"
            continue
        if folder.casefold() in held:
            continue
        token, _ = parse_form_token(rest)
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
                if name.startswith("."):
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
    """Inventory Core collections before validation, including malformed entries."""
    found = {}
    for folder in WORKSPACE_FOLDERS:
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


def ist_page(path: Path, rel: str) -> dict:
    """The page model of one Ist-Prozess or Bridge file, or why the file is not one."""
    selection = {"ist_prozess": rel, "revision": "working-tree"}
    try:
        content = read_file(path, rel)
    except (Unreadable, OSError, ValueError, yaml.YAMLError) as error:
        return unreadable("ist-prozess", selection, rel, error)
    kind = content["meta"].get("type") if isinstance(content["meta"], dict) else None
    is_bridge = _is_bridge_content(path, content)
    if kind != "ist-prozess" and not is_bridge:
        return {"reason": "wrong-type", "type": kind} if kind is not None else {"reason": "missing-type"}
    node = {"id": rel, "kind": "ist-prozess", "parent": None, "children": [], **content}
    model = {"format": FORMAT, "kind": "ist-prozess", "selection": selection, "issues": [],
             "nodes": [node], "necessity": project.necessity(node)}
    if is_bridge:
        model["bridge"] = True
    return model


def ist_pages(base: Path, listing: list[tuple[str, str, str]], used: set[str], pages: dict) -> list[dict]:
    """Each Ist-Prozess or Bridge file becomes its own page; every other entry is listed with its reason."""
    skipped = []
    for name, kind, third in listing:
        rel = third if name == "." else f"{base.name}/{name}"
        reason = kind if kind in SKIPPED else (None if name.endswith(".md") else "not-markdown")
        model = {"reason": reason} if reason else ist_page(base / name, rel)
        if "reason" in model:
            skipped.append({"file": rel, **model})
        else:
            slug = name.removesuffix(".md").replace("/", "-") if base.name == "analyse" else rel
            pages[page_name("i", slug, used)] = model
    return skipped


def entry_issues(report, rel: str, kind: str) -> list[dict]:
    issues = issue_list([i for i in report.issues if i.path == rel or i.path.startswith(rel + "/")])
    message = {"link": "is a symlink", "file": "is a file, not a folder"}[kind]
    return issues or [{"code": "structure.level", "path": rel, "message": message}]


def workspace_site(workspace: Path, only: set[str] | None = None) -> dict[str, dict]:
    """Every Hauptprozess and every Vorgang as its own page, plus an overview as index.html.
    With `only`, just the pages of those vorgaenge/ entries, each equal to its page in the full site."""
    workspace = workspace.resolve()
    if workspace_of(workspace) != workspace:
        raise SystemExit(f"{workspace} must be the root of a Git repository; Core resolves bound Vorgänge there")
    algorithm = git(workspace, "rev-parse", "--show-object-format") or "sha1"
    def state():
        ignored = git_ignored(workspace)
        hp_tree = _tree_snapshot(workspace / "hauptprozesse", workspace, ignored) if only is None else {}
        return (inventory(workspace), git(workspace, "rev-parse", "--verify", "-q", "HEAD"),
                entry_state(workspace / "CONTEXT.md"), hp_tree)

    first = state()
    if only is not None and (unknown := sorted(only - {name for name, _ in first[0]["vorgaenge"]})):
        raise SystemExit(f"no entry in vorgaenge/ is named {', '.join(unknown)}")
    chosen = lambda name: only is None or name in only
    vorgaenge = {name: capture(workspace / "vorgaenge" / name) for name, kind in first[0]["vorgaenge"]
                 if kind == "dir" and chosen(name)}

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
            "the workspace inventory, an Ist-Prozess file, a record or HEAD changed while the view was generated; "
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
    for name, kind in first[0]["hauptprozesse"] if only is None else []:
        rel = f"hauptprozesse/{name}"
        page = page_name("a", name, used)
        pages[page] = hauptprozess_page(workspace / rel, algorithm) if kind == "dir" else \
            refused("hauptprozess", {"hauptprozess": name, "folder": name, "revision": None, "vorgang": None, "tree": None},
                    entry_issues(report, rel, kind))
        # Notes come from the workspace report, so only the workspace site carries them,
        # on a shown and on a refused page alike.
        if kind == "dir" and (notes := hauptprozess_notes(report, rel)):
            pages[page]["notes"] = notes
        heads[name] = git(workspace, "rev-parse", f"{first[1]}:{rel}") if first[1] else None
    for name, kind in first[0]["vorgaenge"]:
        rel = f"vorgaenge/{name}"
        page = page_name("v", name, used)  # named for every entry, so a selected page keeps its full-site name
        if not chosen(name):
            continue
        pages[page] = vorgang_page(workspace / rel / "CONTEXT.md", workspace, report, vorgaenge[name], cache) if kind == "dir" else \
            refused("vorgang", {"hauptprozess": None, "revision": None, "vorgang": rel}, entry_issues(report, rel, kind))
    skipped = [item for base, items in maps.items()
               for item in ist_pages(base, items, used, pages)] if maps else None
    system_views = system_view_pages(workspace, views, used, pages)
    if state() != first or snapshot_sources(report.top_level_forms) != (maps, records, views, pipelines):
        raise SystemExit("the workspace inventory, an Ist-Prozess file, a record or HEAD changed while the view was generated; "
                         "nothing was written")
    if only is None:
        known = {f"{folder}/{name}" for folder in WORKSPACE_FOLDERS for name, _ in first[0][folder]}
        not_judged_vorgaenge = {
            "/".join(item.path.split("/")[:2])
            for item in report.not_judged
            if item.path.startswith("vorgaenge/")
        }
        workspace_issues = [
            i for i in issue_list(report.issues)
            if not i["path"].startswith(tuple(f + "/" for f in WORKSPACE_FOLDERS))
            or "/".join(i["path"].split("/")[:2]) not in known
            or "/".join(i["path"].split("/")[:2]) in not_judged_vorgaenge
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
        project.link_ist(pages)
        pages["index.html"] = project.overview(
            workspace.name, pages, heads, workspace_issues, bool(first[1]), skipped,
            SCHEMA_REGISTRY.schemas(), records=records, system_views=system_views,
            workspace_judged=report.workspace_judged, pin=report.pin, release=report.release,
            not_judged=root_not_judged,
        )
        if report.plans:
            pages["index.html"]["plans"] = list(report.plans)
    for name, model in pages.items():
        model["site"] = {"index": "index.html", "self": name}
    return pages
