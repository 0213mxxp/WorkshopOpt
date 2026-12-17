"""Exercise real downloads, scenario invalidation and the paired study in Chromium."""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from planning_browser_qa import wait_idle
from workshop_opt import __version__
from workshop_opt.reroute_artifacts import verify_reroute

OUT = Path(__file__).resolve().parents[1] / 'outputs/ui'


def align_below_toolbar(locator):
    locator.evaluate("""el => {
        const main = document.querySelector('[data-testid=stMain]');
        main.scrollTo(0, main.scrollTop + el.getBoundingClientRect().top - 82);
    }""")


def main():
    errors = []
    proofs = {}
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1540, 'height': 1120}, accept_downloads=True)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(os.environ.get('WORKSHOPOPT_QA_URL', 'http://127.0.0.1:8501'), wait_until='networkidle')
        tab = page.get_by_role('tab', name='瓶颈与压力', exact=True)
        tab.click()
        panel = page.get_by_role('tabpanel', name='瓶颈与压力', exact=True)
        box = panel.get_by_test_id('stExpander').filter(has_text='容量感知重路由')
        run = box.get_by_role('button', name='执行固定布局重路由')
        download = box.get_by_role('button', name='下载可复算重路由 ZIP')
        for label, expected in [('bottleneck', 'proven_infeasible'), ('normal', 'capacity_met')]:
            if label == 'normal':
                for field, value in [('内置设备规模', '20'), ('内置通道容量情景', '普通容量')]:
                    page.get_by_role('combobox', name=field).click()
                    page.get_by_role('option', name=value, exact=True).click()
                    page.wait_for_timeout(450)
                    wait_idle(page)
                tab.click()
                download.wait_for(state='detached')
            if not run.is_visible():
                box.locator('summary').click()
            run.click()
            download.wait_for()
            wait_idle(page)
            if label == 'bottleneck':
                box.get_by_text('已达到总超额量下界', exact=False).wait_for()
                align_below_toolbar(box.locator('summary'))
                page.wait_for_timeout(750)
                page.screenshot(path=str(OUT/'13-reroute.png'))
            with page.expect_download() as event:
                download.click()
            dest = OUT / f'downloaded-reroute-{label}.zip'
            event.value.save_as(str(dest))
            info = verify_reroute(dest)
            assert info['feasibility'] == expected and info['engine_matches'] and info['reroute_source_matches'], info
            assert info['changed_routes'] == (3 if label == 'bottleneck' else 2), info
            proofs[label] = info
        page.get_by_role('tab', name='稳健性实验', exact=True).click()
        study = page.get_by_role('tabpanel', name='稳健性实验', exact=True)
        heading = study.get_by_text('不搬设备，改路能缓解多少超载？', exact=True)
        page.mouse.move(10, 10)
        align_below_toolbar(heading)
        page.wait_for_function("() => Array.from(document.querySelectorAll('.js-plotly-plot')).some(el => el.data?.some(t => t.name === '尚未判定'))")
        page.wait_for_timeout(750)
        page.screenshot(path=str(OUT/'14-paired.png'))
        page.set_viewport_size({'width': 430, 'height': 932})
        page.wait_for_timeout(700)
        assert not page.evaluate('document.documentElement.scrollWidth>window.innerWidth+5')
        assert page.get_by_test_id('stException').count() == 0 and not errors, errors
        browser.close()
    result = dict(version=__version__, downloads=proofs, invalidation=True, paired_chart=True,
                  page_errors=errors, mobile_overflow=False, passed=True)
    (OUT/'reroute-qa.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(result)


if __name__ == '__main__':
    main()
