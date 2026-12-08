#!/usr/bin/env python3
"""Deterministic synthetic calculation owned by this Capability tree."""

import argparse
import json
from pathlib import Path


OPERATION = "vollstaendigkeitsgrad-berechnen"
SENTINEL = "vollstaendigkeitsgrad-v1"


def calculate(rules: str, record: str) -> dict:
    rules = rules.lstrip("\ufeff")
    record = record.lstrip("\ufeff")
    required: list[str] = []
    for line in rules.splitlines():
        if line.startswith("Pflichtfelder:"):
            for item in line.partition(":")[2].split(","):
                cleaned = item.strip().rstrip(".")
                if cleaned and cleaned not in required:
                    required.append(cleaned)
    if not required:
        raise ValueError("Keine Pflichtfelder in der Regel")

    values: dict[str, str] = {}
    for line in record.splitlines():
        name, separator, value = line.partition(":")
        if separator:
            key = name.strip()
            val = value.strip()
            if key in values and values[key] != val:
                raise ValueError(f"Widersprüchliche doppelte Angabe für Feld: {key}")
            values[key] = val

    present = [name for name in required if values.get(name)]
    missing = [name for name in required if not values.get(name)]
    percent = round(len(present) / len(required) * 100)
    if not 0 <= percent <= 100 or len(present) > len(required):
        raise ValueError("Prüfung des Rechenergebnisses fehlgeschlagen")
    return {
        "operation": OPERATION,
        "sentinel": SENTINEL,
        "required": required,
        "present": present,
        "missing": missing,
        "percent": percent,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True)
    args = parser.parse_args()
    result = calculate(
        args.rules.read_text(encoding="utf-8-sig"),
        args.record.read_text(encoding="utf-8-sig"),
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
