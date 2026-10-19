"""图片发送后立即清空输入栏预览；隔离 DOM，不访问服务器或模型。"""
from pathlib import Path

from playwright.sync_api import sync_playwright


source = (Path(__file__).resolve().parents[2] / "static/app.js").read_text(encoding="utf-8")


def function(start, end):
    offset = source.index(start)
    return source[offset:source.index(end, offset)]


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge")
    page = browser.new_page()
    page.set_content('''
        <style>.hidden { display: none }</style>
        <form id="home-bar"><div id="hc-refs"></div>
        <textarea id="hc-input"></textarea><button id="hc-mic"></button>
        <div id="bar-live"></div><button id="hc-send"></button>
        <button id="call-btn"></button></form>
    ''')
    page.evaluate('''() => {
        window.$ = selector => document.querySelector(selector);
        window.h = (tag, attrs, ...children) => {
            const el = document.createElement(tag);
            for (const [key, value] of Object.entries(attrs || {})) {
                if (key.startsWith('on')) el[key] = value;
                else el.setAttribute(key, value);
            }
            el.append(...children);
            return el;
        };
        window.state = {awake:false, sending:false};
        window.hc = {refs:[], dictated:false, rec:false, pausedHf:false};
        window.VIDEO_LINK = /https?:/;
        window.sent = [];
        window.sendText = (text, refs) => sent.push({text, refs});
    }''')
    page.add_script_tag(content="\n".join([
        function("function updateBar()", "function openComposer("),
        function("function closeComposer()", '$("#hc-input").addEventListener("focus"'),
        function("function renderRefs()", "// 跟着内容长高"),
        function("const autoGrow =", '$("#hc-input").addEventListener("input"'),
        function("async function homeSend()", "// 🎙 说话转成文字"),
    ]))
    result = page.evaluate('''async () => {
        const file = new File(['image'], 'question.png', {type:'image/png'});
        hc.refs.push(file);
        renderRefs();
        $('#hc-input').value = '这里是什么意思？';
        const hadPreview = $('#hc-refs').children.length === 1;
        await homeSend();
        return {
            hadPreview,
            attachmentSent: sent.length === 1 && sent[0].refs[0] === file,
            draftEmpty: hc.refs.length === 0 && $('#hc-input').value === '',
            previewEmpty: $('#hc-refs').children.length === 0,
            previewHidden: getComputedStyle($('#hc-refs')).display === 'none'
        };
    }''')
    browser.close()
    assert all(result.values()), result
    print("PASS: 图片随问题发送，输入栏缩略图立即清空并隐藏")
