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
grid = '/tmp/chm_grid.tif'
drv = gdal.GetDriverByName('GTiff')
ds = drv.Create(grid, W, H, 1, gdal.GDT_Float32, ['TILED=YES', 'COMPRESS=LZW', 'BIGTIFF=YES'])
ds.SetGeoTransform((x0, CS, 0, y1, 0, -CS)); ds.SetProjection('EPSG:32632')
b = ds.GetRasterBand(1); b.SetNoDataValue(-1); b.Fill(-1); ds = None
for k in sorted(keys):
    p = f'/tmp/{k}.tif'
    r = subprocess.run(['curl', '-sfL', '--retry', '4', '-m', '1800', '-o', p, URL.format(k)])
    if r.returncode != 0 or not os.path.exists(p):
        log('missing', k); continue
    src = gdal.Open(p); sb = src.GetRasterBand(1)
    log(k, 'size', src.RasterXSize, src.RasterYSize, gdal.GetDataTypeName(sb.DataType), 'nodata', sb.GetNoDataValue(), round(os.path.getsize(p) / 1e6), 'MB')
    gdal.Warp(grid, p, resampleAlg='max', srcNodata=sb.GetNoDataValue(), dstNodata=-1, multithread=True,
              warpOptions=['NUM_THREADS=ALL_CPUS'], warpMemoryLimit=2048)
    src = None
    if '--keep' not in sys.argv:
        os.remove(p)
    log(k, 'warped')
g = np.lib.format.open_memmap(out, mode='w+', dtype=np.uint16, shape=(H, W))
band = gdal.Open(grid).GetRasterBand(1)
cov = 0
for r in range(0, H, 2048):
    h = min(2048, H - r)
    a = band.ReadAsArray(0, r, W, h)
    bad = ~np.isfinite(a) | (a < 0) | (a > 90)
    q = np.clip(np.rint(a * 10), 0, 900).astype(np.uint16); q[bad] = 65535
    g[r:r + h] = q; cov += int((~bad).sum())
g.flush()
log('done, cells with canopy data', cov, 'of', W * H)
