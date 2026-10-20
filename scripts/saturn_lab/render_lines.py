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
np.save(work/"U.npy",U)  # 本地分析用（不进 App）
# 石头走的路：每一圈（u 从 -0.1 到 1.5，每 0.025 一圈）沿着同一套引导曲线，上半段（星球后面）+ 下半段（星球前面），
# 各 256 个点，单位屏幕宽、y 向下。手机上石头沿这些路移动，所以和细线一起转
PATH_U=np.arange(-.1,1.5001,.025)
tt=np.linspace(0,1,256); ww=np.stack([(1-tt)**3,3*(1-tt)**2*tt,3*(1-tt)*tt*tt,tt**3],1)
paths=np.stack([np.concatenate([ww@control(u)[:4],ww@control(u)[3:]]) for u in PATH_U]).astype(np.float32)
paths.tofile(ROOT/"static/saturn-ring-paths.bin")
print("paths",paths.shape)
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
 (.60,(.86,.44,.30),.78,310),
 (.66,(.70,.32,.50),.80,300),  # 紫：偏灰的紫，不再是橙红
 (.74,(.56,.30,.62),.72,280),
 (.86,(.36,.32,.58),.66,240),
 (.93,(.24,.46,.58),.80,240),
 (1.00,(.26,.62,.64),1.0,260),  # 青带亮一些
 (1.09,(.35,.40,.38),.46,150),
 (1.30,(.31,.35,.36),.25,100),
 (1.90,(.08,.12,.15),.02,35)]
ku=np.array([k[0] for k in KEYS]);kc=np.array([k[1] for k in KEYS]);ka=np.array([k[2] for k in KEYS]);kd=np.array([k[3] for k in KEYS])
N=120000
axis=np.linspace(-.2,2.1,N)
profiles=np.zeros((3,N),np.float32)
u=-.02;count=0;wide_count=0
# 壁纸外圈的几道暗带（按环坐标量的）：紫色外侧、紫和青之间（最宽最暗）、青带内侧一道窄缝
LANES=[(.738,.758,.3),(.822,.852,.06),(.968,.980,.3)]
def lane(u):
    f=1.
    for a,b,k in LANES:
        f*=1-(1-k)*smooth(a-.008,a,u)*(1-smooth(b,b+.008,u))
    return f
line_u=[];line_w=[]
while u<1.9:
    u+=rng.uniform(.35,1.65)/(np.interp(u,ku,kd)*.8)  # 整体少五分之一
    if rng.random()>lane(u): continue  # 暗带里只留零星几根
    outer=smooth(.62,.9,u)
    below=smooth(.85,.87,u)  # 紫青之间那道暗缝以下：窄丝带（比线宽）
    if below>.5:
        kind=rng.choice(3,p=[.25,.6,.15])
    else:
        kind=rng.choice(3,p=[.65+.25*outer,.27-.2*outer,.08-.05*outer])  # 暗缝以上多是发丝
    # These are widths in ring coordinates, not the same pixel width everywhere.
    width=rng.uniform(.00008,.00025) if kind==0 else rng.uniform(.0003,.0010) if kind==1 else rng.uniform(.0015,.003)
    if below>.5 and kind>0: width=rng.uniform(.0006,.0016)  # 丝带：窄，但明显比线宽
    gain=np.interp(u,[0,.20,.39,.58,.90,1.3,1.9],[1.1,1.0,.9,1.3,1.9,1.5,.9])*np.interp(u,ku,ka)*rng.uniform(.35,1.)
    if kind==2: gain*=.40;wide_count+=1
    gain*=1-.15*smooth(.62,.9,u)  # 外圈发丝略淡
    line_u.append(u);line_w.append(width)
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
# 外圈的线时隐时现（吸积盘边缘那种断续）。每根线有自己的节奏和相位；明暗跟着“沿环位置 phi”走，
# 以后做转动时让 phi 随时间平移（内圈快、外圈慢）就能看出在转。内圈的线保持连续。
line_u=np.array(line_u)
nearest=np.clip(np.searchsorted(line_u,U),1,len(line_u)-1)
nearest=np.where(np.abs(line_u[nearest-1]-U)<np.abs(line_u[nearest]-U),nearest-1,nearest)
# 每根线一个 1..255 的编号（手机着色器里由它算出这根线的节奏、相位、门槛），公式和 saturn-art.js 一致
lr=np.random.default_rng(91)
line_id=lr.integers(1,256,len(line_u)).astype(np.float32)
LID=line_id[nearest]
def fhash(x): return np.mod(np.sin(x)*43758.5453,1.0)
# 沿环的“时间坐标” tau：近处（前面、下方）流得快，绕到土星后面的远处流得慢（约三分之一）。
# v(phi)：phi 从后上方（约 -140°）经右肩（约 20°）到前下方（约 110°）递增
PHI_GRID=np.linspace(-np.pi,np.pi,4097)
V_PHI=.15+.85*smooth(-1.6,1.9,PHI_GRID)**1.3  # 远处约为近处的 0.15；从右肩起一路加速到左下
TAU_GRID=np.concatenate([[0],np.cumsum((1/V_PHI[1:]+1/V_PHI[:-1])/2*np.diff(PHI_GRID))]); TAU_GRID/=TAU_GRID[-1]
def tau_of(phi_): return np.interp(phi_,PHI_GRID,TAU_GRID)
def dash_at(phi_,lid,t=0.):
    freq=5+9*fhash(lid*12.9898); phase=fhash(lid*78.233)*6.283; thr=.22+.23*fhash(lid*37.719)
    pos=tau_of(phi_)*freq*16+phase*10+t
    i=np.floor(pos); f=pos-i; f=f*f*(3-2*f)
    n0=fhash(lid*3.17+np.mod(i,256)*1.731); n1=fhash(lid*3.17+np.mod(i+1,256)*1.731)
    return smooth(thr-.12,thr+.12,n0*(1-f)+n1*f)
dash=dash_at(phi,LID)
amount=.8*smooth(.62,.98,U)
I_full=I.copy()
I_base=I*(1-amount)            # 外圈会闪的那部分去掉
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
# 真实土星的表面：和赤道平行的浅色区、深色带，带的边缘有一点波动，带里有沿经度拉长的细纹。
# 赤道方向按环的倾斜定（环面法线在屏幕上指向左上，北极略朝向镜头）；明暗只差几个百分点，保持柔和
pole=np.array([-.68,-.73,.12]); pole/=np.linalg.norm(pole)
lat=nx*pole[0]+ny*pole[1]+nz*pole[2]                      # -1..1
east=np.cross(pole,[0,0,1.]); east/=np.linalg.norm(east); north2=np.cross(pole,east)
lon=np.arctan2(nx*north2[0]+ny*north2[1]+nz*north2[2],nx*east[0]+ny*east[1]+nz*east[2])
br=np.random.default_rng(11)
warp=ndimage.map_coordinates(br.random((24,48)).astype(np.float32),[(lat+1)*11.5,(lon+np.pi)/(2*np.pi)*47],order=3,mode="wrap")
latw=lat+.018*(warp-.5)                                    # 带的边缘轻微起伏
prof=np.zeros_like(latw)
for f,a,ph in [(5.5,.045,br.uniform(0,6.3)),(9,.035,br.uniform(0,6.3)),(14,.025,br.uniform(0,6.3)),(23,.014,br.uniform(0,6.3)),(37,.008,br.uniform(0,6.3))]:
    prof+=a*np.sin(latw*f+ph)
fine=ndimage.map_coordinates(br.random((64,24)).astype(np.float32),[(latw+1)*31.5,(lon+np.pi)/(2*np.pi)*23],order=3,mode="wrap")
prof+=.018*(fine-.5)
eq=np.exp(-(lat/.12)**2)*.035                              # 赤道带略亮
band=1+1.7*prof+eq
tint=np.stack([np.ones_like(prof),1+1.0*prof,1+2.2*prof],2)  # 暗带偏褐，亮区偏米白
polar=1-.18*np.clip((np.abs(lat)-.75)/.25,0,1)               # 两极略暗、偏灰
# 青灰色的风带（像木星那样一眼看得出）：几条宽窄不一的带，边缘随经度起伏，带里有细纹
grey=np.zeros_like(lat)
for c0,w0,k in [(-.38,.07,.85),(-.16,.035,.6),(.12,.05,.75),(.33,.03,.55),(.52,.06,.7)]:
    edge_w=.012*(ndimage.map_coordinates(br.random((8,32)).astype(np.float32),[np.full_like(lat,3.5),(lon+np.pi)/(2*np.pi)*31],order=3,mode="wrap")-.5)
    d=np.abs(latw+edge_w-c0)/w0
    grey=np.maximum(grey,k*np.clip(1.25-d,0,1)**1.5)
grey*=.85+.3*fine
planet=planet*band[...,None]*tint*polar[...,None]
lumP=planet.mean(2,keepdims=True)
greyc=lumP*np.array([.78,.92,1.0])*1.02                         # 同样明暗，换成青灰
planet=np.clip(planet*(1-.75*grey[...,None])+greyc*(.75*grey[...,None]),0,1)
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
# 被前面环挡住的星球换成夜空（不是纯黑），线变稀以后不会露出星球的圆边

def compose(I):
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
    lum=ring.mean(2,keepdims=True); sat=(1.35-.4*smooth(.55,.85,U))[...,None]; ring=np.clip(lum+(ring-lum)*sat,0,None)
    ring*=np.array([1.04,.98,.86])  # 偏暖：壁纸的金是琥珀色，不是米白
    # 泛光：亮的部分晕开一圈（只加亮，不抬黑）
    bright=np.clip(ring-.5,0,None)
    bloom=ndimage.gaussian_filter(bright,(6,6,0))*.45+ndimage.gaussian_filter(bright,(28,28,0))*.18
    ring=ring+bloom

    img=sky*(1-inside[...,None])+planet*inside[...,None]*(1-cover[...,None])+sky*(inside*cover)[...,None]
    img+=ring*(1-inside[...,None]*(1-front[...,None]))
    img=1-np.exp(-np.clip(img,0,None)*1.08)  # 柔和收顶：亮处不硬切成一片白
    img=img/(1-np.exp(-1.08))
    img=np.clip(img,0,1)
    return img
A0=compose(I_base)
A1=compose(I_full)
B=np.clip(A1-A0,0,1)  # 外圈会闪那部分线的亮度（全亮时）
# 静态预览 = 手机上 t=0 的样子：A0 + B ×（.25 + .75 × dash）
img=np.clip(A0+B*(.25+.75*dash)[...,None],0,1)
Image.fromarray(np.round(A0*255).astype(np.uint8)).save(ROOT/"static/saturn-near-base.jpg",quality=96,subsampling=0)
Image.fromarray(np.round(np.clip(B*2,0,1)*255).astype(np.uint8)).save(ROOT/"static/saturn-near-flick.jpg",quality=94,subsampling=0)
# 数据图：R、G = 沿环的时间坐标 tau（16 位），B = 线的编号，A = 暂不用
ph=np.clip(tau_of(phi),0,1)*65535  # 存 tau（不是 phi）：手机上流动按它走，近快远慢
data=np.stack([ph//256,ph%256,np.where(amount>0.001,LID,0),np.full_like(ph,255)],2).astype(np.uint8)
Image.fromarray(data,"RGBA").save(ROOT/"static/saturn-near-data.png",optimize=True)
asset=Image.fromarray(np.round(img*255).astype(np.uint8))
out=work/"saturn-near-preview.jpg"  # 静态预览（t=0）；App 用的是 base / flick / data 三张
asset.save(out,quality=97,subsampling=0)
asset.save(work/"after-20261020.png")
print('lines',count,'narrow ribbons',wide_count,'lower continuation',coef,'asset bytes',out.stat().st_size)
# Reference is read only here, for local review sheets, never for app rendering.
if not (work/"orig.jpg").exists() or not (work/"before-hair.jpg").exists():
    print('App asset generated; local comparison inputs missing, skipping review sheets.')
    sys.exit(0)
ref=Image.open(work/"orig.jpg").convert('RGB')
before=Image.open(work/"before-hair.jpg").convert('RGB')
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

# 细线的位置（环坐标 u）：手机上星点挂在这些线上走，远处贴着线、近处散开一点
np.array(line_u,np.float32).tofile(ROOT/"static/saturn-ring-lines.bin")
