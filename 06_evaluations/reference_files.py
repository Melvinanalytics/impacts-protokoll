"""Synthetic walk file binding. Logical input names resolve to recorded references."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
import subprocess

from impacts_protocol import ValidationReport, file_references as raw_references
from impacts_protocol.io import load_frontmatter
from impacts_protocol.topology import visible_lines

HANDOFF_MAPPING_RE = re.compile(
    r"^Bei Route `([^`]+)`: `([^`]+) -> arbeitsschritt:([^:/`]+):([^`]+)`\.$"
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
        return (path.parent / f"{path.stem}-herkunft{path.suffix}").as_posix()


def _active_markdown_lines(body: str) -> list[str]:
    """Return non-empty Markdown body lines outside HTML comments, raw/code HTML blocks, and code blocks."""
    return [line.rstrip() for line in visible_lines(body) if line.strip()]


def parse_handoff_mappings(body: str) -> list[HandoffMapping]:
    """Parse declared handoff mappings outside HTML comments and code blocks."""
    mappings: list[HandoffMapping] = []
    for line in _active_markdown_lines(body):
        match = HANDOFF_MAPPING_RE.fullmatch(line)
        if match:
            mappings.append(HandoffMapping(*match.groups()))
        elif "->" in line and ("Route" in line or "arbeitsschritt:" in line):
            raise ValueError(f"malformed handoff mapping: {line}")
        elif re.match(r"^(?:Bei )?Route `[^`]+`:", line):
            raise ValueError(f"malformed handoff mapping: {line}")
    return mappings


def valid_for(report: ValidationReport, case: str, *, allow_superseded: bool = False) -> bool:
    """A skipped or superseded case has no issues. It still cannot supply a checked transition."""
    target = f"{case}/CONTEXT.md"
    return (report.valid and report.pin is not None and report.workspace_judged
            and all(item.path != target for item in report.not_judged)
            and (allow_superseded or target not in report.superseded))


def can_continue(report: ValidationReport, case: str) -> bool:
    """Return True only when the case is valid, judged, and not superseded."""
    return valid_for(report, case, allow_superseded=False)


def source_home(attempt: Path) -> Path:
    return attempt.parents[3] / "records" / attempt.parents[1].name / attempt.parent.name / attempt.name


def register_record(workspace: Path, case: str) -> None:
    (workspace / "records").mkdir(exist_ok=True)
    router = workspace / "CONTEXT.md"
    for line in ("Form: records/ Record Library per source record", "[Records](records/CONTEXT.md)"):
        if line not in router.read_text():
            with router.open("a") as handle:
                handle.write("\n" + line + "\n")
    records = workspace / "records" / "CONTEXT.md"
    body = records.read_text() if records.is_file() else "# Records\n\n## What to load\n\n## Overview\n\n"
    if f"- [{case}]({case}/)\n" not in body:
        records.write_text(body + f"- [{case}]({case}/)\n")


def input_file(attempt: Path, slot: str) -> Path:
    """Resolve a logical input of this attempt, never an output or a path into another step."""
    relative = Path(slot).relative_to("material")
    if ".." in relative.parts:
        raise ValueError("input outside material")
    context = attempt.parents[1] / "CONTEXT.md"
    if context.is_file() and relative.parts:
        for entry in load_frontmatter(context).get("laufpfad", []):
            if (entry.get("arbeitsschritt_ref") == "arbeitsschritt:" + attempt.parent.name
                    and entry.get("nummer") == int(attempt.name)):
                paths = [ref["pfad"] for ref in entry.get("gelesen", [])
                         if ref.get("eingabe") == slot and "revision" not in ref]
                if paths:
                    path, = paths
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
            subprocess.run(['git', '-C', str(root), 'add', '--', relative], check=True, capture_output=True)
            subprocess.run(['git', '-C', str(root), '-c', 'user.name=Synthetic fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '--only', '--allow-empty', '-qm', 'Bind synthetic record', '--', relative], check=True, capture_output=True)
            commit = subprocess.check_output(['git', '-C', str(root), 'log', '-1', '--format=%H', '--', relative], text=True).strip()
            for ref in records:
                ref['revision'] = 'git-commit:' + commit
        if name.startswith("material/"):
            for ref in records:
                ref['eingabe'] = name
        result.extend(records)
    return result


def content_digest(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
