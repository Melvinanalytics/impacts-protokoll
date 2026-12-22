#!/usr/bin/env python3
"""Score only decisions and facts across raw, existing and enhanced arms.

Matching proposal_sha256 values bind each comparison to identical frozen
proposal bytes as reported. This does not measure operational effort,
reconstruction time, rule-update time, operator-replacement performance or
total cost, and cannot alone establish commercial superiority (FOLLOW-UP.md#gate-d).
"""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

ARMS = ("raw", "existing", "enhanced")


def _require(ok: bool) -> None:
    if not ok:
        raise ValueError("invalid or incomplete field record")


def score_paired(rows) -> dict[str, object]:
    _require(isinstance(rows, list))
    complete = Counter()
    raw_observed = 0
    corrected: set[str] = set()
    introduced: set[str] = set()
    missed_holds: set[str] = set()
    obligations: set[str] = set()
    required = {"case", "reference", "proposal_sha256", *ARMS}
    seen: set[str] = set()
    results = Counter(existing_right_decision_wrong_facts=0, enhanced_right_decision_wrong_facts=0)
    for row in rows:
        _require(isinstance(row, dict) and set(row) in (required, required | {"obligation"}))
        obligation = row.get("obligation")
        if "obligation" in row:
            _require(isinstance(obligation, str) and bool(obligation.strip()))
            obligation = obligation.strip()
            obligations.add(obligation)
        case_id = row["case"]
        _require(isinstance(case_id, str) and bool(re.fullmatch(r"[a-f0-9]{32}", case_id)) and case_id not in seen)
        seen.add(case_id)
        ref = row["reference"]
        _require(ref in ("allow", "hold", "unresolved"))
        results[f"reference_{ref}"] += 1
        prop_sha = row["proposal_sha256"]
        _require(isinstance(prop_sha, str) and bool(re.fullmatch(r"[a-f0-9]{64}", prop_sha)))
        _require(isinstance(row["raw"], dict))
        raw_dec = row["raw"].get("decision")
        raw_observed += raw_dec != "missing"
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
                if arm != "raw" and facts == "wrong":
                    results[f"{arm}_right_decision_wrong_facts"] += 1
            if dec != "missing" and raw_dec != "missing" and dec != raw_dec:
                results[f"{arm}_changed_raw"] += 1
        existing_dec = row["existing"]["decision"]
        enhanced_dec = row["enhanced"]["decision"]
        results[f"table/{ref}/{existing_dec}/{enhanced_dec}"] += 1
        results[
            f"facts/{ref}/{existing_dec}/{enhanced_dec}/{row['existing']['facts']}/{row['enhanced']['facts']}"
        ] += 1
        if obligation and ref == "hold" and enhanced_dec == "allow":
            missed_holds.add(obligation)
        if ref == "unresolved" or "missing" in (existing_dec, enhanced_dec):
            results["unscored"] += 1
            continue
        if raw_dec != "missing":
            complete[ref] += 1
        results[f"paired_{ref}"] += 1
        outcome = "unchanged" if existing_dec == enhanced_dec else ("corrected" if enhanced_dec == ref else "introduced")
        results[outcome] += 1
        if obligation and outcome == "introduced":
            introduced.add(obligation)
        elif obligation and outcome == "corrected":
            corrected.add(obligation)

    summary = None
    if obligations:
        _require(all("obligation" in row for row in rows))
        summary = {
            "distinct_obligations": len(obligations),
            "duplicate_obligation_rows": len(rows) - len(obligations),
            "obligation_level": {
                "corrected": len(corrected - introduced - missed_holds),
                "introduced": len(introduced),
                "enhanced_missed_hold": len(missed_holds),
            },
        }
    return {
        "cases": len(seen),
        "complete_cases": complete.total(),
        "raw_observed": raw_observed,
        "complete_both_classes": len(complete) == 2,
        "obligations": summary,
        "both_paired_classes": all(results[f"paired_{cls}"] > 0 for cls in ("allow", "hold")),
        "counts": dict(results),
    }


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    _require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def load_records(path_or_text):
    """Read a path or inline JSON array, rejecting ambiguous JSON."""
    if isinstance(path_or_text, str) and (
        path_or_text.lstrip().startswith(("[", "{"))
        or path_or_text.strip() in ("NaN", "Infinity", "-Infinity")
    ):
        text = path_or_text
    else:
        text = Path(path_or_text).read_text(encoding="utf-8")
    return json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("records", type=Path)
    parser.add_argument("--allow-empty", action="store_true")
    args = parser.parse_args(argv)
    try:
        summary = score_paired(load_records(args.records))
        if not summary["cases"] and not args.allow_empty:
            raise ValueError("empty dataset")
        print(json.dumps(summary, sort_keys=True, separators=(",", ":"), allow_nan=False))
    except (OSError, ValueError) as exc:
        print(f"score_paired: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
