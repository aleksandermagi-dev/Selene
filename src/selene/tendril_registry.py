"""Isolated Tendril machinery prototype; deliberately absent from resident routes.

The host below models a trusted transport boundary in fixtures. It does not
authenticate a person. Adapters are trusted injected mock stores, never host
tools. Their scope label is reporting metadata, not a Python security sandbox.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import hashlib
import json
import math
import re
import sqlite3
import time
from typing import Any, Callable, Iterator, Protocol
from uuid import uuid4

from .resident_authority import evaluate_requested_actions


CAPABILITY = "workbench.create_text"
MAX_TEXT_BYTES = 65_536
PROTOTYPE_SCOPE = "isolated_mock_machinery_only"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}\Z")
_TARGET = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.(?:txt|md)\Z")
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\Z", re.I)


class TendrilPrototypeError(ValueError):
    """Only a fixed reason code; never raw tool content or exception text."""


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise TendrilPrototypeError("invalid_identifier")
    return value


@dataclass(frozen=True, slots=True)
class CapabilityContract:
    capability: str = CAPABILITY
    owner: str = "tendril"
    purpose: str = "create one new artifact from supplied text"
    input_schema: tuple[str, ...] = ("request_id:str", "idempotency_key:str", "target:basename.txt|md", "content:utf8")
    output_schema: tuple[str, ...] = ("operation_id", "state", "target", "content_sha256", "byte_count", "effect_scope")
    permission: str = "exact_request_actor_channel_session_scope_review"
    risk: str = "low_only_in_isolated_mock_scope"
    network_scope: str = "none"
    secret_scope: str = "none"
    max_text_bytes: int = MAX_TEXT_BYTES
    verification: str = "independent_observation_matches_operation_target_hash_size"
    recovery: str = "manual_review_no_automatic_retry_or_undo"
    failure: str = "persist_uncertainty_without_repeating_effect"
    effect_scope: str = PROTOTYPE_SCOPE
    operational: bool = False


def capability_registry() -> tuple[CapabilityContract, ...]:
    return (CapabilityContract(),)


@dataclass(frozen=True, slots=True)
class TextArtifactRequest:
    request_id: str
    idempotency_key: str
    target: str
    content: str = field(repr=False)

    @property
    def capability(self) -> str:
        return CAPABILITY

    def __post_init__(self) -> None:
        _identifier(self.request_id)
        _identifier(self.idempotency_key)
        if (not isinstance(self.target, str) or not _TARGET.fullmatch(self.target)
                or _DEVICE.fullmatch(self.target.split('.')[0])):
            raise TendrilPrototypeError("invalid_target_basename")
        if not isinstance(self.content, str) or '\x00' in self.content:
            raise TendrilPrototypeError("invalid_text")
        if len(self.content) > MAX_TEXT_BYTES:
            raise TendrilPrototypeError("text_byte_limit")
        try:
            raw = self.content.encode('utf-8')
        except UnicodeError:
            raise TendrilPrototypeError("invalid_utf8") from None
        if len(raw) > MAX_TEXT_BYTES:
            raise TendrilPrototypeError("text_byte_limit")

    @classmethod
    def from_payload(cls, payload: Any) -> TextArtifactRequest:
        fields = {'request_id', 'idempotency_key', 'target', 'content'}
        if not isinstance(payload, dict) or set(payload) != fields:
            raise TendrilPrototypeError("exact_request_fields_required")
        return cls(**payload)

    @property
    def content_sha256(self) -> str:
        return hashlib.sha256(self.content.encode('utf-8')).hexdigest()

    @property
    def byte_count(self) -> int:
        return len(self.content.encode('utf-8'))

    def fingerprint(self, scope_id: str) -> str:
        packet = [CAPABILITY, scope_id, self.request_id, self.idempotency_key,
                  self.target, self.content_sha256, self.byte_count]
        return hashlib.sha256(json.dumps(packet, separators=(',', ':')).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class HostSession:
    actor: str
    channel: str
    session_id: str
    authentication_ref: str


class PrototypeHost:
    """Trusted fixture-side issuer, not a transport authentication implementation.

    Do not call open_session with unverified HTTP/Chat fields in production.
    The exact object check prevents data-shaped claims from becoming contexts.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, HostSession] = {}

    def open_session(self, *, actor: str, channel: str, authentication_ref: str) -> HostSession:
        context = HostSession(_identifier(actor), _identifier(channel), uuid4().hex,
                              _identifier(authentication_ref))
        self._sessions[context.session_id] = context
        return context

    def require(self, context: HostSession) -> None:
        if (not isinstance(context, HostSession)
                or self._sessions.get(context.session_id) is not context):
            raise TendrilPrototypeError("trusted_host_session_required")

    def close_session(self, context: HostSession) -> None:
        self.require(context)
        del self._sessions[context.session_id]


@dataclass(frozen=True, slots=True)
class EffectObservation:
    operation_id: str
    target: str
    content_sha256: str
    byte_count: int


class MockArtifactAdapter(Protocol):
    effect_scope: str

    def act(self, request: TextArtifactRequest, operation_id: str) -> Any: ...

    def observe(self, request: TextArtifactRequest, operation_id: str) -> EffectObservation: ...


class TendrilPrototype:
    """Durable exact-grant/admission ledger on an explicitly supplied isolated DB.

    No default path, resident initialization, registered route, real tool, or
    inherited speaker authentication. The caller owns and closes the connection.
    """

    _extra_tables: frozenset[str] = frozenset()
    _effect_scope = PROTOTYPE_SCOPE
    _request_types = (TextArtifactRequest,)

    def __init__(self, conn: sqlite3.Connection, *, scope_id: str, host: PrototypeHost,
                 clock: Callable[[], float] = time.time):
        self.conn = conn
        self.scope_id = _identifier(scope_id)
        self.host = host
        self.clock = clock
        self._initialize()

    def _now(self) -> float:
        value = self.clock()
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
            raise TendrilPrototypeError("invalid_clock")
        return float(value)

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        if self.conn.in_transaction:
            raise TendrilPrototypeError("dedicated_idle_connection_required")
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def _initialize(self) -> None:
        allowed = {'tendril_prototype_meta', 'tendril_prototype_grants', 'tendril_prototype_attempts'} | self._extra_tables
        with self._transaction():
            databases = self.conn.execute('PRAGMA database_list').fetchall()
            if any(row[1] not in {'main', 'temp'} for row in databases):
                raise TendrilPrototypeError("dedicated_prototype_database_required")
            if self.conn.execute("SELECT count(*) FROM sqlite_temp_master").fetchone()[0]:
                raise TendrilPrototypeError("dedicated_prototype_database_required")
            journal = self.conn.execute('PRAGMA journal_mode').fetchone()[0]
            persistent = any(row[1] == 'main' and row[2] for row in databases)
            if (self.conn.execute('PRAGMA synchronous').fetchone()[0] < 2
                    or journal == 'off' or (persistent and journal == 'memory')):
                raise TendrilPrototypeError("durable_admission_settings_required")
            objects = self.conn.execute("SELECT name,type FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'").fetchall()
            if any(kind != 'table' or name not in allowed for name, kind in objects):
                raise TendrilPrototypeError("dedicated_prototype_database_required")
            tables = {name for name, _ in objects}
            if tables and tables != allowed:
                raise TendrilPrototypeError("incomplete_prototype_schema")
            if not tables:
                self.conn.execute('CREATE TABLE tendril_prototype_meta(version INTEGER NOT NULL, scope_id TEXT NOT NULL)')
                self.conn.execute('INSERT INTO tendril_prototype_meta VALUES(1, ?)', (self.scope_id,))
                self.conn.execute('''CREATE TABLE tendril_prototype_grants(
                    grant_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                    actor TEXT NOT NULL, channel TEXT NOT NULL, session_id TEXT NOT NULL,
                    authentication_ref TEXT NOT NULL, review_ref TEXT NOT NULL,
                    created_at REAL NOT NULL, expires_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)''')
                self.conn.execute('''CREATE TABLE tendril_prototype_attempts(
                    idempotency_key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                    grant_id TEXT NOT NULL, operation_id TEXT UNIQUE NOT NULL,
                    target TEXT NOT NULL, content_sha256 TEXT NOT NULL, byte_count INTEGER NOT NULL,
                    state TEXT NOT NULL, admitted_at REAL NOT NULL, verified_at REAL)''')
                self._create_extra_schema()
            rows = self.conn.execute('SELECT version, scope_id FROM tendril_prototype_meta').fetchall()
            if len(rows) != 1 or tuple(rows[0]) != (1, self.scope_id):
                raise TendrilPrototypeError("prototype_scope_or_version_mismatch")
            self._validate_extra_schema()

    def _create_extra_schema(self) -> None:
        pass

    def _validate_extra_schema(self) -> None:
        pass

    def _validate_request(self, request) -> None:
        if type(request) not in self._request_types:
            raise TendrilPrototypeError("typed_request_required")

    def _validate_adapter(self, adapter) -> None:
        if getattr(adapter, 'effect_scope', None) != self._effect_scope:
            raise TendrilPrototypeError("mock_adapter_scope_required")

    def _observe_matches(self, request, operation_id: str, adapter) -> bool:
        observation = adapter.observe(request, operation_id)
        expected = EffectObservation(operation_id, request.target, request.content_sha256, request.byte_count)
        return (type(observation) is EffectObservation and observation == expected
                and type(observation.byte_count) is int)

    def _verified_state(self, request) -> str:
        return 'prototype_effect_verified'

    def _admission_hook(self, request, operation_id: str) -> None:
        pass

    def _failure_state(self, request, operation_id: str, error: Exception) -> str:
        return 'outcome_uncertain'

    def approve(self, request: TextArtifactRequest, *, context: HostSession,
                review_ref: str, lifetime_seconds: float = 300) -> str:
        self.host.require(context)
        self._validate_request(request)
        _identifier(review_ref)
        if (isinstance(lifetime_seconds, bool) or not isinstance(lifetime_seconds, (float, int))
                or not math.isfinite(lifetime_seconds) or not 1 <= lifetime_seconds <= 3600):
            raise TendrilPrototypeError("invalid_grant_lifetime")
        # This remains the canonical policy. The explicit host review below
        # supplies this prototype's exact delegation, never conversational text.
        policy = evaluate_requested_actions([{'action': 'approve_external_action', 'target': request.capability}],
                                            actionable=True, authority_mode='typed_prototype_review')
        if policy['decisions'][0]['disposition'] != 'typed_delegation_route_required':
            raise TendrilPrototypeError("resident_policy_requires_review")
        now, grant_id = self._now(), uuid4().hex
        with self._transaction():
            self.conn.execute('''INSERT INTO tendril_prototype_grants
                (grant_id,fingerprint,actor,channel,session_id,authentication_ref,review_ref,created_at,expires_at)
                VALUES(?,?,?,?,?,?,?,?,?)''',
                (grant_id, request.fingerprint(self.scope_id), context.actor, context.channel,
                 context.session_id, context.authentication_ref, review_ref, now, now + lifetime_seconds))
        return grant_id

    def _grant(self, grant_id: str, request: TextArtifactRequest, context: HostSession) -> None:
        self.host.require(context)
        self._validate_request(request)
        row = self.conn.execute('''SELECT fingerprint,actor,channel,session_id,authentication_ref,expires_at,revoked
            FROM tendril_prototype_grants WHERE grant_id=?''', (_identifier(grant_id),)).fetchone()
        if row is None:
            raise TendrilPrototypeError("unknown_grant")
        expected = (request.fingerprint(self.scope_id), context.actor, context.channel,
                    context.session_id, context.authentication_ref)
        if tuple(row[:5]) != expected:
            raise TendrilPrototypeError("grant_scope_mismatch")
        if row[6] or self._now() >= row[5]:
            raise TendrilPrototypeError("grant_revoked_or_expired")

    def revoke(self, grant_id: str, *, context: HostSession) -> None:
        self.host.require(context)
        with self._transaction():
            row = self.conn.execute('SELECT actor,channel,session_id FROM tendril_prototype_grants WHERE grant_id=?',
                                    (_identifier(grant_id),)).fetchone()
            if row is None or tuple(row) != (context.actor, context.channel, context.session_id):
                raise TendrilPrototypeError("grant_scope_mismatch")
            self.conn.execute('UPDATE tendril_prototype_grants SET revoked=1 WHERE grant_id=?', (grant_id,))

    def dispatch(self, request: TextArtifactRequest, *, grant_id: str,
                 context: HostSession, adapter: MockArtifactAdapter) -> dict[str, Any]:
        self._validate_adapter(adapter)
        with self._transaction():
            self._grant(grant_id, request, context)
            prior = self.conn.execute('SELECT fingerprint,grant_id FROM tendril_prototype_attempts WHERE idempotency_key=?',
                                      (request.idempotency_key,)).fetchone()
            if prior is not None:
                if tuple(prior) != (request.fingerprint(self.scope_id), grant_id):
                    raise TendrilPrototypeError("idempotency_conflict")
                return self._receipt(request.idempotency_key, replayed=True)
            operation_id = uuid4().hex
            self.conn.execute('''INSERT INTO tendril_prototype_attempts
                (idempotency_key,fingerprint,grant_id,operation_id,target,content_sha256,byte_count,state,admitted_at)
                VALUES(?,?,?,?,?,?,?,'admitted',?)''',
                (request.idempotency_key, request.fingerprint(self.scope_id), grant_id, operation_id,
                 request.target, request.content_sha256, request.byte_count, self._now()))
            self._admission_hook(request, operation_id)
        # The committed admission survives a crash here. Never retry an admitted
        # effect automatically: a tool and SQLite are not one atomic transaction.
        state, verified_at = 'outcome_uncertain', None
        try:
            adapter.act(request, operation_id)  # Completion-shaped return is deliberately ignored.
            if self._observe_matches(request, operation_id, adapter):
                state, verified_at = self._verified_state(request), self._now()
            else:
                state = 'effect_unverified'
        except Exception as error:
            state = self._failure_state(request, operation_id, error)
        with self._transaction():
            self.conn.execute('UPDATE tendril_prototype_attempts SET state=?, verified_at=? WHERE operation_id=?',
                              (state, verified_at, operation_id))
        return self._receipt(request.idempotency_key, replayed=False)

    def receipt(self, request: TextArtifactRequest, *, grant_id: str,
                context: HostSession) -> dict[str, Any]:
        self._grant(grant_id, request, context)
        row = self.conn.execute('SELECT fingerprint,grant_id FROM tendril_prototype_attempts WHERE idempotency_key=?',
                                (request.idempotency_key,)).fetchone()
        if row is None or tuple(row) != (request.fingerprint(self.scope_id), grant_id):
            raise TendrilPrototypeError("matching_attempt_required")
        return self._receipt(request.idempotency_key, replayed=True)

    def _receipt(self, key: str, *, replayed: bool) -> dict[str, Any]:
        row = self.conn.execute('''SELECT operation_id,target,content_sha256,byte_count,state,admitted_at,verified_at
            FROM tendril_prototype_attempts WHERE idempotency_key=?''', (key,)).fetchone()
        assert row is not None
        state = 'outcome_uncertain' if row[4] == 'admitted' else row[4]
        return dict(operation_id=row[0], target=row[1], content_sha256=row[2], byte_count=row[3],
                    state=state, admitted_at=row[5], verified_at=row[6], replayed=replayed,
                    effect_scope=self._effect_scope, verified_in_prototype_scope=state == 'prototype_effect_verified',
                    external_action_completed=False, current_artifact_existence_asserted=False,
                    automatic_retry_allowed=False, automatic_undo_supported=False)
