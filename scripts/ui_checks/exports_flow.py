"""Local mock export controls; downloads contain no real user information."""
import os
from playwright.sync_api import sync_playwright

base = os.environ.get('BASE', 'http://127.0.0.1:8796')
if not base.startswith(('http://127.0.0.1:', 'http://localhost:')):
    raise SystemExit('Local mock only')
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    page = browser.new_page(viewport={'width': 400, 'height': 860})
    page.goto(base)
    page.wait_for_function('typeof loadExportTab === "function"')
    page.evaluate('loadExportTab()')
    assert page.locator('[data-export="docx"]').evaluate('(e)=>!e.hidden')
    with page.expect_download() as got:
        page.locator('[data-export="docx"]').evaluate('(e)=>e.click()')
    assert got.value.suggested_filename.endswith('.docx')
    response = page.request.get(base + '/api/export?format=pdf')
    assert response.headers['content-type'] == 'application/pdf' and response.body().startswith(b'%PDF-')
    browser.close()
print('PASS: Word download and actual PDF response')
