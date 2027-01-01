"""W1 A+N+F: synthetic execution and byte-binding counterexamples."""
import hashlib
import os
import re
import subprocess

import pytest

from impacts_protocol import file_references, validate
from tests.support import (
    HUMAN, committed_workspace, entry_active, entry_completed, git, make_attempt,
    read_context, replace_context, write_context, write_vorgang, write_workstep,
)


def issue_codes(root):
    return {issue.code for issue in validate(root).issues}


def pair(tmp_path):
    root, revision = committed_workspace(tmp_path)
    case = root / 'cases/test'
    first = make_attempt(case, 'start', 1, input_bytes='source', output_bytes='result')
    second = make_attempt(case, 'pruefen', 1, input_bytes='review')
    a = entry_completed('start', 1, first, 'weiter')
    b = entry_active('pruefen', 1, second)
    b['read'] = [dict(ref, input='input/auftrag.md') for ref in file_references(root, ['cases/test/start/001/output/ergebnis.md'])]
    write_vorgang(root, 'test', revision, [a, b])
    return root, case, a, b


def test_successor_references_completed_output_without_copy(tmp_path):
    root, case, _, _ = pair(tmp_path)
    assert validate(root).valid
    assert [p.name for p in (case / 'pruefen/001').iterdir()] == ['output']
    assert not list(case.glob('*/*/input'))


@pytest.mark.parametrize('mutation,code', [('tamper', 'binding.reference_digest'), ('remove', 'binding.reference_missing')])
def test_referenced_working_tree_file_must_match(tmp_path, mutation, code):
    root, case, _, _ = pair(tmp_path)
    path = case / 'start/001/output/ergebnis.md'
    if mutation == 'tamper':
        path.write_text('changed')
    else:
        path.unlink()
    assert code in issue_codes(root)


def test_versioned_source_reads_recorded_blob_after_edit_or_removal(tmp_path):
    root, _, a, _ = pair(tmp_path)
    reference = a['read'][0]
    path = root / reference['path']
    path.write_text('later revision')
    assert validate(root).valid
    path.unlink()
    assert validate(root).valid


def test_commit_without_reference_path_is_rejected(tmp_path):
    root, case, a, b = pair(tmp_path)
    a['read'][0]['path'] = 'foundations/absent.md'
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert 'binding.reference_missing' in issue_codes(root)


def test_attempt_rejects_input_directory(tmp_path):
    root, case, _, _ = pair(tmp_path)
    (case / 'pruefen/001/input').mkdir()
    assert 'structure.attempt_child' in issue_codes(root)


@pytest.mark.parametrize('numbers,expected', [([1, 3], 'execution.attempt_sequence'), ([1, 1], 'execution.attempt_duplicate'), ([2], 'execution.attempt_sequence')])
def test_attempt_sequence(tmp_path, numbers, expected):
    root, revision = committed_workspace(tmp_path)
    write_workstep(root / 'processes/video', 'start', routes={'again': 'step:start', 'end': 'end:done', 'review': 'step:pruefen'})
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'Synthetic loop')
    revision = git(root, 'rev-parse', 'HEAD:processes/video')
    entries = []
    case = root / 'cases/sequence'
    for index, number in enumerate(numbers):
        path = make_attempt(case, 'start', number, input_bytes='source', output_bytes='result')
        entry = entry_completed('start', number, path, 'again') if index < len(numbers)-1 else entry_active('start', number, path)
        entries.append(entry)
    write_vorgang(root, 'sequence', revision, entries)
    assert expected in issue_codes(root)
    if expected == 'execution.attempt_duplicate':
        assert sum(i.code == expected for i in validate(root).issues) == 1
        assert 'execution.attempt_sequence' not in issue_codes(root)


def test_attempt_999_accepted_and_1000_rejected(tmp_path):
    root, revision = committed_workspace(tmp_path)
    write_workstep(root / 'processes/video', 'start', routes={'again': 'step:start', 'end': 'end:done', 'review': 'step:pruefen'})
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'Synthetic loop')
    revision = git(root, 'rev-parse', 'HEAD:processes/video')
    case = root / 'cases/limit'
    entries = []
    for number in range(1, 1000):
        path = case / 'start' / f'{number:03}' / 'output/ergebnis.md'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'fixed')
        entries.append({'step_ref': 'step:start', 'number': number,
                        'status': 'completed', 'status_since': '2026-08-30T09:00:00+02:00',
                        'selected_route': 'again' if number < 999 else 'end',
                        'read': [{'input': 'input/auftrag.md', 'store': 'synthetic-store', 'key': 'key', 'sha256': 'sha256:'+'0'*64}],
                        'written': file_references(root, [path.relative_to(root).as_posix()])})
    write_vorgang(root, 'limit', revision, entries)
    assert validate(root).valid, validate(root).issues
    entries[-1]['selected_route'] = 'again'
    entries.append(dict(entries[-1], number=1000, status='active'))
    entries[-1].pop('selected_route')
    entries[-1].pop('written')
    write_vorgang(root, 'limit', revision, entries)
    assert 'execution.attempt_limit' in issue_codes(root)


@pytest.mark.parametrize('start,predecessor,valid', [('pruefen', True, True), ('start', True, True), ('pruefen', False, False)])
def test_predecessor_start_on_active_line_case(tmp_path, start, predecessor, valid):
    root, revision = committed_workspace(tmp_path)
    old_case = root / 'cases/old'
    a1 = make_attempt(old_case, 'start', 1, input_bytes='source', output_bytes='done')
    a2 = make_attempt(old_case, 'pruefen', 1, input_bytes='review')
    wait_doc = old_case / 'pruefen/001/output/wait.md'
    wait_doc.write_text('Waiting for sign-off.\n', encoding='utf-8')
    e2 = entry_active('pruefen', 1, a2)
    e2['status'] = 'waiting'
    e2['resume'] = {'trigger': 'signoff', 'continuation_ref': 'cases/old/pruefen/001/output/wait.md'}
    write_vorgang(root, 'old', revision, [entry_completed('start', 1, a1, 'weiter'), e2])

    case = root / 'cases/new'
    path = make_attempt(case, start, 1, input_bytes='source')
    write_vorgang(root, 'new', revision, [entry_active(start, 1, path)])
    if predecessor:
        meta = read_context(case / 'CONTEXT.md')
        meta['predecessor'] = 'cases/old/CONTEXT.md'
        replace_context(case / 'CONTEXT.md', meta)
    rep = validate(root)
    assert rep.valid is valid
    assert rep.superseded == (('cases/old/CONTEXT.md',) if (predecessor and valid) else ())


def test_foreign_predecessor_and_output_paths_rejected_without_retired_folder_present(tmp_path):
    """P2-P3: reject foreign vorgaenge/... predecessor and output edges even with no vorgaenge/ folder on disk."""
    root, revision = committed_workspace(tmp_path)
    assert not (root / 'vorgaenge').exists()

    # 1. Foreign predecessor path without vorgaenge/ directory on disk.
    case_pred = root / 'cases/pred-edge'
    att_pred = make_attempt(case_pred, 'start', 1, input_bytes='source')
    write_vorgang(root, 'pred-edge', revision, [entry_active('start', 1, att_pred)])
    meta_pred = read_context(case_pred / 'CONTEXT.md')
    meta_pred['predecessor'] = 'vorgaenge/old/CONTEXT.md'
    replace_context(case_pred / 'CONTEXT.md', meta_pred)
    rep_pred = validate(root)
    assert not rep_pred.valid and rep_pred.superseded == ()
    assert {i.code for i in rep_pred.issues} == {'schema.invalid', 'execution.attempt'}
    assert all(i.path == 'cases/pred-edge/CONTEXT.md' for i in rep_pred.issues)

    # 2. Foreign cross-case output path without vorgaenge/ directory on disk.
    meta_pred.pop('predecessor')
    meta_pred['attempts'][0]['read'] = [{
        'input': 'input/auftrag.md',
        'path': 'vorgaenge/old/start/001/output/ergebnis.md',
        'sha256': 'sha256:' + 'a' * 64,
    }]
    replace_context(case_pred / 'CONTEXT.md', meta_pred)
    rep_out = validate(root)
    assert not rep_out.valid
    assert [(i.code, i.path) for i in rep_out.issues] == [('binding.reference_missing', 'cases/pred-edge/CONTEXT.md')]
    assert 'active case under cases/' in rep_out.issues[0].message


@pytest.mark.parametrize('value', ['cases/absent/CONTEXT.md', 'cases/new/CONTEXT.md', '../outside/CONTEXT.md'])
def test_predecessor_path_must_resolve_to_another_vorgang(tmp_path, value):
    root, case, _, _ = pair(tmp_path)
    meta = read_context(case / 'CONTEXT.md')
    meta['predecessor'] = value.replace('/new/', '/test/')
    replace_context(case / 'CONTEXT.md', meta)
    assert not validate(root).valid


def test_open_producer_cannot_supply_a_reference_even_with_correct_digest(tmp_path):
    root, case, a, b = pair(tmp_path)
    a['status'] = 'active'
    a.pop('written')
    a.pop('selected_route')
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert 'binding.reference_missing' in issue_codes(root)


def test_reference_from_a_completed_predecessor_vorgang_needs_no_copy(tmp_path):
    root, case, a, b = pair(tmp_path)
    meta = read_context(case / 'CONTEXT.md')
    write_vorgang(root, 'consumer', meta['process_revision'].removeprefix('git-tree:'),
                  [dict(a, number=1, status='active', read=b['read'])])
    consumer = root / 'cases/consumer'
    updated = read_context(consumer / 'CONTEXT.md')
    updated['attempts'][0].pop('written')
    updated['attempts'][0].pop('selected_route')
    (consumer / 'start/001/output').mkdir(parents=True)
    replace_context(consumer / 'CONTEXT.md', updated)
    assert validate(root).valid
    assert not list(consumer.glob('*/*/input'))


@pytest.mark.parametrize('key', ['unknown-key', 'opaque\0key', 'x' * 256])
def test_external_store_reference_is_shape_only(tmp_path, key):
    root, case, a, b = pair(tmp_path)
    a['read'] = [{'input': 'input/auftrag.md', 'store': 'unavailable-synthetic-store', 'key': key, 'sha256': 'sha256:'+'f'*64}]
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert validate(root).valid
    a['read'][0].pop('key')
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert 'schema.invalid' in issue_codes(root)


@pytest.mark.parametrize('source', ['tracked', 'untracked', 'normalized'])
def test_external_store_key_cannot_name_a_working_tree_file(tmp_path, source):
    root, case, a, b = pair(tmp_path)
    key = a['read'][0]['path']
    if source != 'tracked':
        key = 'foundations/uncommitted.md'
        (root / key).parent.mkdir(parents=True, exist_ok=True)
        (root / key).write_text('Synthetic uncommitted source')
        with (root / 'CONTEXT.md').open('a') as router:
            router.write('\nForm: foundations/ Knowledge Bundle per topic\n[Foundations](foundations/CONTEXT.md)\n')
        (root / 'foundations/CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Source](uncommitted.md)\n')
    if source == 'normalized':
        key = 'foundations/../' + key
    a['read'] = [{'input': 'input/auftrag.md', 'store': 'synthetic-store',
                  'key': key, 'sha256': 'sha256:' + 'f' * 64}]
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    report = validate(root)
    assert [i.code for i in report.issues] == ['binding.reference_missing']
    assert f'External-store key {key!r} resolves to a working-tree file' in report.issues[0].message
    assert report.external_references_not_verified == 1


def test_external_store_count_across_judged_vorgaenge_and_cli(tmp_path, capsys):
    import json
    from impacts_protocol.cli import main

    root, case, a, b = pair(tmp_path)
    reference = {'input': 'input/auftrag.md', 'store': 'synthetic-store',
                 'key': 'unknown-object', 'sha256': 'sha256:' + 'f' * 64}
    a['read'] = [reference]
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    revision = read_context(case / 'CONTEXT.md')['process_revision'].removeprefix('git-tree:')

    path = make_attempt(root / 'cases/current', 'start', 1, input_bytes='Synthetic count source')
    entry = entry_active('start', 1, path)
    entry['read'] = [reference]
    write_vorgang(root, 'current', revision, [entry])

    report = validate(root)
    assert report.valid, report.issues
    assert len(report.not_judged) == 0
    assert report.external_references_not_verified == 2
    assert main(['validate', str(root), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['external_references_not_verified'] == 2
    assert main(['validate', str(root)]) == 0
    assert '2 references in external stores not verified by Core' in capsys.readouterr().out.splitlines()

    # Unjudged future-pinned case does not increment verified/counted judged external store references.
    fut_path = make_attempt(root / 'cases/future', 'start', 1, input_bytes='Future count source')
    fut_entry = entry_active('start', 1, fut_path)
    fut_entry['read'] = [reference]
    fut_dir = write_vorgang(root, 'future', revision, [fut_entry])
    replace_context(fut_dir / 'CONTEXT.md', {**read_context(fut_dir / 'CONTEXT.md'), 'protocol': 'v1.0.0'})
    fut_rep = validate(root)
    assert not fut_rep.valid and len(fut_rep.not_judged) == 1
    assert fut_rep.external_references_not_verified == 2
    (fut_dir / 'CONTEXT.md').unlink()
    import shutil
    shutil.rmtree(fut_dir)

    current = root / 'cases/current/CONTEXT.md'
    metadata = read_context(current)
    metadata.pop('protocol')
    replace_context(current, metadata)
    report = validate(root)
    assert not report.valid
    assert report.external_references_not_verified == 1
    replace_context(root / 'CONTEXT.md', {'type': 'workspace', 'protocol': 'v0.3.32'})
    assert validate(root).external_references_not_verified == 0


def test_completed_attempt_must_inventory_every_output(tmp_path):
    root, case, _, _ = pair(tmp_path)
    (case / 'start/001/output/extra.md').write_text('additional output')
    assert 'binding.reference_missing' in issue_codes(root)


@pytest.mark.parametrize('directory', ['foundations', 'records'])
def test_versioned_source_unicode_name_is_read_as_raw_git_path(tmp_path, directory):
    root, case, a, b = pair(tmp_path)
    relative = directory + ('/unicode/quelle-ä.md' if directory == 'records' else '/quelle-ä.md')
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'immutable\0binary')
    if directory == 'foundations':
        with (root / 'CONTEXT.md').open('a') as router:
            router.write('\nForm: foundations/ Knowledge Bundle per topic\n[Foundations](foundations/CONTEXT.md)\n')
        (root / 'foundations/CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Source](quelle-ä.md)\n')
    else:
        with (root / 'records/CONTEXT.md').open('a') as router:
            router.write('- [unicode](unicode/)\n')
    git(root, 'add', directory)
    git(root, 'commit', '-qm', 'Synthetic Unicode source')
    a['read'] = [{**file_references(root, [relative])[0], 'input': 'input/auftrag.md', 'revision': 'git-commit:' + git(root, 'rev-parse', 'HEAD')}]
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert validate(root).valid


@pytest.mark.parametrize('field,value', [('sha256', 'sha256:'+'0'*64+'\n'), ('revision', 'git-commit:'+'0'*40+'\n'), ('path', 'foundations/source.md\n')])
def test_reference_tokens_have_exact_boundaries(tmp_path, field, value):
    root, case, a, b = pair(tmp_path)
    a['read'][0][field] = value
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert 'schema.invalid' in issue_codes(root)


def test_predecessor_completed_position_uses_its_own_definition(tmp_path):
    """C4/C7: completed v0.14 predecessor resolves its chosen route from its own bound process_revision."""
    root, old_rev = committed_workspace(tmp_path)
    old_case = root / 'cases/old'
    old_att = make_attempt(old_case, 'start', 1, input_bytes='source', output_bytes='result')
    write_vorgang(root, 'old', old_rev, [entry_completed('start', 1, old_att, 'weiter')])

    # A later v0.14 process revision routes the same key ('weiter') to step:start instead of step:pruefen.
    path = root / 'processes/video/start/CONTEXT.md'
    meta = read_context(path)
    meta['routes'] = {'weiter': 'step:start', 'review': 'step:pruefen'}
    replace_context(path, meta)
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'Synthetic changed route')
    revision = git(root, 'rev-parse', 'HEAD:processes/video')
    target = root / 'cases/new'
    attempt = make_attempt(target, 'pruefen', 1, input_bytes='source')
    write_vorgang(root, 'new', revision, [entry_active('pruefen', 1, attempt)])
    meta = read_context(target / 'CONTEXT.md')
    meta['predecessor'] = 'cases/old/CONTEXT.md'
    replace_context(target / 'CONTEXT.md', meta)
    rep = validate(root)
    assert rep.valid, rep.issues
    assert rep.superseded == ('cases/old/CONTEXT.md',)


def test_s2_application_revision_and_versuch_rejected(tmp_path):
    root, revision = committed_workspace(tmp_path)
    write_context(root / 'cases/old/CONTEXT.md', {
        'type': 'case', 'protocol': 'v0.14.0', 'id': 'case:old', 'application_revision': f'git-tree:{revision}',
        'attempts': [{'step_ref': 'step:start', 'versuch': 1, 'status': 'active', 'status_since': '2026-12-31T10:00:00+01:00', 'read': []}]})
    report = validate(root)
    assert not report.valid
    assert 'schema.invalid' in {i.code for i in report.issues}


def _successor_of_old(root, revision, predecessor_path='cases/old/CONTEXT.md'):
    target = root / 'cases/new'
    attempt = make_attempt(target, 'pruefen', 1, input_bytes='source')
    write_vorgang(root, 'new', revision, [entry_active('pruefen', 1, attempt)])
    meta = read_context(target / 'CONTEXT.md')
    meta['predecessor'] = predecessor_path
    replace_context(target / 'CONTEXT.md', meta)
    return validate(root)


@pytest.mark.parametrize('step', ['start', 'pruefen'])
@pytest.mark.parametrize('line', ['check: A---B checked', 'check: "A---B checked"', 'check: Part 1 --- Part 2'])
def test_predecessor_tree_reads_dashes_inside_frontmatter_values(tmp_path, step, line):
    root, _ = committed_workspace(tmp_path)
    path = root / f'processes/video/{step}/CONTEXT.md'
    path.write_text(re.sub(r'^check: .*$', line, path.read_text(encoding='utf-8'), count=1, flags=re.M), encoding='utf-8')
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'Synthetic dashes inside a frontmatter value')
    revision = git(root, 'rev-parse', 'HEAD:processes/video')
    first = make_attempt(root / 'cases/old', 'start', 1, input_bytes='source', output_bytes='result')
    write_vorgang(root, 'old', revision, [entry_completed('start', 1, first, 'weiter')])
    assert validate(root).valid, validate(root).issues
    result = _successor_of_old(root, revision)
    assert result.valid, result.issues


@pytest.mark.parametrize('extra', ['---\nnote: old\n\nText\n', '---\n- a\n---\nText\n', '---\nnote: [\n---\nText\n'])
def test_bound_process_tree_lookup_skips_unreadable_nested_files_in_historical_commit(tmp_path, extra):
    from impacts_protocol.validator import _ReachableProcesses
    root, _ = committed_workspace(tmp_path)
    note = root / 'processes/video/start/notiz/CONTEXT.md'
    note.parent.mkdir()
    note.write_text(extra, encoding='utf-8')
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'Synthetic nested note')
    old_revision = git(root, 'rev-parse', 'HEAD:processes/video')
    git(root, 'rm', '-rq', 'processes/video/start/notiz')
    git(root, 'commit', '-qm', 'Synthetic note removed')
    reachable = _ReachableProcesses(root)
    try:
        assert reachable.routes(old_revision, 'step:start') == [{'weiter': 'step:pruefen'}]
    finally:
        reachable.close()


def test_sources_is_an_ordinary_attempt_step(tmp_path):
    root, revision = committed_workspace(tmp_path)
    app = root / 'processes/video'
    write_workstep(app, 'sources', routes={'next': 'step:start'})
    hp = read_context(app / 'CONTEXT.md')
    hp['entry_ref'] = 'step:sources'
    replace_context(app / 'CONTEXT.md', hp)
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'Synthetic reserved-name collision')
    revision = git(root, 'rev-parse', 'HEAD:processes/video')
    case = root / 'cases/collision'
    attempt = make_attempt(case, 'sources', 1, input_bytes='source')
    write_vorgang(root, 'collision', revision, [entry_active('sources', 1, attempt)])
    assert validate(root).valid, validate(root).issues
    draft = attempt / 'output/draft.md'
    draft.write_text('Synthetic open output of ordinary sources step')
    git(root, 'add', 'cases/collision/sources/001/output')
    git(root, 'commit', '-qm', 'Synthetic committed sources draft')
    meta = read_context(case / 'CONTEXT.md')
    meta['attempts'][0]['read'] = [{
        **file_references(root, [draft.relative_to(root).as_posix()])[0],
        'input': 'input/auftrag.md', 'revision': 'git-commit:' + git(root, 'rev-parse', 'HEAD')}]
    replace_context(case / 'CONTEXT.md', meta)
    assert 'binding.reference_missing' in issue_codes(root)


def test_commit_anchor_cannot_disguise_an_open_attempt_output_as_a_source(tmp_path):
    root, case, a, b = pair(tmp_path)
    git(root, 'add', 'cases/test/start/001/output')
    git(root, 'commit', '-qm', 'Synthetic committed draft')
    a['status'] = 'active'
    a.pop('written')
    a.pop('selected_route')
    b['read'][0]['revision'] = 'git-commit:' + git(root, 'rev-parse', 'HEAD')
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    assert 'binding.reference_missing' in issue_codes(root)


def test_reference_to_fifo_is_rejected_without_opening_it(tmp_path):
    if not hasattr(os, 'mkfifo'):
        pytest.skip('FIFO creation requires POSIX')
    root, case, _, _ = pair(tmp_path)
    path = case / 'start/001/output/ergebnis.md'
    path.unlink()
    os.mkfifo(path)
    assert 'binding.reference_missing' in issue_codes(root)


def test_declared_inputs_require_a_nonempty_recorded_reference_list(tmp_path):
    root, case, a, b = pair(tmp_path)
    a['read'] = []
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
    report = validate(root)
    assert [(i.code, 'minItems: 1' in i.message) for i in report.issues] == [('schema.invalid', True)]


@pytest.mark.parametrize('child', ['_cache', '_other', '_sources-backup'])
def test_other_underscore_prefixed_vorgang_children_are_rejected(tmp_path, child):
    root, case, _, _ = pair(tmp_path)
    (case / child).mkdir()
    assert any(i.code == 'execution.attempt' and 'underscore-prefixed' in i.message for i in validate(root).issues)


def test_predecessor_last_step_must_exist_in_successor_definition(tmp_path):
    import shutil
    root, _ = committed_workspace(tmp_path)
    write_workstep(root / 'processes/video', 'extra', routes={'weiter': 'step:pruefen'})
    start_ctx = root / 'processes/video/start/CONTEXT.md'
    replace_context(start_ctx, {**read_context(start_ctx), 'routes': {'weiter': 'step:extra'}})
    git(root, 'add', 'processes')
    git(root, 'commit', '-qm', 'v1 with extra step')
    rev_v1 = git(root, 'rev-parse', 'HEAD:processes/video')

    old_case = root / 'cases/old'
    a1 = make_attempt(old_case, 'start', 1, input_bytes='in1', output_bytes='out1')
    a2 = make_attempt(old_case, 'extra', 1, input_bytes='in2')
    write_vorgang(root, 'old', rev_v1, [entry_completed('start', 1, a1, 'weiter'), entry_active('extra', 1, a2)])

    shutil.rmtree(root / 'processes/video/extra')
    replace_context(start_ctx, {**read_context(start_ctx), 'routes': {'weiter': 'step:pruefen'}})
    git(root, 'add', '-A', 'processes')
    git(root, 'commit', '-qm', 'v2 without extra step')
    rev_v2 = git(root, 'rev-parse', 'HEAD:processes/video')

    new_case = root / 'cases/new'
    b1 = make_attempt(new_case, 'start', 1, input_bytes='in3')
    write_vorgang(root, 'new', rev_v2, [entry_active('start', 1, b1)])
    replace_context(new_case / 'CONTEXT.md', {**read_context(new_case / 'CONTEXT.md'), 'predecessor': 'cases/old/CONTEXT.md'})
    rep = validate(root)
    assert not rep.valid and rep.superseded == ()
    assert any('Predecessor position is outside' in i.message for i in rep.issues)


def test_capture_home_is_flat(tmp_path):
    root, case, _, _ = pair(tmp_path)
    (case / '_sources/start/001').mkdir(parents=True)
    assert any(i.code == 'execution.attempt' and '_sources must be flat' in i.message for i in validate(root).issues)


def _finished(root, revision, name, extra_reads=()):
    case = root / f'cases/{name}'
    first = make_attempt(case, 'start', 1, input_bytes=f'{name} source', output_bytes=f'{name} result')
    a = entry_completed('start', 1, first, 'weiter')
    a['read'] += list(extra_reads)
    second = make_attempt(case, 'pruefen', 1, input_bytes=f'{name} review', output_bytes=f'{name} ok')
    write_vorgang(root, name, revision, [a, entry_completed('pruefen', 1, second, 'approved', approval=HUMAN)])
    return case


@pytest.mark.parametrize('removed,valid', [(('producer',), False), (('producer', 'reader'), True), (('lone',), True)])
def test_finished_vorgang_leaves_only_with_every_reader_of_its_output(tmp_path, removed, valid):
    import shutil
    root, revision = committed_workspace(tmp_path)
    _finished(root, revision, 'producer')
    _finished(root, revision, 'lone')
    reads = [dict(ref, input='input/auftrag.md') for ref in file_references(root, ['cases/producer/pruefen/001/output/ergebnis.md'])]
    _finished(root, revision, 'reader', reads)
    assert validate(root).valid
    for name in removed:
        shutil.rmtree(root / 'cases' / name)
    assert validate(root).valid is valid
    if not valid:
        assert issue_codes(root) == {'binding.reference_missing'}


def _bind_committed(case, a, b, path, revision, digest=None):
    a['read'] = [{'input': 'input/auftrag.md', 'path': path, 'revision': revision,
                  'sha256': digest or 'sha256:' + hashlib.sha256(b'synthetic\n').hexdigest()}]
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))


def _commit_source(root, files, links=()):
    for name, data in files.items():
        (root / 'foundations' / name).parent.mkdir(parents=True, exist_ok=True)
        (root / 'foundations' / name).write_bytes(data)
    for name, target in links:
        os.symlink(target, root / 'foundations' / name)
    git(root, 'add', '-f', 'foundations')
    git(root, 'commit', '-qm', 'Synthetic source')
    revision = 'git-commit:' + git(root, 'rev-parse', 'HEAD')
    git(root, 'rm', '-rqf', 'foundations')
    git(root, 'commit', '-qm', 'Remove synthetic source')
    return revision


def _reference_message(root):
    found = [i.message for i in validate(root).issues if i.code == 'binding.reference_missing']
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize('path', ['foundations/link.md', 'foundations/dirlink/real.md', 'foundations/folder',
                                  'foundations/absent.md', 'foundations/real.md/below'])
def test_committed_reference_never_reads_through_a_symlink_folder_or_absent_path(tmp_path, path):
    root, case, a, b = pair(tmp_path)
    revision = _commit_source(root, {'real.md': b'synthetic\n', 'folder/inner.md': b'synthetic\n'},
                              links=[('link.md', 'real.md'), ('dirlink', 'folder')])
    _bind_committed(case, a, b, path, revision)
    assert 'Reference blob is missing or unsafe' in _reference_message(root)


def test_committed_reference_never_reads_a_gitlink(tmp_path):
    root, case, a, b = pair(tmp_path)
    git(root, 'update-index', '--add', '--cacheinfo', f"160000,{git(root, 'rev-parse', 'HEAD')},foundations/sub")
    git(root, 'commit', '-qm', 'Synthetic gitlink')
    revision = 'git-commit:' + git(root, 'rev-parse', 'HEAD')
    git(root, 'rm', '-q', '--cached', 'foundations/sub')
    git(root, 'commit', '-qm', 'Remove gitlink')
    _bind_committed(case, a, b, 'foundations/sub', revision)
    assert 'Reference blob is missing or unsafe' in _reference_message(root)


@pytest.mark.parametrize('kind', ['tree', 'tag', 'absent', 'long'])
def test_committed_reference_revision_names_an_existing_commit(tmp_path, kind):
    root, case, a, b = pair(tmp_path)
    _commit_source(root, {'real.md': b'synthetic\n'})
    git(root, 'tag', '-a', '-m', 'synthetic', 't1')
    oid = {'tree': git(root, 'rev-parse', 'HEAD^{tree}'), 'tag': git(root, 'rev-parse', 't1'),
           'absent': '0' * 40, 'long': '1' * 64}[kind]
    _bind_committed(case, a, b, 'foundations/real.md', 'git-commit:' + oid)
    assert 'Reference commit is missing' in _reference_message(root)


def test_committed_reference_rejects_an_unreachable_commit(tmp_path):
    root, case, a, b = pair(tmp_path)
    dangling = git(root, 'commit-tree', git(root, 'rev-parse', 'HEAD^{tree}'), '-m', 'dangling')
    _bind_committed(case, a, b, 'foundations/real.md', 'git-commit:' + dangling)
    assert 'Reference commit is unreachable' in _reference_message(root)


@pytest.mark.parametrize('executable', [False, True])
def test_committed_reference_digest_is_checked(tmp_path, executable):
    root, case, a, b = pair(tmp_path)
    (root / 'foundations').mkdir()
    (root / 'foundations/real.md').write_bytes(b'synthetic\n')
    (root / 'foundations/real.md').chmod(0o755 if executable else 0o644)
    revision = _commit_source(root, {})
    _bind_committed(case, a, b, 'foundations/real.md', revision)
    assert validate(root).valid
    _bind_committed(case, a, b, 'foundations/real.md', revision, 'sha256:' + '0' * 64)
    assert [i.code for i in validate(root).issues] == ['binding.reference_digest']


def test_git_processes_do_not_grow_with_committed_references(tmp_path, monkeypatch):
    root, case, a, b = pair(tmp_path)
    files = {f'r{index}.md': f'synthetic {index}\n'.encode() for index in range(8)}
    revision = _commit_source(root, files)
    started = []
    original = subprocess.Popen.__init__

    def counting(self, *args, **kwargs):
        started.append(1)
        original(self, *args, **kwargs)

    counts = []
    for size in (4, 8):
        a['read'] = [{'input': 'input/auftrag.md', 'path': f'foundations/r{index}.md', 'revision': revision,
                      'sha256': 'sha256:' + hashlib.sha256(files[f'r{index}.md']).hexdigest()} for index in range(size)]
        replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[a, b]))
        started.clear()
        monkeypatch.setattr(subprocess.Popen, '__init__', counting)
        assert validate(root).valid
        monkeypatch.undo()
        counts.append(len(started))
    assert counts[0] == counts[1]


def test_git_processes_do_not_grow_with_successors_of_one_tree(tmp_path, monkeypatch):
    """Each bound tree is read once per validation, however many successors read it."""
    root, revision = committed_workspace(tmp_path)
    started = []
    original = subprocess.Popen.__init__

    def counting(self, *args, **kwargs):
        started.append(1)
        original(self, *args, **kwargs)

    counts = []
    for index in range(3):
        first = make_attempt(root / f'cases/old{index}', 'start', 1, input_bytes='source', output_bytes='result')
        write_vorgang(root, f'old{index}', revision, [entry_completed('start', 1, first, 'weiter')])
        target = root / f'cases/new{index}'
        attempt = make_attempt(target, 'pruefen', 1, input_bytes='source')
        write_vorgang(root, f'new{index}', revision, [entry_active('pruefen', 1, attempt)])
        replace_context(target / 'CONTEXT.md', dict(read_context(target / 'CONTEXT.md'), predecessor=f'cases/old{index}/CONTEXT.md'))
        if index == 0:
            continue
        started.clear()
        monkeypatch.setattr(subprocess.Popen, '__init__', counting)
        report = validate(root)
        monkeypatch.undo()
        assert report.valid, report.issues
        counts.append(len(started))
    assert counts[0] == counts[1]


def test_validation_closes_its_git_pipes(tmp_path):
    import gc
    import warnings
    root, _, _, _ = pair(tmp_path)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ResourceWarning)
        assert validate(root).valid
        gc.collect()
    assert not [warning for warning in caught if issubclass(warning.category, ResourceWarning)]
