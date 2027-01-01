"""The overview's data model card: the packaged schemas, read and never restated."""
from impacts_protocol.validator import SCHEMA_REGISTRY
from impacts_protocol.view import project, selection, write
from tests.test_achieved import AT_PRUEFEN, _vorgang
from tests.test_view import render_page, text_content

COUNTS = dict.fromkeys(("process", "result", "step", "case", "attempt"), 0)


def test_rows_follow_the_packaged_schemas():
    schemas = SCHEMA_REGISTRY.schemas()
    rows = {r["name"]: r for r in project.data_model(schemas, COUNTS)}
    assert list(rows) == ["process", "result", "step", "case", "attempt"]
    for name, schema in [*schemas.items(), ("attempt", schemas["case"]["$defs"]["attempt"])]:
        assert rows[name]["required"] == schema["required"]
        assert rows[name]["optional"] == [f for f in schema["properties"] if f not in schema["required"]]
    assert rows["process"]["refers"] == [["result", "result"], ["entry_ref", "step"]]
    assert rows["step"]["refers"] == [["routes", "step"], ["routes", "end"]]
    assert rows["case"]["refers"] == [["process_revision", "git-tree"], ["attempts", "attempt"]]
    assert rows["attempt"]["refers"] == [["step_ref", "step"]]


def test_a_schema_change_reaches_the_card_without_code():
    schemas = SCHEMA_REGISTRY.schemas()
    schemas["process"]["properties"]["predecessor_ref"] = {"type": "string", "pattern": "^process:[a-z]+$"}
    row = next(r for r in project.data_model(schemas, COUNTS) if r["name"] == "process")
    assert "predecessor_ref" in row["optional"] and ["predecessor_ref", "process"] in row["refers"]
    assert "predecessor_ref" not in SCHEMA_REGISTRY.schemas()["process"]["properties"]


def test_overview_counts_and_shows_the_data_model_(tmp_path):
    context = _vorgang(tmp_path, AT_PRUEFEN)
    overview = selection.workspace_site(context.parents[2])["index.html"]
    counts = {r["name"]: r["count"] for r in overview["data_model"]}
    assert counts == {"process": 1, "result": 1, "step": 2, "case": 1, "attempt": 2}
    overview["language"] = "de"
    text = text_content(render_page(tmp_path, write.page_html(overview))["sheet"])
    assert "Datenmodell" in text and "Pflichtfelder" in text and "entry_ref" in text
    assert "Versuch" in text and "process_revision →" in text


def test_without_stages_no_coverage_is_shown(tmp_path):
    context = _vorgang(tmp_path, AT_PRUEFEN)
    overview = selection.workspace_site(context.parents[2])["index.html"]
    assert "stufen" not in overview["processes"][0] and "stages" not in overview["processes"][0]
    overview["language"] = "en"
    text = text_content(render_page(tmp_path, write.page_html(overview))["sheet"])
    assert "Data model" in text and "Stages assigned" not in text
