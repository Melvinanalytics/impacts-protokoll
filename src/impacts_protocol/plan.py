"""One projection of ordinary Pipeline dependencies for topology and the view.

A dependency means all inputs are needed. Neither a phase nor a file number
advances a Vorgang. No commands or checker paths are evaluated here.
"""
from graphlib import CycleError, TopologicalSorter
import html
from pathlib import Path
import re
from typing import Callable
import unicodedata

from .io import load_frontmatter_and_body

_NAME = re.compile(r"[0-9]{2}[a-z]?-([a-z0-9]+(?:-[a-z0-9]+)*)")
_REF = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
OWNER_PATTERN = (
    r"^(?:agent|external|human|system)"
    r"(?::[^:\s\x00-\x1f\x7f\u0085\u00ad\u034f\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]"
    r"[^\s\x00-\x1f\x7f\u0085\u00ad\u034f\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]*)?(?![\s\S])"
)
_OWNER = re.compile(OWNER_PATTERN)


def _identifier(value: object) -> str:
    if isinstance(value, str) and _REF.fullmatch(value):
        return value
    raise ValueError(f"invalid step reference {value!r}")


def _step(slug: str, data: dict) -> dict:
    extra = data.keys() - {"owner", "phase", "depends_on", "check", "on_exception", "outputs", "outcomes"}
    if extra:
        raise ValueError(f"unexpected fields {sorted(extra)}")
    result = {"id": slug}
    raw_owner = data.get("owner")
    if (
        not isinstance(raw_owner, str)
        or not raw_owner
        or not raw_owner.isprintable()
        or any(unicodedata.category(c) == "Cf" for c in raw_owner)
    ):
        raise ValueError("owner must name one non-empty line")
    if not _OWNER.fullmatch(raw_owner):
        raise ValueError("owner must be external, human, agent or system, optionally followed by :role")
    result["owner"] = raw_owner
    for key in ("phase", "check"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise ValueError(f"{key} must name one non-empty line")
        result[key] = value.strip()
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


_QUOTE_PREFIX = re.compile(r"^[ \t]*>[ \t]?")
_LIST_PREFIX = re.compile(r"^[ \t]*(?:[-+*]|\d{1,9}[.)])(?:[ \t]+|$)")
_SETEXT_UNDERLINE = re.compile(r"[ \t]*(?:=+|-+)[ \t]*$")
_THEMATIC_BREAK = re.compile(r"[ \t]*(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
_LINK_REF_LABEL_ONLY = re.compile(r"[ \t]*\[[^\]]+\]:[ \t]*$")
_LINK_REF_DEF = re.compile(
    r"[ \t]*\[[^\]]+\]:[ \t]*(?:<[^<>\n]*>|[^\s<>]+)(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$"
)
_LINK_REF_DEST = re.compile(
    r"[ \t]*(?:<[^<>\n]*>|[^\s<>]+)(?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?[ \t]*$"
)
_LINK_REF_TITLE = re.compile(r"[ \t]*(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\))[ \t]*$")
_HTML_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s(?:\"[^\"]*\"|'[^']*'|[^>\"'])*)?/?>", re.DOTALL)
_HTML_TOKEN = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)((?:\s(?:\"[^\"]*\"|'[^']*'|[^>\"'])*)?)(/?)>", re.DOTALL)
_HTML_ATTR = re.compile(r"""([A-Za-z_:][A-Za-z0-9_.:-]*)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'=<>`]+))?""")
_VOID_HTML_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_INLINE_LINK = re.compile(r"!?\[([^\]]*)\]\([^)\n]*\)")


_NON_INSTRUCTION_HTML_TAGS = frozenset({
    "h1", "h2", "h3", "h4", "h5", "h6",
    "head", "script", "style", "svg", "template", "title",
})


def _strip_non_instruction_html(text: str) -> str:
    """Mask HTML heading (`h1..h6`), metadata/non-prose containers, and `hidden`-attribute elements while preserving line breaks."""
    out: list[str] = []
    pos = 0
    suppress_tag: str | None = None
    suppress_depth = 0
    for match in _HTML_TOKEN.finditer(text):
        is_close = bool(match.group(1))
        tag = match.group(2).lower()
        attrs = match.group(3) or ""
        self_closing = bool(match.group(4)) or tag in _VOID_HTML_TAGS
        if suppress_tag is None:
            out.append(text[pos : match.start()])
            has_hidden = any(a.group(1).lower() == "hidden" for a in _HTML_ATTR.finditer(attrs))
            if not is_close and (tag in _NON_INSTRUCTION_HTML_TAGS or has_hidden):
                out.append("\n" * match.group(0).count("\n") or " ")
                if not self_closing:
                    suppress_tag = tag
                    suppress_depth = 1
            else:
                out.append(match.group(0))
        else:
            chunk = text[pos : match.end()]
            out.append("\n" * chunk.count("\n") or " ")
            if tag == suppress_tag:
                if is_close:
                    suppress_depth -= 1
                    if suppress_depth <= 0:
                        suppress_tag = None
                elif not self_closing:
                    suppress_depth += 1
        pos = match.end()
    tail = text[pos:]
    out.append(("\n" * tail.count("\n") or " ") if suppress_tag is not None else tail)
    return "".join(out)


def _has_words(lines: list[str]) -> bool:
    """True when `lines` contain at least one word character outside raw HTML tags, entities, and link destinations."""
    text = _HTML_TAG.sub(" ", _strip_non_instruction_html("\n".join(lines)))
    text = html.unescape(_INLINE_LINK.sub(r"\1", text))
    return bool(re.search(r"\w", text))


def _visible_prose_lines(body: str) -> list[str]:
    """Visible lines with inline code spans neutralized against HTML/entity/link misparsing."""
    from .topology import segments

    parts: list[str] = []
    for kind, seg in segments(body):
        if kind == "text":
            parts.append(seg)
        elif kind == "code":
            ticks = len(seg) - len(seg.lstrip("`"))
            inner = seg[ticks : len(seg) - ticks] if ticks and len(seg) >= 2 * ticks else seg
            parts.append("`" + re.sub(r"[<>&\[\]()]", " ", inner) + "`")
        elif kind in ("comment", "html_raw"):
            parts.append("\n" * seg.count("\n") or " ")
    return "".join(parts).split("\n")


def _peel_containers(raw_line: str) -> tuple[str, int, bool]:
    """Peel alternating list and blockquote markers; return `(rest, quote_depth, opened_list)`."""
    line = raw_line
    quote_depth = 0
    opened_list = False
    while line:
        if match := _QUOTE_PREFIX.match(line):
            quote_depth += 1
            line = line[match.end() :]
            continue
        if not _THEMATIC_BREAK.fullmatch(line) and not _SETEXT_UNDERLINE.fullmatch(line) and (
            item := _LIST_PREFIX.match(line)
        ) is not None:
            opened_list = True
            line = line[item.end() :]
            continue
        break
    return line, quote_depth, opened_list


def _has_instruction_body(body: str) -> bool:
    """True when visible Markdown outside comments/code has substantive text beyond headings."""
    from .topology import _heading

    peeled_rows: list[tuple[str, int, bool]] = [
        _peel_containers(raw_line) for raw_line in _visible_prose_lines(body)
    ]
    cleaned_lines = _strip_non_instruction_html("\n".join(row[0] for row in peeled_rows)).split("\n")
    pending: list[str] = []
    link_ref_state = 0  # 0: normal, 1: expecting destination, 2: expecting optional next-line title
    prev_quote_depth: int | None = None
    for idx, line in enumerate(cleaned_lines):
        _, quote_depth, opened_list = peeled_rows[idx] if idx < len(peeled_rows) else ("", 0, False)
        if prev_quote_depth is not None and quote_depth != prev_quote_depth:
            link_ref_state = 0
            if _has_words(pending):
                return True
            pending.clear()
        prev_quote_depth = quote_depth
        if not line.strip():
            if not opened_list:
                link_ref_state = 0
                if _has_words(pending):
                    return True
                pending.clear()
            continue
        if pending and not opened_list and _SETEXT_UNDERLINE.fullmatch(line):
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
        if _heading(line.lstrip()) is not None or _THEMATIC_BREAK.fullmatch(line):
            if _has_words(pending):
                return True
            pending.clear()
            continue
        if (not pending or opened_list) and _LINK_REF_LABEL_ONLY.fullmatch(line):
            if _has_words(pending):
                return True
            pending.clear()
            link_ref_state = 1
            continue
        if (not pending or opened_list) and _LINK_REF_DEF.fullmatch(line):
            if _has_words(pending):
                return True
            pending.clear()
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
    if "type" not in header or header["type"] in ("process", "hauptprozess"):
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
