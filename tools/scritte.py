"""Testi e segnaposto sopra i fotogrammi. uso: scritte.py formato sorgente.mp4 uscita.mp4 | scritte.py formato --prova cartella f,f,.."""
import sys,subprocess,numpy as np,cairocffi as C,cv2,json
sys.path.insert(0,'tools'); import tempo as T
fmt=sys.argv[1]; W,H=T.FMT[fmt][:2]; V=fmt=='v'; FONT='Inter Display'
P={k:np.array([(v[0]-T.O[0])/1e3,(v[1]-T.O[1])/1e3,v[2]/1e3+.05]) for k,v in T.I['punti'].items()}
NOMI={'Cossila':'Cossila','Verrone':'Verrone','Baraggia':'Baraggia','Serra':'La Serra','Biella':'Biella'}
def al(t,a,b,f=.45): return float(np.clip(min((t-a)/f,(b-t)/f),0,1))
def testo(c,x,y,s,px,a,peso=C.FONT_WEIGHT_NORMAL,anc=0,col=(1,1,1)):
    c.select_font_face(FONT,C.FONT_SLANT_NORMAL,peso); c.set_font_size(px); w=c.text_extents(s)[4]; x-=w*anc
    for r,o in((px*.14,.06),(px*.07,.12)):          # ombra morbida per la leggibilita'
        c.move_to(x,y); c.text_path(s); c.set_source_rgba(0,.03,.08,o*a); c.set_line_width(2*r); c.set_line_join(C.LINE_JOIN_ROUND); c.stroke()
    c.move_to(x,y); c.text_path(s); c.set_source_rgba(*col,a); c.fill(); return w
B=C.FONT_WEIGHT_BOLD; ORO=(1,.80,.42)
def blocco(c,t,a,b,s1,s2):
    k=al(t,a,b)
    if k<=0: return
    e=1-(1-k)**3; dy=(1-e)*14
    if V: x,y=W/2,250; testo(c,x,y+dy,s1,82,e,B,.5); testo(c,x,y+64+dy,s2,42,e,anc=.5)
    else: x,y=96,H-148; testo(c,x,y+dy,s1,76,e,B); testo(c,x,y+56+dy,s2,36,e)
def disegna(fr,f):
    t=f/T.FPS; a=np.dstack([fr,np.full((H,W),255,'u1')]).copy()
    s=C.ImageSurface(C.FORMAT_RGB24,W,H,a,W*4); c=C.Context(s)
    # sfumatura discreta sotto i testi
    blocco(c,t,.5,3.5,'Milano','181,8 km², tutto il comune')
    km=T.I['dist_km']*float(T.corsa(t)); blocco(c,t,7.4,15.3,f'{km:.0f} km','verso ovest, dalla pianura alle Alpi')
    blocco(c,t,16.0,20.6,'Biellese','fra la Serra e la Baraggia')
    blocco(c,t,26.9,31,'Milano nel Biellese','stessa scala, stesso orientamento')
    ord_=['Serra','Biella','Cossila','Verrone','Baraggia']
    for i,n in enumerate(ord_):
        k=al(t,23.6+.22*i,31,.4)
        if k<=0: continue
        e=1-(1-k)**3; x,y,d=T.proietta(P[n],f,fmt)[0]
        px=36 if V else 30; lato={'Biella':1,'Baraggia':1}.get(n,0); h=0 if n=='Biella' else (64 if V else 58)*e
        c.set_line_cap(C.LINE_CAP_ROUND)
        if h:
            for lw,col in((6,(0,.03,.08,.35*k)),(2.6,(1,1,1,k))): c.set_source_rgba(*col); c.set_line_width(lw); c.move_to(x,y); c.line_to(x,y-h); c.stroke()
        c.arc(x,y,7,0,7); c.set_source_rgba(0,.03,.08,.4*k); c.fill(); c.arc(x,y,5,0,7); c.set_source_rgba(*ORO,k); c.fill()
        c.select_font_face(FONT,C.FONT_SLANT_NORMAL,B); c.set_font_size(px); w=c.text_extents(NOMI[n])[4]
        if n=='Biella': testo(c,x+16,y+px*.35,NOMI[n],px,k,B)
        else: testo(c,float(np.clip(x-w/2 if not lato else x-6,30,W-w-30)),y-h-12,NOMI[n],px,k,B)
    k=al(t,27.6,31)
    if k>0:
        cr=['Dati: Copernicus Sentinel-2, TINITALY (INGV),','Geoportale Nazionale, © OpenStreetMap contributors']
        if V: [testo(c,W/2,H-190+30*i,q,22,k*.9,anc=.5) for i,q in enumerate(cr)]
        else: testo(c,W-60,H-40,' '.join(cr),19,k*.9,anc=1)
    s.flush(); return a[:,:,:3]
if sys.argv[2]=='--prova':
    for f in map(int,sys.argv[4].split(',')): cv2.imwrite(f'{sys.argv[5]}/{fmt}_{f:04d}.jpg',disegna(cv2.resize(cv2.imread(f'{sys.argv[3]}/{fmt}_{f:04d}.jpg'),(W,H)),f))
else:
    n=W*H*3; r=subprocess.Popen(['ffmpeg','-v','error','-i',sys.argv[2],'-f','rawvideo','-pix_fmt','bgr24','-'],stdout=-1)
    w=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r','30','-i','-']+sys.argv[4:]+['-c:v','libx264','-crf','17','-maxrate','22M','-bufsize','44M','-preset','slow','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-vf','scale=out_color_matrix=bt709','-movflags','+faststart',sys.argv[3]],stdin=-1)
    from stabile import liscia
    def leggi():
        while len(b:=r.stdout.read(n))==n: yield np.frombuffer(b,'u1').reshape(H,W,3)
    def colore(x):
        x=x.astype('f4'); g=x@np.array([.0722,.7152,.2126],'f4'); return np.clip(g[...,None]+(x-g[...,None])*1.12,0,255).astype('u1')
    f=0
    for x in liscia(leggi()): w.stdin.write(disegna(colore(x),f).tobytes()); f+=1
    w.stdin.close(); w.wait(); print('fotogrammi',f); assert f==T.NF
