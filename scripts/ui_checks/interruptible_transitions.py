"""连续输入回归：无需等待动画结束；CDP_URL 可连接真机。只做 UI 操作，不发送学习消息。"""
import os
from pathlib import Path
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright
REPO=Path(__file__).resolve().parents[2]
BASE=os.environ.get("BASE","http://127.0.0.1:8001")
OUT=Path(os.environ.get("OUT",REPO/"output"));OUT.mkdir(parents=True,exist_ok=True)
fails=[]
with sync_playwright() as pw:
    remote=os.environ.get('CDP_URL')
    if remote:
        browser=pw.chromium.connect_over_cdp(remote)
        context=browser.contexts[0]
        page=next(p for p in context.pages if '47.96.26.185' in p.url)
        assets=os.environ.get('UI_ASSETS_ROOT')
        if assets:
            from urllib.parse import urlsplit
            root=Path(assets).resolve()
            def local_assets(route):
                path=urlsplit(route.request.url).path
                target=(root/path.lstrip('/')).resolve() if path.startswith('/static/') else root/'static/index.html'
                if path=='/' or (path.startswith('/static/') and target.is_relative_to(root/'static') and target.is_file()):
                    route.fulfill(path=target)
                else:route.continue_()
            page.route('https://47.96.26.185:8000/**',local_assets)
        page.reload()
    else:
        browser=pw.chromium.launch(channel='msedge')
        context=browser.new_context(viewport={'width':400,'height':860},has_touch=True,is_mobile=True)
        page=context.new_page();page.goto(BASE+'/login')
        if page.locator('input[type=password]').count():
            password=dotenv_values(Path(os.environ.get('UI_ENV_FILE',REPO/'.env'))).get('ACCESS_PASSWORD') or ''
            page.fill('input[type=password]',password);page.keyboard.press('Enter')
    page.set_default_timeout(6000)
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    J=page.evaluate;cdp=context.new_cdp_session(page)
    def check(name,ok):
        print(('✓ ' if ok else '✗ ')+name,flush=True)
        if not ok:fails.append(name)
    def touch(kind,x=0,y=0):
        cdp.send('Input.dispatchTouchEvent',{'type':kind,'touchPoints':[] if kind in ('touchEnd','touchCancel') else [{'x':x,'y':y}]})
    def tap(x,y):
        touch('touchStart',x,y);page.wait_for_timeout(12);touch('touchEnd')
    def reset():
        J("""closeSheet(); document.body.classList.remove('drawer-open','saturn-open');
           nav.drag=null;nav.rightAt=0;cancelAnimationFrame(nav.raf);nav.raf=0;
           nav.x=nav.target=0;navApply();showPage('home');""")
        page.wait_for_timeout(340)
    # 从栏内的滚动容器起手，也应当横向跟手；不能只测右侧的遮罩。
    for selector,label in (('#drawer button[data-page=gaps]','功能按钮'),('.drawer-nav','栏内空白'),('.dh-item','历史条目')):
        reset();J("document.body.classList.add('drawer-open');toggleDrawerHistory(true)")
        page.wait_for_timeout(900)
        box=page.locator(selector).first.bounding_box()
        x=box['x']+box['width']-24
        y=box['y']+(box['height']*.7 if selector=='.drawer-nav' else box['height']/2)
        touch('touchStart',x,y)
        for delta in (20,45,75,110,145,180):
            touch('touchMove',x-delta,y);page.wait_for_timeout(16)
        check(f'从{label}上左划时功能栏跟手移动',J('nav.drag?.axis === "x" && nav.x < drawerW()-100'))
        touch('touchEnd');page.wait_for_timeout(750)
        check(f'从{label}上左划可以收起且不误打开页面',J('nav.x===0 && currentPage==="home"'))
    reset();J("document.body.classList.add('drawer-open');toggleDrawerHistory(true)");page.wait_for_timeout(900)
    J("""window.__drawerDays=drawerHist.days;
      drawerHist.days=Array.from({length:25},(_,i)=>({...drawerHist.days[0],conversation_id:99500+i,title:'滚动测试 '+i}));
      drawerHist.shown=25;renderDrawerHistory();document.querySelector('.drawer-nav').scrollTop=0;""")
    touch('touchStart',180,500)
    for y in (470,430,380,320,250,200):
        touch('touchMove',180,y);page.wait_for_timeout(16)
    touch('touchEnd');page.wait_for_timeout(250)
    check('栏内历史仍可上下滚动，且不误打开对话或关闭功能栏',J('document.querySelector(".drawer-nav").scrollTop>100 && nav.x===drawerW() && currentPage==="home"'))
    J('drawerHist.days=window.__drawerDays;delete window.__drawerDays;drawerHist.shown=6;renderDrawerHistory();document.querySelector(".drawer-nav").scrollTop=0')
    for delay in (0,20,50):
        reset();touch('touchStart',40,500)
        for x in (80,120,160,210):
            touch('touchMove',x,500);page.wait_for_timeout(8)
        touch('touchEnd');page.wait_for_timeout(delay)
        box=page.locator('#drawer button[data-page=gaps]').bounding_box()
        tap(22,box['y']+box['height']/2)
        page.wait_for_timeout(30)
        check(f'滑动抬手后 {delay}ms 的新点按立即打开 GAP 库',J("currentPage === 'gaps'"))

    reset();touch('touchStart',40,500)
    for x in (90,145,210):
        touch('touchMove',x,500);page.wait_for_timeout(8)
    touch('touchEnd');J('window.irisBack()')
    check('抽屉进入途中按返回立即改为退出',J("!document.body.classList.contains('drawer-open')"))
    reset();touch('touchStart',40,500);touch('touchMove',100,500);touch('touchMove',135,500)
    page.wait_for_timeout(180);touch('touchEnd')
    check('拖到一半停住再松手不沿用过期的甩动速度',J("!document.body.classList.contains('drawer-open')"))
    reset();J("document.body.classList.add('drawer-open')");page.wait_for_timeout(75)
    touch('touchStart',20,500);touch('touchMove',20,550);page.wait_for_timeout(20);touch('touchCancel')
    page.wait_for_timeout(650)
    check('动画中竖向滚动或取消后导航继续完成',J('Math.abs(nav.x-nav.target)<3 && !nav.drag'))

    reset();J("showPage('gaps')");page.locator('.gap-row').first.wait_for(state="visible");page.wait_for_timeout(100)
    J("showSheet(h('p',{},'退出遮罩测试'))");page.wait_for_timeout(120);J('closeSheet()');page.wait_for_timeout(15)
    box=page.locator('.gap-row').first.bounding_box();x=box['x']+40;y=box['y']+box['height']/2
    visible=J("([x,y])=>!!document.elementFromPoint(x,y)?.closest('.gap-row')",[x,y])
    check('卡片退场时已露出的列表可以直接点',visible)
    if visible:
        tap(x,y);page.wait_for_timeout(50)
        check('卡片退场途中可直接打开下一条',J("document.querySelector('#app-sheet').classList.contains('open')"))

    reset();J("showPage('gaps')");page.locator('.gap-row').first.wait_for(state='visible');page.wait_for_timeout(100)
    unit_id=J('gapState.all[0].unit.id');J('(id)=>openUnitSheet(id)',unit_id);page.wait_for_timeout(160)
    J('closeSheet()');page.wait_for_timeout(15)
    J("document.querySelector('.sheet-panel').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,isPrimary:true,pointerId:779,button:0}))")
    check('接住退出中的 GAP 卡片会恢复条目状态',J('gapState.sheet')==unit_id)
    reset();J("window.__hits=0;showSheet(h('button',{id:'test-moving',onclick:()=>window.__hits++},'动画中的按钮'))")
    page.wait_for_timeout(60)
    box=page.locator('#test-moving').bounding_box()
    if box and box['y']+box['height']/2<J('innerHeight'):
        tap(box['x']+box['width']/2,box['y']+box['height']/2);page.wait_for_timeout(30)
        check('移动中的卡片按钮只触发一次',J('window.__hits===1'))

    reset();J('openSaturn()');page.wait_for_timeout(1300)
    frame=page.frame_locator('#saturn-layer iframe')
    frame.locator('#legend button').first.wait_for()
    # 检查退出中的可见区域没有被提前设成 pointer-events:none。
    J('closeSaturn()');page.wait_for_timeout(45)
    check('土星退场时可见区域仍可交互',J("getComputedStyle(document.querySelector('#saturn-layer')).pointerEvents !== 'none'"))
    page.wait_for_timeout(900)

    reset();J("document.body.classList.add('drawer-open');toggleDrawerHistory(true)");page.wait_for_timeout(600)
    J("window.__held=0;document.querySelector('#drawer-history').prepend(h('button',{id:'held-history',onclick:()=>window.__held++},'按住时列表刷新'))")
    box=page.locator('#held-history').bounding_box();x=box['x']+30;y=box['y']+box['height']/2
    touch('touchStart',x,y);J('renderDrawerHistory()');touch('touchEnd');page.wait_for_timeout(30)
    check('按住历史按钮时后台刷新不丢失这次点按',J('window.__held===1'))
    reset()
    result=J("""async()=>{
      const saved=api;
      api=(path,...args)=>path.startsWith('/api/conversations/9900')
        ?new Promise(resolve=>setTimeout(()=>resolve({title:path.endsWith('1')?'旧对话':'新对话',messages:[]}),path.endsWith('1')?180:20))
        :saved(path,...args);
      try{showPage('history');await Promise.all([openDay(99001),openDay(99002)]);
        return document.querySelector('#day-view b')?.textContent==='新对话';}
      finally{api=saved;}
    }""")
    check('连续点两天，较慢的旧请求不会覆盖新选择',result)
    reset()
    J("window.__savedMenuApi=api;api=(path,...args)=>path==='/api/listen/recent'?new Promise(r=>setTimeout(()=>r([{id:99102,title:'菜单测试',summary:'',duration:90}]),160)):window.__savedMenuApi(path,...args);void 0")
    for selector in ('#plus-btn','#plus-menu button[data-plus=videos]'):
        page.locator(selector).wait_for(state='visible')
        box=page.locator(selector).bounding_box()
        tap(box['x']+box['width']/2,box['y']+box['height']/2)
    page.wait_for_timeout(220)
    check('实际点菜单项能打开视频列表而非被当成外部点击关闭',J("!document.querySelector('#plus-menu').classList.contains('hidden') && document.querySelector('#plus-menu').textContent.includes('菜单测试')"))
    J('api=window.__savedMenuApi;delete window.__savedMenuApi;closePlusMenu()')
    result=J("""async()=>{
      showPage('home');const saved=api;
      api=(path,...args)=>path==='/api/listen/recent'?new Promise(r=>setTimeout(()=>r([{id:99102,title:'测试',summary:'',duration:90}]),80)):saved(path,...args);
      try{const task=showVideoMenu();closePlusMenu();await task;return document.querySelector('#plus-menu').classList.contains('hidden');}
      finally{api=saved;closePlusMenu();}
    }""")
    check('取消视频选择后慢请求不会重新弹出菜单',result)
    result=J("""async()=>{
      showPage('home');const saved=api;
      api=(path,...args)=>path==='/api/listen/recent'?new Promise(r=>setTimeout(()=>r([{id:99102,title:'测试',summary:'',duration:90}]),80)):saved(path,...args);
      try{const task=showVideoMenu();window.irisBack();await task;return document.querySelector('#plus-menu').classList.contains('hidden');}
      finally{api=saved;closePlusMenu();}
    }""")
    check('视频菜单加载途中按返回会取消加载',result)
    # 慢接口只替换内存里的 api，不上传/修改真实资料。
    result=J("""async()=>{
      const saved=api;
      api=(path,...args)=>{
        const m=path.match(/^\/api\/materials\/(9910[12])(\/listen)?$/);
        if(!m)return saved(path,...args);
        const id=+m[1];
        return new Promise(resolve=>setTimeout(()=>resolve(m[2]
          ?{audio_url:'/missing-'+id+'.wav',duration:90,sentences:[{i:1,s:0,e:90,text:'测试'}]}
          :{id,title:'测试视频',link:'',status:'ready',listen:true}),m[2]?(id===99101?160:10):0));
      };
      try{await Promise.all([Listen.open(99101,{quiet:true}),new Promise(r=>setTimeout(()=>Listen.open(99102,{quiet:true}).then(r),15))]);
        return Listen.id()===99102&&Listen.audioUrl()==='/missing-99102.wav';}
      finally{Listen.close(false);api=saved;}
    }""")
    check('切换精听后旧音频请求不会覆盖新视频',result)
    result=J("""async()=>{
      const saved=api;
      api=(path,...args)=>{
        if(path==='/api/materials/99101')return new Promise((_,reject)=>setTimeout(()=>reject(new Error('旧请求失败')),150));
        if(path==='/api/materials/99102')return Promise.resolve({id:99102,title:'新视频',link:'',status:'ready',listen:true});
        if(path==='/api/materials/99102/listen')return Promise.resolve({audio_url:'/missing-99102.wav',duration:90,sentences:[{i:1,s:0,e:90,text:'测试'}]});
        return saved(path,...args);
      };
      try{await Promise.all([Listen.open(99101,{quiet:true}),new Promise(r=>setTimeout(()=>Listen.open(99102,{quiet:true}).then(r),15))]);
        return Listen.id()===99102;}
      finally{Listen.close(false);api=saved;}
    }""")
    check('旧视频加载失败不会关掉新视频',result)
    reset()
    J("""async()=>{
      const saved=api;
      api=(path,...args)=>path==='/api/materials/99102'
        ?Promise.resolve({id:99102,title:'拖动取消测试',link:'',status:'ready',listen:true})
        :path==='/api/materials/99102/listen'
        ?Promise.resolve({audio_url:'/missing-99102.wav',duration:90,sentences:[{i:1,s:0,e:90,text:'测试'}]})
        :saved(path,...args);
      try{await Listen.open(99102,{quiet:true});}finally{api=saved;}
    }""")
    box=page.locator('#lp-track').bounding_box()
    touch('touchStart',box['x']+box['width']*.4,box['y']+box['height']/2)
    touch('touchCancel')
    result=J("""()=>{
      const old=Listen.pos(),el=document.querySelector('#lp-track'),r=el.getBoundingClientRect();
      el.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,pointerId:999,clientX:r.left+r.width*.8,clientY:r.top+5}));
      return old===Listen.pos();
    }""")
    check('精听拖动取消后悬停不会继续改变进度',result)
    J('Listen.close(false)')
    reset();page.screenshot(path=str(OUT/('interrupt-phone.png' if remote else 'interrupt-browser.png')))
    if remote:
        page.unroute_all(behavior='wait')
        page.reload()

    if not remote:browser.close()
print('失败：',fails or '无')
raise SystemExit(bool(fails))
