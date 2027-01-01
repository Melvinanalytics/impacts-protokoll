from pathlib import Path
import subprocess

import yaml

from impacts_protocol import init_workspace, file_references as raw_references, validate
from impacts_protocol.io import load_frontmatter, load_frontmatter_and_body
from tests import PIN


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def codes(root: Path) -> set[str]:
    return {issue.code for issue in validate(root).issues}


def write_context(path: Path, metadata: dict, body: str = "Arbeitskontext") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frontmatter = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False).rstrip()
    path.write_text(f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8")


def write_step(
    root: Path,
    slug: str,
    *,
    step_id: str | None = None,
    routes: dict[str, str] | None = None,
    gate: str | None = None,
    owner: str | None = None,
    phase: str | None = None,
) -> Path:
    path = root / slug / "CONTEXT.md"
    metadata = {
        "type": "step",
        "id": step_id or f"step:{slug}",
        "inputs": ["input/auftrag.md"],
        "outputs": ["output/ergebnis.md"],
        "check": "Ergebnis ist vollständig",
        "routes": routes or {"fertig": "end:fertig"},
    }
    if owner is not None:
        metadata["owner"] = owner
    if phase is not None:
        metadata["phase"] = phase
    if gate is not None:
        metadata["gate"] = gate
    write_context(path, metadata, "## Bearbeitung\n\nErzeuge das deklarierte Ergebnis.")
    return path


write_workstep = write_step


def write_process(root: Path) -> Path:
    write_context(
        root / "CONTEXT.md",
        {
            "type": "process",
            "id": "process:video",
            "result": {
                "summary": "Veröffentlichtes Video",
                "metric": "Durchlaufzeit",
                "acceptance": ["Video veröffentlicht"],
            },
            "entry_ref": "step:start",
        },
        "# Video-Produktion",
    )
    write_step(
        root,
        "start",
        routes={"weiter": "step:pruefen"},
    )
    write_step(
        root,
        "pruefen",
        routes={
            "approved": "end:video-veroeffentlicht",
            "rejected": "step:start",
        },
        gate="human",
    )
    return root


write_hauptprozess = write_process


def read_context(path: Path) -> dict:
    return load_frontmatter(path)


def replace_context(path: Path, metadata: dict) -> None:
    if metadata.get("type") == "workspace":
        _, body = load_frontmatter_and_body(path)
        write_context(path, metadata, body)
        return
    if metadata.get("type") == "case":
        for entry in metadata.get("attempts", []):
            if isinstance(entry, dict):
                for reference in entry.get("written", []) if isinstance(entry.get("written"), list) else []:
                    if isinstance(reference, dict) and "path" in reference:
                        parts = reference["path"].split("/")
                        if len(parts) > 2 and parts[0] == "cases":
                            parts[1] = path.parent.name
                            reference["path"] = "/".join(parts)
    elif metadata.get("type") == "vorgang":
        for entry in metadata.get("laufpfad", []):
            if isinstance(entry, dict):
                for reference in entry.get("geschrieben", []) if isinstance(entry.get("geschrieben"), list) else []:
                    if isinstance(reference, dict) and "pfad" in reference:
                        parts = reference["pfad"].split("/")
                        if len(parts) > 2 and parts[0] == "vorgaenge":
                            parts[1] = path.parent.name
                            reference["pfad"] = "/".join(parts)
    write_context(path, metadata, "## Bearbeitung\n\nErzeuge das deklarierte Ergebnis.")


HUMAN = {"by": "human:prueferin", "at": "2026-08-30T10:00:00+02:00"}


def committed_workspace(base: Path, name: str = "kunde") -> tuple[Path, str]:
    """A workspace with the video process committed; returns (root, process tree oid)."""
    root = base / name
    init_workspace(root)
    router = root / "CONTEXT.md"
    router.write_text(
        router.read_text(encoding="utf-8")
        + "\nStore: synthetic-store Synthetic inaccessible store\n"
        + "Store: unavailable-synthetic-store Synthetic inaccessible store\n",
        encoding="utf-8",
    )
    write_process(root / "processes" / "video")
    git(root, "init", "-b", "main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "Test")
    git(root, "add", ".")
    git(root, "commit", "-m", "process v1")
    return root, git(root, "rev-parse", "HEAD:processes/video")


def make_attempt(
    case: Path,
    slug: str,
    number: int,
    *,
    input_bytes: str | None = None,
    output_bytes: str | None = None,
) -> Path:
    attempt = case / slug / f"{number:03d}"
    (attempt / "output").mkdir(parents=True, exist_ok=True)
    (fixture_path(attempt, "input")).mkdir(parents=True, exist_ok=True)
    if input_bytes is not None:
        (fixture_path(attempt, "input") / "auftrag.md").write_text(input_bytes, encoding="utf-8")
    if output_bytes is not None:
        (attempt / "output").mkdir(parents=True, exist_ok=True)
        (attempt / "output" / "ergebnis.md").write_text(output_bytes, encoding="utf-8")
    return attempt


def entry_active(
    slug: str,
    number: int,
    attempt: Path,
    *,
    status_since: str = "2026-08-30T09:00:00+02:00",
) -> dict:
    return {
        "step_ref": f"step:{slug}",
        "number": number,
        "status": "active",
        "status_since": status_since,
        "read": fixture_references(attempt, ["input/auftrag.md"]),
    }


def entry_waiting(slug: str, number: int, attempt: Path) -> dict:
    entry = entry_active(slug, number, attempt)
    entry["status"] = "waiting"
    request = attempt / "output/warten.md"
    request.write_text("Synthetic request recorded as sent; awaiting response.\n", encoding="utf-8")
    entry["resume"] = {
        "trigger": "synthetisches Ereignis",
        "continuation_ref": request.relative_to(attempt.parents[3]).as_posix(),
    }
    return entry


def entry_completed(
    slug: str,
    number: int,
    attempt: Path,
    route: str,
    *,
    approval: dict | None = None,
    freigabe: dict | None = None,
) -> dict:
    entry = entry_active(slug, number, attempt)
    entry["status"] = "completed"
    entry["selected_route"] = route
    entry["written"] = fixture_references(attempt, ["output/"])
    effective_approval = approval if approval is not None else freigabe
    if effective_approval is not None:
        entry["approval"] = effective_approval
    return entry


def write_case(root: Path, name: str, revision: str, entries: list[dict]) -> Path:
    case = root / "cases" / name
    write_context(
        case / "CONTEXT.md",
        {
            "type": "case",
            "protocol": PIN,
            "id": f"case:{name}",
            "process_revision": f"git-tree:{revision}",
            "attempts": entries,
        },
        f"# {name}",
    )
    return case


write_vorgang = write_case


def rewrite_case(case: Path, entries: list[dict]) -> None:
    metadata = read_context(case / "CONTEXT.md")
    metadata["attempts"] = entries
    replace_context(case / "CONTEXT.md", metadata)


rewrite_vorgang = rewrite_case


def issues_for(root: Path, prefix: str):
    return [issue for issue in validate(root).issues if issue.path.startswith(prefix)]


def source_home(attempt: Path) -> Path:
    workspace = attempt.parents[3]
    (workspace / "records").mkdir(exist_ok=True)
    router = workspace / "CONTEXT.md"
    for line in ("Form: records/ Record Library per source record", "[Records](records/CONTEXT.md)"):
        if line not in router.read_text(encoding="utf-8"):
            with router.open("a", encoding="utf-8") as handle:
                handle.write("\n" + line + "\n")
    case = attempt.parents[1].name
    records_router = workspace / "records" / "CONTEXT.md"
    if not records_router.exists():
        records_router.write_text("# Records\n\n## What to load\n\n## Overview\n\n", encoding="utf-8")
    link = f"- [{case}]({case}/)\n"
    if link not in records_router.read_text(encoding="utf-8"):
        with records_router.open("a", encoding="utf-8") as handle:
            handle.write(link)
    return workspace / "records" / case / attempt.parent.name / attempt.name


def fixture_path(base: Path, relative: str) -> Path:
    """Resolve synthetic input declarations to their record home."""
    joined = base / relative
    parts = joined.parts
    if ("cases" in parts or "vorgaenge" in parts) and "input" in parts:
        index = parts.index("input")
        attempt = Path(*parts[:index])
        return source_home(attempt).joinpath(*parts[index + 1 :])
    return joined


def fixture_references(root: Path, declared: list[str]) -> list[dict]:
    """Commit synthetic record sources; emit actual Core file references."""
    if ("cases" not in root.parts and "vorgaenge" not in root.parts) or not root.name.isdigit():
        return raw_references(root, declared)
    workspace = root.parents[3]
    references = []
    for item in declared:
        path = fixture_path(root, item)
        relative = path.relative_to(workspace).as_posix()
        records = raw_references(workspace, [relative])
        if item == "input" or item.startswith("input/"):
            git(workspace, "add", "--", relative)
            changed = subprocess.run(
                ["git", "-C", str(workspace), "diff", "--cached", "--quiet", "HEAD", "--", relative]
            ).returncode
            if changed:
                git(
                    workspace,
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.invalid",
                    "commit",
                    "--only",
                    "-m",
                    "Capture synthetic source",
                    "--",
                    relative,
                )
            revision = "git-commit:" + git(workspace, "log", "-1", "--format=%H", "--", relative)
            for record in records:
                record["revision"] = revision
                record["input"] = item
        references.extend(records)
    return references
