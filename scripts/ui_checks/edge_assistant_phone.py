"""Connected Android acceptance against the isolated mock server only; no production learning data."""
import base64
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from playwright.sync_api import sync_playwright

ADB = os.getenv('ADB', str(Path(os.getenv('LOCALAPPDATA', '')) / 'Android/Sdk/platform-tools/adb.exe'))
OUT = Path(os.getenv('OUT', 'output/edge-phone'))
OUT.mkdir(parents=True, exist_ok=True)

def adb(*args):
    return subprocess.check_output([ADB, *args], text=True, encoding='utf8', timeout=15)

def overlay_frame():
    for block in re.split(r'\n  Window #', adb('shell', 'dumpsys', 'window', 'windows')):
        if 'ty=APPLICATION_OVERLAY' in block and 'com.saturn.english' in block:
            match = re.search(r'\bframe=\[(\d+),(\d+)\]\[(\d+),(\d+)\]', block)
            if match:
                return tuple(map(int, match.groups()))

def menu():
    box = overlay_frame()
    until=time.monotonic()+3
    while not box and time.monotonic()<until:
        time.sleep(.15)
        box=overlay_frame()
    assert box, 'edge handle missing'
    left, top, right, bottom = box
    if right-left < 300:
        adb('shell', 'input', 'swipe', str(right-20), str((top+bottom)//2), str(right-230), str((top+bottom)//2), '320')
        time.sleep(.35)
    box = overlay_frame()
    assert box and box[2]-box[0] > 300, 'inward swipe failed'
    return box

def action(row):
    # The native rows are 44dp high with 6dp spacing. This fixture targets the OPPO 480dpi / fontScale .9 device.
    left, top, right, _ = menu()
    adb('shell', 'input', 'tap', str((left+right)//2), str(top+260+150*row))

def consent(label):
    time.sleep(.6)
    adb('shell', 'uiautomator', 'dump', '/sdcard/edge-permission.xml')
    nodes = ET.fromstring(adb('shell', 'cat', '/sdcard/edge-permission.xml'))
    node = next(n for n in nodes.iter('node') if n.get('text') == label)
    left, top, right, bottom = map(int, re.findall(r'\d+', node.get('bounds')))
    adb('shell', 'input', 'tap', str((left+right)//2), str((top+bottom)//2))

def no_microphone_service():
    services = adb('shell', 'dumpsys', 'activity', 'services', 'com.saturn.english')
    assert 'com.mindgap.iris.IrisService ' not in services
    assert 'com.mindgap.iris.EdgeService ' in services

pid = adb('shell', 'pidof', 'com.saturn.english').strip()
adb('forward', 'tcp:9333', 'localabstract:webview_devtools_remote_'+pid)
with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp('http://127.0.0.1:9333')
    page = browser.contexts[0].pages[0]
    page.set_default_timeout(8000)
    assert page.url.startswith('http://127.0.0.1:'), 'Use a local mock-only probe APK, never production.'
    page.wait_for_function('typeof nativeEdgeSupported!=="undefined" && nativeEdgeSupported', polling=100)
    assert page.evaluate('state.status.mock') is True
    page.evaluate('''() => {
      sleepIris(); window.__realEnsure=ensureConversation;
      ensureConversation=()=>new Promise(r=>window.__releaseEnsure=r);
    }''')
    adb('shell','input','keyevent','3'); time.sleep(.4)
    action(0); consent('开始')
    page.wait_for_function('typeof window.__releaseEnsure==="function"', polling=100)
    page.evaluate('sleepIris()'); time.sleep(.4)
    page.evaluate('''() => { window.__releaseEnsure(); ensureConversation=window.__realEnsure; }''')
    time.sleep(.4)
    assert page.evaluate('!state.awake && !hf.on')
    no_microphone_service()
    print('PASS pending wake cancellation', flush=True)

    adb('shell','input','keyevent','3'); time.sleep(.4)
    action(0); consent('取消'); time.sleep(.4)
    assert page.evaluate('!state.awake && !hf.on && hc.refs.length===0')
    no_microphone_service()
    print('PASS screenshot authorization cancellation', flush=True)

    page.evaluate('''() => {window.__frames=0;Capacitor.Plugins.Iris.addListener('microphone',()=>window.__frames++);}''')
    action(0); consent('开始')
    page.wait_for_function('hf.on && hc.refs.length===1', polling=100)
    image = page.evaluate('''new Promise(r=>{const f=new FileReader();f.onload=()=>r(f.result);f.readAsDataURL(hc.refs[0]);})''')
    (OUT/'captured-source.jpg').write_bytes(base64.b64decode(image.split(',')[1]))
    assert page.evaluate('hf.rate') == 16000
    services=adb('shell','dumpsys','activity','services','com.saturn.english')
    assert 'com.mindgap.iris.ScreenCaptureService ' not in services
    before=page.evaluate('window.__frames');time.sleep(2)
    assert page.evaluate('window.__frames')-before >= 15
    print('PASS screenshot attached, 16k PCM continues after capture host closes, projection stopped', flush=True)
    assert any('mResumedActivity' in line and 'com.mindgap.iris.MainActivity' in line for line in adb('shell','dumpsys','activity','activities').splitlines()), 'Screenshot must foreground Saturn'
    adb('shell','input','keyevent','3');time.sleep(.4)
    action(2);time.sleep(.5)
    assert page.evaluate('!hf.on && !state.awake')
    no_microphone_service()
    print('PASS native End returns to standby', flush=True)

    # An old capture must not tear down a newer, manually started call.
    page.evaluate('''() => {let first=true; ensureConversation=()=>first?(first=false,new Promise(r=>window.__releaseOld=r)):window.__realEnsure();}''')
    action(0); consent('开始')
    page.wait_for_function('typeof window.__releaseOld==="function"', polling=100)
    adb('shell','am','start','-n','com.saturn.english/com.mindgap.iris.MainActivity')
    assert page.evaluate('''async () => {sleepIris();return await wakeIris();}''') is True
    page.evaluate('''() => {window.__releaseOld();ensureConversation=window.__realEnsure;}''')
    time.sleep(.6)
    assert page.evaluate('hf.on && state.awake')
    assert 'com.mindgap.iris.IrisService ' in adb('shell','dumpsys','activity','services','com.saturn.english')
    before=page.evaluate('window.__frames');adb('shell','input','keyevent','3');time.sleep(2)
    assert page.evaluate('window.__frames')-before >= 15
    print('PASS newer call survives older capture failure and Home', flush=True)
    page.evaluate('sleepIris()')
    page.evaluate('''() => {hc.refs=[];renderRefs();}''')
    adb('shell','am','start','-n','com.saturn.english/com.mindgap.iris.MainActivity')
    assert page.evaluate('wakeIris()') is True
    page.reload(wait_until='domcontentloaded')
    page.wait_for_function('nativeEdgeSupported',polling=100)
    time.sleep(.3)
    no_microphone_service()
    assert page.evaluate('!hf.on && !state.awake')
    print('PASS navigating or reloading the web conversation stops native recording', flush=True)
print('Edge phone acceptance passed')
