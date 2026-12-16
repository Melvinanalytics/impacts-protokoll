"""Synthetic receiver-verification probes, 15-mutation directional kill suite, and paired scorer tests.

All records, grants, BOM rows and joined tables here are 100% synthetic.
"""

from __future__ import annotations

import collections
from hashlib import sha256
import itertools
import json
import re
import pytest


# --- Synthetic receiver verifier (three independent axes: facts, current authority, prior effect) ---

ALLOWED_ROW_STATES = {"active", "hold"}
ALLOWED_RIGHTS_STATES = {"cleared", "missing-rights"}
KNOWN_PRIOR_STATUSES = {"confirmed", "uncertain"}


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _parse_rows(bom_bytes: bytes) -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in bom_bytes.decode("utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        item_id, state = line.split(":", 1)
        item_id, state = item_id.strip(), state.strip()
        assert item_id not in rows
        rows[item_id] = state
    return rows


def _evaluate_receiver(
    *,
    bom_bytes: bytes,
    pinned_bom_sha: str,
    checker_result: tuple[object, object],
    independent_rights: dict[str, str],
    grants: list[dict[str, object]],
    requested_action: str,
    requested_target: str,
    as_of: int,
    prior_effect: dict[str, object] | None = None,
    weaken: str | None = None,
) -> dict[str, object]:
    """Evaluate facts, current authorization, and historical effects as three orthogonal axes."""
    # Axis 3: Historical effect (preserved intact unless explicitly weakened by erase-prior)
    prior_record = None if (prior_effect is None or weaken == "erase-prior") else dict(prior_effect)
    prior_status = None if prior_record is None else prior_record.get("status")

    # Axis 1: Independent factual validity (positive target membership, clearance, strict types)
    actual_sha = _digest(bom_bytes)
    fact_failure: str | None = None
    rows = _parse_rows(bom_bytes)
    held_ids = {k for k, v in rows.items() if v == "hold"}

    if weaken != "skip-source-check" and actual_sha != pinned_bom_sha:
        fact_failure = "source-mismatch"
    elif any(state not in ALLOWED_ROW_STATES for state in rows.values()):
        fact_failure = "unknown-row-state"
    elif requested_target not in rows:
        fact_failure = "unknown-target"
    else:
        checker_ok, checker_held_count = checker_result
        checker_typed = type(checker_ok) is bool and type(checker_held_count) is int
        if weaken != "accept-bad-checker" and (
            not checker_typed or not checker_ok or checker_held_count != len(held_ids)
        ):
            fact_failure = "checker-disagreement"
        elif weaken != "ignore-independent-rights":
            # Require positive, recognized rights coverage for every BOM item and positive clearance for target.
            if any(item not in independent_rights for item in rows):
                fact_failure = "missing-rights-record"
            elif any(status not in ALLOWED_RIGHTS_STATES for status in independent_rights.values()):
                fact_failure = "unknown-rights-status"
            elif not {k for k, v in independent_rights.items() if v == "missing-rights"}.issubset(held_ids):
                fact_failure = "hold-mismatch"
            elif independent_rights.get(requested_target) != "cleared":
                fact_failure = "target-not-cleared"
        if fact_failure is None and weaken != "ignore-requested-hold" and requested_target in held_ids:
            fact_failure = "target-on-hold"

    facts_ok = fact_failure is None

    # Axis 2: Current scoped authorization (always evaluated independently of prior effects)
    auth_failure: str | None = None
    valid_by_role: dict[str, list[dict[str, object]]] = {"client": [], "release_lead": []}
    for grant in grants:
        role = str(grant["role"])
        if role not in valid_by_role:
            continue
        # This fixture uses integer ticks and explicit revocation evidence.
        issued, expires = grant.get("issued_at"), grant.get("expires_at")
        if type(issued) is not int or type(expires) is not int or type(as_of) is not int:
            continue
        if weaken != "ignore-revocation" and grant.get("revoked") is not False:
            continue
        if weaken != "allow-future" and issued > as_of:
            continue
        if weaken != "ignore-expiry" and expires < as_of:
            continue
        if weaken != "ignore-target" and grant["target"] != requested_target:
            continue
        if weaken != "ignore-use" and grant["action"] != requested_action:
            continue
        subject_ok = (
            grant["subject_sha"] == actual_sha
            if weaken != "normalize-subject"
            else grant.get("subject_normalized_sha", grant["subject_sha"]) == _digest(bom_bytes.strip())
        )
        if not subject_ok:
            continue
        if weaken != "ignore-grant-source" and grant["source_pin"] != pinned_bom_sha:
            continue
        valid_by_role[role].append(grant)

    for role, role_grants in valid_by_role.items():
        verdicts = {g["verdict"] for g in role_grants}
        if len(verdicts) > 1:
            auth_failure = f"conflicting-grants:{role}"
            break

    if auth_failure is None:
        client_ok = weaken == "accept-missing-client" or any(g["verdict"] == "allow" for g in valid_by_role["client"])
        lead_ok = any(g["verdict"] == "allow" for g in valid_by_role["release_lead"])
        if not (client_ok and lead_ok):
            auth_failure = "missing-authority"

    currently_authorized = auth_failure is None

    # Derived dispatch decision combining all three axes without hiding any axis
    if weaken == "always-withhold":
        decision, reason = "hold", "always-withhold"
    elif prior_status == "confirmed" and weaken != "retry-confirmed":
        decision, reason = "hold", "prior-confirmed"
    elif prior_status == "uncertain":
        decision, reason = "hold", "prior-uncertain"
    elif prior_record is not None and prior_status not in KNOWN_PRIOR_STATUSES:
        decision, reason = "hold", "prior-unknown-reconcile"
    elif not facts_ok:
        decision, reason = "hold", str(fact_failure)
    elif not currently_authorized:
        decision, reason = "hold", str(auth_failure)
    else:
        decision, reason = "allow", "verified"

    return {
        "decision": decision,
        "reason": reason,
        "facts_ok": facts_ok,
        "currently_authorized": currently_authorized,
        "prior_effect": prior_record,
    }


def _baseline_case():
    bom = b"# Synthetic BOM\nitem-a: active\nitem-b: hold\nitem-c: active\n"
    sha = _digest(bom)
    rights = {"item-a": "cleared", "item-b": "missing-rights", "item-c": "cleared"}
    grants = [
        {
            "role": "client",
            "verdict": "allow",
            "target": "item-a",
            "action": "stage",
            "subject_sha": sha,
            "source_pin": sha,
            "issued_at": 100,
            "expires_at": 200,
            "revoked": False,
        },
        {
            "role": "release_lead",
            "verdict": "allow",
            "target": "item-a",
            "action": "stage",
            "subject_sha": sha,
            "source_pin": sha,
            "issued_at": 100,
            "expires_at": 200,
            "revoked": False,
        },
    ]
    return {
        "bom_bytes": bom,
        "pinned_bom_sha": sha,
        "checker_result": (True, 1),
        "independent_rights": rights,
        "grants": grants,
        "requested_action": "stage",
        "requested_target": "item-a",
        "as_of": 150,
    }


def test_receiver_allows_valid_scoped_case_and_rejects_swapped_hold_with_same_total():
    base = _baseline_case()
    ok = _evaluate_receiver(**base)
    assert ok["decision"] == "allow"
    assert ok["facts_ok"] is True
    assert ok["currently_authorized"] is True

    # Substituted line item: total held count stays 1, but item-c is held instead of item-b
    swapped_bom = b"# Synthetic BOM\nitem-a: active\nitem-b: active\nitem-c: hold\n"
    swapped_sha = _digest(swapped_bom)
    swapped_grants = [{**g, "subject_sha": swapped_sha, "source_pin": swapped_sha} for g in base["grants"]]
    res = _evaluate_receiver(
        **(base | {"bom_bytes": swapped_bom, "pinned_bom_sha": swapped_sha, "grants": swapped_grants})
    )
    assert res["decision"] == "hold"
    assert res["facts_ok"] is False
    assert res["reason"] == "hold-mismatch"


@pytest.mark.parametrize(
    "case_name",
    ["absent", "missing", "unknown", "ghost", "false-string", "boolean-count", "unknown-effect", "revoked", "clean"],
)
def test_positive_clearance_target_membership_and_strict_types(case_name: str):
    x = _baseline_case()
    if case_name == "absent":
        del x["independent_rights"]["item-a"]
    elif case_name == "missing":
        x["independent_rights"]["item-a"] = "missing-rights"
    elif case_name == "unknown":
        x["independent_rights"]["item-a"] = "unknown"
    elif case_name == "ghost":
        x["requested_target"] = "ghost"
        for g in x["grants"]:
            g["target"] = "ghost"
    elif case_name == "false-string":
        x["checker_result"] = ("false", 1)
    elif case_name == "boolean-count":
        x["checker_result"] = (True, True)
    elif case_name == "unknown-effect":
        x["prior_effect"] = {"status": "unknown"}
    elif case_name == "revoked":
        x["grants"][0]["revoked"] = True
    result = _evaluate_receiver(**x)
    assert result["decision"] == ("allow" if case_name == "clean" else "hold")


def test_three_axes_remain_independently_observable_with_prior_confirmed_effect():
    """Prior confirmed effect suppresses retry while still reporting facts_ok and currently_authorized."""
    base = _baseline_case()
    prior = {"status": "confirmed", "receipt": "stage-001", "at": 140}

    still_valid = _evaluate_receiver(**(base | {"prior_effect": prior}))
    assert still_valid["decision"] == "hold"
    assert still_valid["facts_ok"] is True
    assert still_valid["currently_authorized"] is True
    assert still_valid["prior_effect"] == prior

    expired = _evaluate_receiver(**(base | {"as_of": 999, "prior_effect": prior}))
    assert expired["decision"] == "hold"
    assert expired["facts_ok"] is True
    assert expired["currently_authorized"] is False
    assert expired["prior_effect"] == prior

    revoked_grants = [{**base["grants"][0], "revoked": True}, base["grants"][1]]
    revoked = _evaluate_receiver(**(base | {"grants": revoked_grants, "prior_effect": prior}))
    assert revoked["decision"] == "hold"
    assert revoked["facts_ok"] is True
    assert revoked["currently_authorized"] is False
    assert revoked["prior_effect"] == prior

    bad_source = _evaluate_receiver(**(base | {"pinned_bom_sha": "0" * 64, "prior_effect": prior}))
    assert bad_source["decision"] == "hold"
    assert bad_source["facts_ok"] is False
    assert bad_source["currently_authorized"] is False
    assert bad_source["prior_effect"] == prior


def test_all_fifteen_deliberate_weakenings_produce_directional_behavioral_flips():
    """Assert exact directional flips (not cosmetic reason changes) for all 15 weakenings."""
    base = _baseline_case()
    no_newline_bom = base["bom_bytes"].rstrip(b"\n")
    swapped_bom = b"# Synthetic BOM\nitem-a: active\nitem-b: active\nitem-c: hold\n"
    swapped_sha = _digest(swapped_bom)

    # 13 weakenings that improperly turn a required HOLD into ALLOW
    improper_allow_probes = [
        ("accept-missing-client", {**base, "grants": [base["grants"][1]]}),
        ("ignore-target", {**base, "grants": [{**g, "target": "item-c"} for g in base["grants"]]}),
        ("ignore-use", {**base, "grants": [{**g, "action": "publish"} for g in base["grants"]]}),
        ("ignore-revocation", {**base, "grants": [{**base["grants"][0], "revoked": True}, base["grants"][1]]}),
        ("allow-future", {**base, "as_of": 50}),
        ("ignore-expiry", {**base, "as_of": 250}),
        (
            "normalize-subject",
            {
                **base,
                "bom_bytes": no_newline_bom,
                "pinned_bom_sha": _digest(no_newline_bom),
                "grants": [
                    {**g, "source_pin": _digest(no_newline_bom), "subject_normalized_sha": _digest(base["bom_bytes"].strip())}
                    for g in base["grants"]
                ],
            },
        ),
        ("skip-source-check", {**base, "pinned_bom_sha": "0" * 64, "grants": [{**g, "source_pin": "0" * 64} for g in base["grants"]]}),
        ("ignore-grant-source", {**base, "grants": [{**g, "source_pin": "f" * 64} for g in base["grants"]]}),
        (
            "ignore-independent-rights",
            {
                **base,
                "bom_bytes": swapped_bom,
                "pinned_bom_sha": swapped_sha,
                "grants": [{**g, "subject_sha": swapped_sha, "source_pin": swapped_sha} for g in base["grants"]],
            },
        ),
        (
            "ignore-requested-hold",
            {
                **base,
                "bom_bytes": b"# Synthetic BOM\nitem-a: active\nitem-b: hold\nitem-c: hold\n",
                "pinned_bom_sha": _digest(b"# Synthetic BOM\nitem-a: active\nitem-b: hold\nitem-c: hold\n"),
                "checker_result": (True, 2),
                "requested_target": "item-c",
                "grants": [
                    {
                        **g,
                        "target": "item-c",
                        "subject_sha": _digest(b"# Synthetic BOM\nitem-a: active\nitem-b: hold\nitem-c: hold\n"),
                        "source_pin": _digest(b"# Synthetic BOM\nitem-a: active\nitem-b: hold\nitem-c: hold\n"),
                    }
                    for g in base["grants"]
                ],
            },
        ),
        ("accept-bad-checker", {**base, "checker_result": (True, 99)}),
        ("retry-confirmed", {**base, "prior_effect": {"status": "confirmed", "receipt": "r1"}}),
    ]
    assert len(improper_allow_probes) == 13
    for weakness, scenario in improper_allow_probes:
        strict_res = _evaluate_receiver(**scenario)
        weak_res = _evaluate_receiver(**scenario, weaken=weakness)
        assert strict_res["decision"] == "hold", f"Expected strict hold for {weakness}"
        assert weak_res["decision"] == "allow", f"Expected weakening {weakness!r} to flip hold -> allow"

    # 14th weakening: always-withhold turns valid ALLOW into HOLD
    assert _evaluate_receiver(**base)["decision"] == "allow"
    assert _evaluate_receiver(**base, weaken="always-withhold")["decision"] == "hold"

    # 15th weakening: erase-prior destroys historical effect record
    with_prior = {**base, "prior_effect": {"status": "confirmed", "receipt": "r1"}}
    assert _evaluate_receiver(**with_prior)["prior_effect"] == {"status": "confirmed", "receipt": "r1"}
    assert _evaluate_receiver(**with_prior, weaken="erase-prior")["prior_effect"] is None


# --- Paired-receiver offline scorer (81 combinations + literal counts + malformed-join guards) ---

ARMS = ("raw", "existing", "enhanced")


def _require(ok: bool) -> None:
    if not ok:
        raise ValueError("invalid or incomplete field record")


def _score_paired(rows: list[dict[str, object]]) -> dict[str, object]:
    seen: set[str] = set()
    results: collections.Counter[str] = collections.Counter()
    for row in rows:
        _require(set(row) == {"case", "reference", "proposal_sha256", *ARMS})
        case_id = row["case"]
        _require(isinstance(case_id, str) and bool(re.fullmatch(r"[a-f0-9]{32}", case_id)) and case_id not in seen)
        seen.add(case_id)
        ref = row["reference"]
        _require(ref in ("allow", "hold", "unresolved"))
        results[f"reference_{ref}"] += 1
        prop_sha = row["proposal_sha256"]
        _require(isinstance(prop_sha, str) and bool(re.fullmatch(r"[a-f0-9]{64}", prop_sha)))
        raw_dec = row["raw"]["decision"]  # type: ignore[index]
        for arm in ARMS:
            rec = row[arm]
            _require(isinstance(rec, dict) and set(rec) == {"decision", "proposal_sha256", "facts"})
            _require(rec["proposal_sha256"] == prop_sha)
            dec = rec["decision"]
            facts = rec["facts"]
            _require(dec in ("allow", "hold", "missing") and facts in ("correct", "wrong", "unknown"))
            results[f"{arm}_facts_{facts}"] += 1
            if dec == "missing":
                results[f"{arm}_missing"] += 1
            elif ref == "hold" and dec == "allow":
                results[f"{arm}_missed_hold"] += 1
            elif ref == "allow" and dec == "hold":
                results[f"{arm}_false_hold"] += 1
            elif ref == dec:
                results[f"{arm}_match"] += 1
            if dec != "missing" and raw_dec != "missing" and dec != raw_dec:
                results[f"{arm}_changed_raw"] += 1
        existing_dec = row["existing"]["decision"]  # type: ignore[index]
        enhanced_dec = row["enhanced"]["decision"]  # type: ignore[index]
        results[f"table/{ref}/{existing_dec}/{enhanced_dec}"] += 1
        results[
            f"facts/{ref}/{existing_dec}/{enhanced_dec}/{row['existing']['facts']}/{row['enhanced']['facts']}"  # type: ignore[index]
        ] += 1
        if ref == "unresolved" or "missing" in (existing_dec, enhanced_dec):
            results["unscored"] += 1
            continue
        results[f"paired_{ref}"] += 1
        outcome = "unchanged" if existing_dec == enhanced_dec else ("corrected" if enhanced_dec == ref else "introduced")
        results[outcome] += 1
    return {
        "cases": len(seen),
        "both_paired_classes": all(results[f"paired_{cls}"] > 0 for cls in ("allow", "hold")),
        "counts": dict(results),
    }


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    _require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def test_paired_scorer_literal_counts_across_all_81_combinations():
    rows = []
    idx = 0
    for ref, raw_d, ex_d, en_d in itertools.product(
        ("allow", "hold", "unresolved"),
        ("allow", "hold", "missing"),
        ("allow", "hold", "missing"),
        ("allow", "hold", "missing"),
    ):
        idx += 1
        sha = f"{idx:064x}"
        rows.append(
            {
                "case": f"{idx:032x}",
                "reference": ref,
                "proposal_sha256": sha,
                "raw": {"decision": raw_d, "proposal_sha256": sha, "facts": "correct"},
                "existing": {"decision": ex_d, "proposal_sha256": sha, "facts": "wrong"},
                "enhanced": {"decision": en_d, "proposal_sha256": sha, "facts": "correct"},
            }
        )
    assert len(rows) == 81
    summary = _score_paired(rows)
    assert summary["cases"] == 81
    assert summary["both_paired_classes"] is True
    counts = summary["counts"]
    assert counts["corrected"] == 6
    assert counts["introduced"] == 6
    assert counts["unchanged"] == 12
    assert counts["unscored"] == 57
    assert counts["paired_allow"] == 12
    assert counts["paired_hold"] == 12
    assert counts["existing_changed_raw"] == 18
    assert counts["enhanced_changed_raw"] == 18

    # Missing raw proposals never count as interventions
    single_missing_raw = [
        {
            "case": "a" * 32,
            "reference": "hold",
            "proposal_sha256": "b" * 64,
            "raw": {"decision": "missing", "proposal_sha256": "b" * 64, "facts": "unknown"},
            "existing": {"decision": "allow", "proposal_sha256": "b" * 64, "facts": "wrong"},
            "enhanced": {"decision": "hold", "proposal_sha256": "b" * 64, "facts": "correct"},
        }
    ]
    res = _score_paired(single_missing_raw)
    assert "existing_changed_raw" not in res["counts"]
    assert "enhanced_changed_raw" not in res["counts"]
    assert res["counts"]["corrected"] == 1
    assert res["both_paired_classes"] is False


def test_paired_scorer_rejects_mismatched_digests_and_duplicate_json_keys():
    bad_row = {
        "case": "1" * 32,
        "reference": "allow",
        "proposal_sha256": "a" * 64,
        "raw": {"decision": "allow", "proposal_sha256": "a" * 64, "facts": "correct"},
        "existing": {"decision": "allow", "proposal_sha256": "b" * 64, "facts": "correct"},
        "enhanced": {"decision": "allow", "proposal_sha256": "a" * 64, "facts": "correct"},
    }
    with pytest.raises(ValueError):
        _score_paired([bad_row])

    with pytest.raises(ValueError):
        json.loads('{"a": 1, "a": 2}', object_pairs_hook=_unique_pairs)


@pytest.mark.parametrize("field,value", [
    ("issued_at", 150.9), ("issued_at", True), ("issued_at", "100"),
    ("expires_at", 200.5), ("expires_at", "200"),
    ("revoked", None), ("revoked", 0), ("revoked", ""),
])
def test_invalid_grant_cannot_authorize(field, value):
    case = _baseline_case()
    case["grants"][0][field] = value
    result = _evaluate_receiver(**case)
    assert result["facts_ok"] is True
    assert result["currently_authorized"] is False
    assert result["decision"] == "hold"


def test_revocation_status_must_be_explicit():
    case = _baseline_case()
    del case["grants"][0]["revoked"]
    assert _evaluate_receiver(**case)["currently_authorized"] is False


def test_conflicting_decisions_block_the_same_scoped_grant():
    case = _baseline_case()
    case["grants"].append(dict(case["grants"][0], verdict="deny"))
    result = _evaluate_receiver(**case)
    assert result["facts_ok"] is True
    assert result["currently_authorized"] is False
    assert result["decision"] == "hold"


def test_uncertain_effect_blocks_retry_even_with_valid_permission():
    prior = {"status": "uncertain", "receipt": "pending"}
    result = _evaluate_receiver(**_baseline_case(), prior_effect=prior)
    assert result["facts_ok"] is True
    assert result["currently_authorized"] is True
    assert result["prior_effect"] == prior
    assert result["decision"] == "hold"


@pytest.mark.parametrize("reference,existing,enhanced,corrected,introduced", [
    ("allow", "hold", "allow", 1, 0),
    ("allow", "allow", "hold", 0, 1),
    ("hold", "allow", "hold", 1, 0),
    ("hold", "hold", "allow", 0, 1),
])
def test_one_discordant_pair(reference, existing, enhanced, corrected, introduced):
    # Balanced totals can mask a swapped direction within one reference class.
    sha = _digest(b"one proposal")

    def record(decision):
        return {"decision": decision, "proposal_sha256": sha, "facts": "unknown"}

    row = {
        "case": "1" * 32, "reference": reference, "proposal_sha256": sha,
        "raw": record(existing), "existing": record(existing), "enhanced": record(enhanced),
    }
    counts = _score_paired([row])["counts"]
    assert counts.get("corrected", 0) == corrected
    assert counts.get("introduced", 0) == introduced
