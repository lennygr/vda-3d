# Ortofoto 2012 del Geoportale Nazionale (nessuna condizione d'uso dichiarata)
import urllib.request as u,io,sys,time
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
def zona(nome,x0,y0,x1,y1,res,t=2000):
    W,H=int((x1-x0)/res),int((y1-y0)/res); im=Image.new('RGB',(W,H))
    def g(a):
        i,j=a; w,h=min(t,W-i),min(t,H-j)
        bb=(x0+i*res,y1-(j+h)*res,x0+(i+w)*res,y1-j*res)
        U="http://wms.pcn.minambiente.it/ogc?map=/ms_ogc/WMS_v1.3/raster/ortofoto_colore_12.map&service=WMS&request=GetMap&version=1.3.0&layers=OI.ORTOIMMAGINI.2012.32&styles=&crs=EPSG:32632&format=image/jpeg&width=%d&height=%d&bbox=%f,%f,%f,%f"%((w,h)+bb)
        for k in range(6):
            try:
                b=u.urlopen(U,timeout=180).read(); return a,Image.open(io.BytesIO(b)).convert('RGB')
            except Exception as e: err=(e,b[:200] if 'b' in dir() else ''); time.sleep(5*k+3)
        print('ERR',nome,a,err); return a,None
    with ThreadPoolExecutor(4) as ex:
        for a,p in ex.map(g,[(i,j) for j in range(0,H,t) for i in range(0,W,t)]):
            if p: im.paste(p,a)
    im.save(f'dati/{nome}.jpg',quality=88); print(nome,im.size)
zona('orto_mi',504000,5024000,526000,5044000,2.5)
zona('orto_bi',408000,5025000,440000,5057000,4)
