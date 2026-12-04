"""Better buildings where the 0.5 m DSM (2005, valley floors) exists: eave and ridge heights and the roof shape.

usage: python3 roofs05.py <dir with DSM05_0005_*.zip> <repo root>
Reads every f/{ax}_{ay}.png (VDF1 or VDF2), fits a roof model to the DSM 0.5 m cells inside each building
footprint and rewrites the area as VDF2: the same as VDF1 but each building record has one more byte, the roof type
after the roof height:  0 unknown (viewer guesses, as for VDF1), 1 flat, 2 gable with the ridge along the long side
of the footprint's minimum-area rectangle, 3 gable with the ridge along the short side, 4 hipped.
Buildings outside the DSM05 cover keep their heights and get type 0.
"""
import sys, os, io, glob, json, zlib, struct, zipfile
import numpy as np
from PIL import Image

X0, Y0, N, GRP = 329117, 5093888, 128, 16
AREA = N * GRP                       # area size in 2 m grid nodes
src, root = sys.argv[1:3]
DEBUG = os.environ.get('DEBUG')
FX = json.load(open(os.path.join(root, 'features.json')))
OFF = FX['off']


def pack(payload):
    W_PNG = 1024
    Hh = (len(payload) + W_PNG - 1) // W_PNG
    raw = payload + b'\0' * (Hh * W_PNG - len(payload))
    rows = b''.join(b'\0' + raw[r * W_PNG:(r + 1) * W_PNG] for r in range(Hh))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', W_PNG, Hh, 8, 0, 0, 0, 0))
            + ch(b'IDAT', zlib.compress(rows, 9)) + ch(b'IEND', b''))


def read_area(path):
    raw = np.asarray(Image.open(path), np.uint8).tobytes()
    magic = raw[:4]
    assert magic in (b'VDF1', b'VDF2'), path
    nt, nb, nl = struct.unpack_from('<III', raw, 4)
    q = 16
    t0 = q
    for _ in range(nt):
        c = struct.unpack_from('<H', raw, q + 4)[0]; q += 6 + 4 * c
    trees = raw[t0:q]
    blds = []
    for _ in range(nb):
        n = raw[q]; base, wall, roof = struct.unpack_from('<HHH', raw, q + 1); q += 7
        typ = 0
        if magic == b'VDF2':
            typ = raw[q]; q += 1
        pts = np.frombuffer(raw, '<u2', 2 * n, q).reshape(n, 2).astype(np.float64); q += 4 * n
        blds.append([n, base, wall, roof, typ, pts])
    l0 = q
    for _ in range(nl):
        n = struct.unpack_from('<H', raw, q + 2)[0]; q += 4 + 6 * n
    return nt, trees, blds, nl, raw[l0:q]


def obb(P):
    """Minimum-area rectangle as in index.html: unit axis (ux,uy) of the long side, extents a0..a1 (long), b0..b1."""
    best = None
    n = len(P)
    for j in range(n):
        x0, y0 = P[j]; x1, y1 = P[(j + 1) % n]
        L = np.hypot(x1 - x0, y1 - y0)
        if L < 0.5:
            continue
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        pa = P[:, 0] * ux + P[:, 1] * uy; pb = -P[:, 0] * uy + P[:, 1] * ux
        ar = (pa.max() - pa.min()) * (pb.max() - pb.min())
        if best is None or ar < best[0]:
            best = (ar, ux, uy, pa.min(), pa.max(), pb.min(), pb.max())
    if best is None:
        return None
    ar, ux, uy, a0, a1, b0, b1 = best
    if a1 - a0 < b1 - b0:
        ux, uy = -uy, ux; a0, a1, b0, b1 = b0, b1, -a1, -a0
    return ux, uy, a0, a1, b0, b1, ar


def inside(px, py, P):
    c = np.zeros(px.shape, bool)
    n = len(P)
    for j in range(n):
        xj, yj = P[j]; xk, yk = P[j - 1]
        m = (yj > py) != (yk > py)
        c ^= m & (px < (xk - xj) * (py - yj) / np.where(yk == yj, 1e-9, yk - yj) + xj)
    return c


def edge_dist(px, py, P):
    d = np.full(px.shape, 1e9)
    n = len(P)
    for j in range(n):
        x0, y0 = P[j - 1]; x1, y1 = P[j]
        dx, dy = x1 - x0, y1 - y0; L2 = dx * dx + dy * dy or 1e-9
        t = np.clip(((px - x0) * dx + (py - y0) * dy) / L2, 0, 1)
        d = np.minimum(d, np.hypot(px - x0 - t * dx, py - y0 - t * dy))
    return d


def fit(P, z, gx, gy, ground):
    """-> (wall, roof, type) in metres, or None."""
    o = obb(P)
    if o is None:
        return None
    ux, uy, a0, a1, b0, b1, ar = o
    u = gx * ux + gy * uy; v = -gx * uy + gy * ux
    du = np.abs(u - (a0 + a1) / 2); dv = np.abs(v - (b0 + b1) / 2)
    hl, hw = (a1 - a0) / 2, (b1 - b0) / 2
    feats = {1: None, 2: dv, 3: du, 4: np.maximum(dv, du - (hl - hw))}
    keep = np.ones(len(z), bool)
    best = None
    for _ in range(2):                                   # fit, drop outliers (chimneys, trees, antennas), refit
        res = {}
        for t, f in feats.items():
            zz = z[keep]
            if f is None:
                c = np.median(zz); r = zz - c; res[t] = (np.sqrt(np.mean(r ** 2)), c, 0.0)
            else:
                A = np.stack([np.ones(keep.sum()), -f[keep]], 1)
                (a, b), *_ = np.linalg.lstsq(A, zz, rcond=None)
                if b < 0.15:                             # slope below ~8°: not a pitched roof
                    continue
                r = zz - (a - b * f[keep]); res[t] = (np.sqrt(np.mean(r ** 2)), a, b)
        if DEBUG: print({t: tuple(round(float(x), 2) for x in v) for t, v in res.items()}, round(hl, 1), round(hw, 1), keep.sum())
        best = min(res, key=lambda t: res[t][0] * (1.0 if t == 1 else 1.12))   # pitched roofs must fit better
        rms, a, b = res[best]
        model = np.full(len(z), a) if best == 1 else a - b * feats[best]
        keep = np.abs(z - model) < max(1.0, 2.5 * rms)
        if keep.sum() < 8:
            return None
    rms, a, b = res[best]
    if best == 1:
        roof = wall = float(np.percentile(z[keep], 60))
    else:
        half = hl if best == 3 else hw                    # distance from ridge to the eave wall
        roof = a; wall = a - b * half
        if best == 4:
            wall = a - b * hw
    wall = max(ground + 2.2, wall); roof = max(wall, roof)
    if roof - ground > 80 or rms > 3.5:
        return None
    return wall, roof, best


def load_dsm(zp):
    with zipfile.ZipFile(zp) as zf:
        name = [n for n in zf.namelist() if n.upper().endswith('.ASC')][0]
        data = zf.read(name)
    hdr, i = {}, 0
    lines = data.split(b'\n', 6)
    for ln in lines[:6]:
        k, v = ln.split()[:2]; hdr[k.decode().upper()] = float(v)
    z = np.array(lines[6].split(), np.float32)
    nc, nr = int(hdr['NCOLS']), int(hdr['NROWS'])
    z = z[:nc * nr].reshape(nr, nc)
    xll = hdr.get('XLLCENTER', hdr.get('XLLCORNER', 0) + hdr['CELLSIZE'] / 2)
    yll = hdr.get('YLLCENTER', hdr.get('YLLCORNER', 0) + hdr['CELLSIZE'] / 2)
    nd = hdr.get('NODATA_VALUE', -9999)
    z[z <= nd + 1] = np.nan
    return z, xll, yll + (nr - 1) * hdr['CELLSIZE'], hdr['CELLSIZE']      # top-left cell centre


def window(Z, xl, yt, cs, W, pad):
    nr, nc = Z.shape
    c0 = int(np.floor((W[:, 0].min() - xl) / cs)) - pad; c1 = int(np.ceil((W[:, 0].max() - xl) / cs)) + pad
    r0 = int(np.floor((yt - W[:, 1].max()) / cs)) - pad; r1 = int(np.ceil((yt - W[:, 1].min()) / cs)) + pad
    if c0 < 0 or r0 < 0 or c1 >= nc or r1 >= nr:
        return None
    gx, gy = np.meshgrid(xl + np.arange(c0, c1 + 1) * cs, yt - np.arange(r0, r1 + 1) * cs)
    return gx, gy, Z[r0:r1 + 1, c0:c1 + 1]


def find_shift(Z, xl, yt, cs, idx):
    """OSM footprints and the DSM do not line up exactly (datum transformation): the shift (m) that puts the most
    raised DSM cells (> 2.5 m above the ground) inside the footprints of these buildings."""
    rng = np.random.default_rng(1)
    idx = rng.permutation(idx)[:150]
    wins = []
    for i in idx:
        b = allb[i]; w = window(Z, xl, yt, cs, b[6], 16)
        if w is not None:
            wins.append((b[6], w[0], w[1], np.nan_to_num(w[2] - b[1] / 10, nan=0) > 2.5))
    if len(wins) < 10:
        return np.zeros(2)
    best, c = (-1, None), np.zeros(2)
    for step, span in ((1.0, 6), (0.25, 1)):
        cand = [c + [dx, dy] for dx in np.arange(-span, span + 1e-6, step) for dy in np.arange(-span, span + 1e-6, step)]
        best = (-1, None)
        for d in cand:
            sc = np.mean([t[inside(gx, gy, W + d)].mean() if True else 0 for W, gx, gy, t in wins])
            if sc > best[0]:
                best = (sc, d)
        c = best[1]
    return c


# ---- buildings of all areas, in world coordinates
areas = {}
for path in sorted(glob.glob(os.path.join(root, 'f', '*.png'))):
    ak = os.path.basename(path)[:-4]
    ax, ay = map(int, ak.split('_'))
    nt, trees, blds, nl, lines = read_area(path)
    for b in blds:
        P = b[5]
        b.append(np.stack([X0 + 2 * (ax * AREA + (P[:, 0] - OFF) / 20), Y0 - 2 * (ay * AREA + (P[:, 1] - OFF) / 20)], 1))
    areas[ak] = (nt, trees, blds, nl, lines)
allb = [b for a in areas.values() for b in a[2]]
cx = np.array([b[6][:, 0].mean() for b in allb]); cy = np.array([b[6][:, 1].mean() for b in allb])
print('areas', len(areas), 'buildings', len(allb), flush=True)

# ---- one DSM tile at a time
done = np.zeros(len(allb), bool)
stats = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}
for zp in sorted(glob.glob(os.path.join(src, '*.zip'))):
    try:
        Z, xl, yt, cs = load_dsm(zp)
    except Exception as e:
        print('skip', zp, e, flush=True); continue
    nr, nc = Z.shape
    sel = np.where(~done & (cx > xl + 10) & (cx < xl + (nc - 1) * cs - 10) & (cy < yt - 10) & (cy > yt - (nr - 1) * cs + 10))[0]
    if not len(sel):
        continue
    shift = find_shift(Z, xl, yt, cs, sel)
    for i in sel:
        b = allb[i]; W = b[6] + shift
        w = window(Z, xl, yt, cs, W, 0)
        if w is None:
            continue
        gx, gy, z = w
        m = inside(gx, gy, W) & ~np.isnan(z)
        m &= edge_dist(gx, gy, W) > 0.6                   # wall edges mix roof and ground
        if m.sum() < 12:
            continue
        ground = b[1] / 10
        cxm, cym = W[:, 0].mean(), W[:, 1].mean()
        r = fit(W - [cxm, cym], z[m].astype(np.float64), gx[m] - cxm, gy[m] - cym, ground)
        done[i] = True
        if r is None:
            continue
        wall, roof, typ = r
        b[2] = int(round(min(65535, wall * 10))); b[3] = int(round(min(65535, roof * 10))); b[4] = typ
        stats[typ] += 1
    print(os.path.basename(zp), len(sel), 'shift', shift.round(2), stats, flush=True)

# ---- write back as VDF2
size = 0
for ak, (nt, trees, blds, nl, lines) in areas.items():
    out = [b'VDF2', struct.pack('<III', nt, len(blds), nl), trees]
    for n, base, wall, roof, typ, P, W in blds:
        out.append(struct.pack('<BHHHB', n, base, wall, roof, typ) + P.astype('<u2').tobytes())
    out.append(lines)
    data = pack(b''.join(out))
    open(os.path.join(root, 'f', ak + '.png'), 'wb').write(data); size += len(data)
print('written', len(areas), 'areas', round(size / 1e6, 1), 'MB', 'roof types', stats)
