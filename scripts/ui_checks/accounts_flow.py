"""Local mock-only browser acceptance: registration, recovery handoff and account switching."""
import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

base = os.environ.get('BASE', 'http://127.0.0.1:8795')
assert urlsplit(base).hostname in ('localhost', '127.0.0.1'), 'Local fixture only'
out = Path(os.environ.get('OUT', 'output/accounts')); out.mkdir(parents=True, exist_ok=True)
name = 'ui_' + uuid.uuid4().hex[:10]
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    context = browser.new_context(viewport={'width':400,'height':860}, is_mobile=True, has_touch=True)
    page = context.new_page()
    errors=[];page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(base+'/login')
    page.get_by_role('button',name='创建账号',exact=True).click()
    page.locator('#username').fill(name)
    page.locator('#password').fill('safe-password1')
    page.locator('#confirm').fill('different-value')
    page.locator('#account-submit').click()
    assert page.locator('#account-error').inner_text()=='两次输入的密码不一致'
    page.locator('#confirm').fill('safe-password1')
    page.screenshot(path=str(out/'registration.png'))
    page.locator('#account-submit').click()
    page.locator('#recovery-result').wait_for(state='visible')
    code=page.locator('#recovery-value').inner_text()
    assert len(code)>30
    page.locator('#saved').click()
    page.wait_for_function("typeof state !== 'undefined' && state.status.username === '"+name+"'")
    assert page.evaluate('state.status.mock')
    # Exercise the real logout action without depending on unrelated drawer animations.
    page.evaluate("chooseDialog = async () => true; logout(false)")
    page.wait_for_url('**/login')
    page.get_by_role('button',name='忘记密码',exact=True).click()
    page.locator('#username').fill(name)
    page.locator('#recovery').fill(code)
    page.locator('#password').fill('new-password2')
    page.locator('#confirm').fill('new-password2')
    page.locator('#account-submit').click()
    page.locator('#recovery-result').wait_for(state='visible')
    assert page.locator('#recovery-value').inner_text()!=code
    page.locator('#saved').click()
    page.locator('#username').fill(name)
    page.locator('#password').fill('new-password2')
    page.locator('#account-submit').click()
    page.wait_for_url(base+'/')
    page.wait_for_function("typeof state !== 'undefined' && state.status.username === '"+name+"'")
    assert not errors, errors
    browser.close()
    print('PASS: register / password confirmation / recovery save / logout / reset / login')
