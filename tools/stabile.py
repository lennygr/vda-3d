"""Toglie lo sfarfallio dei dettagli minuti: media dei fotogrammi vicini riallineati col flusso ottico."""
import cv2,numpy as np
def liscia(gen,R=2):
    D=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST); buf=[];fin=False;gen=iter(gen);k=0
    G=lambda x:cv2.GaussianBlur(cv2.cvtColor(x,cv2.COLOR_BGR2GRAY),(0,0),1.2)
    XY=None
    for x in gen:
        buf.append((x,G(x)))
        if len(buf)>R: break
    while k<len(buf):
        x,g=buf[k]; h,w=g.shape
        if XY is None: XY=np.stack(np.meshgrid(np.arange(w),np.arange(h)),-1).astype('f4')
        s=x.astype('f4'); p=np.ones((h,w),'f4')
        for j in range(max(0,k-R),min(len(buf),k+R+1)):
            if j==k: continue
            y,gy=buf[j]; f=D.calc(g,gy,None); m=XY+f; a=cv2.remap(y,m,None,cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE); ga=cv2.remap(gy,m,None,1,borderMode=cv2.BORDER_REPLICATE)
            d=cv2.GaussianBlur(cv2.absdiff(ga,g).astype('f4'),(0,0),4); q=np.exp(-(d/7)**2)*(.9 if abs(j-k)==1 else .6)   # solo dove l'allineamento e' buono
            s+=a*q[...,None]; p+=q
        yield np.clip(s/p[...,None]+.5,0,255).astype('u1')
        n=next(gen,None)
        if n is not None: buf.append((n,G(n)))
        if k<R: k+=1
        else:
            buf.pop(0)
