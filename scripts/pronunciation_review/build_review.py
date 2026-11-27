"""Review page for the pronunciation pipeline, step by step. Step 1: full source clip per episode."""
import base64
import html
import json
from pathlib import Path

S = Path(r"C:\Users\18029\AppData\Local\Temp\claude\ab795ecc31b90af2\869a00a0-cde3-44d9-996e-ef2fdb30acf2\scratchpad")
BATCHES = [("step1", "第一批：第 974–983 期"), ("step1b", "第二批：第 964–973 期")]


def audio(p):
    return f'<audio controls preload="none" src="data:audio/mpeg;base64,{base64.b64encode(p.read_bytes()).decode()}"></audio>'


def episode_cards(D, idx):
  cards = []
  for r in idx:
    ep, d = r["ep"], D / str(r["ep"])
    if r.get("error") or not r.get("found"):
        cards.append(f'<article class="ep bad"><h3>第 {ep} 期</h3><p>没找到完整原素材：{html.escape(r.get("error") or "骨架没找到")}</p></article>')
        continue
    s0, s1 = r["source"]
    e0, e1 = r["ending"]
    c = r["checks"]
    tail = c["tail_after_ending"]
    flags = list(r["problems"])
    if tail < 1:
        flags.append("片尾完整回放一直放到视频最后，后面没有结束语：听「片尾完整回放」的结尾是不是完整")
    if c["full_plays_at_end"] > 1:
        flags.append(f"片尾完整放了 {c['full_plays_at_end']} 遍（取最后一遍）" + ("：你确认过是剪辑失误放了两遍" if ep == 974 else ""))
    flag = "".join(f'<p class="flag">⚠ {html.escape(f)}</p>' for f in flags)
    bili = f"https://www.bilibili.com/video/{r['bvid']}"
    cards.append(f"""<article class="ep{' warn' if flags else ''}">
<header><h3>第 {ep} 期</h3><a href="{bili}?t={int(s0)}" target="_blank" rel="noopener">在 B 站打开 ↗</a></header>
<dl><dt>视频</dt><dd>{r['duration']:.0f} 秒</dd>
<dt>完整原素材</dt><dd><b>{s0:.2f} – {s1:.2f} 秒</b>（{r['length']:.1f} 秒）</dd>
<dt>片尾完整回放</dt><dd>{e0:.2f} – {e1:.2f} 秒（和原素材相似度 {r['similarity']:.2f}）</dd>
<dt>之后</dt><dd>还剩 {tail:.1f} 秒（总结页和结束语）</dd>
<dt>自动检查</dt><dd>{"<b class='ok'>通过</b>" if not r["problems"] else "<b class='no'>没通过</b>"}</dd></dl>
{flag}
<div class="players">
<div><span>完整原素材（{r['length']:.0f} 秒）</span>{audio(d / 'source.mp3')}</div>
<div><span>起点：前 3 秒 → 后 4 秒</span>{audio(d / 'start.mp3')}</div>
<div><span>终点：前 4 秒 → 后 3 秒</span>{audio(d / 'end.mp3')}</div>
<div><span>片尾完整回放（对照）</span>{audio(d / 'ending.mp3')}</div>
</div></article>""")
  return cards


sections = []
for folder, label in BATCHES:
    D = S / folder
    if not (D / "index.json").exists():
        continue
    idx = json.loads((D / "index.json").read_text(encoding="utf-8"))
    sections.append(f'<h3 class="batch">{label}</h3><div class="grid">' + "".join(episode_cards(D, idx)) + "</div>")

page = """<title>发音流水线验收</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>
:root { --bg:#f4f6f9; --card:#fff; --fg:#1b2130; --muted:#687187; --line:#dde2ea; --warn:#b45309; --bad:#b91c1c; --soft:#eef1f6; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#11151c; --card:#181d26; --fg:#e7eaf0; --muted:#8c95a8; --line:#283142; --warn:#fbbf24; --bad:#f87171; --soft:#1e2430; color-scheme:dark } }
:root[data-theme="dark"] { --bg:#11151c; --card:#181d26; --fg:#e7eaf0; --muted:#8c95a8; --line:#283142; --warn:#fbbf24; --bad:#f87171; --soft:#1e2430; color-scheme:dark }
body { background:var(--bg); color:var(--fg); font-family:-apple-system,"PingFang SC","Microsoft YaHei",system-ui,sans-serif; line-height:1.6; }
.wrap { max-width:1060px; margin:0 auto; padding-block:24px 48px; padding-left:max(16px,env(safe-area-inset-left,0px)); padding-right:max(16px,env(safe-area-inset-right,0px)); }
h1 { font-size:24px; margin:0 0 4px; } h2 { font-size:20px; margin:28px 0 4px; }
.lede, .how { color:var(--muted); max-width:76ch; margin:4px 0; }
.how b { color:var(--fg); }
.steps { display:flex; flex-wrap:wrap; gap:6px; margin:10px 0 0; font-size:13px; }
.steps span { padding:2px 10px; border-radius:999px; border:1px solid var(--line); color:var(--muted); }
.steps span.now { color:var(--fg); border-color:var(--fg); }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(min(100%,480px),1fr)); gap:12px; margin-top:12px; }
.ep { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:12px 14px; min-width:0; }
.batch { font-size:16px; margin:22px 0 0; }
.ep.warn { border-color:color-mix(in srgb, var(--warn) 55%, var(--line)); }
.ep.bad { border-color:var(--bad); }
.ep header { display:flex; justify-content:space-between; align-items:baseline; gap:8px; }
.ep h3 { margin:0; font-size:17px; } .ep header a { font-size:13px; color:var(--muted); }
dl { display:grid; grid-template-columns:auto 1fr; gap:0 12px; margin:6px 0; font-size:14px; } dt { color:var(--muted); } dd { margin:0; font-variant-numeric:tabular-nums; }
.flag { color:var(--warn); font-size:13px; margin:4px 0; }
.ok { color:#15803d; } .no { color:var(--bad); }
.players { display:grid; gap:6px; margin-top:6px; }
.players span { display:block; font-size:12.5px; color:var(--muted); }
audio { width:100%; height:34px; }
</style>
<div class="wrap">
<h1>发音流水线验收</h1>
<p class="lede">全新的 Lee 视频，一步一步做，每一步的结果都放在这页，你逐期验收。第一批第 974–983 期，第二批第 964–973 期（测鲁棒性，规则没再改）。</p>
<div class="steps"><span class="now">① 完整原素材</span><span>② 转写原素材（阿里云）</span><span>③ 找板书</span><span>④ 读板书</span><span>⑤ 板书对上原声</span></div>
<h2>① 完整原素材</h2>
<p class="how"><b>怎么找的：</b>视频开头完整放一遍原素材；结尾带字幕再完整放一遍（偶尔剪辑失误放两遍），之后只剩几秒总结页和主讲人的结束语。从开头取 5 小段声音，到视频后半段找它们再次出现的位置；每个位置都顺着往前往后逐秒比对，看能连续对上多长。<b>几乎完整（至少是最长那处的 85%）的匹配里，取最靠后的一处</b>当片尾完整回放，对上的范围就是原素材的起止。只用声音，在服务器本地算，每期 7–34 秒。</p>
<p class="how"><b>自动检查</b>（任何一条不过，这一期就停下等人看，不往下做）：片尾完整回放之后只能剩 15 秒以内；原素材要在视频开头 20 秒内开始；原素材长 8–90 秒。片尾完整放了不止一遍的会标出来。</p>
<p class="how"><b>改过一次：</b>原来取「连续对上最长」的一处。第 974 期原素材后面紧接的内容和它相似，匹配多延伸了一截，比真正的完整回放还长，结果选错。现在 974 是 0.7–27.7 秒（27 秒），和你核对的一致；之前测过的 7 期结果不变。</p>
<p class="how"><b>请验收：</b>「完整原素材」从人物开口到说完，前后没有截掉也没有多出老师的话；「起点」「终点」两段能听出切点正好在原素材的边界上；「片尾完整回放」和原素材是同一段话。有问题的告诉我期号和哪一段。</p>
""" + "".join(sections) + "</div>"
(S / "review.html").write_text(page, encoding="utf-8")
print(len(page) // 1024, "KB")
