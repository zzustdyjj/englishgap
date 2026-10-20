"""Generate original Saturn close-up art from geometry and sparse color statistics.
Reference pixels are used only in local comparison sheets, never the app asset.
python scripts/saturn_lab/render_lines.py output/saturn-ref
"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
work = Path(sys.argv[1])
work.mkdir(parents=True, exist_ok=True)
shape = ROOT / "scripts/saturn_lab/shape"
rng = np.random.default_rng(27)
W, H = 1080, 2344
Y, X = np.mgrid[0:H, 0:W].astype(np.float32)
X = (X + .5) / W
Y = (Y + .5) / W

def smooth(a,b,x):
    t=np.clip((x-a)/(b-a),0,1)
    return t*t*(3-2*t)

# Smooth nested guide curves use the measured inner shoulder and gold/teal tracks.
# The ends extend beyond the frame; no status-bar/icon features or noisy end gradients
# are carried into the final field. These are open Bezier curves, not fitted ellipses.
from scipy.interpolate import PchipInterpolator, LinearNDInterpolator
levels=np.array([0.,.39,1.,1.8])
# Each row: left upper endpoint, top controls, right shoulder, lower controls, left lower endpoint.
guides=np.array([
 [[-1.,.98],[.0,.62],[.62,.55],[.565,.735],[.50,.95],[-.20,1.65],[-1.,2.10]],
 [[-1.,1.05],[.2,.45],[1.22,.24],[1.02,.62],[.78,.924],[-.20,1.90],[-1.,2.50]],
 [[-1.,.78],[.6,.05],[2.20,-.42],[1.8,.65],[1.48,1.37],[-.2,2.65],[-1.,3.30]],
 [[-1.,.30],[1.,-.40],[3.4,-1.1],[2.9,.75],[2.35,1.80],[-.2,3.9],[-1.,4.6]]])
# 拐弯处两段 Bezier 在 pts[3] 相接：把 pts[2]、pts[4] 调到同一条切线上（方向取两侧平均，长度不变），
# 否则金带、外圈在那里各折了 10° 以上，看得出一个“硬拐”
for g in guides:
    d1, d2 = g[3] - g[2], g[4] - g[3]
    tdir = d1 / np.linalg.norm(d1) + d2 / np.linalg.norm(d2); tdir /= np.linalg.norm(tdir)
    g[2] = g[3] - tdir * np.linalg.norm(d1); g[4] = g[3] + tdir * np.linalg.norm(d2)
control=PchipInterpolator(levels,guides,axis=0,extrapolate=True)
uv=np.linspace(-.22,2.,540)  # 曲线加密：三角网线性插值留下的小棱角更细
t=np.linspace(0,1,250)
weights=np.stack([(1-t)**3,3*(1-t)**2*t,3*(1-t)*t*t,t**3],1)
xy=[];values=[]
for u in uv:
    pts=control(u)
    for segment in [pts[:4],pts[3:]]:
        path=weights@segment
        xy.append(path);values.append(np.full(len(path),u))
interpolator=LinearNDInterpolator(np.concatenate(xy),np.concatenate(values),fill_value=2.)
# Interpolate on a fine grid then reconstruct smoothly; coordinates stay resolution independent.
# Padding is essential: nearest-clamped cubic interpolation bends the last rows
# and columns back on themselves, producing visible hooks at screen edges.
pad=32
fy,fx=np.mgrid[-pad:H+pad+4:4,-pad:W+pad+4:4].astype(np.float32)
field=interpolator(fx/W,fy/W).astype(np.float32)
field=ndimage.gaussian_filter(field,1.6)
U=ndimage.map_coordinates(field,[(Y*W+pad)/4,(X*W+pad)/4],order=3,mode="nearest").astype(np.float32)
presence=smooth(-.012,.006,U)*(1-smooth(1.45,1.9,U))
coef='Bezier end continuations'

guy,gux=np.gradient(U)
footprint=np.maximum(np.abs(gux)+np.abs(guy),1e-6)
# Colors are design constants. Sparse hairlines, narrow ribbons and soft band light
# are separate scales; they do not come from sampled wallpaper pixels.
KEYS=[
 (-.02,(.50,.26,.07),.10,95),
 (.00,(.70,.39,.11),.55,135),
 (.18,(.90,.51,.15),.70,190),
 (.24,(.96,.69,.32),1.05,430),
 (.32,(1.,.79,.43),1.20,650),
 (.39,(1.,.81,.48),1.12,650),
 (.46,(.95,.72,.36),1.22,650),
 (.54,(.94,.66,.28),1.05,460),
 (.62,(.83,.40,.20),.78,310),
 (.70,(.70,.20,.32),.80,300),
 (.82,(.50,.19,.45),.68,260),
 (.93,(.25,.30,.49),.62,230),
 (1.00,(.18,.49,.51),.78,250),
 (1.09,(.35,.40,.38),.46,150),
 (1.30,(.31,.35,.36),.25,100),
 (1.90,(.08,.12,.15),.02,35)]
ku=np.array([k[0] for k in KEYS]);kc=np.array([k[1] for k in KEYS]);ka=np.array([k[2] for k in KEYS]);kd=np.array([k[3] for k in KEYS])
N=120000
axis=np.linspace(-.2,2.1,N)
profiles=np.zeros((3,N),np.float32)
u=-.02;count=0;wide_count=0
while u<1.9:
    u+=rng.uniform(.35,1.65)/np.interp(u,ku,kd)
    kind=rng.choice(3,p=[.65,.27,.08])
    # These are widths in ring coordinates, not the same pixel width everywhere.
    width=rng.uniform(.00008,.00025) if kind==0 else rng.uniform(.0003,.0010) if kind==1 else rng.uniform(.0015,.003)
    gain=np.interp(u,[0,.20,.39,.58,.90,1.3,1.9],[1.1,1.0,.9,1.3,1.9,1.5,.9])*np.interp(u,ku,ka)*rng.uniform(.35,1.)
    if kind==2: gain*=.40;wide_count+=1
    lo=max(0,np.searchsorted(axis,u-3*width));hi=min(N,np.searchsorted(axis,u+3*width))
    d=(axis[lo:hi]-u)/width
    profiles[count%3,lo:hi]+=gain*np.exp(-.5*np.abs(d)**(2 if kind==0 else 4))
    count+=1
# Integrate a finite-width profile over each pixel footprint. Fractional endpoints
# avoid the previous impulse table's stair steps and brightness changing with du.
I=np.zeros_like(U)
phi=np.arctan2(Y-.72,X-.50)
for j,profile in enumerate(profiles):
    cumulative=np.r_[0,np.cumsum(profile,dtype=np.float64)]*(axis[1]-axis[0])
    edges=np.r_[axis,axis[-1]+axis[1]-axis[0]]
    half=footprint*.55
    coverage=(np.interp(U+half,edges,cumulative)-np.interp(U-half,edges,cumulative))/(2*half)
    # A small independent long modulation per family; no repeated radial wave bands.
    noise=rng.random((32,64)).astype(np.float32)
    modulation=ndimage.map_coordinates(noise,[(phi+np.pi)*3.5,U*28+j*3],order=3,mode="wrap")
    I+=coverage.astype(np.float32)*(.65+.35*np.clip(modulation,0,1))
C=np.stack([np.interp(U,ku,kc[:,ch]) for ch in range(3)],2).astype(np.float32)
main=np.exp(-.5*((U-.39)/.155)**2)
# Broad amber body with distinct lighter and darker strata, not a single white ridge.
strata=1-.22*np.exp(-.5*((U-.35)/.018)**2)-.28*np.exp(-.5*((U-.47)/.024)**2)
bandlight=(.025*np.interp(U,ku,ka)+.04*main)*strata  # 线之间只留很少的底光：缝隙要暗，才通透
# Golden core is warm cream, not a broad white stripe.
core=main[...,None]*.12
# 线的亮度不再封顶在本色：越亮越往白走（亮线中心近白、外面裹着本色），这是壁纸“通透”的来源
E=I[...,None]*1.25
base=(C*(1-core)+np.array([1.,.94,.73])*core)
ring=base*(1-np.exp(-E))*.92+np.array([1.,.93,.78])*np.clip(E-1.0,0,None)**1.3*.22
ring+=C*bandlight[...,None]
ring*=strata[...,None]*(1+.22*main[...,None])
# Recover color in the lower outer bands without lifting the black sky.
outer_fill=1+.35*smooth(.65,1.1,U)*smooth(.9,1.9,Y)
ring*=presence[...,None]*outer_fill[...,None]
# 颜色略饱和一点
lum=ring.mean(2,keepdims=True); ring=np.clip(lum+(ring-lum)*1.35,0,None)
ring*=np.array([1.04,.98,.86])  # 偏暖：壁纸的金是琥珀色，不是米白
# 泛光：亮的部分晕开一圈（只加亮，不抬黑）
bright=np.clip(ring-.5,0,None)
bloom=ndimage.gaussian_filter(bright,(6,6,0))*.45+ndimage.gaussian_filter(bright,(28,28,0))*.18
ring=ring+bloom

# Smooth side-lit sphere: dim lower-left hemisphere with a fine illuminated rim.
cx,cy,pr=np.load(shape / "planet_fit.npy")
nx,ny=(X-cx)/pr,(Y-cy)/pr
rad=np.hypot(nx,ny)
inside=np.clip((1-rad)*pr*W+.5,0,1)
nz=np.sqrt(np.clip(1-nx*nx-ny*ny,0,1))
# Seven smooth normal-based basis functions, fitted once from unobstructed
# planet color statistics. Only these 21 scalars are retained; no reference pixels.
coeff=np.array([[-7.97557,-6.67615,-.88369],[5.64364,4.71229,.06875],[-6.19954,-5.30559,-.77673],[7.82568,6.49180,1.05307],[-.38361,-.22460,-1.46711],[-3.90193,-3.31791,-.27822],[5.31203,4.50637,1.25215]])
planet=np.zeros((H,W,3),np.float32)
for basis,c in zip([np.ones_like(nx),nx,ny,nz,nx*ny,nx*nz,ny*nz],coeff):planet+=basis[...,None]*c
planet=np.clip(planet,0,1)
diff=np.clip(nx*.72-ny*.66,0,1)
rim=np.exp(-np.maximum(0,1-rad)*W*pr/1.5)*smooth(.15,.85,diff)*inside
planet+=rim[...,None]*np.array([.20,.17,.10])
# Front boundary follows the inner ring; rings behind the sphere stay hidden.
edge=np.array([(-.1,1.454),(0,1.367),(.15,1.226),(.3,1.085),(.45,.933),(.55,.825),(.62,.781)])
edge_y=np.interp(X,edge[:,0],edge[:,1])
front=smooth(edge_y-.006,edge_y+.006,Y)
# Extinguish the hidden sphere gradually across the foreground ring, so no circular
# limb resurfaces underneath the outer bands. Keep translucency in the inner threads.
cover=front*(.38+.62*smooth(.00,.18,U))*presence
sky=np.zeros((H,W,3),np.float32)+np.array([.012,.019,.026])
sky+=np.clip(1-Y/1.3,0,1)[...,None]*np.array([.018,.024,.030])
img=sky*(1-inside[...,None])+planet*inside[...,None]*(1-cover[...,None])
img+=ring*(1-inside[...,None]*(1-front[...,None]))
img=1-np.exp(-np.clip(img,0,None)*1.08)  # 柔和收顶：亮处不硬切成一片白
img=img/(1-np.exp(-1.08))
img=np.clip(img,0,1)
asset=Image.fromarray(np.round(img*255).astype(np.uint8))
out=ROOT/"static/saturn-near.jpg"
asset.save(out,quality=97,subsampling=0)
asset.save(work/"after-20261020.png")
print('lines',count,'narrow ribbons',wide_count,'lower continuation',coef,'asset bytes',out.stat().st_size)
# Reference is read only here, for local review sheets, never for app rendering.
if not (work/"orig.jpg").exists() or not (work/"before-glow.jpg").exists():
    print('App asset generated; local comparison inputs missing, skipping review sheets.')
    sys.exit(0)
ref=Image.open(work/"orig.jpg").convert('RGB')
before=Image.open(work/"before-glow.jpg").convert('RGB')
comparison=Image.new('RGB',(W*3,H+52),'#17141a')
for i,(im,label) in enumerate([(ref,'WALLPAPER'),(before,'BEFORE'),(asset,'AFTER')]):
    comparison.paste(im,(i*W,52));ImageDraw.Draw(comparison).text((i*W+20,16),label,fill='white')
comparison.resize((1620,1198),Image.Resampling.LANCZOS).save(work/"compare-lines3.png")
full=Image.new('RGB',(W*2,H));full.paste(ref,(0,0));full.paste(asset,(W,0))
full.resize((1080,1172),Image.Resampling.LANCZOS).save(work/"cmp_full.png")
locations=[(600,130),(570,450),(50,900),(600,1500),(70,1600)]
rows=[]
for x,y in locations:
    row=Image.new('RGB',(900,300));
    for j,im in enumerate([ref,before,asset]):row.paste(im.crop((x,y,x+300,y+300)),(j*300,0))
    rows.append(row)
crops=Image.new('RGB',(900,300*len(rows)))
for j,row in enumerate(rows):crops.paste(row,(0,j*300))
crops.save(work/"compare-crops-lines3.png")
