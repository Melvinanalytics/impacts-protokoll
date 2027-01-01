"""Synthetic version selection: only the matching major/minor is judged."""
import json

import pytest

from impacts_protocol import validate
from impacts_protocol.cli import main
from impacts_protocol.model import NotJudged
from impacts_protocol.view import site_model
from tests import PIN
from tests.support import (
    HUMAN, committed_workspace, make_attempt, entry_active, read_context,
    replace_context, write_context, write_hauptprozess, write_vorgang,
)


def run_fixture(tmp_path):
    root, revision = committed_workspace(tmp_path)
    attempt = make_attempt(root / 'cases' / 'old', 'start', 1, input_bytes='synthetic')
    vorgang = write_vorgang(root, 'old', revision, [entry_active('start', 1, attempt)])
    return root, revision, vorgang


@pytest.mark.parametrize('recorded,closed,judged,issues', [
    ('v4.6.1', False, True, ["binding.reference_digest"]),
    ('v4.6.0', False, True, ["binding.reference_digest"]),
    ('v4.6.99', False, True, ["binding.reference_digest"]),
    ('v4.5.0', True, False, ["binding.protocol_mismatch"]),
    ('v4.5.0', False, False, ["binding.protocol_mismatch"]),
    ('v4.7.0', False, False, ["binding.revision"]),
    ('v5.6.0', False, False, ["binding.revision"]),
])
def test_selection_compares_major_and_minor(tmp_path, recorded, closed, judged, issues):
    root, _, vorgang = run_fixture(tmp_path)
    replace_context(root / "CONTEXT.md", {"type": "workspace", "protocol": "v4.6.1"})
    path = vorgang / 'CONTEXT.md'
    meta = read_context(path)
    meta['protocol'] = recorded
    meta['attempts'][0]['read'][0]['sha256'] = 'sha256:' + '0' * 64
    if closed:
        meta['attempts'][0]['status'] = 'aborted'
        meta['attempts'][0]['approval'] = HUMAN
    replace_context(path, meta)
    report = validate(root, release="v4.6.1")
    assert [issue.code for issue in report.issues] == issues
    assert report.judged["case"] == int(judged)
    assert bool(report.not_judged) is not judged
    if not judged:
        assert report.not_judged == (NotJudged('cases/old/CONTEXT.md', recorded, 'v4.6.1'),)


def test_pinless_case_with_legacy_keys_fails_schema_instead_of_escaping_judgment(tmp_path):
    """S2: every case requires an explicit protocol pin; eingabe_hash never skips judgment."""
    root, _, vorgang = run_fixture(tmp_path)
    path = vorgang / 'CONTEXT.md'
    meta = read_context(path)
    del meta['protocol']
    meta['hauptprozess_revision'] = 'old-format'
    meta['laufpfad'] = [None, {'eingabe_hash': None}]
    replace_context(path, meta)
    report = validate(root)
    assert not report.valid
    assert not report.not_judged
    assert [(i.code, i.path) for i in report.issues] == [('schema.invalid', 'cases/old/CONTEXT.md')]
    assert main(['validate', str(root)]) == 1


def test_retired_collections_and_incompatible_cases_fail_closed_in_validate_and_preview(tmp_path, capsys):
    """C1-C3: retired collections and non-v0.14 cases fail closed; --preview-pin stays diagnostic."""
    root, revision = committed_workspace(tmp_path)

    # Empty retired folder is a layout/structure issue, never evidence of an unjudged case debt.
    (root / 'vorgaenge').mkdir()
    empty_rep = validate(root)
    assert not empty_rep.valid and empty_rep.not_judged == ()
    assert [(i.code, i.path) for i in empty_rep.issues] == [('structure.level', 'vorgaenge')]

    # Populated retired collection (even a closed v0.13.1 stop) fails closed with path, pin and reader guidance.
    old_path = root / 'vorgaenge/old/CONTEXT.md'
    write_context(old_path, {
        'type': 'vorgang',
        'protocol': 'v0.13.1',
        'id': 'vorgang:old',
        'hauptprozess_revision': 'old-format',
        'laufpfad': [{'arbeitsschritt_ref': 'arbeitsschritt:start', 'nummer': 1, 'status': 'abgebrochen'}],
    })
    report = validate(root)
    assert not report.valid and report.superseded == ()
    assert report.not_judged == (NotJudged('vorgaenge/old/CONTEXT.md', 'v0.13.1', PIN),)
    assert any(
        i.code == 'binding.protocol_mismatch'
        and i.path == 'vorgaenge/old/CONTEXT.md'
        and 'v0.13.1' in i.message
        and 'pinned' in i.message.lower()
        for i in report.issues
    )
    assert main(['validate', str(root)]) == 1
    out = capsys.readouterr().out
    assert 'vorgaenge/old/CONTEXT.md' in out and 'v0.13.1' in out
    assert main(['validate', str(root), '--json']) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload['valid'] is False and payload['superseded'] == []
    assert payload['not_judged'] == [{'path': 'vorgaenge/old/CONTEXT.md', 'protocol': 'v0.13.1'}]

    # --preview-pin on a v0.13.1 workspace with an open wait reports uncovered work explicitly and never supersedes.
    replace_context(root / 'CONTEXT.md', {'type': 'workspace', 'protocol': 'v0.13.1'})
    write_context(old_path, {
        'type': 'vorgang',
        'protocol': 'v0.13.1',
        'id': 'vorgang:old',
        'hauptprozess_revision': f'git-tree:{revision}',
        'laufpfad': [{'arbeitsschritt_ref': 'arbeitsschritt:start', 'nummer': 1, 'status': 'wartend',
                      'wiedereinstieg': {'ausloeser': 'reply', 'faellig': '2026-12-31T18:00:00+01:00'}}],
    })
    preview = validate(root, preview_pin=True)
    assert not preview.valid and preview.preview_pin is True and preview.superseded == ()
    assert preview.not_judged == (NotJudged('vorgaenge/old/CONTEXT.md', 'v0.13.1', PIN),)
    assert any(i.code == 'binding.protocol_mismatch' and i.path == 'vorgaenge/old/CONTEXT.md' for i in preview.issues)

    # Active v0.14 continuation cannot supersede a retired vorgaenge/ path.
    replace_context(root / 'CONTEXT.md', {'type': 'workspace', 'protocol': PIN})
    attempt = make_attempt(root / 'cases' / 'current', 'start', 1, input_bytes='synthetic')
    cont = write_vorgang(root, 'current', revision, [entry_active('start', 1, attempt)])
    cont_meta = read_context(cont / 'CONTEXT.md')
    cont_meta['predecessor'] = 'vorgaenge/old/CONTEXT.md'
    replace_context(cont / 'CONTEXT.md', cont_meta)
    refused = validate(root)
    assert not refused.valid and refused.superseded == ()
    assert any(i.code == 'schema.invalid' and i.path == 'cases/current/CONTEXT.md' for i in refused.issues)


def test_current_without_protocol_is_version_missing(tmp_path):
    root, _, vorgang = run_fixture(tmp_path)
    path = vorgang / 'CONTEXT.md'
    meta = read_context(path)
    del meta['protocol']
    replace_context(path, meta)
    report = validate(root)
    assert not report.not_judged
    assert len(report.issues) == 1 and report.issues[0].code == 'schema.invalid'
    msg = report.issues[0].message
    assert 'protocol pin missing' in msg and 'Git history' in msg
    assert f'add protocol: {PIN}' not in msg


@pytest.mark.parametrize('recorded', [None, 4, '', '0.4.0', 'v0.4', 'v0.4.0-rc1', 'v0.04.0', 'v0.4.0\n'])
def test_malformed_explicit_version_cannot_skip_judgment(tmp_path, recorded):
    root, _, vorgang = run_fixture(tmp_path)
    path = vorgang / 'CONTEXT.md'
    meta = read_context(path)
    meta['protocol'] = recorded
    replace_context(path, meta)
    report = validate(root)
    assert report.issues and not report.not_judged


def test_workspace_pin_required_and_well_formed(tmp_path):
    root, _, _ = run_fixture(tmp_path)
    path = root / 'CONTEXT.md'
    meta = read_context(path)
    assert meta['protocol'] == PIN
    del meta['protocol']
    replace_context(path, meta)
    missing = validate(root)
    assert not missing.valid
    assert [(issue.code, issue.message) for issue in missing.issues] == [('schema.invalid', f'protocol pin missing; add protocol: {PIN} to the frontmatter')]
    meta['protocol'] = 'v0.4'
    replace_context(path, meta)
    assert not validate(root).valid


def test_viewer_excludes_not_judged_from_valid_and_failed_counts(tmp_path):
    root, _, vorgang = run_fixture(tmp_path)
    path = vorgang / 'CONTEXT.md'
    meta = read_context(path)
    meta['protocol'] = 'v0.3.32'
    meta['process_revision'] = 'old-format'
    meta['attempts'][0]['status'] = 'aborted'
    meta['attempts'][0]['approval'] = HUMAN
    replace_context(path, meta)
    pages = site_model(root)
    model = pages['v-old.html']
    assert model['not_judged']['protocol'] == 'v0.3.32'
    assert [i['code'] for i in model['issues']] == ['binding.protocol_mismatch'] and 'nodes' not in model
    overview = pages['index.html']
    pop = overview['population']
    assert pop['cases_not_judged'] == 1
    assert pop['cases_refused'] == 0
    assert overview['unassigned'][0]['not_judged'] == model['not_judged']
    assert any(r['path'] == 'cases/old/CONTEXT.md' for r in overview['incomplete_inventory'])


@pytest.mark.parametrize('language,label', [('en', 'not judged'), ('de', 'nicht beurteilt')])
def test_viewer_renders_not_judged_page_and_overview(tmp_path, language, label):
    from impacts_protocol.view.write import page_html
    from tests.test_view import render_page, text_content

    root, _, vorgang = run_fixture(tmp_path)
    path = vorgang / 'CONTEXT.md'
    meta = read_context(path)
    meta['protocol'] = 'v0.3.32'
    meta['process_revision'] = 'legacy'
    meta['attempts'][0]['status'] = 'aborted'
    meta['attempts'][0]['approval'] = HUMAN
    replace_context(path, meta)
    pages = site_model(root)
    for name in ['v-old.html', 'index.html']:
        html = page_html({**pages[name], 'language': language})
        text = text_content(render_page(tmp_path, html)['sheet']).lower()
        assert label in text


@pytest.mark.parametrize('pin', ['v0.3.31', 'v7.0.0'])
def test_mismatched_workspace_pin_skips_every_descendant(tmp_path, capsys, pin):
    root, _, _ = run_fixture(tmp_path)
    replace_context(root / 'CONTEXT.md', {'type': 'workspace', 'protocol': pin})
    (root / 'processes/video/CONTEXT.md').write_text('invalid definition')
    (root / 'cases/old/CONTEXT.md').write_text('invalid case')
    (root / 'unformed').mkdir()
    (root / 'unformed/notes.md').write_text('no Form line declares this folder')
    (root / 'loose-note.md').write_text('unlinked loose file at root')
    report = validate(root)
    assert report.release == PIN and report.pin == pin
    assert not report.valid and not report.workspace_judged
    assert [(i.code, i.path) for i in report.issues] == [('binding.protocol_mismatch', 'CONTEXT.md')]
    assert report.not_judged == (NotJudged('CONTEXT.md', pin, PIN),)
    assert main(['validate', str(root)]) == 1
    out = capsys.readouterr().out
    assert out.startswith(
        f'impacts validate {PIN} against pin {pin}: 0 workspaces, 0 processes, '
        '0 steps, 0 cases judged; 0 cases not judged; workspace not judged\n'
        f'workspace not judged under {PIN}: pinned {pin}\n'
        'binding.protocol_mismatch: CONTEXT.md: '
    )
    assert main(['validate', str(root), '--json']) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary['workspace_judged'] is False
    assert summary['valid'] is False
    assert [i['code'] for i in summary['issues']] == ['binding.protocol_mismatch']
    assert summary['not_judged'] == [{'path': 'CONTEXT.md', 'protocol': pin}]
    with pytest.raises(SystemExit) as removed_flag:
        main(['validate', str(root), '--require-judged'])
    assert removed_flag.value.code == 2
    capsys.readouterr()


def test_missing_workspace_pin_is_one_issue_even_with_broken_descendants(tmp_path):
    root, _, _ = run_fixture(tmp_path)
    replace_context(root / 'CONTEXT.md', {'type': 'workspace'})
    (root / 'processes/video/CONTEXT.md').write_text('invalid definition')
    (root / 'cases/old/CONTEXT.md').write_text('invalid case')
    report = validate(root)
    assert not report.not_judged
    assert [(i.code, i.message) for i in report.issues] == [('schema.invalid', f'protocol pin missing; add protocol: {PIN} to the frontmatter')]


def test_default_validate_passes_context_map_candidate_and_rejects_incompatible_case_pin(tmp_path, capsys):
    root, _, vorgang = run_fixture(tmp_path)
    with (root / 'CONTEXT.md').open('a') as router:
        router.write('\nForm: analysis/ Context Map per candidate\n[analysis](analysis/)\n')
    write_hauptprozess(root / 'analysis/candidate')
    (root / 'analysis/CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Candidate](candidate/)\n')
    clean = validate(root)
    assert clean.valid, [(i.code, i.path) for i in clean.issues]

    meta = read_context(vorgang / 'CONTEXT.md')
    meta['protocol'] = 'v0.3.32'
    meta['attempts'][0]['status'] = 'aborted'
    meta['attempts'][0]['approval'] = HUMAN
    replace_context(vorgang / 'CONTEXT.md', meta)
    report = validate(root)
    assert not report.valid
    assert [(i.code, i.path) for i in report.issues] == [('binding.protocol_mismatch', 'cases/old/CONTEXT.md')]
    assert report.workspace_judged
    assert report.not_judged_counts == {'case': 1}
    assert main(['validate', str(root)]) == 1
    capsys.readouterr()
    assert main(['validate', str(root), '--json']) == 1
    assert json.loads(capsys.readouterr().out)['workspace_judged'] is True


def test_default_validate_keeps_exit_1_for_a_judged_workspace_with_issues(tmp_path):
    root, _, _ = run_fixture(tmp_path)
    (root / 'cases/old/CONTEXT.md').write_text('invalid case')
    assert validate(root).workspace_judged
    assert main(['validate', str(root)]) == 1
