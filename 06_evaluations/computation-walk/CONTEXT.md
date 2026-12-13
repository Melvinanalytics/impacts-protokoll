# Computation walk

Optional synthetic examples. Arithmetic and evidence checks confer no permission. For a bound Capability invocation see the [cold walk](../cold-walk/CONTEXT.md). For checking the actual recipient copy see the [offer walk](../offer-walk/CONTEXT.md).

| Question | Authority and check |
|---|---|
| Which resource limits volume? | [Contract](formeln.md), [snapshot](scenario.json), [calculator](run.py) and [tests](../../tests/test_computation_walk.py). The baseline yields demand 120, capacity 80 in production and 120 in review, modeled volume 80 and a conditional monthly result of 12,000 CU. |
| Does the revised calculation still reproduce a closed result? | [Replay](replay.py) and the [retained evidence](#closed-deterministic-attempt-replay). |

Run from the repository root with Python 3.11 or later.

```bash
python3 06_evaluations/computation-walk/run.py 06_evaluations/computation-walk/scenario.json
python3 06_evaluations/computation-walk/replay.py
python3 -m pytest -q tests/test_computation_walk.py
```

## Closed deterministic attempt replay

The [closed record](closed-attempt.json) names the original rule as `run.py`. Its [original bytes](recorded-rule.py.txt) are inert evidence. Replay checks them, the input and the [frozen output](recorded-results.json). It runs the current calculator or an explicitly trusted Python program supplied with `--candidate PATH`. Execution is unsandboxed. Never take the program from the record.

The output covers every calculation result. The CLI envelope, including runtime details, falls outside that contract. A match establishes byte equality on this input. The unsigned fixture cannot authenticate the record or identify who ran the original code. For actual cases use the [attempt's file references](../../02_protocol/binding.md#snapshot-and-provenance).
