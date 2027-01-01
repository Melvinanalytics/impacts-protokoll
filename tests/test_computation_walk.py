"""Synthetic arithmetic and dependency tests through the example's public CLI."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


EXAMPLE = Path(__file__).resolve().parents[1] / "06_evaluations/computation-walk"


def snapshot():
    return json.loads((EXAMPLE / "scenario.json").read_text())


def run(tmp_path, data):
    path = tmp_path / "input.json"
    payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(payload)
    result = subprocess.run([sys.executable, str(EXAMPLE / "run.py"), str(path)], capture_output=True, text=True, timeout=10)
    assert "Traceback" not in result.stderr
    assert path.read_bytes() == payload
    return result, payload


def evaluate(tmp_path, data):
    process, payload = run(tmp_path, data)
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    assert result["input_digest"] == "sha256:" + hashlib.sha256(payload).hexdigest()
    assert result["interpretation"] == "conditional scenario; no observed impact or authorization"
    return result["results"]


@pytest.mark.parametrize("production_effort,reach,review_hours,extra,volume,profit", [
    (2, .5, 120, 0, "80", "12000"),
    (1, .5, 120, 2000, "120", "26000"),
    (1, .75, 120, 3000, "120", "25000"),
    (1, .75, 160, 3000, "160", "41000"),
    (2, .25, 120, 0, "60", "4000"),
    (1, .25, 120, 2000, "60", "2000"),
])
def test_complete_scenario_recomputes_system_result(tmp_path, production_effort, reach, review_hours, extra, volume, profit):
    data = snapshot()
    data["resources"]["production"]["effort"]["value"] = production_effort
    data["resources"]["review"]["hours"]["value"] = review_hours
    data["demand"]["reach"]["value"] = reach
    data["economics"]["incremental_cost"]["value"] = extra
    result = evaluate(tmp_path, data)
    assert result["modeled_volume"]["value"] == volume
    assert result["operating_result"]["value"] == profit


def test_unknown_preserves_independent_results_and_asks_specific_question(tmp_path):
    data = snapshot()
    data["resources"]["review"]["hours"].update(value=None, status="open")
    result = evaluate(tmp_path, data)
    assert result["demand"]["value"] == "120"
    assert result["capacity:production"]["value"] == "80"
    assert result["unit_contribution"]["value"] == "400"
    for key in ("capacity:review", "modeled_volume", "operating_result"):
        assert result[key]["value"] is None
        assert result[key]["blockers"][0]["input"] == "resources.review.hours"
        assert result[key]["blockers"][0]["question"]
        assert "resources.review.hours" in result[key]["inputs"]


def test_zero_is_known_and_not_replaced_by_unknown(tmp_path):
    data = snapshot()
    data["demand"]["reach"]["value"] = 0
    result = evaluate(tmp_path, data)
    assert result["modeled_volume"]["value"] == "0"
    assert result["operating_result"]["value"] == "-20000"


@pytest.mark.parametrize("change", [
    {"value": 0}, {"value": -1}, {"value": True}, {"value": "NaN"},
    {"value": "Infinity"}, {"unit": "minute/case"},
    {"status": "confirmed"}, {"status": []}, {"origin": ""}, {"status": "open"},
])
def test_invalid_effort_blocks_dependent_outputs_not_other_arithmetic(tmp_path, change):
    data = snapshot()
    data["resources"]["production"]["effort"].update(change)
    result = evaluate(tmp_path, data)
    assert result["demand"]["value"] == "120"
    assert result["modeled_volume"]["value"] is None


def test_unconfirmed_model_assumption_blocks_combined_bound(tmp_path):
    data = snapshot()
    data["assumptions"]["non_overlapping_pools"] = False
    result = evaluate(tmp_path, data)
    assert result["capacity:production"]["value"] == "80"
    assert result["modeled_volume"]["value"] is None


def test_successful_result_keeps_its_assumption_dependencies(tmp_path):
    data = snapshot()
    result = evaluate(tmp_path, data)
    required = {f"assumptions.{name}" for name in data["assumptions"]}
    assert required <= set(result["modeled_volume"]["inputs"])
    assert required <= set(result["operating_result"]["inputs"])


def test_capacity_only_does_not_require_a_commercial_funnel(tmp_path):
    data = snapshot()
    del data["demand"]
    del data["economics"]
    result = evaluate(tmp_path, data)
    assert result["capacity:production"]["value"] == "80"
    assert "modeled_volume" not in result
    assert "operating_result" not in result


@pytest.mark.parametrize("field,value", [
    ("kind", "observation"), ("subject", ""), ("window", ""), ("as_of", "2026-09-07"),
    ("as_of", "2026-09-07T01:00:00+00:60"), ("as_of", "2026-09-07T01:00:00+0070"),
])
def test_incomplete_or_mislabelled_snapshot_fails_cleanly(tmp_path, field, value):
    data = snapshot()
    data[field] = value
    result, _ = run(tmp_path, data)
    assert result.returncode != 0
    assert result.stderr.strip()


def test_replay_is_deterministic_and_changed_input_changes_binding(tmp_path):
    data = snapshot()
    first, _ = run(tmp_path, data)
    second, _ = run(tmp_path, data)
    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout
    data["economics"]["price"]["value"] = 510
    third, _ = run(tmp_path, data)
    assert json.loads(first.stdout)["input_digest"] != json.loads(third.stdout)["input_digest"]
    assert json.loads(third.stdout)["results"]["operating_result"]["value"] == "12800"


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", '0, "value": 1'])
def test_non_json_numbers_and_duplicate_keys_never_enter_evidence(tmp_path, token):
    result, _ = run(tmp_path, reach(token))
    assert result.returncode == 2 and result.stderr and not result.stdout


def reach(token):
    data = snapshot()
    data["demand"]["reach"]["value"] = "NUMBER"
    return json.dumps(data).replace('"NUMBER"', token).encode()


def test_numeric_tokens_remain_exact_in_evidence_and_calculation(tmp_path):
    fraction = "0.1111111111111111111111111"
    result, _ = run(tmp_path, reach(fraction))
    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["evidence"]["demand"]["reach"]["value"] == fraction
    assert report["results"]["demand"]["value"] == "26.666666666666666666666664"


@pytest.mark.parametrize("token", ["-1e-500", "1.00000000000000001", "true", "1e-9999999"])
def test_invalid_share_cannot_create_a_demand_result(tmp_path, token):
    result = evaluate(tmp_path, reach(token))
    assert result["demand"]["value"] is None
    assert result["capacity:production"]["value"] == "80"


def test_negative_contribution_is_reported_not_suppressed(tmp_path):
    data = snapshot()
    data["economics"]["price"]["value"] = 50
    result = evaluate(tmp_path, data)
    assert result["unit_contribution"]["value"] == "-50"
    assert result["operating_result"]["value"] == "-24000"


@pytest.mark.parametrize("cost,expected", [(1, "0"), ("0." + "9" * 28 + "5", "0." + "0" * 28 + "5")])
def test_display_precision_cannot_turn_break_even_or_profit_into_loss(tmp_path, cost, expected):
    data = snapshot()
    pool = data["resources"]["production"]
    pool["hours"]["value"], pool["effort"]["value"] = 1, 3
    prices = data["economics"]
    prices["price"]["value"], prices["variable_cost"]["value"] = 3, 0
    prices["retained_fixed_cost"]["value"] = cost
    result = evaluate(tmp_path, data)
    assert result["modeled_volume"]["value"] == "0." + "3" * 28
    assert result["operating_result"]["value"] == expected


def replay(home, *args):
    process = subprocess.run([sys.executable, str(home / "replay.py"), *args], capture_output=True, text=True, timeout=15)
    assert "Traceback" not in process.stderr
    return process


def test_replay_preserves_closed_evidence_across_rule_revisions():
    before = {p.name: p.read_bytes() for p in EXAMPLE.iterdir() if p.is_file()}
    process = replay(EXAMPLE)
    assert process.returncode == 0, process.stderr
    result = json.loads(process.stdout)
    record = json.loads(before["closed-attempt.json"])
    assert result["match"] is True
    assert result["output_digest"] == record["output"]["sha256"]
    assert result["recorded_rule_digest"] == record["rule"]["sha256"]
    assert result["candidate_rule_digest"] == "sha256:" + hashlib.sha256(before["run.py"]).hexdigest()
    assert before == {p.name: p.read_bytes() for p in EXAMPLE.iterdir() if p.is_file()}


@pytest.mark.parametrize("fault", ["input_digest", "local_rule_file_digest", "results"])
def test_replay_detects_wrong_results_or_binding_from_explicit_candidate(tmp_path, fault):
    candidate = tmp_path / "candidate.py"
    candidate.write_text(f"""import hashlib, json, pathlib, sys
source = pathlib.Path(sys.argv[1])
def digest(path):
    return 'sha256:' + hashlib.sha256(path.read_bytes()).hexdigest()
data = dict(input_digest=digest(source), local_rule_file_digest=digest(pathlib.Path(__file__)),
            results=json.loads(source.with_name('recorded-results.json').read_text()))
if {fault!r} == 'results':
    data['results']['modeled_volume']['value'] = '81'
else:
    data[{fault!r}] = 'sha256:' + '0' * 64
print(json.dumps(data))
""")
    process = replay(EXAMPLE, "--candidate", str(candidate))
    assert process.returncode == 1 and "digest" in process.stderr


@pytest.fixture
def retained(tmp_path):
    return shutil.copytree(EXAMPLE, tmp_path / "computation")


@pytest.mark.parametrize("target", ["scenario.json", "recorded-rule.py.txt", "recorded-results.json"])
@pytest.mark.parametrize("mutation", ["change", "remove"])
def test_replay_rejects_corrupt_or_missing_retained_evidence(retained, target, mutation):
    path = retained / target
    if mutation == "change":
        path.write_bytes(path.read_bytes() + b" ")
    else:
        path.unlink()
    process = replay(retained)
    assert process.returncode == 1 and not process.stdout


@pytest.mark.parametrize("fault", ["open", "redirect", "duplicate"])
def test_record_cannot_open_an_attempt_or_choose_code(retained, fault):
    path = retained / "closed-attempt.json"
    record = json.loads(path.read_text())
    if fault == "open":
        record["status"] = "active"
    if fault == "redirect":
        record["rule"]["path"] = "other.py"
        shutil.copyfile(retained / "run.py", retained / "other.py")
        record["rule"]["sha256"] = "sha256:" + hashlib.sha256((retained / "other.py").read_bytes()).hexdigest()
    text = json.dumps(record)
    path.write_text('{"status":"active",' + text[1:] if fault == "duplicate" else text)
    process = replay(retained)
    assert process.returncode == 1 and process.stderr and not process.stdout
