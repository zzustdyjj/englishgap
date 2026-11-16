"""Check the third Saturn view on a local mock App."""

import os

from playwright.sync_api import expect, sync_playwright


base = os.environ.get('BASE', 'http://127.0.0.1:8798')
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel='msedge', headless=True)
    page = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(base, wait_until='domcontentloaded')
    page.wait_for_function("typeof openSaturn === 'function'")
    page.evaluate('openSaturn()')
    saturn = page.frame_locator('#saturn-layer iframe')
    expect(saturn.locator('body')).to_have_attribute('data-view', 'full')
    saturn.locator('#ui-toggle').tap()
    saturn.locator('#vm-constellation').tap(timeout=3000)
    expect(saturn.locator('body')).to_have_attribute('data-view', 'constellation')
    stars = saturn.frame_locator('#constellation-frame')
    expect(stars.locator('#sky')).to_be_visible()
    stars.locator('#overview-canvas').evaluate('canvas => new Promise((resolve, reject) => { let tries = 0; '
        'function paint() { const bytes = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data; '
        'if (bytes.some((value, index) => index % 4 === 3 && value)) return resolve(); '
        'if (++tries < 50) requestAnimationFrame(paint); else reject(new Error("The overview did not render")); } paint(); })')
    expect(stars.locator('figure.overview')).to_have_attribute('aria-label', '星图全景，小土星标出镜头位置')
    expect(stars.locator('figure.overview')).to_have_css('border-top-width', '0px')
    expect(stars.locator('figure.overview')).to_have_css('background-color', 'rgba(0, 0, 0, 0)')
    expect(stars.get_by_role('button', name='调参')).to_have_count(0)
    stars.locator('#sky').evaluate('canvas => canvas.focus()')
    page.keyboard.press('ArrowLeft')
    expect(saturn.locator('body')).to_have_attribute('data-view', 'constellation')
    page.evaluate('window.irisBack()')
    expect(saturn.locator('body')).to_have_attribute('data-view', 'full')
    expect(saturn.locator('#constellation-frame')).to_be_hidden()
    saturn.locator('#ui-toggle').tap()
    saturn.locator('#vm-view').tap()
    expect(saturn.locator('body')).to_have_attribute('data-view', 'near')
    saturn.locator('#ui-toggle').tap()
    saturn.locator('#vm-constellation').tap()
    expect(saturn.locator('#constellation-frame')).to_be_visible()
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function("typeof openSaturn === 'function'")
    page.evaluate('openSaturn()')
    expect(saturn.locator('body')).to_have_attribute('data-view', 'constellation')
    expect(stars.locator('#sky')).to_be_visible()
    expect(stars.get_by_role('button', name='调参')).to_have_count(0)
    page.evaluate('window.irisBack()')
    expect(saturn.locator('body')).to_have_attribute('data-view', 'near')
    assert not errors, errors
    browser.close()
    print('Saturn constellation navigation and canvas passed')
