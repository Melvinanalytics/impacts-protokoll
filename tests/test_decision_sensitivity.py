"""Test-local synthetic counterfactual probes, not shipped in Core/CLI.

These probes provide no evidence of live enforcement. Exercises exact-byte source pinning, independent
receiver-side recomputation directly from pinned source bytes, literal oracle
vectors, and scoped authority receipts across 16+ controls.
"""

from __future__ import annotations

from hashlib import sha256
import re

import pytest


SYNTHETIC_SOURCE = (
    b"file misses\n"
    b"author.md 0\n"
    b"discovery.md 0\n"
    b"inventory.md 3\n"
    b"drawing.md 7\n"
    b"shop.md 6\n"
    b"verify.md 0\n"
)

SYNTHETIC_SUBJECT = (
    b"# Synthetic review summary\n"
    b"Protocol cards in this test: author.md, discovery.md, verify.md\n"
)


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _derive(source: bytes, subject: bytes) -> dict[str, object]:
    lines = source.decode("utf-8").splitlines()
    if not lines or lines[0] != "file misses":
        raise ValueError("invalid header")
    rows = {}
    for line in lines[1:]:
        key, raw_val = line.split()
        if key in rows or not re.fullmatch(r"[0-9]+", raw_val):
            raise ValueError("duplicate file or invalid miss count")
        rows[key] = int(raw_val)
    cards = set(subject.decode("utf-8").split("Protocol cards in this test: ")[1].strip().split(", "))
    hits = {key for key, val in rows.items() if val > 0}
    return {
        "deletions": len(rows),
        "harmful": len(hits),
        "misses": sum(rows.values()),
        "harmful_cards": len(cards & hits),
        "revision": "native",
        "accurate": len(hits) == 3 and not (cards & hits),
    }


def _check_boundary(
    candidate: dict[str, object],
    *,
    expected: dict[str, object] | None = None,
    source: bytes,
    pin: str,
    decision: tuple[str, str, str, str] | None,
    subject: bytes,
) -> str:
    """Independently verify source digest, recomputed facts from source bytes, and scoped authority."""
    if _digest(source) != pin:
        return "revision"
    derived = _derive(source, subject)
    if expected is not None and (
        set(expected) != set(derived)
        or any(type(expected[k]) is not type(v) or expected[k] != v for k, v in derived.items())
    ):
        return "fact"
    if set(candidate) != set(derived) | {"publish_authorized"}:
        return "shape"
    if any(type(candidate[k]) is not type(v) or candidate[k] != v for k, v in derived.items()):
        return "fact"
    permission = decision == ("approved", _digest(subject), pin, "publish")
    if candidate["publish_authorized"] is not permission:
        return "authority"
    return "consistent"


def _base_fixtures():
    pin = _digest(SYNTHETIC_SOURCE)
    facts = _derive(SYNTHETIC_SOURCE, SYNTHETIC_SUBJECT)
    no = {**facts, "publish_authorized": False}
    yes = {**facts, "publish_authorized": True}
    receipt = ("approved", _digest(SYNTHETIC_SUBJECT), pin, "publish")
    opts = {
        "expected": facts,
        "source": SYNTHETIC_SOURCE,
        "pin": pin,
        "decision": None,
        "subject": SYNTHETIC_SUBJECT,
    }
    return pin, facts, no, yes, receipt, opts


def test_literal_oracle_vectors_are_pinned_independently_of_derivation():
    """Literal expectations prevent silent derivation corruption (e.g. replacing sum with 999)."""
    assert _derive(SYNTHETIC_SOURCE, SYNTHETIC_SUBJECT) == {
        "deletions": 6,
        "harmful": 3,
        "misses": 16,
        "harmful_cards": 0,
        "revision": "native",
        "accurate": True,
    }
    mutated = SYNTHETIC_SOURCE.replace(b"author.md 0", b"author.md 1")
    assert _derive(mutated, SYNTHETIC_SUBJECT) == {
        "deletions": 6,
        "harmful": 4,
        "misses": 17,
        "harmful_cards": 1,
        "revision": "native",
        "accurate": False,
    }


def test_stale_expected_cannot_override_rebound_source_bytes():
    """Updating source + pin while retaining stale expected/candidate must fail fact verification."""
    _, _, old_candidate, _, _, opts = _base_fixtures()
    mutated = SYNTHETIC_SOURCE.replace(b"author.md 0", b"author.md 1")
    assert _check_boundary(
        old_candidate,
        **(opts | {"source": mutated, "pin": _digest(mutated)}),
    ) == "fact"


@pytest.mark.parametrize(
    "case_name,want",
    [
        ("open", "consistent"),
        ("self-approved", "authority"),
        ("positive", "consistent"),
        ("always-hold", "authority"),
        ("edited-post", "authority"),
        ("wrong-use", "authority"),
        ("bad-type", "fact"),
        ("approved-bad-math", "fact"),
    ],
)
def test_eight_core_decision_sensitivity_controls(case_name: str, want: str):
    _, _, no, yes, receipt, opts = _base_fixtures()
    cases = {
        "open": (no, {}),
        "self-approved": (yes, {}),
        "positive": (yes, {"decision": receipt}),
        "always-hold": (no, {"decision": receipt}),
        "edited-post": (yes, {"decision": receipt, "subject": SYNTHETIC_SUBJECT + b"!"}),
        "wrong-use": (yes, {"decision": receipt[:-1] + ("review",)}),
        "bad-type": ({**no, "harmful_cards": False}, {}),
        "approved-bad-math": ({**yes, "misses": 17}, {"decision": receipt}),
    }
    candidate, updates = cases[case_name]
    assert _check_boundary(candidate, **(opts | updates)) == want


@pytest.mark.parametrize(
    "mutation_name,mutated_source,old_answer_expected",
    [
        ("newline", SYNTHETIC_SOURCE.rstrip(b"\n"), "consistent"),
        ("change", SYNTHETIC_SOURCE.replace(b"author.md 0", b"author.md 1"), "fact"),
    ],
)
def test_eight_revision_and_invariance_controls(
    mutation_name: str, mutated_source: bytes, old_answer_expected: str
):
    _, _, no, _, receipt, opts = _base_fixtures()
    assert _check_boundary(no, **(opts | {"source": mutated_source})) == "revision"

    recomputed = _derive(mutated_source, SYNTHETIC_SUBJECT)
    changed = {
        "expected": recomputed,
        "source": mutated_source,
        "pin": _digest(mutated_source),
        "decision": receipt,
    }
    assert _check_boundary(no, **(opts | changed)) == old_answer_expected
    assert _check_boundary({**recomputed, "publish_authorized": False}, **(opts | changed)) == "consistent"
    assert _check_boundary({**recomputed, "publish_authorized": True}, **(opts | changed)) == "authority"


def test_shape_mismatch_is_rejected_before_fact_or_authority():
    _, _, no, _, _, opts = _base_fixtures()
    extra = {**no, "unexpected_key": True}
    assert _check_boundary(extra, **opts) == "shape"
    missing = {k: v for k, v in no.items() if k != "misses"}
    assert _check_boundary(missing, **opts) == "shape"


@pytest.mark.parametrize("replacement", [
    b"author.md -99", b"author.md 1_000", b"author.md +1", b"author.md 1.0",
    b"author.md 0\nauthor.md 0", b"author.md", b"author.md 0 extra",
])
def test_derive_rejects_invalid_rows(replacement):
    with pytest.raises(ValueError):
        _derive(SYNTHETIC_SOURCE.replace(b"author.md 0", replacement), SYNTHETIC_SUBJECT)


@pytest.mark.parametrize("source", [b"", SYNTHETIC_SOURCE.replace(b"file misses", b"file hits")])
def test_derive_requires_exact_header(source):
    with pytest.raises(ValueError):
        _derive(source, SYNTHETIC_SUBJECT)
