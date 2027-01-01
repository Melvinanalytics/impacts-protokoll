"""Workspace levels: each declares its form, and its entries follow that form's shape."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import os
import re
import subprocess
import unicodedata
from typing import Iterable
from urllib.parse import unquote

from yaml import YAMLError

from .generator import WORKSPACE_FOLDERS
from .io import load_frontmatter_and_body
from .model import Issue
from .plan import read_plan

LEVEL_FORMS = ("Record Library", "Knowledge Bundle", "Context Map")
CODE_FORMS = ("Capability", "Tool", "Check")
FIXED_FORMS = {"records": "Record Library", "foundations": "Knowledge Bundle", "analysis": "Context Map", "capabilities": "Capability"}
_UNIT_FORM_RE = re.compile(rf"({'|'.join(map(re.escape, (*LEVEL_FORMS, 'Pipeline')))}) per (\S.*)")
_HOLD_ATTEMPT_RE = re.compile(r"none:[ \t]*\S.*")
CORE_FOLDERS = frozenset((*WORKSPACE_FOLDERS, "hauptprozesse", "vorgaenge"))
IMPLICIT = set(CORE_FOLDERS) | {"__pycache__"}
ROOT_STANDARD_DOCS = frozenset({"agents.md", "claude.md", "gemini.md", "context.md", "readme.md", "contributing.md", "changelog.md", "license.md"})
DATED = re.compile(r"\d{4}-\d{2}-\d{2}")
SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
ROUTER = "CONTEXT.md"
# Navigation notes within a definition are shown on its page.
NAVIGATION = frozenset({"topology.link_missing", "topology.link_broken", "topology.link_unindexed",
                        "topology.router_sections", "topology.router_size", "topology.table_contract"})
SECTIONS = (("Overview", "Übersicht"), ("What to load", "Was laden"))
ROUTER_BYTES = 24_000  # three quarters of the 8,000-token Knowledge Walk budget at about 4 bytes per token
HEADING = re.compile(r" {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
CONTRACT = re.compile(r"<!--[ \t]*impacts:table-contract\b(.*?)-->", re.DOTALL)
CONTRACT_FIELD = re.compile(r'\s+(heading|columns)="([^"\n]+)"')


def body_lines(body: str) -> Iterable[str]:
    """Yield visible Markdown outside comments and code, preserving indentation."""
    return _visible(body, mask_code=" ").split("\n")


def visible_lines(body: str) -> list[str]:
    """Return visible Markdown lines outside fences, indented code, comments and HTML raw/code
    containers, preserving inline code spans."""
    return _visible(body, mask_code=None).split("\n")


def _visible(body: str, *, mask_code: str | None) -> str:
    """Text outside fences, indented code blocks, comments and HTML raw/code containers;
    inline code is masked or kept as written. Masking keeps column-zero rules; a comment
    or raw HTML block keeps its line breaks or a space so split tokens never glue."""
    parts = []
    for kind, text in segments(body):
        if kind == "text" or kind == "code" and not mask_code:
            parts.append(text)
        elif kind == "code":
            parts.append(re.sub(r"[^\n]", mask_code, text))
        elif kind in ("comment", "html_raw"):
            parts.append("\n" * text.count("\n") or " ")
    return "".join(parts)


FENCE = re.compile(r"(`{3,}|~{3,})(.*)")
ATX_HEADING = re.compile(r"#{1,6}(?:[ \t]+.*|[ \t]*)$")
THEMATIC_BREAK = re.compile(r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
SETEXT_UNDERLINE = re.compile(r"(?:=+|-+)[ \t]*$")
LIST_ITEM = re.compile(r"(?:[-+*]|\d{1,9}[.)])(?:([ \t]+)|$)")
HTML_RAW_OPEN = re.compile(r"<(pre|code|script|style|textarea|template)(?:[\s/][^>]*)?>", re.IGNORECASE | re.DOTALL)
SPECIAL = re.compile(r"`+|<!--|<(?:pre|code|script|style|textarea|template)(?=[\s/>])|\n", re.IGNORECASE)
# A code span stays in its paragraph: a blank line, a fence or a heading line ends it.
PARAGRAPH_END = re.compile(r"\n(?=[ \t]*(?:\n|\Z)| {0,3}(?:`{3,}|~{3,}|#{1,6}(?:[ \t]|\n|\Z)))")


def _col_width(text: str, start: int = 0) -> int:
    """Advance column position across `text`, expanding tabs to 4-column stops."""
    col = start
    for ch in text:
        col = (col // 4 + 1) * 4 if ch == "\t" else col + 1
    return col


def _leading_indent(line: str) -> tuple[int, int]:
    """Return (column_width, char_index) of leading spaces/tabs on `line`."""
    col = 0
    idx = 0
    n = len(line)
    while idx < n and line[idx] in " \t":
        col = (col // 4 + 1) * 4 if line[idx] == "\t" else col + 1
        idx += 1
    return col, idx


def _match_fence_containers(
    close_raw: str, containers: list[tuple[str, int]]
) -> tuple[int, int, str] | None:
    """Verify active list/blockquote containers on a fence line; return `(min_rel, rel_indent, rest)`."""
    q_base = 0
    c_ind, c_pos = _leading_indent(close_raw)
    n_c = len(close_raw)
    cur_min_rel = 0
    for idx, (kind, req) in enumerate(containers):
        if kind == "list":
            if c_pos >= n_c:
                if any(k == "quote" for k, _ in containers[idx + 1 :]):
                    return None
                return req, 0, ""
            if c_ind - q_base < req:
                return None
            cur_min_rel = req
        else:
            if c_pos >= n_c or close_raw[c_pos] != ">" or c_ind - q_base > cur_min_rel + 3:
                return None
            c_pos += 1
            after_gt = c_ind + 1
            if c_pos < n_c and close_raw[c_pos] == " ":
                c_pos += 1
                c_ind = after_gt + 1
                q_base = c_ind
            elif c_pos < n_c and close_raw[c_pos] == "\t":
                q_base = after_gt + 1
                c_ind = (after_gt // 4 + 1) * 4
                c_pos += 1
            else:
                c_ind = after_gt
                q_base = after_gt
            while c_pos < n_c and close_raw[c_pos] in " \t":
                c_ind = (c_ind // 4 + 1) * 4 if close_raw[c_pos] == "\t" else c_ind + 1
                c_pos += 1
            cur_min_rel = 0
    return cur_min_rel, c_ind - q_base, close_raw[c_pos:]


def segments(body: str) -> list[tuple[str, str]]:
    """Split Markdown in one document-order pass into text, inline code, comment, html_raw
    and fence segments. Whatever opens first wins: a `<!--` or `<pre>` inside a fence or
    inline code span opens nothing, and a `<!--` inside `<pre>` opens no comment. A code
    span closes within its paragraph or not at all. Indented code blocks require a preceding
    blank line or block boundary (ATX heading, thematic break, Setext heading, fence) and
    indentation >= 4 columns past any active list item's or blockquote's content column."""
    body = re.sub(r"\r\n?", "\n", body)
    segments: list[tuple[str, str]] = []
    index, size = 0, len(body)
    can_indent_code = True
    line_has_content = False
    line_ends_block = False
    active_containers: list[tuple[str, int]] = []
    line_content_start = 0
    cur_line_indent = 0
    cur_line_base = 0
    while index < size:
        if index == 0 or body[index - 1] == "\n":
            line_end = body.find("\n", index)
            line_end = size if line_end < 0 else line_end + 1
            raw_line = body[index:line_end].rstrip("\n")
            line_content_start = index
            cur_line_indent = 0
            cur_line_base = 0
            if not raw_line.strip():
                first_q = next(
                    (i for i, (k, _) in enumerate(active_containers) if k == "quote"),
                    len(active_containers),
                )
                del active_containers[first_q:]
                line_ends_block = True
            else:
                indent, first_nonws = _leading_indent(raw_line)
                n_raw = len(raw_line)
                q_base = 0
                cur_min_rel = 0
                matched_len = 0
                for idx, (kind, req) in enumerate(active_containers):
                    if kind == "list":
                        if first_nonws >= n_raw:
                            matched_len = next(
                                (j for j in range(idx + 1, len(active_containers)) if active_containers[j][0] == "quote"),
                                len(active_containers),
                            )
                            break
                        if indent - q_base < req:
                            break
                        cur_min_rel = req
                        matched_len = idx + 1
                    else:
                        if first_nonws >= n_raw or raw_line[first_nonws] != ">" or indent - q_base > cur_min_rel + 3:
                            break
                        first_nonws += 1
                        after_gt = indent + 1
                        if first_nonws < n_raw and raw_line[first_nonws] == " ":
                            first_nonws += 1
                            indent = after_gt + 1
                            q_base = indent
                        elif first_nonws < n_raw and raw_line[first_nonws] == "\t":
                            q_base = after_gt + 1
                            indent = (after_gt // 4 + 1) * 4
                            first_nonws += 1
                        else:
                            indent = after_gt
                            q_base = after_gt
                        while first_nonws < n_raw and raw_line[first_nonws] in " \t":
                            indent = (indent // 4 + 1) * 4 if raw_line[first_nonws] == "\t" else indent + 1
                            first_nonws += 1
                        cur_min_rel = 0
                        matched_len = idx + 1
                if first_nonws >= n_raw:
                    next_q = next(
                        (j for j in range(matched_len, len(active_containers)) if active_containers[j][0] == "quote"),
                        len(active_containers),
                    )
                    del active_containers[next_q:]
                    line_content_start = index + first_nonws
                    line_ends_block = True
                else:
                    had_all_containers = matched_len == len(active_containers)
                    line_containers = list(active_containers[:matched_len])
                    base = q_base + cur_min_rel
                    opened_container = False
                    while first_nonws < n_raw and indent <= base + 3:
                        if raw_line[first_nonws] == ">":
                            opened_container = True
                            line_containers.append(("quote", 0))
                            first_nonws += 1
                            after_gt = indent + 1
                            if first_nonws < n_raw and raw_line[first_nonws] == " ":
                                first_nonws += 1
                                col = after_gt + 1
                                q_base = col
                            elif first_nonws < n_raw and raw_line[first_nonws] == "\t":
                                q_base = after_gt + 1
                                col = (after_gt // 4 + 1) * 4
                                first_nonws += 1
                            else:
                                col = after_gt
                                q_base = after_gt
                            cur_min_rel = 0
                            base = q_base
                            while first_nonws < n_raw and raw_line[first_nonws] in " \t":
                                col = (col // 4 + 1) * 4 if raw_line[first_nonws] == "\t" else col + 1
                                first_nonws += 1
                            indent = col
                            continue
                        rest_here = raw_line[first_nonws:]
                        if THEMATIC_BREAK.fullmatch(rest_here):
                            break
                        item = LIST_ITEM.match(rest_here)
                        if not item or (item.group(1) is None and not (can_indent_code or opened_container)):
                            break
                        opened_container = True
                        if item.group(1) is None:
                            marker_end_col = _col_width(rest_here, indent)
                            content_col = marker_end_col + 1
                            after_ws_col = marker_end_col
                            after_pos = n_raw
                        else:
                            marker_end_col = _col_width(rest_here[: item.start(1)], indent)
                            after_ws_col = _col_width(item.group(1), marker_end_col)
                            spaces_after = after_ws_col - marker_end_col
                            after_pos = first_nonws + item.end()
                            content_col = (
                                marker_end_col + 1
                                if after_pos >= n_raw
                                else marker_end_col + (1 if spaces_after >= 5 else spaces_after)
                            )
                        cur_min_rel = content_col - q_base
                        line_containers.append(("list", cur_min_rel))
                        base = content_col
                        indent = after_ws_col
                        first_nonws = after_pos
                    if can_indent_code or opened_container:
                        active_containers = line_containers
                    line_content_start = index + first_nonws
                    cur_line_indent = indent
                    cur_line_base = base
                    rest = raw_line[first_nonws:]
                    opener = FENCE.match(rest) if rest and indent <= base + 3 else None
                    if opener and not (opener[1][0] == "`" and "`" in opener[2]):
                        active_containers = line_containers
                        fence = opener[1]
                        close = line_end
                        while close < size:
                            end = body.find("\n", close)
                            end = size if end < 0 else end + 1
                            matched = _match_fence_containers(body[close:end].rstrip("\n"), line_containers)
                            if matched is None:
                                break
                            f_min_rel, rel_indent, after_c = matched
                            close = end
                            marker = FENCE.match(after_c) if rel_indent <= f_min_rel + 3 else None
                            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip(" \t"):
                                break
                        segments.append(("fence", body[index:close]))
                        index = close
                        can_indent_code = True
                        line_has_content = False
                        line_ends_block = False
                        continue
                    if (can_indent_code or opened_container) and rest and indent >= base + 4:
                        active_containers = line_containers
                        segments.append(("fence", body[index:line_end]))
                        index = line_end
                        can_indent_code = True
                        line_has_content = False
                        line_ends_block = False
                        continue
                    if not rest:
                        line_ends_block = True
                    elif indent <= base + 3 and (
                        THEMATIC_BREAK.fullmatch(rest)
                        or ATX_HEADING.match(rest)
                        or (not can_indent_code and not opened_container and had_all_containers and SETEXT_UNDERLINE.fullmatch(rest))
                    ):
                        active_containers = line_containers
                        line_ends_block = True
        special = SPECIAL.search(body, index)
        if special is None:
            segments.append(("text", body[index:]))
            break
        if special.start() > index:
            chunk = body[index:special.start()]
            segments.append(("text", chunk))
            if body[max(index, line_content_start) : special.start()].strip():
                line_has_content = True
        token = special[0]
        if token == "\n":
            segments.append(("text", "\n"))
            can_indent_code = (not line_has_content) or line_ends_block
            line_has_content = False
            line_ends_block = False
            index = special.end()
        elif token == "<!--":
            end = body.find("-->", special.end())
            end = size if end < 0 else end + 3
            comment = body[special.start():end]
            segments.append(("comment", comment))
            if "\n" in comment:
                can_indent_code = not line_has_content
                line_has_content = False
                line_ends_block = False
            index = end
        elif token.startswith("<"):
            opened = HTML_RAW_OPEN.match(body, special.start())
            if opened is None:
                segments.append(("text", token))
                line_has_content = True
                index = special.end()
            else:
                if opened[0].rstrip().endswith("/>"):
                    end = opened.end()
                else:
                    tag = opened[1]
                    if tag.lower() in {"script", "style", "textarea"}:
                        close = re.compile(rf"</{tag}\s*>", re.IGNORECASE).search(body, opened.end())
                        end = close.end() if close is not None else None
                    else:
                        nested_re = re.compile(
                            rf"<(/?){tag}(?=[\s/>])((?:\"[^\"]*\"|'[^']*'|[^>\"'])*)(/?)>",
                            re.IGNORECASE | re.DOTALL,
                        )
                        depth = 1
                        end = None
                        for m_tag in nested_re.finditer(body, opened.end()):
                            if m_tag.group(1):
                                depth -= 1
                                if depth == 0:
                                    end = m_tag.end()
                                    break
                            elif not m_tag.group(3):
                                depth += 1
                    if end is None:
                        if special.start() == line_content_start and cur_line_indent <= cur_line_base + 3:
                            end = size
                        else:
                            segments.append(("text", opened[0]))
                            line_has_content = True
                            index = opened.end()
                            continue
                block = body[special.start():end]
                segments.append(("html_raw", block))
                if "\n" in block:
                    can_indent_code = not line_has_content
                    line_has_content = False
                    line_ends_block = False
                index = end
        else:
            end = PARAGRAPH_END.search(body, special.end())
            close = re.compile(r"(?<!`)" + token + r"(?!`)").search(body, special.end(), end.start() if end else size)
            if close is None:
                segments.append(("text", token))
                line_has_content = True
                index = special.end()
            else:
                code = body[special.start():close.end()]
                segments.append(("code", code))
                line_has_content = True
                index = close.end()
    return segments


def git_ignored(root: Path) -> set[str]:
    """Return NFC-normalized relative paths ignored by Git under `root`."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
            capture_output=True,
            check=True,
        )
        return {
            _nfc(name)
            for name in result.stdout.decode("utf-8", errors="surrogateescape").rstrip("\0").split("\0")
            if name
        }
    except (OSError, subprocess.CalledProcessError):
        return set()


def is_ignored(path: Path, root: Path, ignored: set[str]) -> bool:
    """True when `path` (or any ancestor inside `root`) is in Git's ignored set."""
    if not ignored or not path.is_relative_to(root):
        return False
    # Git lists names precomposed (NFC) on macOS; the disk may hold them decomposed.
    name = _nfc(path.relative_to(root).as_posix())
    return (
        name in ignored
        or any(parent.as_posix() + "/" in ignored for parent in Path(name).parents if str(parent) != ".")
        or name + "/" in ignored
    )


def blocks_cases(issue: Issue) -> bool:
    """A non-topology finding outside the Core folders: Core may not have checked any case."""
    return (
        not issue.code.startswith("topology.")
        and issue.path not in ("processes", "hauptprozesse", "vorgaenge")
        and not issue.path.startswith(("processes/", "cases/", "hauptprozesse/", "vorgaenge/"))
    )


@dataclass
class Topology:
    root: Path
    human_pattern: str
    issues: list[Issue] = field(default_factory=list)
    forms: dict[Path, str] = field(default_factory=dict)
    held: list[dict] = field(default_factory=list)
    has_file: dict[Path, bool] = field(default_factory=dict)
    attempted: set[Path] = field(default_factory=set)
    listings: dict[Path, tuple[dict[str, Path], dict[str, Path]]] = field(default_factory=dict)
    anchors: dict[Path, set[str]] = field(default_factory=dict)
    ignored: set[str] = field(default_factory=set)
    # Folder links wait for the walk to end, so every declared level is known when judged.
    folder_links: list[tuple[Path, Path, Path, str]] = field(default_factory=list)
    protocol_source: Path | None = None
    protocol_listings: dict[Path, tuple[dict[str, Path], dict[str, Path]]] = field(default_factory=dict)
    protocol_citations: dict[Path, int] = field(default_factory=dict)
    plans: list[dict] = field(default_factory=list)

    @property
    def protocol_citations_checked(self) -> int | None:
        return sum(self.protocol_citations.values()) if self.protocol_citations else None

    def skip(self, path: Path) -> bool:
        return is_ignored(path, self.root, self.ignored)

    def add(self, code: str, path: Path, message: str) -> None:
        self.issues.append(Issue(code, _safe(path.relative_to(self.root).as_posix() or "."), _safe(message)))

    def name(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def opaque(self, path: Path) -> bool:
        return self.forms.get(path) in CODE_FORMS + ("none",)


def check_topology(root: Path, human_pattern: str, *, protocol_source: Path | None = None) -> Topology:
    """Collect forms, plans and diagnostics in one workspace walk."""
    # One spelling of the root, so `zz/../ws` and `ws` compare paths alike.
    root = Path(os.path.abspath(root))
    state = Topology(root, human_pattern, protocol_source=Path(os.path.abspath(protocol_source)) if protocol_source is not None else None)
    state.ignored = git_ignored(root)
    body, children = _read_level(state, root)
    root_targets = _check_links(state, root / ROUTER, body, may_leave=True, unindexed=True)
    _check_router_file(state, root / ROUTER, body)
    for entry in _entries(state, root):
        try:
            if entry.is_dir() and entry.name not in IMPLICIT and entry not in state.attempted:
                code_form = {"capabilities": "Capability", "tools": "Tool", "checks": "Check"}.get(entry.name)
                fixed_form = FIXED_FORMS.get(entry.name)
                if entry.name == "capabilities":
                    prescription = f"`Form: {entry.name}/ Capability`"
                elif code_form is not None:
                    prescription = f"`Form: {entry.name}/ {code_form}` (or `Form: {entry.name}/ <form> per <unit>`)"
                elif fixed_form is not None:
                    prescription = f"`Form: {entry.name}/ {fixed_form} per <unit>`"
                else:
                    prescription = (
                        f"`Form: {entry.name}/ <form> per <unit>` "
                        f"(or `Form: {entry.name}/ <Capability|Tool|Check>` for a code folder)"
                    )
                state.add(
                    "topology.form_missing",
                    entry,
                    f"{entry.name}/ has no Form line; add {prescription} as a plain unindented line in the root CONTEXT.md; "
                    "if it has no form, move its content to the case or record it serves or leave it to Git history; only a person may hold it",
                )
            elif entry.is_file() and not entry.is_symlink() and entry.suffix.lower() == ".md" and entry.name.lower() not in ROOT_STANDARD_DOCS:
                if _nfc(str(entry.resolve())) not in root_targets:
                    state.add("topology.link_missing", entry, f"{entry.name} sits unlinked at the workspace root; move it into its declared form (records/, foundations/, analysis/) or link it from {ROUTER}")
        except (OSError, ValueError) as error:
            _unreadable(state, entry, error)
    for child in sorted(children):
        if not state.opaque(child):
            _visit(state, child)
    _scan_definitions(state, root)
    _check_definitions(state, root / "processes")
    for folder, form in sorted(state.forms.items()):
        if folder.parent == root and form in CODE_FORMS and not folder.is_symlink():
            _check_code_routers(state, folder)
    for folder, form in sorted(state.forms.items()):
        if folder.parent == root and form in LEVEL_FORMS + ("Pipeline",) and not state.skip(folder) and folder.is_dir() and not folder.is_symlink() and _has_file(state, folder):
            if not {_nfc(str(folder.resolve())), _nfc(str((folder / ROUTER).resolve()))} & root_targets:
                state.add("topology.link_missing", folder, f"{folder.name}/ is not linked from the root {ROUTER}; link the folder or its {ROUTER} from the route that serves its readers")
    for context, folder, located, target in state.folder_links:
        try:
            unindexed = _unindexed(state, folder, located)
        except (OSError, ValueError):
            continue  # An unreadable target is reported where the walk reads it.
        if unindexed:
            state.add("topology.link_unindexed", context, f"Link {target!r} points to {state.name(located)}/, a folder outside this router's own entries with neither {ROUTER} nor README.md; link a file inside it or an entry of this level, or give the folder a {ROUTER}")
    return state


def _normal(name: str) -> str:
    return "".join("-" if unicodedata.category(char) == "Pd" else char for char in unicodedata.normalize("NFKC", name).casefold() if unicodedata.category(char) != "Cf")


def _safe(text: str) -> str:
    return "".join(repr(char)[1:-1] if unicodedata.category(char) == "Cc" else char for char in text)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


class _HeldLink(ValueError):
    """Stop link traversal at the held folder, before listing any contents."""


def _locate(folder: Path, relative: str, state: Topology | None = None, *, aliases_ok: bool = True, confined: bool = False) -> Path | None:
    """Use cached NFC names, then aliases for spelling diagnostics; reject broken symlinks."""
    current = folder
    listings = state.listings if state is not None else {}
    for part in relative.split("/"):
        if confined and not current.is_dir():
            return None
        if part in {"", "."}:
            continue
        if part == "..":
            if confined and state and current == state.root:
                return None
            current = current.parent
            continue
        try:
            if current not in listings:
                # A path Git ignores is absent, as in a clean clone.
                children = [child for child in current.iterdir() if state is None or not state.skip(child)]
                listings[current] = ({_nfc(child.name): child for child in children}, {_normal(child.name): child for child in children})
            exact, aliases = listings[current]
            current = exact.get(_nfc(part)) or (aliases[_normal(part)] if aliases_ok else exact[_nfc(part)])
            if confined and current.is_symlink():
                return None
        except (KeyError, OSError, ValueError):
            return None
        if state and state.held:
            resolved = current.resolve()
            if any(resolved.is_relative_to((state.root / h["path"]).resolve()) for h in state.held):
                raise _HeldLink
    return current if current.exists() else None


def _unreadable(state: Topology, entry: Path, error: Exception) -> None:
    state.add("topology.shape", entry, f"{state.name(entry)} cannot be read: {error}; restore read access")


def _has_file(state: Topology, folder: Path) -> bool:
    if folder not in state.has_file:
        state.has_file[folder] = _walk_for_file(state, folder)
    return state.has_file[folder]


def _walk_for_file(state: Topology, folder: Path) -> bool:
    found = False
    try:
        children = sorted(folder.iterdir())
    except (OSError, ValueError) as error:
        _unreadable(state, folder, error)
        return True  # Retain unreadable entries so their neighbours are still checked.
    for child in children:
        try:
            if state.skip(child) or child.name.startswith(".") or child.is_symlink():
                continue
            if child.is_file() or child.is_dir() and _has_file(state, child):
                found = True
        except (OSError, ValueError) as error:
            _unreadable(state, child, error)
            found = True
    return found


def _entries(state: Topology, folder: Path) -> list[Path]:
    entries = []
    try:
        children = sorted(folder.iterdir())
    except (OSError, ValueError) as error:
        _unreadable(state, folder, error)
        return entries
    for entry in children:
        if state.skip(entry) or entry.name.startswith(".") or entry.name == ROUTER:
            continue
        try:
            if not entry.is_symlink() and entry.is_dir() and not state.opaque(entry) and not _has_file(state, entry):
                if state.forms.get(folder) == "Pipeline" and (entry / ROUTER).is_symlink():
                    entries.append(entry)
                continue
            entries.append(entry)
        except (OSError, ValueError) as error:
            _unreadable(state, entry, error)
    return entries


def _scan_definitions(state: Topology, folder: Path) -> None:
    try:
        children = sorted(folder.iterdir())
    except (OSError, ValueError) as error:
        _unreadable(state, folder, error)
        return
    for child in children:
        try:
            if state.skip(child) or child.name.startswith(".") or child.is_symlink() or not child.is_dir():
                continue
            if state.forms.get(child) in ("none", "Context Map"):
                continue
            if child.parent == state.root and child.name in CORE_FOLDERS:
                continue
            context = child / ROUTER
            if not state.skip(context) and not context.is_symlink() and context.is_file():
                try:
                    document, _ = load_frontmatter_and_body(context, state.root)
                except (ValueError, YAMLError, RecursionError):
                    text = context.read_text(encoding="utf-8-sig", errors="replace")
                    front = re.match(r"\A---[ \t]*\n(.*?)\n---(?:\n|$)", text, re.DOTALL)
                    document = (
                        {"type": "process"}
                        if front and re.search(r"^type:[ \t]*(['\"]?)(?:process|hauptprozess)\1[ \t]*$", front[1], re.MULTILINE)
                        else {}
                    )
                except OSError as error:
                    _unreadable(state, context, error)
                    document = {}
                if isinstance(document, dict) and document.get("type") in ("process", "hauptprozess"):
                    state.add("topology.shape", context, "Process definition outside processes/ cannot be bound. Please report it to the owner.")
            _scan_definitions(state, child)
        except (OSError, ValueError) as error:
            _unreadable(state, child, error)


def _read_level(state: Topology, folder: Path) -> tuple[str, set[Path]]:
    """Read a level router's Form lines; return its body and declared child levels."""
    context = folder / ROUTER
    if state.skip(context):
        return "", set()
    body = ""
    try:
        if context.is_symlink() or context.exists() and not context.is_file():
            state.add("topology.shape", context, f"{state.name(context)} is not a regular file; replace it with the level's router")
        elif context.is_file():
            _, body = load_frontmatter_and_body(context, state.root)
    except (ValueError, YAMLError, OSError) as error:
        _unreadable(state, context, error)
    children: set[Path] = set()
    for line in body_lines(body):
        if line.startswith("Form:"):
            target = _declare(state, folder, context, line[len("Form:"):].strip())
            if target is not None and target != folder:
                children.add(target)
    return body, children


def _declare(state: Topology, folder: Path, context: Path, value: str) -> Path | None:
    target = folder
    whole = _token(state, value)
    path_match = None if whole[0] else re.match(r"(.+?/)\s+(.*)$", value)
    candidate = path_match[2] if path_match else value
    token, hold = _token(state, candidate)
    if folder != state.root and token is None and not _HOLD_ATTEMPT_RE.fullmatch(candidate):
        return None
    if path_match:
        name, value = path_match.groups()
        if name.count("/") != 1 or name[:-1] in {".", ".."} or "\\" in name:
            state.add("topology.form_invalid", context, f"Form path {name!r} is not one folder; write one relative folder name with a trailing slash")
            return None
        target = folder / name[:-1]
        if state.skip(target):
            return None
        try:
            matches = [child for child in folder.iterdir() if _normal(child.name) == _normal(name[:-1])]
            if matches:
                target = next((child for child in matches if _nfc(child.name) == _nfc(name[:-1])), sorted(matches)[0])
                state.attempted.add(target)
                if _nfc(target.name) != _nfc(name[:-1]):
                    state.add("topology.form_invalid", context, f"Form path {name!r} differs from on-disk {target.name + '/'!r}; use the on-disk spelling")
                    if target in state.forms and not hold:
                        return None
        except (OSError, ValueError) as error:
            _unreadable(state, folder, error)
            return None
    elif folder == state.root:
        hint = (
            f"Form: <folder>/ {whole[0]}"
            if whole[0] in CODE_FORMS
            else "Form: <folder>/ <form> per <unit> (or Form: <folder>/ <Capability|Tool|Check>)"
        )
        state.add("topology.form_invalid", context, f"Root Form line {value!r} names no folder; write {hint}")
        return None
    state.attempted.add(target)
    if folder != state.root and (token in CODE_FORMS + ("Pipeline", "Context Map", "none") or value.startswith("none:")):
        state.add("topology.form_invalid", context, "top-level lines live only in the root CONTEXT.md; move this line there or use the parent's form")
        return None
    label = f"{state.name(target)}/"
    if token is None:
        state.add("topology.form_invalid", context, f"Form line for {label} is not valid: {value!r}; write a form with its unit, `Capability`, `Tool` or `Check` alone, or a held row with reason and decided by human:<id>")
        return None
    if hold and target.name in CORE_FOLDERS:
        state.add("topology.form_invalid", context, f"{label} is a Core collection and cannot be held")
        return None
    if target.parent == state.root and target.name in FIXED_FORMS and token != FIXED_FORMS[target.name] and not (target.name == "analysis" and hold):
        state.add("topology.form_invalid", context, f"{label} must be {FIXED_FORMS[target.name]}; use its fixed form")
        return None
    if target in state.forms:
        state.add("topology.form_invalid", context, f"{label} has a second Form line; keep exactly one")
        if not hold or state.forms[target] == "none":
            return None
    parent = target.parent
    if parent != state.root and parent in state.forms and state.forms[parent] not in {"Record Library", "Knowledge Bundle"}:
        state.add("topology.form_invalid", context, f"{label} cannot be a sub-level of a {state.forms[parent]}; remove the line or move the folder out")
        return None
    if parent != state.root and parent in state.forms and token != state.forms[parent]:
        state.add("topology.form_invalid", context, f"{label} is a {token} under the {state.forms[parent]} {state.name(parent)}/; declare it as a {state.forms[parent]} or move it")
        return None
    state.forms[target] = token
    try:
        if not target.is_dir() or target.is_symlink():
            state.add("topology.form_invalid", context, f"{label} is missing or a symlink; create a regular directory or correct its Form path")
            return None
    except (OSError, ValueError) as error:
        _unreadable(state, target, error)
        return None
    if hold:
        state.held.append({"path": label, "reason": hold[1].strip(), "decided_by": hold[2]})
    return target


def parse_form_token(value: str, *, human_pattern: str | None = None):
    """Match one Form declaration token: LEVEL_FORMS, CODE_FORMS, Pipeline, or none: hold."""
    if match := _UNIT_FORM_RE.fullmatch(value):
        return match[1], None
    if value in CODE_FORMS:
        return value, None
    hold = re.fullmatch(r"none:[ \t]*(.*?); decided by (human:.*)", value)
    if (
        hold
        and hold[1].strip()
        and hold[2].isprintable()
        and not any(unicodedata.category(c) == "Cf" for c in hold[2])
        and (human_pattern is None or re.fullmatch(human_pattern, hold[2]))
    ):
        return "none", hold
    return None, None


def parse_form_line(
    line: str, *, human_pattern: str | None = None
) -> tuple[str | None, str | None, str | None, bool]:
    """Parse one `Form:` line into `(folder_or_None, form_token, unit_or_None, is_hold_attempt)`.

    `folder_or_None` is `None` for self-declarations (`Form: Record Library per <unit>`),
    or the unnormalized folder name before `/` (preserving spaces such as `paid orders`).
    """
    if not line.startswith("Form:"):
        return None, None, None, False
    raw = line[len("Form:"):].strip()
    if not raw:
        return None, None, None, False
    tok, _ = parse_form_token(raw, human_pattern=human_pattern)
    folder: str | None = None
    candidate = raw
    if tok is None and not _HOLD_ATTEMPT_RE.fullmatch(raw):
        path_match = re.match(r"(.+?/)\s+(.*)$", raw)
        if not path_match:
            return None, None, None, False
        folder_slash, candidate = path_match.groups()
        if folder_slash.count("/") != 1 or folder_slash[:-1] in {".", ".."} or "\\" in folder_slash:
            return None, None, None, False
        folder = folder_slash[:-1]
        tok, _ = parse_form_token(candidate, human_pattern=human_pattern)
    unit_m = _UNIT_FORM_RE.fullmatch(candidate)
    return folder, tok, (unit_m[2].strip() if unit_m else None), bool(_HOLD_ATTEMPT_RE.fullmatch(candidate))


def _token(state: Topology, value: str):
    """Code tokens, Pipeline and held rows reach here only from the root (checked by the caller)."""
    return parse_form_token(value, human_pattern=state.human_pattern)


def _visit(state: Topology, folder: Path) -> None:
    try:
        context = folder / ROUTER
        has_router = not state.skip(context) and (context.is_symlink() or context.exists())
        if state.forms.get(folder) == "Pipeline" or has_router or _has_file(state, folder):
            _visit_readable(state, folder)
    except (OSError, ValueError) as error:
        _unreadable(state, folder, error)


def _visit_readable(state: Topology, folder: Path) -> None:
    body, children = _read_level(state, folder)
    entries = _entries(state, folder)
    if state.forms.get(folder) in {"Record Library", "Knowledge Bundle"}:
        children |= {entry for entry in entries if _declares_itself(state, entry)}
    for child in sorted(children):
        if not state.opaque(child):
            _visit(state, child)
    token = state.forms.get(folder)
    context = folder / ROUTER
    targets: set[str] = set()
    if not state.skip(context) and not context.is_symlink() and context.is_file():
        level = token in LEVEL_FORMS
        targets = _check_links(state, context, body, unindexed=level, confined=token == "Pipeline")
        if level:
            _check_sections(state, folder, body)
        # A Record Library router links every instance, so it grows with the library.
        _check_router_file(state, context, body, advice=SIZE_ADVICE.get(token))
    if token == "Pipeline" and folder.name not in CORE_FOLDERS:
        _pipeline(state, folder, targets, entries)
    elif token == "Record Library":
        _record_library(state, folder, body, entries)
    elif token in ("Knowledge Bundle", "Context Map"):
        _linked_entries(state, folder, body, entries, knowledge=token == "Knowledge Bundle")
    if token in LEVEL_FORMS and state.protocol_source is not None:
        _check_level_citations(state, folder)


def _declares_itself(state: Topology, entry: Path) -> bool:
    """An entry folder may declare its own form in its router, without a path."""
    context = entry / ROUTER
    try:
        if state.skip(context) or entry in state.forms or not entry.is_dir() or entry.is_symlink() or not context.is_file() or context.is_symlink():
            return False
        _, body = load_frontmatter_and_body(context, state.root)
    except (OSError, ValueError) as error:
        _unreadable(state, entry, error)
        return False
    except YAMLError:
        return False
    return any(line.startswith("Form:") and (_token(state, line[5:].strip())[0] is not None or _HOLD_ATTEMPT_RE.fullmatch(line[5:].strip())) for line in body_lines(body))


def _record_library(state: Topology, folder: Path, body: str, entries: list[Path]) -> None:
    level = state.name(folder) + "/"
    folders, files = [], []
    for entry in entries:
        if entry in state.attempted and entry not in state.forms:
            continue
        try:
            if entry.name == "README.md" and entry.is_file() and not entry.is_symlink():
                continue  # A level's README describes the level; it is no record entry.
            (folders if entry.is_dir() else files).append(entry)
        except (OSError, ValueError) as error:
            _unreadable(state, entry, error)
    sublevels = [entry for entry in folders if entry in state.forms]
    others = [entry for entry in folders + files if entry not in sublevels]
    if sublevels:
        for entry in others:
            state.add("topology.shape", entry, f"{entry.name} sits beside record-kind sub-levels of {level}; a level holds kinds or instances, not both: move it into its kind, or move the kinds to their own Record Library")
    elif folders and files:
        odd, shape, kind = (files, "folders", "file") if len(files) <= len(folders) else (folders, "files", "folder")
        action = f"if it is the kind's table, move it into {level}{ROUTER}; otherwise move it to the instance or record kind it belongs to" if kind == "file" else "split folders and files into separate record kinds, each with one shape"
        for entry in odd:
            state.add("topology.shape", entry, f"{entry.name} is a {kind} among the instance {shape} of {level}; {action}")
    # Instance folders and sub-levels need a router; a file kind's router, once present, links each file.
    linked = sublevels or (folders if folders and len(files) <= len(folders) else files)
    if linked and (linked is not files or (folder / ROUTER).exists() and not state.skip(folder / ROUTER)):
        _linked_entries(state, folder, body, linked)


def _dated(name: str) -> bool:
    match = DATED.match(name)
    if match:
        try:
            date.fromisoformat(match[0])
            return True
        except ValueError:
            pass
    return False


def _linked_entries(state: Topology, folder: Path, body: str, entries: list[Path], *, knowledge: bool = False) -> None:
    level = state.name(folder) + "/"
    context = folder / ROUTER
    has_router = not state.skip(context) and context.is_file() and not context.is_symlink()
    if not has_router:
        if state.skip(context):
            state.add("topology.link_missing", folder, f"{level}{ROUTER} is ignored by Git, so a clean clone lacks it; stop ignoring it")
        elif not context.is_symlink() and not context.exists():
            state.add("topology.link_missing", folder, f"{level} has no {ROUTER}; add one that links every entry")
        return
    targets, spellings = set(), {}
    for link in _links(body):
        try:
            target = _link_target(link)
            if target and not SCHEME.match(target):
                located = _locate(folder, target, state)
                spellings.setdefault(_normal(os.path.abspath(folder / target)), target)
                if located is not None and _nfc(str(located)) == _nfc(os.path.normpath(folder / target)):
                    # The entry's own path: a link to a symlink's target does not link the symlink.
                    targets.add(_nfc(str(located)))
        except (OSError, ValueError, RuntimeError):
            continue
    for entry in entries:
        try:
            if knowledge and _dated(_normal(entry.name)):
                state.add("topology.shape", entry, f"{entry.name} is dated work; move it to its case or Git history; a rule's validity date goes inside the file or after its name")
            elif entry in state.attempted and entry not in state.forms:
                continue
            elif knowledge and entry.is_dir() and entry not in state.forms:
                state.add("topology.shape", entry, f"{entry.name}/ is not a declared sub-level of {level}; if it holds foundations, declare it as a Knowledge Bundle with its own router; otherwise move it to its case or record")
            elif _nfc(str(entry)) not in targets and (not entry.is_dir() or _nfc(str(entry / ROUTER)) not in targets):
                if entry.is_symlink() and not entry.exists():
                    state.add("topology.shape", entry, f"{entry.name} is a broken symlink; remove it or restore its target")
                    continue
                alias = spellings.get(_normal(str(entry.absolute())))
                if alias is None and entry.is_dir():
                    alias = spellings.get(_normal(str((entry / ROUTER).absolute())))
                if alias is not None and state.forms.get(folder) == "Record Library":
                    continue  # _check_links reports the spelling of every Record Library link
                suffix = "; link the entry itself, not a file inside it" if entry.is_dir() else ""
                if alias is not None:
                    state.add("topology.link_broken", entry, f"{entry.name} is linked as {alias!r}; use the on-disk spelling{suffix}")
                else:
                    state.add("topology.link_missing", entry, f"{entry.name} is not linked from {level}{ROUTER}; link it{suffix}")
        except (OSError, ValueError) as error:
            _unreadable(state, entry, error)


def _pipeline(state: Topology, folder: Path, home_targets: set[str], entries: list[Path]) -> None:
    def linked(source: Path, targets: set[str]) -> bool:
        return _nfc(str(source.resolve())) in targets or source.name == ROUTER and _nfc(str(source.parent.resolve())) in targets

    level = state.name(folder) + "/"
    for entry in entries:
        try:
            context = entry / ROUTER
            if entry.is_symlink():
                state.add("topology.shape", entry, "A process folder cannot be a symlink.")
                continue
            if not entry.is_dir():
                state.add("topology.shape", entry, f"{entry.name} is loose in process home {level}; move it into its process folder or out of the process home")
                continue
            if state.skip(context) or context.is_symlink() or not context.is_file():
                state.add("topology.shape", entry, f"Process folder {entry.name}/ has no {ROUTER}; add its router")
                continue
            bodies: dict[str, str] = {}
            before = len(state.issues)
            try:
                plan = read_plan(entry, skip=state.skip, bodies=bodies)
            except ValueError as error:
                state.add("topology.shape", entry, str(error))
                plan = None
            for name, text in bodies.items():
                _check_router_file(state, entry / name, text, advice=None)
            targets = _check_links(
                state, context, bodies[ROUTER], confined=True, forbid_context_map=plan is not None
            ) if ROUTER in bodies else set()
            if not linked(context, home_targets):
                state.add("topology.link_missing", entry, f"Link {entry.name}/ or its router from {level}{ROUTER}.")
            if plan is None:
                continue
            plan["title"] = _plan_title(bodies[ROUTER], plan["id"])
            for step in plan["steps"]:
                source = entry / step["source"]
                text = bodies[step["source"]]
                step["title"] = _plan_title(text, step["id"])
                _check_links(state, source, text, confined=True, forbid_context_map=True)
                if not linked(source, targets):
                    state.add("topology.link_missing", source, f"Link {step['source']} from {state.name(context)}.")
            if len(state.issues) == before:
                state.plans.append(dict(plan, path=state.name(entry)))
        except (OSError, ValueError) as error:
            _unreadable(state, entry, error)


_LABEL_CONTENT = re.compile(r"[ \t]*+\S")
_LINK_ATOM = r"(?:\\[()]|[^\s()<>\\])"
_LINK_DEST = rf"(?:{_LINK_ATOM}|\((?:{_LINK_ATOM})*\))+"
_LINK_TAIL = re.compile(
    r"\([ \t]*+(?:"
    rf"(<[^<>\n]*>|{_LINK_DEST})(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*"
    r"|((?:[^<>\n()\[\]]|\([^<>\n()\[\]]*\))+))\)"
)


def _scan_links(body: str) -> tuple[list[str], list[str]]:
    """Return valid inline link destinations and unbracketed destinations containing spaces.
    Destination atoms cannot consume an opener; failed long runs stay linear."""
    visible = _visible(body, mask_code="\x00")  # inline code can label a link but cannot supply one
    valid: list[str] = []
    spaced: list[str] = []
    openings: list[int] = []
    i = 0
    while i < len(visible):
        char = visible[i]
        i += 1
        if char == "\\" and i < len(visible) and visible[i] != "\n":
            i += 1
        elif char == "\n":
            openings.clear()
        elif char == "[":
            openings.append(i - 1)
        elif char == "]" and openings:
            start = openings.pop()
            if (start and visible[start - 1] == "!") or not visible.startswith("(", i):
                continue
            # Inspect only leading whitespace, never rescan a nested label.
            if not _LABEL_CONTENT.match(visible, start + 1, i - 1):
                continue
            match = _LINK_TAIL.match(visible, i)
            if not match:
                continue
            i = match.end()
            if match[1] is not None:
                if "\x00" not in match[1]:
                    valid.append(match[1])
            else:
                raw = match[2].strip()
                if raw and any(char in " \t" for char in raw):
                    spaced.append(raw)
    return valid, spaced


def _links(body: str) -> list[str]:
    return _scan_links(body)[0]


def _split_link(link: str) -> tuple[str, str]:
    cleaned = re.sub(r"\\([()])", r"\1", link.strip("<>"))
    raw_target, _, raw_fragment = cleaned.partition("#")
    return unquote(raw_target, errors="strict"), unquote(raw_fragment, errors="strict")


def _link_target(link: str) -> str:
    return _split_link(link)[0]


def _prose(text: str) -> str:
    return _visible(text, mask_code=None)


def _title(text: str) -> str:
    """A heading's text as sections, contracts and anchors compare it: link text kept,
    backticks dropped."""
    return _nfc(re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text).replace("`", "").strip())


def _heading(line: str) -> tuple[int, str] | None:
    """Level and title of an ATX heading line of visible text, or None."""
    match = HEADING.match(line)
    return (len(match[1]), _title(match[2])) if match else None


def _plan_title(body: str, fallback: str) -> str:
    for line in _prose(body).splitlines():
        if (heading := _heading(line)) and heading[0] == 1 and heading[1]:
            return heading[1]
    return fallback


def _markdown_anchors(text: str) -> set[str]:
    prose = _prose(text)
    found = {_nfc(anchor) for anchor in re.findall(r'<a\s+(?:id|name)=["\']([^"\']+)', prose)}
    counts: dict[str, int] = {}
    for heading in filter(None, map(_heading, prose.split("\n"))):
        slug = _nfc(re.sub(r"[^\w\- ]", "", heading[1].lower()).replace(" ", "-"))
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        found.add(slug + (f"-{count}" if count else ""))
    return found


def _file_anchors(state: Topology, path: Path) -> set[str]:
    resolved = path.resolve()
    if resolved not in state.anchors:
        # Both workspace and separately located protocol citations reach here.
        try:
            _, body = load_frontmatter_and_body(resolved)
        except (ValueError, RecursionError):
            body = ""
        state.anchors[resolved] = _markdown_anchors(body)
    return state.anchors[resolved]


def _check_links(state: Topology, context: Path, body: str, *, may_leave: bool = False, unindexed: bool = False,
                 confined: bool = False, forbid_context_map: bool = False) -> set[str]:
    folder = context.parent
    targets: set[str] = set()
    links, spaced = _scan_links(body)
    for raw in spaced:
        state.add("topology.link_broken", context, f"Link {raw!r} contains spaces without angle brackets; wrap the path in '<...>' or encode spaces as '%20'")
    for link in links:
        target = link
        try:
            target, fragment = _split_link(link)
            if not target:
                if fragment and context.is_file() and context.suffix.lower() == ".md":
                    if _nfc(fragment) not in _file_anchors(state, context):
                        state.add("topology.link_broken", context, f"Anchor '#{fragment}' does not resolve in {state.name(context)}; correct or remove it")
                continue
            if SCHEME.match(target):
                continue
            if target.startswith("/"):
                if not may_leave:
                    state.add("topology.link_broken", context, f"Link {target!r} is absolute; use a path relative to this {context.name}")
                continue
            located = _locate(folder, target, state, confined=confined)
            if confined and located is None:
                state.add("topology.link_broken", context, f"Link {target!r} must resolve inside the workspace without symlinks.")
                continue
            resolved = (located or folder / target).resolve()
            inside = resolved.is_relative_to(state.root.resolve())
            if may_leave and not inside:
                continue
            if not inside:
                state.add("topology.link_broken", context, f"Link {target!r} leaves the workspace; name the source by release and revision instead")
            elif located is None:
                ignored = state.skip(Path(os.path.normpath(folder / target))) and (folder / target).exists()
                reason = "points to a path Git ignores, which a clean clone lacks; link a committed file or stop ignoring it" if ignored else "does not resolve; correct or remove it"
                state.add("topology.link_broken", context, f"Link {target!r} {reason}")
            else:
                if forbid_context_map:
                    cm_folder = located
                    while cm_folder != state.root and cm_folder != cm_folder.parent and state.forms.get(cm_folder) != "Context Map":
                        cm_folder = cm_folder.parent
                    if state.forms.get(cm_folder) == "Context Map":
                        state.add("topology.link_broken", context,
                                  f"Link {target!r} points into Context Map {state.name(cm_folder)}/; "
                                  "analysis is evidence, never an operative dependency for a Pipeline — "
                                  "move required rules or templates into the pipeline or a Knowledge Bundle")
                        continue
                before = len(state.issues)
                if _locate(folder, target, state, aliases_ok=False, confined=confined) is None and not (
                        state.forms.get(folder) in {"Knowledge Bundle", "Context Map"}
                        and (located.parent == folder or located.parent.parent == folder and located.name == ROUTER)):
                    # A misspelt link to an entry of this level is reported once, on the entry.
                    state.add("topology.link_broken", context, f"Link {target!r} differs from the on-disk spelling {state.name(located)!r}; use the on-disk spelling")
                if fragment and located.is_file() and located.suffix.lower() == ".md":
                    if _nfc(fragment) not in _file_anchors(state, located):
                        state.add("topology.link_broken", context, f"Link '{target}#{fragment}' has unresolved anchor '#{fragment}' in {state.name(located)}; correct or remove it")
                if unindexed:
                    state.folder_links.append((context, folder, located, target))
                if not confined or len(state.issues) == before:
                    targets.add(_nfc(str(resolved)))
        except _HeldLink:
            state.add("topology.link_broken", context, f"Link {target!r} points into a held folder; use an active source")
        except (OSError, ValueError, RuntimeError):
            state.add("topology.link_broken", context, f"Link {target!r} does not resolve; correct or remove it")
    return targets


def _check_sections(state: Topology, folder: Path, body: str) -> None:
    titles = {heading[1].casefold() for heading in map(_heading, _prose(body).split("\n")) if heading}
    missing = [english for english, german in SECTIONS if english.casefold() not in titles and german.casefold() not in titles]
    if missing:
        names = " and ".join(f"'{name}'" for name in missing)
        noun, pronoun = ("sections", "them") if len(missing) > 1 else ("section", "it")
        state.add("topology.router_sections", folder / ROUTER, f"{state.name(folder / ROUTER)} lacks the {noun} {names}; add {pronoun} as `impacts template level` lays them out (German: 'Übersicht', 'Was laden')")


SPLIT = "move detail into linked sibling files and keep the router to routes"
STEP_SPLIT = "move detail into linked sibling files or referenced foundations and keep the step body within the Knowledge Walk budget"
# A router that must link every entry cannot shed links, so the advice depends on the form.
# Record Library and Context Map routers have no size advice: they are not measured, since
# a Context Map cannot have sub-levels and a Record Library kind splits by period instead.
SIZE_ADVICE = {"Knowledge Bundle": "split it into declared Knowledge Bundle sub-levels, each with its own router that links its entries"}
PROTOCOL_CITATION = re.compile(r"02_protocol/([^#:\s<>`]+?)(?::\d+(?:-\d+)?)?(?:#([^\s<>`]+))?\Z")


def _locate_protocol(state: Topology, relative: str) -> tuple[Path | None, str | None]:
    """Resolve `02_protocol/...` strictly inside `protocol_source` without symlinks or `..`."""
    assert state.protocol_source is not None
    parts = [part for part in relative.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        return None, "escapes the protocol source"
    current = state.protocol_source
    for part in parts:
        try:
            if current not in state.protocol_listings:
                children = list(current.iterdir())
                state.protocol_listings[current] = (
                    {_nfc(child.name): child for child in children},
                    {_normal(child.name): child for child in children},
                )
            exact, aliases = state.protocol_listings[current]
            candidate = exact.get(_nfc(part))
            if candidate is None:
                alias = aliases.get(_normal(part))
                if alias is not None:
                    return None, f"differs from on-disk spelling {alias.relative_to(state.protocol_source).as_posix()!r}"
                return None, "does not resolve in the protocol source"
            if candidate.is_symlink():
                return None, "crosses a symlink in the protocol source"
            current = candidate
        except (OSError, ValueError):
            return None, "cannot be read in the protocol source"
    if not current.exists():
        return None, "does not resolve in the protocol source"
    return current, None


def _check_protocol_citations(state: Topology, context: Path, body: str) -> None:
    """When `--protocol-source` is supplied, verify `02_protocol/<path>#<anchor>` code spans."""
    if state.protocol_source is None or context in state.protocol_citations:
        return
    state.protocol_citations[context] = 0
    if "02_protocol/" not in body:
        return
    for kind, text in segments(body):
        if kind != "code":
            continue
        inner = text.strip("`").strip()
        match = PROTOCOL_CITATION.fullmatch(inner)
        if match is None:
            continue
        state.protocol_citations[context] += 1
        target_rel, fragment = "02_protocol/" + match[1], match[2] or ""
        try:
            decoded_target = unquote(target_rel, errors="strict")
            decoded_fragment = unquote(fragment, errors="strict") if fragment else ""
        except UnicodeDecodeError:
            state.add("topology.link_broken", context, f"Protocol citation {inner!r} has invalid percent-encoding")
            continue
        located, problem = _locate_protocol(state, decoded_target)
        if located is None:
            state.add("topology.link_broken", context, f"Protocol citation {inner!r} {problem}; update the path or pin")
            continue
        if decoded_target.endswith("/") and not located.is_dir():
            state.add("topology.link_broken", context, f"Protocol citation {inner!r} names a directory but resolves to a file")
            continue
        if decoded_fragment:
            if not located.is_file() or located.suffix.lower() != ".md":
                state.add("topology.link_broken", context, f"Protocol citation {inner!r} has anchor '#{decoded_fragment}' on a non-Markdown target")
            elif _nfc(decoded_fragment) not in _file_anchors(state, located):
                state.add("topology.link_broken", context, f"Protocol citation {inner!r} has unresolved anchor '#{decoded_fragment}' in {decoded_target}; update the anchor")


def _check_level_citations(state: Topology, folder: Path) -> None:
    """Check `02_protocol/...` code-span citations in leaf Markdown files of declared levels."""
    if state.protocol_source is None:
        return
    try:
        children = sorted(folder.iterdir())
    except (OSError, ValueError):
        return
    for child in children:
        try:
            if state.skip(child) or child.name.startswith(".") or child.is_symlink():
                continue
            if child.is_dir():
                if not state.opaque(child):
                    _check_level_citations(state, child)
            elif child.is_file() and child.suffix.lower() == ".md" and child not in state.protocol_citations:
                try:
                    _, body = load_frontmatter_and_body(child, state.root)
                except (OSError, ValueError, YAMLError, RecursionError):
                    continue
                _check_protocol_citations(state, child, body)
        except (OSError, ValueError):
            continue


def check_protocol_citations_tree(root: Path, protocol_source: Path) -> Topology:
    """Check `02_protocol/...` code-span citations in a standalone process tree."""
    state = Topology(Path(os.path.abspath(root)), "", protocol_source=Path(os.path.abspath(protocol_source)))
    for context in sorted(state.root.rglob(ROUTER)):
        if any(part.startswith(("_", ".")) for part in context.relative_to(state.root).parts):
            continue
        if context.is_symlink() or not context.is_file():
            continue
        try:
            _, body = load_frontmatter_and_body(context, state.root)
        except (OSError, ValueError, YAMLError, RecursionError):
            continue
        _check_protocol_citations(state, context, body)
    return state


def _check_router_file(state: Topology, context: Path, body: str | None = None, *, advice: str | None = SPLIT) -> None:
    """Size, when `advice` says how to shrink it, table contracts and optional protocol citations."""
    try:
        if body is None:
            if state.skip(context) or context.is_symlink() or not context.is_file():
                return
            _, body = load_frontmatter_and_body(context, state.root)
        if advice and (size := context.stat().st_size) > ROUTER_BYTES:
            state.add("topology.router_size", context, f"{state.name(context)} has {size:,} bytes, above the {ROUTER_BYTES:,}-byte router budget; {advice}")
    except (OSError, ValueError, YAMLError, RecursionError):
        return  # Unreadable routers are reported where they are read.
    _check_table_contracts(state, context, body)
    _check_protocol_citations(state, context, body)


def _check_table_contracts(state: Topology, context: Path, body: str) -> None:
    """Contracts live in real comments: a marker inside code declares nothing."""
    if "impacts:table-contract" not in body:
        return
    lines = _prose(body).split("\n")
    for kind, text in segments(body):
        marker = CONTRACT.fullmatch(text) if kind == "comment" else None
        if marker is None:
            continue
        fields = dict(match.groups() for match in CONTRACT_FIELD.finditer(marker[1]))
        rest = CONTRACT_FIELD.sub("", marker[1]).strip()
        columns = [column.strip().replace("\\|", "|") for column in re.split(r"(?<!\\),", fields.get("columns", "")) if column.strip()]
        if rest or "heading" not in fields or not columns:
            state.add("topology.table_contract", context, 'table-contract marker is malformed; write <!-- impacts:table-contract heading="<Heading>" columns="<Col1>, <Col2>" -->')
            continue
        heading = _title(fields["heading"])
        headers = _table_headers(lines, heading)
        label = ", ".join(columns)
        if not headers:
            state.add("topology.table_contract", context, f"required machine-written table columns {label} under '{heading}' are missing; restore the heading, its table and the header columns expected by workspace tools")
            continue
        for number, header in enumerate(headers, 1):
            absent = [column for column in columns if _nfc(column) not in (header or set())]
            where = f"'{heading}'" + (f" (section {number} of {len(headers)})" if len(headers) > 1 else "")
            if absent:
                state.add("topology.table_contract", context, f"required machine-written table columns {', '.join(absent)} under {where} are missing; restore the header columns expected by workspace tools")


def _cells(line: str) -> list[str]:
    """Cells of a table row; one unescaped outer pipe per side is the row's border."""
    row = line.strip()
    row = row[1:] if row.startswith("|") else row
    row = row[:-1] if row.endswith("|") and not row.endswith("\\|") else row
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", row)]


def _table_headers(lines: list[str], heading: str) -> list[set[str] | None]:
    """For each section titled `heading`, in any letter case, the header cells of its first
    table, or None. A table needs a delimiter row with as many cells as its header row."""
    found: list[set[str] | None] = []
    level = None
    for index, line in enumerate(lines):
        match = _heading(line)
        if match and level is not None and match[0] <= level:
            level = None
        if match and match[1].casefold() == heading.casefold():
            level = match[0]
            found.append(None)
            continue
        if level is None or found[-1] is not None or "|" not in line or index + 1 >= len(lines):
            continue
        header, delimiter = _cells(line), _cells(lines[index + 1])
        if len(header) == len(delimiter) and all(re.fullmatch(r":?-+:?", cell) for cell in delimiter):
            found[-1] = {_nfc(cell.strip("`").strip().replace("\\|", "|")) for cell in header}
    return found


def _unindexed(state: Topology, folder: Path, located: Path) -> bool:
    """A linked folder, other than an entry of the router's own level, with no index file.
    Exempt: a declared level, whose own rules govern it (a file-per-entry kind needs no
    router); code homes and held folders, which have no form to enter; and the Core folders,
    whose layout Core owns. An index is a regular file named exactly CONTEXT.md or README.md."""
    if not located.is_dir() or located.resolve().parent == folder.resolve():
        return False
    target = Path(os.path.normpath(located))
    if target in state.forms or any(state.opaque(path) for path in (target, *target.parents)):
        return False
    if any(path.parent == state.root and path.name in CORE_FOLDERS for path in (target, *target.parents)):
        return False
    try:
        return not any(child.name in (ROUTER, "README.md") and not state.skip(child) and child.is_file() and not child.is_symlink() for child in located.iterdir())
    except OSError:
        return False


def _check_code_routers(state: Topology, home: Path) -> None:
    """A code home's router and each direct entry's router, such as capabilities/<slug>/CONTEXT.md."""
    _check_router_file(state, home / ROUTER)
    try:
        entries = sorted(home.iterdir())
    except (OSError, ValueError):
        return  # Code homes are opaque; their readability is not judged here.
    for entry in entries:
        try:
            if not entry.name.startswith(".") and not state.skip(entry) and entry.is_dir() and not entry.is_symlink():
                _check_router_file(state, entry / ROUTER)
        except (OSError, ValueError):
            continue


def _check_definitions(state: Topology, folder: Path) -> None:
    """Links in each process and step body resolve inside the workspace.
    Core reports unreadable or unparseable definitions; this check stays silent on them."""
    try:
        if state.skip(folder) or folder.is_symlink() or not folder.is_dir():
            return
        children = sorted(folder.iterdir())
    except (OSError, ValueError):
        return
    context = folder / ROUTER
    if folder.parent != state.root and not context.is_symlink() and context.is_file():
        try:
            meta, body = load_frontmatter_and_body(context, state.root)
        except (OSError, ValueError, YAMLError, RecursionError):
            meta, body = None, None
        if body is not None:
            _check_links(state, context, body)
            _check_router_file(state, context, body, advice=STEP_SPLIT if meta.get("type") == "step" else None)
    for child in children:
        if not child.name.startswith(("_", ".")):
            _check_definitions(state, child)
