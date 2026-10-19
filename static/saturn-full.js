import * as THREE from "/static/vendor/three.module.min.js";
import p from "/static/saturn-full-preset.js";
export function fullParticles(ring) {
const rng=seed=>{let n=seed;return()=>{n=(1664525*n+1013904223)>>>0;return n/4294967296;};};
const bandFor=u=>u<p.goldShare?0:Math.min(5,1+Math.floor((u-p.goldShare)/(1-p.goldShare)*5));
function points(n,isGap){const rand=rng(isGap?719:317),pos=[],sizes=[],colors=[],phases=[];const warm=new THREE.Color(isGap?p.gapColor:p.dustColor);for(let i=0;i<n;i++){const u=rand(),r=p.inner+u*p.ringWidth+(isGap?0:(rand()-.5)*p.dustSpread),a=rand()*Math.PI*2;pos.push(Math.cos(a)*r,(rand()-.5)*p.thickness,Math.sin(a)*r);sizes.push(isGap?1+(rand()-.5)*p.gapVariance*2:.5+rand());const col=warm.clone().lerp(new THREE.Color(p['color'+bandFor(u)]),isGap?p.categoryMix:.12);colors.push(col.r,col.g,col.b);phases.push(rand()*6.28);}const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));geo.setAttribute('variation',new THREE.Float32BufferAttribute(sizes,1));geo.setAttribute('color',new THREE.Float32BufferAttribute(colors,3));geo.setAttribute('phase',new THREE.Float32BufferAttribute(phases,1));const mat=new THREE.ShaderMaterial({transparent:true,depthWrite:false,depthTest:true,uniforms:{size:{value:1},ratio:{value:1},alpha:{value:1},halo:{value:p.halo},radius:{value:p.haloRadius},twinkle:{value:p.twinkle},speed:{value:p.twinkleSpeed},time:{value:0}},vertexShader:`attribute float variation,phase;attribute vec3 color;varying vec3 col;varying float ph;uniform float size,ratio,radius;void main(){col=color;ph=phase;gl_PointSize=size*variation*ratio*radius;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,fragmentShader:`varying vec3 col;varying float ph;uniform float alpha,halo,radius,twinkle,speed,time;void main(){float d=length(gl_PointCoord-.5)*2.;float edge=max(fwidth(d),.01);float core=1.-smoothstep(1./radius-edge,1./radius+edge,d);float h=pow(max(0.,1.-d),3.)*halo;float a=(core+h)*alpha*(1.-twinkle*.5+twinkle*.5*sin(time*speed+ph));if(d>1.)discard;gl_FragColor=vec4(mix(col,vec3(1.,.98,.9),core*.35),a);
 #include <tonemapping_fragment>
 #include <colorspace_fragment>
 }`,extensions:{derivatives:true}});const o=new THREE.Points(geo,mat);o.renderOrder=2;ring.add(o);return o;}
let dots=null;
const dust=points(p.dustCount,false);
return { update(data,m,t,pixelRatio) {
 if(!dots || dots.geometry.attributes.position.count!==data.length){if(dots){dots.removeFromParent();dots.geometry.dispose();dots.material.dispose();}dots=points(data.length,true);}
 const at=dots.geometry.attributes, c=new THREE.Color();
 for(let i=0;i<data.length;i++){const r=data[i];at.position.setXYZ(i,Math.cos(r.ang)*r.rad,r.y*m,Math.sin(r.ang)*r.rad);c.set(p.gapColor).lerp(new THREE.Color(r.color),p.categoryMix).multiplyScalar(.08+.92*r.fade);at.color.setXYZ(i,c.r,c.g,c.b);}
 at.position.needsUpdate=at.color.needsUpdate=true;
 for(const [o,isGap] of [[dots,true],[dust,false]]){const u=o.material.uniforms;
 u.size.value=isGap?Math.max(p.minSize,p.gapSize*(p.autoSize?Math.min(1,Math.sqrt(500/Math.max(1,data.length))):1)):p.dustSize;
 u.ratio.value=pixelRatio;u.alpha.value=(isGap?p.gapAlpha:p.dustAlpha)*(1-m);u.time.value=t;o.visible=m<1;
 }
 }, get count(){return dots?.geometry.attributes.position.count||0;} };
}

