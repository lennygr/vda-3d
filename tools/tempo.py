"""Regia: tempi, posizione della citta', telecamera (unita' = km)."""
import numpy as np, json
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d
FPS=30; DUR=30.; NF=900
I=json.load(open('lav/info.json')); O=np.array([470000.,5035000.])
OFF=np.array(I['off'])/1e3
C0=np.array([515.2,5034.45])-O/1e3
def ss(x): x=np.clip(x,0,1); return x*x*x*(x*(6*x-15)+10)
def corsa(t): return ss((t-6.0)/(16.6-6.0))
def quota(t): # altezza del piano della citta' sopra la quota originale
    return 3.4*ss((t-3.6)/4.2)-2.35*ss((t-15.6)/3.0)
def adagio(t,r): return ss((t-18.0-r*.075)/1.5)      # r = km dal centro
def spess(t): return .30
K=np.array([ # t, azimut da cui guarda, elevazione, distanza, quota bersaglio
 [0,150,17,5.2,.12],[1.3,143,20,8,.12],[3.8,128,33,26,.3],[7,127,23,28.5,2.4],[11,117,18,33,2.3],[15.5,128,21,32,1.6],[19,146,24,27,.7],
 [22.6,166,15.5,11.5,.5],[25.6,184,33,25,.4],[28.4,180.3,66,31.5,.4],[30,180,71,32.5,.4]],float); K[:,3]=np.log(K[:,3])
tt=np.arange(NF)/FPS
_c=np.stack([gaussian_filter1d(PchipInterpolator(K[:,0],K[:,i])(tt),14,mode='nearest') for i in range(1,5)],1); _c[:,2]=np.exp(_c[:,2])
_s=gaussian_filter1d(corsa(tt+.15),16,mode='nearest')
FMT={'o':(1920,1080,36.,1.0),'v':(1080,1920,62.,1.12)}   # larghezza, altezza, fov verticale, fattore distanza
def camera(f,fmt):
    az,el,d,zb=_c[f]; W,H,fv,kd=FMT[fmt]; d=d*kd
    a,e=np.radians(az),np.radians(el)
    tg=np.array([*(C0+OFF*_s[f]),zb])
    pos=tg+d*np.array([np.sin(a)*np.cos(e),np.cos(a)*np.cos(e),np.sin(e)])
    fw=(tg-pos)/np.linalg.norm(tg-pos); r=np.cross(fw,[0,0,1]); r/=np.linalg.norm(r); u=np.cross(r,fw)
    return pos,np.column_stack([r,u,-fw]),np.radians(fv)
def proietta(P,f,fmt):
    pos,R,fv=camera(f,fmt); W,H=FMT[fmt][:2]; q=(np.atleast_2d(P)-pos)@R; k=H/2/np.tan(fv/2)
    return np.column_stack([W/2+q[:,0]/-q[:,2]*k,H/2-q[:,1]/-q[:,2]*k,-q[:,2]])
