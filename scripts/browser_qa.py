"""Real Chromium end-to-end QA, screenshots, download and silent recording."""
import json
import os
import math
import zipfile
from dataclasses import replace
from workshop_opt.scenarios import generate_scenario
from workshop_opt.io import scenario_zip
from workshop_opt import __version__
from workshop_opt.artifacts import engine_hash
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"outputs"/"ui"
OUT.mkdir(parents=True,exist_ok=True)


def top(page):
    page.evaluate("document.querySelectorAll('[data-testid=stMain], [data-testid=stSidebarContent]').forEach(e => e.scrollTo(0,0))")


def slider_value(slider):
    # Streamlit 1.58 uses aria-valuenow; 1.67 uses a native range input.
    return float(slider.evaluate("el => el.getAttribute('aria-valuenow') ?? el.value"))


def set_slider(page,label,target,step):
    slider=page.get_by_test_id("stSlider").filter(has_text=label).get_by_role("slider")
    # Read the acknowledged value after each small batch; rerenders may coalesce
    # rapid key events. Never inject widget state or bypass the real control.
    for attempt in range(5):
        current=slider_value(slider)
        if math.isclose(current,target,abs_tol=1e-8):
            return
        presses=max(1,round(abs(target-current)/step))
        key="ArrowRight" if target>current else "ArrowLeft"
        for _ in range(min(presses,10)):
            slider.press(key)
            page.wait_for_timeout(120)
        page.wait_for_timeout(800)
    current=slider_value(slider)
    if not math.isclose(current,target,abs_tol=1e-8):
        raise AssertionError(f"Slider {label}: expected {target}, observed {current}")

def main():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width":1600,"height":1250},device_scale_factor=1,record_video_dir=str(OUT/"video"),record_video_size={"width":1600,"height":1250},accept_downloads=True)
        page = context.new_page()
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(15000)
        page.goto(os.environ.get("WORKSHOPOPT_QA_URL","http://127.0.0.1:8501"),wait_until="networkidle")
        page.get_by_role("heading",name="车间布局与物流优化工作台").wait_for(timeout=30000)
        page.locator(".js-plotly-plot").first.wait_for()
        top(page)
        page.screenshot(path=str(OUT/"01-initial.png"),full_page=True)
        page.wait_for_timeout(1500)
        page.get_by_role("button",name="运行优化",exact=True).click()
        page.get_by_role("combobox",name="查看优化方案").wait_for(timeout=30000)
        page.locator("[data-testid='stSpinner']").wait_for(state="detached",timeout=30000)
        assert page.locator("[data-testid='stException']").count() == 0
        top(page)
        page.screenshot(path=str(OUT/"02-optimized.png"),full_page=True)
        page.wait_for_timeout(2000)
        # Switch to one discovered Pareto solution, then highlight an actual route.
        page.get_by_role("combobox",name="查看优化方案").click()
        page.get_by_role("option").filter(has_text="Pareto 1").click()
        page.get_by_role("combobox",name="高亮物流任务").click()
        page.get_by_role("option").filter(has_text="M").nth(1).click()
        page.wait_for_timeout(1000)
        top(page)
        page.screenshot(path=str(OUT/"03-route.png"),full_page=True)
        page.get_by_role("tab",name="Pareto 与收敛",exact=True).click()
        page.wait_for_timeout(1500)
        top(page)
        page.screenshot(path=str(OUT/"04-pareto.png"),full_page=True)
        page.get_by_role("tab",name="瓶颈与压力",exact=True).click()
        page.get_by_role("combobox",name="查看物理通道").wait_for()
        page.get_by_role("combobox",name="高亮该通道的贡献任务").click()
        page.get_by_role("option").filter(has_text="M").first.click()
        page.wait_for_function("""() => Array.from(document.querySelectorAll('.js-plotly-plot')).some(p => (p.data || []).some(t => String(t.line?.color).toLowerCase() === '#7456a4') && (p.data || []).some(t => String(t.line?.color).toLowerCase() === '#d48735' && t.mode === 'lines+markers'))""",timeout=30000)
        top(page)
        page.screenshot(path=str(OUT/"08-bottleneck.png"),full_page=True)
        for label,target,step in (("需求倍率",1.5,0.05),("通道容量倍率",2.0,0.05)):
            set_slider(page,label,target,step)
        page.get_by_test_id("stSlider").filter(has_text="需求倍率").scroll_into_view_if_needed()
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT/"09-pressure.png"),full_page=True)
        with page.expect_download() as diagnostic:
            page.get_by_role("button",name="下载当前方案的瓶颈与压力分析包",exact=True).click()
        diagnostic.value.save_as(str(OUT/"downloaded-analysis.zip"))
        with zipfile.ZipFile(OUT/"downloaded-analysis.zip") as exported:
            analysis_report=json.loads(exported.read("analysis.json"))
        projection=analysis_report["projection"]
        assert analysis_report["mode"]=="fixed_routes_not_reoptimized"
        assert projection["demand_factor"]==1.5 and projection["capacity_factor"]==2
        assert math.isclose(projection["pressure"],sum(u*u for u in projection["edge_utilizations"]),rel_tol=1e-12)
        assert analysis_report["engine_sha256"]==engine_hash()
        page.get_by_role("tab",name="数据与约束",exact=True).click()
        page.wait_for_timeout(1200)
        page.get_by_role("tab",name="实验报告",exact=True).click()
        page.wait_for_timeout(1500)
        top(page)
        page.screenshot(path=str(OUT/"05-experiments.png"),full_page=True)
        page.get_by_role("tab",name="导出与复现",exact=True).click()
        with page.expect_download() as download:
            page.get_by_role("button",name="下载完整优化运行包 ZIP",exact=True).click()
        download.value.save_as(str(OUT/"downloaded-run.zip"))
        with zipfile.ZipFile(OUT/"downloaded-run.zip") as exported:
            metadata=json.loads(exported.read("metadata.json"))
            optimization_report=json.loads(exported.read("result.json"))
        assert metadata["software"]["workshop-opt"]==__version__, "Server is running stale application modules"
        assert metadata["engine_sha256"]==engine_hash(), "Server calculation engine does not match current source"
        assert analysis_report["input_sha256"]==metadata["input_sha256"]
        assert analysis_report["selected_evaluation"]["genome"]==optimization_report["pareto"][0]["genome"]
        page.wait_for_timeout(1200)
        top(page)
        page.screenshot(path=str(OUT/"06-export.png"),full_page=True)
        # The previous optimization must disappear when a different input is chosen.
        page.get_by_role("heading",name="车间布局与物流优化工作台").wait_for()
        top(page)
        page.locator("[data-testid=stSidebar]").get_by_role("combobox").first.click()
        page.get_by_role("option",name="6",exact=True).click()
        page.get_by_role("tab",name="布局与路径",exact=True).click()
        page.get_by_text("当前显示初始布局的真实计算指标。",exact=False).wait_for()
        assert page.get_by_role("combobox",name="查看优化方案").count() == 0
        page.get_by_role("tab",name="瓶颈与压力",exact=True).click()
        for label in ("需求倍率","通道容量倍率"):
            slider=page.get_by_test_id("stSlider").filter(has_text=label).get_by_role("slider")
            page.wait_for_function("el => Number(el.getAttribute('aria-valuenow') ?? el.value) === 1",arg=slider.element_handle())
        page.get_by_role("tab",name="布局与路径",exact=True).click()
        page.set_viewport_size({"width":430,"height":932})
        page.wait_for_timeout(1200)
        top(page)
        page.screenshot(path=str(OUT/"07-mobile.png"),full_page=True)
        overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 5")
        page.set_viewport_size({"width":1600,"height":1250})
        custom=replace(generate_scenario(1),edges=())
        uploader=page.locator('input[type="file"]')
        uploader.set_input_files({"name":"single-no-edges.zip","mimeType":"application/zip","buffer":scenario_zip(custom)})
        page.get_by_text("1 台设备 · 0 条物理通道",exact=True).wait_for(timeout=30000)
        assert page.get_by_test_id("stSelectbox").filter(has_text="内置设备规模").locator("input").is_disabled()
        page.get_by_role("tab",name="瓶颈与压力",exact=True).click()
        page.get_by_text("此场景没有物理通道；当前方案没有通道负载可供诊断。",exact=True).wait_for()
        assert page.locator("[data-testid='stException']").count()==0
        top(page)
        page.screenshot(path=str(OUT/"10-custom-zero.png"),full_page=True)
        uploader.set_input_files({"name":"broken.zip","mimeType":"application/zip","buffer":b"not a zip"})
        page.get_by_text("场景读取失败",exact=False).wait_for(timeout=30000)
        assert page.locator("[data-testid='stException']").count()==0
        # Clearing the native input does not remove Streamlit's uploaded record.
        # Use the same visible remove action a user would click.
        page.get_by_role("button",name="Remove broken.zip",exact=True).click()
        page.get_by_role("heading",name="车间布局与物流优化工作台").wait_for(timeout=30000)
        page.get_by_text("6 台设备 · 32 条物理通道",exact=True).wait_for(timeout=30000)
        assert page.get_by_test_id("stSelectbox").filter(has_text="内置设备规模").locator("input").is_enabled()

        video = page.video
        context.close()
        video_path = video.path()
        browser.close()
    (OUT/"qa.json").write_text(json.dumps(dict(page_errors=errors,horizontal_overflow_mobile=overflow,downloaded_bundle=True,analysis_downloaded=True,analysis_projection_checked=True,scenario_multiplier_reset=True,custom_zero_network_verified=True,invalid_upload_recovered=True,scenario_result_reset=True,recording=str(video_path),version=__version__,engine_sha256=engine_hash()),ensure_ascii=False,indent=2),encoding="utf-8")
    if errors or overflow:
        raise RuntimeError(f"Browser QA failed: errors={errors}; overflow={overflow}")
    print("Browser QA passed; screenshots, download and silent video saved.")


if __name__ == "__main__":
    main()
