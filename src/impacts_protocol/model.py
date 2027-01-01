"""Immutable validator result types."""

from dataclasses import dataclass, field


RULES = {
    "topology": "02_protocol/impacts-architect/references/formwahl.md#folder-structure-by-form",
    "format": "02_protocol/binding.md#validation-issue-codes",
    "schema": "02_protocol/binding.md#validation-issue-codes",
    "routing": "02_protocol/binding.md#process-tree-rules",
    "structure": "02_protocol/binding.md#process-tree-rules",
    "reference": "02_protocol/binding.md#process-tree-rules",
    "process": "02_protocol/binding.md#execution",
    "process.gate": "02_protocol/binding.md#decision-results-and-triggers",
    "process.no_end": "02_protocol/binding.md#process-tree-rules",
    "process.unreachable": "02_protocol/binding.md#process-tree-rules",
    "binding": "02_protocol/binding.md#snapshot-and-provenance",
    "execution": "02_protocol/binding.md#execution",
    "trust": "02_protocol/binding.md#signals-and-human-gates",
}


def issue_rule(code: str) -> str:
    return RULES.get(code, RULES.get(code.split(".")[0], "02_protocol/binding.md#validation-issue-codes"))


def judged_counts() -> dict[str, int]:
    return dict.fromkeys(("workspace", "process", "step", "case"), 0)


@dataclass(frozen=True)
class Issue:
    code: str
    path: str
    message: str
    rule: str = ""

    def __post_init__(self):
        if not self.rule:
            object.__setattr__(self, "rule", issue_rule(self.code))


@dataclass(frozen=True)
class NotJudged:
    path: str
    protocol: str | None
    validator_protocol: str
    reason: str | None = None

    @property
    def message(self) -> str:
        if self.reason:
            return f"{self.path}: {self.reason}"
        recorded = self.protocol if self.protocol is not None else "none"
        if self.path == "CONTEXT.md":
            return f"workspace not judged under {self.validator_protocol}: pinned {recorded}"
        return f"not judged under {self.validator_protocol}: {self.path} (records {recorded})"


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple[Issue, ...]
    not_judged: tuple[NotJudged, ...] = ()
    superseded: tuple[str, ...] = ()
    external_references_not_verified: int = 0
    external_references: tuple[dict, ...] = ()
    release: str | None = None
    pin: str | None = None
    judged: dict[str, int] = field(default_factory=judged_counts)

    held: tuple[dict, ...] = ()
    top_level_forms: dict[str, str] = field(default_factory=dict)
    preview_pin: bool = False
    protocol_citations_checked: int | None = None
    plans: tuple[dict, ...] = ()
    root: str | None = None

    @property
    def not_judged_cases(self) -> tuple[str, ...]:
        return tuple(
            item.path
            for item in self.not_judged
            if len(parts := item.path.split("/")) == 3
            and parts[0] in ("cases", "vorgaenge")
            and parts[2] == "CONTEXT.md"
        )

    @property
    def not_judged_counts(self) -> dict[str, int]:
        return {"case": len(self.not_judged_cases)}

    @property
    def valid(self) -> bool:
        return not self.issues

    @property
    def workspace_judged(self) -> bool:
        """False when the workspace pin names another major.minor, so nothing beneath it was checked."""
        return not any(item.path == "CONTEXT.md" and not item.reason for item in self.not_judged)


ATTEMPT_PHASE = {
    "active": "current",
    "waiting": "waiting",
    "completed": "done",
    "aborted": "stopped",
}


def derive_progress(entries: list[dict], steps: dict[str, dict], result_spec: dict,
                    *, superseded: bool = False) -> dict:
    """Derive the binding.md progress table for a structurally checked case attempt list.

    Return open values for missing derivation inputs. No authority or business outcome
    is inferred. Callers establish whether a successor is judged before superseding.
    """
    result: dict = {
        "status": "open",
        "phase": {},
        "step": None,
        "number": None,
        "end": None,
        "achieves_result": "open",
    }
    if not entries or any(not isinstance(e, dict) for e in entries):
        return result
    phases = result["phase"]
    path: list[str] = []
    looped: set[str] = set()
    for entry in entries:
        ref = entry.get("step_ref")
        raw_status = entry.get("status")
        if not isinstance(ref, str) or ref not in steps or not isinstance(raw_status, str) or raw_status not in ATTEMPT_PHASE:
            return result
        phases[ref] = ATTEMPT_PHASE[raw_status]
        looped.discard(ref)
        if ref in path:
            cut = path.index(ref) + 1
            looped.update(path[cut:])
            del path[cut:]
        else:
            path.append(ref)
    for ref in looped:
        if phases[ref] == "done":
            phases[ref] = "looped"
    last = entries[-1]
    ref = last["step_ref"]
    status = last["status"]
    num = last.get("number")
    route = last.get("selected_route")
    assert isinstance(ref, str) and isinstance(status, str)
    result.update(step=ref, status=status, number=num, achieves_result=None)
    raw_routes = steps[ref].get("routes")
    routes = raw_routes if isinstance(raw_routes, dict) else {}
    if status == "completed":
        target = routes.get(route) if isinstance(route, str) else None
        if target in steps:
            result.update(status="between", step=target, number=None)
            phases[target] = "next"
        elif isinstance(target, str) and target.startswith("end:"):
            ends = result_spec.get("achieved")
            result.update(
                status="ended",
                step=None,
                end=target,
                achieves_result="open" if not isinstance(ends, list) else target in ends,
            )
        else:
            result.update(status="open", step=None, number=None, achieves_result="open")
    elif status == "aborted":
        result.update(step=None, achieves_result=False)
    elif status == "waiting":
        for target in routes.values():
            if target in steps and target not in phases:
                phases[target] = "possible"
    if superseded:
        result.update(status="superseded", step=None, achieves_result=None)
        for ref_id, phase in phases.items():
            if phase in {"current", "waiting", "next", "possible"}:
                phases[ref_id] = "superseded"
    return result
