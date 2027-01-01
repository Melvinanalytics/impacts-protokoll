"""Concrete counterexamples and v0.14.0 audit & standards regressions for `impacts view`."""
from dataclasses import replace
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from impacts_protocol.view import blocks, project, read, run, selection, working_language, write
from tests.support import git, write_context
from tests.test_view import (
    AS_IS_TYPE,
    CASE_COL,
    PROC_COL,
    STEP_PREFIX,
    TEMPLATE_DE,
    TEMPLATE_EN,
    _ist_workspace,
    _workspace,
    elements,
    embedded,
    ist_node,
    ist_text,
    render_page,
    text_content,
    word_tables,
    words,
    write_process_def,
)


@pytest.mark.parametrize('tail', ['    ', '\t', '    \n    '])
def test_trailing_indented_blank_line_keeps_valid_hauptprozess_readable(tmp_path, tail):
    root = write_process_def(tmp_path / 'video')
    path = root / 'start/CONTEXT.md'
    path.write_text(path.read_text() + '\n## Extra\n' + tail)
    from impacts_protocol.validator import validate
    assert validate(root).valid
    assert not selection.process_page(root)['issues']


def test_case_alias_output_cannot_mutate_workspace(tmp_path):
    root = _workspace(tmp_path)
    alias = root.with_name(root.name.upper())
    if not alias.exists() or not alias.samefile(root):
        pytest.skip('filesystem is case-sensitive; case alias unavailable')
    before = sorted(str(p.relative_to(root)) for p in root.rglob('*'))
    with pytest.raises(SystemExit, match='overlap'):
        write.write_site(alias / 'out1', root, {'index.html': {'language': 'de'}}, False)
    assert sorted(str(p.relative_to(root)) for p in root.rglob('*')) == before


def test_missing_output_parent_has_readable_error(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    with pytest.raises(SystemExit, match='parent'):
        write.write_site(tmp_path / 'missing/out', source, {'index.html': {}}, False)


@pytest.mark.parametrize('target', ['arbeitsschritt:start/missing', 'arbeitsschritt:start.md', 'arbeitsschritt:start_foo',
                                    'step:start/missing', 'step:start.md', 'step:start_foo'])
def test_move_target_never_matches_id_prefix(target):
    assert project.TARGET.findall(target) == []
    assert project.TARGET.findall('→ step:start, arbeitsschritt:pruefen.') == ['start']


def test_whitespace_code_removal_marker(tmp_path):
    raw = TEMPLATE_DE.read_text(encoding='utf-8')
    text, mutations = re.subn(r'`removed`', '`  removed  `', raw)
    assert mutations > 0 and '`removed`' not in text
    root = _ist_workspace(tmp_path, {'antrag.md': text})
    rows = selection.workspace_site(root)['i-analyse-antrag.html']['necessity']['rows']
    assert any(r['move']['removed'] for r in rows)


def test_backtick_run_finishes_without_quadratic_search():
    code = "from impacts_protocol.view.blocks import spans; s='`'*32768; assert ''.join(x[1] for x in spans(s))==s"
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    result = subprocess.run([sys.executable, '-c', code], env=env, timeout=3, capture_output=True)
    assert result.returncode == 0, result.stderr.decode()


def test_workspace_language_ignores_fenced_example(tmp_path):
    (tmp_path / 'CONTEXT.md').write_text('---\ntype: workspace\n---\n\n```md\nWorking language: de\n```\n\nWorking language: en\n')
    assert working_language(tmp_path) == 'en'


def test_git_replacement_does_not_change_view_snapshot(tmp_path):
    root = _workspace(tmp_path)
    old = git(root, 'rev-parse', 'HEAD')
    path = root / PROC_COL / 'video/start/CONTEXT.md'
    path.write_text(path.read_text() + '\n## Inputs\n\nActual newer content.\n')
    git(root, 'commit', '-qam', 'new source')
    current = git(root, 'rev-parse', 'HEAD')
    before = selection.workspace_site(root)
    git(root, 'replace', current, old)
    assert selection.workspace_site(root) == before


@pytest.mark.parametrize('value', ['!!set {alpha: null, beta: null}', '&a [*a]'])
def test_non_json_metadata_is_refused_without_rendering_arbitrary_repr(tmp_path, value):
    path = tmp_path / 'ist.md'
    path.write_text(f'---\ntype: {AS_IS_TYPE}\nvalue: ' + value + '\n---\n# Source\n')
    with pytest.raises(read.Unreadable):
        read.read_file(path, 'ist.md')


def test_shared_alias_collections_do_not_expand_into_large_pages(tmp_path):
    lines = ['a: &a [one, two, three]']
    for i, key in enumerate('bcdefgh', 1):
        previous = 'abcdefgh'[i - 1]
        lines.append(f'{key}: &{key} [*{previous}, *{previous}, *{previous}, *{previous}]')
    path = tmp_path / 'ist.md'
    path.write_text(f'---\ntype: {AS_IS_TYPE}\n' + '\n'.join(lines) + '\n---\n# Source\n')
    with pytest.raises(read.Unreadable):
        read.read_file(path, 'ist.md')


def test_reported_prose_retains_mockup_without_visible_evidence_word(tmp_path):
    root = write_process_def(tmp_path / 'video')
    path = root / 'start/CONTEXT.md'
    path.write_text(path.read_text() + '\n## Inputs\n\nSource says so (`reported`). Checked (`verified`).\n')
    model = {**selection.process_page(root), 'language': 'de'}
    sheet = render_page(tmp_path, write.page_html(model), f'#{STEP_PREFIX}:start')['sheet']
    inputs = next(e for e in elements(sheet) if e['attrs'].get('id') == 's-inputs')
    assert 'Beleg' not in text_content(inputs)
    assert 'Source says so .' in text_content(inputs) or 'Source says so.' in text_content(inputs)
    assert any(e['tagName'] == 'BUTTON' and e['attrs'].get('class') == 'source-ref' for e in elements(inputs))


def test_hauptprozess_output_cannot_add_folder_to_workspace_hauptprozesse(tmp_path):
    root = _workspace(tmp_path)
    before = sorted(str(p.relative_to(root)) for p in root.rglob('*'))
    with pytest.raises(SystemExit, match='overlap'):
        run(root / PROC_COL / 'video', root / PROC_COL / 'out')
    assert sorted(str(p.relative_to(root)) for p in root.rglob('*')) == before


@pytest.mark.skipif(not hasattr(os, 'mkfifo'), reason='FIFO unavailable')
def test_workspace_language_skips_parent_fifo(tmp_path):
    os.mkfifo(tmp_path / 'CONTEXT.md')
    child = tmp_path / 'child'
    child.mkdir()
    code = "from pathlib import Path;from impacts_protocol.view import working_language;assert working_language(Path(__import__('sys').argv[1])) is None"
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    result = subprocess.run([sys.executable, '-c', code, str(child)], env=env, timeout=3, capture_output=True)
    assert result.returncode == 0, result.stderr.decode()


@pytest.mark.parametrize('language,template,expected', [('en', TEMPLATE_EN, 'reported'), ('de', TEMPLATE_DE, 'berichtet')])
def test_status_labels_follow_selected_language(tmp_path, language, template, expected):
    root = _ist_workspace(tmp_path, {'source.md': template.read_text()})
    model = {**selection.workspace_site(root)['i-analyse-source.html'], 'language': language}
    sheet = render_page(tmp_path, write.page_html(model))['sheet']
    header = next(e for e in elements(sheet) if e['tagName'] == 'HEADER')
    assert expected in text_content(header)
    if language == 'en':
        assert 'berichtet' not in text_content(header)


@pytest.mark.parametrize('bad', ['arbeitsschritt:start/missing', 'arbeitsschritt:start.md', 'step:start/missing', 'step:start.md'])
def test_malformed_target_is_kept_whole_in_visible_move(tmp_path, bad):
    text = TEMPLATE_DE.read_text().replace('Trennung aufheben: Eingang legt die Fallakte direkt an (`hypothesis`)', 'Proposal; ' + bad)
    root = _ist_workspace(tmp_path, {'source.md': text})
    model = {**selection.workspace_site(root)['i-analyse-source.html'], 'language': 'de'}
    sheet = render_page(tmp_path, write.page_html(model))['sheet']
    row = next(e for e in elements(sheet) if e['attrs'].get('class') == 'nrow')
    assert bad in text_content(row['children'][-1])


@pytest.mark.parametrize('value', ['.nan', '.inf', '-.inf'])
def test_nonfinite_yaml_is_refused_before_json(tmp_path, value):
    p = tmp_path / 'ist.md'
    p.write_text(f'---\ntype: {AS_IS_TYPE}\nvalue: ' + value + '\n---\n# Source\n')
    with pytest.raises(read.Unreadable):
        read.read_file(p, 'ist.md')


def test_finite_yaml_stays_readable(tmp_path):
    p = tmp_path / 'ist.md'
    p.write_text(f'---\ntype: {AS_IS_TYPE}\nvalue: 1.5\n---\n# Source\n')
    assert read.read_file(p, 'ist.md')['meta']['value'] == 1.5


@pytest.mark.parametrize('workspace', [False, True])
def test_hauptprozess_without_git_preserves_declared_workspace_boundary(tmp_path, monkeypatch, workspace):
    root = _workspace(tmp_path) if workspace else write_process_def(tmp_path / 'video')
    source = root / PROC_COL / 'video' if workspace else root
    original = selection.subprocess.run

    def missing_git(args, *a, **kw):
        if args[0] == 'git':
            raise FileNotFoundError('git is unavailable')
        return original(args, *a, **kw)

    monkeypatch.setattr(selection.subprocess, 'run', missing_git)
    assert run(source, tmp_path / 'outside-view') == 0
    if workspace:
        with pytest.raises(SystemExit, match='overlap'):
            run(source, root / PROC_COL / 'out')


@pytest.mark.parametrize('bad', [
    'arbeitsschritt:startä', 'arbeitsschritt:start.ä', 'äarbeitsschritt:start',
    '`arbeitsschritt:start`ä', 'ä`arbeitsschritt:start`', 'arbeitsschritt:start, arbeitsschritt:start.ä',
    'step:startä', 'step:start, step:start.ä',
])
def test_invalid_unicode_move_preserves_source_across_markup(tmp_path, bad):
    text = TEMPLATE_DE.read_text().replace('Trennung aufheben: Eingang legt die Fallakte direkt an (`hypothesis`)', 'Proposal; ' + bad)
    root = _ist_workspace(tmp_path, {'source.md': text})
    model = {**selection.workspace_site(root)['i-analyse-source.html'], 'language': 'de'}
    row = model['necessity']['rows'][0]
    original = project.plain(row['move']['spans'])
    sheet = render_page(tmp_path, write.page_html(model))['sheet']
    visible = next(e for e in elements(sheet) if e['attrs'].get('class') == 'nrow')['children'][-1]
    expected = bad.replace('`', '').split(', ')[-1]
    assert expected in text_content(visible)
    assert project.plain(row['move']['spans']) == original


def test_valid_target_across_markup_uses_link_and_retains_original_spans(tmp_path):
    text = TEMPLATE_DE.read_text().replace(
        'Trennung aufheben: Eingang legt die Fallakte direkt an (`hypothesis`)',
        f'Proposal; {STEP_PREFIX}:**start**',
    )
    root = _ist_workspace(tmp_path, {'source.md': text})
    model = {**selection.workspace_site(root)['i-analyse-source.html'], 'language': 'de'}
    move = model['necessity']['rows'][0]['move']
    assert move['targets'] == ['start']
    assert f'{STEP_PREFIX}:start' in project.plain(move['spans'])
    assert f'{STEP_PREFIX}:' not in project.plain(move['prose'])
    sheet = render_page(tmp_path, write.page_html(model))['sheet']
    row = next(e for e in elements(sheet) if e['attrs'].get('class') == 'nrow')
    assert any(e['tagName'] == 'A' and e['attrs']['href'].endswith(f'#{STEP_PREFIX}%3Astart')
               for e in elements(row))


def test_processing_bare_contribution_names_are_not_invented_labels(tmp_path):
    root = write_process_def(tmp_path / 'video')
    source = root / 'start/CONTEXT.md'
    source.write_text(source.read_text(encoding='utf-8') +
                      '\n## Processing\n\n- Agent\n- Human\n- Deterministic system\n- Classifier\n'
                      '- Agent: inspect evidence\n- Human: decide\n- Procedure\n  - Agent\n',
                      encoding='utf-8')
    model = {**selection.process_page(root), 'language': 'en'}
    assert not model['issues']
    sheet = render_page(tmp_path, write.page_html(model), f'#{STEP_PREFIX}:start')['sheet']
    processing = next(e for e in elements(sheet) if e['attrs'].get('id') == 's-processing')
    items = [text_content(e) for e in elements(processing) if e['tagName'] == 'LI']
    assert items == ['•Agent', '•Human', '•Deterministic system', '•Classifier',
                     'Agent: inspect evidence', 'Human: decide', '•Procedure', '•Agent']


# ---------- v0.14.0 Audit & Standards Regressions (P1, S3, S4, S5, S8, P5 A-10, 47e5956a #3/#4/#5/#7) ----------

def test_p1_english_word_table_and_data_kinds_have_zero_german_core_nouns():
    page = write.TEMPLATE.read_text(encoding='utf-8')
    tables = word_tables(page)
    en_values = '\n'.join(tables['en'].values())
    retired_in_en = (
        'Hauptprozess', 'Hauptprozesse', 'Arbeitsschritt', 'Arbeitsschritte',
        'Vorgang', 'Vorgänge', 'Teilprozess', 'Ist-Prozess', 'Ist-Prozesse',
        'Leistungsstückliste', 'laufpfad', 'wiedereinstieg', 'ausloeser', 'faellig',
    )
    for token in retired_in_en:
        assert not re.search(rf'\b{re.escape(token)}\b', en_values, re.I), token
    assert (tables['en']['mark_process'], tables['en']['mark_step'], tables['en']['mark_case'], tables['en']['mark_as_is']) == ('P', 'S', 'C', 'AS-IS')
    assert (tables['de']['mark_process'], tables['de']['mark_step'], tables['de']['mark_case'], tables['de']['mark_as_is']) == ('HP', 'AS', 'V', 'IST')
    assert 'Commitment record' in project.DATA_KINDS
    assert 'Commitment' not in project.DATA_KINDS
    assert not hasattr(project, 'LEGACY_DATA_KINDS')
    body = '## Inputs\n\n- **Source input**: records/c.md\n- **Data kind**: Commitment\n'
    _, _, sections = blocks.document(body, 1)
    assert project.source_kinds({'sections': sections}) == [
        {'input': 'records/c.md', 'kind': None},
    ]


@pytest.mark.parametrize('status_shape,superseded', [
    ('active', False),
    ('waiting', False),
    ('between', False),
    ('terminal', False),
    ('waiting', True),
])
def test_s3_incomplete_inventory_never_looks_empty_across_statuses_and_exits_nonzero(
    tmp_path, monkeypatch, capsys, status_shape, superseded
):
    root = _workspace(tmp_path)
    # Build an active pinned case with 4,000 4-field store refs (> 20,000 YAML nodes -> Unreadable, matching replay/view/more.py).
    heavy_case = root / 'cases' / 'heavy-001'
    heavy_case.mkdir(parents=True, exist_ok=True)
    heavy_reads = '\n'.join(
        f'    - input: material/files\n      store: synthetic-store\n      key: folder/file-{i:04d}.pdf\n      sha256: sha256:{"a" * 64}'
        for i in range(4000)
    )
    attempt_tail = {
        'active': '  status: active\n',
        'waiting': '  status: waiting\n  resume:\n    trigger: Reply arrives\n    due: "2026-05-01T09:00:00Z"\n',
        'between': '  status: completed\n  selected_route: next\n',
        'terminal': '  status: completed\n  selected_route: approved\n',
    }[status_shape]
    (heavy_case / 'CONTEXT.md').write_text(
        '---\n'
        'type: case\n'
        'id: case:heavy-001\n'
        'protocol: v0.14.0\n'
        f'process_revision: git-tree:{"b" * 40}\n'
        'attempts:\n'
        '- step_ref: step:start\n'
        '  number: 1\n'
        '  status_since: "2026-04-01T09:00:00Z"\n'
        + attempt_tail
        + '  read:\n'
        + heavy_reads
        + '\n---\n\n# Heavy Case\n',
        encoding='utf-8',
    )
    real_validate = selection.validate

    def fake_validate(ws, *a, **kw):
        rep = real_validate(ws, *a, **kw)
        sup = set(rep.superseded)
        if superseded:
            sup.add('cases/heavy-001/CONTEXT.md')
        return replace(
            rep,
            issues=tuple(i for i in rep.issues if not str(i.path).startswith('cases/heavy-001')),
            superseded=tuple(sup),
        )

    monkeypatch.setattr(selection, 'validate', fake_validate)
    pages = selection.workspace_site(root)
    overview = pages['index.html']
    case_page_name = next(k for k in pages if 'heavy-001' in k)
    case_model = pages[case_page_name]
    assert len(overview['incomplete_inventory']) == 1
    inv = overview['incomplete_inventory'][0]
    assert (inv['page'], inv['path'], inv['protocol'], inv['superseded']) == (
        case_page_name, 'cases/heavy-001/CONTEXT.md', 'v0.14.0', superseded,
    )
    assert case_model['incomplete_inventory']['protocol'] == 'v0.14.0'
    assert case_model['incomplete_inventory']['superseded'] is superseded

    for lang, banner, due_note, empty_msg in (
        ('en', 'Inventory incomplete: inspect this case with its pinned reader', 'Incomplete inventory', '0 · No waiting due items'),
        ('de', 'Bestandsaufnahme unvollständig: diesen Vorgang mit dem gebundenen Leser prüfen', 'Unvollständige Bestandsaufnahme', '0 · Keine fälligen Wartepunkte'),
    ):
        empty_ctrl_html = write.page_html({**overview, 'due_list': [], 'incomplete_inventory': [], 'language': lang})
        assert empty_msg in text_content(render_page(tmp_path, empty_ctrl_html)['sheet'])
        ov_html = write.page_html({**overview, 'language': lang})
        assert due_note in ov_html
        ov_noscript = re.search(r'<noscript>(.*?)</noscript>', ov_html, re.S).group(1)
        assert 'cases/heavy-001/CONTEXT.md' in ov_noscript
        ov_dom = render_page(tmp_path, ov_html)
        shown_ov = text_content(ov_dom['sheet'])
        assert empty_msg not in shown_ov
        assert 'cases/heavy-001/CONTEXT.md' in shown_ov and 'v0.14.0' in shown_ov
        due_card = next(
            e for e in elements(ov_dom['sheet'])
            if e['tagName'] == 'SECTION' and due_note in text_content(e) and 'heavy-001' in text_content(e)
        )
        assert due_card is not None
        assert all(
            'heavy-001' not in text_content(e)
            for e in elements(ov_dom['sheet'])
            if e['tagName'] == 'DETAILS'
        )

        case_html = write.page_html({**case_model, 'language': lang})
        case_dom = render_page(tmp_path, case_html)
        assert banner in text_content(case_dom['sheet'])
        assert 'v0.14.0' in text_content(case_dom['sheet'])

    out = tmp_path / f'out-{status_shape}-{superseded}'
    rc = run(root, out)
    captured = capsys.readouterr()
    assert rc == 1
    assert 'view.incomplete_inventory' in captured.err and 'Inventory incomplete' in captured.err


def test_s3_missing_case_pin_and_refused_case_symlink_preserve_null_protocol_and_incomplete_inventory(tmp_path, capsys):
    root = _workspace(tmp_path)
    pinless = root / 'cases' / 'pinless-001'
    pinless.mkdir(parents=True, exist_ok=True)
    (pinless / 'CONTEXT.md').write_text(
        '---\n'
        'type: case\n'
        'id: case:pinless-001\n'
        f'process_revision: git-tree:{"b" * 40}\n'
        'attempts:\n'
        '- step_ref: step:start\n'
        '  number: 1\n'
        '  status: active\n'
        '  status_since: "2026-04-01T09:00:00Z"\n'
        '  read: []\n'
        '---\n\n# Pinless Case\n',
        encoding='utf-8',
    )
    missing_ctx = root / 'cases' / 'missing-001'
    missing_ctx.mkdir(parents=True, exist_ok=True)
    symlink_target = tmp_path / 'outside-case-target'
    symlink_target.mkdir()
    (root / 'cases' / 'link-001').symlink_to(symlink_target)

    pages = selection.workspace_site(root)
    overview = pages['index.html']
    by_path = {item['path']: item for item in overview['incomplete_inventory']}
    assert set(by_path) >= {'cases/pinless-001/CONTEXT.md', 'cases/missing-001/CONTEXT.md', 'cases/link-001'}
    for rel_p in ('cases/pinless-001/CONTEXT.md', 'cases/missing-001/CONTEXT.md', 'cases/link-001'):
        assert by_path[rel_p]['protocol'] is None
        page_model = pages[by_path[rel_p]['page']]
        assert page_model['incomplete_inventory']['protocol'] is None
        noscript = re.search(r'<noscript>(.*?)</noscript>', write.page_html({**page_model, 'language': 'en'}), re.S).group(1)
        assert 'pin: v0.14.0' not in noscript

    shown_ov = text_content(render_page(tmp_path, write.page_html({**overview, 'language': 'en'}))['sheet'])
    assert '0 · No waiting due items' not in shown_ov
    assert 'cases/link-001' in shown_ov
    rc = run(root, tmp_path / 'out-refused-cases')
    assert rc == 1 and 'cases/link-001: view.incomplete_inventory' in capsys.readouterr().err


def test_s3a_future_pinned_case_keeps_binding_revision_diagnostic_visible(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    fut = root / CASE_COL / 'future-001'
    fut.mkdir(parents=True, exist_ok=True)
    (fut / 'CONTEXT.md').write_text(
        '---\n'
        'type: case\n'
        'id: case:future-001\n'
        'protocol: impacts-core/v1.0.0\n'
        f'process_revision: git-tree:{"c" * 40}\n'
        'attempts:\n'
        '- step_ref: step:start\n'
        '  number: 1\n'
        '  status: active\n'
        '  status_since: "2026-04-01T09:00:00Z"\n'
        '  read: []\n'
        '---\n\n# Future Case\n',
        encoding='utf-8',
    )
    real_validate = selection.validate

    def fake_validate(ws, *a, **kw):
        rep = real_validate(ws, *a, **kw)
        rel_dir = f'{CASE_COL}/future-001'
        not_judged = list(rep.not_judged) + [
            SimpleNamespace(
                path=f'{rel_dir}/CONTEXT.md',
                protocol='impacts-core/v1.0.0',
                validator_protocol=rep.release,
                message='pinned to impacts-core/v1.0.0',
                reason='case_pin',
            )
        ]
        diag = SimpleNamespace(
            code='binding.revision',
            path=f'{rel_dir}/CONTEXT.md',
            message='case protocol pin impacts-core/v1.0.0 is newer than workspace protocol pin',
        )
        cleaned = [i for i in rep.issues if not str(i.path).startswith(rel_dir)] + [diag]
        return replace(
            rep,
            issues=tuple(cleaned),
            not_judged=tuple(not_judged),
        )

    monkeypatch.setattr(selection, 'validate', fake_validate)
    pages = selection.workspace_site(root)
    fut_model = pages['v-future-001.html']
    assert fut_model['not_judged']['protocol'] == 'impacts-core/v1.0.0'
    assert [i['code'] for i in fut_model['issues']] == ['binding.revision']
    dom = render_page(tmp_path, write.page_html({**fut_model, 'language': 'en'}))
    shown = text_content(dom['sheet'])
    assert 'binding.revision' in shown
    assert 'newer than workspace protocol pin' in shown


def test_s3b_guide_html_injected_only_on_judged_overview_with_protocol_pin():
    assert not hasattr(write, '_GuideFragmentChecker')
    missing_pin = {
        'language': 'en',
        'kind': 'overview',
        'selection': {'workspace': 'ws', 'head': True},
        'workspace_judged': True,
        'protocol': {'pin': None, 'release': 'v0.14.0'},
        'issues': [{'code': 'binding.protocol', 'path': 'CONTEXT.md', 'message': 'missing protocol pin'}],
        'processes': [], 'unassigned': [],
        'as_is': {'pages': [], 'skipped': []},
        'due_list': [], 'incomplete_inventory': [],
        'funnel': [], 'step_queues': [], 'data_model': [],
        'population': {'processes': 0, 'processes_refused': 0, 'historic': 0, 'cases': 0, 'cases_refused': 0, 'cases_not_judged': 0, 'as_is': 0},
    }
    unjudged = {**missing_pin, 'workspace_judged': False, 'protocol': {'pin': 'v0.13.0', 'release': 'v0.14.0'}}
    malformed = {**missing_pin, 'protocol': {'pin': 'v0.14', 'release': 'v0.14.0'}}
    judged = {**missing_pin, 'issues': [], 'protocol': {'pin': 'v0.14.0', 'release': 'v0.14.0'}}
    assert 'id="protocol-guide"' not in write.page_html(missing_pin)
    assert 'id="protocol-guide"' not in write.page_html(unjudged)
    assert 'id="protocol-guide"' not in write.page_html(malformed)
    assert 'id="protocol-guide"' in write.page_html(judged)


def test_s3c_non_iso_due_timestamp_tbd_is_preserved_and_flagged_unknown_due(tmp_path):
    pages = {
        'v-iso.html': {
            'kind': 'case', 'issues': [],
            'case': {'id': 'case:iso', 'meta': {'attempts': [
                {'step_ref': 'step:wait', 'number': 1, 'status': 'waiting',
                 'resume': {'trigger': 'Signed', 'due': '2026-04-05T10:00:00+02:00'}}
            ]}},
            'view': {'status': 'waiting', 'step': 'step:wait'},
        },
        'v-tbd.html': {
            'kind': 'case', 'issues': [],
            'case': {'id': 'case:tbd', 'meta': {'attempts': [
                {'step_ref': 'step:wait', 'number': 1, 'status': 'waiting',
                 'resume': {'trigger': 'Vendor reply', 'due': 'TBD'}}
            ]}},
            'view': {'status': 'waiting', 'step': 'step:wait'},
        },
    }
    due = project.due_list(pages)
    assert [(r['id'], r['due'], r['unknown_due']) for r in due] == [
        ('case:iso', '2026-04-05T10:00:00+02:00', False),
        ('case:tbd', 'TBD', True),
    ]

    overview = {
        'language': 'en', 'kind': 'overview',
        'selection': {'workspace': 'ws', 'head': True},
        'workspace_judged': True,
        'protocol': {'pin': 'v0.14.0', 'release': 'v0.14.0'},
        'issues': [], 'processes': [], 'unassigned': [],
        'as_is': {'pages': [], 'skipped': []},
        'due_list': due, 'incomplete_inventory': [],
        'funnel': [], 'step_queues': [], 'data_model': [],
        'population': {'processes': 0, 'processes_refused': 0, 'historic': 0, 'cases': 2, 'cases_refused': 0, 'cases_not_judged': 0, 'as_is': 0},
    }
    en_shown = text_content(render_page(tmp_path, write.page_html(overview))['sheet'])
    de_shown = text_content(render_page(tmp_path, write.page_html({**overview, 'language': 'de'}))['sheet'])
    assert 'TBD (date unknown)' in en_shown
    assert 'TBD (Datum unbekannt)' in de_shown


def _write_test_proc_and_steps(proc: Path, slug: str, entry_slug: str, step_specs: list[tuple]) -> None:
    write_context(
        proc / 'CONTEXT.md',
        {'type': 'process', 'id': f'process:{slug}',
         'result': {'summary': 'Done', 'metric': 'time', 'acceptance': ['ok']},
         'entry_ref': f'step:{entry_slug}'},
        f'# {slug.title()}',
    )
    for folder, s_slug, gate, inputs, outputs, routes, body in step_specs:
        meta = {'type': 'step', 'id': f'step:{s_slug}',
                'inputs': inputs, 'outputs': outputs, 'check': 'ok',
                'routes': dict(routes)}
        if gate:
            meta['gate'] = gate
        write_context(proc / folder / 'CONTEXT.md', meta, body)


def test_s4_equal_or_inverted_display_prefixes_use_neutral_routes_never_loop(tmp_path):
    # Tied prefixes: 01-start ("Receive") -> 01-check ("Decide") -> end:done, with real back-edge check -> start.
    proc = tmp_path / 'tied'
    _write_test_proc_and_steps(proc, 'tied', 'start', [
        ('01-check', 'check', 'human', ['records/in.md'], ['output/out.md'],
         {'approved': 'end:done', 'rejected': 'step:start'},
         '# Decide\n\n## Processing\n\n- Human: Decide.\n'),
        ('01-start', 'start', None, ['records/in.md'], ['output/out.md'],
         {'next': 'step:check'},
         '# Receive\n\n## Processing\n\n- Agent: Receive.\n'),
    ])
    issues, nodes = read.read_process(proc, f'{PROC_COL}/tied', check_slug=True)
    assert issues == []
    start_id, check_id = f'{STEP_PREFIX}:start', f'{STEP_PREFIX}:check'
    assert [n['id'] for n in nodes[1:]] == [start_id, check_id]
    project.annotate(nodes)
    by_id = {n['id']: n for n in nodes}
    assert {r[0]: r[3] for r in by_id[start_id]['routes']} == {'next': 'neutral'}
    assert {r[0]: r[3] for r in by_id[check_id]['routes']} == {'approved': 'end', 'rejected': 'back'}

    # Inverted prefix: 02-start -> 01-check must also stay neutral, never flipping forward flow to "back" ("Loop").
    (proc / '01-start').rename(proc / '02-start')
    inv_issues, inv_nodes = read.read_process(proc, f'{PROC_COL}/tied', check_slug=True)
    assert inv_issues == []
    project.annotate(inv_nodes)
    inv_by_id = {n['id']: n for n in inv_nodes}
    assert {r[0]: r[3] for r in inv_by_id[start_id]['routes']} == {'next': 'neutral'}

    model = {
        'format': 'impacts-view/6', 'language': 'en', 'kind': 'process',
        'selection': {'process': nodes[0]['id'], 'revision': 'sha256:00000000'},
        'issues': [], 'nodes': nodes,
        'stand': {'kind': 'definition'}, 'map': project.map_tree(nodes, None, None),
        'matrix': project.matrix_view(nodes, None, None),
    }
    dom_en = render_page(tmp_path, write.page_html(model), f'#{start_id}')
    flow_en = text_content(next(e for e in elements(dom_en['sheet']) if e['attrs'].get('id') == 's-flow'))
    assert 'transition' in flow_en and 'Loop' not in flow_en
    dom_de = render_page(tmp_path, write.page_html({**model, 'language': 'de'}), f'#{start_id}')
    flow_de = text_content(next(e for e in elements(dom_de['sheet']) if e['attrs'].get('id') == 's-flow'))
    assert 'Übergang' in flow_de and 'Schleife' not in flow_de


def test_s4_duplicate_process_ids_attribute_cases_by_bound_tree_or_unresolved():
    signed_oid = '1' * 40
    cancelled_oid = '2' * 40
    shared_oid = '3' * 40
    pages = {
        'a-02-video.html': {
            'kind': 'process', 'issues': [],
            'selection': {'process': 'process:video', 'folder': '02-video', 'revision': f'git-tree:{signed_oid}'},
            'nodes': [{'id': 'process:video', 'kind': 'process', 'title': 'Signed order',
                       'children': ['step:start'], 'meta': {'result': {'summary': 'Signed'}}, 'sections': []},
                      {'id': 'step:start', 'kind': 'step', 'title': 'Start', 'children': [], 'meta': {'routes': {}}, 'sections': []}],
        },
        'a-video.html': {
            'kind': 'process', 'issues': [],
            'selection': {'process': 'process:video', 'folder': 'video', 'revision': f'git-tree:{cancelled_oid}'},
            'nodes': [{'id': 'process:video', 'kind': 'process', 'title': 'Cancelled order',
                       'children': ['step:start'], 'meta': {'result': {'summary': 'Cancelled'}}, 'sections': []},
                      {'id': 'step:start', 'kind': 'step', 'title': 'Start', 'children': [], 'meta': {'routes': {}}, 'sections': []}],
        },
        'v-signed-001.html': {
            'kind': 'case', 'issues': [],
            'selection': {'case': 'cases/signed-001', 'process': 'process:video', 'revision': f'git-tree:{signed_oid}'},
            'nodes': [{'id': 'process:video', 'kind': 'process', 'title': 'Signed order',
                       'children': ['step:start'], 'meta': {'result': {'summary': 'Signed'}}, 'sections': []},
                      {'id': 'step:start', 'kind': 'step', 'title': 'Start', 'children': [], 'meta': {'routes': {}}, 'sections': []}],
            'case': {'id': 'case:signed-001', 'title': 'Order 1', 'path': 'cases/signed-001/CONTEXT.md',
                     'meta': {'attempts': [{'step_ref': 'step:start', 'number': 1, 'status': 'active'}]}},
            'view': {'status': 'active', 'step': 'step:start', 'number': 1, 'phase': {'step:start': 'current'}},
            'stand': {'kind': 'current', 'step': 'step:start', 'step_title': 'Start', 'number': 1},
            'attempt_phases': ['current'],
        },
    }
    schemas = selection.SCHEMA_REGISTRY.schemas()
    heads = {'processes/02-video': signed_oid, 'processes/video': cancelled_oid}
    ov = project.overview(
        'ws', pages, heads, [], True, [], schemas,
        workspace_judged=True, pin='v0.14.0', release='v0.14.0',
    )
    by_title = {p['title']: p for p in ov['processes']}
    assert [c['id'] for c in by_title['Signed order']['cases']] == ['case:signed-001']
    assert by_title['Cancelled order']['cases'] == []
    assert ov['unassigned'] == []

    # When both duplicate folders share the exact same git-tree OID, attribution is ambiguous -> unassigned + unresolved.
    amb_heads = {'processes/02-video': shared_oid, 'processes/video': shared_oid}
    pages['v-signed-001.html']['selection']['revision'] = f'git-tree:{shared_oid}'
    ov_amb = project.overview(
        'ws', pages, amb_heads, [], True, [], schemas,
        workspace_judged=True, pin='v0.14.0', release='v0.14.0',
    )
    assert all(p['cases'] == [] for p in ov_amb['processes'])
    assert len(ov_amb['unassigned']) == 1 and ov_amb['unassigned'][0]['unresolved'] is True

    # S4 duplicate-unreadable: when Signed folder fails to render (`issues`), a case bound to signed_oid stays unassigned instead of falling into Cancelled.
    pages['v-signed-001.html']['selection']['revision'] = f'git-tree:{signed_oid}'
    pages['a-02-video.html'] = {
        'kind': 'process',
        'issues': [{'code': 'reference.unresolved', 'path': 'processes/02-video/start/CONTEXT.md', 'message': 'broken route'}],
        'selection': {'process': 'process:video', 'folder': '02-video', 'revision': None},
    }
    ov_broken = project.overview(
        'ws', pages, heads, [], True, [], schemas,
        workspace_judged=True, pin='v0.14.0', release='v0.14.0',
    )
    assert all(p['cases'] == [] for p in ov_broken['processes'])
    assert len(ov_broken['unassigned']) == 1 and ov_broken['unassigned'][0]['unresolved'] is True


def test_s5_handoff_origin_buttons_target_exact_producer_on_route_lines(tmp_path):
    proc = tmp_path / 'ap'
    capture_body = (
        '# Capture\n\n'
        '```md\n'
        f'On route `next`: `output/invoice_packet.md -> {STEP_PREFIX}:book:records/decoy.md`.\n'
        '```\n\n'
        '## Outputs and effects\n\n'
        f'On route `next`: `output/invoice_packet.md -> {STEP_PREFIX}:approve:records/packet.md`.\n'
        f'On route `next`: `output/booking_draft.md -> {STEP_PREFIX}:book:records/draft.md`.\n'
    )
    approve_body = (
        '# Approve\n\n'
        '```md\n'
        'Padding line 1\n'
        '```\n\n'
        '## Outputs and effects\n\n'
        f'On route `approved`: `output/approval_note.md -> {STEP_PREFIX}:book:records/approval.md`.\n'
    )
    _write_test_proc_and_steps(proc, 'ap', 'capture', [
        ('01-capture', 'capture', None, ['records/raw.md'], ['output/invoice_packet.md', 'output/booking_draft.md'],
         {'next': 'step:approve'}, capture_body),
        ('02-approve', 'approve', 'human', ['records/packet.md'], ['output/approval_note.md'],
         {'approved': 'step:book', 'rejected': 'end:rejected'}, approve_body),
        ('03-book', 'book', None, ['records/draft.md', 'records/approval.md'], ['output/ledger.md'],
         {'done': 'end:booked'}, '# Book\n\n## Inputs\n\nConsume packet and approval.\n'),
    ])
    issues, nodes = read.read_process(proc, f'{PROC_COL}/ap', check_slug=True)
    assert issues == []
    project.annotate(nodes)
    by_id = {n['id']: n for n in nodes}
    cap_lines = (proc / '01-capture/CONTEXT.md').read_text(encoding='utf-8').splitlines()
    app_lines = (proc / '02-approve/CONTEXT.md').read_text(encoding='utf-8').splitlines()
    expected_cap_line = next(i for i, l in enumerate(cap_lines, 1) if 'booking_draft.md' in l and 'On route' in l)
    expected_app_line = next(i for i, l in enumerate(app_lines, 1) if 'approval_note.md' in l and 'On route' in l)

    incoming = by_id[f'{STEP_PREFIX}:book']['incoming_handoffs']
    assert [(h['from_step'], h['source_path'], h['source_line']) for h in incoming] == [
        (f'{STEP_PREFIX}:capture', f'{PROC_COL}/ap/01-capture/CONTEXT.md', expected_cap_line),
        (f'{STEP_PREFIX}:approve', f'{PROC_COL}/ap/02-approve/CONTEXT.md', expected_app_line),
    ]

    model = {
        'format': 'impacts-view/6', 'language': 'en', 'kind': 'process',
        'selection': {'process': nodes[0]['id'], 'revision': 'sha256:12345678'},
        'issues': [], 'nodes': nodes,
        'stand': {'kind': 'definition'}, 'map': project.map_tree(nodes, None, None),
        'matrix': project.matrix_view(nodes, None, None),
    }
    dom = render_page(tmp_path, write.page_html(model), f'#{STEP_PREFIX}:book')
    inputs_sec = next(e for e in elements(dom['sheet']) if e['attrs'].get('id') == 's-inputs')
    origin_bar = next(e for e in elements(inputs_sec) if e['attrs'].get('class') == 'origin')
    buttons = [e for e in elements(origin_bar) if e['tagName'] == 'BUTTON']
    titles = [e['attrs']['title'] for e in buttons]
    labels = [text_content(e) for e in buttons]
    assert expected_cap_line == expected_app_line
    assert len(titles) == len(set(titles))  # zero duplicate origin tooltips
    assert len(labels) == len(set(labels))  # S5: colliding line numbers disambiguate visible labels with producer title
    assert any('Capture' in lbl for lbl in labels) and any('Approve' in lbl for lbl in labels)
    assert any('03-book/CONTEXT.md' in t and ('inputs' in t or 'Line' in t) for t in titles)
    assert any('01-capture/CONTEXT.md' in t and f'Line {expected_cap_line}' in t for t in titles)
    assert any('02-approve/CONTEXT.md' in t and f'Line {expected_app_line}' in t for t in titles)


@pytest.mark.parametrize('name,markdown,expected', [
    (
        'same_block',
        '## Inputs\n\n- **Source input**: records/a.md\n- **Data kind**: Commitment record\n',
        [{'input': 'records/a.md', 'kind': 'Commitment record'}],
    ),
    (
        'separate_paragraph',
        '## Inputs\n\n- **Source input**: records/a.md\n\nIntervening note.\n\n- **Data kind**: Commitment record\n',
        [{'input': None, 'kind': 'Commitment record'}],
    ),
    (
        'pre_block',
        '## Inputs\n\n<pre>\n- **Source input**: records/a.md\n- **Data kind**: Commitment record\n</pre>\n',
        [],
    ),
    (
        'html_comment_heading',
        '<!--\n## Inputs\n\n- **Source input**: records/a.md\n- **Data kind**: Commitment record\n-->\n',
        [],
    ),
    (
        'inline_html_comment',
        '## Inputs\n\n<!-- - **Source input**: records/decoy.md -->\n- **Data kind**: Commitment record\n',
        [{'input': None, 'kind': 'Commitment record'}],
    ),
    (
        'subheading_break',
        '## Inputs\n\n- **Source input**: records/a.md\n\n### Subheading\n\n- **Data kind**: Commitment record\n',
        [{'input': None, 'kind': 'Commitment record'}],
    ),
    (
        'archived_comment_after_sentence',
        '## Inputs\n\nArchived examples. <!--\n## Old examples\n- Source input: `records/first.md`\n- Data kind: `Foundations`\n\n-->\n',
        [],
    ),
    (
        'archived_pre_after_sentence',
        '## Inputs\n\nArchived examples. <pre>\n## Old examples\n- Source input: `records/first.md`\n- Data kind: `Foundations`\n\n</pre>\n',
        [],
    ),
])
def test_s5_source_kinds_isolates_contiguous_list_blocks_comments_and_pre(name, markdown, expected):
    _, _, sections = blocks.document(markdown, 1)
    found = project.source_kinds({'sections': sections})
    assert found == expected, (name, found)


def test_p5_minimize_verbs_unrecognized_state_matrix_trailing_none_and_localized_noscript(tmp_path):
    # 1. Maintained EN + DE verbs without sample sentences + unrecognized state.
    assert all(len(k.split()) <= 3 for k in project.MOVE_NAMES)
    unclear = ist_node(ist_text(
        tmp_path / 'unclear.md',
        lambda t: t.replace(
            'Trennung aufheben: Eingang legt die Fallakte direkt an (`hypothesis`)',
            'Unclear wording without a maintained verb (`hypothesis`)',
        ),
    ))
    nec = project.necessity(unclear)
    first = nec['rows'][0]['minimize']
    assert first['row'] == 4 and first['unrecognized'] is True and first['mismatch'] is False
    assert all(not r['minimize']['unrecognized'] for r in nec['rows'][1:])

    ist_model = selection.as_is_page(tmp_path / 'unclear.md', 'unclear.md')
    en_sheet = text_content(render_page(tmp_path, write.page_html({**ist_model, 'language': 'en'}))['sheet'])
    de_sheet = text_content(render_page(tmp_path, write.page_html({**ist_model, 'language': 'de'}))['sheet'])
    assert 'Proposal verb not recognized' in en_sheet
    assert 'Vorschlagsverb nicht erkannt' in de_sheet

    # 2. Trailing None row/column in matrix_view and zero unconsumed dead keys.
    nodes = [
        {'id': 'process:m', 'kind': 'process', 'title': 'M', 'children': ['step:s1', 'step:s2'], 'meta': {}, 'sections': []},
        {'id': 'step:s1', 'kind': 'step', 'title': 'S1', 'children': [], 'meta': {'routes': {}}, 'routes': [], 'sections': []},
        {'id': 'step:s2', 'kind': 'step', 'title': 'S2', 'children': [], 'meta': {'phase': 'Intake', 'owner': 'Clerk', 'routes': {}}, 'routes': [], 'sections': []},
    ]
    project.annotate(nodes)
    mat = project.matrix_view(nodes, None, None)
    assert mat['phases'] == ['Intake', None]
    assert mat['owners'] == ['Clerk', None]
    assert set(mat) == {'phases', 'owners', 'rows', 'handoffs'}
    summary = project._bound_input_summary({
        'path': 'cases/c-1/start/001/output/out.md', 'input': 'out.md', 'sha256': 'a' * 64,
    })
    assert summary is not None and 'producer_attempt_dir' not in summary

    # 3. No dead teilprozess or initial window scrolling in page.html.
    page_src = write.TEMPLATE.read_text(encoding='utf-8')
    assert 'teilprozess' not in page_src.lower()
    initial_centering = page_src.split('if (render() && vorgang && position)', 1)[1].split('if (MODEL.kind === "overview")', 1)[0]
    assert 'scrollIntoView' not in initial_centering
    assert 'window.scrollBy' not in page_src

    # 4. Localized German <noscript> step execution phases.
    case_entry = {'step_ref': 'step:s1', 'number': 1, 'status': 'waiting', 'resume': {'trigger': 'Approval'}}
    case_node = {'id': 'case:c1', 'kind': 'case', 'title': 'C1', 'meta': {'attempts': [case_entry]}, 'sections': []}
    view = {'status': 'waiting', 'step': 'step:s1', 'number': 1, 'phase': {'step:s1': 'waiting', 'step:s2': 'future'}}
    de_case_html = write.page_html({
        'language': 'de', 'kind': 'case', 'issues': [],
        'selection': {'case': 'cases/c1', 'process': 'process:m', 'revision': 'git-tree:' + 'a' * 40},
        'nodes': nodes, 'case': case_node, 'view': view,
        'stand': project.stand(nodes, case_node, view),
        'map': project.map_tree(nodes, case_node, view),
        'matrix': project.matrix_view(nodes, case_node, view), 'attempt_phases': ['waiting'],
    })
    noscript = re.search(r'<noscript>(.*?)</noscript>', de_case_html, re.S).group(1)
    assert '(wartend)' in noscript and '(noch nicht erreicht)' in noscript
    assert '(waiting)' not in noscript and '(future)' not in noscript

    # 5. guide.html English purity, impersonal German register, and D4 provisional-form / stage cues.
    guide_src = (Path(write.__file__).resolve().parent / 'guide.html').read_text(encoding='utf-8')
    en_blocks = '\n'.join(re.findall(r'<span lang="en">(.*?)</span>', guide_src, re.S))
    de_blocks = '\n'.join(re.findall(r'<span lang="de">(.*?)</span>', guide_src, re.S))
    assert en_blocks and de_blocks
    for tok in ('Hauptprozess', 'Arbeitsschritt', 'Vorgang', 'Ist-Prozess'):
        assert tok not in en_blocks
    assert not re.search(r'\b(?:du|dein|deine|deinem|deinen|deiner|dir|dich)\b', de_blocks, re.I)
    assert 'B vs. A' in en_blocks and 'C vs. B' in en_blocks and 'C vs. A' in en_blocks
    assert 'provisional' in en_blocks.lower() and 'vorläufig' in de_blocks.lower()
