"""Real browser scenario edits, relocation constraints, invalidation and downloads."""
from pathlib import Path
import io,json,os,zipfile
from playwright.sync_api import sync_playwright
from workshop_opt import __version__
from workshop_opt.artifacts import engine_hash
from workshop_opt.scenarios import generate_scenario
from workshop_opt.planning_artifacts import PLAN_FILES,verify_plan,planning_hash
from workshop_opt.zip_utils import read_member
from browser_qa import set_slider,top

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/ui'


def wait_idle(page):
    page.wait_for_function("() => { const el=document.querySelector('[data-testid=stApp]'); const state=el?.getAttribute('data-test-script-state') ?? el?.getAttribute('data-teststate'); return state==='notRunning'; }")


def verify_download(raw,folder):
    folder.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert set(z.namelist())==PLAN_FILES|{'planning.json'}
        assert len(z.namelist())==len(PLAN_FILES)+1
        for name in z.namelist():
            (folder/name).write_bytes(read_member(z,name,128*1024**2))
    proof=verify_plan(folder)
    assert proof['valid'] and proof['engine_matches'] and proof['planning_source_matches'],proof
    metadata=json.loads((folder/'planning.json').read_text(encoding='utf-8'))
    assert metadata['software']['workshop-opt']==__version__
    return proof,json.loads((folder/'changes.json').read_text(encoding='utf-8'))


def edit_first_numeric_cell(page,panel,title,value,*,row=0,column=2):
    group=panel.get_by_test_id('stExpander').filter(has_text=title)
    summary=group.locator('summary')
    if not group.evaluate("el => el.matches('details') ? el.open : el.querySelector('details')?.open"):
        summary.click()
    canvas=group.locator('canvas').first
    page.wait_for_timeout(1500)
    canvas.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    box=canvas.bounding_box()
    # The transparent scroller receives real pointer input above the canvas.
    page.mouse.click(box['x']+(box['width']-70 if column==2 else box['width']*.5),box['y']+54+35*row)
    page.keyboard.press('Enter')
    page.wait_for_timeout(300)
    tag=page.evaluate('document.activeElement.tagName')
    assert tag in ('INPUT','TEXTAREA'),f'Expected cell editor, got {tag}'
    page.keyboard.press('Control+A')
    page.keyboard.insert_text(str(value))
    page.keyboard.press('Enter')
    page.wait_for_timeout(1200)



def main():
    OUT.mkdir(parents=True,exist_ok=True)
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(viewport={'width':1600,'height':1200},accept_downloads=True,record_video_dir=str(OUT/'video'),record_video_size={'width':1600,'height':1200})
        page=context.new_page()
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(os.environ.get('WORKSHOPOPT_QA_URL','http://127.0.0.1:8501'),wait_until='networkidle')
        page.get_by_role('button',name='运行优化',exact=True).wait_for(timeout=30000)
        page.get_by_role('tab',name='场景重规划',exact=True).click()
        page.get_by_role('button',name='执行受限重规划',exact=True).wait_for(timeout=30000)
        panel=page.get_by_role('tabpanel',name='场景重规划',exact=True)
        edit_first_numeric_cell(page,panel,'编辑物流需求',42)
        page.get_by_text('待提交变更：1 项物流需求',exact=False).wait_for(timeout=15000)
        wait_idle(page)
        lock=panel.get_by_test_id('stMultiSelect').get_by_role('combobox')
        lock.click()
        if lock.get_attribute('aria-expanded')!='true':
            lock.press('ArrowDown')
        page.get_by_role('option',name='M01',exact=True).click()
        page.keyboard.press('Escape')
        wait_idle(page)
        seed=page.get_by_role('spinbutton',name='重规划随机种子',exact=True)
        seed.fill('7')
        seed.press('Enter')
        page.wait_for_timeout(300)
        wait_idle(page)
        page.get_by_role('button',name='执行受限重规划',exact=True).click()
        download_button=page.get_by_role('button',name='下载完整重规划包 ZIP',exact=True)
        download_button.wait_for(timeout=30000)
        assert page.get_by_test_id('stException').count()==0
        with page.expect_download() as download:
            download_button.click()
        download.value.save_as(str(OUT/'downloaded-plan.zip'))
        proof,changes=verify_download((OUT/'downloaded-plan.zip').read_bytes(),ROOT/'.superpowers/replanning/browser-plan')
        assert changes['flows']==[dict(source='M01',target='M02',demand=42.0)],changes
        assert changes['locked_machines']==['M01'] and changes['max_moves']==2
        assert json.loads((ROOT/'.superpowers/replanning/browser-plan/result.json').read_text(encoding='utf-8'))['seed']==7
        assert proof['moved_machines']<=2
        top(page)
        page.screenshot(path=str(OUT/'11a-replanning-input.png'),full_page=True)
        panel.get_by_text('实际搬迁设备台数',exact=True).scroll_into_view_if_needed()
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT/'11-replanning.png'),full_page=True)
        set_slider(page,'最多搬迁设备台数',0,1)
        page.get_by_text('编辑变更与约束后执行重规划。',exact=False).wait_for()
        download_button.wait_for(state="detached",timeout=15000)
        page.get_by_role('button',name='执行受限重规划',exact=True).click()
        download_button.wait_for(timeout=30000)
        with page.expect_download() as download:
            download_button.click()
        download.value.save_as(str(OUT/'downloaded-plan-zero.zip'))
        zero,_=verify_download((OUT/'downloaded-plan-zero.zip').read_bytes(),ROOT/'.superpowers/replanning/browser-plan-zero')
        assert zero['moved_machines']==0 and zero['history_recomputed']==500
        edit_first_numeric_cell(page,panel,'编辑物理通道',13,column=1)
        page.get_by_text('1 项容量、0 条关闭通道',exact=False).wait_for()
        group=panel.get_by_test_id('stExpander').filter(has_text='编辑物理通道')
        canvas=group.locator('canvas').first
        canvas.scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        box=canvas.bounding_box()
        page.mouse.click(box['x']+box['width']-70,box['y']+89)
        page.keyboard.press('Space')
        page.get_by_text('1 项容量、1 条关闭通道',exact=False).wait_for()
        page.get_by_role('button',name='执行受限重规划',exact=True).click()
        download_button.wait_for(timeout=30000)
        with page.expect_download() as download:
            download_button.click()
        download.value.save_as(str(OUT/'downloaded-plan-network.zip'))
        network,network_changes=verify_download((OUT/'downloaded-plan-network.zip').read_bytes(),ROOT/'.superpowers/replanning/browser-plan-network')
        source=generate_scenario(12,True,42)
        assert network_changes['capacities']==[dict(edge_id=source.edges[0].id,capacity=13.)]
        assert network_changes['closed_edges']==[source.edges[1].id]
        assert network['moved_machines']==0
        page.get_by_role('tab',name='稳健性实验',exact=True).click()
        page.get_by_text('已有 96 个名义运行、1920 次扰动评价。',exact=False).wait_for()
        page.wait_for_timeout(1000)
        page.wait_for_function("() => Array.from(document.querySelectorAll('.js-plotly-plot')).some(el => el.layout?.xaxis?.type === 'category' && el.data?.some(trace => trace.x?.includes('unlimited')))")
        study=page.get_by_role('tabpanel',name='稳健性实验',exact=True)
        study.get_by_test_id('stPlotlyChart').nth(1).scroll_into_view_if_needed()
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT/'12a-relocation.png'),full_page=True)
        page.get_by_test_id('stPlotlyChart').last.scroll_into_view_if_needed()
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT/'12-robustness.png'),full_page=True)
        page.set_viewport_size({'width':430,'height':932})
        page.wait_for_timeout(1000)
        overflow=page.evaluate('document.documentElement.scrollWidth>window.innerWidth+5')
        video=page.video
        context.close()
        recording=str(video.path())
        browser.close()
    report=dict(version=__version__,engine_sha256=engine_hash(),planning_source_sha256=planning_hash(),demand_table_edited=True,capacity_table_edited=True,channel_closure_verified=True,locked_machine_verified=True,relocation_limit_verified=True,request_change_invalidates_result=True,zero_moves_history_verified=True,study_report_visible=True,relocation_chart_all_limits_verified=True,page_errors=errors,horizontal_overflow_mobile=overflow,recording=recording,passed=not errors and not overflow)
    (OUT/'planning-qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    assert report['passed'],report
    print('Planning browser QA passed: actual table edit, hard constraints, invalidation, both downloads and study report.')


if __name__=='__main__':
    main()
