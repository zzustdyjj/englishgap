"""Check the third Saturn view on a local mock App."""

import os

from playwright.sync_api import expect, sync_playwright


base = os.environ.get('BASE', 'http://127.0.0.1:8798')
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel='msedge', headless=True)
    page = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script('''if (window === top && !sessionStorage.getItem('tuning-fixture')) {
        localStorage.setItem('saturn-constellation-tuning-v1:device', JSON.stringify({fov: 76, starColor: '#ddddee'}));
        sessionStorage.setItem('tuning-fixture', '1');
    }''')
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
    stars.get_by_role('button', name='调参').tap()
    expect(stars.locator('#settings')).to_be_visible()
    assert stars.locator('#settings').evaluate('panel => panel.clientHeight < innerHeight * .55')
    expect(stars.locator('#tune-pitchFollow')).to_have_value('100')
    expect(stars.locator('#tune-spinSpeed')).to_be_visible()
    expect(stars.locator('#tune-orbitSpeed')).to_be_visible()
    expect(stars.locator('#tune-fov')).to_have_value('76')
    expect(stars.locator('#star-settings input')).to_have_count(15)
    stars.locator('#tune-twinkle').scroll_into_view_if_needed()
    assert stars.locator('.settings-scroll').evaluate('panel => panel.scrollTop > 0')
    stars.locator('#tune-fov').evaluate('input => { input.value = 84; input.dispatchEvent(new Event("input")); }')
    expect(stars.locator('output[for="tune-fov"]')).to_have_text('84°')
    page.evaluate('window.irisBack()')
    expect(stars.locator('#settings')).to_be_hidden()
    expect(saturn.locator('body')).to_have_attribute('data-view', 'constellation')
    assert stars.locator('#sky').evaluate('() => Object.values(localStorage).some(value => value.includes(\'"fov":84\'))')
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
    stars.get_by_role('button', name='调参').tap()
    expect(stars.locator('#tune-fov')).to_have_value('84')
    stars.get_by_role('button', name='恢复基准').tap()
    expect(stars.locator('#tune-fov')).to_have_value('76')
    expect(stars.locator('#tune-starColor')).to_have_value('#ddddee')
    stars.get_by_role('button', name='关闭调参').tap()
    page.evaluate('window.irisBack()')
    expect(saturn.locator('body')).to_have_attribute('data-view', 'near')
    assert not errors, errors
    browser.close()
    print('Saturn constellation navigation and canvas passed')
