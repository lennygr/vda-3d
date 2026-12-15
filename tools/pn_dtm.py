"""Piemonte Nord: DTM 5 m (Regione Piemonte, Ripresa aerea ICE 2009-2011, CC BY 4.0) from the regional WCS
into one uint16 grid in decimetres (0 = no data), clipped to the area polygon.

usage: python3 pn_dtm.py area.geojson outdir [--block 2048] [--jobs 3] [--buffer 250] [--only N]
writes outdir/g9.npy, outdir/g9.npy.json ({hdr, crs, area}), outdir/area32632.json (polygon in EPSG:32632)
Blocks are cached in outdir/blk/ so a rerun only fetches what is missing.
"""
import sys, os, json, time, argparse, subprocess, urllib.request
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from pyproj import Transformer
from shapely.geometry import shape, mapping
from shapely.ops import unary_union, transform
from PIL import Image, ImageDraw
from osgeo import gdal

gdal.UseExceptions()
WCS = 'https://geomap.reteunitaria.piemonte.it/ws/taims/rp-01/taimsdtmwcs/wcs_ice_2009_2011_dtm'
CS = 5.0
ap = argparse.ArgumentParser()
ap.add_argument('area'); ap.add_argument('out')
ap.add_argument('--block', type=int, default=2048); ap.add_argument('--jobs', type=int, default=3)
ap.add_argument('--buffer', type=float, default=250.0); ap.add_argument('--only', type=int, default=0)
ap.add_argument('--origin', type=float, nargs=2, default=[0.0, 0.0], help='native pixel corner modulo 5 m (x, y)')
A = ap.parse_args()
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.0f}s]', *a, flush=True)


os.makedirs(os.path.join(A.out, 'blk'), exist_ok=True)
tr = Transformer.from_crs(4326, 32632, always_xy=True)
fc = json.load(open(A.area))
geoms = [transform(tr.transform, shape(f['geometry'])) for f in fc['features']]
area = unary_union(geoms)
zone = area.buffer(A.buffer)
json.dump(mapping(area.simplify(5)), open(os.path.join(A.out, 'area32632.json'), 'w'))
ox, oy = A.origin
x0 = np.floor((zone.bounds[0] - ox) / CS) * CS + ox
y1 = np.ceil((zone.bounds[3] - oy) / CS) * CS + oy
x1 = np.ceil((zone.bounds[2] - ox) / CS) * CS + ox
y0 = np.floor((zone.bounds[1] - oy) / CS) * CS + oy
W, H = int(round((x1 - x0) / CS)), int(round((y1 - y0) / CS))
log('area km2', round(area.area / 1e6), 'grid', W, 'x', H, 'xll', x0, 'yll', y0)

B = A.block
blocks = []
for by in range(0, H, B):
    for bx in range(0, W, B):
        w, h = min(B, W - bx), min(B, H - by)
        bb = (x0 + bx * CS, y1 - (by + h) * CS, x0 + (bx + w) * CS, y1 - by * CS)
        from shapely.geometry import box
        if zone.intersects(box(*bb)):
            blocks.append((bx, by, w, h, bb))
if A.only:
    blocks = blocks[len(blocks) // 2:len(blocks) // 2 + A.only]
log('blocks', len(blocks))


def fetch(b):
    bx, by, w, h, bb = b
    p = os.path.join(A.out, 'blk', f'{bx}_{by}.tif')
    if os.path.exists(p) and os.path.getsize(p) > 1000:
        return p, 'cache'
    url = (f'{WCS}?service=WCS&version=1.0.0&request=GetCoverage&coverage=DTM&crs=EPSG:32632&response_crs=EPSG:32632'
           f'&bbox={bb[0]},{bb[1]},{bb[2]},{bb[3]}&width={w}&height={h}&format=GeoTIFF')
    for tryn in range(8):
        try:
            with urllib.request.urlopen(url, timeout=600) as r:
                data = r.read()
            if data[:2] in (b'II', b'MM'):
                open(p + '.part', 'wb').write(data); os.replace(p + '.part', p)
                return p, f'{len(data)} B'
            err = data[:300]
        except Exception as e:
            err = repr(e)
        time.sleep(15 * (tryn + 1))
    return None, f'ERR {bx}_{by} {err}'


g = np.lib.format.open_memmap(os.path.join(A.out, 'g9.npy'), mode='w+', dtype=np.uint16, shape=(H, W))
nodata_seen, errs = set(), []
with ThreadPoolExecutor(A.jobs) as ex:
    for i, ((bx, by, w, h, bb), (p, msg)) in enumerate(zip(blocks, ex.map(fetch, blocks))):
        if p is None:
            errs.append(msg); log(msg); continue
        ds = gdal.Open(p)
        band = ds.GetRasterBand(1)
        a = band.ReadAsArray().astype(np.float64)
        nd = band.GetNoDataValue()
        gt = ds.GetGeoTransform()
        if i == 0:
            log('first block', p, 'geotransform', gt, 'nodata', nd, 'dtype', gdal.GetDataTypeName(band.DataType))
        if abs(gt[1] - CS) > 1e-6 or abs(gt[0] - bb[0]) > 0.01 or abs(gt[3] - bb[3]) > 0.01 or a.shape != (h, w):
            errs.append(f'grid mismatch {bx}_{by} {gt} {a.shape}'); log(errs[-1])
        bad = ~np.isfinite(a) | (a < -100) | (a > 6000)
        if nd is not None:
            bad |= a == nd
            nodata_seen.add(nd)
        q = np.clip(np.rint(a * 10.0), 1, 65535)
        q[bad] = 0
        g[by:by + h, bx:bx + w] = q.astype(np.uint16)
        if i % 10 == 0:
            log(i + 1, '/', len(blocks), msg)
log('nodata values seen', nodata_seen, 'errors', len(errs))

# clip to the area (+buffer)
img = Image.new('1', (W, H), 0)
dr = ImageDraw.Draw(img)
polys = [zone] if zone.geom_type == 'Polygon' else list(zone.geoms)
for pg in polys:
    ext = [((x - x0) / CS - 0.5, (y1 - y) / CS - 0.5) for x, y in pg.exterior.coords]
    dr.polygon(ext, fill=1)
    for hole in pg.interiors:
        dr.polygon([((x - x0) / CS - 0.5, (y1 - y) / CS - 0.5) for x, y in hole.coords], fill=0)
m = np.asarray(img, dtype=bool)
for r in range(0, H, 2048):
    blk = np.asarray(g[r:r + 2048])
    blk = np.where(m[r:r + 2048], blk, 0).astype(np.uint16)
    g[r:r + 2048] = blk
g.flush()
valid = 0
for r in range(0, H, 4096):
    valid += int((np.asarray(g[r:r + 4096]) > 0).sum())
hdr = {'ncols': W, 'nrows': H, 'xllcorner': float(x0), 'yllcorner': float(y0), 'cellsize': CS, 'nodata_value': 0}
json.dump({'hdr': hdr, 'crs': 'EPSG:32632', 'valid_km2': round(valid * CS * CS / 1e6, 1), 'errors': errs,
           'bounds': [float(x0), float(y0), float(x1), float(y1)]}, open(os.path.join(A.out, 'g9.npy.json'), 'w'))
log('done, valid km2', round(valid * CS * CS / 1e6, 1), 'errors', len(errs))
