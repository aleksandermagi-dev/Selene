"""One disposable owned-file walkthrough, never a resident or arbitrary-path tool.

Run from the checkout with Python; all text/actors/approvals are synthetic.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from selene.tendril_file_workbench import OwnedFileWorkbench
from selene.tendril_registry import PrototypeHost, TendrilPrototypeError, TextArtifactRequest
from selene.tendril_windows_files import OwnedWorkspace


def run_walkthrough() -> dict:
    started = time.perf_counter()
    checks = {}
    with TemporaryDirectory(prefix='selene-owned-walkthrough-') as raw:
        parent = Path(raw)
        workspace = OwnedWorkspace.create(parent)
        conn = sqlite3.connect(parent / 'synthetic.sqlite3')
        try:
            host = PrototypeHost()
            actor = host.open_session(actor='synthetic_teacher', channel='fixture_desktop', authentication_ref='fixture-auth')
            engine = OwnedFileWorkbench(conn, workspace=workspace, host=host)
            request = TextArtifactRequest('edited-artifact', 'create-edited', 'notes.md', 'Synthetic supplied text 🌙\n')
            grant = engine.approve(request, context=actor, review_ref='fixture-create-review')
            created = engine.dispatch(request, grant_id=grant, context=actor)
            path = workspace.path_for_host / request.target
            checks['actual_utf8_creation_and_readback'] = bool(created['isolated_file_creation_verified']
                and path.read_bytes() == request.content.encode('utf-8'))
            replay = engine.dispatch(request, grant_id=grant, context=actor)
            checks['replay_keeps_one_operation'] = bool(replay['replayed'] and replay['operation_id'] == created['operation_id']
                and conn.execute('SELECT count(*) FROM tendril_prototype_attempts').fetchone()[0] == 1)
            undo = engine.prepare_undo(request, grant_id=grant, context=actor, request_id='undo-edited', idempotency_key='undo-edited')
            try:
                engine.dispatch(undo, grant_id=grant, context=actor)
                checks['creation_grant_does_not_authorize_undo'] = False
            except TendrilPrototypeError as error:
                checks['creation_grant_does_not_authorize_undo'] = str(error) == 'grant_scope_mismatch'
            later = 'Synthetic later user edit; preserve this.'
            path.write_text(later, encoding='utf-8')
            undo_grant = engine.approve(undo, context=actor, review_ref='fixture-undo-review')
            held = engine.dispatch(undo, grant_id=undo_grant, context=actor)
            checks['later_user_edit_preserved'] = bool(not held['isolated_file_undo_verified']
                and path.read_text(encoding='utf-8') == later)

            clean = TextArtifactRequest('clean-artifact', 'create-clean', 'clean.txt', 'Synthetic removable artifact.')
            clean_grant = engine.approve(clean, context=actor, review_ref='clean-review')
            clean_created = engine.dispatch(clean, grant_id=clean_grant, context=actor)
            remove = engine.prepare_undo(clean, grant_id=clean_grant, context=actor,
                                          request_id='undo-clean', idempotency_key='undo-clean')
            remove_grant = engine.approve(remove, context=actor, review_ref='remove-review')
            removed = engine.dispatch(remove, grant_id=remove_grant, context=actor)
            clean_path = workspace.path_for_host / clean.target
            checks['unchanged_artifact_undo_verified'] = clean_created['isolated_file_creation_verified'] and removed['isolated_file_undo_verified'] and not clean_path.exists()
            engine.dispatch(clean, grant_id=clean_grant, context=actor)
            engine.dispatch(remove, grant_id=remove_grant, context=actor)
            checks['replay_after_undo_does_not_recreate'] = not clean_path.exists()
            checks['raw_content_not_in_audit'] = all(value not in '\n'.join(conn.iterdump())
                for value in (request.content, later, clean.content))
            binding = workspace.binding
            conn.close()
            workspace.close()

            workspace = OwnedWorkspace.reopen(binding)
            conn = sqlite3.connect(parent / 'synthetic.sqlite3')
            host = PrototypeHost()
            actor = host.open_session(actor='synthetic_teacher', channel='fixture_desktop', authentication_ref='fixture-restart-auth')
            engine = OwnedFileWorkbench(conn, workspace=workspace, host=host)
            fresh = engine.approve(request, context=actor, review_ref='fixture-reconciliation-review')
            observed = engine.reconcile(request, grant_id=fresh, context=actor)
            checks['restart_observation_preserves_history_and_current_edit'] = bool(
                observed['state'] == 'isolated_file_creation_verified'
                and observed['reconciliation_state'] == 'effect_unverified'
                and observed['acting_method_called'] is False
                and (workspace.path_for_host / request.target).read_text(encoding='utf-8') == later)
            checks['prototype_tables_only'] = all(row[0].startswith('tendril_')
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"))
            checks['four_actual_admissions'] = conn.execute('SELECT count(*) FROM tendril_prototype_attempts').fetchone()[0] == 4
            assert all(checks.values()), checks
        finally:
            conn.close()
            workspace.close()
    checks['owned_temporary_state_removed'] = not parent.exists()
    return dict(schema_version=1, kind='tendril_owned_file_walkthrough', synthetic_only=True,
                resident_state_used=False, actual_person_authentication=False, chat_connected=False,
                scope='real files in owned Windows NTFS temporary workspace only', checks=checks,
                passed=all(checks.values()), elapsed_seconds=round(time.perf_counter() - started, 4),
                source_sha256={p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (ROOT/'src/selene/tendril_registry.py', ROOT/'src/selene/tendril_windows_files.py',
                              ROOT/'src/selene/tendril_file_workbench.py', Path(__file__))})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    allowed = (ROOT / 'output/classroom').resolve()
    if output.suffix != '.json' or not output.is_relative_to(allowed):
        raise SystemExit('Output must be a JSON evidence file under output/classroom.')
    if output.exists() and json.loads(output.read_text(encoding='utf-8')).get('kind') != 'tendril_owned_file_walkthrough':
        raise SystemExit('Refusing to replace an unrelated evidence file.')
    result = run_walkthrough()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'source_sha256'}, indent=2))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
