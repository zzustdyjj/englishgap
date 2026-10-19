"""Read actual Saturn materials into a local pixel test: front/back depth and no GAP halo."""
import os
from pathlib import Path
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
BASE=os.environ.get('BASE','http://127.0.0.1:8796')
if not BASE.startswith('http://127.0.0.1:'):
    raise SystemExit('Local isolated test server only')
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
    source=(ROOT/'static/saturn.js').read_text(encoding='utf-8')
    source+='\nwindow.depthProbe={THREE,renderer,planet,planetDepth,pointCloud,buildRing,counts:()=>({gaps:rocks.count,dust:dust.geometry.drawRange.count}),stop:()=>running=false};'
    page.route('**/static/saturn.js',lambda route:route.fulfill(body=source,content_type='text/javascript'))
    page.goto(BASE+'/login')
    page.fill('input[type=password]',dotenv_values(ROOT/'.env').get('ACCESS_PASSWORD') or '')
    page.keyboard.press('Enter');page.wait_for_timeout(1500)
    page.evaluate('openSaturn()');page.wait_for_timeout(2000)
    frame=page.frames[-1];frame.wait_for_function('window.depthProbe')
    density=frame.evaluate("""() => {
      depthProbe.stop();
      return [0,50,500,3000,4000,50].map(n=>{
        depthProbe.buildRing(Array.from({length:n},(_,i)=>({id:i,category:'单词',status:'active'})));
        return {requested:n,...depthProbe.counts()};
      });
    }""")
    assert all(x['gaps']==x['requested'] and x['dust']==max(0,3000-x['requested']) for x in density),density
    print('PASS: dust decreases/increases with real GAP count; no GAP hidden',density)
    result=frame.evaluate('''() => {
      const {THREE:T,renderer:r,planet,planetDepth,pointCloud,stop}=depthProbe;stop();
      const scene=new T.Scene(),camera=new T.PerspectiveCamera(50,1,.1,10);
      scene.add(planet.clone(),planetDepth.clone(),new T.AmbientLight(0xffffff,1));
      const dots=pointCloud(1,false,true);dots.renderOrder=2;scene.add(dots);
      const at=dots.geometry.attributes;at.pcolor.setXYZ(0,0,1,0);at.psize.setX(0,20);at.palpha.setX(0,1);
      dots.material.uniforms.scale.value=1;dots.material.uniforms.opacity.value=1;
      const rt=new T.WebGLRenderTarget(96,96),pixel=new Uint8Array(4);
      const sample=(x=48,y=48)=>{r.setRenderTarget(rt);r.render(scene,camera);r.readRenderTargetPixels(rt,x,y,1,1,pixel);return [...pixel];};
      const delta=(a,b)=>a.slice(0,3).reduce((s,v,i)=>s+Math.abs(v-b[i]),0),results=[];
      for(const angle of [0,.8,1.6,2.4]){
        const dir=new T.Vector3(Math.sin(angle),.2,Math.cos(angle)).normalize();camera.position.copy(dir).multiplyScalar(3);camera.lookAt(0,0,0);
        dots.visible=false;const base=sample(),edge=sample(61,48);dots.visible=true;
        at.position.setXYZ(0,-dir.x*.8,-dir.y*.8,-dir.z*.8);at.position.needsUpdate=true;const back=sample();
        at.position.setXYZ(0,dir.x*.8,dir.y*.8,dir.z*.8);at.position.needsUpdate=true;const front=sample(),outside=sample(61,48);
        results.push({angle,back:delta(base,back),front:delta(base,front),outside:delta(edge,outside)});
      }
      r.setRenderTarget(null);rt.dispose();return results;
    }''')
    assert all(x['back']<3 and x['front']>30 and x['outside']<3 for x in result),result
    assert not errors,errors
    print('PASS: four camera angles, rear point occluded, front point visible, no light outside point edge; no shader errors',result)
    browser.close()
