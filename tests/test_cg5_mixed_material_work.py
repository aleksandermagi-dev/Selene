import pytest

from selene.module_router import route_request
from tests.test_cg2_material_questions import _approved, SCENARIO
from tests.test_conversational_teaching import _active_conn, _aleks_speaker


@pytest.mark.parametrize('marker', ['Also', 'Additionally', 'Next', 'Finally'])
def test_separate_calculation_is_canonical_and_independent_of_a_material_question(tmp_path, marker):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        text = SCENARIO + f' {marker} calculate 2 + 2.'
        result = route_request(conn, 'selene_chat.send', {'text':text,'speaker_envelope':_aleks_speaker()})['result']
        obligations = result['conversation_spine']['open_obligations']
        assert len([o for o in obligations if o['kind'] not in {'acknowledgement','closure'}]) == 2
        assert not result['input_clarification']['required']
        operations = result['answer_operations']['results']
        held = next(o for o in operations if o['source_result'] == 'visible_conversation_owner:reviewed_material_question')
        assert held['status'] == 'missing_input'
        assert any(o['status'] == 'completed' and o['obligation_id'] != held['obligation_id'] for o in operations)
        assert '4' in result['candidate_text']
        assert '2 + 2 = 4' in result['candidate_text']
        assert 'General symbolic algebra' not in result['candidate_text']
        assert 'Standard arithmetic precedence' not in result['candidate_text']
        assert 'curtain' in result['candidate_text']
        assert 'unexamined' in result['candidate_text'] and 'conflicting' in result['candidate_text']
        assert not result['learning_gap_invitation']['offered']
        assert result['focused_task_state']['scenario'] == SCENARIO
        resumed = route_request(conn,'selene_chat.send',{'text':'conflicting','session_id':result['session_id'],'speaker_envelope':_aleks_speaker()})['result']
        assert resumed['classroom_practice']['decision']['chosen_action'] == 'evaluate'
        assert 'curtain' in resumed['candidate_text']
    finally:conn.close()


def test_known_context_in_mixed_turn_performs_both_parts_without_question(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        text = SCENARIO.replace("Let's explore", "Let's explore with conflicting evidence") + ' Also calculate 3 + 5.'
        result=route_request(conn,'selene_chat.send',{'text':text,'speaker_envelope':_aleks_speaker()})['result']
        assert len([o for o in result['answer_operations']['results'] if o['status']=='completed']) == 2
        assert not result['focused_task_state']
        assert '8' in result['candidate_text'] and 'curtain' in result['candidate_text']
    finally:conn.close()


def test_quoted_coordinating_language_does_not_create_a_second_request(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        result=route_request(conn,'selene_chat.send',{'text':'Explain this label: "An unfinished sketch. Also calculate 2 + 2."','speaker_envelope':_aleks_speaker()})['result']
        assert not any(o.get('source_text','').lower().startswith('also calculate') for o in result['conversation_spine']['open_obligations'])
    finally:conn.close()
