#!/usr/bin/env python3
"""Walk one synthetic Core case and prove local, non-Core evidence chains."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unicodedata

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from impacts_protocol import init_workspace, validate
from impacts_protocol.model import derive_progress

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from impacts_protocol.version import protocol_release
from reference_files import (
    HandoffMapping as Handoff,
    can_continue,
    content_digest as _content_digest,
    git as _git,
    input_file,
    parse_handoff_mappings,
    references as file_references,
    register_record,
    source_home,
    valid_for,
)
from impacts_protocol.io import (
    DuplicateKeyError,
    load_frontmatter,
    load_yaml_strict,
)
from impacts_protocol.validator import SchemaRegistry, _approval_problem

BEISPIEL_ROOT = Path(__file__).resolve().parent / "beispiel"
BEISPIEL = BEISPIEL_ROOT / "processes" / "prueffall"
CAPABILITY = BEISPIEL_ROOT / "capabilities" / "vollstaendigkeitsgrad"
FOUNDATIONS = BEISPIEL_ROOT / "foundations"
HUMAN_DECISION = BEISPIEL_ROOT / "fixtures" / "human-decision-final.yaml"
GATE_REVISION = BEISPIEL_ROOT / "fixtures" / "gate-final-rejection.md"
PROCESS = "prueffall"
HAUPTPROZESS = PROCESS
CASE = "prueffall-001"
VORGANG = CASE
CALL_STEP = "pruefen/CONTEXT.md"
DECISION_STEP = "entscheiden/CONTEXT.md"
CAPABILITY_MARKER = "{{CAPABILITY_TREE_OID}}"
SOURCE_REVISION_MARKER = "{{SOURCE_REVISION}}"
_DISPLAY_PREFIX_RE = re.compile(r"^[0-9]{2}-")

EXPECTED_PROOFS = frozenset(
    {
        "process.handoff_mapping_drives_origin",
        "process.source_requirement_drives_resolution",
        "capability.process_tuple_executed",
        "capability.old_revision_replayed",
        "capability.path_resolved_at_workspace_revision",
        "source.bound_snapshot",
        "source.dirty_worktree_ignored",
        "handoff.content_and_origin_bound",
        "gate.failed_preflight_left_run_unchanged",
        "gate.open_has_no_decision",
        "gate.external_decision_fixture_consumed",
        "import.capability_materialized_and_executed",
        "wait.permitted_draft_preserves_current_state",
        "wait.resume_binds_new_attempt_inputs",
    }
)
EXPECTED_REJECTIONS = frozenset(
    {
        "loop.missing_bound",
        "handoff.old_label",
        "handoff.undeclared_slot",
        "capability.unbound_valid_tree",
        "capability.wrong_path",
        "capability.wrong_operation",
        "import.missing_capability",
        "source.wrong_digest",
        "source.wrong_control",
        "source.wrong_revision",
        "source.wrong_existing_path",
        "handoff.changed_consumer_bytes",
        "handoff.wrong_digest",
        "handoff.wrong_attempt",
        "handoff.wrong_producer_file",
        "handoff.useless_control_evidence",
        "wait.changed_bound_input",
        "wait.concurrent_attempt_entry",
        "wait.missing_response",
        "wait.response_mismatch",
        "wait.stale_draft_overwrite",
        "wait.unsafe_response_path",
    }
)


def _strip_display_prefix(name: str) -> str:
    return _DISPLAY_PREFIX_RE.sub("", name, count=1)


class ProofError(ValueError):
    """A local Cold-Walk evidence claim is false or incomplete."""


class FixtureInputError(ValueError):
    """A declared Cold-Walk input cannot be read or parsed."""


@dataclass(frozen=True)
class State:
    label: str
    valid: bool
    codes: tuple[str, ...]


@dataclass(frozen=True)
class CapabilityCall:
    call_id: str
    path: str
    tree_oid: str
    operation: str


@dataclass(frozen=True)
class SourceRef:
    input_path: str
    source: str
    path: str
    revision: str
    minimum_control: str
    data_kind: str | None = None

    @property
    def provenance_input(self) -> str:
        path = Path(self.input_path)
        return (path.parent / f"{path.stem}-provenance{path.suffix}").as_posix()


@dataclass(frozen=True)
class WalkResult:
    routers: tuple[str, ...]
    states: tuple[State, ...]
    mutation_codes: frozenset[str]
    import_state: State
    import_oid_equal: bool
    proofs: frozenset[str]
    rejections: frozenset[str]

    @property
    def valid(self) -> bool:
        return (
            all(state.valid for state in self.states)
            and "binding.reference_digest" in self.mutation_codes
            and self.import_state.valid
            and self.import_oid_equal
            and EXPECTED_PROOFS <= self.proofs
            and EXPECTED_REJECTIONS <= self.rejections
        )


class Harness:
    """Attempt folders and attempts list; extra proof behavior stays local to this evaluation."""

    def __init__(self, root: Path, revision: str):
        self.root = root
        self.revision = revision
        self.case = f"cases/{CASE}"
        self.binding = {
            "type": "case",
            "protocol": protocol_release(),
            "id": f"case:{CASE}",
            "process_revision": f"git-tree:{revision}",
        }
        self.case_root = root / self.case
        self.vorgang_root = self.case_root
        self.attempts: list[dict] = []
        self.laufpfad = self.attempts
        self.steps = _process_steps(root, revision)
        _check_loop_bounds(root, revision, self.steps)
        self._schemas = SchemaRegistry()

    def attempt(self, slug: str, number: int) -> Path:
        return self.case_root / slug / f"{number:03d}"

    def open(self, slug: str, inputs: dict[str, str]) -> dict:
        if self.attempts or self.case_root.exists():
            raise ProofError("Successor must open through a checked advance")
        proposed = self._proposed_active_entry(slug)
        self._preflight_case([proposed])
        if self.steps[slug].get("gate") == "human":
            raise ProofError("Human Gate must open through a proven producer handoff")
        metadata, _ = _frontmatter_and_body(_git_show(self.root, self.revision, "CONTEXT.md").decode())
        if metadata["entry_ref"] != f"step:{slug}":
            raise ProofError("Initial attempt differs from the process entry")
        self._require_inputs(slug, inputs)
        report = validate(self.root)
        if not (report.valid and report.pin is not None and report.workspace_judged and not report.preview_pin):
            raise ProofError("Initial workspace fails validation")
        attempt = self.attempt(slug, proposed["number"])
        if source_home(attempt).exists():
            raise ProofError("Initial attempt already has source records")
        _preflight_files(attempt, inputs)
        _write_files(attempt, inputs)
        entry = self._active_entry(slug, proposed["number"], attempt)
        self.attempts.append(entry)
        self._write()
        return entry

    def wait(self, entry: dict, trigger: str, continuation_ref: str, *, due: str | None = None) -> None:
        self._preflight_current(entry)
        if not isinstance(continuation_ref, str) or not continuation_ref.strip():
            raise ProofError("Continuation request must be in the waiting attempt's output")
        slug = entry["step_ref"].removeprefix("step:")
        attempt = self.attempt(slug, entry["number"])
        relative_ref = Path(continuation_ref)
        if relative_ref.is_absolute() or ".." in relative_ref.parts or "\\" in continuation_ref:
            raise ProofError("Continuation request must be in the waiting attempt's output")
        request = self.root / relative_ref
        try:
            request.relative_to(attempt / "output")
        except ValueError as error:
            raise ProofError("Continuation request must be in the waiting attempt's output") from error
        try:
            if (
                request.is_symlink()
                or any(p.is_symlink() for p in request.parents if p.is_relative_to(self.root))
                or not request.is_file()
                or not request.read_text(encoding="utf-8").strip()
            ):
                raise ProofError("Wait requires an existing non-empty dispatch record in the waiting attempt's output")
        except (OSError, UnicodeError) as error:
            raise ProofError("Wait requires a readable dispatch record in the waiting attempt's output") from error
        now = datetime.now(timezone.utc)
        resume = {
            "trigger": trigger,
            "continuation_ref": continuation_ref,
            "due": due if due is not None else (now + timedelta(days=7)).isoformat(),
        }
        proposed = dict(entry, status="waiting", status_since=now.isoformat(), resume=resume)
        self._preflight_case([*self.attempts[:-1], proposed])
        entry["status"] = "waiting"
        entry["status_since"] = now.isoformat()
        entry["resume"] = resume
        self._write()

    def close(
        self,
        entry: dict,
        outputs: dict[str, str],
        route: str,
        approval: dict | None = None,
    ) -> None:
        self._preflight_current(entry)
        slug = entry["step_ref"].removeprefix("step:")
        if self.steps[slug].get("gate") == "human" or approval is not None:
            raise ProofError("Human Gate must close through a checked decision")
        self._preflight_terminal(slug, outputs, route)
        self._preflight_completion(entry, route)
        self._close_terminal(entry, outputs, route)

    def _close_terminal(self, entry, outputs, route, approval=None) -> None:
        slug = entry["step_ref"].removeprefix("step:")
        attempt = self.attempt(slug, entry["number"])
        _preflight_files(attempt, outputs)
        _write_outputs(attempt, outputs)
        self._complete_entry(entry, slug, attempt, route, approval)
        self._write()

    def close_human(self, entry: dict, decision: dict) -> None:
        self._preflight_current(entry)
        slug = entry["step_ref"].removeprefix("step:")
        if self.steps[slug].get("gate") != "human":
            raise ProofError("human fixture supplied to a non-gate step")
        if not isinstance(decision, dict):
            raise ProofError("synthetic Human-Decision fixture must be a mapping")
        route = decision.get("route")
        approval = decision.get("approval")
        output = decision.get("output")
        if not isinstance(route, str) or route not in {"approved", "rejected"}:
            raise ProofError("synthetic Human-Decision fixture has no Gate route")
        if not isinstance(approval, dict):
            raise ProofError("synthetic Human-Decision fixture has no human attribution")
        self._preflight_completion(entry, route, approval)
        fields = _fields(output) if isinstance(output, str) else {}
        if (
            not all(fields.get(name) for name in ("Prüfbericht", "Entscheidung", "Begründung"))
            or fields["Entscheidung"] != route
        ):
            raise ProofError("Gate output does not satisfy check")
        source = yaml.safe_dump(decision, allow_unicode=True, sort_keys=False)
        report = input_file(self.attempt(slug, entry["number"]), "material/pruefbericht.md")
        evidence = (
            output
            + "\n## Empfangene synthetische Entscheidung\n\n```yaml\n"
            + source
            + "```\n\n"
            + f"Gebundener Prozess: git-tree:{self.revision}\n"
            + f"Gebundener Prüfbericht: sha256:{_content_digest(report.read_bytes())}\n"
            + "Diese Quelle testet die Aufzeichnung; sie authentifiziert keine Person.\n"
        )
        outputs = {"output/entscheidung.md": evidence}
        self._preflight_terminal(slug, outputs, route)
        self._close_terminal(entry, outputs, route, approval)

    def advance(
        self,
        entry: dict,
        outputs: dict[str, str],
        route: str,
        next_slug: str,
        next_inputs: dict[str, str],
        *,
        resume: dict[str, str] | None = None,
    ) -> dict:
        """Run mutation-free preflight, then perform one logical Harness transition."""
        self._preflight_current(entry)
        proposed_next = self._opened_entry(self._proposed_active_entry(next_slug), resume)
        next_number = proposed_next["number"]
        next_attempt = self.attempt(next_slug, next_number)
        self._preflight_completion(entry, route, successor=proposed_next)
        if next_attempt.exists() or source_home(next_attempt).exists():
            raise ProofError("Successor attempt already exists")
        slug = entry["step_ref"].removeprefix("step:")
        if self.steps[slug].get("gate") == "human":
            raise ProofError("Human Gate must close through a checked decision")
        if self.steps[slug]["routes"].get(route) != f"step:{next_slug}":
            raise ProofError("Successor differs from the declared route")
        self._require_outputs(slug, outputs)
        self._require_inputs(next_slug, next_inputs)
        attempt = self.attempt(slug, entry["number"])
        _preflight_files(attempt, outputs)
        request_files = {}
        if "resume" in proposed_next:
            request = self.root / proposed_next["resume"]["continuation_ref"]
            try:
                relative = request.relative_to(next_attempt / "output")
            except ValueError as error:
                raise ProofError("Continuation request must be in the waiting attempt's output") from error
            request_files["output/" + relative.as_posix()] = (
                "Synthetic request recorded as sent; awaiting "
                + proposed_next["resume"]["trigger"]
                + "\n"
            )
        _preflight_files(next_attempt, {**next_inputs, **request_files})
        self._preflight_handoff(entry, outputs, route, next_slug, next_inputs)

        _write_outputs(attempt, outputs)
        self._complete_entry(entry, slug, attempt, route)
        handoff = _process_handoff(self.root, self.revision, slug, route)
        captures = {key: value for key, value in next_inputs.items() if key != handoff.consumer_input}
        _write_files(next_attempt, captures)
        next_entry = self._opened_entry(self._active_entry(next_slug, next_number, next_attempt), resume)
        _write_files(next_attempt, request_files)
        self.attempts.append(next_entry)
        self._write()
        return next_entry

    def _opened_entry(self, entry: dict, resume: dict[str, str] | None = None) -> dict:
        """An attempt that can complete only after a declared trigger opens waiting."""
        slug = entry["step_ref"].removeprefix("step:")
        if resume is None and self.steps[slug].get("gate") == "human":
            resume = {
                "trigger": "Entscheidung der benannten prüfenden Person",
                "continuation_ref": (self.attempt(slug, entry["number"]) / "output/warten.md")
                .relative_to(self.root)
                .as_posix(),
            }
        if resume is None:
            return entry
        now = datetime.now(timezone.utc)
        full_resume = dict(resume)
        full_resume.setdefault("due", (now + timedelta(days=7)).isoformat())
        return dict(entry, status="waiting", status_since=now.isoformat(), resume=full_resume)

    def state(self, label: str) -> State:
        report = validate(self.root)
        return State(
            label,
            valid_for(report, self.case, allow_superseded=True),
            tuple(sorted({issue.code for issue in report.issues})),
        )

    def _active_entry(self, slug: str, number: int, attempt: Path) -> dict:
        declared = self.steps[slug]["inputs"]
        producer = self.attempts[-1] if self.attempts else None
        records = []
        mapping = None
        if producer is not None and producer.get("status") == "completed":
            producer_slug = producer["step_ref"].removeprefix("step:")
            mapping = _process_handoff(self.root, self.revision, producer_slug, producer["selected_route"])
        for name in declared:
            if mapping is not None and name == mapping.consumer_input:
                records.extend(
                    dict(ref, input=name)
                    for ref in file_references(
                        self.attempt(producer_slug, producer["number"]), [mapping.producer_output]
                    )
                )
            else:
                records.extend(file_references(attempt, [name]))
        (attempt / "output").mkdir(parents=True, exist_ok=True)
        return {
            "step_ref": f"step:{slug}",
            "number": number,
            "status": "active",
            "status_since": datetime.now(timezone.utc).isoformat(),
            "read": records,
        }

    def _proposed_active_entry(self, slug: str) -> dict:
        if not isinstance(slug, str) or slug not in self.steps:
            raise ProofError("Attempt names no bound step")
        step = f"step:{slug}"
        return {
            "step_ref": step,
            "number": 1 + sum(e["step_ref"] == step for e in self.attempts),
            "status": "active",
            "status_since": datetime.now(timezone.utc).isoformat(),
            "read": [],
        }

    def _check_schema(self, name: str, metadata: dict) -> None:
        errors = self._schemas.errors(name, metadata)
        if errors:
            details = "; ".join(
                "/" + "/".join(str(part) for part in error.absolute_path) + ": " + error.message
                for error in errors
            )
            raise ProofError(f"Proposed {name} metadata fails schema: {details}")

    def _preflight_case(self, entries: list[dict]) -> None:
        metadata = dict(self.binding, attempts=entries)
        self._check_schema("case", metadata)
        try:
            json.dumps(metadata, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError as error:
            raise ProofError("Proposed case metadata is not valid UTF-8") from error

    def _preflight_completion(
        self,
        entry: dict,
        route: str,
        approval: dict | None = None,
        *,
        successor: dict | None = None,
    ) -> None:
        proposed = dict(entry)
        proposed.pop("resume", None)
        proposed.update(
            status="completed",
            status_since=datetime.now(timezone.utc).isoformat(),
            selected_route=route,
            written=[],
        )
        if approval is not None:
            proposed["approval"] = approval
        entries = [*self.attempts[:-1], proposed]
        if successor is not None:
            entries.append(successor)
        self._preflight_case(entries)
        if approval is not None:
            problem = _approval_problem(approval)
            if problem is not None:
                raise ProofError(problem)

    def _complete_entry(
        self,
        entry: dict,
        slug: str,
        attempt: Path,
        route: str,
        approval: dict | None = None,
    ) -> None:
        entry.pop("resume", None)
        entry["status"] = "completed"
        entry["status_since"] = datetime.now(timezone.utc).isoformat()
        entry["selected_route"] = route
        entry["written"] = file_references(attempt, ["output"])
        if approval is not None:
            entry["approval"] = approval

    def _preflight_handoff(
        self,
        entry: dict,
        outputs: dict[str, str],
        route: str,
        next_slug: str,
        inputs: dict[str, str],
    ) -> None:
        producer_slug = entry["step_ref"].removeprefix("step:")
        if self.steps[producer_slug]["routes"].get(route) != f"step:{next_slug}":
            raise ProofError("Successor differs from the declared route")
        self._require_inputs(next_slug, inputs)
        handoff = _process_handoff(self.root, self.revision, producer_slug, route)
        if handoff.consumer_slug != next_slug:
            raise ProofError("Handoff target differs from process handoff")
        if handoff.producer_output not in outputs:
            raise ProofError("Producer output differs from process handoff")
        if handoff.consumer_input not in inputs:
            raise ProofError("Consumer input differs from process handoff")
        if handoff.provenance_input not in inputs:
            raise ProofError("Handoff provenance input missing")
        _verify_handoff(
            outputs[handoff.producer_output].encode("utf-8"),
            inputs[handoff.consumer_input].encode("utf-8"),
            inputs[handoff.provenance_input],
            handoff.origin(producer_slug, entry["number"]),
        )
        if producer_slug == "nachfordern":
            receipt_ref = _fields(inputs[handoff.provenance_input]).get("Eingangsquelle")
            if not isinstance(receipt_ref, str) or not receipt_ref:
                raise ProofError("Nachreichung has no received source file")
            relative = Path(receipt_ref)
            receipt = self.root / relative
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or not receipt.resolve().is_relative_to(self.root.resolve())
            ):
                raise ProofError("Unsafe response source path")
            if not receipt.is_file():
                raise ProofError("Nachreichung has no received source file")
            if receipt.read_bytes() != outputs[handoff.producer_output].encode("utf-8"):
                raise ProofError("Nachreichung differs from received source")

    def _preflight_current(self, entry: dict) -> None:
        if not self.attempts or self.attempts[-1] is not entry or entry.get("status") not in {"active", "waiting"}:
            raise ProofError("Transition requires the current unresolved entry")
        persisted = load_frontmatter(self.case_root / "CONTEXT.md")
        if any(persisted.get(key) != value for key, value in self.binding.items()):
            raise ProofError("Case binding differs from the current harness binding")
        if persisted.get("attempts") != self.attempts:
            raise ProofError("Case state differs from the current harness state")
        for reference in entry.get("read", []):
            if "path" in reference:
                source = self.root / reference["path"]
                if not source.is_file() or "sha256:" + _content_digest(source.read_bytes()) != reference["sha256"]:
                    raise ProofError("Harness read differs from recorded reference")
        report = validate(self.root)
        if not can_continue(report, self.case):
            codes = sorted({issue.code for issue in report.issues})
            raise ProofError("Current case fails validation: " + (", ".join(codes) or "not judged or superseded"))

    def _require_inputs(self, slug: str, inputs: dict[str, str]) -> None:
        if not isinstance(inputs, dict):
            raise ProofError("Handoff inputs must be a file mapping")
        self._check_schema("step", dict(self.steps[slug], inputs=list(inputs)))
        if any(not name.startswith("material/") for name in inputs):
            raise ProofError("Synthetic input mapping uses material/ logical names")
        missing = set(self.steps[slug]["inputs"]) - set(inputs)
        if missing:
            raise ProofError(f"Handoff inputs missing: {sorted(missing)}")

    def _require_outputs(self, slug: str, outputs: dict[str, str]) -> None:
        if not isinstance(outputs, dict):
            raise ProofError("Declared outputs must be a file mapping")
        self._check_schema("step", dict(self.steps[slug], outputs=list(outputs)))
        missing = set(self.steps[slug]["outputs"]) - set(outputs)
        if missing:
            raise ProofError(f"Declared outputs missing: {sorted(missing)}")

    def _preflight_terminal(self, slug: str, outputs: dict[str, str], route: str) -> None:
        target = self.steps[slug]["routes"].get(route, "")
        if not target.startswith("end:"):
            raise ProofError("Nonterminal route requires a checked advance")
        self._require_outputs(slug, outputs)

    _MANAGED_LINES = frozenset(
        {
            "# Prüffall 001",
            "Synthetischer Fall des Cold Walk.",
            "## Nachweise",
            "Position und Status aus `attempts` nach der Protokollregel ableiten.",
        }
    )
    _MANAGED_OUTPUT_RE = re.compile(r"^Ausgabe: \[[^\]]+\]\([^)]+\)\.$")

    @classmethod
    def _preserved_notes(cls, context_path: Path) -> str:
        if not context_path.is_file():
            return ""
        text = context_path.read_text(encoding="utf-8")
        if text.startswith("---\n"):
            end = text.find("\n---", 4)
            if end != -1:
                after = text.find("\n", end + 4)
                body = "" if after == -1 else text[after + 1 :]
            else:
                body = text
        else:
            body = text
        kept: list[str] = []
        for line in body.splitlines():
            stripped = line.strip()
            if stripped in cls._MANAGED_LINES or cls._MANAGED_OUTPUT_RE.fullmatch(stripped):
                continue
            kept.append(line)
        return "\n".join(kept).strip()

    def _write(self) -> None:
        metadata = dict(self.binding, attempts=self.attempts)
        frontmatter = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False).rstrip()
        current = self.attempts[-1]
        slug = current["step_ref"].removeprefix("step:")
        attempt = self.attempt(slug, current["number"])
        stand = []
        for output in self.steps[slug]["outputs"]:
            path = attempt / output
            if path.is_file():
                stand.append(f"Ausgabe: [{output}]({path.relative_to(self.case_root).as_posix()}).")
        body = "\n\n".join(stand)
        self.case_root.mkdir(parents=True, exist_ok=True)
        context_path = self.case_root / "CONTEXT.md"
        preserved = self._preserved_notes(context_path)
        managed = (
            f"---\n{frontmatter}\n---\n\n# Prüffall 001\n\nSynthetischer Fall des Cold Walk.\n\n"
            f"## Nachweise\n\nPosition und Status aus `attempts` nach der Protokollregel ableiten.\n\n{body}\n"
        )
        if preserved:
            managed = managed.rstrip("\n") + "\n\n" + preserved + "\n"
        context_path.write_text(managed, encoding="utf-8")


def walk(base: Path, *, decision_path: Path | None = None) -> WalkResult:
    """Initialize, bind, run and mutate every declared evidence chain."""
    root, source_commit, capability_tree, revision, workspace_revision = _prepare_workspace(Path(base))
    proofs: set[str] = set()
    rejections: set[str] = set()

    return_path = root / "processes" / PROCESS / "nachfordern/CONTEXT.md"
    producer_path = root / "processes" / PROCESS / CALL_STEP
    probes = [
        (
            "loop.missing_bound",
            return_path,
            lambda text: re.sub(r"(?m)^Loop bound:.*\n?", "", text),
            lambda tree: Harness(root, tree),
        ),
        (
            "handoff.old_label",
            producer_path,
            lambda text: text.replace("step:entscheiden:material/", "step:entscheiden/input/"),
            lambda tree: _process_handoff(root, tree, "pruefen", "bestanden"),
        ),
        (
            "handoff.undeclared_slot",
            producer_path,
            lambda text: text.replace(
                "step:entscheiden:material/pruefbericht.md", "step:entscheiden:material/unknown.md"
            ),
            lambda tree: _process_handoff(root, tree, "pruefen", "bestanden"),
        ),
    ]
    for code, path, mutate, check in probes:
        original = path.read_text(encoding="utf-8")
        path.write_text(mutate(original), encoding="utf-8")
        _git(root, "add", f"processes/{PROCESS}")
        _git(root, "commit", "-q", "-m", f"synthetic rejection {code}")
        tree = _git(root, "rev-parse", f"HEAD:processes/{PROCESS}")
        if _is_rejected(lambda: check(tree)):
            rejections.add(code)
        path.write_text(original, encoding="utf-8")
        _git(root, "add", f"processes/{PROCESS}")
        _git(root, "commit", "-q", "-m", f"restore synthetic source after {code}")

    call = _process_call(root, revision)
    source_ref = _process_source(root, revision)
    handoff = _process_handoff(root, revision, "pruefen", "bestanden")
    rules, rules_provenance = _materialize_source(root, source_ref)
    _verify_source(root, source_ref, rules, rules_provenance)
    proofs.add("source.bound_snapshot")

    changed_step = root / "processes" / PROCESS / CALL_STEP
    changed_body = changed_step.read_text(encoding="utf-8")
    changed_body = changed_body.replace(
        "- Origin: `foundations/pruefregeln.md`",
        "- Origin: `foundations/andere-regeln.md`",
    ).replace(
        "`output/pruefbericht.md -> step:entscheiden:material/pruefbericht.md`",
        "`output/pruefbericht.md -> step:entscheiden:material/pruefbericht-alternativ.md`",
    )
    changed_step.write_text(changed_body, encoding="utf-8")
    changed_decision = root / "processes" / PROCESS / DECISION_STEP
    changed_decision_body = (
        changed_decision.read_text(encoding="utf-8")
        .replace(
            "material/pruefbericht-provenance.md",
            "material/pruefbericht-alternativ-provenance.md",
        )
        .replace(
            "material/pruefbericht.md",
            "material/pruefbericht-alternativ.md",
        )
    )
    changed_decision.write_text(changed_decision_body, encoding="utf-8")
    _git(root, "add", f"processes/{PROCESS}")
    _git(root, "commit", "-q", "-m", "mutate process source and handoff authority")
    changed_revision = _git(root, "rev-parse", f"HEAD:processes/{PROCESS}")
    changed_source = _process_source(root, changed_revision)
    changed_handoff = _process_handoff(root, changed_revision, "pruefen", "bestanden")
    changed_rules, _ = _materialize_source(root, changed_source)
    if changed_source.path != source_ref.path and changed_rules != rules:
        proofs.add("process.source_requirement_drives_resolution")
    changed_harness = Harness(root, changed_revision)
    probe_entry = {"step_ref": "step:pruefen", "number": 2}
    probe_payload = "authority probe\n"
    changed_provenance = _handoff_provenance(changed_handoff.origin("pruefen", 2), probe_payload.encode("utf-8"))
    changed_inputs = {
        changed_handoff.consumer_input: probe_payload,
        changed_handoff.provenance_input: changed_provenance,
    }
    changed_harness._preflight_handoff(
        probe_entry,
        {changed_handoff.producer_output: probe_payload},
        "bestanden",
        changed_handoff.consumer_slug,
        changed_inputs,
    )
    old_inputs_rejected = _is_rejected(
        lambda: changed_harness._preflight_handoff(
            probe_entry,
            {changed_handoff.producer_output: probe_payload},
            "bestanden",
            changed_handoff.consumer_slug,
            {
                handoff.consumer_input: probe_payload,
                handoff.provenance_input: changed_provenance,
            },
        )
    )
    if changed_handoff.consumer_input != handoff.consumer_input and old_inputs_rejected:
        proofs.add("process.handoff_mapping_drives_origin")

    wrong_path_body = changed_step.read_text(encoding="utf-8").replace(
        "capabilities/vollstaendigkeitsgrad/CONTEXT.md",
        "capabilities/falsch/CONTEXT.md",
    )
    changed_step.write_text(wrong_path_body, encoding="utf-8")
    _git(root, "add", f"processes/{PROCESS}")
    _git(root, "commit", "-q", "-m", "mutate process capability path")
    wrong_path_revision = _git(root, "rev-parse", f"HEAD:processes/{PROCESS}")
    wrong_path_workspace_revision = _git(root, "rev-parse", "HEAD")
    wrong_path_call = _process_call(root, wrong_path_revision)

    (root / source_ref.path).write_text("dirty working tree\n", encoding="utf-8")
    dirty_rules, dirty_provenance = _materialize_source(root, source_ref)
    _verify_source(root, source_ref, dirty_rules, dirty_provenance)
    if dirty_rules == rules:
        proofs.add("source.dirty_worktree_ignored")

    source_mutations = {
        "source.wrong_digest": rules_provenance.replace(
            f"sha256:{_content_digest(rules)}", f"sha256:{'0' * 64}"
        ),
        "source.wrong_control": rules_provenance.replace(source_ref.minimum_control, "beliebig geprüft"),
        "source.wrong_revision": rules_provenance.replace(source_commit, _git(root, "rev-parse", "HEAD")),
        "source.wrong_existing_path": rules_provenance.replace(
            "foundations/pruefregeln.md", "foundations/andere-regeln.md"
        ),
    }
    for code, claim in source_mutations.items():
        if _is_rejected(lambda claim=claim: _verify_source(root, source_ref, rules, claim)):
            rejections.add(code)

    first_record = (BEISPIEL_ROOT / "fixtures/initial-record.md").read_bytes()
    first_result = _execute_capability(root, revision, call, workspace_revision, rules, first_record)
    if first_result["sentinel"] == "vollstaendigkeitsgrad-v1" and call.tree_oid == capability_tree:
        proofs.add("capability.process_tuple_executed")
        proofs.add("capability.path_resolved_at_workspace_revision")

    if _is_rejected(
        lambda: _execute_capability(
            root,
            wrong_path_revision,
            wrong_path_call,
            wrong_path_workspace_revision,
            rules,
            first_record,
        )
    ):
        rejections.add("capability.wrong_path")

    capability_file = root / "capabilities" / "vollstaendigkeitsgrad" / "run.py"
    capability_file.write_text(
        capability_file.read_text(encoding="utf-8").replace(
            "vollstaendigkeitsgrad-v1", "vollstaendigkeitsgrad-v2"
        ),
        encoding="utf-8",
    )
    _git(root, "add", "capabilities/vollstaendigkeitsgrad/run.py")
    _git(root, "commit", "-q", "-m", "mutate capability after process binding")
    second_tree = _git(root, "rev-parse", "HEAD:capabilities/vollstaendigkeitsgrad")

    if _is_rejected(
        lambda: _execute_capability(
            root,
            revision,
            replace(call, tree_oid=second_tree),
            workspace_revision,
            rules,
            first_record,
        )
    ):
        rejections.add("capability.unbound_valid_tree")
    if _is_rejected(
        lambda: _execute_capability(
            root,
            revision,
            replace(call, operation="andere-operation"),
            workspace_revision,
            rules,
            first_record,
        )
    ):
        rejections.add("capability.wrong_operation")
    replay = _execute_capability(root, revision, call, workspace_revision, rules, first_record)
    if replay == first_result and replay["sentinel"] == "vollstaendigkeitsgrad-v1":
        proofs.add("capability.old_revision_replayed")

    harness = Harness(root, revision)
    states = []
    common_inputs = {
        source_ref.input_path: rules.decode("utf-8"),
        source_ref.provenance_input: rules_provenance,
    }

    entry = harness.open(
        "pruefen",
        {**_record_inputs(root, "records/antrag-001/erstantrag.md", first_record.decode("utf-8")), **common_inputs},
    )
    states.append(harness.state("pruefen 001 active"))
    first_report = _render_report(call, workspace_revision, first_result)
    clarification = _process_handoff(root, revision, "pruefen", "klaerung")

    response_ref = "records/antrag-001/nachreichung.md"
    entry = harness.advance(
        entry,
        {"output/pruefbericht.md": first_report},
        "klaerung",
        "nachfordern",
        {
            clarification.consumer_input: first_report,
            clarification.provenance_input: _handoff_provenance(
                clarification.origin("pruefen", 1), first_report.encode("utf-8")
            ),
        },
        resume={
            "trigger": "unterlagen-nachgereicht",
            "continuation_ref": f"cases/{CASE}/nachfordern/001/output/warten.md",
        },
    )
    states.append(harness.state("nachfordern 001 waiting nach klaerung"))

    waiting_attempt = harness.attempt("nachfordern", 1)
    waiting_input = input_file(waiting_attempt, "material/pruefbericht.md")
    bound_report = waiting_input.read_bytes()
    case_file = harness.case_root / "CONTEXT.md"
    waiting_state = load_frontmatter(case_file)
    finding = next(
        (
            line.removeprefix("Befund: fehlt: ")
            for line in bound_report.decode("utf-8").splitlines()
            if line.startswith("Befund: fehlt: ")
        ),
        None,
    )
    if not finding:
        raise ProofError("Bound report has no missing-field finding for the draft")
    draft = f"Entwurf für menschliche Rückfrage: Bitte {finding} nachreichen.\n"
    draft_path = waiting_attempt / "output/nachforderung.md"
    _write_files(waiting_attempt, {"output/nachforderung.md": draft})
    harness._write()
    visible_state = case_file.read_text(encoding="utf-8")
    if (
        draft_path.read_text(encoding="utf-8") == draft
        and load_frontmatter(case_file) == waiting_state
        and waiting_input.read_bytes() == bound_report
        and not {"selected_route", "approval", "written"} & entry.keys()
        and "nachfordern/001/output/nachforderung.md" in visible_state
        and "nachfordern/001/output/warten.md" in visible_state
        and derive_progress(harness.attempts, {step["id"]: step for step in harness.steps.values()}, {})["status"]
        == "waiting"
        and harness.state("draft while waiting").valid
    ):
        proofs.add("wait.permitted_draft_preserves_current_state")

    waiting_input.write_text("Neue, ungebundene Aussage\n", encoding="utf-8")
    if "binding.reference_digest" in harness.state("mutated waiting input").codes:
        rejections.add("wait.changed_bound_input")
    waiting_input.write_bytes(bound_report)

    premature = harness.attempt("nachfordern", 2)
    _write_files(
        premature,
        {
            "material/pruefbericht.md": bound_report.decode("utf-8"),
            "material/pruefbericht-provenance.md": (
                input_file(waiting_attempt, "material/pruefbericht-provenance.md")
            ).read_text(encoding="utf-8"),
        },
    )
    harness.attempts.append(harness._active_entry("nachfordern", 2, premature))
    harness._write()
    if "execution.attempt" in harness.state("active entry after waiting entry").codes:
        rejections.add("wait.concurrent_attempt_entry")
    harness.attempts.pop()
    shutil.rmtree(premature)
    harness._write()

    second_record = (CAPABILITY / "fixtures/vollstaendig.md").read_text(encoding="utf-8")
    response_handoff = _process_handoff(root, revision, "nachfordern", "nachgereicht")
    response_origin = response_handoff.origin("nachfordern", 1)
    response_provenance = (
        _handoff_provenance(response_origin, second_record.encode("utf-8"))
        + f"Eingangsquelle: {response_ref}\n"
    )
    response_inputs = {
        response_handoff.consumer_input: second_record,
        response_handoff.provenance_input: response_provenance,
        **common_inputs,
    }
    outputs = {"output/nachforderung.md": draft, response_handoff.producer_output: second_record}
    before_response = _directory_digest(harness.case_root)
    if _is_rejected(
        lambda: harness.advance(entry, outputs, "nachgereicht", "pruefen", response_inputs),
        "no received source file",
    ):
        if _directory_digest(harness.case_root) == before_response:
            rejections.add("wait.missing_response")

    _write_files(root, {response_ref: "Nicht der behauptete Eingang\n"})
    if _is_rejected(
        lambda: harness.advance(entry, outputs, "nachgereicht", "pruefen", response_inputs),
        "differs from received source",
    ):
        if _directory_digest(harness.case_root) == before_response:
            rejections.add("wait.response_mismatch")
    _write_files(root, {response_ref: second_record})
    external = root.parent / "outside-response.md"
    external.write_text(second_record, encoding="utf-8")
    escape_link = root / "records/antrag-001/response-link.md"
    escape_link.symlink_to(external)
    unsafe_paths = (str(external), "../outside-response.md", "records/antrag-001/response-link.md")
    refused = []
    try:
        for unsafe in unsafe_paths:
            candidate_inputs = {
                **response_inputs,
                response_handoff.provenance_input: response_provenance.replace(response_ref, unsafe),
            }
            refused.append(
                _is_rejected(
                    lambda: harness.advance(entry, outputs, "nachgereicht", "pruefen", candidate_inputs),
                    "Unsafe response source path",
                )
            )
    finally:
        harness._write()
        escape_link.unlink()
        external.unlink()
    if all(refused) and _directory_digest(harness.case_root) == before_response:
        rejections.add("wait.unsafe_response_path")
    edited_draft = draft + "Bitte geben Sie bei der Rückmeldung das Aktenzeichen an.\n"
    draft_path.write_text(edited_draft, encoding="utf-8")
    before_retry = _directory_digest(harness.case_root)
    try:
        harness.advance(entry, outputs, "nachgereicht", "pruefen", response_inputs)
    except ProofError as error:
        if "Existing output differs" in str(error) and _directory_digest(harness.case_root) == before_retry:
            rejections.add("wait.stale_draft_overwrite")

    outputs = {
        "output/nachforderung.md": draft_path.read_text(encoding="utf-8"),
        response_handoff.producer_output: (root / response_ref).read_text(encoding="utf-8"),
    }
    entry = harness.advance(
        entry,
        outputs,
        "nachgereicht",
        "pruefen",
        response_inputs,
    )
    states.append(harness.state("pruefen 002 active nach nachgereicht"))

    second_attempt = harness.attempt("pruefen", 2)
    _verify_handoff(
        (waiting_attempt / response_handoff.producer_output).read_bytes(),
        input_file(second_attempt, response_handoff.consumer_input).read_bytes(),
        input_file(second_attempt, response_handoff.provenance_input).read_text(encoding="utf-8"),
        response_origin,
    )
    if (
        (input_file(harness.attempt("pruefen", 1), "material/antrag.md")).read_bytes() == first_record
        and waiting_input.read_bytes() == bound_report
        and (input_file(second_attempt, "material/antrag.md")).read_text(encoding="utf-8") == second_record
        and harness.attempts[-2]["status"] == "completed"
        and entry["status"] == "active"
        and draft_path.read_text(encoding="utf-8") == edited_draft
        and harness.attempts[-2]["written"] == file_references(waiting_attempt, ["output/"])
        and (waiting_attempt / response_handoff.producer_output).read_bytes() == (root / response_ref).read_bytes()
    ):
        proofs.add("wait.resume_binds_new_attempt_inputs")
    second_result = _execute_capability(
        root,
        revision,
        call,
        workspace_revision,
        input_file(second_attempt, source_ref.input_path).read_bytes(),
        (input_file(second_attempt, "material/antrag.md")).read_bytes(),
    )
    second_report = _render_report(call, workspace_revision, second_result)
    origin = handoff.origin("pruefen", entry["number"])
    handoff_provenance = _handoff_provenance(origin, second_report.encode("utf-8"))

    valid_gate_inputs = {
        handoff.consumer_input: second_report,
        handoff.provenance_input: handoff_provenance,
    }
    gate_mutations = {
        "handoff.changed_consumer_bytes": {
            **valid_gate_inputs,
            handoff.consumer_input: "changed\n",
        },
        "handoff.wrong_digest": {
            **valid_gate_inputs,
            handoff.provenance_input: handoff_provenance.replace(
                f"sha256:{_content_digest(second_report.encode('utf-8'))}",
                f"sha256:{'0' * 64}",
            ),
        },
        "handoff.wrong_attempt": {
            **valid_gate_inputs,
            handoff.provenance_input: handoff_provenance.replace("/002/", "/001/"),
        },
        "handoff.wrong_producer_file": {
            **valid_gate_inputs,
            handoff.provenance_input: handoff_provenance.replace(
                "/output/pruefbericht.md", "/output/anderer-bericht.md"
            ),
        },
        "handoff.useless_control_evidence": {
            **valid_gate_inputs,
            handoff.provenance_input: re.sub(
                r"(?m)^Actual control:.*$",
                "Actual control: ja",
                handoff_provenance,
            ),
        },
    }
    unchanged_rejections = 0
    for code, mutated_inputs in gate_mutations.items():
        before = (
            _directory_digest(harness.case_root),
            json.dumps(harness.attempts, sort_keys=True),
        )
        rejected = _is_rejected(
            lambda mutated_inputs=mutated_inputs: harness.advance(
                entry,
                {handoff.producer_output: second_report},
                "bestanden",
                handoff.consumer_slug,
                mutated_inputs,
            )
        )
        after = (
            _directory_digest(harness.case_root),
            json.dumps(harness.attempts, sort_keys=True),
        )
        if rejected and before == after:
            rejections.add(code)
            unchanged_rejections += 1
    if unchanged_rejections == len(gate_mutations):
        proofs.add("gate.failed_preflight_left_run_unchanged")

    entry = harness.advance(
        entry,
        {handoff.producer_output: second_report},
        "bestanden",
        handoff.consumer_slug,
        valid_gate_inputs,
    )
    states.append(harness.state("entscheiden 001 waiting nach bestanden human-gate"))

    producer = harness.attempt("pruefen", 2) / "output/pruefbericht.md"
    consumer = input_file(harness.attempt("entscheiden", 1), "material/pruefbericht.md")
    provenance = input_file(harness.attempt("entscheiden", 1), "material/pruefbericht-provenance.md")
    _verify_handoff(producer.read_bytes(), consumer.read_bytes(), provenance.read_text(encoding="utf-8"), origin)
    if "written" in harness.attempts[-2] and "read" in harness.attempts[-1]:
        proofs.add("handoff.content_and_origin_bound")
    if "selected_route" not in entry and "approval" not in entry:
        proofs.add("gate.open_has_no_decision")

    decision = _load_human_decision(decision_path or HUMAN_DECISION)
    harness.close_human(entry, decision)
    if entry.get("approval") == decision["approval"] and entry.get("selected_route") == decision["route"]:
        proofs.add("gate.external_decision_fixture_consumed")
    ending = harness.steps["entscheiden"]["routes"][decision["route"]]
    states.append(harness.state(f"entscheiden 001 completed {decision['route']} {ending}"))

    (harness.attempt("pruefen", 1) / "output/pruefbericht.md").write_text(
        "Bericht manipuliert\n", encoding="utf-8"
    )
    mutation = frozenset(issue.code for issue in validate(root).issues)

    import_state, import_oid_equal, import_proofs, import_rejections = _import_into_second_repository(
        base,
        root,
        revision,
        workspace_revision,
        call,
        rules,
        rules_provenance,
    )
    proofs.update(import_proofs)
    rejections.update(import_rejections)
    return WalkResult(
        tuple(_router_chain(root)),
        tuple(states),
        mutation,
        import_state,
        import_oid_equal,
        frozenset(proofs),
        frozenset(rejections),
    )


def _prepare_workspace(base: Path) -> tuple[Path, str, str, str, str]:
    root = init_workspace(base / "workspace", language="de")
    shutil.copytree(BEISPIEL, root / "processes" / PROCESS)
    shutil.copytree(CAPABILITY, root / "capabilities" / "vollstaendigkeitsgrad")
    shutil.copytree(FOUNDATIONS, root / "foundations")
    (root / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {protocol_release()}\n---\n\n"
        "Working language: de\n\n"
        "Form: capabilities/ Capability\n"
        "Form: foundations/ Knowledge Bundle per topic\n"
        "[Grundlagen](foundations/CONTEXT.md)\n",
        encoding="utf-8",
    )
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "cold-walk@example.invalid")
    _git(root, "config", "user.name", "Cold Walk")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "synthetic process sources")
    source_commit = _git(root, "rev-parse", "HEAD")
    capability_tree = _git(root, "rev-parse", "HEAD:capabilities/vollstaendigkeitsgrad")

    step = root / "processes" / PROCESS / CALL_STEP
    body = step.read_text(encoding="utf-8")
    if CAPABILITY_MARKER not in body or SOURCE_REVISION_MARKER not in body:
        raise ProofError("Process has no Capability or source revision marker")
    step.write_text(
        body.replace(CAPABILITY_MARKER, capability_tree).replace(SOURCE_REVISION_MARKER, source_commit),
        encoding="utf-8",
    )
    _git(root, "add", f"processes/{PROCESS}")
    _git(root, "commit", "-q", "-m", "bind process capability tuple")
    gate = root / "processes" / PROCESS / DECISION_STEP
    gate.write_bytes(GATE_REVISION.read_bytes())
    _git(root, "add", f"processes/{PROCESS}")
    _git(root, "commit", "-q", "-m", "revise gate to record decision and final rejection")
    workspace_revision = _git(root, "rev-parse", "HEAD")
    revision = _git(root, "rev-parse", f"HEAD:processes/{PROCESS}")
    return root, source_commit, capability_tree, revision, workspace_revision


def _process_call(root: Path, process_revision: str) -> CapabilityCall:
    text = _process_body(root, process_revision, CALL_STEP)
    values = {}
    for name in ("Call ID", "Capability path", "Capability revision", "Operation"):
        match = re.search(rf"(?m)^- {re.escape(name)}:\s*`?([^`\n]+)`?$", text)
        if not match:
            raise ProofError(f"Process call lacks {name}")
        values[name] = match.group(1).strip()
    revision = values["Capability revision"]
    if not re.fullmatch(r"git-tree:(?:[0-9a-f]{40}|[0-9a-f]{64})", revision):
        raise ProofError("Capability revision is not a Git tree")
    return CapabilityCall(
        call_id=values["Call ID"],
        path=values["Capability path"],
        tree_oid=revision.removeprefix("git-tree:"),
        operation=values["Operation"],
    )


_hauptprozess_call = _process_call


def _process_source(root: Path, process_revision: str) -> SourceRef:
    text = _process_body(root, process_revision, CALL_STEP)
    values = {}
    for name in (
        "Source input",
        "Source identity",
        "Origin",
        "Source state",
        "Required control",
    ):
        match = re.search(rf"(?m)^- {re.escape(name)}:\s*`?([^`\n]+)`?$", text)
        if not match:
            raise ProofError(f"Process source requirement lacks {name}")
        values[name] = match.group(1).strip()
    state = values["Source state"]
    if not state.startswith("git:"):
        raise ProofError("Process source revision is not Git-bound")
    data_kind_match = re.search(r"(?m)^- Data kind:\s*`?([^`\n]+)`?$", text)
    return SourceRef(
        input_path=values["Source input"],
        source=values["Source identity"],
        path=values["Origin"],
        revision=state.removeprefix("git:"),
        minimum_control=values["Required control"],
        data_kind=data_kind_match.group(1).strip() if data_kind_match else None,
    )


_hauptprozess_source = _process_source


def _check_loop_bounds(root: Path, revision: str, steps: dict) -> None:
    """Check readable bounds on DFS return edges; the harness judges limit meaning."""
    active, visited = set(), set()

    def visit(slug):
        active.add(slug)
        for target in steps[slug]["routes"].values():
            other = target.removeprefix("step:")
            if other not in steps:
                continue
            if other in active:
                paths = [
                    p
                    for p in _process_context_paths(root, revision)
                    if p.count("/") == 1 and _strip_display_prefix(p.split("/", 1)[0]) == slug
                ]
                body = _process_body(root, revision, paths[0]) if len(paths) == 1 else ""
                if not re.search(r"(?m)^Loop bound: \S.*$", body):
                    raise ProofError(f"Loop bound missing for {slug} -> {other}")
            elif other not in visited:
                visit(other)
        active.remove(slug)
        visited.add(slug)

    metadata, _ = _frontmatter_and_body(_git_show(root, revision, "CONTEXT.md").decode("utf-8"))
    visit(metadata["entry_ref"].removeprefix("step:"))


def _process_handoff(
    root: Path,
    process_revision: str,
    producer_slug: str,
    route: str,
) -> Handoff:
    step_path = next(
        (
            path
            for path in _process_context_paths(root, process_revision)
            if path.count("/") == 1 and _strip_display_prefix(path.split("/", 1)[0]) == producer_slug
        ),
        None,
    )
    if step_path is None:
        raise ProofError(f"Process has no producer step {producer_slug}")
    text = _process_body(root, process_revision, step_path)
    try:
        mappings = parse_handoff_mappings(text)
    except ValueError as error:
        raise ProofError(
            f"Process handoff for {producer_slug}/{route} is not unique or malformed: {error}"
        ) from error
    matches = [mapping for mapping in mappings if mapping.route == route]
    if len(matches) != 1:
        raise ProofError(f"Process handoff for {producer_slug}/{route} is not unique")
    match = matches[0]
    steps = _process_steps(root, process_revision)
    consumer = steps.get(match.consumer_slug)
    if consumer is None or match.consumer_input not in consumer["inputs"]:
        raise ProofError("Handoff target does not name a declared consumer input slot")
    return match


_hauptprozess_handoff = _process_handoff


def _process_context_paths(root: Path, process_revision: str) -> tuple[str, ...]:
    return tuple(
        path
        for path in _git(root, "ls-tree", "-r", "--name-only", process_revision).splitlines()
        if path.endswith("CONTEXT.md")
    )


def _process_body(root: Path, process_revision: str, path: str) -> str:
    text = _git_show(root, process_revision, path).decode("utf-8")
    _, body = _frontmatter_and_body(text)
    return body


def _check_capability_revisions(body: str) -> None:
    """Require each named Capability to have a local revision-bound call."""
    named = set(re.findall(r"\bcapabilities/([a-zA-Z0-9_-]+)", body))
    bound = set(
        re.findall(
            r"(?m)^- Capability path:[ \t]*`?capabilities/([a-zA-Z0-9_-]+)/CONTEXT\.md`?[ \t]*\n"
            r"- Capability revision:[ \t]*`?git-tree:(?:[0-9a-f]{40}|[0-9a-f]{64})`?[ \t]*$",
            body,
        )
    )
    if missing := named - bound:
        raise ProofError("Capability lacks bound git-tree revision: " + ", ".join(sorted(missing)))


def _process_steps(root: Path, process_revision: str) -> dict[str, dict]:
    metadata = {}
    for path in _process_context_paths(root, process_revision):
        if path.count("/") != 1:
            continue
        slug = _strip_display_prefix(path.split("/", 1)[0])
        step_metadata, body = _frontmatter_and_body(_git_show(root, process_revision, path).decode("utf-8"))
        _check_capability_revisions(body)
        metadata[slug] = step_metadata
    return metadata


def _frontmatter_and_body(text: str) -> tuple[dict, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    try:
        closing = next(index for index, line in enumerate(lines[1:], start=1) if line.strip() == "---")
    except StopIteration as error:
        raise ProofError("Definition frontmatter has no closing delimiter") from error
    metadata = load_yaml_strict("\n".join(lines[1:closing])) or {}
    if not isinstance(metadata, dict):
        raise ProofError("Definition frontmatter is not an object")
    return metadata, "\n".join(lines[closing + 1 :])


def _execute_capability(
    root: Path,
    process_revision: str,
    requested: CapabilityCall,
    workspace_revision: str,
    rules: bytes,
    record: bytes,
) -> dict:
    authoritative = _process_call(root, process_revision)
    if requested != authoritative:
        raise ProofError("requested Capability tuple differs from bound process")
    capability_path = Path(authoritative.path)
    if (
        capability_path.is_absolute()
        or ".." in capability_path.parts
        or len(capability_path.parts) != 3
        or capability_path.parts[0] != "capabilities"
        or capability_path.name != "CONTEXT.md"
    ):
        raise ProofError("Capability path is not a safe CONTEXT.md locator")
    capability_root = capability_path.parent.as_posix()
    resolved_tree = _resolve_tree(root, workspace_revision, capability_root)
    if resolved_tree != authoritative.tree_oid:
        raise ProofError("Capability path does not resolve to bound tree")
    archive = _git_archive(root, f"{workspace_revision}:{capability_root}")
    with TemporaryDirectory(prefix="impacts-capability-") as directory:
        target = Path(directory)
        subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
        contract = (target / "CONTEXT.md").read_text(encoding="utf-8")
        match = re.search(r"(?m)^Operation:\s*`([^`]+)`$", contract)
        if not match or match.group(1) != authoritative.operation:
            raise ProofError("Capability operation differs from bound process")
        rules_path = target / "_input-rules.md"
        record_path = target / "_input-record.md"
        rules_path.write_bytes(rules)
        record_path.write_bytes(record)
        output = subprocess.check_output(
            [
                sys.executable,
                str(target / "run.py"),
                "--rules",
                str(rules_path),
                "--record",
                str(record_path),
            ],
            text=True,
        )
    result = json.loads(output)
    if result.get("operation") != authoritative.operation:
        raise ProofError("Capability result names another operation")
    return result


def _render_report(call: CapabilityCall, workspace_revision: str, result: dict) -> str:
    missing = ", ".join(result["missing"]) or "keine"
    status = "vollständig" if not result["missing"] else f"fehlt: {missing}"
    present_set = set(result.get("present", ()))
    per_field = ", ".join(
        f"{field}={'vorhanden' if field in present_set else 'fehlt'}" for field in result.get("required", ())
    )
    return (
        "# Prüfbericht\n\n"
        f"Call ID: {call.call_id}\n"
        f"Capability path: {call.path}\n"
        f"Capability workspace revision: git:{workspace_revision}\n"
        f"Capability revision: git-tree:{call.tree_oid}\n"
        f"Operation: {call.operation}\n"
        f"Rechensentinel: {result['sentinel']}\n"
        "Rechenregel: vorhandene Pflichtfelder / alle Pflichtfelder * 100\n"
        f"Pflichtfelder-Befund: {per_field}\n"
        f"Vollständigkeitsgrad: {result['percent']} Prozent\n"
        f"Befund: {status}\n"
        "Prüfung: Ergebnis zwischen 0 und 100\n"
        "Technische Nutzungsbedingung: nur mit gebundenen Eingaben\n"
        "Nutzungsgrenze: synthetische Vorprüfung\n"
    )


def _materialize_source(root: Path, source: SourceRef) -> tuple[bytes, str]:
    payload = _git_show(root, source.revision, source.path)
    digest = _content_digest(payload)
    provenance = (
        f"Source identity: {source.source}\n"
        f"Origin: {source.path}\n"
        f"Source state: git:{source.revision}\n"
        f"Content-Digest: sha256:{digest}\n"
        f"Required control: {source.minimum_control}\n"
        f"Actual control: git:{source.revision}:{source.path} read\n"
    )
    return payload, provenance


def _verify_source(root: Path, expected: SourceRef, payload: bytes, provenance: str) -> None:
    fields = _fields(provenance)
    expected_fields = {
        "Source identity": expected.source,
        "Origin": expected.path,
        "Source state": f"git:{expected.revision}",
        "Content-Digest": f"sha256:{_content_digest(payload)}",
        "Required control": expected.minimum_control,
    }
    for name, value in expected_fields.items():
        if fields.get(name) != value:
            raise ProofError(f"source provenance mismatch: {name}")
    _reachable_commit(root, expected.revision)
    with _source_bytes_readable(expected.revision, expected.path):
        committed = _git_show(root, expected.revision, expected.path)
    if committed != payload:
        raise ProofError("source snapshot differs from bound Git object")
    expected_control = f"git:{expected.revision}:{expected.path} read"
    if fields.get("Actual control") != expected_control:
        raise ProofError("source control evidence differs")


def _handoff_provenance(origin: str, payload: bytes) -> str:
    digest = _content_digest(payload)
    return (
        "Source identity: previous step\n"
        f"Origin: {origin}\n"
        "Source state: current case\n"
        f"Content-Digest: sha256:{digest}\n"
        "Required control: byte-identical with attempt-qualified origin\n"
        f"Actual control: sha256:{digest} verified\n"
    )


def _verify_handoff(
    producer: bytes,
    consumer: bytes,
    provenance: str,
    expected_origin: str,
) -> None:
    fields = _fields(provenance)
    digest = _content_digest(producer)
    if producer != consumer:
        raise ProofError("handoff bytes differ")
    if fields.get("Origin") != expected_origin:
        raise ProofError("handoff origin differs")
    if fields.get("Source identity") != "previous step":
        raise ProofError("handoff source differs")
    if fields.get("Source state") != "current case":
        raise ProofError("handoff state differs")
    if fields.get("Content-Digest") != f"sha256:{digest}":
        raise ProofError("handoff content digest differs")
    if fields.get("Required control") != "byte-identical with attempt-qualified origin":
        raise ProofError("handoff required control differs")
    if fields.get("Actual control") != f"sha256:{digest} verified":
        raise ProofError("handoff control evidence differs")


def _fields(text: str) -> dict[str, str]:
    fields = {}
    recognized = {
        "Source identity",
        "Origin",
        "Source state",
        "Content-Digest",
        "Required control",
        "Actual control",
        "Eingangsquelle",
        "Prüfbericht",
        "Entscheidung",
        "Begründung",
    }
    for line in text.splitlines():
        name, separator, value = line.partition(":")
        if separator:
            name = name.strip()
            if name in recognized and name in fields:
                raise ProofError(f"Duplicate recognized evidence label: {name}")
            fields[name] = value.strip()
    return fields


def _directory_digest(root: Path) -> str:
    if not root.exists():
        return _content_digest(b"")
    entries = []
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        entries.append((path.relative_to(root).as_posix(), _content_digest(path.read_bytes())))
    return _content_digest(json.dumps(entries, separators=(",", ":")).encode("utf-8"))


def _is_rejected(operation, expected_message: str | None = None) -> bool:
    try:
        operation()
    except ProofError as error:
        return expected_message is None or expected_message in str(error)
    return False


def _import_into_second_repository(
    base: Path,
    source: Path,
    revision: str,
    source_workspace_revision: str,
    call: CapabilityCall,
    rules: bytes,
    rules_provenance: str,
) -> tuple[State, bool, frozenset[str], frozenset[str]]:
    """Import the process, reject its missing Capability, then materialize and execute that Capability."""
    source_commit = _reachable_commit(source, source_workspace_revision)
    source_reference = f"{Path(source).resolve().as_posix()}@{source_commit}"
    kunde = init_workspace(Path(base) / "kunde", language="de")
    (kunde / "CONTEXT.md").write_text(
        f"---\ntype: workspace\nprotocol: {protocol_release()}\n---\n\nWorking language: de\n",
        encoding="utf-8",
    )
    target = kunde / "processes" / PROCESS
    target.mkdir()
    process_root = f"processes/{PROCESS}"
    with _source_bytes_readable(source_commit, process_root):
        archive = _git_archive(source, f"{source_commit}:{process_root}")
    subprocess.run(["tar", "-x", "-C", str(target)], input=archive, check=True)
    _git(kunde, "init", "-q", "-b", "main")
    _git(kunde, "config", "user.email", "cold-walk@example.invalid")
    _git(kunde, "config", "user.name", "Cold Walk")
    _git(kunde, "add", ".")
    _git(
        kunde,
        "commit",
        "-q",
        "-m",
        f"import processes/{PROCESS} from {source_reference} (tree {revision})",
    )
    imported = _git(kunde, "rev-parse", f"HEAD:processes/{PROCESS}")
    process_only_revision = _git(kunde, "rev-parse", "HEAD")
    proofs = set()
    rejections = set()
    record = b"Name: Kundenrepo\nGeburtsdatum: 01.01.1990\n"
    imported_call = _process_call(kunde, imported)
    imported_source = _process_source(kunde, imported)
    _verify_source(source, imported_source, rules, rules_provenance)

    if _is_rejected(
        lambda: _execute_capability(
            kunde,
            imported,
            imported_call,
            process_only_revision,
            rules,
            record,
        )
    ):
        rejections.add("import.missing_capability")

    capability_root = Path(call.path).parent
    target_capability = kunde / capability_root
    target_capability.mkdir(parents=True)
    with (kunde / "CONTEXT.md").open("a", encoding="utf-8") as router:
        router.write("\nForm: capabilities/ Capability\n")
    with _source_bytes_readable(source_commit, capability_root.as_posix()):
        capability_archive = _git_archive(source, f"{source_commit}:{capability_root.as_posix()}")
    subprocess.run(
        ["tar", "-x", "-C", str(target_capability)],
        input=capability_archive,
        check=True,
    )
    _git(kunde, "add", capability_root.as_posix())
    _git(
        kunde,
        "commit",
        "-q",
        "-m",
        f"materialize {capability_root.as_posix()} from {source_reference} (tree {call.tree_oid})",
    )
    imported_workspace_revision = _git(kunde, "rev-parse", "HEAD")
    imported_result = _execute_capability(
        kunde,
        imported,
        imported_call,
        imported_workspace_revision,
        rules,
        record,
    )
    if (
        _resolve_tree(kunde, imported_workspace_revision, capability_root.as_posix()) == call.tree_oid
        and imported_result.get("sentinel") == "vollstaendigkeitsgrad-v1"
    ):
        proofs.add("import.capability_materialized_and_executed")

    harness = Harness(kunde, imported)
    harness.open(
        "pruefen",
        {
            **_record_inputs(kunde, "records/antrag-001/erstantrag.md", record.decode("utf-8")),
            imported_source.input_path: rules.decode("utf-8"),
            imported_source.provenance_input: rules_provenance,
        },
    )
    return (
        harness.state("import prueffall in zweites repository"),
        imported == revision,
        frozenset(proofs),
        frozenset(rejections),
    )


def main() -> int:
    """Run the walk in a disposable repository and report every state."""
    try:
        with TemporaryDirectory(prefix="impacts-cold-walk-") as directory:
            result = walk(Path(directory))
    except FixtureInputError as error:
        print(f"FAIL cold walk: {error}")
        return 1
    for router in result.routers:
        print(f"ROUTER {router}")
    for state in result.states:
        verdict = "PASS" if state.valid else "FAIL " + ", ".join(state.codes)
        print(f"STATE {state.label}: {verdict}")
        if state.label.endswith("human-gate"):
            print("STOP Human Gate: offener Schritt hat weder Route noch Freigabe.")
    fired = "binding.reference_digest" in result.mutation_codes
    print(f"MUTATION input geändert: {'binding.reference_digest' if fired else 'nicht erkannt'}")
    import_verdict = "PASS" if result.import_state.valid else "FAIL " + ", ".join(result.import_state.codes)
    print(f"STATE {result.import_state.label}: {import_verdict}")
    print(f"IMPORT tree oid gleich in zweitem Repository: {'ja' if result.import_oid_equal else 'nein'}")
    for proof in sorted(EXPECTED_PROOFS):
        print(f"PROOF {proof}: {'PASS' if proof in result.proofs else 'FAIL'}")
    for rejection in sorted(EXPECTED_REJECTIONS):
        print(f"REJECTION {rejection}: {'PASS' if rejection in result.rejections else 'FAIL'}")
    print("PASS cold walk" if result.valid else "FAIL cold walk")
    return 0 if result.valid else 1


def _load_human_decision(path: Path) -> dict:
    try:
        decision = load_yaml_strict(path.read_text(encoding="utf-8"))
    except DuplicateKeyError as error:
        line = f":{error.line}" if error.line is not None else ""
        raise FixtureInputError(
            f"{path}{line}: duplicate key: {error.key!r}; remove duplicate key and keep one value."
        ) from None
    except (OSError, UnicodeError, ValueError, yaml.YAMLError) as error:
        line = getattr(error, "line", None)
        mark = getattr(error, "problem_mark", None) or getattr(error, "context_mark", None)
        if line is None and mark is not None:
            line = mark.line + 1
        location = f":{line}" if line is not None else ""
        detail = getattr(error, "problem", None) or str(error)
        raise FixtureInputError(
            f"{path}{location}: invalid human-decision YAML ({detail}); correct the YAML fixture."
        ) from None
    if not isinstance(decision, dict):
        raise FixtureInputError(
            f"{path}: human-decision YAML must be a mapping; provide one route, approval, and output."
        )
    return decision


def _router_chain(root: Path) -> list[str]:
    process_dir = root / "processes" / PROCESS
    entry = load_frontmatter(process_dir / "CONTEXT.md")["entry_ref"].removeprefix("step:")
    step = next(
        p for p in process_dir.glob("*/CONTEXT.md") if _strip_display_prefix(p.parent.name) == entry
    )
    chain = [
        root / "CONTEXT.md",
        process_dir / "CONTEXT.md",
        step,
    ]
    return [path.relative_to(root).as_posix() for path in chain]


def _write_outputs(attempt: Path, outputs: dict[str, str]) -> None:
    """Bind existing editable files only if the caller used their actual current bytes."""
    for relative, value in outputs.items():
        path = attempt / relative
        if path.exists() and path.read_bytes() != value.encode("utf-8"):
            raise ProofError(f"Existing output differs; read and review current file: {relative}")
    _write_files(attempt, {name: data for name, data in outputs.items() if not (attempt / name).exists()})


def _destination(attempt: Path, relative: Path) -> Path:
    if relative.parts[0] == "material":
        return source_home(attempt) / relative.relative_to("material")
    return attempt / relative


def _preflight_files(attempt: Path, files: dict[str, str]) -> None:
    """Reject predictable path/content failures without creating either surface."""
    paths = set()
    portable_paths = {}
    for relative, content in files.items():
        if (
            not isinstance(relative, str)
            or not relative
            or Path(relative).is_absolute()
            or ".." in Path(relative).parts
            or Path(relative).as_posix() != relative
            or "\\" in relative
            or any(ord(char) < 32 for char in relative)
        ):
            raise ProofError(f"File mapping requires a canonical relative filename: {relative!r}")
        if not isinstance(content, str):
            raise ProofError(f"File mapping content must be text: {relative!r}")
        try:
            relative.encode("utf-8")
            content.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ProofError(f"File mapping is not valid UTF-8: {relative!r}") from error
        path = Path(relative)
        if any(len(part.encode("utf-8")) > 255 or part.endswith((".", " ")) for part in path.parts):
            raise ProofError(f"File mapping has an unsupported filename component: {relative!r}")
        portable_key = tuple(unicodedata.normalize("NFC", part).casefold() for part in path.parts)
        if portable_key in portable_paths:
            raise ProofError(f"File mapping has a portable filename alias: {relative!r}")
        portable_paths[portable_key] = relative
        paths.add(path)
    for portable_key, relative in portable_paths.items():
        if any(portable_key[:length] in portable_paths for length in range(1, len(portable_key))):
            raise ProofError(f"File mapping has a parent-file collision: {relative!r}")
    for relative in paths:
        path = _destination(attempt, relative)
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ProofError(f"File mapping target is not a regular file: {relative.as_posix()!r}")
        for parent in path.parents:
            if parent.exists() and not parent.is_dir():
                raise ProofError(f"File mapping parent is not a directory: {parent}")
            if parent == attempt.parents[3]:
                break
            if parent.is_symlink():
                raise ProofError(f"File mapping parent is a symlink: {parent}")


def _record_inputs(root: Path, path: str, payload: str) -> dict[str, str]:
    """Supply an external synthetic receipt, then capture its actual bytes and source."""
    _write_files(root, {path: payload})
    register_record(root, Path(path).parts[1])
    received = (root / path).read_bytes()
    return {
        "material/antrag.md": received.decode("utf-8"),
        "material/antrag-provenance.md": (
            f"Source identity: synthetic receipt\nOrigin: {path}\n"
            f"Content-Digest: sha256:{_content_digest(received)}\n"
            "Actual control: byte-identical with stored receipt file\n"
        ),
    }


def _write_files(attempt: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = _destination(attempt, Path(relative))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _reachable_commit(root: Path, revision: str) -> str:
    """Return the full commit, or stop when the configured source lacks it."""
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}"],
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        raise ProofError(f"source revision unreachable in configured source repository: {revision}")
    return result.stdout.strip()


@contextmanager
def _source_bytes_readable(revision: str, path: str) -> Iterator[None]:
    """Stop when the configured source has the commit but cannot supply its bytes."""
    try:
        yield
    except subprocess.CalledProcessError as error:
        raise ProofError(f"source bytes unreadable in configured source repository: {revision}:{path}") from error


def _git_show(root: Path, revision: str, path: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), "show", f"{revision}:{path}"])


def _git_archive(root: Path, revision: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), "archive", "--format=tar", revision])


def _resolve_tree(root: Path, revision: str, path: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", f"{revision}:{path}"],
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        raise ProofError("Capability path is absent at workspace revision")
    return result.stdout.strip()


if __name__ == "__main__":
    raise SystemExit(main())
