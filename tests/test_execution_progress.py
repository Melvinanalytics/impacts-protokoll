"""W3/W4: one execution table, readable decisions, record stages and slot coverage."""
import pytest

from impacts_protocol import validate
from impacts_protocol.model import derive_progress
from impacts_protocol.view import selection, write
from tests.support import (
    HUMAN, committed_workspace, entry_completed, make_attempt, read_context,
    replace_context, write_context, write_vorgang,
)
from tests.test_view import render_page, text_content

STEPS = {
    'step:a': {'routes': {'next': 'step:b', 'stop': 'end:no'}},
    'step:b': {'routes': {'yes': 'end:yes', 'back': 'step:a'}},
}


def _single_case(path):
    return selection.single_case(path)


@pytest.mark.parametrize('last,status,current,end,achieved', [
    ({'status': 'active'}, 'active', 'step:a', None, None),
    ({'status': 'waiting'}, 'waiting', 'step:a', None, None),
    ({'status': 'completed', 'selected_route': 'next'}, 'between', 'step:b', None, None),
    ({'status': 'completed', 'selected_route': 'stop'}, 'ended', None, 'end:no', False),
    ({'status': 'aborted'}, 'aborted', None, None, False),
    ({'status': 'ended'}, 'open', None, None, 'open'),
    ({'status': 'completed', 'selected_route': 'missing'}, 'open', None, None, 'open'),
])
def test_core_progress_table(last, status, current, end, achieved):
    progress = derive_progress([dict(last, step_ref='step:a', number=1)], STEPS,
                               {'achieved': ['end:yes']})
    assert (progress['status'], progress['step'], progress['end'], progress['achieves_result']) == (
        status, current, end, achieved
    )


def test_achievement_and_superseded_are_distinct():
    entry = {'step_ref': 'step:b', 'number': 1,
             'status': 'completed', 'selected_route': 'yes'}
    assert derive_progress([entry], STEPS, {})['achieves_result'] == 'open'
    assert derive_progress([entry], STEPS, {'achieved': ['end:yes']})['achieves_result'] is True
    current = dict(entry, status='active')
    found = derive_progress([current], STEPS, {}, superseded=True)
    assert found['status'] == 'superseded' and found['step'] is None
    assert derive_progress([], STEPS, {})['status'] == 'open'


def test_retired_german_attempt_keys_resolve_to_open_in_derive_progress():
    legacy_steps = {'arbeitsschritt:a': {'routen': {'done': 'end:yes'}}}
    legacy_entry = {'arbeitsschritt_ref': 'arbeitsschritt:a', 'nummer': 1,
                    'status': 'abgeschlossen', 'gewaehlte_route': 'done'}
    progress = derive_progress([legacy_entry], legacy_steps, {'erreicht': ['end:yes']})
    assert (progress['status'], progress['end'], progress['achieves_result']) == ('open', None, 'open')


def prepared(tmp_path):
    root, revision = committed_workspace(tmp_path)
    attempt = make_attempt(root / 'cases/test', 'start', 1, input_bytes='source', output_bytes='result')
    entry = entry_completed('start', 1, attempt, 'weiter')
    case = write_vorgang(root, 'test', revision, [entry])
    return root, case, entry


def test_between_steps_is_valid_and_view_uses_core(tmp_path):
    root, case, _ = prepared(tmp_path)
    assert validate(root).valid
    model = _single_case(case / 'CONTEXT.md')
    assert model['view']['status'] == 'between'
    assert model['stand']['kind'] == 'next'
    assert model['stand']['number'] is None


@pytest.mark.parametrize('fault', [None, 'route', 'wait', 'approval', 'output'])
def test_owner_can_end_at_an_ordinary_step_but_must_record_decision(tmp_path, fault):
    root, case, entry = prepared(tmp_path)
    entry.update(status='aborted', approval=HUMAN)
    entry.pop('selected_route')
    if fault == 'route': entry['selected_route'] = 'weiter'
    if fault == 'wait': entry['resume'] = {'trigger': 'event', 'continuation_ref': 'source'}
    if fault == 'approval': entry.pop('approval')
    if fault == 'output': entry.pop('written')
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[entry]))
    assert validate(root).valid is (fault is None)
    if fault is None:
        model = _single_case(case / 'CONTEXT.md')
        assert model['view']['status'] == 'aborted'
        assert model['stand']['kind'] == 'stopped' and model['stand']['achieves_result'] is False
        for language, label in [('en', 'Stopped by owner'), ('de', 'Durch Eigentümer abgebrochen')]:
            model['language'] = language
            assert label in text_content(render_page(tmp_path, write.page_html(model))['head'])


def test_retired_stufen_is_rejected(tmp_path):
    root, _, _ = prepared(tmp_path)
    hp = root / 'processes/video/CONTEXT.md'
    replace_context(hp, dict(read_context(hp), stufen={'stand:short-listed': 10}))
    assert any(i.code == 'schema.invalid' and 'stufen' in i.message for i in validate(root).issues)


@pytest.mark.parametrize('fault', ['uncovered', 'unknown'])
def test_completed_input_slot_coverage_rejects_gaps(tmp_path, fault):
    root, case, entry = prepared(tmp_path)
    entry['read'][0]['input'] = 'input/unknown.md' if fault == 'unknown' else 'input/auftrag.md'
    if fault == 'uncovered':
        entry['read'][0].pop('input')
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=[entry]))
    assert 'binding.reference_missing' in {i.code for i in validate(root).issues}


@pytest.mark.parametrize('body,expected', [('Stage: submitted\n', 'submitted'),
    ('Stage: submitted\nStage: awarded\n', 'open'), ('Outcome: awarded\n', 'open')])
def test_view_reads_subject_stage_without_inference(tmp_path, body, expected):
    root, case, _ = prepared(tmp_path)
    record = root / 'records/lot/CONTEXT.md'
    record.parent.mkdir()
    record.write_text('Identity: lot-A\n' + body)
    with (root / 'records/CONTEXT.md').open('a') as router:
        router.write('- [lot](lot/)\n')
    meta = read_context(case / 'CONTEXT.md')
    write_context(case / 'CONTEXT.md', meta, '## Subject\n\n[Lot](../../records/lot/CONTEXT.md)\n')
    assert validate(root).valid
    model = _single_case(case / 'CONTEXT.md')
    assert model['stand']['stage'] == expected
    assert model['view']['status'] == 'between'


def test_table_row_is_a_subject_record(tmp_path):
    root, case, _ = prepared(tmp_path)
    (root / 'lots').mkdir()
    with (root / 'CONTEXT.md').open('a') as router:
        router.write('\nForm: lots/ Record Library per lot\n[Lots](lots/)\n')
    (root / 'lots/table.md').write_text('| Identity | Stage | Decisions |\n|---|---|---|\n| <a id="A"></a>lot-A | short-listed | selection-11 |\n')
    write_context(case / 'CONTEXT.md', read_context(case / 'CONTEXT.md'), '## Subject\n\n[Lot](../../lots/table.md#A)\n')
    assert validate(root).valid
    assert _single_case(case / 'CONTEXT.md')['stand']['stage'] == 'short-listed'


@pytest.mark.parametrize('successor_kind', ['judged', 'not-judged', 'invalid'])
def test_only_a_judged_successor_supersedes(tmp_path, successor_kind):
    from tests.support import entry_active
    root, case, _ = prepared(tmp_path)
    revision = read_context(case / 'CONTEXT.md')['process_revision'].removeprefix('git-tree:')
    attempt = make_attempt(root / 'cases/restart', 'pruefen', 1, input_bytes='source')
    successor = write_vorgang(root, 'restart', revision, [entry_active('pruefen', 1, attempt)])
    meta = read_context(successor / 'CONTEXT.md')
    meta['predecessor'] = 'cases/test/CONTEXT.md'
    if successor_kind == 'not-judged': meta['protocol'] = 'v0.3.31'
    if successor_kind == 'invalid': meta['attempts'][0]['read'] = []
    replace_context(successor / 'CONTEXT.md', meta)
    model = _single_case(case / 'CONTEXT.md')
    assert model['stand']['kind'] == ('superseded' if successor_kind == 'judged' else 'next')


def test_one_subject_crosses_offer_and_study_without_an_award_gate(tmp_path):
    from impacts_protocol import file_references, init_workspace
    from tests.support import git
    root = init_workspace(tmp_path / 'chain')
    record = root / 'records/lots/A/CONTEXT.md'
    record.parent.mkdir(parents=True)
    record.write_text('Identity: lot-A\nStage: awarded\nCases: offer-A, study-A\nCommitments: study order citing award.md\nDecisions: [selection-11](../../decisions/selection-11.md)\nOutcome: award.md, received 2026-11-11, synthetic\n')
    (root / 'records/lots/CONTEXT.md').write_text('## What to load\n\n## Overview\n\nIdentity rule: issuer and lot ID. Stage words: short-listed, offered, awarded, studied.\n\n[A](A/) · [B](B/) · [C](C/)\n')
    decision = root / 'records/decisions/selection-11.md'
    decision.parent.mkdir(parents=True)
    decision.write_text('Synthetic selection-11. Customer, 2026-11-10: yes for lots A and B, no for C. Cites round-11 line A.\n')
    for identity in ('B', 'C'):
        other = root / f'records/lots/{identity}/CONTEXT.md'
        other.parent.mkdir(parents=True)
        other.write_text(f'Identity: lot-{identity}\nStage: short-listed\nDecisions: [selection-11](../../decisions/selection-11.md)\n')
    assert not (root / 'records/lots/D').exists()
    round_record = root / 'records/rounds/round-11.md'
    round_record.parent.mkdir(parents=True)
    preferences = root / 'foundations/preferences.md'
    preferences.parent.mkdir()
    preferences.write_text('Synthetic selection rule.\n')
    import hashlib
    round_record.write_text('Synthetic code run, 2026-11-10. Candidates A, B, C and rejected D. Sent lines: A, B, C.\n'
                            'Input: foundations/preferences.md; sha256:' + hashlib.sha256(preferences.read_bytes()).hexdigest() + '\n')
    with (root / 'CONTEXT.md').open('a') as router:
        router.write('\nForm: records/ Record Library per record kind\nForm: foundations/ Knowledge Bundle per topic\n[Records](records/CONTEXT.md) · [Foundations](foundations/CONTEXT.md)\n')
    (root / 'foundations/CONTEXT.md').write_text('## What to load\n\n## Overview\n\n[Preferences](preferences.md)\n')
    (root / 'records/CONTEXT.md').write_text('## What to load\n\n## Overview\n\nForm: lots/ Record Library per lot\nForm: decisions/ Record Library per decision\nForm: rounds/ Record Library per round\n[Lots](lots/) · [Decisions](decisions/) · [Rounds](rounds/)\n')
    award = root / 'records/lots/A/award.md'
    award.write_text('Synthetic received award from outside buyer for lot A, 2026-11-11.\n')
    for name, slots in [('offer', ['records/rounds/round-11.md', 'records/decisions/selection-11.md']),
                        ('study', ['material/offer.md', 'records/lots/A/award.md'])]:
        hp = root / 'processes' / name
        write_context(hp / 'CONTEXT.md', {'type': 'process', 'id': f'process:{name}',
            'result': {'summary': name, 'metric': 'lead time', 'acceptance': ['checked delivery'], 'achieved': ['end:delivered']},
            'entry_ref': 'step:deliver'}, '# Synthetic ' + name)
        write_context(hp / 'deliver/CONTEXT.md', {'type': 'step', 'id': 'step:deliver',
            'inputs': slots, 'outputs': ['output/result.md'], 'check': 'delivery checked', 'routes': {'done': 'end:delivered'}},
            'Trigger: customer yes citing round line A.' if name == 'offer' else 'Trigger: received award; bind delivered offer and award source.')
    git(root, 'init', '-b', 'main')
    git(root, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'add', '.')
    git(root, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'Synthetic chain')
    commit = 'git-commit:' + git(root, 'rev-parse', 'HEAD')
    def source(path): return dict(file_references(root, [path])[0], revision=commit)
    outputs = {}
    for name, inputs in [('offer', [source('records/rounds/round-11.md'), source('records/decisions/selection-11.md')]),
                         ('study', None)]:
        if inputs is None:
            inputs = [dict(outputs['offer'], input='material/offer.md'), source('records/lots/A/award.md')]
        result = root / f'cases/{name}-a/deliver/001/output/result.md'
        result.parent.mkdir(parents=True)
        result.write_text('Synthetic checked ' + name + ' delivery.\n')
        outputs[name] = file_references(root, [result.relative_to(root).as_posix()])[0]
        revision = git(root, 'rev-parse', f'HEAD:processes/{name}')
        case = write_vorgang(root, name + '-a', revision, [{'step_ref': 'step:deliver', 'number': 1,
            'status': 'completed', 'status_since': '2026-11-11T10:00:00Z',
            'read': inputs, 'written': [outputs[name]], 'selected_route': 'done'}])
        write_context(case / 'CONTEXT.md', read_context(case / 'CONTEXT.md'), '## Subject\n\n[Lot A](../../records/lots/A/CONTEXT.md)\n')
    assert validate(root).valid, validate(root).issues
    for name in ('offer', 'study'):
        model = _single_case(root / f'cases/{name}-a/CONTEXT.md')
        assert model['stand']['stage'] == 'awarded'
        assert model['stand']['achieves_result'] is True


@pytest.mark.parametrize('gate', [False, True])
def test_owner_end_does_not_require_unfinished_job_outputs(tmp_path, gate):
    from impacts_protocol import file_references
    from tests.support import entry_active
    root, case, previous = prepared(tmp_path)
    if gate:
        attempt = make_attempt(case, 'pruefen', 1, input_bytes='review packet')
        entry = entry_active('pruefen', 1, attempt)
        entries = [previous, entry]
    else:
        attempt = case / 'start/001'
        (attempt / 'output/ergebnis.md').unlink()
        entry = previous
        entry.pop('selected_route')
        entries = [entry]
    decision = attempt / 'output/owner-decision.md'
    decision.write_text('Synthetic owner decision: discontinue the current obligation before completing this job.\n')
    entry.update(status='aborted', approval=HUMAN,
                 written=file_references(root, [decision.relative_to(root).as_posix()]))
    replace_context(case / 'CONTEXT.md', dict(read_context(case / 'CONTEXT.md'), attempts=entries))
    assert validate(root).valid, validate(root).issues


@pytest.mark.parametrize('fork', ['v3', 'a-fork'])
@pytest.mark.parametrize('foreign_pin,expected_code', [('v0.13.1', 'binding.protocol_mismatch'), ('v1.0.0', 'binding.revision')])
def test_not_judged_successor_still_blocks_a_second_successor(tmp_path, fork, foreign_pin, expected_code):
    from tests.support import entry_active
    root, revision = committed_workspace(tmp_path)
    attempt = make_attempt(root / 'cases/v1', 'start', 1, input_bytes='source', output_bytes='result')
    first = write_vorgang(root, 'v1', revision, [entry_completed('start', 1, attempt, 'weiter')])
    tree = read_context(first / 'CONTEXT.md')['process_revision'].removeprefix('git-tree:')
    for name, pin in (('v2', foreign_pin), (fork, None)):
        att = make_attempt(root / f'cases/{name}', 'pruefen', 1, input_bytes='source',
                           output_bytes='closed' if pin else None)
        entry = entry_active('pruefen', 1, att)
        if pin:
            entry.update(status='aborted', approval=HUMAN)
        case = write_vorgang(root, name, tree, [entry])
        meta = dict(read_context(case / 'CONTEXT.md'), predecessor='cases/v1/CONTEXT.md')
        replace_context(case / 'CONTEXT.md', dict(meta, protocol=pin) if pin else meta)
    report = validate(root)
    assert set((i.code, i.path) for i in report.issues) == {
        (expected_code, 'cases/v2/CONTEXT.md'),
        ('execution.attempt', f'cases/{fork}/CONTEXT.md'),
    }
    assert report.superseded == ()
