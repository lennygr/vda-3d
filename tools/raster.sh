#!/bin/bash
set -ex
export GDAL_HTTP_MAX_RETRY=6 GDAL_HTTP_RETRY_DELAY=8 GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR
mkdir -p /tmp/w dati; cd /tmp/w
B=https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/32/T
S="/vsicurl/$B/LR/2026/9/S2C_32TLR_20260927_0_L2A/TCI.tif /vsicurl/$B/NR/2026/9/S2C_32TNR_20260927_0_L2A/TCI.tif /vsicurl/$B/MR/2026/9/S2C_32TMR_20260927_0_L2A/TCI.tif"
gdalwarp -q -multi -te 385000 5005000 535000 5095000 -tr 10 10 -srcnodata 0 -dstnodata 0 -r near $S s2.tif
gdal_translate -q -of JPEG -co QUALITY=88 s2.tif $OLDPWD/dati/s2.jpg
for t in w50040 w50540 w50035 w50535 w50045 w50545 w50050 w50550; do curl -sfL --retry 5 -o t.zip https://tinitaly.pi.ingv.it/data_1.1/${t}_s10/${t}_s10.zip; unzip -qo t.zip; done
C=""; for n in 45 46; do for e in 007 008 009; do C="$C /vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N${n}_00_E${e}_00_DEM/Copernicus_DSM_COG_10_N${n}_00_E${e}_00_DEM.tif"; done; done
T=$(find . -name '*_s10.tif'); echo $T
gdalwarp -q -multi -t_srs EPSG:32632 -te 385000 5005000 535000 5095000 -tr 30 30 -r bilinear -ot Float32 $C cop.tif
gdalwarp -q -multi -t_srs EPSG:32632 -te 385000 5005000 535000 5095000 -tr 30 30 -r average -ot Float32 -dstnodata -9999 $T tin.tif
gdalwarp -q -multi -t_srs EPSG:32632 -te 402000 5020000 446000 5064000 -tr 10 10 -r bilinear -ot Float32 -dstnodata -9999 $T tin10.tif
gdalwarp -q -multi -t_srs EPSG:32632 -te 504000 5024000 526000 5044000 -tr 10 10 -r bilinear -ot Float32 -dstnodata -9999 $T mi10.tif
cd $OLDPWD
python3 - <<'P'
from osgeo import gdal; import numpy as np
r=lambda f: gdal.Open('/tmp/w/'+f).ReadAsArray()
c,t=r('cop.tif'),r('tin.tif'); m=t<-1000; print('vuoti',m.mean()); t[m]=c[m]
print('range',t.min(),t.max())
np.savez_compressed('dati/dem.npz',ampio=np.round(t).astype('i2'),biella=np.round(r('tin10.tif')*10).astype('i2') if r('tin10.tif').max()<3200 else np.round(r('tin10.tif')).astype('i2'),milano=np.round(r('mi10.tif')*10).astype('i2'))
P
