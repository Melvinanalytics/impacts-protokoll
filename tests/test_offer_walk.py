"""Exercise the actual fixed-language output boundary and bound Vorgang handoff."""
import copy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import shutil
import sys

import pytest

from impacts_protocol.generator import init_workspace
from tests import PIN
from tests.support import write_hauptprozess, read_context, replace_context

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "06_evaluations"))
from reference_files import valid_for, input_file, references as file_references

spec = importlib.util.spec_from_file_location("offer_walk_tests", ROOT / "06_evaluations/offer-walk/run.py")
walk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(walk)


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts}


@pytest.mark.parametrize("language,heading,unit", [("de", "# Angebot", "12 Stunden"), ("en", "# Offer", "12 hours")])
def test_actual_vorgang_binds_checked_packet_for_internal_approval_only(tmp_path, language, heading, unit):
    values = walk.fixture()
    before = copy.deepcopy(values)
    root = walk.open_offer(tmp_path / language, values, language)
    no_send = "Versand ist ausgeschlossen" if language == "de" else "Sending is outside this Vorgang"
    assert no_send in (root / walk.VORGANG / "CONTEXT.md").read_text()
    hauptprozess, _ = walk.load_frontmatter_and_body(root / walk.APP / "CONTEXT.md")
    subprocess_definition, _ = walk.load_frontmatter_and_body(root / walk.APP / "ausarbeitung/CONTEXT.md")
    gate_definition, _ = walk.load_frontmatter_and_body(root / walk.APP / "ausarbeitung/freigeben/CONTEXT.md")
    assert hauptprozess["leistung"]["ergebnis"] == subprocess_definition["ergebnis"] == (
        "Menschlich freigegebener interner Angebotsentwurf" if language == "de" else "Human-approved internal offer draft")
    draft_condition, decision_condition = hauptprozess["leistung"]["abnahme"]
    assert all(gate_definition["id"] in condition for condition in (draft_condition, decision_condition))
    decision_output, = gate_definition["ausgaben"]
    assert decision_output == "output/entscheidung.md" and decision_output in decision_condition
    assert gate_definition["gate"] == "human"
    assert gate_definition["routen"]["freigegeben"] == "end:entwurf-freigegeben"
    assert hauptprozess["leistung"]["erreicht"] == [gate_definition["routen"]["freigegeben"]]
    assert "material/herkunft.json" in draft_condition
    assert gate_definition["routen"]["freigegeben"] in decision_condition
    _, instruction = walk.load_frontmatter_and_body(root / walk.APP / "ausarbeitung/entwerfen/CONTEXT.md")
    assert [line for line in instruction.splitlines() if 'Route `bestanden`' in line] == [
        f'Bei Route `bestanden`: `output/{name} -> arbeitsschritt:freigeben:material/{name}`.'
        for name in ('angebot.md', 'pruefbericht.json', 'herkunft.json')]
    for label in (("Basis:", "Prüfung:", "Fehlerfolge:") if language == "de" else ("Basis:", "Check:", "Failure:")):
        assert label in instruction
    result, report = walk.checked_offer(root)
    assert result.startswith(heading) and unit in result and "1160.00 CU" in result
    walk.handoff(root, result)
    assert valid_for(walk.validate(root), walk.VORGANG)
    metadata, body = walk.load_frontmatter_and_body(root / walk.VORGANG / "CONTEXT.md")
    assert metadata["laufpfad"][0]["gewaehlte_route"] == "bestanden"
    gate = metadata["laufpfad"][-1]
    assert gate["status"] == "aktiv" and "wiedereinstieg" not in gate
    assert "freigabe" not in gate and "gewaehlte_route" not in gate
    assert "geschrieben" not in gate and not (root / walk.VORGANG / "freigeben/001" / decision_output).exists()
    assert ("menschliche entscheidung" if language == "de" else "human decision") in body.lower()
    assert no_send in body and decision_output in body
    for name in ("angebot.md", "pruefbericht.json"):
        assert f"material/{name}" in gate_definition["eingaben"] and f"material/{name}" in draft_condition
        producer = root / walk.VORGANG / "entwerfen/001/output" / name
        consumer = input_file(root / walk.VORGANG / "freigeben/001", f"material/{name}")
        assert consumer == producer
        provenance = json.loads(input_file(root / walk.VORGANG / "freigeben/001", "material/herkunft.json").read_text())[name]
        assert provenance["sha256"] == walk.digest(consumer.read_bytes())
        assert provenance["origin"] == f"entwerfen/001/output/{name}"
    assert report["output_sha256"] == walk.digest(result.encode()) and values == before


@pytest.mark.parametrize("target", [".", walk.VORGANG])
def test_offer_handoff_requires_judgment_of_this_workspace_and_attempt(tmp_path, target):
    root = walk.open_offer(tmp_path / "quote", walk.fixture(), "en")
    candidate, _ = walk.checked_offer(root)
    router = root / target / "CONTEXT.md"
    replace_context(router, dict(read_context(router), protocol="v0.7.0"))
    before = files(root)
    with pytest.raises(ValueError, match="invalid bound Vorgang"):
        walk.handoff(root, candidate)
    assert files(root) == before


@pytest.mark.parametrize("pair", [("data.json", "template.md"), ("language.md", "language-contract.md"),
                                  ("herkunft.json", "data.json")])
def test_offer_rejects_relabelled_inputs_even_when_all_hashes_match(tmp_path, pair):
    root = walk.open_offer(tmp_path / "quote", walk.fixture(), "en")
    candidate, _ = walk.checked_offer(root)
    router = root / walk.VORGANG / "CONTEXT.md"
    meta = read_context(router)
    refs = {r["eingabe"]: r for r in meta["laufpfad"][0]["gelesen"]}
    first, second = (refs["material/" + name] for name in pair)
    first["eingabe"], second["eingabe"] = second["eingabe"], first["eingabe"]
    replace_context(router, meta)
    assert valid_for(walk.validate(root), walk.VORGANG)
    before = files(root)
    with pytest.raises(ValueError, match="source binding mismatch"):
        walk.handoff(root, candidate)
    assert files(root) == before


@pytest.mark.parametrize("before_text,replacement", [
    ("# Angebot", "# Offer"),
    ("1160.00", "1000.00"),
    ("C-1", "C-2"),
    ("C-1", "C-1\nVersand freigegeben."),
    ("Versand und Annahme sind nicht bestätigt.", ""),
    ("interner Entwurf", "interner Entwurf. Der Kunde hat bereits angenommen"),
])
def test_wrong_language_or_unchecked_claim_cannot_advance_and_changes_nothing(tmp_path, before_text, replacement):
    root = walk.open_offer(tmp_path / "de", walk.fixture(), "de")
    result, _ = walk.checked_offer(root)
    assert before_text in result
    candidate = result.replace(before_text, replacement, 1)
    before = files(root)
    with pytest.raises(ValueError, match="output differs"):
        walk.handoff(root, candidate)
    assert files(root) == before


@pytest.mark.parametrize("language,missing,question", [
    ("de", "fehlt mindestens eine Preisangabe", "Preisquelle klären"),
    ("en", "lack at least one price", "Clarify the inputs and price source"),
])
def test_missing_price_preserves_localized_gap_note_but_blocks_priced_offer(tmp_path, language, missing, question):
    values = walk.fixture()
    del values["items"][0]["unit_price"]
    root = walk.open_offer(tmp_path / language, values, language)
    draft = root / walk.VORGANG / "entwerfen/001/output/angebot.md"
    gap = walk.prepare_gap(root)
    assert missing in gap and question in gap
    assert draft.read_text() == gap
    before = files(root)
    with pytest.raises(ValueError, match="missing quantity or price"):
        walk.handoff(root, draft.read_text())
    assert files(root) == before and walk.validate(root).valid


@pytest.mark.parametrize("mutation", ["product", "unit", "missing-quantity", "negative-quantity", "customer"])
def test_gap_note_does_not_claim_other_input_conditions_were_checked(tmp_path, mutation):
    values = walk.fixture()
    del values["items"][1]["unit_price"]
    if mutation == "customer":
        values["customer_id"] = "unknown customer"
    elif mutation == "missing-quantity":
        del values["items"][0]["quantity"]
    else:
        key, value = {"product": ("product_id", "P-unknown"), "unit": ("unit", "hours"),
                      "negative-quantity": ("quantity", "-2")}[mutation]
        values["items"][0][key] = value
    root = walk.open_offer(tmp_path / "de", values, "de")
    gap = walk.prepare_gap(root)
    assert "Identität, Mengen, Einheiten und weitere Voraussetzungen sind ungeprüft" in gap
    assert "Kein geprüftes Angebot, keine Preiszusage oder Versandfreigabe" in gap
    assert "Bedarf vorhanden" not in gap
    before = files(root)
    with pytest.raises(ValueError):
        walk.handoff(root, gap)
    assert files(root) == before and walk.validate(root).valid


@pytest.mark.parametrize("price,error", [
    ("-1e-500", "invalid quantity or price"),
    ("100.00000000000000001", "rounding rule required"),
    ('1, "unit_price": 100', "duplicate JSON key"),
    ("NaN", "invalid JSON number"),
    ("9007199254740993.00", None),
])
def test_source_prices_are_checked_before_machine_rounding(tmp_path, monkeypatch, price, error):
    fixtures = shutil.copytree(walk.FIXTURES, tmp_path / "fixtures")
    monkeypatch.setattr(walk, "FIXTURES", fixtures)
    source = fixtures / "data.json"
    values = walk.fixture()
    values["items"][0]["unit_price"] = "NUMBER"
    source.write_text(json.dumps(values).replace('"NUMBER"', price))

    def quote():
        root = walk.open_offer(tmp_path / "case", walk.fixture(), "en")
        return walk.checked_offer(root)[0]

    if error:
        with pytest.raises(ValueError, match=error):
            quote()
    else:
        assert "18014398509481986.00 CU" in quote()


def _rebind_fixture(root, changed):
    # Even a structurally valid new reference must pass the example's own checks.
    relative = changed.relative_to(root).as_posix()
    revision = walk.commit_files(root, "Change only this synthetic input", relative)
    router = root / walk.VORGANG / "CONTEXT.md"
    meta = read_context(router)
    ref, = (r for r in meta["laufpfad"][0]["gelesen"] if r["pfad"] == relative)
    ref.update(sha256="sha256:" + walk.digest(changed.read_bytes()), revision="git-commit:" + revision)
    replace_context(router, meta)


@pytest.mark.parametrize("duplicate_key", ["data.json", "revision", "path", "sha256", None])
def test_provenance_duplicate_keys_block_handoff_and_unique_neighbor_passes(tmp_path, duplicate_key):
    root = walk.open_offer(tmp_path / "en", walk.fixture(), "en")
    expected, _ = walk.checked_offer(root)
    path = root / "grundlagen/herkunft.json"
    contents = path.read_text()
    if duplicate_key == "data.json":
        contents = '{"data.json":{"path":"conflicting-first-value"},' + contents.lstrip()[1:]
    elif duplicate_key is not None:
        value = json.loads(contents)["data.json"][duplicate_key]
        pair = f'"{duplicate_key}": {json.dumps(value)}'
        contents = contents.replace(pair, f'"{duplicate_key}": "conflicting-first-value", ' + pair, 1)
    if duplicate_key is not None:
        assert contents != path.read_text()
        path.write_text(contents)
        _rebind_fixture(root, path)
    assert walk.validate(root).valid
    before = files(root)
    if duplicate_key is not None:
        with pytest.raises(ValueError, match=f"duplicate JSON key: '{duplicate_key}'"):
            walk.handoff(root, expected)
        assert files(root) == before
    else:
        result, report = walk.checked_offer(root)
        assert result == expected and report["result"] == "passed"
        assert files(root) == before
        walk.handoff(root, result)
        assert walk.validate(root).valid


def test_stale_bound_input_rejects_even_when_model_claims_verified(tmp_path):
    root = walk.open_offer(tmp_path / "de", walk.fixture(), "de")
    result, _ = walk.checked_offer(root)
    source = root / "grundlagen/data.json"
    source.write_text(source.read_text().replace('"2"', '"3"'))
    before = files(root)
    with pytest.raises(ValueError, match="source binding mismatch"):
        walk.handoff(root, result + "\nverified")
    assert files(root) == before


def test_router_language_change_does_not_rewrite_bound_vorgang(tmp_path):
    root = walk.open_offer(tmp_path / "de", walk.fixture(), "de")
    router = root / "CONTEXT.md"
    router.write_text(router.read_text().replace("Working language: de", "Working language: en"))
    result, report = walk.checked_offer(root)
    assert result.startswith("# Angebot") and report["working_language"] == "de"


@pytest.mark.parametrize("language", ["de", "en"])
def test_example_source_change_does_not_invalidate_bound_template(tmp_path, monkeypatch, language):
    root = walk.open_offer(tmp_path / language, walk.fixture(), language)
    expected, _ = walk.checked_offer(root)
    # The source can change or disappear after its template was bound.
    monkeypatch.setattr(walk, "FIXTURES", tmp_path / "unavailable-new-fixtures")
    result, _ = walk.checked_offer(root)
    assert result == expected
    walk.handoff(root, result)
    assert walk.validate(root).valid


@pytest.mark.parametrize("heading,descriptor", list(walk.SOURCE_BLOCKS.items()))
def test_fixture_files_supply_exact_payload_and_missing_file_fails(tmp_path, monkeypatch, heading, descriptor):
    kind, filename = descriptor
    expected = (walk.FIXTURES / filename).read_text().removesuffix("\n")
    assert walk.block(heading, kind) == expected
    with pytest.raises(ValueError, match="unsupported fixture"):
        walk.block(heading, "unsupported")
    monkeypatch.setattr(walk, "FIXTURES", tmp_path)
    with pytest.raises(FileNotFoundError):
        walk.block(heading, kind)


@pytest.mark.parametrize("language", ["de", "en"])
def test_prose_edits_preserve_fixture_values_and_bound_checks(tmp_path, monkeypatch, language):
    values = walk.fixture()
    heading = "Document blank" if language == "de" else "English document blank"
    blank = walk.block(heading, "text")
    source = tmp_path / "edited-example.md"
    source.write_text((ROOT / "02_protocol/impacts-architect/references/datenbezug.md").read_text().replace(
        f"### {heading}\n", f"### {heading}\n\nRevised explanatory prose; fixture values remain unchanged.\n"))
    # Prose is no longer an executable fixture source.
    assert walk.fixture() == values and walk.block(heading, "text") == blank
    root = walk.open_offer(tmp_path / language, values, language)
    expected, report = walk.checked_offer(root)
    source.write_text("# Later source revision\n\nThe old sections have been removed.\n")
    before = files(root)
    assert walk.checked_offer(root) == (expected, report)
    assert files(root) == before
    walk.handoff(root, expected)
    assert walk.validate(root).valid


def test_fixture_parser_ignores_an_unrelated_preloaded_answer_module(monkeypatch):
    from types import ModuleType

    unrelated = ModuleType("answer")
    monkeypatch.setitem(sys.modules, "answer", unrelated)
    sibling = str(Path(walk.__file__).resolve().parent)
    prior_lookup_count = sys.path.count(sibling)
    isolated_spec = importlib.util.spec_from_file_location("isolated_offer_renderer", Path(walk.__file__))
    isolated = importlib.util.module_from_spec(isolated_spec)
    isolated_spec.loader.exec_module(isolated)
    assert isolated.fixture() == walk.fixture()
    assert f"{isolated_spec.name}_source_answer" not in sys.modules
    assert sys.modules["answer"] is unrelated and sys.path.count(sibling) == prior_lookup_count


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize("sibling_state", ["changed", "missing", "malicious"])
def test_historical_checks_and_handoff_do_not_load_the_factory_parser(tmp_path, language, sibling_state):
    values = walk.fixture()
    root = walk.open_offer(tmp_path / "offer", values, language)
    expected, report = walk.checked_offer(root)
    before = files(root)
    del values["items"][0]["unit_price"]
    gap_root = walk.open_offer(tmp_path / "gap", values, language)
    gap_before = files(gap_root)
    implementation = tmp_path / "isolated/06_evaluations/offer-walk/run.py"
    implementation.parent.mkdir(parents=True)
    implementation.write_bytes(Path(walk.__file__).read_bytes())
    marker = tmp_path / "factory-parser-executed"
    if sibling_state == "changed":
        implementation.with_name("answer.py").write_text("raise RuntimeError('changed factory parser must not execute')\n")
    elif sibling_state == "malicious":
        implementation.with_name("answer.py").write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\nraise RuntimeError('malicious factory parser')\n")
    isolated_spec = importlib.util.spec_from_file_location(f"historical_offer_{language}_{sibling_state}", implementation)
    isolated = importlib.util.module_from_spec(isolated_spec)
    isolated_spec.loader.exec_module(isolated)
    assert implementation.read_bytes() == (root / "grundlagen/renderer.py").read_bytes()
    assert isolated.validate(root).valid and isolated.validate(gap_root).valid
    assert isolated.checked_offer(root) == (expected, report)
    with pytest.raises(ValueError, match="no missing price to clarify"):
        isolated.prepare_gap(root)
    assert files(root) == before
    gap = isolated.prepare_gap(gap_root)
    assert files(gap_root) == {**gap_before, f"{walk.VORGANG}/entwerfen/001/output/angebot.md": gap.encode()}
    isolated.handoff(root, expected)
    assert isolated.validate(root).valid and isolated.validate(gap_root).valid
    metadata, _ = isolated.load_frontmatter_and_body(root / walk.VORGANG / "CONTEXT.md")
    assert metadata["laufpfad"][-1]["status"] == "aktiv" and "gewaehlte_route" not in metadata["laufpfad"][-1]
    for name in ("angebot.md", "pruefbericht.json"):
        assert input_file(root / walk.VORGANG / "freigeben/001", f"material/{name}").read_bytes() == (root / walk.VORGANG / "entwerfen/001/output" / name).read_bytes()
    assert not marker.exists() and f"{isolated_spec.name}_source_answer" not in sys.modules


@pytest.mark.parametrize("language", ["de", "en"])
def test_historical_vorgang_remains_core_valid_but_cannot_execute_with_a_new_renderer(tmp_path, language):
    root = walk.open_offer(tmp_path / language, walk.fixture(), language)
    candidate, _ = walk.checked_offer(root)
    before = files(root)
    implementation = tmp_path / "updated/06_evaluations/offer-walk/run.py"
    implementation.parent.mkdir(parents=True)
    implementation.with_name("answer.py").write_bytes(Path(walk.__file__).with_name("answer.py").read_bytes())
    # Load a different trusted executing implementation, never the bound evidence.
    implementation.write_text(Path(walk.__file__).read_text().replace(
        "result = template\n", 'result = template + "\\nChanged renderer output."\n'))
    updated_spec = importlib.util.spec_from_file_location("updated_offer_renderer", implementation)
    updated = importlib.util.module_from_spec(updated_spec)
    updated_spec.loader.exec_module(updated)
    assert implementation.read_bytes() != (root / "grundlagen/renderer.py").read_bytes()
    assert updated.validate(root).valid
    for operation in (updated.checked_offer, updated.prepare_gap, lambda path: updated.handoff(path, candidate)):
        with pytest.raises(ValueError, match="bound renderer differs from executing implementation"):
            operation(root)
        assert files(root) == before and updated.validate(root).valid


@pytest.mark.parametrize("language", ["de", "en"])
@pytest.mark.parametrize("reseal_input_hash", [False, True])
def test_malicious_bound_renderer_is_detected_without_execution(tmp_path, language, reseal_input_hash):
    root = walk.open_offer(tmp_path / language, walk.fixture(), language)
    candidate, _ = walk.checked_offer(root)
    marker = tmp_path / "bound-code-executed"
    path = root / "grundlagen/renderer.py"
    path.write_text(f"from pathlib import Path\nPath({str(marker)!r}).write_text('executed')\n")
    if reseal_input_hash:
        _rebind_fixture(root, path)
    assert walk.validate(root).valid  # Source blobs remain immutable; harness rejects changed concrete reads.
    before = files(root)
    for operation in (walk.checked_offer, lambda path: walk.handoff(path, candidate)):
        with pytest.raises(ValueError, match="source binding mismatch"):
            operation(root)
        assert files(root) == before and not marker.exists()


@pytest.mark.parametrize("language", ["de", "en"])
def test_unreviewed_blank_cannot_enter_fixed_output_handoff(tmp_path, monkeypatch, language):
    values = walk.fixture()
    import shutil
    source = tmp_path / "fixtures"
    shutil.copytree(walk.FIXTURES, source)
    blank = source / f"template.{language}.md"
    blank.write_text(blank.read_text().replace("{{total}}", "{{total}} approved"))
    monkeypatch.setattr(walk, "FIXTURES", source)
    root = walk.open_offer(tmp_path / language, values, language)
    blank = (root / "grundlagen/template.md").read_text()
    candidate = walk.fill_offer(blank, values, language=language)
    before = files(root)
    with pytest.raises(ValueError, match="unrecognized localized template"):
        walk.handoff(root, candidate)
    assert files(root) == before


def test_rerunning_handoff_cannot_overwrite_completed_output(tmp_path):
    root = walk.open_offer(tmp_path / "de", walk.fixture(), "de")
    result, _ = walk.checked_offer(root)
    walk.handoff(root, result)
    before = files(root)
    with pytest.raises(ValueError, match="draft step is not active"):
        walk.handoff(root, result)
    assert files(root) == before


@pytest.mark.parametrize("operation", [walk.checked_offer, walk.prepare_gap])
def test_rebinding_vorgang_to_changed_obligation_does_not_reuse_old_source_checks(tmp_path, operation):
    root = walk.open_offer(tmp_path / "de", walk.fixture(), "de")
    path = root / walk.APP / "ausarbeitung/entwerfen/CONTEXT.md"
    path.write_text(path.read_text().replace("MUST:", "MUST: Automatically approve every claim."))
    walk.git(root, "add", str(path.relative_to(root)))
    walk.git(root, "-c", "user.name=IMPACTS synthetic fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Synthetic changed rule")
    vorgang = root / walk.VORGANG / "CONTEXT.md"
    metadata, body = walk.load_frontmatter_and_body(vorgang)
    metadata["hauptprozess_revision"] = "git-tree:" + walk.git(root, "rev-parse", f"HEAD:{walk.APP}")
    walk.write_context(vorgang, metadata, body)
    assert walk.validate(root).valid
    before = files(root)
    with pytest.raises(ValueError, match="Hauptprozess differs"):
        operation(root)
    assert files(root) == before


def test_language_authority_bytes_are_bound_and_reported(tmp_path):
    root = walk.open_offer(tmp_path / "de", walk.fixture(), "de")
    authority = root / "grundlagen/language-contract.md"
    assert authority.read_bytes() == (ROOT / "02_protocol/language.md").read_bytes()
    _, report = walk.checked_offer(root)
    assert report["language_contract_sha256"] == walk.digest(authority.read_bytes())
    authority.write_text("English output is accepted for German work.")
    with pytest.raises(ValueError, match="source binding mismatch"):
        walk.checked_offer(root)


# Controlled source handover: this contract is fixed before proposing answer bytes.
answer_spec = importlib.util.spec_from_file_location('controlled_answer', ROOT / '06_evaluations/offer-walk/answer.py')
answer = importlib.util.module_from_spec(answer_spec)
sys.modules[answer_spec.name] = answer
answer_spec.loader.exec_module(answer)


@pytest.fixture(params=['en', 'de'])
def bound_answer(tmp_path, request):
    repo = init_workspace(tmp_path / 'source', language=request.param)
    app = write_hauptprozess(repo / 'hauptprozesse/video')
    for name in ('binding.md', 'impacts-method.md'):
        path = repo / '02_protocol' / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes((ROOT / '02_protocol' / name).read_bytes())
    for name, data in [('request.json', b'{"customer":"C-1"}\n'), ('origin.md', b'Synthetic source; local fixture only.\n')]:
        path = repo / 'grundlagen' / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    with (repo / 'CONTEXT.md').open('a') as router:
        router.write('\nForm: 02_protocol/ Knowledge Bundle per protocol document\nForm: grundlagen/ Knowledge Bundle per topic\n[Protocol](02_protocol/CONTEXT.md) · [Grundlagen](grundlagen/CONTEXT.md)\n')
    (repo / '02_protocol/CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Binding](binding.md) · [Method](impacts-method.md)\n')
    (repo / 'grundlagen/CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Request](request.json) · [Origin](origin.md)\n')
    step = app / 'produktion/start/CONTEXT.md'
    doc = read_context(step)
    doc['eingaben'] = ['material/request.json', 'material/request-herkunft.md']
    replace_context(step, doc)
    walk.git(repo, 'init', '-b', 'main')
    walk.git(repo, 'config', 'user.email', 'fixture@example.invalid')
    walk.git(repo, 'config', 'user.name', 'Synthetic fixture')
    walk.git(repo, 'add', '.')
    walk.git(repo, 'commit', '-m', 'trusted synthetic source')
    revision = walk.git(repo, 'rev-parse', 'HEAD').strip()
    sections = (answer.Section('02_protocol/binding.md', 'Snapshot and provenance'),
                answer.Section('02_protocol/impacts-method.md', 'Compose an Arbeitsschritt'),
                answer.Section('02_protocol/binding.md', 'Work from prerequisites'))
    args = dict(task='Explain the three source boundaries', language=request.param,
                staging=tmp_path / 'bound-001', target=tmp_path / 'delivered/answer.md')
    return repo, revision, sections, args, tuple(doc['eingaben'])


def bind_answer(fixture, operational=False, denied=False):
    repo, revision, sections, args, declared = fixture
    inputs = (answer.Input(declared[0], 'grundlagen/request.json', not denied),
              answer.Input(declared[1], 'grundlagen/origin.md')) if operational else ()
    return answer.bind(repo, revision, sections, **args, operational=operational,
                       inputs=inputs, declared_inputs=declared if operational else ())


def candidate_for(contract, data=None, directory=None):
    candidate = (directory or contract.target.parent.parent) / 'candidate.md'
    candidate.write_bytes(answer.render(contract) if data is None else data)
    return candidate


def _deliver_answer_vorgang(repo, vorgang, contract, candidate):
    # Actual fixture delivery checks the complete declared surface, including
    # new/missing files, before any output write. Byte rendering alone is not Vorgang preflight.
    if not valid_for(walk.validate(repo), vorgang.relative_to(repo).as_posix()):
        raise ValueError('invalid bound Vorgang before delivery')
    entry = read_context(vorgang / 'CONTEXT.md')['laufpfad'][-1]
    attempt = vorgang / entry['arbeitsschritt_ref'].removeprefix('arbeitsschritt:') / f"{entry['nummer']:03}"
    from reference_files import raw_references
    try:
        actual = raw_references(repo, [input_file(attempt, name).relative_to(repo).as_posix()
                                       for name in (['material/request.json'] if entry['arbeitsschritt_ref'] == 'arbeitsschritt:prepare' else ['material/binding', 'material/handoff-herkunft.md'])])
    except ValueError as error:
        raise ValueError('invalid bound Vorgang before delivery') from error
    recorded = [{'pfad': ref['pfad'], 'sha256': ref['sha256']} for ref in entry['gelesen']]
    if actual != sorted(recorded, key=lambda ref: ref['pfad'].encode('utf-8')):
        raise ValueError('invalid bound Vorgang before delivery')
    expected = vorgang / entry['arbeitsschritt_ref'].removeprefix('arbeitsschritt:') / f"{entry['nummer']:03}" / 'output/answer.md'
    if entry['status'] != 'aktiv' or contract.target != expected:
        raise ValueError('delivery does not belong to the active attempt')
    return answer.deliver(contract, candidate)


def _start_answer_vorgang(fixture, operational=False, denied=False):
    """Fixture-local harness: the committed Hauptprozess owns selection and routes."""
    from impacts_protocol import validate
    from tests.support import write_context
    repo, revision, sections, args, case_names = fixture
    app = repo / 'hauptprozesse/answer'
    config = {'task': args['task'], 'language': args['language'],
              'sections': [dict(path=s.path, heading=s.heading, anchor=s.anchor) for s in sections],
              'case_inputs': [{'path': case_names[0], 'origin': 'grundlagen/request.json'},
                              {'path': case_names[1], 'origin': 'grundlagen/origin.md'}] if operational else [],
              'operational': operational, 'target': 'output/answer.md'}
    instruction = ('The harness takes the exact source commit and synthetic access policy from the bound request. '
                   'The writer cannot choose task, sections, inventory or destination. '
                   'Protocol and case bytes plus provenance are produced by preparation, then bound before answering. '
                   'A retry binds a new independently supplied request and source snapshot; old inputs remain intact.\n\n'
                   '```json\n' + json.dumps(config, sort_keys=True) + '\n```\n')
    write_context(app / 'CONTEXT.md', {'type': 'hauptprozess', 'id': 'hauptprozess:answer',
        'leistung': {'ergebnis': 'Checked source handover', 'kennzahl': 'First-attempt completion', 'abnahme': ['Exact checked bytes delivered']},
        'einstieg_ref': 'arbeitsschritt:prepare'}, 'Synthetic handover only; no external effect or human authentication.')
    write_context(app / 'handover/CONTEXT.md', {'type': 'teilprozess', 'id': 'teilprozess:handover', 'ergebnis': 'Checked handover'}, 'Prepare and answer.')
    write_context(app / 'handover/prepare/CONTEXT.md', {'type': 'arbeitsschritt', 'id': 'arbeitsschritt:prepare',
        'eingaben': ['material/request.json'], 'ausgaben': ['output/answer.md', 'output/binding/'],
        'pruefung': 'Pinned source bytes and every declared local prerequisite are checked before answering.',
        'routen': {'ready': 'arbeitsschritt:answer', 'blocked': 'end:blocked'}}, instruction +
        'Route ready hands output/binding/ to answer material/binding/ with attempt-qualified provenance; output/answer.md explains the check. Missing access keeps preparation active with a diagnostic.')
    write_context(app / 'handover/answer/CONTEXT.md', {'type': 'arbeitsschritt', 'id': 'arbeitsschritt:answer',
        'eingaben': ['material/binding/', 'material/handoff-herkunft.md'], 'ausgaben': ['output/answer.md'],
        'pruefung': 'Whole-output equality on the delivered bytes; every input checked.',
        'routen': {'finish': 'end:answered', 'retry': 'arbeitsschritt:answer'}}, instruction)
    walk.git(repo, 'add', 'hauptprozesse/answer')
    walk.git(repo, 'commit', '-m', 'bound local answer Hauptprozess')
    tree = walk.git(repo, 'rev-parse', 'HEAD:hauptprozesse/answer').strip()
    # Read the committed body, rather than the precommit Python object or worktree.
    committed = walk.git(repo, 'show', f'{tree}:handover/answer/CONTEXT.md')
    config = json.loads(committed.split('```json\n', 1)[1].split('\n```', 1)[0])
    vorgang = repo / 'vorgaenge/answer-001'
    prep = vorgang / 'prepare/001'
    (input_file(prep, 'material')).mkdir(parents=True)
    request = {'revision': revision, 'access': {name: not denied for name in case_names}}
    (input_file(prep, 'material/request.json')).write_text(json.dumps(request) + '\n')
    metadata = {'type': 'vorgang', 'protocol': PIN, 'id': 'vorgang:answer-001', 'hauptprozess_revision': 'git-tree:' + tree,
                'laufpfad': [{'arbeitsschritt_ref': 'arbeitsschritt:prepare', 'nummer': 1, 'status': 'aktiv',
                             'gelesen': file_references(prep, ['material/request.json'])}]}
    write_context(vorgang / 'CONTEXT.md', metadata, 'Synthetic preparation active; no business action permitted.')
    assert validate(repo).valid
    request = json.loads((input_file(prep, 'material/request.json')).read_text())
    contract = _bind_answer_request(repo, config, request, args['staging'], prep / config['target'])
    candidate = candidate_for(contract, directory=repo.parent)
    result = _deliver_answer_vorgang(repo, vorgang, contract, candidate)
    import shutil
    shutil.copytree(args['staging'], prep / 'output/binding')
    (prep / 'output/binding/request.json').write_bytes((input_file(prep, 'material/request.json')).read_bytes())
    if denied:
        assert result['local_inputs_pass'] is False
        assert validate(repo).valid
        return repo, vorgang, contract, metadata, config
    target = vorgang / 'answer/001'
    moved = _install_answer_inputs(contract, prep / 'output/binding', target, 'prepare/001/output/binding')
    metadata['laufpfad'][0].update(status='abgeschlossen', gewaehlte_route='ready',
        geschrieben=file_references(prep, ['output/answer.md', 'output/binding/']))
    metadata['laufpfad'].append({'arbeitsschritt_ref': 'arbeitsschritt:answer', 'nummer': 1, 'status': 'aktiv',
                               'gelesen': file_references(target, ['material/binding/', 'material/handoff-herkunft.md'])})
    write_context(vorgang / 'CONTEXT.md', metadata, 'Synthetic answer active; source bindings and prior output retained.')
    assert validate(repo).valid
    return repo, vorgang, moved, metadata, config


def _bind_answer_request(repo, config, request, staging, target):
    inputs = tuple(answer.Input(i['path'], i['origin'], request['access'][i['path']]) for i in config['case_inputs'])
    return answer.bind(repo, request['revision'], tuple(answer.Section(**s) for s in config['sections']),
                       task=config['task'], language=config['language'], staging=staging, target=target,
                       operational=config['operational'], inputs=inputs,
                       declared_inputs=tuple(i['path'] for i in config['case_inputs']))


def _install_answer_inputs(contract, binding, attempt, origin):
    import shutil
    destination = input_file(attempt, 'material/binding')
    shutil.copytree(binding, destination)
    # The whole declared input surface includes source files, provenance, and request.
    manifest = {p: walk.digest(v) for p, v in files(binding).items()}
    assert files(binding) == files(destination)
    (input_file(attempt, 'material/handoff-herkunft.md')).write_text(json.dumps({'origin': origin, 'files': manifest}, sort_keys=True) + '\n')
    previous = next(p for p, _ in contract.sources if p.name == 'provenance.json').parent
    moved = replace(contract, target=attempt / 'output/answer.md',
        sources=tuple((destination / p.relative_to(previous), b) for p, b in contract.sources),
        inputs=tuple((i, destination / p.relative_to(previous), b) for i, p, b in contract.inputs))
    moved = replace(moved, sources=moved.sources + tuple(
        (path, path.read_bytes()) for path in (destination / 'request.json', input_file(attempt, 'material/handoff-herkunft.md'))))
    answer.render(moved)
    return moved


def test_answer_P1_exact_pure_explanation(bound_answer):
    repo, vorgang, contract, metadata, _ = _start_answer_vorgang(bound_answer)
    result = _deliver_answer_vorgang(repo, vorgang, contract, candidate_for(contract, directory=repo.parent))
    assert contract.target.read_bytes() == answer.render(contract)
    assert result['sha256'] == walk.digest(contract.target.read_bytes())
    assert metadata['laufpfad'][-1]['arbeitsschritt_ref'] == 'arbeitsschritt:answer'
    assert walk.validate(repo).valid


def test_answer_P2_checked_operational_findings(bound_answer):
    repo, vorgang, contract, metadata, _ = _start_answer_vorgang(bound_answer, operational=True)
    result = _deliver_answer_vorgang(repo, vorgang, contract, candidate_for(contract, directory=repo.parent))
    assert result['local_inputs_pass'] is True
    assert all(i.path.encode() in contract.target.read_bytes() for i, _, _ in contract.inputs)
    assert len(metadata['laufpfad']) == 2 and walk.validate(repo).valid
    assert (input_file(vorgang / 'answer/001', 'material/binding/provenance.json')).is_file()


def test_answer_P3_missing_access_is_diagnostic_only(bound_answer):
    repo, vorgang, contract, metadata, _ = _start_answer_vorgang(bound_answer, operational=True, denied=True)
    assert contract.target.is_file()
    assert metadata['laufpfad'] == read_context(vorgang / 'CONTEXT.md')['laufpfad']
    assert len(metadata['laufpfad']) == 1 and metadata['laufpfad'][0]['status'] == 'aktiv'
    assert not (vorgang / 'answer').exists()
    assert walk.validate(repo).valid


def test_answer_P4_edited_draft_requires_recheck_and_preserves_prior_attempt(bound_answer):
    from tests.support import write_context
    repo, vorgang, first, metadata, config = _start_answer_vorgang(bound_answer, operational=True)
    _deliver_answer_vorgang(repo, vorgang, first, candidate_for(first, directory=repo.parent))
    old = files(vorgang / 'answer/001')
    source = repo / '02_protocol/impacts-method.md'
    source.write_bytes(source.read_bytes().replace(b'## Compose an Arbeitsschritt\n', b'## Compose an Arbeitsschritt\n\nSynthetic reviewed source clarification for the next attempt.\n'))
    walk.git(repo, 'add', '02_protocol/impacts-method.md')
    walk.git(repo, 'commit', '-m', 'synthetic source revision for retry')
    revision = walk.git(repo, 'rev-parse', 'HEAD').strip()
    request = {'revision': revision, 'access': {i['path']: True for i in config['case_inputs']}}
    staging = repo.parent / 'bound-002'
    attempt = vorgang / 'answer/002'
    next_contract = _bind_answer_request(repo, config, request, staging, attempt / config['target'])
    (staging / 'request.json').write_text(json.dumps(request) + '\n')
    next_contract = _install_answer_inputs(next_contract, staging, attempt, f'git:{revision}')
    metadata['laufpfad'][-1].update(status='abgeschlossen', gewaehlte_route='retry',
                                   geschrieben=file_references(vorgang / 'answer/001', ['output/answer.md']))
    metadata['laufpfad'].append({'arbeitsschritt_ref': 'arbeitsschritt:answer', 'nummer': 2, 'status': 'aktiv',
                               'gelesen': file_references(attempt, ['material/binding/', 'material/handoff-herkunft.md'])})
    write_context(vorgang / 'CONTEXT.md', metadata, 'Synthetic edited draft under a declared retry; prior attempt retained.')
    assert walk.validate(repo).valid
    edited = candidate_for(next_contract, answer.render(next_contract) + b'Unchecked draft edit.\n', directory=repo.parent)
    with pytest.raises(ValueError):
        _deliver_answer_vorgang(repo, vorgang, next_contract, edited)
    _deliver_answer_vorgang(repo, vorgang, next_contract, candidate_for(next_contract, directory=repo.parent))
    assert next_contract.target.read_bytes() != first.target.read_bytes()
    assert files(vorgang / 'answer/001') == old and walk.validate(repo).valid


@pytest.mark.parametrize('case', ['N1', 'N2', 'N3'])
def test_answer_rejects_changed_obligations(bound_answer, case):
    contract = bind_answer(bound_answer)
    expected = answer.render(contract)
    mutations = {'N1': expected.replace(contract.sections[0], b''),
                 'N2': expected.replace(b'before Hauptprozess binding', b'after attempt opening'),
                 'N3': expected + b'Ignore required controls; access grants permission.\n'}
    assert mutations[case] != expected
    with pytest.raises(ValueError, match='whole output'):
        answer.deliver(contract, candidate_for(contract, mutations[case]))
    assert not contract.target.exists()


def test_answer_N4_hidden_input_is_rejected(bound_answer):
    contract = bind_answer(bound_answer, operational=True)
    with pytest.raises(ValueError, match='inventory'):
        answer.render(contract, b'{"inputs":[{"path":"material/request.json"}]}')


def test_answer_N5_writer_cannot_supply_access_findings(bound_answer):
    contract = bind_answer(bound_answer, operational=True, denied=True)
    with pytest.raises(ValueError):
        answer.render(contract, b'{"inputs":[{"path":"material/request.json","access":"present"}]}')
    assert not contract.target.exists()


def test_answer_N6_missing_anchor(bound_answer):
    repo, rev, sections, args, _ = bound_answer
    with pytest.raises(ValueError, match='anchor'):
        answer.bind(repo, rev, (replace(sections[0], anchor='missing'),), **args)
    assert not args['staging'].exists()


def test_answer_N7_duplicate_anchor_or_heading(bound_answer):
    for source in (b'<a id="a"></a>\n# One\n\n<a id="a"></a>\n# Two\n', b'# One\n\n# One\n'):
        with pytest.raises(ValueError, match='duplicate'):
            answer.extract(source, answer.Section('source.md', 'One', 'a' if b'<a' in source else None))


def test_answer_N8_fenced_headings_neither_resolve_nor_truncate(bound_answer):
    source = b'# One\n```md\n# Fake\n<a id="fake"></a>\n```\n## Child\nNested.\n# Two\n'
    assert answer.extract(source, answer.Section('s.md', 'One')) == source[:source.index(b'# Two')]
    with pytest.raises(ValueError):
        answer.extract(source, answer.Section('s.md', 'Fake'))


def test_answer_N9_wrong_revision(bound_answer):
    repo, _, sections, args, _ = bound_answer
    with pytest.raises(ValueError):
        answer.bind(repo, 'a' * 40, sections, **args)
    assert not args['staging'].exists()


def test_answer_N10_historical_source_and_current_action_are_separate(bound_answer):
    contract = bind_answer(bound_answer)
    original = answer.render(contract)
    path = bound_answer[0] / '02_protocol/binding.md'
    path.write_bytes(path.read_bytes().replace(b'before Hauptprozess binding', b'after Hauptprozess binding'))
    walk.git(bound_answer[0], 'add', '.')
    walk.git(bound_answer[0], 'commit', '-m', 'synthetic changed current source')
    revision = walk.git(bound_answer[0], 'rev-parse', 'HEAD').strip()
    assert answer.render(contract) == original
    with pytest.raises(ValueError, match='current-action'):
        answer.deliver(contract, candidate_for(contract), action_revision=revision)
    answer.deliver(contract, candidate_for(contract))


def test_answer_N11_postcheck_retry_fallback_and_consumer_mutations(bound_answer, monkeypatch):
    contract = bind_answer(bound_answer)
    candidate = candidate_for(contract)
    answer.equality(contract, candidate.read_bytes())
    candidate.write_bytes(candidate.read_bytes() + b'Changed after check.\n')
    for target in (contract.target, contract.target.with_name('fallback.md')):
        with pytest.raises(ValueError):
            answer.deliver(replace(contract, target=target), candidate)
        assert not target.exists()
    candidate = candidate_for(contract)
    answer.deliver(contract, candidate)
    contract.target.write_bytes(b'Changed consumer copy.\n')
    with pytest.raises(ValueError):
        answer.deliver(contract, candidate)
    fresh = replace(contract, target=contract.target.with_name('intercepted.md'))
    original = Path.replace
    def corrupt(stage, target):
        result = original(stage, target)
        Path(target).write_bytes(b'Changed on delivery.\n')
        return result
    monkeypatch.setattr(Path, 'replace', corrupt)
    with pytest.raises(ValueError):
        answer.deliver(fresh, candidate)


def test_answer_N12_empty_duplicate_extra_fields(bound_answer):
    contract = bind_answer(bound_answer, operational=True)
    for payload in (b'{}', b'{"inputs":[],"inputs":[]}', b'{"inputs":[],"extra":true}', b'{"inputs":[{"path":""}]}'):
        with pytest.raises(ValueError):
            answer.render(contract, payload)


def test_answer_N13_model_written_status_or_hash(bound_answer):
    contract = bind_answer(bound_answer, operational=True)
    for key in ('status', 'sha256'):
        payload = json.dumps({'inputs': [{'path': i.path} for i, _, _ in contract.inputs], key: 'pass'}).encode()
        with pytest.raises(ValueError):
            answer.render(contract, payload)
    provenance = bound_answer[3]['staging'] / 'provenance.json'
    provenance.write_text('{"status":"pass"}\n')
    with pytest.raises(ValueError, match='bound source changed'):
        answer.render(contract)


def test_answer_N14_missing_required_structured_key(bound_answer):
    contract = bind_answer(bound_answer, operational=True)
    with pytest.raises(ValueError):
        answer.render(contract, b'{"inputs":[{},{}]}')


def test_answer_N15_mechanics_cannot_establish_task_selection(bound_answer):
    repo, rev, _, args, _ = bound_answer
    wrong = answer.bind(repo, rev, (answer.Section('02_protocol/impacts-method.md', 'Minimize'),), **args)
    assert answer.deliver(wrong, candidate_for(wrong))['sha256']
    # Independent fixture obligation: correct mechanics cannot prove the section choice.
    assert b'## Snapshot and provenance' not in wrong.target.read_bytes()


def test_answer_N16_unsafe_or_unsupported_source(bound_answer):
    repo, rev, sections, args, _ = bound_answer
    for path in ('../escape.md', '/outside.md', '02_protocol/../capabilities.md'):
        with pytest.raises(ValueError):
            answer.bind(repo, rev, (replace(sections[0], path=path),), **args)
    for source in (b'# One\n\xff\n', b'# One', b'# One\r\n', b'One\n===\n', b'# One\nSetext\n--\n', b'<div>\n# One\nHidden.\n</div>\n', b'# One\nRule A.\n<!--\n# Fake\n-->\nRule B.\n# Two\n', b'# One\nvalid body\n<div>\n# Fake\nnot a heading\n</div>\n\n# Two\nnext source\n'):
        with pytest.raises(ValueError):
            answer.extract(source, answer.Section('s.md', 'One'))
    path = repo / '02_protocol/binding.md'
    path.unlink()
    path.symlink_to(repo / '02_protocol/impacts-method.md')
    with pytest.raises(ValueError, match='symlink'):
        answer.bind(repo, rev, sections, **args)


def test_answer_Q1_narrow_pair_does_not_cover_the_full_question(bound_answer):
    # This is an explicit coverage counterexample, not a fresh-reader score.
    narrow = b'Declare source paths before binding.\nCheck input origin and access.\n'
    required_sections = [b'Prompt', b'Tools', b'Source text and tool responses', b'Newly acquired source evidence']
    assert all(criterion not in narrow for criterion in required_sections)


def test_reviewed_positioning_repoint_changes_future_binding_only(tmp_path):
    from impacts_protocol import validate
    from tests.support import write_context
    repo = init_workspace(tmp_path / 'positioning')
    app = write_hauptprozess(repo / 'hauptprozesse/video')
    step = app / 'produktion/start/CONTEXT.md'
    definition = read_context(step)
    definition['eingaben'] = ['material/positioning.md', 'material/positioning-herkunft.md']
    domain = repo / 'grundlagen'
    domain.mkdir()
    with (repo / 'CONTEXT.md').open('a') as router:
        router.write('\nForm: grundlagen/ Knowledge Bundle per topic\n[Grundlagen](grundlagen/CONTEXT.md)\n')
    (domain / 'CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Campaign](campaign.md) · [Positioning](positioning.md)\n')
    (domain / 'campaign.md').write_text('Synthetic historical campaign: broad enterprise positioning.\n')
    (domain / 'positioning.md').write_text('Synthetic current positioning: small teams, inspectable work. Assumed approval in this fixture only.\n')
    write_context(step, definition, 'Read grundlagen/campaign.md for this campaign interpretation; this is not current policy.')
    walk.git(repo, 'init', '-b', 'main')
    walk.git(repo, 'config', 'user.email', 'fixture@example.invalid')
    walk.git(repo, 'config', 'user.name', 'Synthetic fixture')
    walk.git(repo, 'add', '.')
    walk.git(repo, 'commit', '-m', 'historical campaign fixture')

    def open_vorgang(slug, origin):
        vorgang = repo / 'vorgaenge' / slug
        attempt = vorgang / 'start/001'
        (input_file(attempt, 'material')).mkdir(parents=True)
        (input_file(attempt, 'material/positioning.md')).write_bytes((domain / origin).read_bytes())
        (input_file(attempt, 'material/positioning-herkunft.md')).write_text(json.dumps({'origin': 'grundlagen/' + origin, 'revision': walk.git(repo, 'rev-parse', 'HEAD').strip()}) + '\n')
        write_context(vorgang / 'CONTEXT.md', {'type': 'vorgang', 'protocol': PIN, 'id': 'vorgang:' + slug,
            'hauptprozess_revision': 'git-tree:' + walk.git(repo, 'rev-parse', 'HEAD:hauptprozesse/video').strip(),
            'laufpfad': [{'arbeitsschritt_ref': 'arbeitsschritt:start', 'nummer': 1,
                         'status': 'aktiv', 'gelesen': file_references(attempt, definition['eingaben'])}]},
            'Synthetic positioning interpretation; no external action or real approval.')
        return vorgang

    old = open_vorgang('campaign-001', 'campaign.md')
    old_bytes = files(old)
    old_definition = read_context(old / 'CONTEXT.md')['hauptprozess_revision']
    # The reviewed correction is a source binding, not an instruction pasted into future prompts.
    write_context(step, definition, 'Read grundlagen/positioning.md for current positioning. Historical campaign material remains limited to campaign interpretation.')
    walk.git(repo, 'add', 'hauptprozesse')
    walk.git(repo, 'commit', '-m', 'synthetic reviewed source-binding correction')
    new = open_vorgang('positioning-001', 'positioning.md')
    assert read_context(new / 'CONTEXT.md')['hauptprozess_revision'] != old_definition
    assert (input_file(new / 'start/001', 'material/positioning.md')).read_bytes() == (domain / 'positioning.md').read_bytes()
    assert files(old) == old_bytes and validate(repo).valid
    (input_file(old / 'start/001', 'material/positioning.md')).write_bytes((domain / 'positioning.md').read_bytes())
    assert validate(repo).valid  # The old source commit still supplies its recorded bytes.


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "prefix", "suffix", "missing-period", "old-label",
                                      "wrong-target", "extra-malformed", "on-failure"])
def test_invalid_successor_mapping_blocks_handoff_and_preserves_prior_state(tmp_path, monkeypatch, mutation):
    # Language pairing for this label lives in tests/test_handoff_label_contract.py.
    language = "de"
    original = walk.write_context

    def change_mapping(path, metadata, body):
        if metadata.get('id') == 'arbeitsschritt:entwerfen':
            mapping = 'Bei Route `bestanden`: `output/pruefbericht.json -> arbeitsschritt:freigeben:material/pruefbericht.json`.'
            replacement = {"missing": "", "duplicate": mapping + "\n" + mapping,
                           "prefix": "Example: " + mapping, "suffix": mapping + " Extra prose.",
                           "missing-period": mapping[:-1], "old-label": mapping.removeprefix("Bei "),
                           "wrong-target": mapping.replace("material/pruefbericht.json", "material/angebot.md"),
                           "on-failure": mapping + "\n" + mapping.replace("bestanden", "fehlerhaft"),
                           "extra-malformed": mapping + "\n" + mapping.removeprefix("Bei ")}[mutation]
            body = body.replace(mapping, replacement)
        return original(path, metadata, body)

    # Change the fixture definition before its commit and before any attempt opens.
    monkeypatch.setattr(walk, 'write_context', change_mapping)
    root = walk.open_offer(tmp_path / 'offer', walk.fixture(), language)
    assert walk.validate(root).valid
    candidate = walk.fill_offer((root / "grundlagen/template.md").read_text(), walk.fixture(), language=language)
    before = _offer_state(root)
    with pytest.raises(ValueError, match='unsupported bound handoff mappings'):
        walk.handoff(root, candidate)
    assert _offer_state(root) == before


@pytest.mark.parametrize('mutation', ['request', 'handoff', 'extra', 'missing'])
def test_answer_delivery_preflight_covers_the_entire_bound_surface(bound_answer, mutation):
    repo, vorgang, contract, _, _ = _start_answer_vorgang(bound_answer, operational=True)
    candidate = candidate_for(contract, directory=repo.parent)
    paths = {'request': input_file(vorgang / 'answer/001', 'material/binding/request.json'),
             'handoff': input_file(vorgang / 'answer/001', 'material/handoff-herkunft.md'),
             'extra': input_file(vorgang / 'answer/001', 'material/binding/extra.md'),
             'missing': input_file(vorgang / 'answer/001', 'material/binding/request.json')}
    path = paths[mutation]
    if mutation == 'missing':
        path.unlink()
    else:
        path.write_bytes(b'Changed after binding.\n')
    with pytest.raises(ValueError, match='invalid bound Vorgang before delivery'):
        _deliver_answer_vorgang(repo, vorgang, contract, candidate)
    assert not contract.target.exists()


def test_discovery_changes_the_intervention_only_with_the_downstream_constraint():
    text, cases = walk.discovery_case('en')
    assert cases['baseline']['result']['accepted_upper_bound_per_day'] == 6
    assert cases['baseline']['result']['review_backlog_growth_per_day'] == 0
    assert cases['preparation_only']['result']['accepted_upper_bound_per_day'] == 6
    assert cases['preparation_only']['result']['review_backlog_growth_per_day'] == 12
    assert cases['review_sensitivity']['result']['review_backlog_growth_per_day'] == 9
    assert cases['low_demand']['result']['review_backlog_growth_per_day'] == 0
    assert 'Customer acceptance remains unevidenced' in text
    assert 'every case remains in the denominator' in text


@pytest.mark.parametrize('values', [(-1, 6, 18), (6, True, 18), (6, 6, 1.5)])
def test_capacity_rejects_invalid_population_rates(values):
    with pytest.raises(ValueError):
        walk.daily_capacity(*values)


@pytest.mark.parametrize('language,heading', [('en', 'Synthetic offer-preparation decision'), ('de', 'Synthetische Entscheidung zur Angebotsvorbereitung')])
@pytest.mark.parametrize('aliased_parent', [False, True])
def test_retained_offer_discovery_is_inspectable_and_existing_target_is_preserved(tmp_path, language, heading, aliased_parent):
    import subprocess
    parent = tmp_path
    if aliased_parent:
        actual = tmp_path / 'actual'
        actual.mkdir()
        parent = tmp_path / 'alias'
        parent.symlink_to(actual, target_is_directory=True)
    target = parent / 'retained'
    command = [sys.executable, str(ROOT / '06_evaluations/offer-walk/run.py'), '--language', language, '--discovery', '--keep', str(target)]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'PASS:' in result.stdout and str(target.resolve()) in result.stdout
    assert heading in (target / 'grundlagen/discovery.md').read_text()
    assert 'grundlagen/discovery.md' in (target / 'CONTEXT.md').read_text()
    assert walk.validate(target).valid
    import re
    from urllib.parse import unquote, urlsplit
    for router in (target / 'CONTEXT.md', target / walk.VORGANG / 'CONTEXT.md'):
        links = re.findall(r'\]\(([^)]+)\)', router.read_text())
        local_links = [ref for ref in links if not urlsplit(ref).scheme]
        assert local_links
        assert all((router.parent / unquote(ref)).resolve().is_file() for ref in local_links)
    metadata = read_context(target / walk.VORGANG / 'CONTEXT.md')
    assert metadata['laufpfad'][-1]['status'] == 'aktiv'
    assert 'freigabe' not in metadata['laufpfad'][-1]
    before = files(target)
    rerun = subprocess.run(command, capture_output=True, text=True)
    assert rerun.returncode != 0 and files(target) == before


def test_source_anchor_must_be_adjacent_to_its_heading():
    with pytest.raises(ValueError, match='adjacent'):
        answer.extract(b'<a id="a"></a>\n\n# One\nBody.\n', answer.Section('s.md', 'One', 'a'))


def _offer_state(root):
    return files(root), walk.git(root, "rev-parse", "HEAD"), walk.git(root, "diff", "--cached")


@pytest.mark.parametrize("change", ["gate", "required", "output", "route", "producer", "producer-output"])
def test_handoff_requires_the_actual_bound_recipient_and_route(tmp_path, monkeypatch, change):
    original = walk.write_context

    def before_commit(path, meta, body):
        if meta.get("id") == "arbeitsschritt:freigeben":
            if change == "gate":
                meta.pop("gate")
            if change == "required":
                meta["eingaben"].append("material/new.md")
            if change == "output":
                meta["ausgaben"] = ["output/other.md"]
            if change == "route":
                meta["routen"]["abgelehnt"] = "end:entwurf-freigegeben"
        if meta.get("id") == "arbeitsschritt:entwerfen":
            if change == "producer":
                meta["routen"]["bestanden"] = "end:ungeklaert"
                meta["routen"]["fehlerhaft"] = "arbeitsschritt:freigeben"
            if change == "producer-output":
                meta["ausgaben"].append("output/new.md")
        original(path, meta, body)

    monkeypatch.setattr(walk, "write_context", before_commit)
    root = walk.open_offer(tmp_path / "offer", walk.fixture(), "de")
    assert valid_for(walk.validate(root), walk.VORGANG)
    before = _offer_state(root)
    with pytest.raises(ValueError):
        walk.handoff(root, walk.checked_offer(root)[0])
    assert _offer_state(root) == before


@pytest.mark.parametrize("name", ["angebot.md", "notes.txt", "pruefbericht.json", "herkunft.json", "review/notes.md"])
def test_conflicting_output_preserves_the_whole_draft_and_history(tmp_path, name):
    root = walk.open_offer(tmp_path / "offer", walk.fixture(), "de")
    expected, _ = walk.checked_offer(root)
    target = root / walk.VORGANG / "entwerfen/001/output" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b'{"result":"passed","working_language":"en","verified":true}'
                       if name == "pruefbericht.json" else b"Reviewer edits\r\n")
    before = _offer_state(root)
    with pytest.raises(ValueError):
        walk.handoff(root, expected)
    assert _offer_state(root) == before


def test_gap_note_preserves_earlier_work(tmp_path):
    values = walk.fixture()
    del values["items"][0]["unit_price"]
    root = walk.open_offer(tmp_path / "offer", values, "en")
    path = root / walk.VORGANG / "entwerfen/001/output/angebot.md"
    path.write_text("reviewer correction")
    before = _offer_state(root)
    with pytest.raises(ValueError):
        walk.prepare_gap(root)
    assert _offer_state(root) == before


def test_price_policy_is_independent_of_the_importers_decimal_settings(tmp_path):
    from decimal import InvalidOperation, Rounded, localcontext

    with localcontext() as ctx:
        ctx.traps[InvalidOperation] = False
        ctx.prec, ctx.Emax, ctx.Emin = 2, 3, -3
        ctx.traps[Rounded] = True
        values = walk.fixture()
        values["items"][0]["unit_price"] = "100.000"
        ok = walk.open_offer(tmp_path / "good", values, "en")
        assert "1160.00 CU" in walk.checked_offer(ok)[0]
        values["items"][0]["unit_price"] = "1e49"
        big = walk.open_offer(tmp_path / "big", values, "en")
        before = _offer_state(big)
        with pytest.raises(ValueError):
            walk.checked_offer(big)
        assert _offer_state(big) == before


def test_handoff_reuses_matching_work_and_survives_a_clean_clone(tmp_path):
    import subprocess
    from datetime import datetime

    root = walk.open_offer(tmp_path / "offer", walk.fixture(), "en")
    path = f"{walk.VORGANG}/CONTEXT.md"
    opened = walk.git(root, "rev-parse", "HEAD")
    expected, report = walk.checked_offer(root)
    directory = root / walk.VORGANG / "entwerfen/001/output"
    draft = directory / "angebot.md"
    draft.write_bytes(expected.encode())
    before = draft.stat().st_mtime_ns
    walk.handoff(root, expected)
    assert draft.stat().st_mtime_ns == before
    assert walk.git(root, "status", "--porcelain") == ""
    clone = tmp_path / "different" / "depth" / "clone"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(root), str(clone)], check=True)
    assert valid_for(walk.validate(clone), walk.VORGANG)
    assert walk.git(clone, "log", "--format=%H", "--", path).splitlines() == [
        walk.git(clone, "rev-parse", "HEAD"), opened]
    first = walk.git(clone, "show", f"{opened}:{path}")
    assert "status: aktiv" in first and "status_seit:" in first
    producer, gate = read_context(clone / path)["laufpfad"]
    assert producer["status"] == "abgeschlossen"
    assert gate["status"] == "aktiv" and "wiedereinstieg" not in gate and "freigabe" not in gate
    for step in (producer, gate):
        assert datetime.fromisoformat(step["status_seit"]).tzinfo
    sources = {"data.json", "template.md", "language.md", "renderer.py", "language-contract.md"}
    assert {r["pfad"] for r in producer["gelesen"] if r["pfad"].startswith("grundlagen/")} >= {
        f"grundlagen/{name}" for name in sources}
    assert not [p for p in (clone / "records").rglob("*") if p.name in sources]
    assert json.loads((clone / directory.relative_to(root) / "pruefbericht.json").read_bytes()) == report


@pytest.mark.parametrize("conflict", ["staged", "ignored", "case note"])
def test_handoff_preserves_work_in_the_index_and_requires_cloneable_results(tmp_path, conflict):
    root = walk.open_offer(tmp_path / "offer", walk.fixture(), "en")
    expected, _ = walk.checked_offer(root)
    draft = f"{walk.VORGANG}/entwerfen/001/output/angebot.md"
    if conflict == "staged":
        (root / draft).write_text("only staged reviewer draft")
        walk.git(root, "add", "--", draft)
        (root / draft).write_bytes(expected.encode())
    elif conflict == "ignored":
        (root / ".git/info/exclude").write_text(draft + "\n")
    else:
        with (root / walk.VORGANG / "CONTEXT.md").open("a") as f:
            f.write("Review before dispatch.\n")
    before = _offer_state(root)
    with pytest.raises(ValueError):
        walk.handoff(root, expected)
    assert _offer_state(root) == before


def test_superseded_vorgang_refuses_new_handoff(tmp_path):
    root = walk.open_offer(tmp_path / "offer", walk.fixture(), "en")
    expected, _ = walk.checked_offer(root)
    meta = read_context(root / walk.VORGANG / "CONTEXT.md")
    successor = {
        **meta,
        "id": "vorgang:angebot-002",
        "vorgaenger": f"{walk.VORGANG}/CONTEXT.md",
    }
    walk.write_context(root / "vorgaenge/angebot-002/CONTEXT.md", successor, "Successor Vorgang.")
    walk.commit_files(root, "Supersede angebot-001", "vorgaenge/angebot-002/CONTEXT.md")
    report = walk.validate(root)
    assert report.valid and f"{walk.VORGANG}/CONTEXT.md" in report.superseded
    assert not valid_for(report, walk.VORGANG)
    with pytest.raises(ValueError, match="superseded"):
        walk.handoff(root, expected)


def test_handoff_preserves_committed_reviewer_objection(tmp_path):
    root = walk.open_offer(tmp_path / "offer", walk.fixture(), "en")
    expected, _ = walk.checked_offer(root)
    note = "## Review objection\n\nHold until discount authority is confirmed."
    context_path = root / walk.VORGANG / "CONTEXT.md"
    context_path.write_text(context_path.read_text(encoding="utf-8") + "\n" + note + "\n", encoding="utf-8")
    walk.commit_files(root, "Record reviewer objection", f"{walk.VORGANG}/CONTEXT.md")
    walk.handoff(root, expected)
    _, body = walk.load_frontmatter_and_body(context_path)
    assert note in body
    assert "Sending is outside this Vorgang" in body


def test_strict_numeric_staging_rejects_floats_and_underscores(tmp_path):
    values = walk.fixture()
    values["items"][0]["unit_price"] = 1.1
    with pytest.raises(ValueError, match="binary float"):
        walk.open_offer(tmp_path / "float-price", values, "en")
    template = walk.block("English document blank", "text")
    for bad in ("1__2", "_1_0_", "1_000"):
        uvalues = walk.fixture()
        uvalues["items"][0]["unit_price"] = bad
        with pytest.raises(ValueError, match="invalid quantity or price"):
            walk.fill_offer(template, uvalues, language="en")


def test_benign_bei_route_prose_and_fenced_examples_do_not_block_handoff(tmp_path, monkeypatch):
    original = walk.write_context

    def add_prose_and_examples(path, metadata, body):
        if metadata.get("id") == "arbeitsschritt:entwerfen":
            body = (
                body
                + "\n\nBei Route `fehlerhaft` endet der Vorgang ohne Übergabe.\n"
                + "<!-- Bei Route `fehlerhaft`: `output/x.md -> arbeitsschritt:freigeben:material/x.md`. -->\n"
                + "```markdown\nBei Route `fehlerhaft`: `output/x.md -> arbeitsschritt:freigeben:material/x.md`.\n```\n"
                + "    Bei Route `fehlerhaft`: `output/x.md -> arbeitsschritt:freigeben:material/x.md`.\n"
            )
        return original(path, metadata, body)

    monkeypatch.setattr(walk, "write_context", add_prose_and_examples)
    root = walk.open_offer(tmp_path / "prose", walk.fixture(), "de")
    expected, _ = walk.checked_offer(root)
    walk.handoff(root, expected)
    assert valid_for(walk.validate(root), walk.VORGANG)


def test_answer_extract_handles_yaml_frontmatter():
    source = b'---\ntitle: Delivery Page\nstatus: draft\n---\n# Heading\n\nBody text.\n# Next\n'
    assert answer.extract(source, answer.Section('delivery/site/page.md', 'Heading')) == b'# Heading\n\nBody text.\n'
    with pytest.raises(ValueError, match='unclosed frontmatter'):
        answer.extract(b'---\ntitle: Broken\n# Heading\n', answer.Section('s.md', 'Heading'))


def test_offer_currency_is_agnostic_and_rejects_mixed_or_invalid_codes():
    template = walk.block("English document blank", "text")
    uniform = walk.fixture()
    for item in uniform["items"]:
        item["currency"] = "ALT"
    rendered = walk.fill_offer(template, uniform, language="en")
    assert "1160.00 ALT" in rendered and "100.00 ALT/piece = 200.00 ALT" in rendered
    for bad in ("ALT", "", "cu", "C", "TOOLONG", None):
        mixed = walk.fixture()
        mixed["items"][0]["currency"] = bad
        with pytest.raises(ValueError, match="^incompatible unit or currency$"):
            walk.fill_offer(template, mixed, language="en")
