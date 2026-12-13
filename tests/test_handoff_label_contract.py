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
    marker = '## Visible output and handoff'
    start = text.index(marker)
    nxt = text.find("\n## ", start + len(marker))
    return text[start: nxt if nxt != -1 else len(text)]


def declared_example_sentence() -> str:
    section = handoff_section()
    fence = re.findall(r"(?ms)^```markdown\n(.*?)^```", section)
    assert len(fence) == 1, "the handoff section declares exactly one syntax example"
    lines = [line for line in fence[0].splitlines() if line.strip()]
    assert len(lines) == 1
    return lines[0]


def test_mapping_sentence_is_declared_a_parser_consumed_label():
    """RED on unrepaired trees: the owning declaration must tie the sentence to
    language.md's parser-consumed-label rule, so that a consumer applying
    'translate prose' does not silently break the reference harness check."""
    section = handoff_section()
    assert "language.md#preserve-meaning" in section, (
        "the handoff section never connects the sentence to the "
        "language contract's parser-consumed-label rule")
    assert re.search(r"parser-consumed label", section), (
        "the handoff section never names the sentence a parser-consumed label")
    assert re.search(r"every working language", section), (
        "the handoff section never states the label is stable across languages")


def test_router_reaches_the_handoff_contract_from_the_workstep_route():
    """RED on unrepaired trees: the workstep task route must conditionally load
    the section that owns the handoff mapping syntax."""
    text = ROUTER.read_text(encoding="utf-8")
    row = next(line for line in text.splitlines()
               if line.startswith("| Arbeitsschritt prompt"))
    assert "binding.md#visible-output-and-handoff" in row, (
        "no documented route from Arbeitsschritt composition to the handoff contract")


def test_declared_syntax_is_what_the_reference_harnesses_read():
    """Guard: the documented example sentence parses through the unified handoff parser."""
    sentence = declared_example_sentence()
    assert parse_handoff_mappings(sentence) == [
        HandoffMapping(
            route="bestanden",
            producer_output="output/pruefbericht.md",
            consumer_slug="entscheiden",
            consumer_input="material/pruefbericht.md",
        )
    ]


def test_generated_offer_uses_the_declared_stable_sentence_form(tmp_path):
    """Guard: the offer-walk generator emits the declared label byte-consistently
    in both working languages."""
    spec = importlib.util.spec_from_file_location("offer_walk_contract", OFFER_RUN)
    offer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(offer)
    source = OFFER_RUN.read_text(encoding="utf-8")
    assert "On route" not in source and "Bei Route" in source
    for language in ("de", "en"):
        root = offer.open_offer(tmp_path / language, offer.fixture(), language)
        step = (root / offer.APP / "ausarbeitung/entwerfen/CONTEXT.md").read_text(encoding="utf-8")
        _, body = offer.parse_frontmatter(step)
        mappings = parse_handoff_mappings(body)
        assert mappings == offer.EXPECTED_MAPPINGS
        for line in offer.MAPPINGS:
            assert line in body.splitlines()


def test_published_example_is_exercised_by_the_cold_walk():
    step = ROOT / "06_evaluations/cold-walk/beispiel/hauptprozesse/prueffall/vorpruefung/pruefen/CONTEXT.md"
    assert declared_example_sentence() in step.read_text(encoding="utf-8").splitlines()


def test_parse_handoff_mappings_ignores_html_pre_blocks():
    from runpy import run_path
    parse = run_path(str(ROOT / "06_evaluations/reference_files.py"))["parse_handoff_mappings"]
    body = (
        "# Example\n\n"
        "<pre>\n"
        "Bei Route `ok`: `output/x -> arbeitsschritt:y:material/x`.\n"
        "</pre>\n"
        "<PRE class=\"code\">Route `ok`: `output/z -> arbeitsschritt:y:material/z`.</PRE>\n"
        "Benign `<pre>` mention.\n"
        "Bei Route `real`: `output/a -> arbeitsschritt:b:material/a`.\n"
    )
    mappings = parse(body)
    assert len(mappings) == 1
    assert mappings[0].route == "real"
    assert mappings[0].producer_output == "output/a"


def test_parse_handoff_mappings_unified_visible_markdown_edge_cases():
    # 3A: <pre><!-- must not corrupt state or swallow subsequent real mapping
    body_3a = (
        "<pre><!--\n"
        "</pre>\n"
        "Bei Route `ok`: `output/real.md -> arbeitsschritt:next:material/real.md`.\n"
    )
    assert parse_handoff_mappings(body_3a) == [
        HandoffMapping("ok", "output/real.md", "next", "material/real.md")
    ]
    # 3B: HTML <code> block must not inject mappings
    body_3b = (
        "<code>\n"
        "Bei Route `fake`: `output/x.md -> arbeitsschritt:y:material/x.md`.\n"
        "</code>\n"
    )
    assert parse_handoff_mappings(body_3b) == []
    # 3C: Multiline <pre\nclass="example"> must not inject mappings
    body_3c = (
        '<pre\nclass="example">\n'
        "Bei Route `fake`: `output/x.md -> arbeitsschritt:y:material/x.md`.\n"
        "</pre>\n"
    )
    assert parse_handoff_mappings(body_3c) == []
    # 3D: Multiline inline code span containing <!-- must not open a comment
    body_3d = (
        "Example `code\n"
        "<!-- ` end.\n"
        "Bei Route `real`: `output/real.md -> arbeitsschritt:next:material/real.md`.\n"
    )
    assert parse_handoff_mappings(body_3d) == [
        HandoffMapping("real", "output/real.md", "next", "material/real.md")
    ]
    # 3E: HTML <textarea> must not inject mappings
    body_3e = (
        "<textarea>\n"
        "Bei Route `fake`: `output/x.md -> arbeitsschritt:y:material/x.md`.\n"
        "</textarea>\n"
    )
    assert parse_handoff_mappings(body_3e) == []
