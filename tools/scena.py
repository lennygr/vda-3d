import bpy,sys,os,numpy as np,time
sys.path.insert(0,'tools'); import tempo as Tm
from mathutils import Matrix
a=sys.argv[1:]; fmt=a[0]; frames=eval(a[1]); scala=float(a[2]) if len(a)>2 else 1; camp=int(a[3]) if len(a)>3 else 48; out=a[4] if len(a)>4 else 'fr'
os.makedirs(out,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True); S=bpy.context.scene
g=np.load('lav/geo.npz'); tr=np.load('lav/terra.npz'); O=Tm.O; LG=bool(os.environ.get('LEGGERO')); T_='lav/leg_' if LG else 'lav/'
def km(p): return (p-O)/1e3
def maglia(nome,V,quad=None,tri=None,loops=None,mat=0,uv=None,liscia=False):
    m=bpy.data.meshes.new(nome); m.vertices.add(len(V)); m.vertices.foreach_set('co',np.asarray(V,'f4').ravel())
    L=[];n=[]
    if quad is not None and len(quad): L.append(np.asarray(quad,'i4').ravel()); n.append(np.full(len(quad),4,'i4'))
    if tri is not None and len(tri): L.append(np.asarray(tri,'i4').ravel()); n.append(np.full(len(tri),3,'i4'))
    if loops is not None: L.append(np.asarray(loops[0],'i4')); n.append(np.asarray(loops[1],'i4'))
    L=np.concatenate(L);n=np.concatenate(n); m.loops.add(len(L)); m.loops.foreach_set('vertex_index',L)
    m.polygons.add(len(n)); m.polygons.foreach_set('loop_start',np.concatenate([[0],np.cumsum(n)[:-1]]).astype('i4'))
    m.update(calc_edges=True)
    if liscia: m.shade_smooth()
    if uv is not None: m.attributes.new('uvp','FLOAT_VECTOR','POINT').data.foreach_set('vector',np.column_stack([uv,np.zeros(len(uv))]).astype('f4').ravel())
    o=bpy.data.objects.new(nome,m); S.collection.objects.link(o); m.materials.append(mat); return o
FOSCHIA=(.50,.66,.88)
def materiale(nome,img=None,col=None,emis=None,muri=False,ruv=.95,strati=False):
    m=bpy.data.materials.new(nome); m.use_nodes=True; N=m.node_tree.nodes; K=m.node_tree.links; N.clear()
    o=N.new('ShaderNodeOutputMaterial')
    if emis: s=N.new('ShaderNodeEmission'); s.inputs[0].default_value=(*emis[0],1); s.inputs[1].default_value=emis[1]
    else:
        s=N.new('ShaderNodeBsdfDiffuse')
        if img:
            t=N.new('ShaderNodeTexImage'); t.image=bpy.data.images.load(os.path.abspath(img),check_existing=True); t.extension='EXTEND'
            at=N.new('ShaderNodeAttribute'); at.attribute_name='uvp'; K.new(at.outputs['Vector'],t.inputs[0]); c=t.outputs[0]
            if muri:
                ge=N.new('ShaderNodeNewGeometry'); sp=N.new('ShaderNodeSeparateXYZ'); K.new(ge.outputs['True Normal'],sp.inputs[0])
                gt=N.new('ShaderNodeMath'); gt.operation='LESS_THAN'; gt.inputs[1].default_value=.5; K.new(sp.outputs[2],gt.inputs[0])
                ri=N.new('ShaderNodeValToRGB'); wn=N.new('ShaderNodeNewGeometry'); K.new(wn.outputs['Random Per Island'],ri.inputs[0])
                E=ri.color_ramp.elements; E[0].color=(.52,.40,.27,1); E[1].color=(.55,.50,.44,1); e=E.new(.4); e.color=(.62,.47,.33,1); e=E.new(.7); e.color=(.44,.42,.40,1)
                mx=N.new('ShaderNodeMix'); mx.data_type='RGBA'; K.new(gt.outputs[0],mx.inputs[0]); K.new(c,mx.inputs[6]); K.new(ri.outputs[0],mx.inputs[7]); c=mx.outputs[2]
            K.new(c,s.inputs[0])
        elif strati:
            ge=N.new('ShaderNodeNewGeometry'); mp=N.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value=(2.2,2.2,22); K.new(ge.outputs['Position'],mp.inputs[0])
            no=N.new('ShaderNodeTexNoise'); no.inputs['Scale'].default_value=1; no.inputs['Detail'].default_value=9; K.new(mp.outputs[0],no.inputs[0])
            ri=N.new('ShaderNodeValToRGB'); K.new(no.outputs[0],ri.inputs[0]); E=ri.color_ramp.elements; E[0].position=.3;E[0].color=(.10,.06,.035,1);E[1].position=.7;E[1].color=(.36,.25,.15,1); K.new(ri.outputs[0],s.inputs[0])
        else: s.inputs[0].default_value=(*col,1)
    lp=N.new('ShaderNodeLightPath')
    def mt(op,x,y=None):
        q=N.new('ShaderNodeMath'); q.operation=op
        for k,v in enumerate((x,y)):
            if v is None: continue
            if isinstance(v,(int,float)): q.inputs[k].default_value=v
            else: K.new(v,q.inputs[k])
        return q.outputs[0]
    x=mt('MAXIMUM',mt('SUBTRACT',lp.outputs['Ray Length'],24.),0.)
    x=mt('POWER',mt('DIVIDE',x,400. if emis else 105.),1.25)
    x=mt('SUBTRACT',1.,mt('EXPONENT',mt('MULTIPLY',x,-1.)))
    hz=mt('MULTIPLY',x,lp.outputs['Is Camera Ray'])
    fo=N.new('ShaderNodeEmission'); fo.inputs[0].default_value=(*FOSCHIA,1); fo.inputs[1].default_value=.95
    mi=N.new('ShaderNodeMixShader'); K.new(hz,mi.inputs[0]); K.new(s.outputs[0],mi.inputs[1]); K.new(fo.outputs[0],mi.inputs[2]); K.new(mi.outputs[0],o.inputs[0]); return m
def uv(p,x0,y0,x1,y1): return np.column_stack([(p[:,0]-x0)/(x1-x0),(p[:,1]-y0)/(y1-y0)])
RM=(504000,5024000,526000,5044000);RB=(408000,5025000,440000,5057000);RA=(385000,5005000,535000,5095000)
mA=materiale('ampio',T_+'t_ampio.jpg');mB=materiale('biella',T_+'t_bi.jpg');mM=materiale('milano',T_+'t_mi.jpg');mE=materiale('edifici',T_+'t_mi.jpg',muri=True)
mT=materiale('terra',strati=True);mL=materiale('luce',emis=((1.,.42,.04),3.2))
def gr(Z,R,r,buchi=()):
    h,w=Z.shape; X,Y=np.meshgrid(R[0]+np.arange(w)*r,R[1]+np.arange(h)*r); P=np.column_stack([X.ravel(),Y.ravel()])
    i=np.arange(h*w).reshape(h,w); q=np.stack([i[:-1,:-1],i[:-1,1:],i[1:,1:],i[1:,:-1]],-1).reshape(-1,4)
    cx=(X[:-1,:-1]+r/2).ravel();cy=(Y[:-1,:-1]+r/2).ravel(); k=np.ones(len(q),bool)
    for b in buchi: k&=~((cx>b[0])&(cx<b[2])&(cy>b[1])&(cy<b[3]))
    return P,Z.ravel(),q[k]
pA=2 if LG else 1; pB=3 if LG else 1
if LG: tr={'Z':tr['Z'][::2,::2],'Z2':tr['Z2'][:-1:3,:-1:3],'ins':tr['ins'][:-1:3,:-1:3]}
P,Z,q=gr(tr['Z'],RA,100*pA,(RM,RB)); maglia('ampio',np.column_stack([km(P),Z/1e3]),q,mat=mA,uv=uv(P,*RA),liscia=True)
P,ZB,q=gr(tr['Z2'],RB,20*pB); VB=np.column_stack([km(P),ZB/1e3]).astype('f4'); oB=maglia('biella',VB,q,mat=mB,uv=uv(P,*RB),liscia=True)
ins=tr['ins'].ravel(); cN=(Tm.C0+Tm.OFF); rB=np.hypot(*(VB[ins,:2]-cN).T)
del P,q
f=g['of']; t=f[:,3]<0; maglia('fuori',np.column_stack([km(g['ov']),g['ov_m']/1e3]),f[~t],f[t][:,:3],mat=mM,uv=uv(g['ov'],*RM),liscia=True)
f=g['cf']; t=f[:,3]<0; cxy=km(g['cv']); oC=maglia('citta',np.column_stack([cxy,g['cv_m']/1e3]),f[~t],f[t][:,:3],mat=mM,uv=uv(g['cv'],*RM),liscia=True)
rC=np.hypot(*(cxy-Tm.C0).T)
R=km(g['ring']); n=len(R); i=np.arange(n);j=(i+1)%n; rR=np.hypot(*(R-Tm.C0).T); rm=g['ring_m']/1e3; rb=g['ring_b']/1e3
oW=maglia('fianchi',np.zeros((2*n,3)),np.column_stack([i,j,j+n,i+n]),mat=mT)
from shapely.geometry import Polygon; import shapely
tri=[]; idx={(round(x,6),round(y,6)):k for k,(x,y) in enumerate(R)}
for p in shapely.constrained_delaunay_triangles(Polygon(R)).geoms: tri.append([idx[(round(x,6),round(y,6))] for x,y in list(p.exterior.coords)[:3]])
oF=maglia('fondo',np.zeros((n,3)),tri=tri,mat=mT)
maglia('fossa',np.vstack([np.column_stack([R,rm]),np.column_stack([R,rm-.3])]),np.column_stack([i+n,j+n,j,i]),mat=mT); maglia('fossa2',np.column_stack([R,rm-.3]),tri=tri,mat=mT)
# bordo luminoso: nastro
t1=np.roll(R,-1,0)-np.roll(R,1,0); nn=np.column_stack([t1[:,1],-t1[:,0]])/np.hypot(*t1.T)[:,None]
LW=.034; HW=.03
def nastro(z,xy=0): 
    a=R+xy; return np.vstack([np.column_stack([a+nn*LW,z]),np.column_stack([a,z+HW]),np.column_stack([a-nn*LW,z])])
qn=np.vstack([np.column_stack([i,j,j+n,i+n]),np.column_stack([i+n,j+n,j+2*n,i+2*n])])
oL=maglia('bordo',nastro(rm),qn,mat=mL); oL2=maglia('traccia',nastro(rm),qn,mat=mL)
# edifici
bv=g['bv'];inb=g['bin'];bz=g['bz']/1e3;bb=g['bcen_b']/1e3;bxy=km(bv[:,:2]);bh=np.where(bv[:,2]>0,bv[:,2]/1e3,-.012); btn=g['btn'];bt=g['bt'];bw=g['bw']
def edif(sel,nome):
    mp=np.cumsum(sel)-1; w=bw[sel[bw[:,0]]]; st=np.concatenate([[0],np.cumsum(btn)[:-1]]); k=sel[bt[st]]; lm=np.repeat(k,btn)
    return maglia(nome,np.column_stack([bxy[sel],(bz+bh)[sel]]),mp[w],loops=(mp[bt[lm]],btn[k]),mat=mE,uv=uv(bv[sel],*RM))
oE=edif(inb,'edifici'); edif(~inb,'edifici_fuori')
rE=np.hypot(*(km(g['bc'][inb])-Tm.C0).T); bz1=bz[inb];bb1=bb[inb];bh1=bh[inb];bxy1=bxy[inb]
def metti(o,xy,z):
    o.data.vertices.foreach_set('co',np.column_stack([xy,z]).astype('f4').ravel()); o.data.update()
SU=.022
_st=[None]
def aggiorna(t,D):
    global LW,HW
    LW=float(np.clip(D*.00115,.008,.04)); HW=LW*.9
    oF.hide_render=t>17.8
    k=0 if t<3.6 else(1 if t>21.2 else t)
    if k==_st[0]:
        a=Tm.adagio(t,rR); z=(rm+Tm.quota(t))*(1-a)+(rb+SU)*a; v=nastro(z); oL.data.vertices.foreach_set('co',v.astype('f4').ravel()); oL.data.update(); return
    _st[0]=k
    q=Tm.quota(t); d=lambda r:Tm.adagio(t,r)
    mv=Tm.OFF*Tm.corsa(t)
    for o in(oC,oW,oF,oL,oE): o.location=(*mv,0)
    a=d(rC); metti(oC,cxy,(g['cv_m']/1e3+q)*(1-a)+(g['cv_b']/1e3+SU)*a)
    a=d(rR); z=(rm+q)*(1-a)+(rb+SU)*a; metti(oW,np.vstack([R,R]),np.concatenate([z-Tm.spess(t),z])); metti(oF,R,z-Tm.spess(t)); 
    v=nastro(z); oL.data.vertices.foreach_set('co',v.astype('f4').ravel()); oL.data.update()
    a=d(rE); metti(oE,bxy1,(bz1+q)*(1-a)+(bb1+SU)*a+bh1)
    # il terreno sotto la citta' si abbassa quando e' coperto
    v=VB.copy(); v[ins,2]-=.12*np.clip((d(rB)-.6)/.4,0,1); oB.data.vertices.foreach_set('co',v.ravel()); oB.data.update()
    # la sagoma di arrivo si accende sul terreno
    vis=11.5<t<20.2; oL2.hide_render=not vis
    if vis:
        k=Tm.ss((t-11.5)/1.5); v=nastro(rb+.01-(1-k)*.2,Tm.OFF); oL2.data.vertices.foreach_set('co',v.astype('f4').ravel()); oL2.data.update()
# luce e cielo
su=bpy.data.lights.new('sole','SUN'); su.energy=4.3; su.angle=.012; su.color=(1,.93,.82); so=bpy.data.objects.new('sole',su); S.collection.objects.link(so)
from math import radians as rad
so.rotation_euler=(rad(90-36),0,rad(180-212))
w=bpy.data.worlds.new('cielo'); S.world=w; w.use_nodes=True; N=w.node_tree.nodes;K=w.node_tree.links; N.clear()
o=N.new('ShaderNodeOutputWorld');b=N.new('ShaderNodeBackground');tc=N.new('ShaderNodeTexCoord');sp=N.new('ShaderNodeSeparateXYZ');ri=N.new('ShaderNodeValToRGB')
K.new(tc.outputs['Generated'],sp.inputs[0]);K.new(sp.outputs[2],ri.inputs[0]);K.new(ri.outputs[0],b.inputs[0]);K.new(b.outputs[0],o.inputs[0])
E=ri.color_ramp.elements;E[0].position=0;E[0].color=(*FOSCHIA,1);E[1].position=.45;E[1].color=(.10,.24,.62,1);e=E.new(.10);e.color=(.36,.54,.83,1); b.inputs[1].default_value=.95
cam=bpy.data.cameras.new('c');co=bpy.data.objects.new('c',cam);S.collection.objects.link(co);S.camera=co;cam.clip_end=1000;cam.clip_start=.1;cam.sensor_fit='VERTICAL'
S.render.engine='CYCLES';cy=S.cycles;cy.device='CPU';cy.samples=camp;cy.use_adaptive_sampling=True;cy.adaptive_threshold=.03;cy.max_bounces=1;cy.diffuse_bounces=1;cy.use_denoising=True;cy.denoiser='OPENIMAGEDENOISE';cy.sample_clamp_indirect=4
S.render.use_persistent_data=True
W,H=Tm.FMT[fmt][:2];S.render.resolution_x=int(W*scala);S.render.resolution_y=int(H*scala)
S.view_settings.view_transform='AgX';S.view_settings.look='AgX - High Contrast';S.view_settings.exposure=.3
S.render.image_settings.file_format='JPEG';S.render.image_settings.quality=96
for f in frames:
    t0=time.time(); p,Rm,fv=Tm.camera(f,fmt); aggiorna(f/Tm.FPS,float(np.exp(np.log(Tm._c[f,2])))); M=np.eye(4);M[:3,:3]=Rm;M[:3,3]=p; co.matrix_world=Matrix(M.tolist());cam.angle_y=fv
    fp=os.path.abspath(f'{out}/{fmt}_{f:04d}.jpg');S.render.filepath=fp;bpy.ops.render.render(write_still=True);print('FOTOGRAMMA',f,round(time.time()-t0,1),flush=True)
