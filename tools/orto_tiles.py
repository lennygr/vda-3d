"""Phase B: aerial-photo pyramid aligned to the terrain tiles.

One image of 256x256 texels per terrain tile (texel = half the tile's node spacing): level 9 = 1 m,
level 10 = 0.5 m (only where the terrain has level 10), levels 0-8 by 2x2 averaging.
Input: the 0.5 m sheets of phase A (GeoTIFF RGBA, grid aligned to multiples of 0.5 m).
Output: outdir/<k>/<ax>_<ay>/<tx>_<ty>.avif (ax = tx >> 4) and outdir/orto.json (bitsets per 16x16 bundle,
same layout as the terrain manifest).  Transparent where there is no photo.

usage: python3 orto_tiles.py sheets_dir terrain_manifest.json outdir [--q9 52] [--q10 52] [--qlow 46] [--maxlv 10] [--win '8-10,5-7;2-4,3-5']
"""
import sys, os, io, json, glob, time, argparse
import numpy as np
import multiprocessing as mp
from osgeo import gdal
from PIL import Image

gdal.UseExceptions()
ap = argparse.ArgumentParser()
ap.add_argument('sheets'); ap.add_argument('manifest'); ap.add_argument('out')
ap.add_argument('--q9', type=int, default=52); ap.add_argument('--q10', type=int, default=52)
ap.add_argument('--qlow', type=int, default=46); ap.add_argument('--maxlv', type=int, default=10)
ap.add_argument('--l11', action='store_true'); ap.add_argument('--q11', type=int, default=50)
ap.add_argument('--only', type=int, default=0); ap.add_argument('--win', default=''); ap.add_argument('--procs', type=int, default=4)
A = ap.parse_args()

PX = 256                                  # texels per tile side
R = 0.25 if A.l11 else 0.5               # source resolution (m); --l11: 0.25 m sheets, adds level 11 to the pyramid in out
M = json.load(open(A.manifest))
X0, Y0, N = M['x0'], M['y0'], M['n']
W5 = int(N * 2 * 2 ** 4 / R)              # level-5 tile in source pixels (8192)
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.0f}s]', *a, flush=True)


def terrain_exists(k, x, y):
    if k < 5:
        return [k, x, y] in M['base']
    b = M['bundles'].get(str(k), {}).get(f'{x >> 4}_{y >> 4}')
    if not b:
        return False
    bit = (y & 15) * 16 + (x & 15)
    return (int(b, 16) >> bit) & 1 == 1


def span(k):
    return N * 2.0 * 2 ** (9 - k)


def quality(k):
    return A.q11 if k >= 11 else A.q10 if k >= 10 else A.q9 if k == 9 else A.qlow


def encode(k, tx, ty, pm, al):
    """pm: premultiplied rgb float (3,256,256), al: alpha 0..1 (256,256). Returns bytes or None."""
    if al.max() < 0.02:
        return None
    rgb = np.where(al > 0, pm / np.maximum(al, 1e-6), 0).transpose(1, 2, 0)
    rgb = np.clip(rgb + 0.5, 0, 255).astype(np.uint8)
    a8 = np.clip(al * 255 + 0.5, 0, 255).astype(np.uint8)
    if a8.min() == 255:
        im = Image.fromarray(rgb, 'RGB')
    else:
        im = Image.fromarray(np.dstack([rgb, a8]), 'RGBA')
    b = io.BytesIO()
    im.save(b, 'AVIF', quality=quality(k), speed=6)
    return b.getvalue()


def write(k, tx, ty, data):
    d = os.path.join(A.out, str(k), f'{tx >> 4}_{ty >> 4}')
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f'{tx}_{ty}.avif'), 'wb').write(data)


def down2(pm, al):
    c, h, w = pm.shape
    return (pm.reshape(c, h // 2, 2, w // 2, 2).mean((2, 4)), al.reshape(h // 2, 2, w // 2, 2).mean((1, 3)))


SHEETS = []


def load_index():
    for f in sorted(glob.glob(os.path.join(A.sheets, '**', '*.tif'), recursive=True)):
        ds = gdal.Open(f)
        gt = ds.GetGeoTransform()
        if abs(gt[1] - R) > 1e-6 or abs(gt[5] + R) > 1e-6:
            log('skip (resolution)', f, gt); continue
        SHEETS.append((f, gt[0], gt[3], ds.RasterXSize, ds.RasterYSize))


def composite(xl, yt, W5):
    pm = np.zeros((3, W5, W5), np.float32)
    al = np.zeros((W5, W5), np.float32)
    used = 0
    for f, ox, oy, w, h in SHEETS:
        c0 = int(round((xl - ox) / R)); r0 = int(round((oy - yt) / R))    # window origin in the sheet
        sc0, sr0 = max(0, c0), max(0, r0)
        sc1, sr1 = min(w, c0 + W5), min(h, r0 + W5)
        if sc1 <= sc0 or sr1 <= sr0:
            continue
        a = gdal.Open(f).ReadAsArray(sc0, sr0, sc1 - sc0, sr1 - sr0).astype(np.float32)
        if a.shape[0] < 4:
            continue
        aa = a[3] / 255
        if aa.max() == 0:
            continue
        dy, dx = sr0 - r0, sc0 - c0
        sl = (slice(dy, dy + a.shape[1]), slice(dx, dx + a.shape[2]))
        al[sl] = al[sl] * (1 - aa) + aa
        for c in range(3):
            pm[c][sl] = pm[c][sl] * (1 - aa) + a[c] * aa
        used += 1
    return pm, al, used


def do_l11(args):
    tx7, ty7 = args
    W = int(span(7) / R)                                   # 4096 px
    pm, al, used = composite(X0 + tx7 * span(7), Y0 - ty7 * span(7), W)
    stats = {}
    if not used:
        return stats
    n = W // PX
    for j in range(n):
        for i in range(n):
            tx, ty = tx7 * n + i, ty7 * n + j
            if not terrain_exists(11, tx, ty):
                continue
            data = encode(11, tx, ty, pm[:, j * PX:(j + 1) * PX, i * PX:(i + 1) * PX], al[j * PX:(j + 1) * PX, i * PX:(i + 1) * PX])
            if data:
                write(11, tx, ty, data)
                s = stats.setdefault(11, [0, 0]); s[0] += 1; s[1] += len(data)
    return stats


def do_l5(args):
    tx5, ty5 = args
    pm, al, used = composite(X0 + tx5 * span(5), Y0 - ty5 * span(5), W5)
    stats = {}
    if not used or al.max() == 0:
        return tx5, ty5, None, stats

    def emit(k, tx, ty, p, q):
        if not terrain_exists(k, tx, ty):
            return
        data = encode(k, tx, ty, p, q)
        if data:
            write(k, tx, ty, data)
            s = stats.setdefault(k, [0, 0]); s[0] += 1; s[1] += len(data)

    # level 10 (0.5 m): 32x32 tiles in this window, only where the terrain has level 10
    if A.maxlv >= 10:
        n = W5 // PX
        for j in range(n):
            for i in range(n):
                k, tx, ty = 10, tx5 * n + i, ty5 * n + j
                if terrain_exists(k, tx, ty):
                    emit(k, tx, ty, pm[:, j * PX:(j + 1) * PX, i * PX:(i + 1) * PX], al[j * PX:(j + 1) * PX, i * PX:(i + 1) * PX])
    # levels 9..5
    for k in range(9, 4, -1):
        pm, al = down2(pm, al)
        n = pm.shape[1] // PX
        for j in range(n):
            for i in range(n):
                emit(k, tx5 * n + i, ty5 * n + j, pm[:, j * PX:(j + 1) * PX, i * PX:(i + 1) * PX], al[j * PX:(j + 1) * PX, i * PX:(i + 1) * PX])
    return tx5, ty5, (pm.astype(np.float16), al.astype(np.float16)), stats


def bundles_of(keys):
    out = {}
    for tx, ty in keys:
        bk = f'{tx >> 4}_{ty >> 4}'
        out[bk] = out.get(bk, 0) | (1 << ((ty & 15) * 16 + (tx & 15)))
    return {k: format(v, '064x') for k, v in out.items()}


def main_pyramid():
    jobs = sorted({(x, y) for x, y in ((tx, ty) for tx in range(32) for ty in range(32)) if terrain_exists(5, x, y)})
    if A.only:
        jobs = jobs[len(jobs) // 2: len(jobs) // 2 + A.only]
    if A.win:                                  # x0-x1,y0-y1 of level-5 tiles (tests)
        boxes = [[list(map(int, r.split('-'))) for r in w.split(',')] for w in A.win.split(';')]
        jobs = [(x, y) for x, y in jobs if any(a[0] <= x <= a[1] and b[0] <= y <= b[1] for a, b in boxes)]
    log(len(jobs), 'level-5 windows')
    top, tot = {}, {}
    with mp.get_context('fork').Pool(A.procs) as pool:   # workers inherit the sheet index
        for n, (tx5, ty5, img, st) in enumerate(pool.imap_unordered(do_l5, jobs)):
            if img is not None:
                top[(tx5, ty5)] = img
            for k, (c, b) in st.items():
                t = tot.setdefault(k, [0, 0]); t[0] += c; t[1] += b
            if n % 10 == 0:
                log(n + 1, '/', len(jobs), {k: (v[0], round(v[1] / 1e6, 1)) for k, v in sorted(tot.items())})
    # levels 4..0 from the level-5 images
    cur = {k: (v[0].astype(np.float32), v[1].astype(np.float32)) for k, v in top.items()}
    for k in range(4, -1, -1):
        nxt = {}
        for (x, y) in {(x >> 1, y >> 1) for x, y in cur}:
            pm = np.zeros((3, 2 * PX, 2 * PX), np.float32); al = np.zeros((2 * PX, 2 * PX), np.float32)
            for dy in range(2):
                for dx in range(2):
                    c = cur.get((2 * x + dx, 2 * y + dy))
                    if c is not None:
                        pm[:, dy * PX:(dy + 1) * PX, dx * PX:(dx + 1) * PX] = c[0]
                        al[dy * PX:(dy + 1) * PX, dx * PX:(dx + 1) * PX] = c[1]
            pm, al = down2(pm, al)
            nxt[(x, y)] = (pm, al)
            if terrain_exists(k, x, y):
                data = encode(k, x, y, pm, al)
                if data:
                    write(k, x, y, data)
                    t = tot.setdefault(k, [0, 0]); t[0] += 1; t[1] += len(data)
        cur = nxt
    return tot


if __name__ == '__main__':
    load_index()
    log(len(SHEETS), 'sheets')
    if A.l11:
        jobs = sorted({(int(bk.split('_')[0]) * 16 + (b & 15) >> 4, int(bk.split('_')[1]) * 16 + (b >> 4) >> 4)
                       for bk, h in M['bundles']['11'].items() for b in range(256) if int(h, 16) >> b & 1})
        log(len(jobs), 'level-7 windows')
        tot = {}
        with mp.get_context('fork').Pool(A.procs) as pool:
            for n, st in enumerate(pool.imap_unordered(do_l11, jobs)):
                for k, (c, b) in st.items():
                    t = tot.setdefault(k, [0, 0]); t[0] += c; t[1] += b
                if n % 50 == 0:
                    log(n + 1, '/', len(jobs), {k: (v[0], round(v[1] / 1e6, 1)) for k, v in sorted(tot.items())})
    else:
        tot = main_pyramid()
    old = os.path.join(A.out, 'orto.json')
    if os.path.exists(old):
        for k, v in json.load(open(old)).get('stats', {}).items():
            tot.setdefault(int(k), v)
    # manifest from the files actually written
    lv = {}
    for f in glob.glob(os.path.join(A.out, '*', '*', '*.avif')):
        k = int(f.split(os.sep)[-3]); tx, ty = map(int, os.path.basename(f)[:-5].split('_'))
        lv.setdefault(k, []).append((tx, ty))
    man = {'v': 1, 'px': PX, 'fmt': 'avif', 'x0': X0, 'y0': Y0, 'n': N, 'cell': M['cell'], 'crs': M['crs'],
           'src': "Ortofoto 2024, Regione Autonoma Valle d'Aosta, CC BY-NC 4.0",
           'levels': {str(k): bundles_of(v) for k, v in sorted(lv.items())},
           'stats': {str(k): v for k, v in sorted(tot.items())}}
    json.dump(man, open(os.path.join(A.out, 'orto.json'), 'w'), separators=(',', ':'))
    for k, (c, b) in sorted(tot.items()):
        log('level', k, c, 'tiles', round(b / 1e6, 1), 'MB', round(b / max(c, 1) / 1024, 1), 'KB/tile')
    log('total', round(sum(b for c, b in tot.values()) / 1e6, 1), 'MB')
