"""Piemonte Nord: DTM 5 m (Regione Piemonte, Ripresa aerea ICE 2009-2011, CC BY 4.0) into one uint16 grid in
decimetres (0 = no data), clipped to the area polygon.

The sheets (IGM 1:50.000 cut, GeoTIFF in zip) are found with GetFeatureInfo on the regional download service
(layer scDTM5ICE), downloaded at most 3 at a time, mosaicked with a VRT and cut on a 5 m grid aligned to them.
(The WCS only serves 16-bit integers, i.e. whole metres, so it is not used.)

usage: python3 pn_dtm.py area.geojson outdir [--buffer 250] [--step 6000] [--jobs 3]
writes outdir/g9.npy, outdir/g9.npy.json ({hdr, crs, sheets, ...}), outdir/area32632.json; zips cached in outdir/zip/
"""
import os, re, json, time, argparse, subprocess, urllib.request, glob
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from pyproj import Transformer
from shapely.geometry import shape, mapping, Point
from shapely.ops import unary_union, transform
from PIL import Image, ImageDraw
from osgeo import gdal

gdal.UseExceptions()
GFI = ('https://geomap.reteunitaria.piemonte.it/ws/taims/rp-01/taimsscaricogp/wms_scaricogp?SERVICE=WMS&VERSION=1.3.0'
       '&REQUEST=GetFeatureInfo&LAYERS=scDTM5ICE&QUERY_LAYERS=scDTM5ICE&STYLES=&CRS=EPSG:32632&BBOX={x0},{y0},{x1},{y1}'
       '&WIDTH=101&HEIGHT=101&I=50&J=50&INFO_FORMAT=text/plain&FEATURE_COUNT=10')
CS = 5.0
ap = argparse.ArgumentParser()
ap.add_argument('area'); ap.add_argument('out')
ap.add_argument('--buffer', type=float, default=250.0); ap.add_argument('--step', type=float, default=6000.0)
ap.add_argument('--jobs', type=int, default=3)
A = ap.parse_args()
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.0f}s]', *a, flush=True)


def get(url, timeout=600, tries=6):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            err = e; time.sleep(10 * (i + 1))
    raise RuntimeError(f'{url}: {err!r}')


os.makedirs(os.path.join(A.out, 'zip'), exist_ok=True)
tr = Transformer.from_crs(4326, 32632, always_xy=True)
area = unary_union([transform(tr.transform, shape(f['geometry'])) for f in json.load(open(A.area))['features']])
zone = area.buffer(A.buffer)
json.dump(mapping(area.simplify(5)), open(os.path.join(A.out, 'area32632.json'), 'w'))
log('area km2', round(area.area / 1e6))

# ---- sheets covering the zone
bx0, by0, bx1, by1 = zone.bounds
pts = [(x, y) for x in np.arange(bx0, bx1 + A.step, A.step) for y in np.arange(by0, by1 + A.step, A.step)
       if zone.buffer(A.step * 0.75).contains(Point(x, y))]
pts += [c for c in zone.exterior.coords[::max(1, len(zone.exterior.coords) // 300)]] if zone.geom_type == 'Polygon' else []


def sheet_at(p):
    x, y = p
    txt = get(GFI.format(x0=x - 50, y0=y - 50, x1=x + 50, y1=y + 50), timeout=60).decode('utf-8', 'replace')
    return re.findall(r"identificativo = '([^']+)'.*?url_dtm5 = '([^']+)'", txt, re.S)


sheets = {}
with ThreadPoolExecutor(A.jobs) as ex:
    for res in ex.map(sheet_at, pts):
        for sid, url in res:
            sheets[sid] = url
log('query points', len(pts), 'sheets', len(sheets), sorted(sheets, key=lambda s: int(s) if s.isdigit() else 0))


def fetch(item):
    sid, url = item
    p = os.path.join(A.out, 'zip', os.path.basename(url))
    if os.path.exists(p) and os.path.getsize(p) > 10000:
        return p
    try:
        data = get(url, timeout=1200, tries=4)
    except Exception as e:
        log('sheet not available', sid, e)
        return None
    open(p + '.part', 'wb').write(data); os.replace(p + '.part', p)
    return p


with ThreadPoolExecutor(A.jobs) as ex:
    zips = [z for z in ex.map(fetch, sorted(sheets.items())) if z]
log('downloaded', len(zips), round(sum(os.path.getsize(z) for z in zips) / 1e6), 'MB')
tifs = []
for z in zips:
    d = os.path.join(A.out, 'x', os.path.basename(z)[:-4])
    if not glob.glob(os.path.join(d, '**', '*.tif'), recursive=True) and not glob.glob(os.path.join(d, '**', '*.TIF'), recursive=True):
        os.makedirs(d, exist_ok=True)
        if subprocess.run(['unzip', '-q', '-o', z, '-d', d]).returncode != 0:
            subprocess.run(['7z', 'x', '-y', '-o' + d, z], stdout=subprocess.DEVNULL)
    tifs += glob.glob(os.path.join(d, '**', '*.tif'), recursive=True) + glob.glob(os.path.join(d, '**', '*.TIF'), recursive=True)
ds0 = gdal.Open(tifs[0]); gt = ds0.GetGeoTransform(); b0 = ds0.GetRasterBand(1)
log('tifs', len(tifs), 'first', os.path.basename(tifs[0]), 'gt', gt, 'type', gdal.GetDataTypeName(b0.DataType), 'nodata', b0.GetNoDataValue(),
    'srs', ds0.GetProjection()[:60])
for f in os.listdir(os.path.dirname(tifs[0])):
    if f.lower().endswith('.pdf'):
        log('licence/metadata file in zip:', f)
ox, oy = gt[0] % CS, gt[3] % CS                       # align the grid to the sheets: plain copy, no resampling

x0 = np.floor((bx0 - ox) / CS) * CS + ox; x1 = np.ceil((bx1 - ox) / CS) * CS + ox
y0 = np.floor((by0 - oy) / CS) * CS + oy; y1 = np.ceil((by1 - oy) / CS) * CS + oy
W, H = int(round((x1 - x0) / CS)), int(round((y1 - y0) / CS))
log('grid', W, 'x', H, 'xll', x0, 'yll', y0)
vrt = os.path.join(A.out, 'dtm.vrt')
gdal.BuildVRT(vrt, tifs, srcNodata=b0.GetNoDataValue(), VRTNodata=-9999)
mos = os.path.join(A.out, 'mosaic.tif')
gdal.Warp(mos, vrt, outputBounds=(x0, y0, x1, y1), xRes=CS, yRes=CS, dstSRS='EPSG:32632', resampleAlg='near',
          srcNodata=b0.GetNoDataValue(), dstNodata=-9999, outputType=gdal.GDT_Float32,
          creationOptions=['TILED=YES', 'COMPRESS=LZW', 'BIGTIFF=YES'], multithread=True)
log('mosaic written')

img = Image.new('1', (W, H), 0); dr = ImageDraw.Draw(img)
for pg in ([zone] if zone.geom_type == 'Polygon' else list(zone.geoms)):
    dr.polygon([((x - x0) / CS - 0.5, (y1 - y) / CS - 0.5) for x, y in pg.exterior.coords], fill=1)
    for hole in pg.interiors:
        dr.polygon([((x - x0) / CS - 0.5, (y1 - y) / CS - 0.5) for x, y in hole.coords], fill=0)
m = np.asarray(img, dtype=bool); del img, dr
g = np.lib.format.open_memmap(os.path.join(A.out, 'g9.npy'), mode='w+', dtype=np.uint16, shape=(H, W))
mds = gdal.Open(mos); band = mds.GetRasterBand(1)
valid = 0
for r in range(0, H, 2048):
    h = min(2048, H - r)
    a = band.ReadAsArray(0, r, W, h).astype(np.float64)
    bad = ~np.isfinite(a) | (a < -50) | (a > 6000) | ~m[r:r + h]
    q = np.clip(np.rint(a * 10.0), 1, 65535); q[bad] = 0
    g[r:r + h] = q.astype(np.uint16); valid += int((~bad).sum())
g.flush()
hdr = {'ncols': W, 'nrows': H, 'xllcorner': float(x0), 'yllcorner': float(y0), 'cellsize': CS, 'nodata_value': 0}
json.dump({'hdr': hdr, 'crs': 'EPSG:32632', 'valid_km2': round(valid * CS * CS / 1e6, 1), 'sheets': sheets,
           'source_type': gdal.GetDataTypeName(b0.DataType), 'bounds': [float(x0), float(y0), float(x1), float(y1)]},
          open(os.path.join(A.out, 'g9.npy.json'), 'w'))
os.remove(mos)
log('done, valid km2', round(valid * CS * CS / 1e6, 1))
