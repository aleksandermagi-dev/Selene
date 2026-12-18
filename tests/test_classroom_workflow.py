import json
from copy import deepcopy
import pytest

from selene.classroom import (preview_classroom_chat_source, start_classroom_from_chat,
    update_classroom, prepare_classroom_review, approve_classroom, send_classroom_turn)
from tests.test_classroom import _prepare, _payload, LESSON
from tests.test_conversational_teaching import _active_conn
from selene.module_router import route_request


def test_pending_edit_invalidates_all_dependent_stages_and_keeps_actual_history(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        prepared = prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        concept_id = prepared["item"]["concept_id"]
        revised = deepcopy(LESSON)
        revised["why"] += "; preserve room for later revisiting"
        with pytest.raises(ValueError, match="Explain why"):
            update_classroom(conn, _payload(cid, lesson=revised))
        changed = update_classroom(conn, _payload(cid, lesson=revised, revision_reason="The scope needs an explicit revisiting condition."))
        assert changed["item"]["concept_id"] == concept_id
        assert "reconstruction" not in changed["item"]["evidence"]
        stages = changed["lifecycle"]["item"]
        assert all(stages[k+"_status"] == "not_started" for k in ["acquire", "integrate", "express"])
        assert conn.execute("SELECT COUNT(*) FROM selene_teaching_lifecycle_runs WHERE concept_id=? AND stage='source_revision'", (concept_id,)).fetchone()[0] == 1
        with pytest.raises(ValueError): approve_classroom(conn, _payload(cid, aleks_approved=True))
        send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain the revised distinction."))
        send_classroom_turn(conn, _payload(cid, action="apply", text="Let's explore: stored snow rises when the collector opens."))
        send_classroom_turn(conn, _payload(cid, action="apply", text="Please evaluate: stored snow rises when the collector opens."))
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        approve_classroom(conn, _payload(cid, aleks_approved=True))
        with pytest.raises(ValueError, match="unretained"):
            update_classroom(conn, _payload(cid, lesson=LESSON, revision_reason="Try to overwrite an approved source."))
    finally: conn.close()


def test_selected_chat_preview_is_pure_stale_checked_and_not_learner_evidence(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        sid = conn.execute("INSERT INTO selene_chat_sessions(title,source_mode) VALUES('Example','selene_supervised_speech')").lastrowid
        mid = conn.execute("INSERT INTO selene_chat_messages(session_id,role,content,payload_json) VALUES(?,'user','An unfinished thought to discuss.','{}')", (sid,)).lastrowid
        values = _payload(session_id=sid, message_ids=[mid])
        before = conn.total_changes
        preview = preview_classroom_chat_source(conn, values)
        assert conn.total_changes == before
        assert conn.execute("SELECT COUNT(*) FROM selene_classroom_sessions").fetchone()[0] == 0
        opened = start_classroom_from_chat(conn, {**values, "preview_fingerprint": preview["fingerprint"]})
        assert opened["chat_origin"]["messages"][0]["id"] == mid
        assert opened["messages"] == []
        assert opened["item"]["evidence"] == {}
        repeat = start_classroom_from_chat(conn, {**values, "preview_fingerprint": preview["fingerprint"]})
        assert repeat["item"]["id"] == opened["item"]["id"]
        conn.execute("UPDATE selene_chat_messages SET content='A corrected source.' WHERE id=?", (mid,));conn.commit()
        with pytest.raises(ValueError, match="Preview"):
            start_classroom_from_chat(conn, {**values, "preview_fingerprint": preview["fingerprint"]})
        other = conn.execute("INSERT INTO selene_chat_sessions(title,source_mode) VALUES('Other','selene_supervised_speech')").lastrowid
        with pytest.raises(ValueError, match="belong"):
            preview_classroom_chat_source(conn, _payload(session_id=other, message_ids=[mid]))
    finally: conn.close()


def test_chat_source_rejects_diagnostics_guest_authority_and_foreign_message(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        sid = conn.execute("INSERT INTO selene_chat_sessions(title,source_mode) VALUES('QA','selene_supervised_qa')").lastrowid
        mid = conn.execute("INSERT INTO selene_chat_messages(session_id,role,content,payload_json) VALUES(?,'user','Diagnostic fixture.','{}')", (sid,)).lastrowid
        with pytest.raises(ValueError, match="ordinary local"):
            preview_classroom_chat_source(conn, _payload(session_id=sid, message_ids=[mid]))
        with pytest.raises(ValueError, match="local desktop"):
            preview_classroom_chat_source(conn, {"session_id":sid,"message_ids":[mid],"speaker_envelope":{"claimed_speaker":"guest","channel":"browser"}})
        conn.execute("UPDATE selene_chat_sessions SET source_mode='selene_supervised_speech' WHERE id=?", (sid,))
        conn.execute("UPDATE selene_chat_messages SET payload_json=? WHERE id=?", (json.dumps({"speaker_envelope":{"diagnostic":True}}),mid));conn.commit()
        with pytest.raises(ValueError, match="Diagnostic"):
            preview_classroom_chat_source(conn, _payload(session_id=sid, message_ids=[mid]))
        with pytest.raises(ValueError):
            route_request(conn, 'classroom.chat.open', _payload(session_id=sid, message_ids=[mid,mid]))
    finally: conn.close()
