from pathlib import Path
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1]/"app.py")


def test_dashboard_solve_and_scenario_change_clear_old_result():
    app = AppTest.from_file(APP,default_timeout=30).run()
    assert not app.exception
    assert "result" not in app.session_state
    next(button for button in app.button if button.label=="运行优化").click().run()
    assert not app.exception
    assert app.session_state["result"].evaluations == 500
    assert len(app.session_state["result"].pareto) >= 1
    app.selectbox(key="machine_count").select(6).run()
    assert not app.exception
    assert "result" not in app.session_state



def metric_value(app,label):
    return next(item.value for item in app.metric if item.label==label)


def test_pressure_projection_tracks_pareto_selection_and_resets_for_new_scenario():
    app=AppTest.from_file(APP,default_timeout=30).run()
    assert not app.exception
    assert any(tab.label=="瓶颈与压力" for tab in app.tabs)
    next(button for button in app.button if button.label=="运行优化").click().run()
    assert not app.exception
    app.slider(key="analysis_demand").set_value(1.5).run()
    result=app.session_state["result"]
    assert metric_value(app,"固定路径预测压力")==f"{result.best.pressure*2.25:.2f}"
    app.selectbox(key="solution_choice").select(len(result.pareto)).run()
    selected=result.pareto[-1]
    assert metric_value(app,"固定路径预测压力")==f"{selected.pressure*2.25:.2f}"
    app.selectbox(key="machine_count").select(6).run()
    assert not app.exception
    assert app.slider(key="analysis_demand").value==1.0
    assert app.slider(key="analysis_capacity").value==1.0
    assert "result" not in app.session_state


def test_contributor_choice_is_cleared_when_solution_changes():
    app=AppTest.from_file(APP,default_timeout=30).run()
    next(button for button in app.button if button.label=="运行优化").click().run()
    assert not app.exception
    edge=app.selectbox(key="bottleneck_edge")
    assert edge.value is not None
    route=app.selectbox(key="bottleneck_route")
    if len(route.options)>1:
        from workshop_opt.analysis import SolutionAnalysis
        from workshop_opt.scenarios import generate_scenario
        current=app.session_state["result"]
        contributor=SolutionAnalysis(generate_scenario(12,True,42),current.best).contributors(edge.value)[0]
        route.select(contributor.route_index).run()
    current=app.session_state["result"]
    alternative=next(i+1 for i,ev in enumerate(current.pareto) if ev.genome!=current.best.genome)
    app.selectbox(key="solution_choice").select(alternative).run()
    assert not app.exception
    assert app.selectbox(key="bottleneck_route").value is None
