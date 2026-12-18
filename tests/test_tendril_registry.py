"""Synthetic machinery only. No resident, filesystem adapter or authenticated user."""
from dataclasses import FrozenInstanceError, replace
import hashlib
import json
import sqlite3
from threading import Event, Thread

import pytest

from selene.tendril_registry import (
    CAPABILITY, MAX_TEXT_BYTES, PROTOTYPE_SCOPE, EffectObservation,
    PrototypeHost, TendrilPrototype, TendrilPrototypeError,
    TextArtifactRequest, capability_registry,
)


class MockStore:
    effect_scope = PROTOTYPE_SCOPE

    def __init__(self):
        self.effects = []
        self.objects = {}

    def act(self, request, operation_id):
        self.effects.append(operation_id)
        if request.target in self.objects:
            raise FileExistsError('synthetic private tool error')
        self.objects[request.target] = (operation_id, request.content.encode('utf-8'))
        return {'completed': True, 'external_action_completed': True}

    def observe(self, request, operation_id):
        actual_id, raw = self.objects[request.target]
        return EffectObservation(actual_id, request.target, hashlib.sha256(raw).hexdigest(), len(raw))


@pytest.fixture
def env():
    conn = sqlite3.connect(':memory:')
    host = PrototypeHost()
    context = host.open_session(actor='synthetic_teacher', channel='fixture_desktop', authentication_ref='fixture-auth-1')
    now = [1000.0]
    engine = TendrilPrototype(conn, scope_id='fixture-workbench', host=host, clock=lambda: now[0])
    request = TextArtifactRequest('request-1', 'operation-1', 'notes.md', 'A supplied synthetic note. 🌙')
    store = MockStore()
    yield conn, host, context, now, engine, request, store
    conn.close()


def approved(env):
    conn, host, context, now, engine, request, store = env
    grant = engine.approve(request, context=context, review_ref='fixture-review-1')
    return grant


def send(env, grant):
    _, _, context, _, engine, request, store = env
    return engine.dispatch(request, grant_id=grant, context=context, adapter=store)


def test_registry_is_specific_immutable_and_honest_about_unsupported_recovery():
    (entry,) = capability_registry()
    assert entry.capability == CAPABILITY
    assert entry.network_scope == entry.secret_scope == 'none'
    assert entry.operational is False
    assert entry.effect_scope == PROTOTYPE_SCOPE
    assert entry.recovery == 'manual_review_no_automatic_retry_or_undo'
    with pytest.raises(FrozenInstanceError):
        entry.operational = True


@pytest.mark.parametrize('target', ['../notes.md', '/notes.md', 'C:notes.txt', 'dir/notes.txt',
    'dir\\notes.txt', 'notes.txt:stream', 'notes*.txt', 'CON.txt', 'lpt1.md', 'notes.py',
    'notes.MD', '.env', 'notes.txt.', 'notes.txt ', 'notes..txt', 'two words.txt', '', None])
def test_target_contract_rejects_path_or_type_expansion(target):
    with pytest.raises(TendrilPrototypeError, match='invalid_target_basename'):
        TextArtifactRequest('req', 'key', target, 'text')


@pytest.mark.parametrize('content,reason', [(True, 'invalid_text'), (123, 'invalid_text'),
    ('a\x00b', 'invalid_text'), ('\ud800', 'invalid_utf8'), ('🌙' * (MAX_TEXT_BYTES // 4 + 1), 'text_byte_limit')],
    ids=['boolean', 'integer', 'nul', 'surrogate', 'utf8-byte-overflow'])
def test_content_limits_are_utf8_bytes_without_truncation(content, reason):
    with pytest.raises(TendrilPrototypeError, match=reason):
        TextArtifactRequest('req', 'key', 'note.txt', content)


def test_exact_field_parser_and_no_content_in_repr():
    payload = dict(request_id='req', idempotency_key='key', target='note.txt', content='private-synthetic-text')
    assert TextArtifactRequest.from_payload(payload).content == payload['content']
    assert payload['content'] not in repr(TextArtifactRequest.from_payload(payload))
    for value in ({**payload, 'approved': True}, {k: v for k, v in payload.items() if k != 'content'}, None):
        with pytest.raises(TendrilPrototypeError, match='exact_request_fields_required'):
            TextArtifactRequest.from_payload(value)
    for field in ('request_id', 'idempotency_key'):
        with pytest.raises(TendrilPrototypeError, match='invalid_identifier'):
            TextArtifactRequest.from_payload({**payload, field: 'not a valid ID'})
    assert TextArtifactRequest('req', 'key', 'note.txt', '').byte_count == 0
    assert TextArtifactRequest('req', 'key', 'note.txt', 'a' * MAX_TEXT_BYTES).byte_count == MAX_TEXT_BYTES


def test_dedicated_database_check_precedes_any_schema_write():
    conn = sqlite3.connect(':memory:')
    try:
        conn.execute('CREATE TABLE resident_synthetic(value TEXT)')
        before = conn.execute('SELECT name,sql FROM sqlite_master').fetchall()
        with pytest.raises(TendrilPrototypeError, match='dedicated_prototype_database_required'):
            TendrilPrototype(conn, scope_id='fixture', host=PrototypeHost())
        assert conn.execute('SELECT name,sql FROM sqlite_master').fetchall() == before
    finally:
        conn.close()


def test_uncommitted_caller_work_is_preserved():
    conn = sqlite3.connect(':memory:')
    try:
        conn.execute('CREATE TABLE prior_work(value TEXT)')
        conn.execute("INSERT INTO prior_work VALUES('preserved')")
        with pytest.raises(TendrilPrototypeError, match='dedicated_idle_connection_required'):
            TendrilPrototype(conn, scope_id='fixture', host=PrototypeHost())
        assert conn.in_transaction
        assert conn.execute('SELECT value FROM prior_work').fetchone()[0] == 'preserved'
    finally:
        conn.close()


@pytest.mark.parametrize('setting', ['synchronous_off', 'journal_off', 'attached_db', 'temp_table', 'view'])
def test_connection_isolation_and_durability_are_required_before_schema_creation(setting):
    conn = sqlite3.connect(':memory:')
    try:
        if setting == 'synchronous_off':
            conn.execute('PRAGMA synchronous=OFF')
        elif setting == 'journal_off':
            conn.execute('PRAGMA journal_mode=OFF')
        elif setting == 'attached_db':
            conn.execute("ATTACH DATABASE ':memory:' AS other")
        elif setting == 'temp_table':
            conn.execute('CREATE TEMP TABLE unrelated(value TEXT)')
        else:
            conn.execute('CREATE VIEW unrelated AS SELECT 1 AS value')
        with pytest.raises(TendrilPrototypeError):
            TendrilPrototype(conn, scope_id='fixture', host=PrototypeHost())
        assert not conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    finally:
        conn.close()


def test_untyped_requests_and_real_adapter_labels_do_not_reach_a_tool(env):
    grant = approved(env)
    with pytest.raises(TendrilPrototypeError, match='typed_request_required'):
        env[4].approve({'approved': True}, context=env[2], review_ref='review')
    with pytest.raises(TendrilPrototypeError, match='typed_request_required'):
        env[4].dispatch({'approved': True}, grant_id=grant, context=env[2], adapter=env[-1])
    env[-1].effect_scope = 'production_filesystem'
    with pytest.raises(TendrilPrototypeError, match='mock_adapter_scope_required'):
        send(env, grant)
    assert not env[-1].effects


def test_bad_clock_cannot_mint_or_admit_a_grant(env):
    grant = approved(env)
    env[3][0] = float('nan')
    with pytest.raises(TendrilPrototypeError, match='invalid_clock'):
        send(env, grant)
    assert not env[-1].effects


def test_independent_observation_verifies_only_mock_effect_and_replay_does_not_repeat(env):
    grant = approved(env)
    result = send(env, grant)
    assert result['state'] == 'prototype_effect_verified'
    assert result['verified_in_prototype_scope'] is True
    assert result['external_action_completed'] is False
    assert result['automatic_undo_supported'] is False
    assert result['current_artifact_existence_asserted'] is False
    assert env[-1].objects['notes.md'][1] == env[-2].content.encode('utf-8')
    # A historical replay does not claim that the target still exists now.
    env[-1].objects.clear()
    repeated = send(env, grant)
    assert repeated['replayed'] is True and repeated['operation_id'] == result['operation_id']
    assert repeated['current_artifact_existence_asserted'] is False
    assert len(env[-1].effects) == 1


@pytest.mark.parametrize('context_kind', ['dict', 'copy', 'other_host', 'guest', 'channel', 'session', 'closed'])
def test_claimed_identity_or_changed_context_cannot_use_a_grant(env, context_kind):
    _, host, context, _, engine, request, store = env
    grant = approved(env)
    if context_kind == 'dict':
        context = dict(claimed_speaker='synthetic_teacher', authentication_strength='os_authenticated_named_identity')
    elif context_kind == 'copy':
        context = replace(context)
    elif context_kind == 'other_host':
        context = PrototypeHost().open_session(actor=context.actor, channel=context.channel, authentication_ref='fixture-auth-1')
    elif context_kind in {'guest', 'channel', 'session'}:
        context = host.open_session(actor='guest' if context_kind == 'guest' else context.actor,
                                    channel='other_channel' if context_kind == 'channel' else context.channel,
                                    authentication_ref='fixture-auth-1')
    else:
        host.close_session(context)
    with pytest.raises(TendrilPrototypeError):
        engine.dispatch(request, grant_id=grant, context=context, adapter=store)
    assert not store.effects


@pytest.mark.parametrize('field,value', [('request_id', 'changed'), ('idempotency_key', 'changed'),
    ('target', 'changed.md'), ('content', 'Changed supplied content.')])
def test_grant_cannot_authorize_a_changed_request(env, field, value):
    _, _, context, _, engine, request, store = env
    grant = approved(env)
    with pytest.raises(TendrilPrototypeError, match='grant_scope_mismatch'):
        engine.dispatch(replace(request, **{field: value}), grant_id=grant, context=context, adapter=store)
    assert not store.effects


@pytest.mark.parametrize('mode', ['expired', 'revoked', 'unknown', 'reported'])
def test_missing_or_stale_grants_hold_before_effect(env, mode):
    _, _, context, now, engine, request, store = env
    grant = approved(env)
    if mode == 'expired':
        now[0] += 300
    elif mode == 'revoked':
        engine.revoke(grant, context=context)
    elif mode == 'unknown':
        grant = 'not-a-stored-grant'
    else:
        grant = {'grant_ref': grant, 'scope': 'all_tools', 'verified': True}
    with pytest.raises(TendrilPrototypeError):
        send(env, grant)
    assert not store.effects
    assert not env[0].execute('SELECT * FROM tendril_prototype_attempts').fetchall()


@pytest.mark.parametrize('lifetime', [0, -1, 3601, float('inf'), float('nan'), True, '300'])
def test_grant_duration_is_bounded_and_not_coerced(env, lifetime):
    with pytest.raises(TendrilPrototypeError, match='invalid_grant_lifetime'):
        env[4].approve(env[5], context=env[2], review_ref='review', lifetime_seconds=lifetime)
    assert env[0].execute('SELECT count(*) FROM tendril_prototype_grants').fetchone()[0] == 0


@pytest.mark.parametrize('failure', ['no_effect', 'wrong_operation', 'wrong_target', 'wrong_hash', 'wrong_size',
                                    'dict_claim', 'act_exception', 'observe_exception'])
def test_claimed_completion_never_substitutes_for_matching_observation(env, failure):
    grant = approved(env)
    store = env[-1]
    real_act, real_observe = store.act, store.observe

    def act(request, operation_id):
        if failure == 'act_exception':
            raise RuntimeError('PRIVATE-ADAPTER-ERROR')
        if failure != 'no_effect':
            return real_act(request, operation_id)
        return {'completed': True}

    def observe(request, operation_id):
        if failure == 'observe_exception':
            raise RuntimeError('PRIVATE-ADAPTER-ERROR')
        if failure == 'dict_claim':
            return dict(completed=True)
        result = real_observe(request, operation_id)
        changes = {'wrong_operation': dict(operation_id='other'), 'wrong_target': dict(target='other.md'),
                   'wrong_hash': dict(content_sha256='0' * 64), 'wrong_size': dict(byte_count=1)}
        return replace(result, **changes.get(failure, {}))

    store.act, store.observe = act, observe
    result = send(env, grant)
    assert result['verified_in_prototype_scope'] is False
    assert result['state'] in {'outcome_uncertain', 'effect_unverified'}
    count = len(store.effects)
    assert send(env, grant)['replayed'] is True
    assert len(store.effects) == count
    audit = json.dumps(result) + '\n'.join(env[0].iterdump())
    assert 'PRIVATE-ADAPTER-ERROR' not in audit
    assert env[-2].content not in audit


def test_reopen_and_process_restart_do_not_duplicate_an_existing_effect(tmp_path):
    path, host = tmp_path / 'prototype.sqlite3', PrototypeHost()
    context = host.open_session(actor='fixture', channel='desktop', authentication_ref='fixture-auth')
    request, store = TextArtifactRequest('req', 'key', 'note.txt', 'original'), MockStore()
    conn = sqlite3.connect(path)
    try:
        engine = TendrilPrototype(conn, scope_id='fixture', host=host)
        grant = engine.approve(request, context=context, review_ref='review')
        first = engine.dispatch(request, grant_id=grant, context=context, adapter=store)
    finally:
        conn.close()
    conn = sqlite3.connect(path)
    try:
        engine = TendrilPrototype(conn, scope_id='fixture', host=host)
        assert engine.dispatch(request, grant_id=grant, context=context, adapter=store)['operation_id'] == first['operation_id']
        # A restarted host must authenticate anew; it cannot restore a session from data.
        host = PrototypeHost()
        context = host.open_session(actor='fixture', channel='desktop', authentication_ref='fixture-auth-2')
        engine = TendrilPrototype(conn, scope_id='fixture', host=host)
        new_grant = engine.approve(request, context=context, review_ref='new-review')
        with pytest.raises(TendrilPrototypeError, match='idempotency_conflict'):
            engine.dispatch(request, grant_id=new_grant, context=context, adapter=store)
        assert len(store.effects) == 1
        with pytest.raises(TendrilPrototypeError, match='prototype_scope_or_version_mismatch'):
            TendrilPrototype(conn, scope_id='different-scope', host=host)
    finally:
        conn.close()


def test_crash_after_effect_leaves_uncertainty_and_never_retries(env):
    grant, store = approved(env), env[-1]
    real_act = store.act

    def crash(request, operation_id):
        real_act(request, operation_id)
        raise KeyboardInterrupt('simulated process termination')

    store.act = crash
    with pytest.raises(KeyboardInterrupt):
        send(env, grant)
    receipt = env[4].receipt(env[5], grant_id=grant, context=env[2])
    assert receipt['state'] == 'outcome_uncertain' and receipt['verified_at'] is None
    assert send(env, grant)['state'] == 'outcome_uncertain'
    assert len(store.effects) == 1


def test_new_review_cannot_rebind_consumed_key_to_changed_content(env):
    grant = approved(env)
    send(env, grant)
    changed = replace(env[5], content='Different task under the same key.')
    new_grant = env[4].approve(changed, context=env[2], review_ref='second-review')
    with pytest.raises(TendrilPrototypeError, match='idempotency_conflict'):
        env[4].dispatch(changed, grant_id=new_grant, context=env[2], adapter=env[-1])
    assert len(env[-1].effects) == 1


def test_lost_database_connection_after_effect_preserves_admission_on_reopen(tmp_path):
    path, host = tmp_path / 'lost-connection.sqlite3', PrototypeHost()
    context = host.open_session(actor='fixture', channel='desktop', authentication_ref='fixture-auth')
    request, store = TextArtifactRequest('req', 'key', 'note.txt', 'original'), MockStore()
    conn = sqlite3.connect(path)
    try:
        engine = TendrilPrototype(conn, scope_id='fixture', host=host)
        grant = engine.approve(request, context=context, review_ref='review')
        real_observe = store.observe

        def observe_then_disconnect(request, operation_id):
            observation = real_observe(request, operation_id)
            conn.close()
            return observation

        store.observe = observe_then_disconnect
        with pytest.raises(sqlite3.ProgrammingError):
            engine.dispatch(request, grant_id=grant, context=context, adapter=store)
    finally:
        conn.close()
    reopened = sqlite3.connect(path)
    try:
        engine = TendrilPrototype(reopened, scope_id='fixture', host=host)
        result = engine.dispatch(request, grant_id=grant, context=context, adapter=store)
        assert result['state'] == 'outcome_uncertain'
        assert len(store.effects) == 1
    finally:
        reopened.close()


def test_two_connections_cannot_admit_the_same_effect_twice(tmp_path):
    path, host = tmp_path / 'concurrent.sqlite3', PrototypeHost()
    context = host.open_session(actor='fixture', channel='desktop', authentication_ref='fixture-auth')
    request, store = TextArtifactRequest('req', 'key', 'note.txt', 'content'), MockStore()
    conn = sqlite3.connect(path)
    engine = TendrilPrototype(conn, scope_id='fixture', host=host)
    grant = engine.approve(request, context=context, review_ref='review')
    admitted, release = Event(), Event()
    real_act, results = store.act, []

    def paused_act(request, operation_id):
        real_act(request, operation_id)
        admitted.set()
        assert release.wait(5)

    store.act = paused_act

    def worker():
        other = sqlite3.connect(path)
        try:
            second = TendrilPrototype(other, scope_id='fixture', host=host)
            results.append(second.dispatch(request, grant_id=grant, context=context, adapter=store))
        except BaseException as error:
            results.append(error)
        finally:
            other.close()

    thread = Thread(target=worker)
    thread.start()
    try:
        assert admitted.wait(5)
        repeated = engine.dispatch(request, grant_id=grant, context=context, adapter=store)
        assert repeated['state'] == 'outcome_uncertain' and repeated['replayed'] is True
        # Revocation holds future admissions but cannot claim to cancel this effect.
        engine.revoke(grant, context=context)
        with pytest.raises(TendrilPrototypeError, match='grant_revoked_or_expired'):
            engine.dispatch(request, grant_id=grant, context=context, adapter=store)
    finally:
        release.set()
        thread.join(10)
        conn.close()
    assert not thread.is_alive()
    assert len(results) == 1 and isinstance(results[0], dict)
    assert results[0]['state'] == 'prototype_effect_verified'
    assert len(store.effects) == 1
