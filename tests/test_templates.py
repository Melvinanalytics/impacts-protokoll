from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]

from impacts_protocol.cli import main
from impacts_protocol.io import load_frontmatter_and_body
from impacts_protocol.generator import CLI_TEMPLATE_KINDS, TEMPLATE_KINDS, template_text
from tests.test_public_release import anchors

TEMPLATES = ROOT / "02_protocol" / "templates"
SCHEMAS = ROOT / "02_protocol" / "schemas"
SKILL = ROOT / "02_protocol" / "impacts-architect"
SKILL_FILE = SKILL / "SKILL.md"
METHOD = ROOT / "02_protocol" / "impacts-method.md"
PROTOCOL_ROUTER = ROOT / "02_protocol" / "CONTEXT.md"
CAPABILITIES = ROOT / "02_protocol" / "capabilities.md"
FORM_SELECTION = SKILL / "references/formwahl.md"
LINK = re.compile(r"\]\(([^)]+)\)")
SCHEMA_KINDS = ("process", "step", "case")
SECTIONS = {
    "process": (
        "Result and scope",
        "Relevant environment",
        "Value flow",
        "Objective",
        "Touchpoints",
        "Automation boundary",
        "Path to the result",
        "Setup completion",
    ),
    "step": (
        "One job",
        "Inputs",
        "Excluded context",
        "Processing",
        "Outputs and effects",
        "Check",
        "Authority",
        "Flow",
        "Setup completion",
    ),
    "case": ("Subject", "Progress"),
}


def test_template_kinds_are_the_three_core_routers():
    assert TEMPLATE_KINDS == ("process", "step", "case")
    assert CLI_TEMPLATE_KINDS == TEMPLATE_KINDS + ("provenance", "level")


@pytest.mark.parametrize("kind", SCHEMA_KINDS)
def test_template_frontmatter_names_every_schema_property(kind):
    metadata, _ = load_frontmatter_and_body(TEMPLATES / f"{kind}.md")
    schema = json.loads((SCHEMAS / f"{kind}.schema.json").read_text(encoding="utf-8"))

    optional = {"case": {"predecessor"}, "step": {"evidence"}}.get(kind, set())
    assert optional.isdisjoint(schema["required"])
    assert set(metadata) == set(schema["properties"]) - optional


def test_tree_rules_have_one_home_and_layout_kind_is_retired():
    text = (ROOT / "02_protocol/binding.md").read_text()
    assert "## Process tree rules" in text
    assert "processes/<process>/" in text
    for retired in ("application", "hauptprozess", "arbeitsschritt", "vorgang"):
        assert not (TEMPLATES / f"{retired}.md").exists()
        assert retired not in CLI_TEMPLATE_KINDS
        with pytest.raises(ValueError):
            template_text(retired)


@pytest.mark.parametrize("path", sorted((ROOT / "02_protocol").rglob("*.md")))
def test_protocol_examples_use_domain_folders_below_stage(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(
        r"(?<![a-z0-9_<-])(?:hauptprozess|teilprozess|arbeitsschritt|teilprozesse|arbeitsschritte)/",
        text,
    ), path.relative_to(ROOT)


@pytest.mark.parametrize("kind", sorted(SECTIONS))
def test_generated_definition_orders_every_structural_setup_section(kind):
    body = template_text(kind)
    headings = [f"## {section}" for section in SECTIONS[kind]]

    positions = [body.index(heading) for heading in headings]
    assert positions == sorted(positions)
    if kind == "case":
        return
    setup_home = METHOD.read_text(encoding="utf-8") if kind == "step" else body
    assert "Definition setup is complete when" in setup_home
    method = METHOD.read_text(encoding="utf-8")
    setup = method[method.index("Core setup completion establishes") : method.index("Use this maintenance path:")]
    assert "not execution readiness or the business result" in setup


def test_hauptprozess_setup_traces_components_and_sub_results_directly():
    body = template_text("process")

    assert "steps that produce or jointly complete each sub-result" in body
    assert "consuming step or terminal recipient" in body


@pytest.mark.parametrize("kind", ("process", "step"))
def test_definition_setup_separates_design_review_from_execution_evidence(kind):
    body = template_text(kind)

    assert "Before the candidate commit" in body
    assert "missing or conflicting prerequisite" in body
    assert "plausible forbidden" in body
    assert "Link the review evidence under `02_protocol/impacts-method.md#maintain-agent-instructions`" in body
    method = METHOD.read_text(encoding="utf-8")
    setup = method[method.index("Core setup completion establishes") : method.index("Use this maintenance path:")]
    assert "records observed results against that exact revision" in setup
    assert "Link the actual review and its gaps at their existing evidence home" in setup
    assert "the definition retains its test premises and expected results" in setup


def test_workstep_setup_keeps_waiting_separate_from_completed_routes():
    body = template_text("step")

    assert "every completed attempt selects a declared step or end route according to its check result" in METHOD.read_text(
        encoding="utf-8"
    )
    assert "Name each wait's cause, each applicable `trigger`" in body


def test_cli_template_prints_the_packaged_text():
    output = StringIO()

    with redirect_stdout(output):
        exit_code = main(["template", "step"])

    assert exit_code == 0
    assert output.getvalue() == template_text("step")
    assert output.getvalue() == (TEMPLATES / "step.md").read_text(encoding="utf-8")


def test_cli_template_rejects_unknown_kind():
    with pytest.raises(SystemExit) as error:
        main(["template", "processes"])

    assert error.value.code == 2


def test_cli_template_help_and_errors_list_supplemental_provenance_template(capsys):
    with pytest.raises(SystemExit) as help_error:
        main(["template", "--help"])
    assert help_error.value.code == 0
    assert "provenance" in capsys.readouterr().out

    with pytest.raises(SystemExit) as unknown_error:
        main(["template", "unknown"])
    assert unknown_error.value.code == 2
    assert "provenance" in capsys.readouterr().err


def test_workstep_template_exposes_only_the_local_capability_call():
    _, body = load_frontmatter_and_body(TEMPLATES / "step.md")

    for field in (
        "Call ID",
        "Capability path",
        "Capability revision",
        "Operation",
        "Expected output",
        "Minimum check",
    ):
        assert field in body
    assert "Parameterschema" not in body


def test_workstep_template_materializes_stable_inputs_with_provenance():
    _, body = load_frontmatter_and_body(TEMPLATES / "step.md")

    inputs = body[body.index("## Inputs") : body.index("## Excluded context")]
    binding = (ROOT / "02_protocol" / "binding.md").read_text(encoding="utf-8")
    assert "The attempt holds only `output/`; `input/` is rejected." in binding
    assert "*-provenance.md" in inputs


def test_both_workstep_templates_link_one_copyable_provenance_authority():
    capabilities = (ROOT / "02_protocol" / "binding.md").read_text(encoding="utf-8")
    anchor = capabilities.index("### Provenance file example")
    end = capabilities.find("\n## ", anchor)
    example = capabilities[anchor : end if end >= 0 else None]
    provenance = (TEMPLATES / "provenance.md").read_text(encoding="utf-8")

    locator = "02_protocol/binding.md#provenance-file-example"
    for body in (
        template_text("step"),
        template_text("step", language="de"),
    ):
        assert locator in body
        assert "*-provenance.md" in body
        assert '<a id="provenance-file-example"></a>' not in body
        assert "../binding.md#provenance-file-example" not in body

    for field in (
        "<name>-provenance.md",
        "foundations/",
        "records/",
        "templates/provenance.md",
        "impacts template provenance",
        "impacts template provenance --language de",
        "Replace all nine field values",
        "ordinary Markdown evidence",
        "not a Core schema",
    ):
        assert field in example

    for field in (
        "Origin / locator:",
        "Source state:",
        "Acquired by / provider:",
        "Acquired at:",
        "Selection:",
        "Content-Digest",
        "Required control:",
        "Actual control:",
    ):
        assert field in provenance
    assert len([line for line in provenance.splitlines() if line.startswith("- ")]) == 9
    assert "- Provenance file:" not in example
    assert "- Local input:" not in example


@pytest.mark.parametrize(
    "language,heading",
    [("en", "# Source provenance"), ("de", "# Herkunft der Quelle")],
)
def test_cli_provenance_template_prints_exact_localized_bytes(language, heading):
    output = StringIO()
    with redirect_stdout(output):
        exit_code = main(["template", "provenance", "--language", language])

    assert exit_code == 0
    actual = output.getvalue().encode("utf-8")
    expected = (TEMPLATES / ("de/" if language == "de" else "") / "provenance.md").read_bytes()
    if language == "de":
        source, blank, expected = expected.split(b"\n", 2)
        assert source.startswith(b"<!-- Translation source: ") and not blank
    assert heading.encode("utf-8") in actual
    assert actual == expected
    assert actual == template_text("provenance", language=language).encode("utf-8")
    assert len([line for line in output.getvalue().splitlines() if line.startswith("- ")]) == 9
    assert "- Content-Digest:" in output.getvalue()


def test_generated_workstep_routes_ontology_and_binds_document_blank():
    body = template_text("step")
    assert "02_protocol/ontology.md" in body
    assert "a link to their current copy does not bind them" in METHOD.read_text(encoding="utf-8")
    assert "Fill an output copy of the bound document blank" in METHOD.read_text(encoding="utf-8")
    assert "02_protocol/binding.md#work-from-prerequisites" in body


def test_skill_frontmatter_names_the_skill():
    metadata, _ = load_frontmatter_and_body(SKILL_FILE)

    assert metadata["name"] == "impacts-architect"
    assert len(metadata["description"]) > 80


def test_domain_entry_points_reach_the_single_ontology_instruction():
    ontology = ROOT / "02_protocol/ontology.md"
    entry_points = (
        ROOT / "AGENTS.md", ROOT / "CONTEXT.md", PROTOCOL_ROUTER,
        METHOD, SKILL_FILE, FORM_SELECTION, CAPABILITIES,
    )
    assert ontology.is_file()
    for document in entry_points:
        destinations = {
            (document.parent / target.split("#", 1)[0]).resolve()
            for target in LINK.findall(document.read_text(encoding="utf-8"))
            if not target.startswith(("http://", "https://", "#"))
        }
        assert ontology in destinations, f"No direct ontology route from {document}"


def assert_link_resolves(document, target):
    path, _, fragment = target.partition("#")
    destination = (document.parent / path).resolve() if path else document
    assert destination.is_file(), f"{document} -> {target}"
    if fragment:
        assert unquote(fragment) in anchors(destination.read_text(encoding="utf-8")), target
    return destination


def test_skill_routes_form_selection_to_its_public_authority():
    targets = [
        target for target in LINK.findall(SKILL_FILE.read_text(encoding="utf-8"))
        if target.split("#", 1)[0] == "references/formwahl.md"
    ]
    assert targets
    for target in targets:
        assert assert_link_resolves(SKILL_FILE, target) == FORM_SELECTION


def test_ontology_example_is_reachable_from_the_authoritative_instruction():
    ontology = ROOT / "02_protocol/ontology.md"
    target = "impacts-architect/references/datenbezug.md#from-catalog-through-pipeline-to-a-filled-offer"
    assert target in LINK.findall(ontology.read_text(encoding="utf-8"))
    assert assert_link_resolves(ontology, target) == SKILL / "references/datenbezug.md"


def test_result_first_setup_links_its_five_authority_targets():
    text = METHOD.read_text(encoding="utf-8")
    section = text[
        text.index("## Reverse-engineer a product or service") :
        text.index("## Compose a step")
    ]
    for target in (
        "ontology.md#evidence-and-obligations",
        "#market-relationships",
        "ontology.md#author-or-change",
        "impacts-architect/references/datenumgang.md#access-routes",
        "#reviewed-correction",
    ):
        assert target in LINK.findall(section)
        assert_link_resolves(METHOD, target)

    capture = text[
        text.index("## Capture business meaning") :
        text.index("### Guided interview")
    ]
    for target in (
        "impacts-architect/references/datenumgang.md#source-descriptions",
        "binding.md#source-inputs-for-core-processes",
    ):
        assert target in LINK.findall(capture)
        assert_link_resolves(METHOD, target)


@pytest.mark.parametrize(
    "language,workflow,measurements",
    [
        ("en", "Current workflow", ("Throughput and lead time", "Bottleneck")),
        ("de", "Ablauf heute", ("Durchsatz und Durchlaufzeit", "Engpass")),
    ],
)
def test_as_is_capture_template_parses_with_its_capture_fields(language, workflow, measurements):
    capture = SKILL / "templates" / ("de/" if language == "de" else "") / "as-is-process.md"
    metadata, body = load_frontmatter_and_body(capture)

    assert metadata["type"] == "as-is-process"
    assert {"owner", "frequency", "touchpoint", "evidence_status"} <= set(metadata)
    assert workflow in body
    definition = template_text("process", language=language)
    for heading in measurements:
        assert f"## {heading}" in body
        assert f"## {heading}" not in definition


@pytest.mark.parametrize("language", ("en", "de"))
@pytest.mark.parametrize("kind", ("process", "step", "case"))
def test_template_uses_protocol_references_instead_of_relative_links(language, kind):
    body = template_text(kind, language=language)
    references = re.findall(r"`(02_protocol/[^` ]+\.md(?:#[^` ]+)?)`", body)
    assert references
    for reference in references:
        path, _, fragment = reference.partition("#")
        source = ROOT / path
        assert source.is_file(), (kind, language, reference)
        if fragment:
            assert fragment in anchors(source.read_text()), (kind, language, reference)
    assert not LINK.findall(body), "Protocol references must resolve through the recorded source"
    if kind == "case":
        assert "02_protocol/binding.md#case-progress" in references
        assert not re.search(r"^\|.*`active`.*\|", body, re.M)


@pytest.mark.parametrize("language,mark,stop", [
    ("en", "synthetic test case", "ask the responsible customer and open nothing"),
    ("de", "synthetischer Testfall", "den verantwortlichen Kunden fragen und nichts öffnen"),
])
def test_workspace_clearance_routes_before_real_opening(language, mark, stop):
    from impacts_protocol.generator import _template_file
    body = _template_file("workspace", language)
    shape = "process:<slug> cleared for real work: human:<id>, <YYYY-MM-DD>, git-tree:<oid>, tested by case:<id>[, ...]"
    assert shape in body
    assert mark in body and stop in body
    execution = "02_protocol/binding.md#execution"
    contract = body[body.index("\n3. "):body.index("\n5. ")]
    assert body.index(stop) < body.index(execution, body.index("3. "))
    assert len(re.findall(r"^\d+\. ", contract, re.M)) == 2
    source, fragment = execution.split("#")
    assert fragment in anchors((ROOT / source).read_text())
    assert "source repository <repository>, commit <commit>, tree git-tree:<oid>, source protocol <domain-repo protocol pin>" in body
    assert "templates/workspace.md#tree-clearance-and-imports" in SKILL_FILE.read_text()


def test_vorgang_templates_write_every_path_workspace_relative():
    for name in ("case.md", "de/case.md"):
        text = (ROOT / "02_protocol" / "templates" / name).read_text(encoding="utf-8")
        paths = re.findall(r"^\s*-?\s*(?:path|continuation_ref):\s*(\S+)", text, flags=re.M)
        assert paths, name
        for path in paths:
            assert path.startswith(("cases/", "records/", "foundations/")), (name, path)


@pytest.mark.parametrize("language,heading,overview", [("en", "## What to load", "## Overview"), ("de", "## Was laden", "## Übersicht")])
def test_cli_level_template_prints_exact_localized_bytes(language, heading, overview):
    output = StringIO()
    with redirect_stdout(output):
        assert main(["template", "level", "--language", language]) == 0
    expected = (TEMPLATES / ("de/" if language == "de" else "") / "level.md").read_text(encoding="utf-8")
    if language == "de":
        source, blank, expected = expected.split("\n", 2)
        assert source.startswith("<!-- Translation source: ") and not blank
    assert output.getvalue() == expected == template_text("level", language=language)
    assert heading in expected and overview in expected


@pytest.mark.parametrize("language", ["en", "de"])
def test_level_template_overview_is_checked_by_the_existing_link_rule(tmp_path, language):
    from impacts_protocol import init_workspace, validate
    root = init_workspace(tmp_path / "workspace", language=language)
    with (root / "CONTEXT.md").open("a", encoding="utf-8") as handle:
        handle.write("\nForm: records/ Record Library per subject\n\n[records](records/CONTEXT.md)\n")
    for name in ("one", "two"):
        (root / "records" / name).mkdir(parents=True)
        (root / "records" / name / "akte.md").write_text("# Akte\n", encoding="utf-8")
    router = root / "records/CONTEXT.md"
    template = template_text("level", language=language)
    router.write_text(template, encoding="utf-8")
    verbatim = validate(root).issues
    assert {issue.code for issue in verbatim} == {"topology.link_missing"}
    assert sorted(issue.path for issue in verbatim) == ["records/one", "records/two"]
    overview = template.index("## " + ("Übersicht" if language == "de" else "Overview"))
    placeholder = "`<relativer Link auf <eintrag>/ oder <eintrag>/CONTEXT.md>`" if language == "de" else "`<relative link to <entry>/ or <entry>/CONTEXT.md>`"
    router.write_text(template[:overview] + template[overview:].replace(placeholder, "[one/](one/)", 1), encoding="utf-8")
    assert [issue.path for issue in validate(root).issues] == ["records/two"]
    router.write_text(router.read_text(encoding="utf-8") + "\n| [two/](two/) | second | tool | verified |\n", encoding="utf-8")
    assert validate(root).valid


@pytest.mark.parametrize("language", ("en", "de"))
def test_shipped_process_step_and_case_templates_compose_slots_cleanly(tmp_path, language):
    from impacts_protocol import file_references, init_workspace, validate
    from tests.support import git, write_context

    ws = init_workspace(tmp_path / f"compose-{language}", language=language)
    proc_meta, proc_body = load_frontmatter_and_body(TEMPLATES / ("de/" if language == "de" else "") / "process.md")
    step_meta, step_body = load_frontmatter_and_body(TEMPLATES / ("de/" if language == "de" else "") / "step.md")
    case_meta, case_body = load_frontmatter_and_body(TEMPLATES / ("de/" if language == "de" else "") / "case.md")
    assert [r["input"] for r in case_meta["attempts"][1]["read"]] == step_meta["inputs"]

    (ws / "records/review-case-001").mkdir(parents=True)
    (ws / "records/review-case-001/request.md").write_text("Request.\n", encoding="utf-8")
    (ws / "records/review-case-001/request-provenance.md").write_text("Provenance.\n", encoding="utf-8")
    load_h, over_h = ("Was laden", "Übersicht") if language == "de" else ("What to load", "Overview")
    (ws / "records/CONTEXT.md").write_text(
        f"## {load_h}\n\n## {over_h}\n\n- [review-case-001](review-case-001/)\n", encoding="utf-8"
    )
    (ws / "records/review-case-001/CONTEXT.md").write_text(
        "# Review case 001\n\n- [req](request.md)\n- [prov](request-provenance.md)\n", encoding="utf-8"
    )
    (ws / "CONTEXT.md").write_text(
        (ws / "CONTEXT.md").read_text(encoding="utf-8")
        + "\nForm: records/ Record Library per case\n- [Records](records/CONTEXT.md)\n- [Process](processes/review-case/CONTEXT.md)\n",
        encoding="utf-8",
    )
    write_context(ws / "processes/review-case/CONTEXT.md", proc_meta, "# Review case\n")
    write_context(
        ws / "processes/review-case/01-check/CONTEXT.md",
        {
            "type": "step", "id": "step:check",
            "inputs": ["material/request.md", "material/request-provenance.md"],
            "outputs": ["output/check-report.md", "output/check-report-provenance.md"],
            "check": "Checked", "routes": {"passed": "step:decide"},
        },
        "# Check\n",
    )
    write_context(ws / "processes/review-case/02-decide/CONTEXT.md", step_meta, "# Decide\n")
    git(ws, "init", "-q", "-b", "main")
    git(ws, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "add", ".")
    git(ws, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "defs")
    rev = git(ws, "rev-parse", "HEAD:processes/review-case")
    commit = "git-commit:" + git(ws, "rev-parse", "HEAD")

    for w_entry in case_meta["attempts"][0]["written"]:
        p = ws / w_entry["path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("Report.\n", encoding="utf-8")
    cont_p = ws / case_meta["attempts"][1]["resume"]["continuation_ref"]
    cont_p.parent.mkdir(parents=True, exist_ok=True)
    cont_p.write_text("Draft decision.\n", encoding="utf-8")

    case_meta["process_revision"] = f"git-tree:{rev}"
    for r_entry in case_meta["attempts"][0]["read"]:
        r_entry.update(revision=commit, sha256=file_references(ws, [r_entry["path"]])[0]["sha256"])
    for w_entry in case_meta["attempts"][0]["written"]:
        w_entry["sha256"] = file_references(ws, [w_entry["path"]])[0]["sha256"]
    for r_entry in case_meta["attempts"][1]["read"]:
        r_entry["sha256"] = file_references(ws, [r_entry["path"]])[0]["sha256"]
    write_context(ws / "cases/review-case-001/CONTEXT.md", case_meta, "# Case\n")

    report = validate(ws)
    assert report.valid, report.issues


@pytest.mark.parametrize("language,blocker_cue", [
    ("en", "executed receiver check"),
    ("de", "ausgeführte Empfängerprüfung"),
])
def test_s4_workspace_templates_prescribe_bare_code_forms_and_receiver_delivery_check(tmp_path, language, blocker_cue):
    from impacts_protocol import init_workspace, validate

    ws = init_workspace(tmp_path / f"s4-{language}", language=language)
    text = (ws / "CONTEXT.md").read_text(encoding="utf-8")
    for line in ("Form: capabilities/ Capability", "Form: tools/ Tool", "Form: checks/ Check"):
        assert line in text
    assert blocker_cue in text

    for folder in ("capabilities", "tools", "checks"):
        (ws / folder).mkdir()
        (ws / folder / "operation.py").write_text("# synthetic code\n", encoding="utf-8")
    assert not validate(ws).valid

    (ws / "CONTEXT.md").write_text(
        text
        + "\nForm: capabilities/ Capability per capability\n"
        + "Form: tools/ Tool per tool\n"
        + "Form: checks/ Check per check\n",
        encoding="utf-8",
    )
    invalid = validate(ws)
    assert not invalid.valid
    assert {i.code for i in invalid.issues} == {"topology.form_invalid"}

    (ws / "CONTEXT.md").write_text(
        text
        + "\nForm: capabilities/ Capability\n"
        + "Form: tools/ Tool\n"
        + "Form: checks/ Check\n",
        encoding="utf-8",
    )
    valid = validate(ws)
    assert valid.valid, valid.issues
