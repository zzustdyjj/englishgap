"""Render actual settings code in a browser; account and native controls must be nodes."""
from pathlib import Path
from playwright.sync_api import sync_playwright

source = (Path(__file__).resolve().parents[2]/'static/app.js').read_text(encoding='utf-8')
helper = source[source.index('function h('):source.index('async function api(')]
settings = source[source.index('async function loadSettings()'):source.index('async function showVersions(')]
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    page = browser.new_page()
    page.set_default_timeout(2000)
    page.set_content('<div id="settings"></div>')
    page.add_script_tag(content='''
        const $ = s => document.querySelector(s);
        const state = {captions:true,status:{auth:true,accounts:true,username:'first001',model:'mock'}};
        const nativeEdgeSupported = true, THEMES = [], IRIS_STYLES = [];
        const api = async () => ({agent:'agent',profile_user:'',profile_ai:'',agent_default:'agent'});
        const irisPlugin = () => ({edge:async()=>({enabled:true}),appInfo:async()=>({version:'1.0.5'})});
        const logout = value => { window.logoutClicked = value; };
    '''+helper+settings)
    page.evaluate('loadSettings()')
    page.get_by_role('heading',name='账号',exact=True).wait_for()
    assert page.get_by_text('first001',exact=True).count()==1
    button=page.get_by_role('button',name='退出登录',exact=True)
    button.click()
    assert page.evaluate('window.logoutClicked') is False
    assert page.get_by_role('button',name='退出所有设备',exact=True).count()==0
    assert page.get_by_role('heading',name='边缘条',exact=True).count()==1
    assert '[object' not in page.locator('#settings').inner_text()
    browser.close()
    print('PASS: account, logout and edge controls render as actual interactive elements')
