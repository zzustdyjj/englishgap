from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[2]
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
    page.goto((ROOT/'output/saturn-lab/saturn-lab.html').as_uri())
    page.wait_for_function('window.saturnLab')
    page.wait_for_timeout(2500)
    page.screenshot(path=str(ROOT/'output/saturn-lab/near-preview.png'))
    assert page.evaluate('saturnLab.ringVisible')
    page.locator('#p-gapSize').fill('2.1')
    page.locator('#p-gapSize').dispatch_event('input')
    assert page.evaluate('saturnLab.getState().near.gapSize')==2.1
    page.click('#full');page.wait_for_timeout(1200)
    assert not page.evaluate('saturnLab.ringVisible')
    assert page.evaluate('saturnLab.getState().full.gapSize')==4.2
    page.screenshot(path=str(ROOT/'output/saturn-lab/full-preview.png'))
    page.click('#near')
    assert page.input_value('#p-gapSize')=='2.1'
    page.reload();page.wait_for_function('window.saturnLab')
    assert page.evaluate('saturnLab.getState().near.gapSize')==2.1
    with page.expect_download() as d:page.click('#export')
    exported=ROOT/'output/saturn-lab/check-parameters.json';d.value.save_as(exported)
    page.set_input_files('#file',str(exported));page.wait_for_timeout(500)
    assert '已导入' in page.inner_text('#notice')
    page.locator('#p-gapCount').fill('10000');page.locator('#p-gapCount').dispatch_event('input')
    page.wait_for_timeout(1500)
    assert page.evaluate('saturnLab.getState().near.gapCount')==10000
    assert not errors,errors
    print('PASS: offline startup, shaders, separate views, parameters, persistence, export/import, 10000 GAP; no JS/WebGL errors')
    browser.close()
