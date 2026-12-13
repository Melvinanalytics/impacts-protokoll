#!/usr/bin/env python3
"""Compare finite choices using only a local model and explicitly supplied cases."""
from __future__ import annotations

import argparse
import hashlib
from itertools import islice, product
import json
from math import prod
from pathlib import Path

PARTITION_LIMIT = 200_000
EXAMPLES = 5


def _name(value):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"expected a nonempty name or reference, got {value!r}")
    return value


def _values(data, choices=None):
    if not isinstance(data, dict) or not data:
        raise ValueError("expected at least one named choice")
    out = {}
    for key, values in data.items():
        _name(key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"{key} needs a nonempty list of options")
        options = frozenset(_name(v) for v in values)
        if len(options) != len(values):
            raise ValueError(f"{key} has repeated options")
        if choices is not None and not options <= choices.get(key, set()):
            raise ValueError(f"unknown choice or option in {key}: {values!r}")
        out[key] = options
    return dict(sorted(out.items()))


_COUNT = object()


def _prepare(model, restrictions, assume):
    if not isinstance(model, dict) or set(model) - {"id", "version", "choices", "exclusions"}:
        raise ValueError("expected id, version, choices and optional exclusions")
    version = model.get("version")
    if type(version) is not int or version < 1:
        raise ValueError("version must be a positive integer")
    choices = _values(model.get("choices"))
    if not isinstance(assume, (list, tuple)) or len({_name(i) for i in assume}) != len(assume):
        raise ValueError("assume must list distinct identifiers")
    evidence, rows, deferred = {}, {}, []
    for forbid, records in ((True, model.get("exclusions", [])), (False, restrictions)):
        if not isinstance(records, (list, tuple)):
            raise ValueError("exclusions and restrictions must be arrays")
        for record in records:
            if not isinstance(record, dict) or set(record) != {"id", "status", "source", "values"}:
                raise ValueError("each rule needs id, status, source and values")
            key, label = _name(record["id"]), record["status"]
            if key in rows or label not in ("verified", "reported", "hypothesis", "open"):
                raise ValueError(f"{key} needs a unique id and an evidence label")
            evidence[key] = {"status": label, "source": _name(record["source"])}
            rows[key] = forbid, _values(record["values"], choices)
            if label != "verified" and key not in assume:
                deferred.append(key)
    if any(evidence.get(key, {}).get("status") not in ("reported", "hypothesis") for key in assume):
        raise ValueError("assume may name only reported or hypothetical rows")
    inputs = {"id": _name(model.get("id")), "version": version, "evidence": evidence,
              "deferred": deferred, "assumed": sorted(assume)}
    return choices, rows, inputs


def _check(choice, choices, rows, inputs):
    if not isinstance(choice, dict) or choice.keys() != choices.keys() or not all(
        isinstance(v, str) and v in choices[k] for k, v in choice.items()
    ):
        raise ValueError("supply exactly one known option per choice")
    blocked, gaps = {}, {}
    deferred = set(inputs["deferred"])
    for key, (forbid, pattern) in rows.items():
        matches = all(choice[k] in options for k, options in pattern.items())
        if matches == forbid:
            target = gaps if key in deferred else blocked
            target[key] = inputs["evidence"][key]
    return {"choice": choice.copy(), "blocked_by": blocked, "conditions": gaps,
            "assumed": {key: inputs["evidence"][key] for key in inputs["assumed"]},
            "status": "blocked" if blocked else "conditional" if gaps else "admissible"}


def _components(allowed, rules):
    """Only choices in the same forbidden pattern need to be counted together."""
    parent = {d: d for d in allowed}

    def root(d):
        while parent[d] != d:
            parent[d] = parent[parent[d]]
            d = parent[d]
        return d

    for pattern in rules.values():
        anchor = root(next(iter(pattern)))
        for d in pattern:
            parent[root(d)] = anchor
    groups = {}
    for d, values in allowed.items():
        groups.setdefault(root(d), ({}, {}))[0][d] = values
    for name, pattern in rules.items():
        groups[root(next(iter(pattern)))][1][name] = pattern
    return groups.values()


def _subtract(box, pattern):
    """Keep disjoint remainders, split at the first differing choice."""
    if any(box[k].isdisjoint(values) for k, values in pattern.items()):
        yield box
        return
    for k, values in pattern.items():
        if outside := box[k] - values:
            yield {**box, k: outside}
            box = {**box, k: box[k] & values}


def _count(box, rules, budget):
    total, examples = 0, []
    stack = [iter([box])]
    while stack:
        region = next(stack[-1], None)
        if region is None:
            stack.pop()
            continue
        if next(budget, None) is None:
            return None, examples
        index = len(stack) - 1
        if index < len(rules):
            stack.append(_subtract(region, rules[index]))
            continue
        total += prod(map(len, region.values()))
        if len(examples) < EXAMPLES:
            rows = product(*(sorted(values) for values in region.values()))
            examples.extend(dict(zip(region, row)) for row in islice(rows, EXAMPLES - len(examples)))
    return total, examples


def _measure(allowed, rows, deferred):
    empty = {"exact_count": 0, "feasible": False, "limited": False, "examples": []}
    rules = {}
    for key, (forbid, pattern) in rows.items():
        if key in deferred:
            continue
        if forbid:
            rules[key] = pattern
        else:
            for k, values in pattern.items():
                allowed[k] &= values
    # Resolve contradictions and single-choice bans before spending any search budget.
    pending = {}
    for key in sorted(rules, key=lambda k: (len(rules[k]), k)):
        pattern = {k: v for k, v in rules[key].items() if not allowed[k] <= v}
        if not pattern:
            return empty
        if len(pattern) == 1:
            (k, values), = pattern.items()
            allowed[k] -= values
        else:
            pending[key] = pattern
    if not all(allowed.values()):
        return empty
    budget = iter(range(PARTITION_LIMIT))
    parts = [_count(box, list(group.values()), budget) for box, group in _components(allowed, pending)]
    totals = [n for n, _ in parts]
    if 0 in totals:
        return empty
    samples = islice(product(*(examples for _, examples in parts)), EXAMPLES)
    examples = [{k: v for row in sample for k, v in row.items()} for sample in samples]
    return {"exact_count": None if None in totals else prod(totals), "limited": None in totals,
            "feasible": True if examples else None, "examples": examples}


def _conflict(choices, rows, deferred):
    """Remove dispensable active rules. Never claim irreducibility after an inconclusive trial."""
    core = [key for key in rows if key not in deferred]
    for key in core.copy():
        trial = set(core) - {key}
        result = _measure(dict(choices), {k: rows[k] for k in trial}, set())
        if result["feasible"] is None:
            return None
        if not result["feasible"]:
            core.remove(key)
    return core


def run_oracle(model, *, restrictions=(), assume=(), choice=_COUNT):
    """Check a complete proposal directly. Count only when no proposal is supplied."""
    try:
        choices, rows, inputs = _prepare(model, restrictions, assume)
        if choice is _COUNT:
            inputs["partition_limit"] = PARTITION_LIMIT
            result = _measure(dict(choices), rows, set(inputs["deferred"]))
            if result["exact_count"] == 0:
                result["unsat_core"] = _conflict(choices, rows, set(inputs["deferred"]))
        else:
            result = _check(choice, choices, rows, inputs)
        payload = json.dumps([model, restrictions, inputs["assumed"], result.get("choice")],
                             sort_keys=True, separators=(",", ":"), allow_nan=False)
        inputs["fingerprint"] = "sha256:" + hashlib.sha256(payload.encode()).hexdigest()
    except (TypeError, ValueError) as exc:
        return {"status": "validation_failed", "failures": [str(exc)]}
    inputs["rule_sha256"] = "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return {"status": "ok", "inputs": inputs, "decision": result}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


class _OneFile(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} accepts only one file")
        setattr(namespace, self.dest, values)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for role in ("contract", "restrictions", "choice", "out"):
        parser.add_argument("--" + role, type=Path, action=_OneFile, required=role == "contract")
    parser.add_argument("--assume", action="append", default=[], metavar="ID")
    args = parser.parse_args()

    def read(path):
        if path is None:
            return []
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)

    try:
        result = run_oracle(read(args.contract), restrictions=read(args.restrictions),
                            choice=read(args.choice) if args.choice else _COUNT, assume=args.assume)
        text = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
        if result["status"] == "ok" and args.out:
            with args.out.open("x", encoding="utf-8") as output:
                output.write(text + "\n")
        else:
            print(text)
        return 0 if result["status"] == "ok" else 1
    except (ValueError, OSError, RecursionError) as exc:
        print(json.dumps({"status": "validation_failed", "failures": [str(exc)]}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
