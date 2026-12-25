"""Colonna sonora originale sintetizzata: tappeto, vento, decollo e atterraggio."""
import numpy as np
from scipy.signal import butter,sosfilt,fftconvolve
from scipy.io import wavfile
S=48000;N=30*S;t=np.arange(N)/S;r=np.random.default_rng(5)
def env(a,b,i,o): return np.clip((t-a)/i,0,1)**1.5*np.clip((b-t)/o,0,1)**1.5
def filt(x,f,k): return sosfilt(butter(2,f,k,fs=S,output='sos'),x)
L=np.zeros(N);R=np.zeros(N)
hz=lambda m:440*2**((m-69)/12)
acc=[(0,7.6,(38,50,57,62,65)),(6,13.4,(34,46,58,62,65)),(11.8,19.8,(41,53,57,60,67)),(18.6,25.6,(36,48,60,64,67)),(24,30,(38,50,57,62,66,69))]
for a,b,ns in acc:
    e=env(a,b,1.8,1.9 if b<30 else 2.6)
    for i,m in enumerate(ns):
        for det,pan in((-.09,.25),(.07,.75),(0,.5)):
            f=hz(m+det); ph=r.uniform(0,6.28); x=sum(np.sin(2*np.pi*f*h*t+ph*h)/h**2.1 for h in range(1,6))*(1+.18*np.sin(2*np.pi*(.11+.03*i)*t+ph))
            g=.05/(1+.25*i)*e*x; L+=g*(1-pan);R+=g*pan
def rum(lo,hi,e,g):
    for ch in(0,1):
        x=r.standard_normal(N); x=filt(x,[lo,hi],'band'); x/=x.std(); (L if ch==0 else R).__iadd__(g*x*e)
rum(250,1400,env(6,18.5,4.5,4)*(.8+.2*np.sin(t*1.7)),.028)          # vento in volo
rum(28,95,env(3.5,7.6,1.4,2.2),.085)                              # distacco
rum(90,420,env(3.6,6.2,.6,2),.03)
for t0,g in((3.75,.22),(19.55,.42)):
    u=np.clip(t-t0,0,None); b=np.where(t>=t0,np.sin(2*np.pi*(38*u+16*(1-np.exp(-u*7))/7*2.2))*np.exp(-u*1.9)*np.clip(u/.012,0,1),0)*g; L+=b;R+=b
rum(120,900,np.where(t>19.4,np.clip((t-19.4)/.25,0,1)*np.exp(-np.clip(t-19.65,0,None)*1.6),0),.035)
for k,(t0,m) in enumerate([(23.6+.22*i,m) for i,m in enumerate((74,78,81,86,90))]):   # segnaposto
    u=np.clip(t-t0,0,None); b=np.where(t>=t0,(np.sin(2*np.pi*hz(m)*u)+.3*np.sin(4*np.pi*hz(m)*u))*np.exp(-u*3.4)*np.clip(u/.006,0,1),0)*.045; p=.3+.1*k; L+=b*(1-p)*1.4;R+=b*p*1.4
n=int(2.6*S); X=np.stack([L,R]); ir=r.standard_normal((2,n))*np.exp(-np.arange(n)/S*2.3); ir=np.stack([filt(i,3800,'low') for i in ir]); ir/=np.sqrt((ir**2).sum(1,keepdims=True))
X=X+.32*np.stack([fftconvolve(X[c],ir[c])[:N] for c in(0,1)]); X*=np.clip(t/.5,0,1)*np.clip((30-t)/1.4,0,1); X=np.tanh(X/np.abs(X).max()*1.15)*.8
wavfile.write('suono.wav',S,(X.T*32767).astype('i2')); print('picco',np.abs(X).max(),'rms',[round(float(X[:,i*S*3:(i+1)*S*3].std()),3) for i in range(10)])
