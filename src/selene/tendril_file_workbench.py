"""Real files in owned Windows temporary roots; still no resident/Chat route.

Shares the exact grant/admission owner with the mock prototype. The host fixture
is not real person authentication, and this module is not a Python sandbox.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
import sqlite3
import time
from typing import Any, Callable

from .tendril_registry import (
    CapabilityContract, HostSession, PrototypeHost, TendrilPrototype,
    TendrilPrototypeError, TextArtifactRequest, _identifier,
)
from .tendril_windows_files import FileBoundaryError, FileSnapshot, OwnedWorkspace, NATIVE_FAILURE_CODES


OWNED_FILES_SCOPE = 'isolated_owned_windows_ntfs_files'
UNDO_CAPABILITY = 'workbench.undo_created_text'
MAX_CREATIONS = 32
FILE_FAILURE_CODES = NATIVE_FAILURE_CODES | frozenset({'workspace_creation_limit',
    'recorded_creation_required', 'original_verified_baseline_required', 'undo_creation_binding_mismatch',
    'creation_request_or_state_mismatch', 'file_identity_changed', 'file_content_or_metadata_changed',
    'file_identity_or_metadata_changed', 'recorded_undo_intent_required', 'undo_disposition_outcome_uncertain',
    'original_file_still_present', 'file_operation_unavailable', 'file_status_unavailable'})


def _failure_code(error: Exception) -> str:
    text = str(error)
    return text if type(error) is FileBoundaryError and text in FILE_FAILURE_CODES else 'file_operation_unavailable'


def owned_file_capabilities() -> tuple[CapabilityContract, ...]:
    common = dict(effect_scope=OWNED_FILES_SCOPE, risk='low_owned_temporary_files_only',
                  verification='native_handle_identity_metadata_and_bounded_independent_readback',
                  recovery='explicit_read_only_reconciliation_and_fresh_exact_undo_grant')
    return (CapabilityContract(**common), CapabilityContract(capability=UNDO_CAPABILITY,
        purpose='remove one unchanged artifact created by this workbench',
        input_schema=('request_id', 'idempotency_key', 'creation_operation_id', 'exact_baseline_fingerprint'), **common))


@dataclass(frozen=True, slots=True)
class ArtifactUndoRequest:
    request_id: str
    idempotency_key: str
    creation_operation_id: str
    target: str
    content_sha256: str
    byte_count: int
    baseline_sha256: str

    @property
    def capability(self) -> str:
        return UNDO_CAPABILITY

    def __post_init__(self):
        for value in (self.request_id, self.idempotency_key, self.creation_operation_id):
            _identifier(value)
        # Reuse the exact new-artifact basename vocabulary; no arbitrary deletion path.
        TextArtifactRequest('validation', 'validation', self.target, '')
        if (type(self.byte_count) is not int or not 0 <= self.byte_count <= 65_536
                or not isinstance(self.content_sha256, str) or not re.fullmatch('[a-f0-9]{64}', self.content_sha256)
                or not isinstance(self.baseline_sha256, str) or not re.fullmatch('[a-f0-9]{64}', self.baseline_sha256)):
            raise TendrilPrototypeError('invalid_undo_fingerprint')

    def fingerprint(self, scope_id: str) -> str:
        values = [UNDO_CAPABILITY, scope_id, self.request_id, self.idempotency_key,
                  self.creation_operation_id, self.target, self.content_sha256, self.byte_count, self.baseline_sha256]
        return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode()).hexdigest()


class OwnedFileWorkbench(TendrilPrototype):
    """Built-in file adapter selected by trusted construction, never by payload.

    Only an OwnedWorkspace is accepted. The caller owns its DB and native root
    lifetime; neither import nor construction opens any resident/configured path.
    """

    _effect_scope = OWNED_FILES_SCOPE
    _request_types = (TextArtifactRequest, ArtifactUndoRequest)
    _extra_tables = frozenset({'tendril_file_resource', 'tendril_file_creations',
                               'tendril_file_undos', 'tendril_file_observations', 'tendril_file_admissions'})

    def __init__(self, conn: sqlite3.Connection, *, workspace: OwnedWorkspace, host: PrototypeHost,
                 clock: Callable[[], float] = time.time):
        if type(workspace) is not OwnedWorkspace:
            raise FileBoundaryError('owned_workspace_required')
        workspace._handle.snapshot(directory=True)
        self.workspace = workspace
        super().__init__(conn, scope_id=workspace.binding.scope_id, host=host, clock=clock)

    def _create_extra_schema(self):
        self.conn.execute('CREATE TABLE tendril_file_resource(profile TEXT NOT NULL, resource_key TEXT NOT NULL)')
        self.conn.execute('INSERT INTO tendril_file_resource VALUES(?,?)',
                          (OWNED_FILES_SCOPE, self.workspace.binding.resource_key))
        self.conn.execute('''CREATE TABLE tendril_file_creations(
            operation_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, target TEXT NOT NULL,
            content_sha256 TEXT NOT NULL, byte_count INTEGER NOT NULL,
            created_identity TEXT NOT NULL, baseline TEXT, state TEXT NOT NULL)''')
        self.conn.execute('''CREATE TABLE tendril_file_undos(
            operation_id TEXT PRIMARY KEY, creation_operation_id TEXT NOT NULL,
            expected_identity TEXT NOT NULL, disposition_recorded INTEGER NOT NULL DEFAULT 0)''')
        self.conn.execute('''CREATE TABLE tendril_file_observations(
            operation_id TEXT PRIMARY KEY, failure_code TEXT NOT NULL DEFAULT '',
            reconciliation_grant TEXT NOT NULL DEFAULT '', reconciled_at REAL,
            reconciliation_state TEXT NOT NULL DEFAULT '')''')
        self.conn.execute('CREATE TABLE tendril_file_admissions(operation_id TEXT PRIMARY KEY,kind TEXT NOT NULL)')

    def _admission_hook(self, request, operation_id):
        kind = 'undo' if type(request) is ArtifactUndoRequest else 'create'
        if kind == 'create' and self.conn.execute("SELECT count(*) FROM tendril_file_admissions WHERE kind='create'").fetchone()[0] >= MAX_CREATIONS:
            raise FileBoundaryError('workspace_creation_limit')
        self.conn.execute('INSERT INTO tendril_file_admissions VALUES(?,?)', (operation_id, kind))

    def _validate_extra_schema(self):
        rows = self.conn.execute('SELECT profile,resource_key FROM tendril_file_resource').fetchall()
        if len(rows) != 1 or tuple(rows[0]) != (OWNED_FILES_SCOPE, self.workspace.binding.resource_key):
            raise FileBoundaryError('workspace_database_binding_mismatch')

    def _creation(self, operation_id: str):
        row = self.conn.execute('''SELECT fingerprint,target,content_sha256,byte_count,created_identity,baseline,state
            FROM tendril_file_creations WHERE operation_id=?''', (_identifier(operation_id),)).fetchone()
        if row is None:
            raise FileBoundaryError('recorded_creation_required')
        return row

    def _validate_request(self, request):
        super()._validate_request(request)
        if type(request) is ArtifactUndoRequest:
            row = self._creation(request.creation_operation_id)
            if row[5] is None:
                raise FileBoundaryError('original_verified_baseline_required')
            expected = (row[1], row[2], row[3], hashlib.sha256(row[5].encode()).hexdigest())
            if expected != (request.target, request.content_sha256, request.byte_count, request.baseline_sha256):
                raise FileBoundaryError('undo_creation_binding_mismatch')

    def _validate_adapter(self, adapter):
        if adapter is not self:
            raise FileBoundaryError('built_in_owned_file_adapter_required')

    def dispatch(self, request, *, grant_id: str, context: HostSession) -> dict[str, Any]:
        return super().dispatch(request, grant_id=grant_id, context=context, adapter=self)

    def _observe_matches(self, request, operation_id, adapter):
        return self._observe_file(request, operation_id, recovering=False)

    def _verified_state(self, request):
        return 'isolated_file_undo_verified' if type(request) is ArtifactUndoRequest else 'isolated_file_creation_verified'

    def _failure_state(self, request, operation_id, error):
        if isinstance(error, FileBoundaryError):
            if type(request) is ArtifactUndoRequest:
                intent = self.conn.execute('SELECT 1 FROM tendril_file_undos WHERE operation_id=?', (operation_id,)).fetchone()
                if intent is None:
                    return 'isolated_file_action_blocked'
            else:
                creation = self.conn.execute('SELECT 1 FROM tendril_file_creations WHERE operation_id=?', (operation_id,)).fetchone()
                if creation is None and str(error) in {'target_exists', 'target_type_mismatch', 'access_denied', 'target_busy'}:
                    return 'isolated_file_action_blocked'
        return 'outcome_uncertain'

    def act(self, request, operation_id):
        try:
            if type(request) is ArtifactUndoRequest:
                self._undo(request, operation_id)
            else:
                self._create(request, operation_id)
        except FileBoundaryError as error:
            # Native wrappers emit fixed reason codes only, never Windows path/error text.
            with self._transaction():
                self.conn.execute('''INSERT INTO tendril_file_observations(operation_id,failure_code)
                    VALUES(?,?) ON CONFLICT(operation_id) DO UPDATE SET failure_code=excluded.failure_code''',
                    (operation_id, _failure_code(error)))
            raise

    def _create(self, request: TextArtifactRequest, operation_id: str):
        with self.workspace.open_file(request.target, create=True) as file:
            identity = file.snapshot()
            with self._transaction():
                self.conn.execute('''INSERT INTO tendril_file_creations
                    (operation_id,fingerprint,target,content_sha256,byte_count,created_identity,state)
                    VALUES(?,?,?,?,?,?,'identity_recorded')''',
                    (operation_id, request.fingerprint(self.scope_id), request.target,
                     request.content_sha256, request.byte_count, identity.to_json()))
            file.write_new(request.content.encode('utf-8'))
        # Verification happens after writer close, not from its claimed return value.

    def _read_creation(self, request: TextArtifactRequest, operation_id: str, *, recovering: bool) -> bool:
        row = self._creation(operation_id)
        if row[0] != request.fingerprint(self.scope_id) or row[6] == 'undone':
            raise FileBoundaryError('creation_request_or_state_mismatch')
        with self.workspace.open_file(row[1]) as file:
            before = file.snapshot()
            if not before.same_object(FileSnapshot.from_json(row[4])):
                raise FileBoundaryError('file_identity_changed')
            raw = file.read()
            after = file.snapshot()
            if before != after or len(raw) != row[3] or hashlib.sha256(raw).hexdigest() != row[2]:
                raise FileBoundaryError('file_content_or_metadata_changed')
            # Recovery cannot create a deletion baseline after possible intervening edits.
            baseline = row[5] or (None if recovering else after.to_json())
        with self._transaction():
            self.conn.execute('UPDATE tendril_file_creations SET baseline=?,state=? WHERE operation_id=?',
                              (baseline, 'reconciled' if recovering else 'verified', operation_id))
        return True

    def prepare_undo(self, creation: TextArtifactRequest, *, grant_id: str, context: HostSession,
                     request_id: str, idempotency_key: str) -> ArtifactUndoRequest:
        if type(creation) is not TextArtifactRequest:
            raise FileBoundaryError('typed_creation_request_required')
        self._grant(grant_id, creation, context)
        row = self.conn.execute('SELECT operation_id FROM tendril_prototype_attempts WHERE fingerprint=?',
                                (creation.fingerprint(self.scope_id),)).fetchone()
        if row is None:
            raise FileBoundaryError('recorded_creation_required')
        details = self._creation(row[0])
        if details[5] is None or details[6] not in {'verified', 'reconciled'}:
            raise FileBoundaryError('original_verified_baseline_required')
        return ArtifactUndoRequest(request_id, idempotency_key, row[0], details[1], details[2], details[3],
                                   hashlib.sha256(details[5].encode()).hexdigest())

    def _undo(self, request: ArtifactUndoRequest, operation_id: str):
        row = self._creation(request.creation_operation_id)
        if row[6] not in {'verified', 'reconciled'} or row[5] is None:
            raise FileBoundaryError('original_verified_baseline_required')
        expected = FileSnapshot.from_json(row[5])
        with self.workspace.open_file(request.target, delete=True) as file:
            before = file.snapshot()
            if before != expected:
                raise FileBoundaryError('file_identity_or_metadata_changed')
            raw = file.read()
            if file.snapshot() != before or len(raw) != request.byte_count or hashlib.sha256(raw).hexdigest() != request.content_sha256:
                raise FileBoundaryError('file_content_or_metadata_changed')
            with self._transaction():
                self.conn.execute('''INSERT INTO tendril_file_undos
                    (operation_id,creation_operation_id,expected_identity) VALUES(?,?,?)''',
                    (operation_id, request.creation_operation_id, expected.to_json()))
            file.mark_deleted()
        with self._transaction():
            self.conn.execute('UPDATE tendril_file_undos SET disposition_recorded=1 WHERE operation_id=?', (operation_id,))

    def _observe_undo(self, request: ArtifactUndoRequest, operation_id: str) -> bool:
        row = self.conn.execute('''SELECT creation_operation_id,expected_identity,disposition_recorded
            FROM tendril_file_undos WHERE operation_id=?''', (operation_id,)).fetchone()
        if row is None or row[0] != request.creation_operation_id:
            raise FileBoundaryError('recorded_undo_intent_required')
        # If deletion returned but the DB update was lost, missing/replaced target
        # is evidence of absence, not proof that this undo performed the deletion.
        if not row[2]:
            raise FileBoundaryError('undo_disposition_outcome_uncertain')
        try:
            with self.workspace.open_file(request.target) as file:
                if file.snapshot().same_object(FileSnapshot.from_json(row[1])):
                    raise FileBoundaryError('original_file_still_present')
                # A replacement is left unread and untouched.
        except FileBoundaryError as error:
            if str(error) != 'target_missing':
                raise
        with self._transaction():
            self.conn.execute("UPDATE tendril_file_creations SET state='undone' WHERE operation_id=?",
                              (request.creation_operation_id,))
        return True

    def _observe_file(self, request, operation_id: str, *, recovering: bool) -> bool:
        if type(request) is ArtifactUndoRequest:
            return self._observe_undo(request, operation_id)
        return self._read_creation(request, operation_id, recovering=recovering)

    def reconcile(self, request, *, grant_id: str, context: HostSession) -> dict[str, Any]:
        # Fresh review may inspect the same original request after restart. It
        # cannot rebind its consumed key to a new grant for dispatch/re-execution.
        self._grant(grant_id, request, context)
        row = self.conn.execute('SELECT operation_id,fingerprint,state FROM tendril_prototype_attempts WHERE idempotency_key=?',
                                (request.idempotency_key,)).fetchone()
        if row is None or row[1] != request.fingerprint(self.scope_id):
            raise FileBoundaryError('matching_attempt_required')
        operation_id, state, verified_at, failure = row[0], 'effect_unverified', None, ''
        try:
            if self._observe_file(request, operation_id, recovering=True):
                state, verified_at = self._verified_state(request), self._now()
                if type(request) is TextArtifactRequest and self._creation(operation_id)[5] is None:
                    # Observed matching bytes after a gap do not prove who
                    # completed them, nor authorize removal of intervening work.
                    state = 'isolated_file_result_reconciled'
        except FileBoundaryError as error:
            failure = _failure_code(error)
        with self._transaction():
            self.conn.execute('''INSERT INTO tendril_file_observations
                (operation_id,failure_code,reconciliation_grant,reconciled_at,reconciliation_state) VALUES(?,?,?,?,?)
                ON CONFLICT(operation_id) DO UPDATE SET failure_code=excluded.failure_code,
                reconciliation_grant=excluded.reconciliation_grant,reconciled_at=excluded.reconciled_at,
                reconciliation_state=excluded.reconciliation_state''',
                (operation_id, failure, grant_id, self._now(), state))
            # Historical successful effects do not become unperformed because
            # the user later edits/removes a file. Current observation is separate.
            if row[2] in {'admitted', 'outcome_uncertain', 'effect_unverified'}:
                self.conn.execute('UPDATE tendril_prototype_attempts SET state=?,verified_at=? WHERE operation_id=?',
                                  (state, verified_at, operation_id))
        result = self._receipt(request.idempotency_key, replayed=True)
        return {**result, 'reconciliation_performed': True, 'acting_method_called': False,
                'reconciliation_state': state, 'reconciliation_failure_code': failure}

    def _receipt(self, key, *, replayed):
        result = super()._receipt(key, replayed=replayed)
        creation = self.conn.execute('SELECT baseline,state FROM tendril_file_creations WHERE operation_id=?',
                                     (result['operation_id'],)).fetchone()
        note = self.conn.execute('SELECT failure_code FROM tendril_file_observations WHERE operation_id=?',
                                 (result['operation_id'],)).fetchone()
        return {**result, 'isolated_file_creation_verified': result['state'] == 'isolated_file_creation_verified',
                'isolated_file_result_reconciled': result['state'] == 'isolated_file_result_reconciled',
                'isolated_file_undo_verified': result['state'] == 'isolated_file_undo_verified',
                'undo_eligible_baseline_recorded': bool(creation and creation[0] and creation[1] != 'undone'),
                'automatic_undo_supported': False, 'explicit_exact_undo_supported': True,
                'file_failure_code': (note[0] if note[0] in FILE_FAILURE_CODES or not note[0] else 'file_status_unavailable') if note else ''}
