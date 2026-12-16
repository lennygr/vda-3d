"""Piemonte Nord: aerial-photo pyramid aligned to the terrain tiles, from the regional WMS
(Ripresa aerea ICE 2009-2011, ortofoto RGB, Regione Piemonte, CC BY 4.0).

One image of PX x PX texels per terrain tile; level 9 (640 m tiles on the 5 m grid) from the WMS, levels 0-8 by
2 x 2 averaging. Work goes by level-5 tile (16 x 16 level-9 tiles), the WMS is asked for 4 x 4 level-9 tiles at once,
at most --jobs requests in flight.
Output: out/<k>/<ax>_<ay>/<tx>_<ty>.webp and out/orto.json (bitsets per 16 x 16 bundle, like the terrain manifest).

usage: python3 pn_orto.py manifest.json out [--px 512] [--q 62] [--jobs 3] [--only N]
"""
import os, io, json, time, argparse, urllib.request
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('manifest'); ap.add_argument('out')
ap.add_argument('--px', type=int, default=512); ap.add_argument('--q', type=int, default=62)
ap.add_argument('--jobs', type=int, default=3); ap.add_argument('--only', type=int, default=0)
ap.add_argument('--wms', default='https://geomap.reteunitaria.piemonte.it/mapproxy/service')
ap.add_argument('--layer', default='rp_ortofoto_2010')
A = ap.parse_args()
M = json.load(open(A.manifest))
N, X0, Y0, CS, PX = M['n'], M['x0'], M['y0'], M['cell'], A.px
t0 = time.time()


def log(*a):
    print(f'[{time.time() - t0:6.0f}s]', *a, flush=True)


def tiles_of(k):
    out = set()
    for bk, h in M['bundles'].get(str(k), {}).items():
        ax, ay = map(int, bk.split('_')); v = int(h, 16)
        for b in range(256):
            if v >> b & 1:
                out.add((ax * 16 + (b & 15), ay * 16 + (b >> 4)))
    return out


T9 = tiles_of(9)
span = lambda k: N * CS * 2 ** (9 - k)
L5 = sorted({(x >> 4, y >> 4) for x, y in T9})
if A.only:
    L5 = L5[len(L5) // 2:len(L5) // 2 + A.only]
log('level-9 tiles', len(T9), 'level-5 blocks', len(L5))
written = {}
nbytes = {}


def save(k, tx, ty, img):
    a = np.asarray(img)
    if a.mean() > 252 or a.max() < 4:                  # blank (outside the photo)
        return
    d = os.path.join(A.out, str(k), f'{tx >> 4}_{ty >> 4}')
    os.makedirs(d, exist_ok=True)
    b = io.BytesIO(); img.save(b, 'WEBP', quality=A.q, method=4)
    open(os.path.join(d, f'{tx}_{ty}.webp'), 'wb').write(b.getvalue())
    written.setdefault(k, set()).add((tx, ty)); nbytes[k] = nbytes.get(k, 0) + b.tell()


def getmap(bx, by, n=4):
    """n x n level-9 tiles starting at (bx, by): one image n*PX wide."""
    s = span(9)
    x0, x1 = X0 + bx * s, X0 + (bx + n) * s
    y1, y0 = Y0 - by * s, Y0 - (by + n) * s
    url = (f'{A.wms}?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap&LAYERS={A.layer}&STYLES=&CRS=EPSG:32632'
           f'&BBOX={x0},{y0},{x1},{y1}&WIDTH={n * PX}&HEIGHT={n * PX}&FORMAT=image/jpeg')
    for i in range(6):
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                data = r.read()
            return bx, by, Image.open(io.BytesIO(data)).convert('RGB')
        except Exception as e:
            err = e; time.sleep(10 * (i + 1))
    log('ERR', bx, by, repr(err)); return bx, by, None


lv5 = {}
for n5, (ax, ay) in enumerate(L5):
    mine = {(x, y) for x, y in T9 if x >> 4 == ax and y >> 4 == ay}
    blocks = sorted({(x // 4 * 4, y // 4 * 4) for x, y in mine})
    img9 = {}
    with ThreadPoolExecutor(A.jobs) as ex:
        for bx, by, im in ex.map(lambda b: getmap(*b), blocks):
            if im is None:
                continue
            for j in range(4):
                for i in range(4):
                    if (bx + i, by + j) in mine:
                        img9[(bx + i, by + j)] = im.crop((i * PX, j * PX, (i + 1) * PX, (j + 1) * PX))
    for (x, y), im in img9.items():
        save(9, x, y, im)
    cur = img9
    for k in range(8, 4, -1):                           # levels 8..5 inside this block
        nxt = {}
        for (x, y) in {(x >> 1, y >> 1) for x, y in cur}:
            big = Image.new('RGB', (2 * PX, 2 * PX), (255, 255, 255))
            for j in range(2):
                for i in range(2):
                    c = cur.get((2 * x + i, 2 * y + j))
                    if c is not None:
                        big.paste(c, (i * PX, j * PX))
            nxt[(x, y)] = big.resize((PX, PX), Image.BOX)
            save(k, x, y, nxt[(x, y)])
        cur = nxt
    lv5.update(cur)
    if n5 % 5 == 0:
        log(n5 + 1, '/', len(L5), {k: (len(v), round(nbytes[k] / 1e6, 1)) for k, v in sorted(written.items())})
cur = lv5
for k in range(4, -1, -1):
    nxt = {}
    for (x, y) in {(x >> 1, y >> 1) for x, y in cur}:
        big = Image.new('RGB', (2 * PX, 2 * PX), (255, 255, 255))
        for j in range(2):
            for i in range(2):
                c = cur.get((2 * x + i, 2 * y + j))
                if c is not None:
                    big.paste(c, (i * PX, j * PX))
        nxt[(x, y)] = big.resize((PX, PX), Image.BOX)
        save(k, x, y, nxt[(x, y)])
    cur = nxt


def bundles_of(tl):
    out = {}
    for x, y in tl:
        kk = f'{x >> 4}_{y >> 4}'
        out[kk] = out.get(kk, 0) | 1 << ((y & 15) * 16 + (x & 15))
    return {kk: format(v, '064x') for kk, v in out.items()}


man = {'v': 1, 'px': PX, 'fmt': 'webp', 'x0': X0, 'y0': Y0, 'n': N, 'cell': CS, 'crs': M['crs'],
       'src': 'Ripresa aerea ICE 2009-2011, ortofoto RGB, Regione Piemonte, CC BY 4.0',
       'levels': {str(k): bundles_of(v) for k, v in sorted(written.items())},
       'stats': {str(k): [len(v), nbytes[k]] for k, v in sorted(written.items())}}
json.dump(man, open(os.path.join(A.out, 'orto.json'), 'w'), separators=(',', ':'))
log('done', {k: (len(v), round(nbytes[k] / 1e6, 1)) for k, v in sorted(written.items())}, 'MB total', round(sum(nbytes.values()) / 1e6, 1))
