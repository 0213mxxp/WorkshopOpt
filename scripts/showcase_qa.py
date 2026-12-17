"""Check the portable file with networking disabled at desktop and phone widths."""
import csv
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with (ROOT/'outputs/reroute/comparison.csv').open(encoding='utf-8-sig') as f:
        rows = list(csv.DictReader(f))
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1260, 'height': 1040}, offline=True)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto((ROOT/'WorkshopOpt.html').as_uri())
        assert len(rows) == page.locator('nav button').count() == 4
        for width in (1260, 390):
            page.set_viewport_size({'width': width, 'height': 1040})
            for index, row in enumerate(rows):
                page.locator('nav button').nth(index).click()
                assert page.locator('svg line').count() == 59
                assert page.locator('svg rect').count() == 12
                assert page.locator('#score').inner_text().startswith(str(int(float(row['excess_tasks']))))
                assert page.locator('#distance').inner_text() == f"{float(row['distance']):,.0f}"
                assert page.locator('#peak').inner_text() == f"{float(row['max_utilization']):.1%}"
                assert page.locator('#count').inner_text() == row['overloaded_edges'] + ' 条'
                assert not page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
                # A horizontal SVG line has zero box height but a visible stroke.
                box = page.locator('svg line').nth(4).bounding_box()
                page.mouse.click(box['x'] + box['width']/2, box['y'])
                assert 'H0_4' in page.locator('#detail').inner_text(), (width, index, box, page.locator('#detail').inner_text())
            for seed, threshold in [(1003, 5), (1008, 7), (1014, 11)]:
                page.locator('#seed').select_option(str(seed))
                slider = page.locator('#add')
                assert slider.input_value() == str(threshold)
                slider.press('ArrowLeft')
                assert '无可行路线' in page.locator('#outcome').inner_text()
                slider.press('ArrowRight')
                assert '存在可行路线' in page.locator('#outcome').inner_text()
                assert page.locator('#loads meter').count() == 4
                assert not page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
            page.locator('summary').click()
            assert page.locator('#routes p').count() == 11
            assert not page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
            page.locator('summary').click()
            if width == 1260:
                page.mouse.move(5, 5)
                page.screenshot(path=str(ROOT/'outputs/ui/15-showcase.png'), full_page=True)
            else:
                page.locator('#joint').screenshot(path=str(ROOT/'outputs/ui/16-joint-mobile.png'))
        assert not errors, errors
        browser.close()
    print('Offline comparison passed at 1260 and 390px.')


if __name__ == '__main__':
    main()
