"""Owner A audit tests: handoff mapping sentence is one parser-consumed label.

Oracle: the handoff mapping sentence declared in 02_protocol/binding.md,
"Visible output and handoff", is a parser-consumed label under
02_protocol/language.md, "Preserve meaning" — stable across working
languages. A fresh consumer following the language contract must be able to learn
that at the label's owning home, and the protocol router must reach that home.
These tests derive expectations from those authoritative sources, not from current
implementation output.
"""
import importlib.util
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "06_evaluations"))
from reference_files import HandoffMapping, parse_handoff_mappings

BINDING = ROOT / "02_protocol/binding.md"
ROUTER = ROOT / "02_protocol/CONTEXT.md"
OFFER_RUN = ROOT / "06_evaluations/offer-walk/run.py"


def handoff_section() -> str:
    text = BINDING.read_text(encoding="utf-8")
    marker = "## Visible output and handoff"
    start = text.index(marker)
    nxt = text.find("\n## ", start + len(marker))
    return text[start : nxt if nxt != -1 else len(text)]


def declared_example_sentence() -> str:
    section = handoff_section()
    fence = re.findall(r"(?ms)^```markdown\n(.*?)^```", section)
    assert len(fence) == 1, "the handoff section declares exactly one syntax example"
    lines = [line for line in fence[0].splitlines() if line.strip()]
    assert len(lines) == 1
    return lines[0]


def test_mapping_sentence_is_declared_a_parser_consumed_label():
    """The owning declaration must tie the sentence to language.md's
    parser-consumed-label rule so consumers do not translate `On route`."""
    section = handoff_section()
    assert "language.md#preserve-meaning" in section
    assert re.search(r"parser-consumed label", section)
    assert re.search(r"every working language", section)


def test_router_reaches_the_handoff_contract_from_the_workstep_route():
    """The step task route must conditionally load the section that owns the
    handoff mapping syntax."""
    text = ROUTER.read_text(encoding="utf-8")
    row = next(
        line
        for line in text.splitlines()
        if line.startswith("| Step prompt") or line.startswith("| Arbeitsschritt prompt")
    )
    assert "binding.md#visible-output-and-handoff" in row


def test_declared_syntax_is_what_the_reference_harnesses_read():
    """Guard: the documented example sentence parses through the unified handoff parser."""
    sentence = declared_example_sentence()
    assert sentence.startswith("On route `")
    parsed = parse_handoff_mappings(sentence)
    assert len(parsed) == 1
    assert parsed[0].producer_output.startswith("output/")


def test_generated_offer_uses_the_declared_stable_sentence_form(tmp_path):
    """Guard: the offer-walk generator emits the declared label byte-consistently
    in both working languages."""
    spec = importlib.util.spec_from_file_location("offer_walk_contract", OFFER_RUN)
    offer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(offer)
    source = OFFER_RUN.read_text(encoding="utf-8")
    assert "On route" in source and "Bei Route" not in source
    for language in ("de", "en"):
        root = offer.open_offer(tmp_path / language, offer.fixture(), language)
        step = (root / offer.APP / "entwerfen/CONTEXT.md").read_text(encoding="utf-8")
        _, body = offer.parse_frontmatter(step)
        mappings = parse_handoff_mappings(body)
        assert mappings == offer.EXPECTED_MAPPINGS
        for line in offer.MAPPINGS:
            assert line in body.splitlines()


def test_published_example_is_exercised_by_the_cold_walk():
    step = ROOT / "06_evaluations/cold-walk/beispiel/processes/prueffall/pruefen/CONTEXT.md"
    _, body = step.read_text(encoding="utf-8").split("---", 2)[1:]
    assert parse_handoff_mappings(body) == [
        HandoffMapping(
            route="bestanden",
            producer_output="output/pruefbericht.md",
            consumer_slug="entscheiden",
            consumer_input="material/pruefbericht.md",
        ),
        HandoffMapping(
            route="klaerung",
            producer_output="output/pruefbericht.md",
            consumer_slug="nachfordern",
            consumer_input="material/pruefbericht.md",
        ),
    ]


def test_parse_handoff_mappings_ignores_html_pre_blocks():
    from runpy import run_path

    parse = run_path(str(ROOT / "06_evaluations/reference_files.py"))["parse_handoff_mappings"]
    body = (
        "# Example\n\n"
        "<pre>\n"
        "On route `ok`: `output/x -> step:y:material/x`.\n"
        "</pre>\n"
        '<PRE class="code">Route `ok`: `output/z -> step:y:material/z`.</PRE>\n'
        "Benign `<pre>` mention.\n"
        "On route `real`: `output/a -> step:b:material/a`.\n"
    )
    mappings = parse(body)
    assert len(mappings) == 1
    assert mappings[0].route == "real"
    assert mappings[0].producer_output == "output/a"


def test_parse_handoff_mappings_unified_visible_markdown_edge_cases():
    body_3a = (
        "<pre><!--\n"
        "</pre>\n"
        "On route `ok`: `output/real.md -> step:next:material/real.md`.\n"
    )
    assert parse_handoff_mappings(body_3a) == [
        HandoffMapping("ok", "output/real.md", "next", "material/real.md")
    ]
    body_3b = (
        "<code>\n"
        "On route `fake`: `output/x.md -> step:y:material/x.md`.\n"
        "</code>\n"
    )
    assert parse_handoff_mappings(body_3b) == []
    body_3c = (
        '<pre\nclass="example">\n'
        "On route `fake`: `output/x.md -> step:y:material/x.md`.\n"
        "</pre>\n"
    )
    assert parse_handoff_mappings(body_3c) == []
    body_3d = (
        "Example `code\n"
        "<!-- ` end.\n"
        "On route `real`: `output/real.md -> step:next:material/real.md`.\n"
    )
    assert parse_handoff_mappings(body_3d) == [
        HandoffMapping("real", "output/real.md", "next", "material/real.md")
    ]
    body_3e = (
        "<textarea>\n"
        "On route `fake`: `output/x.md -> step:y:material/x.md`.\n"
        "</textarea>\n"
    )
    assert parse_handoff_mappings(body_3e) == []
