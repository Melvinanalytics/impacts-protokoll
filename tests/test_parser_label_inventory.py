"""WP15: parser-labels.md inventories finite labels parsed from readable Markdown bodies.

Constants are extracted from their parser owners. Literal inventories are pinned
inside their consuming functions; generic Markdown grammar and arbitrary values
(paths, IDs, source headings supplied by callers) are not finite labels.
"""
import ast
from collections import defaultdict
from pathlib import Path
import re

from impacts_protocol.view import project

ROOT = Path(__file__).resolve().parents[1]
PROJECT = 'src/impacts_protocol/view/project.py'
COLD = '06_evaluations/cold-walk/check.py'


def literal(path, name, function=None):
    tree = ast.parse((ROOT / path).read_text())
    scope = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function) if function else tree
    for node in ast.walk(scope):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError((path, function, name))


def inventory():
    found = defaultdict(set)
    def add(labels, path, function):
        for label in labels:
            found[label.casefold()].add(f'{path}:{function}')
    for names, function in [('JOB', 'step_refs'), ('AUTHORITY', 'step_refs'), ('FLOW', 'step_refs'),
                            ('PROCESSING', 'step_refs'), ('SHEET', 'sheet_parts'), ('EXECUTION', 'execution'),
                            ('LABELS', 'labels'), ('MARK', 'answer'), ('SEPARATION', 'minimize'),
                            ('BASIS', 'minimize'), ('MOVE_NAMES', 'minimize'), ('DATA_KINDS', 'source_kinds')]:
        add(getattr(project, names), PROJECT, function)
    for names in project.SUBTITLE.values():
        add(names, PROJECT, 'annotate')
    for names in project.NAMES.values():
        add(names, PROJECT, '_scopes')
    for shapes in project.HEADS.values():
        for shape in shapes:
            add(shape, PROJECT, '_shaped')
    add(project.OWNER_LABELS, PROJECT, 'step_owners')
    removed = [project.REMOVED] if isinstance(project.REMOVED, str) else project.REMOVED
    add(removed, PROJECT, 'necessity')
    add(literal(COLD, 'recognized', '_fields'), COLD, '_fields')
    # Literal labels in regexes or small loops; test below checks their owning code.
    groups = [
        ("src/impacts_protocol/validator.py", "_declared_stores", ["Store:"]),
        ("src/impacts_protocol/topology.py", "_read_level", ["Form:"]),
        ("src/impacts_protocol/topology.py", "_declares_itself", ["Form:"]),
        (PROJECT, 'source_kinds', ['Source input', 'Data kind']),
        ('src/impacts_protocol/view/selection.py', 'record_stages', ['Stage', 'Stufe']),
        (COLD, '_process_call', ['Call ID', 'Capability path', 'Capability revision', 'Operation']),
        (COLD, '_process_source', ['Source input', 'Data kind', 'Source identity', 'Origin', 'Source state', 'Required control']),
        (COLD, '_check_loop_bounds', ['Loop bound']),
        (COLD, '_execute_capability', ['Operation']),
        (COLD, 'walk', ['Befund: fehlt']),
        ('06_evaluations/cold-walk/beispiel/capabilities/vollstaendigkeitsgrad/run.py', 'calculate', ['Pflichtfelder']),
    ]
    for path, function, names in groups:
        # Find literal labels even when their spelling is embedded in a regex.
        tree = ast.parse((ROOT / path).read_text())
        owner = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function)
        source = ast.get_source_segment((ROOT / path).read_text(), owner)
        for name in names:
            assert name in source, (path, function, name)
        add(names, path, function)
    # Handoff route mapping is parsed via shared reference_files.parse_handoff_mappings.
    import sys
    sys.path.insert(0, str(ROOT / '06_evaluations'))
    from reference_files import HandoffMapping, parse_handoff_mappings
    parsed = parse_handoff_mappings('On route `bestanden`: `output/a.md -> step:b:material/a.md`.')
    assert parsed == [HandoffMapping('bestanden', 'output/a.md', 'b', 'material/a.md')]
    from impacts_protocol import reference_files as core_ref_files
    assert 'On route' in core_ref_files.HANDOFF_MAPPING_RE.pattern
    add(['On route'], COLD, '_process_handoff')
    add(['On route'], '06_evaluations/offer-walk/run.py', 'bound_inputs')
    add(['On route'], 'src/impacts_protocol/reference_files.py', 'parse_handoff_mappings_with_lines')
    add(['On route'], PROJECT, 'parse_declared_handoffs')
    # Router sections and the table-contract marker are module-level constants of topology.py.
    from impacts_protocol import topology
    assert topology.SECTIONS == (("Overview", "Übersicht"), ("What to load", "Was laden"))
    add([label for pair in topology.SECTIONS for label in pair], 'src/impacts_protocol/topology.py', '_check_sections')
    assert 'impacts:table-contract' in topology.CONTRACT.pattern
    add(['impacts:table-contract'], 'src/impacts_protocol/topology.py', '_check_table_contracts')
    add(['Working language:'], 'src/impacts_protocol/view/__init__.py', 'working_language')
    add(['View:'], 'src/impacts_protocol/view/selection.py', 'declared_views')
    # The page also recognizes source headings/executors and optional capture metadata.
    page_path = 'src/impacts_protocol/view/page.html'
    page = (ROOT / page_path).read_text()
    add(project.SUBJECT_HEADINGS, 'src/impacts_protocol/view/selection.py', 'subject_record')
    assert 'SUBJECT_HEADINGS' in (ROOT / 'src/impacts_protocol/view/selection.py').read_text()
    assert 'VOCABULARY.headings' in page and 'VOCABULARY.execution' in page
    add(project.PAGE_HEADINGS, page_path, 'headingText')
    add(project.EXECUTION, page_path, 'workstepSheet')
    # Fixed placeholders in the offer blank are Markdown labels, not field inference.
    renderer = (ROOT / '06_evaluations/offer-walk/run.py').read_text().split('def fill_offer(', 1)[1].split('def open_offer(', 1)[0]
    for key in ('offer_id', 'version', 'customer_id', 'request_ref', 'positions', 'total'):
        assert key in renderer
        add(['{{' + key + '}}'], '06_evaluations/offer-walk/run.py', 'fill_offer')
    return dict(found)


def spellings():
    """Preserve exact spelling for case-sensitive interfaces, including data-kind values."""
    names = [
        'Store:', 'Form:', 'Working language:', 'View:',
        'Source input', 'Data kind',
        'Subject', 'Gegenstand', 'Stage', 'Stufe',
        'Call ID', 'Capability path', 'Capability revision', 'Operation',
        'Source identity', 'Origin', 'Source state', 'Required control',
        'Loop bound', 'On route', 'Befund: fehlt',
        'Pflichtfelder', 'Overview', 'Übersicht', 'What to load', 'Was laden',
        'impacts:table-contract',
    ]
    names += list(project.DATA_KINDS)
    names += list(literal(COLD, 'recognized', '_fields'))
    return {name.casefold(): name for name in names}


def test_workspace_labels_drive_their_readers_only_outside_examples(tmp_path):
    from impacts_protocol.view import working_language
    from impacts_protocol.view.selection import declared_views

    (tmp_path / 'CONTEXT.md').write_text(
        '---\ntype: workspace\n---\n'
        '```md\nWorking language: en\nView: ignored\n```\n'
        'working language: en\nview: ignored\n'
        'Working language: de\nView: model.md | Übersicht\nView: extra.md\n',
        encoding='utf-8',
    )
    assert working_language(tmp_path) == 'de'
    assert declared_views(tmp_path) == [('model.md', 'Übersicht'), ('extra.md', None)]


def test_handoff_label_drives_both_walk_readers_only_outside_comments_and_code():
    import sys
    import pytest

    sys.path.insert(0, str(ROOT / '06_evaluations'))
    from reference_files import HandoffMapping, parse_handoff_mappings

    sample = (
        'On route `fehlerhaft` the case ends without handoff.\n'
        'Note on route `bestanden` in prose.\n'
        '<!--\nOn route `fehlerhaft`: `output/x.md -> step:y:material/x.md`.\n-->\n'
        '```markdown\nOn route `fehlerhaft`: `output/x.md -> step:y:material/x.md`.\n```\n'
        '    On route `fehlerhaft`: `output/x.md -> step:y:material/x.md`.\n'
        'On route `bestanden`: `output/angebot.md -> step:freigeben:material/angebot.md`.\n'
    )
    assert parse_handoff_mappings(sample) == [
        HandoffMapping('bestanden', 'output/angebot.md', 'freigeben', 'material/angebot.md')
    ]
    for malformed in (
        'Route `bestanden`: `output/a.md -> step:b:material/a.md`.',
        'Example: On route `bestanden`: `output/a.md -> step:b:material/a.md`.',
        'On route `bestanden`: `output/a.md -> step:b:material/a.md`',
        'On route `bestanden`: `output/a.md -> step:b/input/a.md`.',
    ):
        with pytest.raises(ValueError, match='malformed handoff mapping'):
            parse_handoff_mappings(malformed)


def test_every_parsed_label_has_exactly_one_table_entry_and_no_entry_is_unread():
    text = (ROOT / '02_protocol/impacts-architect/references/parser-labels.md').read_text()
    table = text.split('### Parser-consumed labels\n', 1)[1].split('\n## ', 1)[0]
    rows = re.findall(r'^\| ([^|]+) \| ([^|]+) \| ([^|]+) \| (.*?) \|$', table, re.M)
    assert len(rows) == len({meaning for meaning, _, _, _ in rows}), 'duplicate meanings'
    actual = {}
    exact = spellings()
    for _, english, german, readers in rows:
        for language, cell in [('EN', english), ('DE', german)]:
            if readers.startswith('EN: '):
                english_refs, german_refs = readers[4:].split('; DE: ', 1)
                refs = english_refs if language == 'EN' else german_refs
            else:
                refs = readers
            for label in re.findall(r'`([^`]+)`', cell):
                assert label.casefold() not in actual, 'duplicate labels'
                assert label == exact.get(label.casefold(), label.casefold())
                actual[label.casefold()] = set(re.findall(r'`([^`]+:[^`]+)`', refs))
    assert actual == inventory()
