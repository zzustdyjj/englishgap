import pytest
from test_flow import client  # configure isolated mock storage before app imports
from app.tutor.controls import TOOL, validate_control


def test_exposed_actions_are_only_playback_and_preferences():
    fields=TOOL['parameters']['properties']['steps']['items']['properties']
    assert fields['kind']['enum']==['replay','update_preference']
    assert not {'text','seconds','practice'} & fields.keys()


@pytest.mark.parametrize('kind',['redemonstrate','explain','rephrase','pause','wait'])
def test_retired_action_is_rejected_before_execution(kind):
    with pytest.raises(ValueError,match='not available'):
        validate_control(None,{'steps':[{'kind':kind}]},None)
