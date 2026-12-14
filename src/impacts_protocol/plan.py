"""One projection of ordinary Pipeline dependencies for topology and the view.

A dependency means all inputs are needed. Neither a phase nor a file number
advances a Vorgang. No commands or checker paths are evaluated here.
"""
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re
from typing import Callable
import unicodedata

from .io import load_frontmatter_and_body

_NAME = re.compile(r"[0-9]{2}[a-z]?-([a-z0-9]+(?:-[a-z0-9]+)*)")
_REF = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_OWNER = re.compile(r"(?:agent|external|human|system)(?::[a-z0-9]+(?:-[a-z0-9]+)*)?")


def _identifier(value: object) -> str:
    if isinstance(value, str) and _REF.fullmatch(value):
        return value
    raise ValueError(f"invalid step reference {value!r}")


def _step(slug: str, data: dict) -> dict:
    extra = data.keys() - {"owner", "phase", "depends_on", "check", "on_exception", "outputs", "outcomes"}
    if extra:
        raise ValueError(f"unexpected fields {sorted(extra)}")
    result = {"id": slug}
    for key in ("owner", "phase", "check"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise ValueError(f"{key} must name one non-empty line")
        result[key] = value.strip()
    if not _OWNER.fullmatch(result["owner"]):
        raise ValueError("owner must be external, human, agent or system, optionally followed by :role")
    deps = data.get("depends_on")
    if not isinstance(deps, list):
        raise ValueError("depends_on must be a list (use [] at entry)")
    result["depends_on"] = [_identifier(ref) for ref in deps]
    if len(set(result["depends_on"])) != len(deps):
        raise ValueError("duplicate dependency")
    for key in ("outputs", "outcomes"):
        if key not in data:
            continue
        items = data[key]
        if not isinstance(items, list) or not items:
            raise ValueError(f"{key} must be a non-empty list")
        if key == "outputs":
            if any(
                not isinstance(item, str) or not item.isprintable()
                or all(unicodedata.category(c) in ("Cf", "Mn", "Me", "Zs", "Cc") for c in item)
                for item in items
            ):
                raise ValueError("outputs must contain non-empty printable lines")
            result[key] = [item.strip() for item in items]
        else:
            if any(not isinstance(item, str) for item in items):
                raise ValueError("outcomes entries must be strings (quote YAML booleans such as 'yes' or 'no')")
            result[key] = [_identifier(item) for item in items]
        if len({unicodedata.normalize("NFC", item) for item in result[key]}) != len(items):
            raise ValueError(f"duplicate entry in {key}")
    exceptions = data.get("on_exception", {})
    if not isinstance(exceptions, dict):
        raise ValueError("on_exception must map exception names to steps")
    for event in exceptions:
        if event not in {"failed", "rejected"}:
            raise ValueError(f"invalid exception {event!r}")
    result["on_exception"] = {key: _identifier(val) for key, val in sorted(exceptions.items())}
    return result


_BLOCKQUOTE_PREFIX = re.compile(r"^(?: {0,3}>[ \t]?)+")
_SETEXT_UNDERLINE = re.compile(r" {0,3}(?:=+|-+)[ \t]*$")
_THEMATIC_BREAK = re.compile(r" {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
_LINK_REF_LABEL_ONLY = re.compile(r" {0,3}\[[^\]]+\]:[ \t]*$")
_LINK_REF_DEF = re.compile(
    r" {0,3}\[[^\]]+\]:[ \t]*(?:<[^<>\n]*>|[^\s<>]+)(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$"
)
_LINK_REF_DEST = re.compile(
    r" {0,3}(?:<[^<>\n]*>|[^\s<>]+)(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$"
)
_LINK_REF_TITLE = re.compile(r" {0,3}(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\))[ \t]*$")
_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s[^>]*)?/?>", re.DOTALL)
_INLINE_LINK = re.compile(r"!?\[([^\]]*)\]\([^)\n]*\)")


def _has_words(lines: list[str]) -> bool:
    """True when `lines` contain at least one word character outside raw HTML tags and link destinations."""
    text = _HTML_TAG.sub(" ", "\n".join(lines))
    text = _INLINE_LINK.sub(r"\1", text)
    return bool(re.search(r"\w", text))


def _has_instruction_body(body: str) -> bool:
    """True when visible Markdown outside comments/code has substantive text beyond headings."""
    from .topology import _heading, visible_lines

    pending: list[str] = []
    link_ref_state = 0  # 0: normal, 1: expecting destination, 2: expecting optional next-line title
    for raw_line in visible_lines(body):
        line = _BLOCKQUOTE_PREFIX.sub("", raw_line)
        if not line.strip():
            link_ref_state = 0
            if _has_words(pending):
                return True
            pending.clear()
            continue
        if link_ref_state == 1:
            if _LINK_REF_DEST.fullmatch(line):
                has_title = bool(re.search(r"[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\))[ \t]*$", line))
                link_ref_state = 0 if has_title else 2
                continue
            link_ref_state = 0
        elif link_ref_state == 2:
            link_ref_state = 0
            if _LINK_REF_TITLE.fullmatch(line):
                continue
        if pending and _SETEXT_UNDERLINE.fullmatch(line):
            pending.clear()
            continue
        if _heading(line) is not None or _THEMATIC_BREAK.fullmatch(line):
            if _has_words(pending):
                return True
            pending.clear()
            continue
        if not pending and _LINK_REF_LABEL_ONLY.fullmatch(line):
            link_ref_state = 1
            continue
        if not pending and _LINK_REF_DEF.fullmatch(line):
            has_title = bool(re.search(r"[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\))[ \t]*$", line))
            link_ref_state = 0 if has_title else 2
            continue
        pending.append(line)
    return _has_words(pending)


def read_plan(folder: Path, *, skip: Callable[[Path], bool] = lambda _: False,
              bodies: dict[str, str] | None = None) -> dict | None:
    """Read an opt-in plan once. Share the exact bodies with the link checker."""
    def read(path: Path) -> tuple[dict, str]:
        relative = path.relative_to(folder).as_posix()
        if path.is_symlink() or skip(path) or not path.is_file():
            raise ValueError(f"{relative} must be a regular, visible file, never a symlink")
        try:
            meta, body = load_frontmatter_and_body(path, folder)
        except (ValueError, RecursionError) as error:
            raise ValueError(f"{relative}: {error}") from error
        if bodies is not None:
            bodies[relative] = body
        return meta, body

    if folder.is_symlink():
        raise ValueError("a symlink cannot supply a plan")
    header, _ = read(folder / "CONTEXT.md")
    if "type" not in header or header["type"] == "hauptprozess":
        return None
    if header != {"type": "pipeline"}:
        raise ValueError("only type: pipeline belongs in the plan header")
    steps = {}
    step_bodies: dict[str, tuple[str, str]] = {}
    for entry in sorted(folder.iterdir()):
        if entry.name == "CONTEXT.md" or entry.name.startswith(".") or skip(entry):
            continue
        if entry.is_symlink():
            raise ValueError(f"symlink in plan: {entry.name}")
        package = entry.is_dir()
        match = _NAME.fullmatch(entry.name if package else entry.stem)
        if not match or (not package and entry.suffix != ".md"):
            raise ValueError(f"{entry.name}: use NN-slug.md or NN-slug/CONTEXT.md")
        slug = match[1]
        if slug in steps:
            raise ValueError(f"duplicate step {slug!r}")
        source = entry / "CONTEXT.md" if package else entry
        data, body = read(source)
        try:
            step = _step(slug, data)
        except ValueError as error:
            raise ValueError(f"{entry.name}: {error}") from error
        steps[slug] = dict(step, source=source.relative_to(folder).as_posix())
        step_bodies[slug] = (entry.name, body)
    if not steps:
        raise ValueError("empty pipeline")
    for slug, step in steps.items():
        for ref in [*step["depends_on"], *step["on_exception"].values()]:
            if ref not in steps:
                raise ValueError(f"{slug} refers to missing step {ref!r}")
    graph = TopologicalSorter({slug: step["depends_on"] for slug, step in steps.items()})
    try:
        ordered = [steps[slug] for slug in graph.static_order()]
    except CycleError as error:
        raise ValueError(f"dependency cycle: {' -> '.join(error.args[1])}") from error
    ancestors: dict[str, set[str]] = {}
    for step in ordered:
        slug = step["id"]
        anc = set(step["depends_on"])
        for dep in step["depends_on"]:
            anc |= ancestors[dep]
        ancestors[slug] = anc
    for step in ordered:
        slug = step["id"]
        for event, target in step["on_exception"].items():
            if target == slug:
                raise ValueError(f"{slug}: on_exception[{event!r}] cannot self-loop to {target!r}")
            if slug in ancestors[target]:
                raise ValueError(
                    f"{slug}: on_exception[{event!r}] cannot route forward to downstream step {target!r}"
                )
    for slug, (entry_name, body) in step_bodies.items():
        if not _has_instruction_body(body):
            raise ValueError(f"{entry_name}: step body must contain visible instruction text after its heading")
    return {"id": folder.name, "steps": ordered}
