#!/usr/bin/env python3
"""Compare trusted code with one closed synthetic calculation. Evidence never selects code."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from run import read_json

HOME = Path(__file__).resolve().parent


def digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def result_bytes(results: dict) -> bytes:
    """The step output is canonical calculation results, excluding CLI runtime metadata."""
    return (json.dumps(results, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def replay(candidate: Path) -> dict:
    record = read_json((HOME / "closed-attempt.json").read_bytes())
    if record["status"] != "abgeschlossen" or record["selected_route"] != "end:calculated":
        raise ValueError("record is not the closed calculation attempt")
    for key, name in (("input", "scenario.json"), ("rule", "run.py"), ("output", "recorded-results.json")):
        ref = record[key]
        evidence = HOME / ("recorded-rule.py.txt" if key == "rule" else name)
        if ref["path"] != name or digest(evidence.read_bytes()) != ref["sha256"]:
            raise ValueError(f"recorded {key} digest mismatch")
    snapshot = HOME / "scenario.json"
    rule_digest = digest(candidate.read_bytes())
    process = subprocess.run([sys.executable, str(candidate.resolve()), str(snapshot)],
                             capture_output=True, timeout=10, check=True)
    report = read_json(process.stdout)
    for key, path, expected in (("input_digest", snapshot, record["input"]["sha256"]),
                                ("local_rule_file_digest", candidate, rule_digest)):
        if report[key] != expected or digest(path.read_bytes()) != expected:
            raise ValueError(f"candidate {key} mismatch")
    actual = digest(result_bytes(report["results"]))
    if actual != record["output"]["sha256"]:
        raise ValueError("replayed output digest differs from closed attempt")
    return {"match": True, "output_digest": actual,
            "candidate_rule_digest": rule_digest,
            "recorded_rule_digest": record["rule"]["sha256"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=HOME / "run.py",
                        help="Trusted local Python program with run.py's CLI contract. Execution is not sandboxed.")
    args = parser.parse_args()
    try:
        print(json.dumps(replay(candidate=args.candidate), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError, subprocess.SubprocessError) as error:
        print(f"Replay failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
