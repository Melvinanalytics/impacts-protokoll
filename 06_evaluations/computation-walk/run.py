#!/usr/bin/env python3
"""Bounded synthetic scenario arithmetic. No DSL, effects, CRM or Core extension."""
from __future__ import annotations

import argparse
from datetime import datetime
from decimal import Context, Decimal, DecimalException
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import sys


STATUSES = ("verified", "reported", "hypothesis", "open")
DISPLAY_DIGITS = 28
ASSUMPTIONS = {"same_window", "comparable_cases", "non_overlapping_pools", "constraints_included"}


def blocked(path, reason, question):
    return {"value": None, "inputs": [path], "blockers": [{"input": path, "reason": reason, "question": question}]}


def parameter(group, key, prefix, unit, question, *, positive=False, share=False):
    path = f"{prefix}.{key}"
    entry = group.get(key)
    if not isinstance(entry, dict):
        return blocked(path, "missing parameter", question)
    if set(entry) != {"value", "unit", "status", "origin"}:
        return blocked(path, "expected value, unit, status and origin only", question)
    value = entry["value"]
    if value is None or entry["status"] == "open":
        return blocked(path, "missing or explicitly open input", question)
    if entry["status"] not in STATUSES or not isinstance(entry["origin"], str) or not entry["origin"].strip():
        return blocked(path, "unusable evidence declaration", question)
    if entry["unit"] != unit:
        return blocked(path, f"expected unit {unit}; no implicit conversion", question)
    try:
        if isinstance(value, bool) or not isinstance(value, (int, Decimal, str)):
            raise ValueError("finite number required")
        number = Decimal(value)
        if not number.is_finite() or (number and abs(number.adjusted()) > 999):
            raise ValueError("expected finite decimal with adjusted exponent in [-999,999]")
        if number < 0 or (positive and number == 0) or (share and number > 1):
            raise ValueError("number outside supported domain")
    except (DecimalException, ValueError) as exc:
        return blocked(path, str(exc), question)
    return {"value": Fraction(number), "blockers": [], "inputs": [path]}


def calculate(arguments, operation, unit):
    blockers = []
    for argument in arguments:
        for item in argument["blockers"]:
            if item not in blockers:
                blockers.append(item)
    return {
        "value": None if blockers else operation(*(item["value"] for item in arguments)),
        "unit": unit,
        "blockers": blockers,
        "inputs": sorted({name for item in arguments for name in item.get("inputs", [])}),
    }


def fields(value, permitted, name):
    if not isinstance(value, dict) or set(value) - permitted:
        raise ValueError(f"{name}: expected object with only {sorted(permitted)}")


def read_json(payload):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON key")
        return result

    def reject(token):
        raise ValueError(f"invalid JSON number: {token}")

    return json.loads(payload, parse_float=Decimal, parse_constant=reject, object_pairs_hook=unique)


def evaluate(data):
    fields(data, {"kind", "subject", "window", "as_of", "assumptions", "demand", "resources", "economics"}, "snapshot")
    if data.get("kind") != "scenario":
        raise ValueError("This example accepts scenarios only, not observed effects")
    for key in ("subject", "window", "as_of"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"{key}: non-empty binding required")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:[0-5]\d)",
                        data["as_of"], re.ASCII):
        raise ValueError("as_of: timestamp with Z or ±HH:MM offset required")
    datetime.fromisoformat(data["as_of"])
    assumptions = data.get("assumptions", {})
    fields(assumptions, ASSUMPTIONS, "assumptions")
    constraints = [blocked(f"assumptions.{key}", "not confirmed for this scenario", f"Does {key} hold within this subject and window?")
                   for key in sorted(ASSUMPTIONS) if assumptions.get(key) is not True]
    result = {}
    if "demand" in data:
        demand = data["demand"]
        fields(demand, {"buyers", "reach", "conversion", "frequency"}, "demand")
        params = [parameter(demand, name, "demand", unit, question, share=name in {"reach", "conversion"}) for name, unit, question in (
            ("buyers", "buyer", "How many distinct eligible buyers exist in this scope?"),
            ("reach", "share", "What share of distinct eligible buyers is reached?"),
            ("conversion", "share", "What share of reached buyers purchases?"),
            ("frequency", "case/buyer/window", "How many cases does each purchasing buyer generate in this window?"),
        )]
        result["demand"] = calculate(params, lambda n, r, c, f: n * r * c * f, "case/window")
    resources = data.get("resources")
    if not isinstance(resources, dict) or not resources:
        raise ValueError("resources: at least one explicitly named pool required")
    for name, resource in resources.items():
        if not name.strip():
            raise ValueError("resource name must be non-empty")
        fields(resource, {"hours", "effort"}, f"resources.{name}")
        hours = parameter(resource, "hours", f"resources.{name}", "staff_hour/window", f"How many usable hours does {name} have in this window?")
        effort = parameter(resource, "effort", f"resources.{name}", "staff_hour/case", f"How much {name} effort does one accepted case consume, including review/rework?", positive=True)
        result[f"capacity:{name}"] = calculate([hours, effort], lambda h, t: h / t, "case/window")
    if "demand" in result:
        bounds = list(result.values())
        result["modeled_volume"] = calculate(bounds + constraints, lambda *values: min(values), "case/window")
        result["modeled_volume"]["inputs"] = sorted(set(result["modeled_volume"]["inputs"]) | {f"assumptions.{key}" for key in ASSUMPTIONS})
    if "economics" in data:
        economics = data["economics"]
        fields(economics, {"price", "variable_cost", "retained_fixed_cost", "incremental_cost"}, "economics")
        params = {name: parameter(economics, name, "economics", unit, question) for name, unit, question in (
            ("price", "CU/case", "What net price applies to this homogeneous case?"),
            ("variable_cost", "CU/case", "Which costs genuinely vary with an additional case?"),
            ("retained_fixed_cost", "CU/window", "Which fixed costs, including retained payroll, remain in this window?"),
            ("incremental_cost", "CU/window", "What complete additional operating cost does this intervention incur in this window?"),
        )}
        result["unit_contribution"] = calculate([params["price"], params["variable_cost"]], lambda p, v: p - v, "CU/case")
        volume = result.get("modeled_volume", blocked("demand", "no demand model supplied", "What demand bound applies?"))
        result["operating_result"] = calculate([volume, result["unit_contribution"], params["retained_fixed_cost"], params["incremental_cost"]], lambda q, m, f, c: q * m - f - c, "CU/window")
    display = Context(prec=DISPLAY_DIGITS)
    for item in result.values():
        value = item["value"]
        if value is not None:
            text = format(display.divide(value.numerator, value.denominator), "f")
            item["value"] = text.rstrip("0").rstrip(".") if "." in text else text
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    try:
        payload = args.snapshot.read_bytes()
        data = read_json(payload)
        results = evaluate(data)
        output = {
            "interpretation": "conditional scenario; no observed impact or authorization",
            "subject": data["subject"], "window": data["window"], "as_of": data["as_of"],
            "input_digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
            "local_rule_file_digest": "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "runtime": {"python": sys.version.split()[0], "display_precision": DISPLAY_DIGITS},
            "results": results,
            "evidence": data,
        }
        print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2, default=str, allow_nan=False))
        return 0
    except (OSError, ValueError, TypeError, DecimalException) as exc:
        print(f"Cannot evaluate snapshot: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
