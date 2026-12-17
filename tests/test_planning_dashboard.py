from pathlib import Path
from streamlit.testing.v1 import AppTest

APP=str(Path(__file__).resolve().parents[1]/'app.py')


def test_planning_ui_locks_zero_moves_and_invalidates_on_config_change():
    app=AppTest.from_file(APP,default_timeout=30).run()
    assert not app.exception
    assert any(tab.label=='场景重规划' for tab in app.tabs)
    app.multiselect(key='plan_locks').set_value(['M01']).run()
    app.slider(key='plan_limit').set_value(0).run()
    app.select_slider(key='plan_budget').set_value(100).run()
    app.button(key='plan_run').click().run()
    assert not app.exception
    saved=app.session_state['planning_result']
    result=saved['result']
    assert all(tuple(row['order'])==result.baseline.genome.order for row in result.history)
    assert saved['bundle'].startswith(b'PK')
    app.number_input(key='plan_seed').set_value(19).run()
    assert not app.exception
    assert 'planning_result' not in app.session_state


def test_planning_result_invalidated_when_source_changes():
    app=AppTest.from_file(APP,default_timeout=30).run()
    app.select_slider(key='plan_budget').set_value(100).run()
    app.button(key='plan_run').click().run()
    assert 'planning_result' in app.session_state
    app.selectbox(key='machine_count').select(6).run()
    assert not app.exception
    assert 'planning_result' not in app.session_state
