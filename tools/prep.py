"""Prepara i dati: allineamento, maglie e texture. Uscita: lav/"""
import json,lzma,numpy as np,cv2,os,sys
from scipy.ndimage import map_coordinates
import shapely
from shapely.geometry import shape,Polygon,box,Point,LineString
from shapely.ops import unary_union
from shapely.affinity import translate
from pyproj import Transformer
os.makedirs('lav',exist_ok=True)
T=Transformer.from_crs(4326,32632,always_xy=True)
def utm(g): return shapely.transform(g,lambda a:np.column_stack(T.transform(a[:,0],a[:,1])))
def leggi(f):
    with lzma.open(f'dati/{f}.seq.xz','rt') as h:
        for l in h: yield json.loads(l.lstrip('\x1e'))
O=np.array([470000.,5035000.])   # origine scena; 1 unita' = 1 km
z=np.load('dati/dem.npz'); AM=z['ampio'].astype('f4'); BI=z['biella'].astype('f4')/10; MI=z['milano'].astype('f4')/10
def campiona(G,x0,y1,r,x,y): return map_coordinates(G,[(y1-np.asarray(y))/r-.5,(np.asarray(x)-x0)/r-.5],order=1,mode='nearest')
def zB(x,y): return campiona(BI,402000,5064000,10,x,y)
def zM(x,y): return campiona(MI,504000,5044000,10,x,y)
def zA(x,y): return campiona(AM,385000,5095000,30,x,y)
# ---- confine
mil=None;bi=None
for f in leggi('mix'):
    p=f['properties']
    if p.get('boundary')=='administrative' and p.get('admin_level')=='8' and p.get('name')=='Milano' and 'Polygon' in f['geometry']['type']: mil=utm(shape(f['geometry'])).buffer(0)
print('area km2',mil.area/1e6,mil.geom_type)
if mil.geom_type!='Polygon': mil=max(mil.geoms,key=lambda g:g.area)
mil=Polygon(mil.exterior); mil=mil.simplify(8)
L=lambda lo,la: np.array(T.transform(lo,la))
# cresta della Serra: massimo di quota lungo sezioni perpendicolari
a,b=np.array([414800.,5041200.]),np.array([427000.,5032700.]); d=(b-a)/np.hypot(*(b-a)); n=np.array([-d[1],d[0]])
cr=[]
for s in np.linspace(0,1,40):
    q=a+(b-a)*s; t=np.arange(-2200,2201,20); P=q+t[:,None]*n; h=zB(P[:,0],P[:,1]); cr.append(P[h.argmax()])
cr=np.array(cr)
P={'Cossila':L(8.0414,45.5781),'Verrone':L(8.119,45.5037),'Baraggia':np.array([433300.,5041500.])}
c=mil.centroid; best=(-1e9,)
def marg(N,q): p=Point(q); return (1 if N.contains(p) else -1)*N.exterior.distance(p)
for step,R,c0 in ((500,7000,(424500.,5040500.)),(50,500,None)):
    if c0 is None: c0=best[1]
    for dx in np.arange(-R,R+1,step):
        for dy in np.arange(-R,R+1,step):
            N=translate(mil,c0[0]+dx-c.x,c0[1]+dy-c.y); shapely.prepare(N)
            s=min([marg(N,q) for q in P.values()]+[max(marg(N,q) for q in cr[::3])])
            if s>best[0]: best=(s,(c0[0]+dx,c0[1]+dy))
print('margine m',best)
off=np.array(best[1])-[c.x,c.y]; N=translate(mil,*off)
print('spostamento km',off/1e3,np.hypot(*off)/1e3)
inn=[(marg(N,q),i) for i,q in enumerate(cr)]; k=max(inn)[1]
# --- maglia citta'
C=50.
def celle(poly,x0,y0,x1,y1,dentro):
    xs=np.arange(x0,x1,C); ys=np.arange(y0,y1,C); X,Y=np.meshgrid(xs,ys); X=X.ravel();Y=Y.ravel()
    bx=shapely.box(X,Y,X+C,Y+C); shapely.prepare(poly)
    full=shapely.contains(poly,bx); tocca=shapely.intersects(poly,bx)
    q=full if dentro else ~tocca; mist=tocca&~full
    V={};vv=[];F=[]
    def vid(x,y):
        k=(round(x,2),round(y,2))
        if k not in V: V[k]=len(vv); vv.append(k)
        return V[k]
    for x,y in zip(X[q],Y[q]): F.append((vid(x,y),vid(x+C,y),vid(x+C,y+C),vid(x,y+C)))
    for g in bx[mist]:
        r=g.intersection(poly) if dentro else g.difference(poly)
        for e in getattr(r,'geoms',[r]):
            if e.geom_type!='Polygon' or e.area<1: continue
            for t in shapely.constrained_delaunay_triangles(e).geoms:
                co=list(shapely.geometry.polygon.orient(t).exterior.coords)[:3]; F.append(tuple(vid(*w) for w in co)+(-1,))
    return np.array(vv),np.array(F,dtype='i4')
cv,cf=celle(mil,504000,5024000,526000,5044000,True); ov,of=celle(mil,504000,5024000,526000,5044000,False)
ring=np.array(shapely.segmentize(mil.exterior,40).coords)[:-1]
if not shapely.is_ccw(mil.exterior): ring=ring[::-1]
print('citta',len(cv),len(cf),'fuori',len(ov),len(of),'anello',len(ring))
# ---- edifici
rng=np.random.default_rng(3); duomo=L(9.1919,45.4642); shapely.prepare(mil)
bv=[];bfw=[];bft=[];bb=[];bc=[];bi_=[];nb=0
import re
def num(s):
    m=re.match(r'\s*([\d.]+)',str(s)); return float(m[1]) if m else None
nin=0;top=[]
for f in leggi('mib'):
    p=f['properties']
    g0=shape(f['geometry'])
    for g in getattr(g0,'geoms',[g0]):
        g=utm(g).simplify(1.2)
        if g.geom_type!='Polygon' or g.area<45: continue
        cc=g.centroid
        if not(504300<cc.x<525700 and 5024300<cc.y<5043700): continue
        h=num(p.get('height','')) ; l=num(p.get('building:levels',''))
        if not h: h=l*3.3+1 if l else None
        if not h:
            r=np.hypot(cc.x-duomo[0],cc.y-duomo[1])/1e3; ty=p.get('building','')
            if ty in('garage','garages','shed','roof','hut','service','kiosk'): h=3
            elif ty in('industrial','warehouse','retail','commercial','supermarket','train_station') or g.area>6000: h=rng.uniform(8,13)
            elif g.area<130: h=rng.uniform(4,8)
            else: h=np.clip(rng.normal(23-1.5*min(r,8),4),6,32)
        h=min(h,235); dentro=mil.contains(cc)
        if dentro and h>120: top.append((round(h),p.get('name')))
        r=np.array(shapely.geometry.polygon.orient(g).exterior.coords)[:-1]; m=len(r)
        if m<3 or m>200: continue
        mz=float(h)
        bv.append(np.column_stack([r,np.zeros(m)])); bv.append(np.column_stack([r,np.full(m,mz)]))
        i=np.arange(m); j=(i+1)%m
        bfw.append(np.column_stack([i,j,j+m,i+m])+nb); bft.append(np.arange(m)+m+nb)
        bc+=[(cc.x,cc.y)]*(2*m); bi_+=[dentro]*(2*m); nb+=2*m; nin+=dentro
print('edifici in citta',nin,'vertici',nb,sorted(top,key=lambda t:-t[0])[:12])
bv=np.concatenate(bv)
np.savez('lav/geo.npz',O=O,off=off,cv=cv,cf=cf,ov=ov,of=of,ring=ring,cv_m=zM(*cv.T),cv_b=zB(*(cv+off).T),ov_m=zM(*ov.T),ring_m=zM(*ring.T),ring_b=zB(*(ring+off).T),
  bv=bv,bw=np.concatenate(bfw),bt=np.concatenate(bft),btn=np.array([len(t) for t in bft]),bz=zM(*np.array(bc).T).astype("f4"),bcen_b=zB(*(np.array(bc)+off).T).astype('f4'),bin=np.array(bi_),bc=np.array(bc))
# ---- terreno
def griglia(x0,y0,x1,y1,r,fn):
    xs=np.arange(x0,x1+1,r);ys=np.arange(y0,y1+1,r);X,Y=np.meshgrid(xs,ys); return X,Y,fn(X.ravel(),Y.ravel()).reshape(X.shape)
X,Y,Z=griglia(385000,5005000,535000,5095000,100,zA); 
X2,Y2,Z2=griglia(408000,5025000,440000,5057000,20,zB)
b=np.minimum.reduce([X2-408000,440000-X2,Y2-5025000,5057000-Y2]); w=np.clip(b/600,0,1)  # raccordo col terreno ampio
ZA2=campiona(Z[::-1],384950,5095050,100,X2.ravel(),Y2.ravel()).reshape(X2.shape); Z2=Z2*w+ZA2*(1-w)
# fascia di raccordo anche attorno a Milano
shapely.prepare(N); sd=np.zeros(X2.shape,'f4'); pp=shapely.points(X2.ravel(),Y2.ravel()); ins=shapely.contains(N.buffer(-60),pp).reshape(X2.shape)
np.savez('lav/terra.npz',Z=Z.astype('f4'),Z2=Z2.astype('f4'),ins=ins)
lab={'Cossila':P['Cossila'],'Verrone':P['Verrone'],'Baraggia':P['Baraggia'],'Serra':cr[k],'Biella':L(8.0543,45.5664)}
json.dump({'off':off.tolist(),'dist_km':float(np.hypot(*off)/1e3),'area':mil.area/1e6,'margini':{q:float(marg(N,v)) for q,v in lab.items()},'punti':{q:[float(v[0]),float(v[1]),float(zB([v[0]],[v[1]])[0])] for q,v in lab.items()},'duomo':duomo.tolist(),'cresta':cr.tolist()},open('lav/info.json','w'),indent=1)
print(open('lav/info.json').read()[:900])
# ---- texture: colori Sentinel-2 + dettaglio ortofoto (a strisce, per la memoria)
S=cv2.imread('dati/s2.jpg')
def tono(i):
    i=np.clip(i,0,1); i=1-(1-i)**1.35; i=i**.86
    g=i.mean(2,keepdims=True); return (np.clip(g+(i-g)*1.02,0,1)*255).astype('u1')
x0,x1,y0,y1=[int(v) for v in((412-385)*100,(421-385)*100,(5095-5053)*100,(5095-5045.5)*100)]
R=S[y0:y1,x0:x1].copy(); nub=cv2.dilate((R.min(2)>205).astype('u1'),np.ones((15,15)))
S[y0:y1,x0:x1]=cv2.inpaint(R,nub,9,cv2.INPAINT_TELEA)
cv2.imwrite('lav/t_ampio.jpg',np.vstack([tono(S[k:k+1000].astype('f4')/255) for k in range(0,9000,1000)]),[1,94])
def fondi(nome,x0,y0,x1,y1,forza,out):
    O8=cv2.imread(f'dati/{nome}.jpg'); H,W=O8.shape[:2]; res=(x1-x0)/W; k=10/res
    s8=S[int((5095000-y1)/10):int((5095000-y0)/10),int((x0-385000)/10):int((x1-385000)/10)]
    s8=cv2.resize(s8,(W,H),interpolation=cv2.INTER_CUBIC); fin=[]; sg=14/res; pad=40
    bx=np.minimum(np.arange(W),np.arange(W)[::-1])*res
    for r0 in range(0,H,1000):
        a=max(0,r0-pad); b=min(H,r0+1000+pad); o=O8[a:b].astype('f4')/255; s=s8[a:b].astype('f4')/255
        l=o.mean(2); bl=cv2.GaussianBlur(l,(0,0),sg); det=np.clip((l+.04)/(bl+.04),.35,2.2)**forza
        cro=o/(l[...,None]+.05); cro=np.clip(cro/(cv2.GaussianBlur(cro,(0,0),sg)+1e-3),.7,1.4)
        r=np.clip(s,.01,1)*det[...,None]*cro
        yy=np.arange(a,b); by=np.minimum(yy,H-1-yy)*res
        w=np.clip(np.minimum(by[:,None],bx[None])/800,0,1)[...,None].astype('f4'); r=r*w+s*(1-w)
        fin.append(tono(r[r0-a:r0-a+min(1000,H-r0)]))
    cv2.imwrite(out,np.vstack(fin),[1,93])
fondi('orto_mi',504000,5024000,526000,5044000,.75,'lav/t_mi.jpg')
fondi('orto_bi',408000,5025000,440000,5057000,.8,'lav/t_bi.jpg')
