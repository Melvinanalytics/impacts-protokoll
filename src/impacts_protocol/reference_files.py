"""Canonical parser for declared producer-to-consumer handoff mapping lines."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from .topology import segments

HANDOFF_MAPPING_RE = re.compile(
    r"^On route `([^`]+)`: `([^`]+) -> (step:[a-z0-9]+(?:-[a-z0-9]+)*):([^`]+)`\.$"
)


@dataclass(frozen=True)
class HandoffMapping:
    route: str
    producer_output: str
    consumer_slug: str
    consumer_input: str

    def origin(self, producer_slug: str, attempt: int) -> str:
        return f"{producer_slug}/{attempt:03d}/{self.producer_output}"

    @property
    def provenance_input(self) -> str:
        path = Path(self.consumer_input)
        return (path.parent / f"{path.stem}-provenance{path.suffix}").as_posix()


def _visible_lines_with_numbers(body: str) -> list[tuple[int, str]]:
    """Return `(1-based_line_no, visible_text)` outside fences, comments and raw HTML blocks."""
    parts: list[str] = []
    for kind, text in segments(body):
        if kind in ("text", "code"):
            parts.append(text)
        elif kind == "fence":
            parts.append("\n" * text.count("\n"))
        elif kind in ("comment", "html_raw"):
            parts.append("\n" * text.count("\n") or " ")
    return [
        (line_no, raw.rstrip())
        for line_no, raw in enumerate("".join(parts).split("\n"), start=1)
        if raw.strip()
    ]


def parse_handoff_mappings_with_lines(
    body: str,
    *,
    strict: bool = False,
) -> list[tuple[int, str, str, str, str]]:
    """Parse active `On route` handoff mapping lines, returning `(line_no, route, out_path, target_id, in_slot)`."""
    found: list[tuple[int, str, str, str, str]] = []
    for line_no, line in _visible_lines_with_numbers(body):
        match = HANDOFF_MAPPING_RE.fullmatch(line)
        if match is not None:
            route, out_path, target_id, in_slot = match.groups()
            found.append((line_no, route, out_path, target_id, in_slot))
        elif strict:
            if "->" in line and (
                "route" in line.lower() or "step:" in line or "arbeitsschritt:" in line
            ):
                raise ValueError(f"malformed handoff mapping: {line}")
            if re.match(r"^(?:On |Bei )?[Rr]oute `[^`]+`:", line):
                raise ValueError(f"malformed handoff mapping: {line}")
    return found


def parse_handoff_mappings(body: str) -> list[HandoffMapping]:
    """Strictly parse declared `On route` handoff mappings outside HTML comments and code blocks."""
    return [
        HandoffMapping(route, out_path, target_id.split(":", 1)[1], in_slot)
        for _line_no, route, out_path, target_id, in_slot in parse_handoff_mappings_with_lines(
            body, strict=True
        )
    ]
