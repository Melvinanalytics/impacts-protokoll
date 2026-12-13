"""Finite choices checked against complete synthetic tables and explicit counterexamples."""
import importlib.util
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parents[1] / "02_protocol/morphological-oracle/scripts"
SPEC = importlib.util.spec_from_file_location("oracle_run", HERE / "oracle_run.py")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def model(*rules, choices=None):
    return {"id": "sample", "version": 1, "choices": choices or {"a": ["0", "1"], "b": ["0", "1"]},
            "exclusions": list(rules)}


def item(name, status="verified", **values):
    return {"id": name, "values": values, "source": f"fixture:{name}", "status": status}


def run(box, **kwargs):
    result = runner.run_oracle(box, **kwargs)
    assert result["status"] == "ok", result
    return result


def test_small_models_against_independently_labelled_rows():
    rng = random.Random(5844)
    for n in range(2, 7):
        options = {name: list("012" if name == "b" else "01") for name in "abcdef"[:n]}
        rows = [dict(zip(options, values)) for values in itertools.product(*options.values())]

        def pattern(i):
            keys = rng.sample(list(options), rng.randint(1, n))
            return item(str(i), **{d: rng.sample(options[d], rng.randint(1, len(options[d]))) for d in keys})

        def matches(rule, row):
            return all(row[k] in options for k, options in rule["values"].items())

        for _ in range(25):
            rules = [pattern(i) for i in range(rng.randrange(8))]
            restrictions = [pattern(i + 10) for i in range(rng.randrange(4))]
            good = [row for row in rows if not any(matches(r, row) for r in rules)
                    and all(matches(r, row) for r in restrictions)]
            box = model(*rules, choices=options)
            result = run(box, restrictions=restrictions)["decision"]
            assert not result["limited"]
            assert result["exact_count"] == len(good) and result["feasible"] == bool(good)
            examples = result["examples"]
            assert len({tuple(sorted(x.items())) for x in examples}) == len(examples) == min(5, len(good))
            assert all(x in good for x in examples)
            for row in rows:
                check = run(box, restrictions=restrictions, choice=row)["decision"]
                assert check["status"] == ("admissible" if row in good else "blocked")


def test_a_direct_answer_keeps_the_relevant_gap_or_reasons_without_counting(monkeypatch):
    monkeypatch.setattr(runner, "PARTITION_LIMIT", 0)
    box = model(item("veto", "open", a=["1"], b=["0"]), item("policy", "reported", a=["1"]))
    brief = [item("brief", b=["0"])]
    def check(a, b, assume=()):
        return run(box, choice={"a": a, "b": b}, restrictions=brief, assume=assume)["decision"]

    assert check("0", "0")["status"] == "admissible"
    pending = check("1", "0")
    assert pending["status"] == "conditional"
    assert pending["conditions"]["veto"] == {"source": "fixture:veto", "status": "open"}
    assert set(pending["conditions"]) == {"veto", "policy"}
    blocked = check("1", "1", ["policy"])
    assert blocked["status"] == "blocked" and set(blocked["blocked_by"]) == {"brief", "policy"}
    assert blocked["blocked_by"]["policy"]["status"] == "reported"
    assert blocked["assumed"]["policy"] == {"status": "reported", "source": "fixture:policy"}


def test_assumptions_are_explicit_and_independent_for_exclusions_and_restrictions():
    box = model(item("rule", "hypothesis", a=["1"], b=["0"]))
    req = [item("brief", "reported", a=["1"])]
    seen = set()
    for assume, expected in (([], 4), (["rule"], 3), (["brief"], 2), (["brief", "rule"], 1)):
        result = run(box, restrictions=req, assume=assume)
        assert result == run(box, restrictions=req, assume=assume)
        assert result["decision"]["exact_count"] == expected
        assert set(result["inputs"]["deferred"]) == {"brief", "rule"} - set(assume)
        assert set(result["inputs"]["assumed"]) == set(assume)
        seen.add(result["inputs"]["fingerprint"])
    assert len(seen) == 4


def test_immediate_contradiction_precedes_any_partition_in_either_order(monkeypatch):
    choices = {"a": ["0", "1"], **{f"{k}{i}": ["0", "1"] for k in "xy" for i in range(16)}}
    aux = [item(str(i), a=["1"], **{f"x{i}": ["1"], f"y{i}": ["1"]}) for i in range(16)]
    main = [item("no", a=["0"]), item("yes", a=["1"])]
    monkeypatch.setattr(runner, "PARTITION_LIMIT", 1)
    for rules in [main + aux, aux + main]:
        result = run(model(*rules, choices=choices))["decision"]
        assert result["exact_count"] == 0 and result["feasible"] is False and not result["limited"]


def test_large_products_need_not_be_enumerated():
    choices = {**{f"d{i}": ["0", "1"] for i in range(200)}, **model()["choices"]}
    box = model(item("veto", a=["1"], b=["0"]), choices=choices)
    assert run(box)["decision"]["exact_count"] == 3 * 2**200
    assert run(box, restrictions=[item("x", a=["1"]), item("y", b=["0"])])["decision"]["exact_count"] == 0
    one = item("one", **{k: ["1"] for k in choices})
    assert run(model(one, choices=choices))["decision"]["exact_count"] == 2**202 - 1
    pairs = [item(str(i), **{f"d{i}": ["1"], f"d{i+1}": ["1"]}) for i in range(0, 200, 2)]
    assert run(model(*pairs, choices=choices))["decision"]["exact_count"] == 4 * 3**100


def test_limit_is_shared_and_never_justifies_a_zero(monkeypatch):
    box = model(item("one", a=["1"], b=["1"]))
    monkeypatch.setattr(runner, "PARTITION_LIMIT", 1)
    result = run(box)["decision"]
    assert result["limited"] and result["exact_count"] is result["feasible"] is None
    assert result["examples"] == []
    monkeypatch.setattr(runner, "PARTITION_LIMIT", 2)
    result = run(box)["decision"]
    assert result["limited"] and result["feasible"] is True
    assert result["exact_count"] is None and result["examples"]
    choices = {name: ["0", "1"] for name in "abcd"}
    box = model(item("one", a=["1"], b=["1"]), item("two", c=["1"], d=["1"]), choices=choices)
    monkeypatch.setattr(runner, "PARTITION_LIMIT", 3)
    result = run(box)["decision"]
    assert result["limited"] and result["feasible"] is None and result["exact_count"] is None


def test_invalid_candidate_never_becomes_a_count_request():
    for row in (None, {}, {"a": "1"}, {"a": "1", "b": "2"}, {"a": "1", "b": False},
                {"a": "1", "b": "1", "c": "0"}):
        assert runner.run_oracle(model(), choice=row)["status"] == "validation_failed"


@pytest.mark.parametrize("value", [None, "", [" "], [""], "abc", [False], [True, 1], [[]], ["x", "x"]])
def test_invalid_options_cannot_become_a_positive_claim(value):
    assert runner.run_oracle(model(choices={"a": value}))["status"] == "validation_failed"


def test_reject_ambiguous_or_incomplete_declarations():
    rule = item("x", a=["0"])
    for bad in ({}, dict(model(), choices={}), dict(model(), id=" "), dict(model(), version=True),
                dict(model(), exclusions=None), dict(model(), unknown=True), model(rule, rule)):
        assert runner.run_oracle(bad)["status"] == "validation_failed"
    for row in (item("y"), item("y", typo=["0"]), item("y", a=["bad"]), dict(rule, source=" "),
                dict(rule, status="certain"), dict(rule, typo="x"), dict(rule, id=False)):
        assert runner.run_oracle(model(row))["status"] == "validation_failed"
        assert runner.run_oracle(model(), restrictions=[row])["status"] == "validation_failed"
    for args in (dict(restrictions=[rule]), dict(restrictions={}),
                 dict(assume="x"), dict(assume=["missing"]), dict(assume=["x"])):
        assert runner.run_oracle(model(rule), **args)["status"] == "validation_failed"
    unresolved = model(item("y", "open", b=["1"]))
    assert run(unresolved)["decision"]["exact_count"] == 4
    assert runner.run_oracle(unresolved, assume=["y"])["status"] == "validation_failed"


@pytest.mark.parametrize("bad", [
    '{"id":"sample","version":1,"choices":{"a":["x"],"a":["y"]}}',
    '{"id":"sample","version":1,"choices":{"a":["x"]},"version":2}',
    '{"id":"sample","version":NaN,"choices":{"a":["x"]}}',
    '{"id":"sample","version":',
])
def test_bad_json_rejects_before_solving(tmp_path, bad):
    contract = tmp_path / "input.json"
    contract.write_text(bad)
    result = subprocess.run([sys.executable, str(HERE / "oracle_run.py"), "--contract", str(contract)],
                            cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 1 and not result.stderr
    assert json.loads(result.stdout)["status"] == "validation_failed"


def test_command_keeps_case_inputs_separate_and_reports_the_exact_assumption(tmp_path):
    files = {"contract": model(item("veto", "reported", a=["1"], b=["0"])),
             "restrictions": [item("brief", a=["1"])], "choice": {"a": "1", "b": "0"}}
    command = [sys.executable, "-I", "-S", str(HERE / "oracle_run.py")]
    for role, data in files.items():
        (tmp_path / role).write_text(json.dumps(data))
        command.extend(["--" + role, role])
    command.extend(["--assume", "veto"])
    result = json.loads(subprocess.check_output(command, cwd=tmp_path))
    assert result["inputs"]["assumed"] == ["veto"]
    assert result["decision"]["status"] == "blocked"
    assert result["decision"]["blocked_by"]["veto"]["source"] == "fixture:veto"
    alias = tmp_path / "out.json"
    alias.hardlink_to(tmp_path / "choice")
    failed = subprocess.run(command + ["--out", str(alias)], cwd=tmp_path, capture_output=True)
    assert failed.returncode and json.loads(failed.stdout)["status"] == "validation_failed"
    assert json.loads(alias.read_text()) == files["choice"]


def test_single_file_options_never_discard_a_restriction_or_replace_a_file(tmp_path):
    inputs = {"box": model(item("veto", a=["1"], b=["0"])),
              "first": [item("A", a=["1"])], "last": [item("B", b=["0"])]}
    inputs["both"] = inputs["first"] + inputs["last"]
    for name, value in inputs.items():
        (tmp_path / name).write_text(json.dumps(value))
    cmd = [sys.executable, "-I", "-S", str(HERE / "oracle_run.py"), "--contract", "box"]
    result = json.loads(subprocess.check_output(cmd + ["--restrictions", "both"], cwd=tmp_path))
    assert result["decision"]["exact_count"] == 0
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    for flags in [
        ["--restrictions", "first", "--restrictions", "last", "--out", "first"],
        ["--restrictions=first", "--restrictions", "last", "--out", "result"],
        ["--contract", "box"], ["--out", "result", "--out", "other"],
        ["--choice", "first", "--choice", "last"],
        ["--out", "first"],
    ]:
        refused = subprocess.run(cmd + flags, cwd=tmp_path, capture_output=True)
        assert refused.returncode != 0, flags
        assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_documented_example_runs_outside_the_repository(tmp_path):
    source = (HERE.parent / "SKILL.md").read_text().split("```json\n", 1)[1].split("\n```", 1)[0]
    (tmp_path / "box.json").write_text(source)
    cmd = [sys.executable, "-I", "-S", str(HERE / "oracle_run.py"), "--contract", "box.json"]
    subprocess.run(cmd + ["--out", "counts.json"], check=True, cwd=tmp_path)
    assert json.loads((tmp_path / "counts.json").read_text())["decision"]["exact_count"] == 3
    (tmp_path / "choice.json").write_text('{"finish":"polished","pack":"sleeve"}')
    result = json.loads(subprocess.check_output(cmd + ["--choice", "choice.json"], cwd=tmp_path))
    assert result["decision"]["status"] == "blocked" and "surface" in result["decision"]["blocked_by"]


def test_infeasible_model_reports_irreducible_unsat_core_or_none_when_limited(monkeypatch):
    box = model(item("surface", a=["1"], b=["0"]), item("irrel", a=["0"], b=["1"]))
    req = [item("need_a", a=["1"]), item("need_b", b=["0"])]
    decision = run(box, restrictions=req)["decision"]
    assert decision["exact_count"] == 0 and decision["feasible"] is False
    assert set(decision["unsat_core"]) == {"surface", "need_a", "need_b"}
    assert "irrel" not in decision["unsat_core"]

    choices = {"a": ["0", "1"], **{f"{k}{i}": ["0", "1"] for k in "xy" for i in range(16)}}
    aux = [item(f"r{i}", a=["1"], **{f"x{i}": ["1"], f"y{i}": ["1"]}) for i in range(16)]
    main = [item("no", a=["0"]), item("yes", a=["1"])]
    monkeypatch.setattr(runner, "PARTITION_LIMIT", 1)
    limited = run(model(*(main + aux), choices=choices))["decision"]
    assert limited["exact_count"] == 0 and limited["unsat_core"] is None
