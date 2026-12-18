import pytest

from selene.module_router import route_request
from selene.classroom import reopen_classroom
from selene.interaction_handoff import resolve_focused_task_reply
from tests.test_cg2_material_questions import _approved, _lesson, SCENARIO
from tests.test_classroom import _payload
from tests.test_conversational_teaching import _active_conn, _aleks_speaker


def _send(conn, text, sid=0):
    return route_request(conn, 'selene_chat.send', {'text':text,'session_id':sid,'speaker_envelope':_aleks_speaker()})['result']


@pytest.mark.parametrize('answer', ['conflicting', 'The evidence is conflicting.', 'It is conflicting.'])
def test_short_answer_resumes_actual_original_task_and_completed_owner(tmp_path, answer):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        question = _send(conn, SCENARIO)
        reply = _send(conn, answer, question['session_id'])
        assert reply['focused_task_state']['action'] == 'resume'
        assert reply['focused_task_state']['question_message_id'] == question['assistant_message_id']
        assert reply['classroom_practice']['decision']['chosen_action'] == 'evaluate'
        assert 'curtain' in reply['candidate_text']
        assert reply['answer_operations']['results'][0]['source_result'] == 'visible_conversation_owner:reviewed_taught_inquiry'
        assert not reply['input_clarification']['required']
        assert not reply['conversational_teaching']['explicit_activation']
        assert conn.execute('SELECT COUNT(*) FROM selene_memory_candidates').fetchone()[0] == 0
    finally:conn.close()


def test_interruption_requires_named_return_and_does_not_steal_unrelated_answer(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        first = _send(conn, SCENARIO)
        sid = first['session_id']
        other = _send(conn, 'Calculate 2 + 2.', sid)
        assert other['focused_task_state']['state'] == 'suspended'
        assert '4' in other['candidate_text']
        loose = _send(conn, 'conflicting', sid)
        assert loose['focused_task_state']['action'] == 'none'
        returned = _send(conn, 'Back to the heat question: conflicting', sid)
        assert returned['focused_task_state']['action'] == 'resume'
        assert returned['classroom_practice']['decision']['chosen_action'] == 'evaluate'
        assert 'curtain' in returned['candidate_text']
    finally:conn.close()


@pytest.mark.parametrize('answer,state', [('No thanks','dismissed'), ('not now','deferred'), ("I don't know",'deferred')])
def test_refusal_and_uncertainty_do_not_repeat_question_or_teach(tmp_path, answer, state):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        first = _send(conn, SCENARIO)
        result = _send(conn, answer, first['session_id'])
        assert result['focused_task_state']['state'] == state
        assert not result['input_clarification']['required']
        assert result['classroom_practice'].get('kind') != 'material_question'
        assert not result['conversational_teaching']['explicit_activation']
        later = _send(conn, 'Back to the heat question: conflicting', first['session_id'])
        assert later['focused_task_state'].get('action', 'none') == ('resume' if state == 'deferred' else 'none')
    finally:conn.close()


def test_reopened_source_expires_question_and_cannot_resume_old_method(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        first = _send(conn, SCENARIO)
        reopen_classroom(conn, _payload(cid, lesson=_lesson(),reason='The evidence exception needs a fresh review.'))
        result = _send(conn, 'conflicting', first['session_id'])
        assert result['focused_task_state']['state'] == 'expired'
        assert not result['classroom_practice']
    finally:conn.close()


def test_question_cannot_cross_session_and_ambiguous_values_do_not_bind(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        first = _send(conn, SCENARIO)
        other = _send(conn, 'conflicting')
        assert not other['focused_task_state']
        ambiguous = _send(conn, 'supported or conflicting', first['session_id'])
        assert ambiguous['focused_task_state']['action'] == 'none'
    finally:conn.close()


def test_pending_receipt_expires_and_does_not_infer_conditional_answer():
    task = {'state':'open','missing_field':'evidence','scenario':SCENARIO,'remaining_turns':0}
    assert resolve_focused_task_reply('conflicting',task)['state'] == 'expired'
    task['remaining_turns'] = 8
    assert resolve_focused_task_reply('If it is conflicting',task)['action'] == 'none'
    assert resolve_focused_task_reply('Back to the bridge question: conflicting',{**task,'state':'suspended'})['action'] == 'none'
