from pathlib import Path

from streamlit.testing.v1 import AppTest

from test_reroute import detour
from workshop_opt.cli import main
from workshop_opt.io import scenario_zip
from workshop_opt.reroute_artifacts import verify_reroute

ROOT = Path(__file__).resolve().parents[1]


def test_cli_roundtrip_and_refuses_overwrite(tmp_path):
    source, dest = tmp_path / 'input.zip', tmp_path / 'plan.zip'
    source.write_bytes(scenario_zip(detour()))
    args = ['reroute', '--input', str(source), '--out', str(dest)]
    assert main(args) == 0
    assert main(['verify-reroute', str(dest)]) == 0
    assert verify_reroute(dest)['status'] == 'capacity_met'
    original = dest.read_bytes()
    assert main(args) == 2
    assert dest.read_bytes() == original


def test_cli_uses_verified_replanning_result(tmp_path):
    dest = tmp_path / 'plan.zip'
    assert main(['reroute', '--run', str(ROOT / 'outputs/replanning-demo'), '--budget', '12', '--out', str(dest)]) == 0
    assert verify_reroute(dest)['attempts'] <= 12


def test_workbench_download_replays_and_budget_and_scenario_invalidate_state():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=30).run()
    key = 'analysis_reroute_result'
    app.button(key='analysis_reroute_run').click().run()
    assert not app.exception
    token, report, raw = app.session_state[key]
    assert verify_reroute(raw)['status'] == report.status
    assert report.best.genome == report.baseline.genome
    app.select_slider(key='analysis_reroute_budget').set_value(10).run()
    assert key not in app.session_state
    app.button(key='analysis_reroute_run').click().run()
    assert key in app.session_state
    app.selectbox(key='machine_count').select(6).run()
    assert not app.exception and key not in app.session_state


def test_plan_page_can_reroute_both_layouts_without_replacing_plan():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=30).run()
    app.select_slider(key='plan_budget').set_value(100).run()
    app.button(key='plan_run').click().run()
    saved = app.session_state['planning_result']['result']
    app.button(key='plan_reroute_run').click().run()
    assert not app.exception
    assert app.session_state['plan_reroute_result'][1].baseline.genome.order == saved.baseline.genome.order
    app.radio(key='plan_reroute_layout').set_value('受限重规划布局').run()
    assert 'plan_reroute_result' not in app.session_state or saved.best.genome == saved.baseline.genome
    app.button(key='plan_reroute_run').click().run()
    assert not app.exception
    assert app.session_state['plan_reroute_result'][1].best.genome == saved.best.genome
    assert app.session_state['planning_result']['result'] == saved
