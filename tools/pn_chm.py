"""Canopy height on the terrain grid: Meta / WRI High Resolution Canopy Height Maps (1 m, CC BY 4.0),
tiles s3://dataforgood-fb-data/forests/v1/alsgedi_global_v6_float/chm/<quadkey zoom 9>.tif.
Each 5 m cell takes the highest canopy inside it. One tile at a time is downloaded, warped and deleted.

usage: python3 pn_chm.py g9.npy.json area32632.json out_chm.npy [--keep]
out: uint16 decimetres of canopy height, 65535 = no data
"""
import sys, os, json, math, time, subprocess
import numpy as np
from osgeo import gdal
from pyproj import Transformer
from shapely.geometry import shape

gdal.UseExceptions()
gdal.SetConfigOption('GDAL_CACHEMAX', '2048')
J = json.load(open(sys.argv[1])); hdr = J['hdr']
area = shape(json.load(open(sys.argv[2])))
out = sys.argv[3]
CS = hdr['cellsize']; W, H = hdr['ncols'], hdr['nrows']
x0, y0 = hdr['xllcorner'], hdr['yllcorner']; x1, y1 = x0 + W * CS, y0 + H * CS
URL = 'https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{}.tif'
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.0f}s]', *a, flush=True)


def qk(lon, lat, z=9):
    n = 2 ** z; x = int((lon + 180) / 360 * n); la = math.radians(lat)
    y = int((1 - math.asinh(math.tan(la)) / math.pi) / 2 * n); k = ''
    for i in range(z, 0, -1):
        d = 0; m = 1 << (i - 1)
        if x & m: d += 1
        if y & m: d += 2
        k += str(d)
    return k


inv = Transformer.from_crs(32632, 4326, always_xy=True)
keys = set()
for x in np.linspace(x0, x1, 60):
    for y in np.linspace(y0, y1, 120):
        lo, la = inv.transform(x, y)
        keys.add(qk(lo, la))
log('tiles', sorted(keys))
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
g = np.lib.format.open_memmap(out, mode='w+', dtype=np.uint16, shape=(H, W))
for r in range(0, H, 4096):
    g[r:r + 4096] = 65535
from pyproj import CRS
cov = 0
for k in sorted(keys):
    p = f'/tmp/{k}.tif'
    r = subprocess.run(['curl', '-sfL', '--retry', '4', '-m', '1800', '-o', p, URL.format(k)])
    if r.returncode != 0 or not os.path.exists(p):
        log('missing', k); continue
    src = gdal.Open(p); sb = src.GetRasterBand(1); gt = src.GetGeoTransform()
    nd = sb.GetNoDataValue()
    log(k, 'size', src.RasterXSize, src.RasterYSize, gdal.GetDataTypeName(sb.DataType), 'nodata', nd, 'srs', src.GetProjection()[:40], round(os.path.getsize(p) / 1e6), 'MB')
    cx = [gt[0], gt[0] + gt[1] * src.RasterXSize]; cy = [gt[3], gt[3] + gt[5] * src.RasterYSize]
    fwd = Transformer.from_crs(CRS.from_wkt(src.GetProjection()), 32632, always_xy=True)
    pts = [fwd.transform(a, b) for a in (cx[0], (cx[0] + cx[1]) / 2, cx[1]) for b in (cy[0], (cy[0] + cy[1]) / 2, cy[1])]
    bx0 = max(x0, min(q[0] for q in pts)); bx1 = min(x1, max(q[0] for q in pts))
    by0 = max(y0, min(q[1] for q in pts)); by1 = min(y1, max(q[1] for q in pts))
    if bx1 <= bx0 or by1 <= by0:
        log(k, 'outside'); os.remove(p); continue
    c0 = int((bx0 - x0) // CS); c1 = int(-(-(bx1 - x0) // CS)); r0 = int((y1 - by1) // CS); r1 = int(-(-(y1 - by0) // CS))
    tmp = '/tmp/w.tif'
    gdal.Warp(tmp, src, outputBounds=(x0 + c0 * CS, y1 - r1 * CS, x0 + c1 * CS, y1 - r0 * CS), xRes=CS, yRes=CS,
              dstSRS='EPSG:32632', resampleAlg='max', srcNodata=nd, dstNodata=-1, outputType=gdal.GDT_Float32,
              multithread=True, warpOptions=['NUM_THREADS=ALL_CPUS'], warpMemoryLimit=2048, creationOptions=['TILED=YES'])
    src = None; os.remove(p)
    wd = gdal.Open(tmp); wb = wd.GetRasterBand(1)
    for rr in range(0, r1 - r0, 2048):
        h = min(2048, r1 - r0 - rr)
        a = wb.ReadAsArray(0, rr, c1 - c0, h)
        ok = np.isfinite(a) & (a >= 0) & (a <= 90)
        cur = np.asarray(g[r0 + rr:r0 + rr + h, c0:c1])
        q = np.clip(np.rint(a * 10), 0, 900).astype(np.uint16)
        upd = ok & ((cur == 65535) | (q > cur))
        cur = np.where(upd, q, cur)
        g[r0 + rr:r0 + rr + h, c0:c1] = cur
    wd = None; os.remove(tmp)
    log(k, 'done', c1 - c0, 'x', r1 - r0)
g.flush()
for r in range(0, H, 4096):
    cov += int((np.asarray(g[r:r + 4096]) != 65535).sum())
log('done, cells with canopy data', cov, 'of', W * H)
