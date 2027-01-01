"""Read-only validation for the minimal file-native IMPACTS contract."""

from collections import deque
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date, datetime
from importlib import resources
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from typing import Any, Callable, Iterable
import unicodedata

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from yaml import YAMLError

from .generator import WORKSPACE_FOLDERS
from .hashing import HashSurfaceError, _has_symlink_component, file_references, file_sha256
from .io import load_frontmatter_and_body, parse_frontmatter
from .model import Issue, NotJudged, ValidationReport, derive_progress, judged_counts
from .topology import NAVIGATION, blocks_cases, body_lines, check_protocol_citations_tree, check_topology
from .version import protocol_line, protocol_release


SCHEMA_NAMES = (
    "result",
    "process",
    "step",
    "case",
)
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
TWO_DIGIT_SLUG_START = re.compile(r"[0-9]{2}(?:-\S*|\Z)")
# `\Z` matches the schema `(?![\s\S])` terminator so trailing newlines never bypass end checks.
END_REF = re.compile(r"end:[a-z0-9]+(?:-[a-z0-9]+)*\Z")
OUTPUT_REF_PATH = re.compile(
    r"(cases|vorgaenge)/([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)/([0-9]{3})/output/(.+)\Z"
)
GATE_RULE = "; approval and a gate route come only from the responsible human's decision"
GATE_FIX = (
    "; preserve decision evidence; correct serialization only against its evidenced source, "
    "otherwise obtain the missing or corrected decision from the responsible human; "
    "block dependent use and preserve completed history"
)


def _classify_definition_folder(name: str) -> tuple[str | None, str | None]:
    """Strip at most one leading NN- display prefix and classify the remaining slug."""
    candidate = name[3:] if re.match(r"[0-9]{2}-", name) else name
    if SLUG.fullmatch(candidate) is None:
        return None, "structure.level"
    if TWO_DIGIT_SLUG_START.fullmatch(candidate) is not None:
        return None, "structure.slug"
    return candidate, None


def _definition_slug(name: str) -> str | None:
    """Remove a hand-written display prefix; preserve the stable domain slug."""
    slug, _error = _classify_definition_folder(name)
    return slug


@dataclass(frozen=True)
class Process:
    root: Path
    process: dict[str, Any]
    steps: dict[str, tuple[Path, dict[str, Any]]]


class SchemaRegistry:
    """Load the four packaged protocol schemas as one reference registry."""

    def __init__(self):
        self._validators: dict[str, Draft202012Validator] = {}
        self._schemas: dict[str, dict[str, Any]] | None = None

    def errors(self, schema_name: str, document: dict[str, Any]):
        validator = self._validators.get(schema_name)
        if validator is None:
            schemas = self._load_schemas()
            registry = Registry().with_resources(
                (schema["$id"], Resource.from_contents(schema))
                for schema in schemas.values()
            )
            validator = Draft202012Validator(
                schemas[schema_name],
                registry=registry,
            )
            self._validators[schema_name] = validator
        return sorted(
            validator.iter_errors(document),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )

    def schemas(self) -> dict[str, dict[str, Any]]:
        """The packaged schemas by name, as copies for readers such as the view."""
        return deepcopy(self._load_schemas())

    def _load_schemas(self) -> dict[str, dict[str, Any]]:
        if self._schemas is not None:
            return self._schemas
        self._schemas = {
            name: json.loads(self._schema_text(name)) for name in SCHEMA_NAMES
        }
        return self._schemas

    def _schema_text(self, schema_name: str) -> str:
        filename = f"{schema_name}.schema.json"
        try:
            return (
                resources.files("impacts_protocol.schemas")
                .joinpath(filename)
                .read_text(encoding="utf-8")
            )
        except ModuleNotFoundError:
            return (
                Path(__file__).resolve().parents[2]
                / "02_protocol"
                / "schemas"
                / filename
            ).read_text(encoding="utf-8")


SCHEMA_REGISTRY = SchemaRegistry()


def validate(root: Path, *, release: str | None = None, preview_pin: bool = False,
             protocol_source: Path | None = None) -> ValidationReport:
    """Validate a workspace or process without changing files."""
    release = protocol_release() if release is None else release
    if protocol_line(release) is None:
        raise ValueError(f"Invalid validator release: {release!r}")
    not_judged: list[NotJudged] = []
    external_references: list[dict] = []
    judged = judged_counts()
    pin = None
    topology = None
    top_level_forms: dict[str, str] = {}
    superseded: tuple[str, ...] = ()
    used_preview = False
    root = Path(root)
    issues: list[Issue] = []
    if root.is_symlink():
        return ValidationReport(
            (Issue("structure.symlink", str(root), "Root directory is a symlink; use a regular directory"),),
            release=release,
            root=str(root),
        )
    if not root.is_dir():
        return ValidationReport(
            (Issue("structure.level", str(root), "Root directory does not exist; supply an existing workspace or process"),),
            release=release,
            root=str(root),
        )
    checked_protocol_source: Path | None = None
    if protocol_source is not None:
        ps = Path(protocol_source)
        if ps.is_symlink() or (ps / "02_protocol").is_symlink():
            return ValidationReport(
                (Issue("structure.symlink", str(ps), "Protocol source or its 02_protocol/ directory is a symlink; use a regular directory"),),
                release=release,
                root=str(root),
            )
        if not ps.is_dir() or not (ps / "02_protocol").is_dir():
            return ValidationReport(
                (Issue("structure.level", str(ps), "Protocol source must be an existing directory containing 02_protocol/"),),
                release=release,
                root=str(root),
            )
        checked_protocol_source = ps
    try:
        metadata = _load_context(root / "CONTEXT.md", root, issues)
        root_type = metadata.get("type") if metadata is not None else None
        if root_type == "workspace" and not set(metadata) <= {"type", "protocol"}:
            _add(
                issues,
                "routing.type",
                root / "CONTEXT.md",
                root,
                "Root router frontmatter must contain only type and protocol",
            )
        if root_type == "workspace":
            pin = metadata.get("protocol") if isinstance(metadata.get("protocol"), str) else None
            effective_pin = pin
            if "protocol" not in metadata:
                _add(issues, "schema.invalid", root / "CONTEXT.md", root,
                     f"protocol pin missing; add protocol: {release} to the frontmatter")
            elif protocol_line(metadata.get("protocol")) is None:
                _add(issues, "schema.invalid", root / "CONTEXT.md", root,
                     "Workspace protocol must be a release tag vMAJOR.MINOR.PATCH")
            elif protocol_line(metadata["protocol"]) != protocol_line(release):
                if preview_pin:
                    effective_pin = release
                else:
                    not_judged.append(NotJudged("CONTEXT.md", metadata["protocol"], release))
                    _add(
                        issues,
                        "binding.protocol_mismatch",
                        root / "CONTEXT.md",
                        root,
                        f"Workspace protocol pin {metadata['protocol']} does not match validator release {release}; "
                        "validate with its pinned reader or pass --preview-pin for read-only inspection",
                    )
                    return ValidationReport(_ordered(issues), tuple(not_judged), release=release, pin=pin, root=str(root))
            if issues:
                return ValidationReport(_ordered(issues), release=release, pin=pin, root=str(root))
            used_preview = bool(preview_pin)
            judged["workspace"] = 1
            topology = check_topology(
                root, SCHEMA_REGISTRY.schemas()["case"]["$defs"]["approval"]["properties"]["by"]["pattern"],
                protocol_source=checked_protocol_source)
            top_level_forms = {path.name: form for path, form in sorted(topology.forms.items()) if path.parent == topology.root}
            issues.extend(topology.issues)
            superseded = _validate_workspace(
                root, issues, not_judged, release, effective_pin, external_references,
                judged, root_pin_mismatch=(protocol_line(pin) != protocol_line(release)),
            )
        elif root_type == "process":
            _validate_process(root, issues, judged=judged)
            if checked_protocol_source is not None:
                topology = check_protocol_citations_tree(root, checked_protocol_source)
                issues.extend(topology.issues)
        elif metadata is not None:
            _add(issues, "routing.type", root / "CONTEXT.md", root, "Root type must be workspace or process")
    except (OSError, RuntimeError) as error:
        _add(issues, "structure.level", root, root, f"Core tree cannot be read: {error}; restore read access to the workspace and its regular files")
    return ValidationReport(
        _ordered(issues), tuple(not_judged), superseded, len(external_references),
        tuple({"case": ref["case"], "pointer": ref["pointer"]} for ref in external_references),
        release, pin, judged, tuple(topology.held) if topology else (), top_level_forms, used_preview,
        protocol_citations_checked=topology.protocol_citations_checked if topology else None,
        plans=tuple(topology.plans) if topology else (),
        root=str(root),
    )


def _declared_stores(body: str) -> set[str]:
    """Read column-zero Store declarations outside Markdown code fences."""
    return {match[1] for line in body_lines(body)
            if (match := re.match(r"Store:[ \t]+(\S+)", line))}


def _reject_retired_case_entry(
    case_root: Path,
    workspace: Path,
    issues: list[Issue],
    not_judged: list[NotJudged],
    release: str,
) -> None:
    context_path = case_root / "CONTEXT.md"
    rel_router = context_path.relative_to(workspace).as_posix()
    document = _load_context(context_path, workspace, issues)
    if document is None:
        not_judged.append(
            NotJudged(rel_router, None, release, reason="retired vorgaenge/ router is unreadable or missing")
        )
        return
    recorded = document.get("protocol")
    recorded_str = recorded if isinstance(recorded, str) else None
    recorded_line = protocol_line(recorded)
    if "protocol" not in document:
        not_judged.append(
            NotJudged(rel_router, None, release, reason="retired vorgaenge/ router has no protocol pin")
        )
        _add(
            issues,
            "schema.invalid",
            context_path,
            workspace,
            f"Retired case {rel_router} has no protocol pin; inspect Git history to recover its recorded release "
            f"and validate it with that pinned reader instead of stamping {release}",
        )
        return
    if recorded_line is None:
        not_judged.append(
            NotJudged(rel_router, recorded_str, release, reason="retired vorgaenge/ router has an invalid protocol pin")
        )
        _add(
            issues,
            "schema.invalid",
            context_path,
            workspace,
            f"Retired case {rel_router} records invalid protocol pin {recorded!r}; "
            "inspect Git history and validate it with its original pinned reader",
        )
        return
    not_judged.append(NotJudged(rel_router, recorded_str, release))
    if recorded_line == protocol_line(release):
        _add(
            issues,
            "structure.level",
            context_path,
            workspace,
            f"Active cases must live under cases/<slug>/CONTEXT.md, not retired {rel_router}",
        )
    else:
        _add(
            issues,
            "binding.protocol_mismatch",
            context_path,
            workspace,
            f"Retired case {rel_router} is pinned to {recorded}, which is not supported by validator release {release}; "
            f"validate and resolve it with its {recorded} reader",
        )


def _validate_workspace(
    root: Path,
    issues: list[Issue],
    not_judged: list[NotJudged],
    release: str,
    workspace_pin: str,
    external_references: list[dict],
    judged: dict[str, int],
    *,
    root_pin_mismatch: bool = False,
) -> tuple[str, ...]:
    for folder in WORKSPACE_FOLDERS:
        path = root / folder
        if path.is_symlink():
            _add(issues, "structure.symlink", path, root, "Core folder is a symlink; replace it with a regular directory")
        elif path.exists() and not path.is_dir():
            _add(issues, "structure.level", path, root, "Workspace collection must be a directory")
    legacy_defs = root / "hauptprozesse"
    if legacy_defs.is_symlink():
        _add(issues, "structure.symlink", legacy_defs, root, "Retired hauptprozesse/ path is a symlink; remove it and use processes/")
    elif legacy_defs.exists() and not legacy_defs.is_dir():
        _add(issues, "structure.level", legacy_defs, root, "Retired hauptprozesse/ path is not a directory; remove it and use processes/")
    elif legacy_defs.is_dir():
        has_entries = any(legacy_defs.iterdir())
        _add(
            issues,
            "structure.level",
            legacy_defs,
            root,
            (
                f"Retired hauptprozesse/ collection is not supported under {release}; "
                "inspect historical definitions with their pinned pre-v0.14 reader or translate active definitions "
                "to processes/<process>/<NN-><step>/CONTEXT.md"
                if has_entries
                else "Retired hauptprozesse/ folder is empty; remove it and place flat process definitions at "
                "processes/<process>/<NN-><step>/CONTEXT.md"
            ),
        )
    legacy_cases = root / "vorgaenge"
    if legacy_cases.is_symlink():
        _add(issues, "structure.symlink", legacy_cases, root, "Retired vorgaenge/ path is a symlink; remove it and place active cases under cases/")
    elif legacy_cases.exists() and not legacy_cases.is_dir():
        _add(issues, "structure.level", legacy_cases, root, "Retired vorgaenge/ path is not a directory; remove it and place active cases under cases/")
    elif legacy_cases.is_dir():
        legacy_entries = sorted(legacy_cases.iterdir(), key=lambda item: item.name)
        if not legacy_entries:
            _add(
                issues,
                "structure.level",
                legacy_cases,
                root,
                "Retired vorgaenge/ folder is empty; remove it and place active cases under cases/<slug>/CONTEXT.md",
            )
        else:
            for path in legacy_entries:
                if path.is_symlink():
                    _add(issues, "structure.symlink", path, root, "Retired vorgaenge/ entry is a symlink; inspect historical work on its pinned reader without symlinks")
                    not_judged.append(NotJudged(path.relative_to(root).as_posix(), None, release, reason="retired vorgaenge/ entry is a symlink"))
                elif path.is_dir():
                    before = len(issues)
                    _reject_retired_case_entry(path, root, issues, not_judged, release)
                    router = (path / "CONTEXT.md").relative_to(root).as_posix()
                    issues[before:] = [
                        replace(issue, path=router, message=f"{issue.path}: {issue.message}")
                        if issue.path != router else issue
                        for issue in issues[before:]
                    ]
                else:
                    _add(issues, "structure.level", path, root, "Retired vorgaenge/ collection contains a non-directory; inspect historical work on its pinned reader or remove stray files")

    processes = root / "processes"
    if processes.is_dir() and not processes.is_symlink():
        identities: set[str] = set()
        for path in sorted(processes.iterdir(), key=lambda item: item.name):
            if path.is_symlink():
                _add(issues, "structure.symlink", path, root, "Process is a symlink; use a regular definition directory")
            elif path.is_dir():
                slug = _definition_slug(path.name)
                if slug is not None:
                    if slug in identities:
                        _add(issues, "structure.duplicate_id", path, root, f"Duplicate process ID: process:{slug}; give each definition a unique ID matching its folder slug")
                    identities.add(slug)
                before = len(issues)
                _validate_process(path, issues, judged=judged)
                prefix = path.relative_to(root)
                issues[before:] = [
                    replace(
                        issue,
                        path=(prefix if issue.path == "." else prefix / issue.path).as_posix(),
                    )
                    for issue in issues[before:]
                ]
            else:
                _add(issues, "structure.level", path, root, "processes/ contains a non-directory")

    definitions: dict[str, Process | str] = {}
    successors: dict[str, Path] = {}
    conflicting_successors: dict[str, list[Path]] = {}
    unjudged_successors: dict[str, Path] = {}
    attempt_deps: dict[tuple[str, str, str, int], set[tuple[str, str, str, int]]] = {}
    read_edges: set[tuple[tuple[str, str, str, int], tuple[str, str, str, int]]] = set()
    case_bounds: dict[str, tuple[tuple[str, str, str, int], tuple[str, str, str, int]]] = {}
    predecessor_links: list[tuple[str, str]] = []
    case_upstream_deps: dict[str, set[str]] = {}
    judged_cases: set[tuple[str, str]] = set()
    has_unpinned_or_invalid_case = False
    has_retired_collection = (
        legacy_defs.exists()
        or legacy_defs.is_symlink()
        or legacy_cases.exists()
        or legacy_cases.is_symlink()
    )
    reachable = _ReachableProcesses(workspace=root)
    with ExitStack() as snapshots:
        snapshots.callback(reachable.close)
        collection = root / "cases"
        if collection.is_dir() and not collection.is_symlink():
            for path in sorted(collection.iterdir(), key=lambda item: item.name):
                if path.is_symlink():
                    has_unpinned_or_invalid_case = True
                    _add(issues, "structure.symlink", path, root, "Case is a symlink; use a regular case directory")
                elif path.is_dir():
                    before = len(issues)
                    before_judged = judged["case"]
                    before_not_judged = len(not_judged)
                    _validate_case(
                        path, root, issues, definitions, snapshots, reachable,
                        not_judged, release, workspace_pin, successors,
                        conflicting_successors, unjudged_successors, external_references,
                        judged, attempt_deps,
                        read_edges=read_edges,
                        case_bounds=case_bounds,
                        predecessor_links=predecessor_links,
                        case_upstream_deps=case_upstream_deps,
                        judged_cases=judged_cases,
                    )
                    if judged["case"] == before_judged and len(not_judged) == before_not_judged:
                        has_unpinned_or_invalid_case = True
                    router = (path / "CONTEXT.md").relative_to(root).as_posix()
                    issues[before:] = [
                        replace(issue, path=router, message=f"{issue.path}: {issue.message}")
                        if issue.path != router else issue
                        for issue in issues[before:]
                    ]
                else:
                    _add(issues, "structure.level", path, root, "cases/ contains a non-directory")

        has_incompatible_scope = (
            has_retired_collection
            or bool(not_judged)
            or has_unpinned_or_invalid_case
        )
        judged_routers = {f"{coll}/{name}/CONTEXT.md" for coll, name in judged_cases}
        for predecessor, group in conflicting_successors.items():
            names = ", ".join(item.name for item in group)
            for successor in group:
                _add(issues, "execution.attempt", successor / "CONTEXT.md", root,
                     f"Predecessor has conflicting judged successors ({names}); resolve the fork so only one continuing case references it")
        for predecessor, successor in successors.items():
            if predecessor in unjudged_successors:
                _add(issues, "execution.attempt", successor / "CONTEXT.md", root,
                     f"Predecessor already has a successor not judged under this release: {unjudged_successors[predecessor].name}; reference the continuing case instead of creating a second successor")
            elif (
                has_incompatible_scope
                and predecessor not in conflicting_successors
                and predecessor in judged_routers
                and (successor.parent.name, successor.name) in judged_cases
            ):
                _add(
                    issues,
                    "execution.attempt",
                    successor / "CONTEXT.md",
                    root,
                    "Continuing case cannot supersede its predecessor while the workspace contains incompatible cases "
                    "or retired collections; resolve unjudged work on its pinned reader first",
                )
        for succ_rel, pred_rel in predecessor_links:
            if succ_rel != pred_rel and succ_rel in case_bounds and pred_rel in case_bounds:
                succ_first, pred_last = case_bounds[succ_rel][0], case_bounds[pred_rel][1]
                if succ_first != pred_last:
                    attempt_deps.setdefault(succ_first, set()).add(pred_last)
        _check_predecessor_cycles(successors, unjudged_successors, root, issues)
        _check_attempt_dependency_cycles(attempt_deps, read_edges, judged_cases, root, issues)

        _, body = load_frontmatter_and_body(root / "CONTEXT.md", root)
        stores = _declared_stores(body)
        for reference in external_references:
            store = reference["store"]
            if isinstance(store, str) and store not in stores:
                _add(issues, "binding.reference_missing", root / reference["case"], root,
                     f"{reference['pointer']}: external store {store!r} is undeclared; declare 'Store: {store} <location>' in the workspace root router")

        if root_pin_mismatch or has_incompatible_scope or any(blocks_cases(issue) for issue in issues):
            superseded: tuple[str, ...] = ()
        else:
            failed_routers: set[str] = set()
            for issue in issues:
                if issue.code in NAVIGATION or not issue.path.startswith("cases/"):
                    continue
                parts = issue.path.split("/")
                if len(parts) >= 2 and parts[1]:
                    failed_routers.add(f"cases/{parts[1]}/CONTEXT.md")
            for deps in case_upstream_deps.values():
                for dep_router in deps:
                    if dep_router not in judged_routers:
                        failed_routers.add(dep_router)
            changed = True
            while changed:
                changed = False
                for case_router, deps in case_upstream_deps.items():
                    if case_router not in failed_routers and (deps & failed_routers):
                        failed_routers.add(case_router)
                        changed = True
            superseded = tuple(sorted(
                predecessor
                for predecessor, successor in successors.items()
                if predecessor not in conflicting_successors
                and predecessor not in unjudged_successors
                and (successor / "CONTEXT.md").relative_to(root).as_posix() not in failed_routers
            ))

    return superseded


def _is_legacy_nested_group(step_root: Path, root: Path, nested_dirs: list[Path]) -> bool:
    """Detect a nested 3-level definition group under processes/<slug>/ without modifying files."""
    context = step_root / "CONTEXT.md"
    if not _has_symlink_component(context, root) and context.is_file():
        try:
            document, _ = load_frontmatter_and_body(context, root)
        except (OSError, ValueError, YAMLError):
            document = None
        if isinstance(document, dict) and document.get("type") == "teilprozess":
            return True
        if isinstance(document, dict) and document.get("type") in ("step", "arbeitsschritt"):
            return False
    return any(
        not _has_symlink_component(child / "CONTEXT.md", root) and (child / "CONTEXT.md").is_file()
        for child in nested_dirs
    )


def _validate_process(
    root: Path, issues: list[Issue], *, check_slug: bool = True, judged: dict[str, int] | None = None
) -> Process | None:
    before = len(issues)
    if judged is not None:
        judged["process"] += 1
    _reject_symlinks(root, root, issues)
    root_slug, root_slug_code = _classify_definition_folder(root.name)
    root_slug_valid = root_slug is not None
    if check_slug and not root_slug_valid:
        assert root_slug_code is not None
        _add(issues, root_slug_code, root, root, _slug_message("Process", root_slug_code))
    process = _load_context(
        root / "CONTEXT.md",
        root,
        issues,
        kind="process",
    )
    if process is None:
        return None
    process_id = process.get("id")
    if (
        check_slug
        and root_slug_valid
        and isinstance(process_id, str)
        and process_id != f"process:{root_slug}"
    ):
        _add(issues, "structure.level", root, root, _definition_id_message("Process", process_id, root_slug))
    step_dirs, complete_tree = _slug_children(root, root, issues, "Step")
    if check_slug and not root_slug_valid:
        complete_tree = False
    if not step_dirs and complete_tree:
        _add(issues, "structure.level", root, root, "Process needs at least one step")

    steps: dict[str, tuple[Path, dict[str, Any]]] = {}
    if process.get("type") != "process":
        complete_tree = False
    for step_root in step_dirs:
        if judged is not None:
            judged["step"] += 1
        nested_dirs, step_complete = _slug_children(step_root, root, issues, "Step")
        if _is_legacy_nested_group(step_root, root, nested_dirs):
            if judged is not None:
                judged["step"] -= 1
            _add(
                issues,
                "structure.level",
                step_root,
                root,
                "Nested 3-level definition layout is not active; place each step directly at "
                "processes/<process>/<NN-><step>/CONTEXT.md without an intermediate folder "
                "(preserve existing historical case bindings)",
            )
            complete_tree = False
            continue
        if nested_dirs:
            _add(
                issues,
                "structure.level",
                step_root,
                root,
                "Step must not contain subfolders; place each step directly at "
                "processes/<process>/<NN-><step>/CONTEXT.md",
            )
        if not step_complete or nested_dirs:
            complete_tree = False
        step = _load_context(
            step_root / "CONTEXT.md",
            root,
            issues,
            kind="step",
            require_body=True,
        )
        if step is None:
            complete_tree = False
            continue
        _validate_local_workstep(step_root, step, root, issues)
        if step.get("type") != "step" or not isinstance(step.get("id"), str):
            complete_tree = False
            continue
        step_id = step["id"]
        step_slug = _definition_slug(step_root.name)
        if step_slug is not None and step_id != f"step:{step_slug}":
            _add(issues, "structure.level", step_root, root, _definition_id_message("Step", step_id, step_slug))
            complete_tree = False
        if step_id in steps:
            _add(issues, "structure.duplicate_id", step_root, root, f"Duplicate step ID: {step_id}; give each definition a unique ID matching its folder slug")
            complete_tree = False
        else:
            steps[step_id] = (step_root, step)

    definition = Process(root, process, steps)
    if complete_tree:
        _validate_graph(definition, issues)
    if len(issues) > before and not steps:
        return None
    return definition


def _validate_graph(definition: Process, issues: list[Issue]) -> None:
    root = definition.root
    steps = definition.steps
    entry = definition.process.get("entry_ref")
    if not isinstance(entry, str) or entry not in steps:
        _add(issues, "reference.unresolved", root / "CONTEXT.md", root, "Process entry does not resolve; set entry_ref to a declared step ID")
        return

    adjacency: dict[str, set[str]] = {step_id: set() for step_id in steps}
    direct_end: set[str] = set()
    ends: set[str] = set()
    uncertain_routes: set[str] = set()
    for step_id, (path, step) in steps.items():
        routes = step.get("routes")
        if not isinstance(routes, dict) or not routes:
            uncertain_routes.add(step_id)
            continue
        for target in routes.values():
            if not isinstance(target, str):
                uncertain_routes.add(step_id)
                continue
            if target.startswith("end:"):
                direct_end.add(step_id)
                ends.add(target)
            elif target in steps:
                adjacency[step_id].add(target)
            else:
                _add(issues, "reference.unresolved", path / "CONTEXT.md", root, f"Route target does not resolve: {target}; use a declared step ID in this process or an end:<slug>")
                uncertain_routes.add(step_id)

    result_spec = definition.process.get("result")
    achieved = result_spec.get("achieved") if isinstance(result_spec, dict) else None
    if isinstance(achieved, list):
        for ref in sorted({r for r in achieved if isinstance(r, str) and END_REF.match(r)}):
            if ref not in ends:
                _add(issues, "reference.unresolved", root / "CONTEXT.md", root, f"Achieving end does not resolve: {ref}; name an end targeted by this process in result.achieved")

    if not uncertain_routes:
        reachable: set[str] = set()
        queue = deque([entry])
        while queue:
            step_id = queue.popleft()
            if step_id in reachable:
                continue
            reachable.add(step_id)
            queue.extend(adjacency.get(step_id, ()))
        for step_id in sorted(set(steps) - reachable):
            _add(issues, "process.unreachable", steps[step_id][0], root, f"Unreachable step: {step_id}; connect it through declared routes from entry_ref")

    predecessors: dict[str, set[str]] = {step_id: set() for step_id in steps}
    for step_id, targets in adjacency.items():
        for target in targets:
            predecessors[target].add(step_id)
    can_end = direct_end | uncertain_routes
    queue = deque(can_end)
    while queue:
        for step_id in predecessors[queue.popleft()]:
            if step_id not in can_end:
                can_end.add(step_id)
                queue.append(step_id)
    for step_id in sorted(set(steps) - can_end):
        _add(issues, "process.no_end", steps[step_id][0], root, f"No reachable end from: {step_id}; declare a route path to an end:<slug>")


def _evidence_classes(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list):
        return tuple(item for item in value if isinstance(item, str))
    return ()


def _validate_local_workstep(
    path: Path, step: dict[str, Any], root: Path, issues: list[Issue]
) -> None:
    routes = step.get("routes")
    owner = step.get("owner")
    evidence = step.get("evidence")
    outputs = step.get("outputs")
    context_file = path / "CONTEXT.md"

    if isinstance(evidence, dict) and isinstance(outputs, list):
        for key in evidence:
            if key not in outputs:
                _add(
                    issues,
                    "process.gate",
                    context_file,
                    root,
                    f"evidence key {key!r} must refer to a declared outputs path",
                )

    has_authority_evidence = isinstance(evidence, dict) and any(
        "Authority-bound" in _evidence_classes(val) for val in evidence.values()
    )
    if has_authority_evidence and step.get("gate") != "human":
        _add(
            issues,
            "process.gate",
            context_file,
            root,
            "gate: human required by Authority-bound evidence",
        )

    if isinstance(owner, str) and (
        not owner.isprintable() or any(unicodedata.category(c) == "Cf" for c in owner)
    ) and re.fullmatch(SCHEMA_REGISTRY.schemas()["step"]["properties"]["owner"]["pattern"], owner) is not None:
        _add(
            issues,
            "schema.invalid",
            context_file,
            root,
            f"owner must not contain non-printable or Unicode format characters; found {owner!r}",
        )

    if step.get("gate") == "human":
        if isinstance(owner, str) and not re.fullmatch(
            r"human(?::[^:\s\x00-\x1f\x7f\u0085\u00ad\u034f\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]"
            r"[^\s\x00-\x1f\x7f\u0085\u00ad\u034f\u061c\u180e\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]*)?\Z",
            owner,
        ):
            _add(
                issues,
                "process.gate",
                context_file,
                root,
                f"gate: human requires a human owner; found {owner!r}",
            )
        if isinstance(routes, dict) and set(routes) not in ({"approved", "rejected"}, {"decided"}):
            _add(
                issues,
                "process.gate",
                context_file,
                root,
                f"Human gate has route keys {sorted(routes)!r}; use approved and rejected routes, or one decided route",
            )


def _definition_id_message(label: str, identifier: str, slug: str) -> str:
    message = f"{label} ID must match folder slug: found {identifier!r}, expected {label.lower()}:{slug}"
    if re.match(r"[^:]+:[0-9]{2}-", identifier):
        message += "; a two-digit first segment is a display prefix; the ID must omit it"
    return message


def _slug_message(label: str, code: str = "structure.level") -> str:
    if code == "structure.slug":
        return (
            f"{label} folder slug cannot start with a two-digit numeric segment "
            "(two-digit prefixes are reserved for NN- display ordering); rename the slug"
        )
    return (
        f"{label} folder slug must use lowercase ASCII letters and digits, "
        "with single hyphens between words; example: place-order"
    )


def _record_case_causal_graph(
    rel_router: str,
    collection: str,
    case_name: str,
    document: dict[str, Any],
    attempt_deps: dict[tuple[str, str, str, int], set[tuple[str, str, str, int]]] | None,
    read_edges: set[tuple[tuple[str, str, str, int], tuple[str, str, str, int]]] | None,
    case_bounds: dict[str, tuple[tuple[str, str, str, int], tuple[str, str, str, int]]] | None,
    predecessor_links: list[tuple[str, str]] | None,
    case_upstream_deps: dict[str, set[str]] | None = None,
) -> None:
    if attempt_deps is None or read_edges is None or case_bounds is None or predecessor_links is None:
        return
    pred = document.get("predecessor")
    if isinstance(pred, str) and pred:
        predecessor_links.append((rel_router, pred))
        if (
            case_upstream_deps is not None
            and pred != rel_router
            and re.fullmatch(r"cases/[a-z0-9]+(?:-[a-z0-9]+)*/CONTEXT\.md", pred) is not None
        ):
            case_upstream_deps.setdefault(rel_router, set()).add(pred)
    entries = document.get("attempts")
    if not isinstance(entries, list):
        return
    seen_nodes: set[tuple[str, str, str, int]] = set()
    case_nodes: list[tuple[str, str, str, int]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        raw_step = entry.get("step_ref")
        if not isinstance(raw_step, str) or not raw_step.startswith("step:"):
            continue
        step_slug = raw_step.split(":", 1)[1]
        num = entry.get("number")
        if not step_slug or not isinstance(num, int) or isinstance(num, bool) or not (1 <= num <= 999):
            continue
        node = (collection, case_name, step_slug, num)
        if node in seen_nodes:
            continue
        seen_nodes.add(node)
        deps = attempt_deps.setdefault(node, set())
        if case_nodes:
            deps.add(case_nodes[-1])
        case_nodes.append(node)
        reads = entry.get("read")
        if not isinstance(reads, list):
            continue
        for ref in reads:
            if not isinstance(ref, dict) or "store" in ref or ref.get("revision") is not None:
                continue
            ref_path = ref.get("path")
            if not isinstance(ref_path, str):
                continue
            match = OUTPUT_REF_PATH.fullmatch(ref_path)
            if match is None:
                continue
            p_coll, p_name, p_slug, p_num, _ = match.groups()
            if (p_coll, p_name) != (collection, case_name):
                target_node = (p_coll, p_name, p_slug, int(p_num))
                deps.add(target_node)
                read_edges.add((node, target_node))
                if case_upstream_deps is not None:
                    case_upstream_deps.setdefault(rel_router, set()).add(f"{p_coll}/{p_name}/CONTEXT.md")
    if case_nodes:
        case_bounds[rel_router] = (case_nodes[0], case_nodes[-1])


def _validate_case(
    case_root: Path, workspace: Path, issues: list[Issue],
    definitions: dict[str, Process | str], snapshots: ExitStack,
    reachable: "_ReachableProcesses",
    not_judged: list[NotJudged], release: str, workspace_pin: str, successors: dict[str, Path],
    conflicting_successors: dict[str, list[Path]],
    unjudged_successors: dict[str, Path], external_references: list[dict], judged: dict[str, int],
    attempt_deps: dict[tuple[str, str, str, int], set[tuple[str, str, str, int]]] | None = None,
    *,
    read_edges: set[tuple[tuple[str, str, str, int], tuple[str, str, str, int]]] | None = None,
    case_bounds: dict[str, tuple[tuple[str, str, str, int], tuple[str, str, str, int]]] | None = None,
    predecessor_links: list[tuple[str, str]] | None = None,
    case_upstream_deps: dict[str, set[str]] | None = None,
    judged_cases: set[tuple[str, str]] | None = None,
) -> None:
    context_path = case_root / "CONTEXT.md"
    rel_router = context_path.relative_to(workspace).as_posix()
    document = _load_context(context_path, workspace, issues)
    if document is None:
        return
    _record_case_causal_graph(
        rel_router, case_root.parent.name, case_root.name, document,
        attempt_deps, read_edges, case_bounds, predecessor_links, case_upstream_deps,
    )
    if "protocol" not in document:
        predecessor = document.get("predecessor")
        if isinstance(predecessor, str):
            if predecessor in successors:
                group = conflicting_successors.setdefault(predecessor, [successors[predecessor]])
                group.append(case_root)
            else:
                successors[predecessor] = case_root
        _add(
            issues,
            "schema.invalid",
            context_path,
            workspace,
            "Case protocol pin missing; inspect Git history to recover its recorded release "
            "or validate historical work with its original pinned reader instead of stamping the current pin",
        )
        return
    recorded = document.get("protocol")
    recorded_line = protocol_line(recorded)
    release_line = protocol_line(release)
    workspace_line = protocol_line(workspace_pin)
    assert release_line is not None and workspace_line is not None

    if recorded_line is not None and recorded_line != release_line:
        not_judged.append(NotJudged(rel_router, recorded, release))
        pred = document.get("predecessor")
        if isinstance(pred, str):
            unjudged_successors.setdefault(pred, case_root)
        if tuple(map(int, recorded_line)) > tuple(map(int, workspace_line)):
            _add(issues, "binding.revision", context_path, workspace,
                 f"Case release {recorded} is newer than workspace pin {workspace_pin}; judge it in a workspace pinned to at least that release")
        else:
            _add(
                issues,
                "binding.protocol_mismatch",
                context_path,
                workspace,
                f"Case {rel_router} is pinned to {recorded}, which is not supported by validator release {release}; "
                f"validate and resolve it with its {recorded} reader",
            )
        return

    if recorded_line is not None:
        judged["case"] += 1
        if judged_cases is not None:
            judged_cases.add((case_root.parent.name, case_root.name))
    entries = document.get("attempts")
    if isinstance(entries, list):
        external_references.extend(
            {"case": rel_router,
             "pointer": f"/attempts/{i}/{field}/{j}", "store": reference["store"]}
            for i, entry in enumerate(entries) if isinstance(entry, dict)
            for field in ("read", "written") if isinstance(entry.get(field), list)
            for j, reference in enumerate(entry[field]) if isinstance(reference, dict) and "store" in reference
        )

    predecessor = document.get("predecessor")
    if isinstance(predecessor, str):
        if predecessor in successors:
            group = conflicting_successors.setdefault(predecessor, [successors[predecessor]])
            group.append(case_root)
        else:
            successors[predecessor] = case_root

    _reject_symlinks(case_root, workspace, issues)
    if document.get("type") != "case":
        _add(issues, "routing.type", context_path, workspace, "Router type must be case")
    try:
        errors = SCHEMA_REGISTRY.errors("case", document)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        _add(issues, "format.invalid", context_path, workspace, str(error) + "; correct the reported text or YAML syntax")
    else:
        for message in _schema_diagnostics(errors):
            _add(issues, "schema.invalid", context_path, workspace, message)
    if recorded_line is None:
        return
    case_id = document.get("id")
    if isinstance(case_id, str) and case_id != f"case:{case_root.name}":
        _add(issues, "structure.level", context_path, workspace, f"Case ID must match folder slug: found {case_id!r}, expected case:{case_root.name}")
    definition = _resolve_process(
        workspace, document.get("process_revision"), case_root, issues, definitions, snapshots, reachable
    )
    if definition is None:
        return
    if not isinstance(entries, list) or not entries:
        _add(issues, "execution.attempt", context_path, workspace, "Attempts list must be non-empty")
        return
    entry_refs = {definition.process.get("entry_ref")}
    if "predecessor" in document:
        entry_refs.add(
            _predecessor_position(document["predecessor"], case_root, workspace, definition, issues, reachable, release)
        )
    first_step = entries[0].get("step_ref") if isinstance(entries[0], dict) else None
    if not isinstance(first_step, str) or first_step not in entry_refs:
        _add(issues, "execution.attempt", context_path, workspace, "Attempts start outside permitted positions; start at process entry_ref or the continuing predecessor position")

    seen_attempts: set[tuple[str, int]] = set()
    sequence: dict[str, int] = {}
    expected_attempts: set[tuple[str, int]] = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            _add(issues, "execution.attempt", context_path, workspace, f"/attempts/{index}: attempt must be an object")
            continue
        step_id = entry.get("step_ref")
        attempt_number = entry.get("number")
        prefix = f"/attempts/{index} ({step_id}, number {attempt_number}): "
        if not isinstance(step_id, str) or step_id not in definition.steps:
            _add(issues, "execution.unknown_step", context_path, workspace, prefix + f"Unknown step: {step_id}; use an ID from the bound process")
            continue
        if not isinstance(attempt_number, int) or isinstance(attempt_number, bool) or attempt_number < 1:
            _add(issues, "execution.attempt", context_path, workspace, prefix + "Attempt number must be a positive integer")
            continue
        key = (step_id, attempt_number)
        is_duplicate = key in seen_attempts
        if is_duplicate:
            _add(issues, "execution.attempt_duplicate", context_path, workspace, prefix + f"Duplicate attempt: {key}; record each step_ref and number pair once, preserving earlier bound work")
        elif attempt_number > 999:
            _add(issues, "execution.attempt_limit", context_path, workspace, prefix + "Attempt limit is 999")
            continue
        elif attempt_number != sequence.get(step_id, 0) + 1:
            _add(issues, "execution.attempt_sequence", context_path, workspace, prefix + "Numbers must start at 1 and rise by 1 per step")
        sequence[step_id] = attempt_number
        seen_attempts.add(key)
        step_slug = step_id.removeprefix("step:")
        attempt_root = case_root / step_slug / f"{attempt_number:03d}"
        entry_status = entry.get("status")
        if (attempt_root.is_symlink() or (attempt_root.exists() and not attempt_root.is_dir())
                or (not attempt_root.exists() and (not isinstance(entry_status, str) or entry_status not in {"active", "waiting"}))):
            _add(issues, "execution.attempt", attempt_root, workspace, prefix + "Attempt directory is missing or unsafe; restore the regular directory and its required output files")
            continue
        if attempt_root.exists():
            expected_attempts.add((step_slug, attempt_number))

        step = definition.steps[step_id][1]
        status = entry.get("status")
        is_last = index == len(entries) - 1
        if status in ("active", "waiting"):
            if not is_last:
                _add(issues, "execution.attempt", context_path, workspace, prefix + f"{status} entry must be the last entry")
            forbidden = ("selected_route", "written", "resume") if status == "active" else ("selected_route", "written")
            for field in forbidden:
                if field in entry and not (field == "written" and entry[field] == []):
                    _add(issues, "execution.attempt", context_path, workspace, prefix + f"{status} entry must not carry {field}")
            if "approval" in entry:
                reason = (
                    "; it is recorded when the gate entry completes with the human's route; "
                    "leave a human-written approval unchanged and preserve decision evidence"
                    if step.get("gate") == "human" else f"; {step_id} declares no gate"
                )
                _add(issues, "execution.attempt", context_path, workspace, prefix + f"{status} entry must not carry approval" + reason)
            if status == "waiting" and not isinstance(entry.get("resume"), dict):
                _add(issues, "execution.attempt", context_path, workspace, prefix + "waiting entry needs resume with trigger and continuation_ref")
        elif status == "aborted":
            if not is_last or any(field in entry for field in ("selected_route", "resume")):
                _add(issues, "execution.attempt", context_path, workspace,
                     prefix + "aborted must be last and carry no selected_route or resume")
            problem = _approval_problem(entry.get("approval"))
            if problem:
                _add(issues, "trust.invalid", context_path, workspace, prefix + problem)
            if not entry.get("written"):
                _add(issues, "execution.attempt", context_path, workspace,
                     prefix + "aborted needs written with the recorded owner's decision")
        elif status == "completed":
            _validate_completed_entry(
                entry,
                step,
                entries,
                index,
                case_root,
                workspace,
                issues,
                prefix,
            )
        else:
            _add(issues, "execution.attempt", context_path, workspace, prefix + f"Unknown attempt status: {status}; use active, waiting, completed or aborted")

        resume = entry.get("resume")
        if status == "waiting" and isinstance(resume, dict) and isinstance(resume.get("continuation_ref"), str):
            relative = resume["continuation_ref"]
            path = workspace / relative
            if (Path(relative).is_absolute() or "\\" in relative
                    or any(part in {"", ".", ".."} for part in relative.split("/"))
                    or ":" in relative.split("/")[0]):
                _add(issues, "binding.reference_missing", context_path, workspace,
                     prefix + f"continuation_ref {relative!r} has invalid spelling; use a workspace-relative file path without traversal")
            elif _has_symlink_component(path, workspace):
                _add(issues, "structure.symlink", path, workspace, prefix + "continuation_ref contains a symlink; reference a regular workspace file without symlink components")
            elif not path.is_file():
                _add(issues, "binding.reference_missing", path, workspace,
                     prefix + "continuation_ref has no regular working-tree file; supply the recorded continuation evidence at that path")
        for label, value in (("status_since", entry.get("status_since")),
                             ("resume.due", resume.get("due") if isinstance(resume, dict) else None)):
            if isinstance(value, str):
                try:
                    datetime.fromisoformat(value.replace("Z", "+00:00"))
                except ValueError:
                    _add(issues, "execution.attempt", context_path, workspace,
                         prefix + f"{label} must be a real calendar timestamp with offset; found {value!r}")

        if step.get("inputs") and isinstance(entry.get("read"), list):
            for error in Draft202012Validator({"minItems": 1}).iter_errors(entry["read"]):
                _add(issues, "schema.invalid", context_path, workspace,
                     prefix + f"read: {error.message} (minItems: 1 for declared inputs); cover slots {step['inputs']!r} with read references naming input and their path, revision and sha256")
        if isinstance(step.get("inputs"), list) and isinstance(entry.get("read"), list) and entry["read"]:
            covered = set()
            for reference in entry["read"]:
                if not isinstance(reference, dict):
                    continue
                slot = reference.get("input", reference.get("path"))
                if "input" in reference and slot not in step["inputs"]:
                    _add(issues, "binding.reference_missing", context_path, workspace,
                         prefix + f"Unknown inputs slot: {slot}; use one of {step['inputs']!r}")
                for declared in step["inputs"]:
                    if isinstance(slot, str) and (slot == declared or ("input" not in reference and slot.startswith(declared.rstrip("/") + "/"))):
                        covered.add(declared)
            for missing in sorted(set(step["inputs"]) - covered):
                _add(issues, "binding.reference_missing", context_path, workspace,
                     prefix + f"read does not cover inputs slot: {missing}; add one read reference with input {missing!r} and its path, revision and sha256")

        current_node = (case_root.parent.name, case_root.name, step_slug, attempt_number)
        if attempt_deps is not None and not is_duplicate:
            deps = attempt_deps.setdefault(current_node, set())
            if index > 0 and isinstance(entries[index - 1], dict):
                prev_step = entries[index - 1].get("step_ref")
                prev_num = entries[index - 1].get("number")
                if isinstance(prev_step, str) and isinstance(prev_num, int) and not isinstance(prev_num, bool):
                    prev_node = (case_root.parent.name, case_root.name, prev_step.removeprefix("step:"), prev_num)
                    if prev_node != current_node:
                        deps.add(prev_node)
        for reference in entry.get("read", []) if isinstance(entry.get("read"), list) else []:
            _validate_reference(
                reference, workspace, case_root, issues, prefix, reachable, entries[:index],
                attempt_deps=attempt_deps, consumer_node=current_node, release=release,
            )
        if status in ("completed", "aborted"):
            written = entry.get("written")
            for reference in written if isinstance(written, list) else []:
                _validate_reference(
                    reference, workspace, case_root, issues, prefix, reachable,
                    output_root=attempt_root / "output", release=release,
                )
            try:
                declared = step.get("outputs")
                if status == "completed" and isinstance(declared, list) and all(isinstance(name, str) for name in declared):
                    file_references(attempt_root, declared)
                if isinstance(written, list):
                    actual = {item["path"] for item in file_references(workspace, [(attempt_root / "output").relative_to(workspace).as_posix()])}
                    recorded_paths = {item.get("path") for item in written if isinstance(item, dict) and isinstance(item.get("path"), str)}
                    if actual != recorded_paths:
                        _add(issues, "binding.reference_missing", attempt_root, workspace, prefix + "written must list every output file exactly once")
                    elif len(written) != len(recorded_paths):
                        _add(issues, "execution.attempt", attempt_root, workspace, prefix + "Duplicate output reference; list each output file exactly once in written")
            except HashSurfaceError as error:
                _add(issues, error.code, error.path, workspace, prefix + error.message + "; restore the declared regular output files, preserving completed history")

    actual_attempts = _attempt_directories(case_root, workspace, issues)
    for slug, number in sorted(actual_attempts ^ expected_attempts):
        _add(
            issues,
            "execution.attempt",
            case_root / slug / f"{number:03d}",
            workspace,
            "Attempt directory and attempts differ; retain only attempts recorded in attempts",
        )


def _validate_completed_entry(
    entry: dict[str, Any],
    step: dict[str, Any],
    entries: list[Any],
    index: int,
    case_root: Path,
    workspace: Path,
    issues: list[Issue],
    prefix: str,
) -> None:
    context_path = case_root / "CONTEXT.md"
    if "resume" in entry:
        _add(issues, "execution.attempt", context_path, workspace, prefix + "completed entry must not carry resume")
    route = entry.get("selected_route")
    routes = step.get("routes")
    target = None
    if not isinstance(routes, dict):
        _add(issues, "execution.attempt", context_path, workspace, prefix + f"{step.get('id')} declares no routes")
    elif not isinstance(route, str) or route not in routes:
        message = f"selected_route {route!r} is not a "
        if step.get("gate") == "human":
            message += "gate route" + GATE_RULE + GATE_FIX
        else:
            message += f"routes key of {step.get('id')}; record the key that the actual check result selects, one of {sorted(routes)}"
        _add(issues, "execution.attempt", context_path, workspace, prefix + message)
    else:
        progress = derive_progress([entry], {**{t: {} for t in routes.values() if t.startswith("step:")}, step["id"]: step}, {})
        target = progress["end"] or progress["step"]
    if not isinstance(entry.get("written"), list):
        _add(issues, "execution.attempt", context_path, workspace, prefix + "written missing or invalid; record every output file")
    is_last = index == len(entries) - 1
    if isinstance(target, str) and target.startswith("step:"):
        next_ref = entries[index + 1].get("step_ref") if not is_last and isinstance(entries[index + 1], dict) else None
        if not is_last and next_ref != target:
            _add(issues, "execution.attempt", context_path, workspace, prefix + f"route {route!r} leads to {target}, but the next entry is {next_ref or 'missing'}")
    elif isinstance(target, str) and target.startswith("end:") and not is_last:
        _add(issues, "execution.attempt", context_path, workspace, prefix + f"route {route!r} ends the case at {target}, but attempts continue")

    approval = entry.get("approval")
    if step.get("gate") == "human":
        problem = _approval_problem(approval)
        if problem is not None:
            _add(issues, "trust.invalid", context_path, workspace, prefix + problem)
    elif approval is not None:
        _add(issues, "trust.invalid", context_path, workspace, prefix + f"approval is allowed only on a gate: human step; {step.get('id')} declares no gate")


def _approval_problem(value: Any) -> str | None:
    if value is None:
        return "approval missing" + GATE_RULE + "; keep the dependent transition unresolved until they decide" + GATE_FIX
    if not isinstance(value, dict) or set(value) != {"by", "at"}:
        return f"approval must contain exactly by and at; found {value!r}" + GATE_FIX
    actor, timestamp = value.get("by"), value.get("at")
    human_pattern = SCHEMA_REGISTRY.schemas()["case"]["$defs"]["approval"]["properties"]["by"]["pattern"]
    if (
        not isinstance(actor, str)
        or not actor.isprintable()
        or any(unicodedata.category(c) == "Cf" for c in actor)
        or re.fullmatch(human_pattern, actor) is None
    ):
        return f"approval.by must be human:<id>; found {actor!r}" + GATE_FIX
    if not isinstance(timestamp, str):
        return None
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return f"approval.at must be a valid timestamp with offset; found {timestamp!r}" + GATE_FIX
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return f"approval.at must include a timezone offset; found {timestamp!r}" + GATE_FIX
    return None


def _resolve_process(
    workspace: Path,
    revision: Any,
    case_root: Path,
    issues: list[Issue],
    definitions: dict[str, Process | str],
    snapshots: ExitStack,
    reachable: "_ReachableProcesses",
) -> Process | None:
    if not isinstance(revision, str) or re.fullmatch(r"git-tree:(?:[0-9a-f]{40}|[0-9a-f]{64})", revision) is None:
        _add(issues, "binding.revision", case_root / "CONTEXT.md", workspace, "Process revision is invalid; set process_revision to git-tree:<full tree OID>")
        return None

    def reject(message: str) -> None:
        definitions[revision] = message
        _add(issues, "binding.revision", case_root / "CONTEXT.md", workspace, message)

    cached = definitions.get(revision)
    if isinstance(cached, Process):
        return cached
    if isinstance(cached, str):
        reject(cached)
        return None
    oid = revision.removeprefix("git-tree:")
    repository = _git(workspace, "rev-parse", "--show-toplevel")
    if repository is None or Path(repository).resolve() != workspace.resolve():
        reject("Workspace root must be the Git repository root")
        return None
    if _git(workspace, "cat-file", "-t", oid) != "tree":
        reject("Process tree is missing or unreachable; restore its history under processes/ in a reachable commit")
        return None
    target = Path(snapshots.enter_context(TemporaryDirectory(prefix="impacts-process-")))
    if not _materialize_tree(workspace, oid, target):
        reject("Process tree is unreadable or contains an unsafe entry")
        return None
    nested: list[Issue] = []
    definition = _validate_process(target, nested, check_slug=False)
    if definition is None or nested:
        details = "; ".join(
            f"{issue.path}: {issue.code}: {issue.message}" for issue in _ordered(nested)
        )
        message = (
            f"Process {revision} does not satisfy the Core contract; "
            "preserve existing historical bindings and use a corrected process tree for a new case"
        )
        reject(f"{message}: {details}" if details else message)
        return None
    slug = definition.process["id"].removeprefix("process:")
    if not reachable.contains(oid, slug):
        reject("Process tree is missing or unreachable at its declared slug")
        return None
    definitions[revision] = definition
    return definition


class _GitBatch:
    """One bounded-lifetime Git process; read exactly one raw object at a time."""

    def __init__(self, root: Path):
        self.process = subprocess.Popen(
            ["git", "--no-replace-objects", "-C", str(root), "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        self.failed = False

    def read(self, oid: str) -> tuple[str, bytes] | None:
        if self.failed or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid):
            self.failed = True
            return None
        try:
            assert self.process.stdin is not None and self.process.stdout is not None
            self.process.stdin.write(oid.encode("ascii") + b"\n")
            self.process.stdin.flush()
            header = self.process.stdout.readline()
            if header == oid.encode("ascii") + b" missing\n":
                return None
            match = re.fullmatch(rb"([0-9a-f]{40}|[0-9a-f]{64}) (\w+) ([0-9]+)\n", header)
            if match is None or match[1].decode("ascii") != oid:
                self.failed = True
                return None
            size = int(match[3])
            content = self.process.stdout.read(size)
            if len(content) != size or self.process.stdout.read(1) != b"\n":
                self.failed = True
                return None
            return match[2].decode("ascii"), content
        except (OSError, UnicodeError, ValueError):
            self.failed = True
            return None

    def close(self) -> bool:
        try:
            if self.failed:
                self.process.kill()
                self.process.wait()
                return False
            assert self.process.stdin is not None
            self.process.stdin.close()
            return self.process.wait() == 0 and not self.failed
        except OSError:
            self.process.kill()
            self.process.wait()
            return False
        finally:
            for pipe in (self.process.stdin, self.process.stdout):
                try:
                    if pipe is not None:
                        pipe.close()
                except OSError:
                    pass


def _batch_collect(
    root: Path, oids: set[str], kind: str,
    extract: Callable[[str, bytes], Iterable[Any] | None],
    *, skip_unreadable: bool = False,
) -> set[Any] | None:
    if not oids:
        return set()
    try:
        batch = _GitBatch(root)
    except OSError:
        return None
    result: set[Any] = set()
    count = 0
    for oid in sorted(oids):
        item = batch.read(oid)
        if item is None and skip_unreadable and not batch.failed:
            count += 1
            continue
        if item is not None and item[0] != kind and skip_unreadable:
            count += 1
            continue
        if item is None or item[0] != kind:
            batch.failed = True
            break
        values = extract(oid, item[1])
        if values is None and skip_unreadable:
            count += 1
            continue
        if values is None:
            batch.failed = True
            break
        result.update(values)
        count += 1
    return result if batch.close() and count == len(oids) else None


def _tree_entries(raw: bytes, oid_length: int) -> list[tuple[bytes, bytes, str]] | None:
    entries = []
    position = 0
    while position < len(raw):
        end = raw.find(b"\0", position)
        if end < 0 or end + 1 + oid_length > len(raw):
            return None
        mode_name = raw[position:end].split(b" ", 1)
        if len(mode_name) != 2:
            return None
        object_id = raw[end + 1:end + 1 + oid_length].hex()
        entries.append((mode_name[0], mode_name[1], object_id))
        position = end + 1 + oid_length
    return entries


class _ReachableProcesses:
    """Per-validation map from reachable commits to processes/<slug> trees, and the one
    Git reader for committed reference bytes and bound v0.14 predecessor route lookup."""

    def __init__(self, workspace: Path):
        self.workspace = workspace
        self.index: set[tuple[str, str]] | None = None
        self.process_trees: set[str] = set()
        self.commits: dict[str, str] = {}
        self.batch: _GitBatch | None = None
        self.trees: dict[str, dict[bytes, tuple[bytes, str]]] = {}
        self.digests: dict[str, str | None] = {}
        self.step_routes: dict[str, dict[str, list[Any]]] = {}

    def contains(self, oid: str, slug: str) -> bool:
        if self.index is None:
            self.index = self._build()
        return (oid, slug) in self.index

    def process_tree_reachable(self, oid: str) -> bool:
        if self.index is None:
            self.index = self._build()
        return oid in self.process_trees

    def close(self) -> None:
        if self.batch is not None:
            self.batch.close()

    def _read(self, oid: str) -> tuple[str, bytes] | None:
        if self.batch is None or self.batch.failed:
            self.close()
            try:
                self.batch = _GitBatch(self.workspace)
            except OSError:
                self.batch = None
                return None
        return self.batch.read(oid)

    def _tree(self, oid: str) -> dict[bytes, tuple[bytes, str]]:
        if oid not in self.trees:
            item = self._read(oid)
            entries = _tree_entries(item[1], len(oid) // 2) if item and item[0] == "tree" else None
            self.trees[oid] = {name: (mode, entry) for mode, name, entry in entries or []}
        return self.trees[oid]

    def blob_digest(self, commit: str, relative: str) -> str:
        if self.index is None:
            self.index = self._build()
        tree = self.commits.get(commit)
        if tree is None:
            item = self._read(commit)
            raise ValueError("Reference commit is unreachable" if item and item[0] == "commit"
                             else "Reference commit is missing")
        *folders, name = relative.encode("utf-8").split(b"/")
        for folder in folders:
            mode, tree = self._tree(tree).get(folder, (b"", ""))
            if mode not in {b"40000", b"040000"}:
                raise ValueError("Reference blob is missing or unsafe")
        mode, blob = self._tree(tree).get(name, (b"", ""))
        if mode not in {b"100644", b"100755"}:
            raise ValueError("Reference blob is missing or unsafe")
        if blob not in self.digests:
            item = self._read(blob)
            self.digests[blob] = "sha256:" + hashlib.sha256(item[1]).hexdigest() if item and item[0] == "blob" else None
        if self.digests[blob] is None:
            raise ValueError("Reference blob is missing")
        return self.digests[blob]

    def routes(self, tree: str, step_id: str) -> list[Any]:
        """The `routes` table of each active `step:<slug>` matching `step_id` in `tree`."""
        if tree not in self.step_routes:
            found: dict[str, list[Any]] = {}

            def walk(oid: str, top: bool) -> None:
                for name, (mode, entry) in self._tree(oid).items():
                    if mode in {b"40000", b"040000"}:
                        walk(entry, False)
                    elif mode in {b"100644", b"100755"} and name == b"CONTEXT.md" and not top:
                        item = self._read(entry)
                        try:
                            step, _ = parse_frontmatter(item[1].decode("utf-8-sig")) if item and item[0] == "blob" else ({}, "")
                        except ValueError:
                            continue
                        if isinstance(step, dict) and step.get("type") == "step" and isinstance(step.get("id"), str):
                            sid = step["id"]
                            if sid.startswith("step:"):
                                found.setdefault(sid, []).append(step.get("routes"))

            walk(tree, True)
            self.step_routes[tree] = found
        return self.step_routes[tree].get(step_id, [])

    def _build(self) -> set[tuple[str, str]]:
        head = _git(self.workspace, "rev-parse", "--verify", "HEAD^{commit}")
        head_root = (head,) if head is not None else ()
        roots_text = _git(
            self.workspace, "rev-list", "--branches", "--tags", "--remotes",
            *head_root, "--format=%H %T", "--no-commit-header", "--",
        )
        if roots_text is None:
            return set()
        pairs = [line.split() for line in roots_text.splitlines()]
        if any(len(pair) != 2 or any(re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", oid) is None for oid in pair) for pair in pairs):
            return set()
        self.commits = dict(pairs)
        roots = {tree for _, tree in pairs}

        def collection_trees(root_oid: str, content: bytes) -> list[str] | None:
            entries = _tree_entries(content, len(root_oid) // 2)
            if entries is None:
                return None
            return [
                entry_oid
                for mode, name, entry_oid in entries
                if mode in {b"40000", b"040000"} and name == b"processes"
            ]

        active_oids = _batch_collect(
            self.workspace, roots, "tree", collection_trees, skip_unreadable=True,
        )
        if active_oids is None:
            return set()

        def process_entries(app_oid: str, content: bytes) -> list[tuple[str, str]] | None:
            entries = _tree_entries(content, len(app_oid) // 2)
            if entries is None:
                return None
            found = []
            for mode, name, tree_oid in entries:
                if mode in {b"40000", b"040000"}:
                    try:
                        slug = name.decode("ascii")
                    except UnicodeError:
                        continue
                    if (stable_slug := _definition_slug(slug)) is not None:
                        found.append((tree_oid, stable_slug))
            return found

        active_pairs = _batch_collect(
            self.workspace, active_oids, "tree", process_entries, skip_unreadable=True,
        ) or set()
        self.process_trees = {oid for oid, _ in active_pairs}
        return active_pairs


def _materialize_tree(workspace: Path, oid: str, target: Path) -> bool:
    """Read exact Git objects, without archive attributes or replacement refs."""
    listing = _git(workspace, "ls-tree", "-rtz", oid)
    if listing is None:
        return False
    reserved_names = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
        prefix + digit for prefix in ("COM", "LPT") for digit in "123456789¹²³"
    }
    try:
        entries = {}
        for entry in filter(None, listing.split("\0")):
            metadata, separator, name = entry.partition("\t")
            mode, kind, object_id = metadata.split()
            relative = Path(name)
            if not separator or relative.is_absolute() or any(part in {"", ".", ".."} for part in name.split("/")):
                return False
            if any(
                part.endswith((".", " "))
                or any(ord(char) < 32 or char in '\\:*?"<>|' for char in part)
                or part.partition(".")[0].rstrip(" ").upper() in reserved_names
                for part in name.split("/")
            ):
                return False
            if name in entries or (mode, kind) not in {
                ("040000", "tree"), ("100644", "blob"), ("100755", "blob"),
            }:
                return False
            entries[name] = (mode, kind, object_id)
        for name in entries:
            for parent in Path(name).parents:
                if parent != Path(".") and entries.get(parent.as_posix(), (None, None))[1] != "tree":
                    return False
        batch = _GitBatch(workspace) if any(kind == "blob" for _, kind, _ in entries.values()) else None
        valid = True
        try:
            for name, (_mode, kind, object_id) in entries.items():
                destination = target / name
                if kind == "tree":
                    destination.mkdir()
                else:
                    assert batch is not None
                    item = batch.read(object_id)
                    if item is None or item[0] != "blob":
                        batch.failed = True
                        valid = False
                        break
                    with destination.open("xb") as output:
                        output.write(item[1])
        finally:
            if batch is not None and not batch.close():
                valid = False
        if not valid:
            return False
    except (OSError, ValueError):
        return False
    return True


def _git(root: Path, *args: str, binary: bool = False) -> str | bytes | None:
    try:
        result = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(root), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=not binary,
            check=False,
        )
    except (OSError, UnicodeError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout if binary else result.stdout.strip()


def _predecessor_position(
    value,
    case_root: Path,
    workspace: Path,
    definition: Process,
    issues: list[Issue],
    reachable: _ReachableProcesses,
    release: str,
):
    """Read continuing position from an active same-line case predecessor via its bound tree."""
    path = workspace / value if isinstance(value, str) else workspace
    if (
        not isinstance(value, str)
        or re.fullmatch(r"cases/[a-z0-9]+(?:-[a-z0-9]+)*/CONTEXT\.md", value) is None
        or path == case_root / "CONTEXT.md"
        or not path.is_file()
        or _has_symlink_component(path, workspace)
    ):
        _add(
            issues,
            "execution.attempt",
            case_root / "CONTEXT.md",
            workspace,
            "Invalid predecessor path; reference another existing cases/<slug>/CONTEXT.md without symlinks",
        )
        return None
    try:
        predecessor, _ = load_frontmatter_and_body(path, workspace)
        pred_line = protocol_line(predecessor.get("protocol"))
        if pred_line is None:
            raise ValueError("Predecessor has no valid protocol pin")
        if pred_line != protocol_line(release):
            raise ValueError(
                f"Predecessor {value} is pinned to {predecessor.get('protocol')}, outside active protocol line {release}"
            )
        if predecessor.get("type") != "case":
            raise ValueError("Predecessor must be a case")
        entries = predecessor["attempts"]
        last = entries[-1]
        raw_step_id = last["step_ref"]
        if not isinstance(raw_step_id, str) or raw_step_id not in definition.steps:
            raise ValueError("Predecessor position is outside the bound process")
        status = last.get("status")
        if status == "completed":
            revision = predecessor.get("process_revision", "")
            if not isinstance(revision, str) or re.fullmatch(r"git-tree:(?:[0-9a-f]{40}|[0-9a-f]{64})", revision) is None:
                raise ValueError("Predecessor has no readable definition revision")
            tree_oid = revision.removeprefix("git-tree:")
            if not reachable.process_tree_reachable(tree_oid):
                raise ValueError("Predecessor has no readable definition revision")
            chosen_route = last.get("selected_route")
            routes = [
                table.get(chosen_route) if isinstance(table, dict) else None
                for table in reachable.routes(tree_oid, raw_step_id)
            ]
            if len(routes) != 1:
                raise ValueError("Predecessor route does not resolve uniquely")
            next_ref = derive_progress(
                [last],
                {
                    **{ref: {} for ref in definition.steps},
                    raw_step_id: {"routes": {chosen_route: routes[0]}},
                },
                {},
            )["step"]
        elif status == "aborted":
            raise ValueError("Predecessor has no continuing step")
        elif status in {"active", "waiting"}:
            next_ref = raw_step_id
        else:
            raise ValueError("Predecessor status is invalid")
        if next_ref not in definition.steps:
            raise ValueError("Predecessor has no continuing step")
        return next_ref
    except (OSError, ValueError, KeyError, IndexError, TypeError, YAMLError) as error:
        _add(issues, "execution.attempt", case_root / "CONTEXT.md", workspace,
             f"Cannot resolve predecessor: {error}; reference an existing predecessor with a continuing position in the bound process")
        return None


def _check_predecessor_cycles(
    successors: dict[str, Path],
    legacy_successors: dict[str, Path],
    root: Path,
    issues: list[Issue],
) -> None:
    """Reject mutual or multi-node predecessor cycles so active cases cannot erase each other."""
    pred_of: dict[str, str] = {}
    judged_path: dict[str, Path] = {}
    for predecessor, successor in legacy_successors.items():
        pred_of[(successor / "CONTEXT.md").relative_to(root).as_posix()] = predecessor
    for predecessor, successor in successors.items():
        succ_router = (successor / "CONTEXT.md").relative_to(root).as_posix()
        pred_of[succ_router] = predecessor
        judged_path[succ_router] = successor
    reported: set[str] = set()
    for start in sorted(judged_path):
        if start in reported:
            continue
        seen_idx: dict[str, int] = {}
        chain: list[str] = []
        node: str | None = start
        while node is not None and node in pred_of:
            if node in seen_idx:
                cycle = chain[seen_idx[node]:] + [node]
                label = " -> ".join(cycle)
                for member in cycle[:-1]:
                    if member in judged_path and member not in reported:
                        reported.add(member)
                        _add(issues, "execution.attempt", judged_path[member] / "CONTEXT.md", root,
                             f"Cyclic predecessor chain detected: {label}; break the cycle so each continuing case has an acyclic predecessor chain")
                break
            seen_idx[node] = len(chain)
            chain.append(node)
            node = pred_of.get(node)


def _check_attempt_dependency_cycles(
    attempt_deps: dict[tuple[str, str, str, int], set[tuple[str, str, str, int]]],
    read_edges: set[tuple[tuple[str, str, str, int], tuple[str, str, str, int]]],
    judged_cases: set[tuple[str, str]],
    root: Path,
    issues: list[Issue],
) -> None:
    """Reject cross-case causal cycles that depend on at least one cross-case attempt output read."""
    if not read_edges:
        return
    Node = tuple[str, str, str, int]
    all_nodes = sorted(set(attempt_deps) | {target for deps in attempt_deps.values() for target in deps})
    index_of: dict[Node, int] = {}
    lowlink: dict[Node, int] = {}
    on_stack: set[Node] = set()
    tarjan_stack: list[Node] = []
    sccs: list[set[Node]] = []
    next_index = 0

    for start in all_nodes:
        if start in index_of:
            continue
        frames: list[tuple[Node, list[Node]]] = [(start, sorted(attempt_deps.get(start, ())))]
        index_of[start] = lowlink[start] = next_index
        next_index += 1
        tarjan_stack.append(start)
        on_stack.add(start)
        while frames:
            v, neighbors = frames[-1]
            if neighbors:
                w = neighbors.pop(0)
                if w not in index_of:
                    index_of[w] = lowlink[w] = next_index
                    next_index += 1
                    tarjan_stack.append(w)
                    on_stack.add(w)
                    frames.append((w, sorted(attempt_deps.get(w, ()))))
                elif w in on_stack:
                    lowlink[v] = min(lowlink[v], index_of[w])
            else:
                frames.pop()
                if frames:
                    lowlink[frames[-1][0]] = min(lowlink[frames[-1][0]], lowlink[v])
                if lowlink[v] == index_of[v]:
                    comp: set[Node] = set()
                    while True:
                        w = tarjan_stack.pop()
                        on_stack.discard(w)
                        comp.add(w)
                        if w == v:
                            break
                    if len(comp) > 1:
                        sccs.append(comp)

    reported_cases: set[tuple[str, str]] = set()

    def _fmt(node: Node) -> str:
        return f"{node[1]}/{node[2]}/{node[3]:03d}"

    for comp in sccs:
        comp_reads = sorted((u, v) for (u, v) in read_edges if u in comp and v in comp)
        if not comp_reads:
            continue
        for u, v in comp_reads:
            prev_of: dict[Node, Node | None] = {v: None}
            queue: deque[Node] = deque([v])
            while queue and u not in prev_of:
                cur = queue.popleft()
                for nxt in sorted(attempt_deps.get(cur, ())):
                    if nxt in comp and nxt not in prev_of:
                        prev_of[nxt] = cur
                        queue.append(nxt)
            if u not in prev_of:
                continue
            tail: list[Node] = []
            step_node: Node | None = u
            while step_node is not None:
                tail.append(step_node)
                step_node = prev_of[step_node]
            cycle = [u] + list(reversed(tail))
            if len({(coll, c_name) for coll, c_name, _, _ in cycle[:-1]}) < 2:
                continue
            label = " -> ".join(_fmt(item) for item in cycle)
            for coll, c_name, _, _ in cycle[:-1]:
                if (coll, c_name) in judged_cases and (coll, c_name) not in reported_cases:
                    reported_cases.add((coll, c_name))
                    _add(issues, "binding.reference_missing", root / coll / c_name / "CONTEXT.md", root,
                         f"Cyclic cross-case evidence dependency detected: {label}; a completed attempt cannot depend on evidence produced in a cycle")


def _validate_reference(
    reference,
    workspace,
    case_root,
    issues,
    prefix,
    reachable,
    prior=(),
    output_root=None,
    attempt_deps: dict[tuple[str, str, str, int], set[tuple[str, str, str, int]]] | None = None,
    consumer_node: tuple[str, str, str, int] | None = None,
    release: str | None = None,
):
    if not isinstance(reference, dict):
        return
    context_path = case_root / "CONTEXT.md"
    if "store" in reference:
        key = reference.get("key")
        if isinstance(key, str) and not Path(key).is_absolute():
            try:
                target = (workspace / key).resolve()
                local_file = target.is_relative_to(workspace.resolve()) and target.is_file()
            except (OSError, ValueError, RuntimeError):
                local_file = False
            if local_file:
                _add(issues, "binding.reference_missing", context_path, workspace,
                     prefix + f"External-store key {key!r} resolves to a working-tree file; use a file reference")
        if output_root is not None:
            _add(issues, "execution.attempt", context_path, workspace, prefix + "written needs a working-tree output reference")
        return
    relative, expected = reference.get("path"), reference.get("sha256")
    if not isinstance(relative, str) or not isinstance(expected, str):
        return
    path = workspace / relative
    if (Path(relative).is_absolute() or "\\" in relative or any(part in {"", ".", ".."} for part in relative.split("/")) or ":" in relative.split("/")[0]):
        _add(issues, "binding.reference_missing", context_path, workspace, prefix + f"Reference path {relative!r} is outside the permitted spelling; use a workspace-relative path without traversal")
        return
    revision = reference.get("revision")
    output_match = re.fullmatch(
        r"(cases|vorgaenge)/([a-z0-9]+(?:-[a-z0-9]+)*)/([a-z0-9]+(?:-[a-z0-9]+)*)/([0-9]{3})/output/(.+)",
        relative,
    )
    try:
        if revision is not None:
            if output_match is not None:
                raise ValueError("Attempt output references must read working-tree bytes without revision")
            if output_root is not None:
                raise ValueError("written needs a working-tree output reference")
            if not isinstance(revision, str) or re.fullmatch(r"git-commit:(?:[0-9a-f]{40}|[0-9a-f]{64})", revision) is None:
                return
            actual = reachable.blob_digest(revision.removeprefix("git-commit:"), relative)
        else:
            if _has_symlink_component(path, workspace):
                _add(issues, "structure.symlink", path, workspace, prefix + "Reference contains a symlink; reference a regular file without symlink components")
                return
            if output_root is not None:
                path.relative_to(output_root)
            else:
                if output_match is None:
                    raise ValueError("Unversioned reference must name an attempt output")
                collection, producer_name, slug, number, _ = output_match.groups()
                if collection != "cases":
                    raise ValueError("Reference producer must be an active case under cases/")
                target_num = int(number)
                if producer_name == case_root.name and case_root.parent.name == "cases":
                    producers = prior
                else:
                    context = workspace / "cases" / producer_name / "CONTEXT.md"
                    if not context.is_file() or _has_symlink_component(context, workspace):
                        raise ValueError("Reference producer router is unsafe")
                    producer, _ = load_frontmatter_and_body(context, workspace)
                    if producer.get("type") != "case":
                        raise ValueError("Reference producer must be a case")
                    active_line = protocol_line(release or protocol_release())
                    if protocol_line(producer.get("protocol")) != active_line:
                        raise ValueError("Reference producer must be pinned to the active protocol line")
                    producers = producer.get("attempts", [])
                    if not isinstance(producers, list):
                        raise ValueError("Reference producer has no attempts")
                if not any(
                    isinstance(item, dict)
                    and item.get("step_ref") == f"step:{slug}"
                    and item.get("number") == target_num
                    and item.get("status") == "completed"
                    for item in producers
                ):
                    raise ValueError("Reference producer must be a preceding completed attempt")
                if attempt_deps is not None and consumer_node is not None and (collection, producer_name) != (case_root.parent.name, case_root.name):
                    attempt_deps.setdefault(consumer_node, set()).add((collection, producer_name, slug, target_num))
            if not path.is_file():
                raise ValueError("Reference has no regular file")
            actual = file_sha256(path)
        if actual != expected:
            _add(issues, "binding.reference_digest", path, workspace, prefix + "Reference digest does not match file bytes; restore the bound bytes or record an authorized new revision without rewriting completed history")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        _add(issues, "binding.reference_missing", path, workspace, prefix + f"Reference cannot be read: {error}; restore the declared file and reachable revision, preserving bound history")


def _attempt_directories(
    case_root: Path, workspace: Path, issues: list[Issue]
) -> set[tuple[str, int]]:
    result: set[tuple[str, int]] = set()
    for step_root in case_root.iterdir():
        if step_root.name == "CONTEXT.md":
            continue
        if step_root.name == "_sources" and step_root.is_dir() and not step_root.is_symlink():
            for capture in step_root.iterdir():
                if not capture.is_file() or capture.is_symlink():
                    _add(issues, "execution.attempt", capture, workspace,
                         "_sources must be flat and contain only capture and provenance files")
            continue
        if step_root.name.startswith("_"):
            _add(issues, "execution.attempt", step_root, workspace,
                 "Only _sources is permitted as an underscore-prefixed case child")
            continue
        if not step_root.is_dir() or step_root.is_symlink() or SLUG.fullmatch(step_root.name) is None or TWO_DIGIT_SLUG_START.fullmatch(step_root.name) is not None:
            slug_code = "structure.slug" if SLUG.fullmatch(step_root.name) is not None else "structure.level"
            message = (
                _slug_message("Step", slug_code)
                if SLUG.fullmatch(step_root.name) is None or TWO_DIGIT_SLUG_START.fullmatch(step_root.name) is not None
                else "Invalid step directory in the case; use a regular slug directory for a recorded step"
            )
            _add(issues, "execution.attempt", step_root, workspace, message)
            continue
        attempts = list(step_root.iterdir())
        if not attempts:
            _add(issues, "execution.attempt", step_root, workspace, "Unreached step directory in the case; keep only directories for recorded attempts")
        for attempt in attempts:
            if not attempt.is_dir() or attempt.is_symlink() or re.fullmatch(r"[0-9]{3}", attempt.name) is None or int(attempt.name) < 1:
                _add(issues, "execution.attempt", attempt, workspace, "Attempt directory must be a positive three-digit number")
                continue
            for child in attempt.iterdir():
                if child.name != "output" or not child.is_dir() or child.is_symlink():
                    _add(issues, "structure.attempt_child", child, workspace, "Attempt holds only output/")
            result.add((step_root.name, int(attempt.name)))
    return result


def _load_context(
    path: Path,
    root: Path,
    issues: list[Issue],
    *,
    kind: str | None = None,
    require_body: bool = False,
) -> dict[str, Any] | None:
    if _has_symlink_component(path, root):
        _add(issues, "structure.symlink", path, root, "Router is a symlink; restore a regular CONTEXT.md file")
        return None
    if not path.is_file():
        message = "Required CONTEXT.md is missing; add the router at this path"
        if kind is None and path == root / "CONTEXT.md":
            message += "; validate a workspace root or a process folder processes/<slug>"
        _add(issues, "routing.missing", path, root, message)
        return None
    try:
        metadata, body = load_frontmatter_and_body(path, root)
    except ValueError as error:
        _add(issues, "format.invalid", path, root, str(error) + "; correct the reported text or YAML syntax")
        return None
    if kind is not None and not metadata:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        if not lines or lines[0].strip() != "---":
            _add(issues, "format.invalid", path, root, "line 1: frontmatter must open with --- on line 1; move any text above it into the body")
            return None
    if kind is not None and "type" in metadata and metadata["type"] != kind:
        _add(issues, "routing.type", path, root, f"Router type must be {kind}; found {metadata['type']!r}; correct type in this frontmatter")
    if require_body and not body.strip():
        _add(issues, "routing.missing", path, root, "Step processing body is missing; add the declared processing instructions after frontmatter")
    if kind is not None:
        try:
            errors = SCHEMA_REGISTRY.errors(kind, metadata)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            _add(issues, "format.invalid", path, root, str(error) + "; correct the reported text or YAML syntax")
        else:
            for message in _schema_diagnostics(errors):
                _add(issues, "schema.invalid", path, root, message)
    return metadata


def _schema_diagnostics(errors: Iterable[Any]) -> tuple[str, ...]:
    """Format useful schema errors, keeping one primary type error per location."""
    ordered = sorted(
        errors,
        key=lambda error: (
            tuple(str(part) for part in error.absolute_path),
            0 if error.validator == "type" else 1,
            tuple(str(part) for part in error.absolute_schema_path),
        ),
    )
    type_paths = {
        tuple(error.absolute_path) for error in ordered if error.validator == "type"
    }
    seen_type_paths: set[tuple[Any, ...]] = set()
    messages: list[str] = []
    for error in ordered:
        instance_path = tuple(error.absolute_path)
        if error.validator == "type":
            if instance_path in seen_type_paths:
                continue
            seen_type_paths.add(instance_path)
        elif instance_path in type_paths:
            continue

        pointer = "/" + "/".join(
            str(part).replace("~", "~0").replace("/", "~1")
            for part in error.absolute_path
        )
        message = f"{pointer}: {error.message}" if error.absolute_path else error.message
        if error.validator == "type" and error.validator_value == "string" and isinstance(error.instance, (bool, int, float, date)):
            native_type = type(error.instance).__name__
            found = f" ({error.instance.isoformat()})" if isinstance(error.instance, date) else f" (found {error.instance!r})"
            message = (
                f"{pointer}: YAML read this value as {native_type}{found}; supply a string type "
                "(quote plain scalar text and remove an explicit non-string tag if present)"
            )
            if "approval" in error.absolute_path:
                message += GATE_RULE + GATE_FIX
        if error.validator == "required" and isinstance(error.instance, dict):
            missing = [
                field for field in error.validator_value if field not in error.instance
            ]
            if missing:
                fields = ", ".join(f"`{field}`" for field in missing)
                message += f"; add {fields} to this frontmatter mapping"
        messages.append(message)
    return tuple(messages)


def _slug_children(
    path: Path, root: Path, issues: list[Issue], label: str
) -> tuple[list[Path], bool]:
    """Return slug-named child folders and whether their enumeration is complete."""
    if _has_symlink_component(path, root) or not path.is_dir():
        return [], False
    children: list[Path] = []
    complete = True
    try:
        entries = sorted(path.iterdir(), key=lambda item: item.name)
    except OSError as error:
        _add(issues, "structure.level", path, root, f"Cannot enumerate {label} folders: {error}; restore read access to the definition directory")
        return [], False
    for child in entries:
        if child.is_symlink():
            _add(issues, "structure.symlink", child, root, f"{label} is a symlink; use a regular definition directory")
            complete = False
        elif child.name == "CONTEXT.md":
            if not child.is_file():
                _add(issues, "structure.level", child, root, "CONTEXT.md must be a file")
                complete = False
        elif child.is_dir():
            slug, slug_code = _classify_definition_folder(child.name)
            if slug is None:
                assert slug_code is not None
                _add(issues, slug_code, child, root, _slug_message(label, slug_code))
                complete = False
            children.append(child)
        else:
            _add(issues, "structure.level", child, root, "Unknown process entry; keep only CONTEXT.md and the declared definition directories")
    return children, complete


def _reject_symlinks(path: Path, root: Path, issues: list[Issue]) -> None:
    if path.is_symlink():
        _add(issues, "structure.symlink", path, root, "Process root is a symlink; use a regular definition directory")
        return
    for child in path.rglob("*"):
        if child.is_symlink():
            _add(issues, "structure.symlink", child, root, "Core tree contains a symlink; replace it with the required regular file or directory")


def _add(
    issues: list[Issue], code: str, path: Path, root: Path, message: str
) -> None:
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError:
        relative = str(path)
    issues.append(Issue(code, relative or ".", message))


def _ordered(issues: list[Issue]) -> tuple[Issue, ...]:
    unique = {(issue.code, issue.path, issue.message): issue for issue in issues}
    return tuple(unique[key] for key in sorted(unique))
