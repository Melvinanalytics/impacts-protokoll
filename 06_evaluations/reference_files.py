"""Synthetic walk file binding. Logical input names resolve to recorded references."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess

from impacts_protocol import ValidationReport, file_references as raw_references
from impacts_protocol.io import load_frontmatter
from impacts_protocol.reference_files import (
    HANDOFF_MAPPING_RE,
    HandoffMapping,
    parse_handoff_mappings,
    parse_handoff_mappings_with_lines,
)
from impacts_protocol.topology import visible_lines

__all__ = [
    "HANDOFF_MAPPING_RE",
    "HandoffMapping",
    "can_continue",
    "content_digest",
    "git",
    "input_file",
    "parse_handoff_mappings",
    "parse_handoff_mappings_with_lines",
    "raw_references",
    "references",
    "register_record",
    "source_home",
    "valid_for",
]


def _active_markdown_lines(body: str) -> list[str]:
    """Return non-empty Markdown body lines outside HTML comments, raw/code HTML blocks, and code blocks."""
    return [line.rstrip() for line in visible_lines(body) if line.strip()]


def valid_for(report: ValidationReport, case: str, *, allow_superseded: bool = False) -> bool:
    """A skipped or superseded case has no issues. It still cannot supply a checked transition."""
    if re.fullmatch(r"cases/[a-z0-9]+(?:-[a-z0-9]+)*\Z", case) is None:
        return False
    target = f"{case}/CONTEXT.md"
    case_ctx = Path(report.root) / target if report.root is not None else None
    return (
        report.valid
        and report.pin is not None
        and report.workspace_judged
        and not report.preview_pin
        and case_ctx is not None
        and not case_ctx.is_symlink()
        and case_ctx.is_file()
        and all(item.path != target for item in report.not_judged)
        and (allow_superseded or target not in report.superseded)
    )


def can_continue(report: ValidationReport, case: str) -> bool:
    """Return True only when the case is valid, judged, and not superseded."""
    return valid_for(report, case, allow_superseded=False)


def source_home(attempt: Path) -> Path:
    return attempt.parents[3] / "records" / attempt.parents[1].name / attempt.parent.name / attempt.name


def register_record(workspace: Path, case: str) -> None:
    (workspace / "records").mkdir(exist_ok=True)
    router = workspace / "CONTEXT.md"
    for line in ("Form: records/ Record Library per source record", "[Records](records/CONTEXT.md)"):
        if line not in router.read_text(encoding="utf-8"):
            with router.open("a", encoding="utf-8") as handle:
                handle.write("\n" + line + "\n")
    records = workspace / "records" / "CONTEXT.md"
    body = records.read_text(encoding="utf-8") if records.is_file() else "# Records\n\n## What to load\n\n## Overview\n\n"
    if f"- [{case}]({case}/)\n" not in body:
        records.write_text(body + f"- [{case}]({case}/)\n", encoding="utf-8")


def input_file(attempt: Path, slot: str) -> Path:
    """Resolve a logical input of this attempt, never an output or a path into another step."""
    relative = Path(slot).relative_to("material")
    if ".." in relative.parts:
        raise ValueError("input outside material")
    context = attempt.parents[1] / "CONTEXT.md"
    if context.is_file() and relative.parts:
        for entry in load_frontmatter(context).get("attempts", []):
            if (
                entry.get("step_ref") == "step:" + attempt.parent.name
                and entry.get("number") == int(attempt.name)
            ):
                paths = [
                    ref["path"]
                    for ref in entry.get("read", [])
                    if ref.get("input") == slot and "revision" not in ref
                ]
                if paths:
                    (path,) = paths
                    return attempt.parents[3] / path
    return source_home(attempt) / relative


def references(attempt: Path, declared: list[str]) -> list[dict]:
    root = attempt.parents[3]
    (attempt / "output").mkdir(parents=True, exist_ok=True)
    result = []
    for name in declared:
        path = input_file(attempt, name) if name.startswith("material/") else attempt / name
        relative = path.relative_to(root).as_posix()
        records = raw_references(root, [relative])
        if path.is_relative_to(source_home(attempt)):
            register_record(root, attempt.parents[1].name)
            subprocess.run(["git", "-C", str(root), "add", "--", relative], check=True, capture_output=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "-c",
                    "user.name=Synthetic fixture",
                    "-c",
                    "user.email=fixture@example.invalid",
                    "commit",
                    "--only",
                    "--allow-empty",
                    "-qm",
                    "Bind synthetic record",
                    "--",
                    relative,
                ],
                check=True,
                capture_output=True,
            )
            commit = subprocess.check_output(
                ["git", "-C", str(root), "log", "-1", "--format=%H", "--", relative], text=True
            ).strip()
            for ref in records:
                ref["revision"] = "git-commit:" + commit
        if name.startswith("material/"):
            for ref in records:
                ref["input"] = name
        result.extend(records)
    return result


def content_digest(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
