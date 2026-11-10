from types import SimpleNamespace


def make_plan():
    from app.tutor.planner import PlanDraft
    return SimpleNamespace(id='plan',request_id='turn',sentence_ids=['audio1'],
        draft=PlanDraft.model_validate({'steps':[{'kind':'replay','repeat':2},{'kind':'wait'}]}))


def test_wait_follows_actual_playback_and_duplicate_ack_ignored():
    from app.tutor.execution import ExecutionState
    state=ExecutionState(make_plan())
    first=state.next_command()
    assert first['kind']=='replay' and state.status=='running'
    assert state.next_command()==first
    assert not state.ack('wrong',0,'ended')
    assert state.ack(first['step_id'],0,'ended')
    second=state.next_command()
    assert second['step_id']!=first['step_id']
    assert not state.ack(first['step_id'],0,'ended')
    assert state.ack(second['step_id'],0,'ended')
    assert state.next_command()['kind']=='wait' and state.status=='waiting'


def test_cancel_and_failed_playback_never_advance():
    from app.tutor.execution import ExecutionState
    state=ExecutionState(make_plan());first=state.next_command();state.cancel()
    assert state.status=='cancelled'
    assert not state.ack(first['step_id'],0,'ended')
    assert state.next_command() is None
    state=ExecutionState(make_plan());first=state.next_command()
    assert state.ack(first['step_id'],0,'failed')
    assert state.status=='failed' and state.next_command() is None
