"""Windows/NTFS machinery, synthetic text and explicitly owned temporary roots."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread

import pytest

from selene.tendril_file_workbench import ArtifactUndoRequest, OwnedFileWorkbench, OWNED_FILES_SCOPE
from selene.tendril_registry import PrototypeHost, TendrilPrototype, TendrilPrototypeError, TextArtifactRequest
from selene.tendril_windows_files import FileBoundaryError, NativeHandle, OwnedWorkspace


pytestmark = pytest.mark.skipif(os.name != 'nt', reason='native Windows NTFS machinery')


@pytest.fixture
def files(tmp_path):
    with TemporaryDirectory(prefix='selene-owned-tests-', dir=tmp_path) as raw:
        parent = Path(raw)
        assert parent.resolve().is_relative_to(tmp_path.resolve())
        workspace = OwnedWorkspace.create(parent)
        conn = sqlite3.connect(parent / 'fixture.sqlite3')
        host = PrototypeHost()
        context = host.open_session(actor='synthetic_teacher', channel='fixture_desktop', authentication_ref='fixture-auth')
        engine = OwnedFileWorkbench(conn, workspace=workspace, host=host)
        request = TextArtifactRequest('request', 'create-key', 'note.md', 'Synthetic content 🌙\nSecond line.')
        try:
            yield parent, workspace, conn, host, context, engine, request
        finally:
            conn.close()
            workspace.close()
    assert not parent.exists()


def create(files):
    _, workspace, _, _, context, engine, request = files
    grant = engine.approve(request, context=context, review_ref='fixture-create-review')
    result = engine.dispatch(request, grant_id=grant, context=context)
    return grant, result


def undo_candidate(files, grant):
    return files[5].prepare_undo(files[6], grant_id=grant, context=files[4],
                                 request_id='undo-request', idempotency_key='undo-key')


def undo(files, grant):
    request = undo_candidate(files, grant)
    undo_grant = files[5].approve(request, context=files[4], review_ref='fixture-undo-review')
    return request, undo_grant, files[5].dispatch(request, grant_id=undo_grant, context=files[4])


def junction(link: Path, target: Path):
    # Creation only; teardown stays within the checked owned test parent.
    result = subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(link), str(target)],
                            capture_output=True, text=True)
    assert result.returncode == 0, 'Owned fixture junction creation failed'


def mutate_while_workspace_paused(files, operation):
    """Model host pause/reopen around user directory-entry changes.

    The active root denies directory write handles; edits between sessions must
    still be detected. Transfer the independently checked reopened handle to
    this fixture's owner so its normal finalizer closes it exactly once.
    """
    workspace = files[1]
    workspace.close()
    try:
        operation()
    finally:
        reopened = OwnedWorkspace.reopen(workspace.binding)
        workspace._handle = reopened._handle


def test_real_creation_independent_readback_exact_undo_and_historical_replay(files):
    grant, result = create(files)
    parent, workspace, conn, host, context, engine, request = files
    path = workspace.path_for_host / request.target
    assert path.read_bytes() == request.content.encode('utf-8')
    assert result['effect_scope'] == OWNED_FILES_SCOPE
    assert result['isolated_file_creation_verified'] is True
    assert result['verified_in_prototype_scope'] is False
    assert result['external_action_completed'] is False
    assert result['undo_eligible_baseline_recorded'] is True
    undo_request, undo_grant, removed = undo(files, grant)
    assert removed['isolated_file_undo_verified'] is True
    assert not path.exists()
    assert engine.dispatch(undo_request, grant_id=undo_grant, context=context)['replayed'] is True
    assert engine.dispatch(request, grant_id=grant, context=context)['operation_id'] == result['operation_id']
    assert not path.exists()  # neither creation replay nor undo replay repeats an effect
    assert request.content not in '\n'.join(conn.iterdump())
    workspace.remove_if_empty()
    assert not workspace.path_for_host.exists()


@pytest.mark.parametrize('content', ['', 'x' * 65_536, '🌙' * 16_384], ids=['empty', 'ascii-limit', 'utf8-limit'])
def test_actual_byte_limits_and_empty_artifacts_round_trip(files, content):
    files = (*files[:6], replace(files[6], content=content))
    grant, created = create(files)
    assert created['isolated_file_creation_verified'] is True
    assert (files[1].path_for_host / files[6].target).read_bytes() == content.encode('utf-8')
    assert undo(files, grant)[2]['isolated_file_undo_verified'] is True


@pytest.mark.parametrize('existing_kind', ['file', 'case_alias', 'directory', 'hardlink', 'junction'])
def test_existing_target_is_never_overwritten_or_adopted(files, existing_kind):
    parent, workspace, conn, host, context, engine, request = files
    outside = parent / 'outside.txt'
    outside.write_text('Synthetic unrelated file', encoding='utf-8')
    path = workspace.path_for_host / request.target
    if existing_kind == 'file':
        path.write_text('Preserve original', encoding='utf-8')
    elif existing_kind == 'case_alias':
        path.with_name('NOTE.MD').write_text('Preserve original', encoding='utf-8')
    elif existing_kind == 'directory':
        path.mkdir()
    elif existing_kind == 'hardlink':
        mutate_while_workspace_paused(files, lambda: os.link(outside, path))
    else:
        junction(path, parent)
    grant, result = create(files)
    assert result['isolated_file_creation_verified'] is False
    assert result['file_failure_code'] == ('target_type_mismatch' if existing_kind in {'directory', 'junction'} else 'target_exists')
    assert result['state'] == 'isolated_file_action_blocked'
    assert conn.execute('SELECT count(*) FROM tendril_file_creations').fetchone()[0] == 0
    assert outside.read_text(encoding='utf-8') == 'Synthetic unrelated file'
    if existing_kind in {'file', 'case_alias'}:
        assert path.read_text(encoding='utf-8') == 'Preserve original'
    assert engine.dispatch(request, grant_id=grant, context=context)['replayed'] is True


@pytest.mark.parametrize('change', ['edit', 'edit_restore', 'replace_same_bytes', 'replace_different_bytes',
                                    'hardlink', 'directory', 'junction', 'busy', 'missing'])
def test_undo_preserves_changed_replaced_linked_busy_or_missing_targets(files, change):
    grant, _ = create(files)
    parent, workspace, conn, host, context, engine, request = files
    candidate = undo_candidate(files, grant)
    undo_grant = engine.approve(candidate, context=context, review_ref='undo-review')
    path, replacement = workspace.path_for_host / request.target, parent / 'replacement.txt'
    busy = None
    if change == 'edit':
        path.write_text('Later user edit', encoding='utf-8')
    elif change == 'edit_restore':
        old = path.stat()
        path.write_text('Intervening user edit', encoding='utf-8')
        path.write_text(request.content, encoding='utf-8')
        os.utime(path, ns=(old.st_atime_ns, old.st_mtime_ns))
    elif change.startswith('replace'):
        replacement.write_text(request.content if change == 'replace_same_bytes' else 'Replacement content', encoding='utf-8')
        mutate_while_workspace_paused(files, lambda: os.replace(replacement, path))
    elif change == 'hardlink':
        os.link(path, parent / 'external-link.txt')
    elif change in {'directory', 'junction'}:
        path.unlink()
        if change == 'directory':
            path.mkdir()
        else:
            junction(path, parent)
    elif change == 'busy':
        busy = path.open('r+', encoding='utf-8')
    else:
        path.unlink()
    try:
        result = engine.dispatch(candidate, grant_id=undo_grant, context=context)
    finally:
        if busy:
            busy.close()
    assert result['isolated_file_undo_verified'] is False
    assert result['file_failure_code']
    assert path.exists() == (change != 'missing')
    if change == 'edit':
        assert path.read_text(encoding='utf-8') == 'Later user edit'
    if change == 'replace_different_bytes':
        assert path.read_text(encoding='utf-8') == 'Replacement content'
    assert engine.dispatch(candidate, grant_id=undo_grant, context=context)['replayed'] is True


def test_creation_grant_and_changed_undo_request_cannot_authorize_delete(files):
    grant, _ = create(files)
    candidate = undo_candidate(files, grant)
    engine, context = files[5], files[4]
    with pytest.raises(TendrilPrototypeError, match='grant_scope_mismatch'):
        engine.dispatch(candidate, grant_id=grant, context=context)
    with pytest.raises(FileBoundaryError, match='undo_creation_binding_mismatch'):
        engine.approve(replace(candidate, target='different.md'), context=context, review_ref='review')
    assert (files[1].path_for_host / files[6].target).exists()


@pytest.mark.parametrize('mode', ['revoked', 'expired', 'other_actor', 'other_channel'])
def test_exact_undo_grants_hold_before_native_deletion(files, mode):
    grant, _ = create(files)
    engine, context, host = files[5], files[4], files[3]
    candidate = undo_candidate(files, grant)
    now = [1000.0]
    engine.clock = lambda: now[0]
    undo_grant = engine.approve(candidate, context=context, review_ref='undo-review')
    if mode == 'revoked':
        engine.revoke(undo_grant, context=context)
    elif mode == 'expired':
        now[0] += 300
    else:
        context = host.open_session(actor='other' if mode == 'other_actor' else context.actor,
                                    channel='other' if mode == 'other_channel' else context.channel,
                                    authentication_ref='new-auth')
    with pytest.raises(TendrilPrototypeError):
        engine.dispatch(candidate, grant_id=undo_grant, context=context)
    assert (files[1].path_for_host / files[6].target).read_bytes() == files[6].content.encode('utf-8')


def test_short_native_writes_make_progress_until_exact_bytes_are_written(files, monkeypatch):
    api = files[1]._handle.api.kernel
    original = api.WriteFile

    def short(handle, buffer, count, written, overlapped):
        return original(handle, buffer, min(3, count), written, overlapped)

    monkeypatch.setattr(api, 'WriteFile', short)
    grant, result = create(files)
    assert result['isolated_file_creation_verified'] is True
    assert undo(files, grant)[2]['isolated_file_undo_verified'] is True


def test_zero_progress_write_is_uncertain_without_cleanup_or_retry(files, monkeypatch):
    def zero(handle, buffer, count, written, overlapped):
        written._obj.value = 0
        return 1

    monkeypatch.setattr(files[1]._handle.api.kernel, 'WriteFile', zero)
    grant, result = create(files)
    path = files[1].path_for_host / files[6].target
    assert result['isolated_file_creation_verified'] is False
    assert result['file_failure_code'] == 'short_write_without_progress'
    assert path.read_bytes() == b''
    assert files[5].dispatch(files[6], grant_id=grant, context=files[4])['replayed'] is True
    assert path.read_bytes() == b''


def test_native_read_is_bounded_and_directory_is_not_recursively_removed(files):
    workspace = files[1]
    path = workspace.path_for_host / 'large.txt'
    path.write_bytes(b'x' * 65_537)
    with workspace.open_file('large.txt') as file:
        with pytest.raises(FileBoundaryError, match='file_byte_limit'):
            file.read()
    with pytest.raises(FileBoundaryError, match='workspace_not_empty'):
        workspace.remove_if_empty()
    assert path.read_bytes() == b'x' * 65_537


@pytest.mark.parametrize('name', ['../escape.txt', 'dir/name.txt', 'C:escape.txt', '\\escape.txt',
                                 'file.txt:stream', '..', 'CON.txt', 'name.'])
def test_native_boundary_independently_rejects_traversal(files, name):
    with pytest.raises(FileBoundaryError, match='single_leaf_required'):
        files[1].open_file(name, create=True)


def test_root_pin_blocks_rename_and_reopen_rejects_replacement_junction(files):
    parent, workspace = files[:2]
    root, moved, binding = workspace.path_for_host, parent / 'moved-root', workspace.binding
    with pytest.raises(OSError):
        root.rename(moved)
    # Root metadata/reparse mutation also needs a conflicting write handle.
    with pytest.raises(FileBoundaryError, match='target_busy'):
        workspace._handle.api.open('\\??\\' + str(root), directory=True, write=True)
    grant, result = create(files)
    assert result['isolated_file_creation_verified'] is True
    workspace.close()
    root.rename(moved)
    junction(root, moved)
    with pytest.raises(FileBoundaryError, match='unsupported_file_object'):
        OwnedWorkspace.reopen(binding)
    assert (moved / files[6].target).read_bytes() == files[6].content.encode('utf-8')


def test_workspace_database_and_mock_profiles_cannot_be_swapped(files):
    _, workspace, conn, host, _, _, _ = files
    with pytest.raises(TendrilPrototypeError, match='dedicated_prototype_database_required'):
        TendrilPrototype(conn, scope_id=workspace.binding.scope_id, host=host)
    other = OwnedWorkspace.create(Path(workspace.binding.parent))
    try:
        with pytest.raises(TendrilPrototypeError, match='prototype_scope_or_version_mismatch'):
            OwnedFileWorkbench(conn, workspace=other, host=host)
    finally:
        other.remove_if_empty()


def test_reopen_authenticates_fixture_again_and_verifies_without_reacting(files):
    grant, created = create(files)
    parent, workspace, conn, _, _, _, request = files
    binding = workspace.binding
    conn.close()
    workspace.close()
    reopened = OwnedWorkspace.reopen(binding)
    state = sqlite3.connect(parent / 'fixture.sqlite3')
    try:
        host = PrototypeHost()
        context = host.open_session(actor='synthetic_teacher', channel='fixture_desktop', authentication_ref='restart-auth')
        engine = OwnedFileWorkbench(state, workspace=reopened, host=host)
        fresh = engine.approve(request, context=context, review_ref='reconcile-review')
        result = engine.reconcile(request, grant_id=fresh, context=context)
        assert result['isolated_file_creation_verified'] is True and result['acting_method_called'] is False
        assert result['operation_id'] == created['operation_id']
        with pytest.raises(TendrilPrototypeError, match='idempotency_conflict'):
            engine.dispatch(request, grant_id=fresh, context=context)
        candidate = engine.prepare_undo(request, grant_id=fresh, context=context, request_id='undo', idempotency_key='undo')
        approved = engine.approve(candidate, context=context, review_ref='undo-review')
        assert engine.dispatch(candidate, grant_id=approved, context=context)['isolated_file_undo_verified'] is True
        reopened.remove_if_empty()
    finally:
        state.close()
        reopened.close()


def test_later_edits_do_not_rewrite_historical_creation_success(files):
    grant, created = create(files)
    path = files[1].path_for_host / files[6].target
    path.write_text('Later user edits', encoding='utf-8')
    result = files[5].reconcile(files[6], grant_id=grant, context=files[4])
    assert result['state'] == created['state'] == 'isolated_file_creation_verified'
    assert result['reconciliation_state'] == 'effect_unverified'
    assert path.read_text(encoding='utf-8') == 'Later user edits'


@pytest.mark.parametrize('stage', ['partial_write', 'after_write', 'after_baseline', 'orphan_before_identity'])
def test_creation_crash_reconciles_observations_without_repeating_or_acquiring_undo(files, monkeypatch, stage):
    _, workspace, conn, _, context, engine, request = files
    original_write, original_observe, original_create = NativeHandle.write_new, engine._observe_matches, engine._create

    def crash_write(file, raw):
        original_write(file, raw[:4] if stage == 'partial_write' else raw)
        raise KeyboardInterrupt('synthetic termination')

    def after_baseline(req, operation_id, adapter):
        original_observe(req, operation_id, adapter)
        raise KeyboardInterrupt('synthetic termination')

    def orphan(req, operation_id):
        with workspace.open_file(req.target, create=True) as file:
            file.write_new(req.content.encode('utf-8'))
        raise KeyboardInterrupt('synthetic termination')

    if stage in {'partial_write', 'after_write'}:
        monkeypatch.setattr(NativeHandle, 'write_new', crash_write)
    elif stage == 'after_baseline':
        monkeypatch.setattr(engine, '_observe_matches', after_baseline)
    else:
        monkeypatch.setattr(engine, '_create', orphan)
    grant = engine.approve(request, context=context, review_ref='create-review')
    with pytest.raises(KeyboardInterrupt):
        engine.dispatch(request, grant_id=grant, context=context)
    path = workspace.path_for_host / request.target
    before = path.read_bytes()
    assert engine.dispatch(request, grant_id=grant, context=context)['state'] == 'outcome_uncertain'
    result = engine.reconcile(request, grant_id=grant, context=context)
    assert path.read_bytes() == before and result['acting_method_called'] is False
    assert result['isolated_file_creation_verified'] == (stage == 'after_baseline')
    assert result['isolated_file_result_reconciled'] == (stage == 'after_write')
    if stage != 'after_baseline':
        assert result['undo_eligible_baseline_recorded'] is False
        with pytest.raises(FileBoundaryError):
            undo_candidate(files, grant)


def test_undo_holds_handle_against_competing_write_and_replace(files, monkeypatch):
    grant, _ = create(files)
    candidate = undo_candidate(files, grant)
    path = files[1].path_for_host / files[6].target
    replacement = files[0] / 'racing-replacement.txt'
    replacement.write_text('Preserve racing replacement', encoding='utf-8')
    original_read, blocked = NativeHandle.read, []

    def race(file):
        for operation in (lambda: path.write_text('racing edit', encoding='utf-8'), lambda: os.replace(replacement, path)):
            try:
                operation()
            except PermissionError:
                blocked.append(True)
        return original_read(file)

    monkeypatch.setattr(NativeHandle, 'read', race)
    approved = files[5].approve(candidate, context=files[4], review_ref='undo-review')
    result = files[5].dispatch(candidate, grant_id=approved, context=files[4])
    assert result['isolated_file_undo_verified'] is True and blocked == [True, True]
    assert replacement.read_text(encoding='utf-8') == 'Preserve racing replacement'


@pytest.mark.parametrize('stage', ['before_disposition', 'after_disposition', 'after_recorded_disposition'])
def test_undo_crash_never_repeats_delete_and_keeps_causality_uncertainty(files, monkeypatch, stage):
    grant, _ = create(files)
    candidate = undo_candidate(files, grant)
    engine, context = files[5], files[4]
    approved = engine.approve(candidate, context=context, review_ref='undo-review')
    original_mark, original_observe = NativeHandle.mark_deleted, engine._observe_matches

    def interrupted_mark(file):
        if stage == 'after_disposition':
            original_mark(file)
        raise KeyboardInterrupt('synthetic termination')

    def interrupted_observe(*args):
        raise KeyboardInterrupt('synthetic termination')

    if stage == 'after_recorded_disposition':
        monkeypatch.setattr(engine, '_observe_matches', interrupted_observe)
    else:
        monkeypatch.setattr(NativeHandle, 'mark_deleted', interrupted_mark)
    with pytest.raises(KeyboardInterrupt):
        engine.dispatch(candidate, grant_id=approved, context=context)
    path = files[1].path_for_host / files[6].target
    exists = path.exists()
    assert engine.dispatch(candidate, grant_id=approved, context=context)['state'] == 'outcome_uncertain'
    result = engine.reconcile(candidate, grant_id=approved, context=context)
    assert path.exists() == exists and result['acting_method_called'] is False
    assert result['isolated_file_undo_verified'] == (stage == 'after_recorded_disposition')


def test_creation_slot_limit_does_not_remove_existing_files_or_prevent_undo(files, monkeypatch):
    import selene.tendril_file_workbench as module
    monkeypatch.setattr(module, 'MAX_CREATIONS', 1)
    grant, _ = create(files)
    other = replace(files[6], request_id='other', idempotency_key='other', target='other.md')
    approved = files[5].approve(other, context=files[4], review_ref='other-review')
    with pytest.raises(FileBoundaryError, match='workspace_creation_limit'):
        files[5].dispatch(other, grant_id=approved, context=files[4])
    assert not (files[1].path_for_host / other.target).exists()
    assert undo(files, grant)[2]['isolated_file_undo_verified'] is True


@pytest.mark.parametrize('tamper', ['content', 'replacement'])
def test_independent_readback_does_not_trust_the_writer(files, monkeypatch, tamper):
    workspace, engine = files[1], files[5]
    original = engine._observe_matches

    def changed_before_read(request, operation_id, adapter):
        path = workspace.path_for_host / request.target
        if tamper == 'content':
            path.write_text('Changed before observation', encoding='utf-8')
        else:
            other = files[0] / 'other.txt'
            other.write_text(request.content, encoding='utf-8')
            mutate_while_workspace_paused(files, lambda: os.replace(other, path))
        return original(request, operation_id, adapter)

    monkeypatch.setattr(engine, '_observe_matches', changed_before_read)
    grant, result = create(files)
    assert result['isolated_file_creation_verified'] is False
    assert result['undo_eligible_baseline_recorded'] is False
    assert (workspace.path_for_host / files[6].target).exists()
    with pytest.raises(FileBoundaryError):
        undo_candidate(files, grant)


def test_root_reopen_rejects_a_normal_replacement_directory(files):
    parent, workspace = files[:2]
    binding, old = workspace.binding, workspace.path_for_host
    workspace.close()
    old.rename(parent / 'original-root')
    old.mkdir()
    with pytest.raises(FileBoundaryError, match='workspace_identity_changed'):
        OwnedWorkspace.reopen(binding)
    assert not list(old.iterdir())


def test_undo_reconciliation_preserves_a_new_file_at_the_old_name(files, monkeypatch):
    grant, _ = create(files)
    candidate = undo_candidate(files, grant)
    engine, context, workspace = files[5], files[4], files[1]
    approved = engine.approve(candidate, context=context, review_ref='undo-review')
    original = engine._observe_matches

    def crash_after_delete(*args):
        raise KeyboardInterrupt('synthetic process termination')

    monkeypatch.setattr(engine, '_observe_matches', crash_after_delete)
    with pytest.raises(KeyboardInterrupt):
        engine.dispatch(candidate, grant_id=approved, context=context)
    path = workspace.path_for_host / candidate.target
    path.write_text('New user file after deletion', encoding='utf-8')
    result = engine.reconcile(candidate, grant_id=approved, context=context)
    assert result['isolated_file_undo_verified'] is True
    assert path.read_text(encoding='utf-8') == 'New user file after deletion'


def test_creation_capacity_is_reserved_atomically_across_connections(files, monkeypatch):
    import selene.tendril_file_workbench as module
    monkeypatch.setattr(module, 'MAX_CREATIONS', 1)
    parent, workspace, _, host, context, engine, request = files
    admitted, release, results = Event(), Event(), []
    real_write = NativeHandle.write_new

    def pause(file, raw):
        real_write(file, raw)
        admitted.set()
        assert release.wait(5)

    monkeypatch.setattr(NativeHandle, 'write_new', pause)
    first_grant = engine.approve(request, context=context, review_ref='first-review')

    def worker():
        state = sqlite3.connect(parent / 'fixture.sqlite3')
        try:
            other_engine = OwnedFileWorkbench(state, workspace=workspace, host=host)
            results.append(other_engine.dispatch(request, grant_id=first_grant, context=context))
        except BaseException as error:
            results.append(error)
        finally:
            state.close()

    thread = Thread(target=worker)
    thread.start()
    try:
        assert admitted.wait(5)
        second = replace(request, request_id='second', idempotency_key='second', target='second.md')
        approved = engine.approve(second, context=context, review_ref='second-review')
        with pytest.raises(FileBoundaryError, match='workspace_creation_limit'):
            engine.dispatch(second, grant_id=approved, context=context)
        assert not (workspace.path_for_host / second.target).exists()
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive()
    assert len(results) == 1 and isinstance(results[0], dict)
    assert results[0]['isolated_file_creation_verified'] is True


def test_real_process_termination_after_write_reopens_without_duplicate_or_implicit_undo(files):
    from dataclasses import asdict
    parent, workspace, conn, _, _, _, request = files
    binding = workspace.binding
    conn.close()
    workspace.close()
    source_root = str(Path(__file__).resolve().parents[1] / 'src')
    child = r'''
import sys,json,sqlite3,os
data=json.loads(sys.stdin.read())
sys.path.insert(0,data['source_root'])
from selene.tendril_registry import PrototypeHost,TextArtifactRequest
from selene.tendril_windows_files import OwnedWorkspace,WorkspaceBinding,FileSnapshot,NativeHandle
from selene.tendril_file_workbench import OwnedFileWorkbench
b=data['binding']; b['snapshot']=FileSnapshot(**b['snapshot'])
workspace=OwnedWorkspace.reopen(WorkspaceBinding(**b))
conn=sqlite3.connect(data['database'])
host=PrototypeHost(); context=host.open_session(actor='synthetic_teacher',channel='fixture_desktop',authentication_ref='child-auth')
engine=OwnedFileWorkbench(conn,workspace=workspace,host=host)
request=TextArtifactRequest(**data['request'])
grant=engine.approve(request,context=context,review_ref='child-review')
original=NativeHandle.write_new
def terminate(file,raw):
    original(file,raw)
    os._exit(23)
NativeHandle.write_new=terminate
engine.dispatch(request,grant_id=grant,context=context)
'''
    result = subprocess.run([sys.executable, '-c', child], input=json.dumps(dict(source_root=source_root,
        binding=asdict(binding), database=str(parent / 'fixture.sqlite3'), request=asdict(request))),
        capture_output=True, text=True, timeout=15)
    assert result.returncode == 23, result.stderr
    reopened = OwnedWorkspace.reopen(binding)
    state = sqlite3.connect(parent / 'fixture.sqlite3')
    try:
        host = PrototypeHost()
        context = host.open_session(actor='synthetic_teacher', channel='fixture_desktop', authentication_ref='parent-restart-auth')
        engine = OwnedFileWorkbench(state, workspace=reopened, host=host)
        fresh = engine.approve(request, context=context, review_ref='recovery-review')
        result = engine.reconcile(request, grant_id=fresh, context=context)
        assert result['isolated_file_result_reconciled'] is True
        assert result['isolated_file_creation_verified'] is False
        assert result['undo_eligible_baseline_recorded'] is False
        assert result['acting_method_called'] is False
        assert (reopened.path_for_host / request.target).read_bytes() == request.content.encode('utf-8')
        with pytest.raises(TendrilPrototypeError, match='idempotency_conflict'):
            engine.dispatch(request, grant_id=fresh, context=context)
        with pytest.raises(FileBoundaryError, match='original_verified_baseline_required'):
            engine.prepare_undo(request, grant_id=fresh, context=context, request_id='undo', idempotency_key='undo')
        assert state.execute('SELECT count(*) FROM tendril_prototype_attempts').fetchone()[0] == 1
    finally:
        state.close()
        reopened.close()


def test_unexpected_file_boundary_error_content_is_not_echoed_or_persisted(files, monkeypatch):
    def unavailable(*args, **kwargs):
        raise FileBoundaryError('PRIVATE_SYNTHETIC_ERROR_TEXT')

    monkeypatch.setattr(NativeHandle, 'write_new', unavailable)
    grant, result = create(files)
    assert result['file_failure_code'] == 'file_operation_unavailable'
    assert 'PRIVATE_SYNTHETIC_ERROR_TEXT' not in json.dumps(result)
    assert 'PRIVATE_SYNTHETIC_ERROR_TEXT' not in '\n'.join(files[2].iterdump())


def test_allocator_closes_new_root_and_parent_handles_if_final_binding_read_fails(files, monkeypatch):
    original_snapshot, original_close = NativeHandle.snapshot, NativeHandle.close
    calls, closed = {}, []

    def snapshot(file, *, directory=False):
        calls[file.value] = calls.get(file.value, 0) + 1
        if directory and calls[file.value] == 2:
            raise FileBoundaryError('native_operation_failed')
        return original_snapshot(file, directory=directory)

    def close(file):
        if file.value is not None:
            closed.append(file.value)
        return original_close(file)

    monkeypatch.setattr(NativeHandle, 'snapshot', snapshot)
    monkeypatch.setattr(NativeHandle, 'close', close)
    with pytest.raises(FileBoundaryError, match='native_operation_failed'):
        OwnedWorkspace.create(files[0])
    assert len(closed) == 2 and len(set(closed)) == 2
