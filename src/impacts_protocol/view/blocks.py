"""The only Markdown reader of the view. Pure text in, plain data out.

Every shape it does not support stays verbatim; nothing is dropped or reordered.
"""
from __future__ import annotations

import re

from impacts_protocol.topology import segments

FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
SECTION = re.compile(r"## +(\S.*?)\s*$")
TITLE = re.compile(r"# +(\S.*?)\s*$")
SUB = re.compile(r"#{3,6} +(\S.*?)\s*$")
ITEM = re.compile(r"([ \t]*)([-*+]|\d+[.)])[ \t]+")
INLINE = re.compile(r"\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)", re.S)
INDENTED = ("    ", "\t")
_RAW_CLOSE_RE = re.compile(r"</(?:pre|code|script|style|textarea|template)\s*>\Z", re.I)
_INLINE_CODE_HTML_RE = re.compile(r"<code(?=[\s/>])", re.I)


def closes(line: str, fence: str) -> bool:
    """A closing fence repeats the opening character at least as often; only spaces or tabs follow."""
    marker = FENCE.match(line)
    return bool(marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence)
                and not line[marker.end():].strip(" \t"))


def _is_closed_raw(kind: str, seg_text: str) -> bool:
    if kind == "comment":
        return seg_text.endswith("-->")
    return seg_text.rstrip().endswith("/>") or _RAW_CLOSE_RE.search(seg_text) is not None


def _analyze_lines(
    lines: list[str],
) -> tuple[list[str], list[int | None], list[int | None], list[int | None], list[int | None], list[str]]:
    """Classify visible text and closed comment / HTML raw spans across `lines` via `topology.segments`."""
    n = len(lines)
    active_parts: list[list[str]] = [[] for _ in range(n)]
    heading_parts: list[list[str]] = [[] for _ in range(n)]
    whole_comment: list[int | None] = [None] * n
    whole_raw: list[int | None] = [None] * n
    multi_end: list[int | None] = [None] * n
    tail_col: list[int | None] = [None] * n
    cur_line, cur_col = 0, 0
    clean = "\n".join(line.replace("\r", " ") for line in lines)
    for kind, text in segments(clean):
        if not text:
            continue
        s_line, s_col = cur_line, cur_col
        nl = text.count("\n")
        if nl:
            cur_line += nl
            cur_col = len(text) - text.rfind("\n") - 1
        else:
            cur_col += len(text)
        e_line, e_col = cur_line, cur_col
        if kind in ("text", "code"):
            if nl == 0:
                active_parts[s_line].append(text)
                heading_parts[s_line].append(text)
            else:
                for offset, piece in enumerate(text.split("\n")):
                    if piece:
                        active_parts[s_line + offset].append(piece)
                        heading_parts[s_line + offset].append(piece)
        elif kind in ("comment", "html_raw"):
            if nl == 0:
                active_parts[s_line].append(" ")
                if kind == "html_raw" and _is_closed_raw(kind, text) and _INLINE_CODE_HTML_RE.match(text):
                    heading_parts[s_line].append(text)
                else:
                    heading_parts[s_line].append(" ")
            elif tail_col[s_line] is None:
                tail_col[s_line] = s_col
            reaches_eof = e_line == n - 1 and e_col == len(lines[e_line])
            is_closed = _is_closed_raw(kind, text)
            if is_closed or reaches_eof:
                if not lines[s_line][:s_col].strip() and not lines[e_line][e_col:].strip():
                    if kind == "comment" and is_closed:
                        whole_comment[s_line] = e_line
                    else:
                        whole_raw[s_line] = e_line
                elif e_line > s_line:
                    multi_end[s_line] = max(multi_end[s_line] or s_line, e_line)
    for idx in range(n - 1, -1, -1):
        end = multi_end[idx]
        if end is not None and end < n and multi_end[end] is not None:
            multi_end[idx] = multi_end[end]
    return (
        ["".join(p) for p in active_parts],
        whole_comment,
        whole_raw,
        multi_end,
        tail_col,
        ["".join(p) for p in heading_parts],
    )


def document(body: str, first_line: int) -> tuple[str | None, int | None, list[dict]]:
    """Split a body at level-2 headings outside code fences, comments and HTML raw blocks; keep every line, its file line and the title line."""
    title, title_line = None, None
    raw_lines = body.split("\n")
    _, _, _, _, tail_col, heading_lines = _analyze_lines(raw_lines)
    found = [{"heading": None, "line": first_line, "lines": [], "numbers": []}]
    for idx, (line, hline) in enumerate(zip(raw_lines, heading_lines, strict=True)):
        number = first_line + idx
        if heading := SECTION.fullmatch(hline):
            found.append({"heading": heading.group(1), "line": number, "lines": [], "numbers": []})
        elif title is None and len(found) == 1 and (top := TITLE.fullmatch(hline)):
            title, title_line = top.group(1), number
        else:
            found[-1]["lines"].append(line)
            found[-1]["numbers"].append(number)
            continue
        if tail_col[idx] is not None:
            found[-1]["lines"].append(line[tail_col[idx]:])
            found[-1]["numbers"].append(number)
    result = []
    for part in found:
        lines, numbers = part["lines"], part["numbers"]
        start = next((i for i, line in enumerate(lines) if line), len(lines))  # strip("\n") drops only empty lines
        text = "\n".join(lines).strip("\n")
        if part["heading"] is not None or text.strip():
            result.append({"heading": part["heading"], "line": part["line"], "text": text,
                           "blocks": blocks(text, numbers[start:] or [part["line"]])})
    return title, title_line, result


def spans(text: str) -> list[list[str]]:
    """Inline text as [kind, text, title]; every character outside markup survives."""
    ticks = list(re.finditer(r"`+", text))
    closing, seen = {}, {}
    for i in range(len(ticks) - 1, -1, -1):
        length = len(ticks[i][0])
        closing[i] = seen.get(length)
        seen[length] = i
    markup = list(INLINE.finditer(text))
    out, last, code_at, other_at = [], 0, 0, 0
    while code_at < len(ticks) or other_at < len(markup):
        if code_at < len(ticks) and (other_at == len(markup) or ticks[code_at].start() < markup[other_at].start()):
            opening = ticks[code_at]
            end = closing[code_at]
            code_at += 1
            if opening.start() < last or end is None:
                continue
            close = ticks[end]
            start, stop = opening.start(), close.end()
            item = ["code", text[opening.end():close.start()], ""]
        else:
            match = markup[other_at]
            other_at += 1
            if match.start() < last:
                continue
            start, stop = match.span()
            item = ["b", match[1], ""] if match[1] else ["link", match[2], match[3]]
        if start > last:
            out.append(["t", text[last:start], ""])
        out.append(item)
        last = stop
    if last < len(text):
        out.append(["t", text[last:], ""])
    return out


def table(rows: list[str]) -> dict | None:
    """A table only when every row splits cleanly into the same width."""
    parsed = []
    for row in rows:
        inner = row.strip()
        if not (inner.startswith("|") and inner.endswith("|")) or "\\" in inner:
            return None
        parsed.append([cell.strip() for cell in inner[1:-1].split("|")])
    if len({len(r) for r in parsed}) != 1:
        return None
    rule = len(parsed) > 1 and all(re.fullmatch(r":?-{3,}:?", c) for c in parsed[1])
    head, body = (parsed[0], parsed[2:]) if rule else (None, parsed)
    return {"type": "table", "head": [spans(c) for c in head] if head else None,
            "rows": [[spans(c) for c in r] for r in body]}


def items(lines: list[str], multi_end: list[int | None] | None = None) -> dict | None:
    """A list keeps each marker and its nesting rank; a lost parent or deep nesting stays verbatim."""
    if multi_end is None:
        multi_end = _analyze_lines(lines)[3]
    found = []
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        inline_end = multi_end[idx]
        if match := ITEM.match(line):
            extra = [l.strip() for l in lines[idx + 1 : inline_end + 1]] if inline_end is not None else []
            chunk = "\n".join([line[match.end():], *extra])
            found.append([match.group(1).expandtabs(4), match.group(2), chunk])
            idx = (inline_end + 1) if inline_end is not None else (idx + 1)
        elif found:
            if len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip()) >= 4:
                return None  # an indented block inside a list is code-like: keep the whole list verbatim
            if inline_end is not None:
                found[-1][2] += "\n" + "\n".join(l.strip() for l in lines[idx : inline_end + 1])
                idx = inline_end + 1
            else:
                found[-1][2] += "\n" + line.strip()
                idx += 1
        else:
            idx += 1
    ranks = sorted({len(indent) for indent, _, _ in found})
    if ranks[0] > 0 or len(ranks) > 4:
        return None
    return {"type": "list", "items": [{"depth": ranks.index(len(indent)), "marker": marker, "spans": spans(text)}
                                      for indent, marker, text in found]}


def _starts_block(line: str, active: str) -> bool:
    return bool(FENCE.match(line) or line.lstrip().startswith("|") or ITEM.match(line)
                or SUB.fullmatch(active) or line.startswith(INDENTED))


def blocks(text: str, first_line: int | list[int] = 1) -> list[dict]:
    """Code, table, list, subheading, whole-line HTML comment, raw HTML and paragraph blocks; any other shape as verbatim text.
    Each block carries `line`, the file line of its first text line (`first_line` is the line of
    the text's first line, or the file line of every text line). Body row k of a table with a
    header sits at line + 2 + k."""
    out, lines, i = [], text.split("\n"), 0
    _, whole_comment, whole_raw, multi_end, _, heading_lines = _analyze_lines(lines)
    at = (lambda k: first_line + k) if isinstance(first_line, int) else (lambda k: first_line[min(k, len(first_line) - 1)])
    verbatim = lambda start, end: {"type": "text", "text": "\n".join(lines[start:end])}
    while i < len(lines):
        line, start = lines[i], i
        if not line.strip():
            i += 1
            continue
        if marker := FENCE.match(line):
            i += 1
            while i < len(lines) and not closes(lines[i], marker.group(1)):
                i += 1
            found = {"type": "code", "text": "\n".join(lines[start:i + 1])}
            i += 1
        elif (end := whole_comment[i]) is not None:
            i = end + 1
            found = {"type": "comment", "text": "\n".join(lines[start:i])}
        elif (end := whole_raw[i]) is not None:
            i = end + 1
            found = verbatim(start, i)
        elif line.startswith(INDENTED):
            while (
                i < len(lines)
                and (lines[i].startswith(INDENTED) or not lines[i].strip())
                and whole_comment[i] is None
                and whole_raw[i] is None
            ):
                inline_end = multi_end[i]
                i = (inline_end + 1) if inline_end is not None else (i + 1)
            end = i
            while end > start and not lines[end - 1].strip():
                end -= 1
            found = verbatim(start, end)
        elif line.lstrip().startswith("|"):
            has_unclosed_span = False
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                if (inline_end := multi_end[i]) is not None:
                    has_unclosed_span = True
                    i = inline_end + 1
                else:
                    i += 1
            found = (None if has_unclosed_span else table(lines[start:i])) or verbatim(start, i)
        elif ITEM.match(line):
            while (
                i < len(lines)
                and lines[i].strip()
                and not FENCE.match(lines[i])
                and not lines[i].lstrip().startswith("|")
                and not SUB.fullmatch(heading_lines[i])
                and whole_comment[i] is None
                and whole_raw[i] is None
            ):
                inline_end = multi_end[i]
                i = (inline_end + 1) if inline_end is not None else (i + 1)
            rel_multi = [e - start if e is not None else None for e in multi_end[start:i]]
            found = items(lines[start:i], rel_multi) or verbatim(start, i)
        elif (inline_end := multi_end[start]) is not None:
            i = inline_end + 1
            found = verbatim(start, i)
        elif heading := SUB.fullmatch(heading_lines[start]):
            found = {"type": "heading", "spans": spans(heading.group(1))}
            i += 1
        elif line.strip():
            i = start + 1
            while (
                i < len(lines)
                and lines[i].strip()
                and not _starts_block(lines[i], heading_lines[i])
                and whole_comment[i] is None
                and whole_raw[i] is None
                and multi_end[i] is None
            ):
                i += 1
            found = {"type": "para", "spans": spans(" ".join(l.strip() for l in lines[start:i]))}
        else:
            i += 1
            continue
        out.append({**found, "line": at(start)})
    return out
