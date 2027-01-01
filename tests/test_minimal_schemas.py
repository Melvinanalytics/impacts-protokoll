import json
from pathlib import Path

from jsonschema import Draft202012Validator
import pytest
from referencing import Registry, Resource
from tests import PIN


ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "02_protocol" / "schemas"


def _schemas() -> dict[str, dict]:
    return {
        path.name.removesuffix(".schema.json"): json.loads(
            path.read_text(encoding="utf-8")
        )
        for path in SCHEMAS.glob("*.schema.json")
    }


def schema_validator(name: str) -> Draft202012Validator:
    schemas = _schemas()
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema))
        for schema in schemas.values()
    )
    return Draft202012Validator(schemas[name], registry=registry)


def test_exactly_four_schemas_exist():
    assert set(_schemas()) == {
        "result",
        "process",
        "step",
        "case",
    }


def test_all_schemas_conform_to_the_draft_2020_12_meta_schema():
    for schema in _schemas().values():
        Draft202012Validator.check_schema(schema)


def test_process_embeds_idless_result():
    document = {
        "type": "process",
        "id": "process:video",
        "result": {
            "summary": "Published video",
            "metric": "Lead time",
            "acceptance": ["Video published"],
        },
        "entry_ref": "step:thema",
    }

    assert list(schema_validator("process").iter_errors(document)) == []


def test_embedded_result_rejects_identity():
    document = {
        "summary": "Published video",
        "metric": "Lead time",
        "acceptance": ["Video published"],
        "id": "result:video",
    }

    assert list(schema_validator("result").iter_errors(document))


def test_workstep_contract_owns_routes():
    document = {
        "type": "step",
        "id": "step:thema",
        "inputs": ["input/auftrag.md"],
        "outputs": ["output/thema.md"],
        "check": "Topic is approved",
        "gate": "human",
        "routes": {
            "approved": "step:skript",
            "rejected": "end:auftrag-abgelehnt",
        },
        "customer_touchpoint": "sacred",
    }

    assert list(schema_validator("step").iter_errors(document)) == []


@pytest.mark.parametrize(
    "owner,expected",
    [
        ("human:müller", True),
        ("system:finance", True),
        ("agent:drafter", True),
        ("external:client", True),
        ("human", True),
        ("agent", True),
        ("Finance department", False),
        ("banana", False),
        ("human:", False),
        ("human::lead", False),
        ("agent:two words", False),
    ],
)
def test_step_owner_follows_unified_role_grammar(owner, expected):
    document = {
        "type": "step",
        "id": "step:thema",
        "inputs": ["input/auftrag.md"],
        "outputs": ["output/thema.md"],
        "check": "Topic is complete",
        "owner": owner,
        "routes": {"done": "end:done"},
    }
    assert (not list(schema_validator("step").iter_errors(document))) is expected


def test_workstep_paths_must_be_normalized_and_stay_in_their_surface():
    document = {
        "type": "step",
        "id": "step:thema",
        "inputs": ["input/auftrag.md"],
        "outputs": ["output/thema.md"],
        "check": "Topic is complete",
        "routes": {"done": "end:done"},
    }
    validator = schema_validator("step")

    for invalid in (
        "input/../auftrag.md",
        "input/./auftrag.md",
        "input//auftrag.md",
        "input/bad\nname.md",
    ):
        document["inputs"] = [invalid]
        assert list(validator.iter_errors(document)), invalid


def test_case_uses_only_revision_and_attempts_for_process_state():
    document = {
        "type": "case",
        "protocol": PIN,
        "id": "case:video-001",
        "process_revision": "git-tree:" + "a" * 40,
        "attempts": [
            {
                "step_ref": "step:thema",
                "number": 1,
                "status": "active",
                "status_since": "2026-08-30T09:00:00+02:00",
                "read": [{"store": "synthetic", "key": "key", "sha256": "sha256:" + "b" * 64}],
            }
        ],
    }

    validator = schema_validator("case")
    assert list(validator.iter_errors(document)) == []

    without_since = json.loads(json.dumps(document))
    del without_since["attempts"][0]["status_since"]
    assert list(validator.iter_errors(without_since))

    document["process_ref"] = "process:video"
    assert list(validator.iter_errors(document))


@pytest.mark.parametrize("at,expected", [
    ("2026-08-30T10:00:00+02:00", True),
    ("2026-08-30T10:00:00Z", True),
    ("2026-08-30T10:00:00.5Z", True),
    ("2026-08-30T10:00:00", False),   # lexical shape requires an offset
    ("not-a-date", False),
    ("2026-08-30", False),
    ("2026-13-45T99:99:99Z", False),  # lexical pattern rejects these numeric ranges
])
def test_approval_at_requires_declared_lexical_shape(at, expected):
    """Calendar validity is the validator's job; the schema owns the lexical shape."""
    document = {
        "type": "case",
        "protocol": PIN,
        "id": "case:x",
        "process_revision": "git-tree:" + "a" * 40,
        "attempts": [{
            "step_ref": "step:a",
            "number": 1,
            "status": "completed",
            "status_since": "2026-08-30T09:00:00+02:00",
            "read": [{"store": "synthetic", "key": "key", "sha256": "sha256:" + "b" * 64}],
            "selected_route": "approved",
            "written": [{"path": "cases/x/a/001/output/result.md", "sha256": "sha256:" + "b" * 64}],
            "approval": {"by": "human:r", "at": at},
        }],
    }
    assert (not list(schema_validator("case").iter_errors(document))) is expected


def _workstep(routes, **over):
    document = {
        "type": "step",
        "id": "step:a",
        "inputs": ["input/a.md"],
        "outputs": ["output/b.md"],
        "check": "x is y",
        "routes": routes,
    }
    document.update(over)
    return document


@pytest.mark.parametrize("routes", [
    {"see": "https://example.test/x"},
    {"needs": "input/a.md"},
    {"belongs": "group:x"},
])
def test_other_relation_kinds_cannot_masquerade_as_routes(routes):
    assert list(schema_validator("step").iter_errors(_workstep(routes)))


def test_route_syntax_cannot_masquerade_as_data_dependency():
    document = _workstep({"done": "end:done"}, inputs=["step:x"])
    assert list(schema_validator("step").iter_errors(document))
