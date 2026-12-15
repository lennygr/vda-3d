"""Hierarchical (interpolative) tile coder.

Pyramid = pure decimation of the 2 m grid, so every tile's even nodes are its parent's nodes.
A tile stores only the 3/4 new nodes, as residuals against a cubic/bilinear interpolation of
the parent; the level-0 root is coded with a causal predictor. Heights are quantised to Q metres.

usage: python3 tiles_h.py g9.npy outdir Q [maxbundles_per_level]
g9.npy.json must hold 'hdr' (xllcorner, yllcorner, ncols, nrows, cellsize) and may hold 'crs'.
"""
import sys, os, json, zlib, struct, time
import numpy as np
from multiprocessing import Pool

N, NN, A = 128, 129, 131        # cells, drawn nodes, stored nodes (1-node apron)
GRP = 16                         # bundle = 16x16 tiles
W_PNG = 1024
g9path, outdir, Q = sys.argv[1], sys.argv[2], float(sys.argv[3])
LIMIT = int(sys.argv[4]) if len(sys.argv) > 4 else 0
QI = int(round(Q * 10))          # quantum in decimetres (grid unit)
_G9 = None


def g9():
    global _G9
    if _G9 is None:
        _G9 = np.load(g9path, mmap_mode='r')
    return _G9


def raw_nodes(k, tx, ty, lo=-1, n=A):
    """Quantised heights (int32) and validity for nodes u,v in [lo, lo+n) of tile (k,tx,ty)."""
    G = g9()
    H, W = G.shape
    s = 1 << (9 - k)
    u = (tx * N + lo + np.arange(n)) * s
    v = (ty * N + lo + np.arange(n)) * s
    okx, oky = (u >= 0) & (u < W), (v >= 0) & (v < H)
    out = np.zeros((n, n), np.int32)
    if okx.any() and oky.any():
        cols, rows = u[okx], v[oky]
        if s == 1:
            blk = np.asarray(G[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1])
        else:
            blk = np.asarray(G[rows[0]:rows[-1] + 1:s, cols[0]:cols[-1] + 1:s])
        out[np.ix_(oky, okx)] = blk
    valid = out > 0
    q = (out + QI // 2) // QI
    return q, valid


# ---------- byte coding ----------
def varbytes(r):
    r = r.astype(np.int64)
    z = (r << 1) ^ (r >> 63)
    lens = np.where(z < 254, 1, np.where(z - 254 < 65536, 3, 4))
    offs = np.cumsum(lens) - lens
    out = np.zeros(int(lens.sum()), np.uint8)
    s = lens == 1
    out[offs[s]] = z[s]
    m = lens == 3
    zm = z[m] - 254
    out[offs[m]] = 254
    out[offs[m] + 1] = zm & 255
    out[offs[m] + 2] = zm >> 8
    b = lens == 4
    zb = z[b]
    out[offs[b]] = 255
    out[offs[b] + 1] = zb & 255
    out[offs[b] + 2] = (zb >> 8) & 255
    out[offs[b] + 3] = zb >> 16
    return out.tobytes()


# ---------- root (causal) ----------
def _ffill_rows(f, valid):
    idx = np.where(valid, np.arange(f.shape[1])[None, :], 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    return np.take_along_axis(f, idx, axis=1), np.maximum.accumulate(valid, axis=1)


def fill(f, valid):
    a, ha = _ffill_rows(f, valid)
    b, hb = _ffill_rows(f[:, ::-1], valid[:, ::-1])
    b = b[:, ::-1]
    g = np.where(valid, f, np.where(ha, a, b))
    rowok = valid.any(axis=1)
    if not rowok.all():
        idx = np.where(rowok, np.arange(len(rowok)), 0)
        np.maximum.accumulate(idx, out=idx)
        first = int(np.argmax(rowok))
        idx[:first] = first
        g = g[idx]
    return g


def encode_root(q, valid):
    f = fill(q, valid) if not valid.all() else q.copy()
    P = np.zeros_like(f)
    P[0, 1:] = f[0, :-1]
    P[1:, 0] = f[:-1, 0]
    P[1:, 1:A - 1] = f[1:, 0:A - 2] + ((f[:-1, 2:A] - f[:-1, 0:A - 2]) >> 1)
    P[1:, A - 1] = f[1:, A - 2] + f[:-1, A - 1] - f[:-1, A - 2]
    return varbytes((f - P).ravel()), f


# ---------- child (interpolative) ----------
def interp_child(E, valid_full, actual_full):
    """E: 133x133 int32 holding parent values at even (u,v) (u,v in [-2,130]).
    Fills odd positions with predictions/actuals in place; returns stored residual arrays."""
    # pass B rows: odd u, even v (all even v in [-2,130])
    ev = slice(0, 133, 2)            # even nodes (u=-2..130)
    od = np.arange(1, 132, 2)         # odd nodes  (u=-1..129) as E indices
    R = E[ev, :]                      # even rows, 67 x 133
    a, b, c, d = R[:, od - 3 + (od < 3) * 2], R[:, od - 1], R[:, od + 1], R[:, np.minimum(od + 3, 132)]
    cubic = (-a + 9 * b + 9 * c - d + 8) >> 4
    lin = (b + c + 1) >> 1
    edge = (od < 3) | (od + 3 > 132)
    predB1 = np.where(edge[None, :], lin, cubic)          # 67 x 66
    # pass B cols: even u, odd v
    C = E[:, ev]                                          # 133 x 67
    a, b, c, d = C[od - 3 + (od < 3) * 2, :], C[od - 1, :], C[od + 1, :], C[np.minimum(od + 3, 132), :]
    cubic = (-a + 9 * b + 9 * c - d + 8) >> 4
    lin = (b + c + 1) >> 1
    predB2 = np.where(edge[:, None], lin, cubic)          # 66 x 67
    # actual values where stored & valid
    res = []
    # B1 stored for even v in [0,128] -> E rows 2..130 step 2 -> R index 1..65
    act = actual_full[2:131:2, :][:, od]
    val = valid_full[2:131:2, :][:, od]
    vB1 = predB1.copy()
    vB1[1:66] = np.where(val, act, predB1[1:66])
    res.append((vB1[1:66] - predB1[1:66]).ravel())
    act = actual_full[:, 2:131:2][od, :]
    val = valid_full[:, 2:131:2][od, :]
    vB2 = predB2.copy()
    vB2[:, 1:66] = np.where(val, act, predB2[:, 1:66])
    res.append((vB2[:, 1:66] - predB2[:, 1:66]).ravel())
    E[np.ix_(np.arange(0, 133, 2), od)] = vB1
    E[np.ix_(od, np.arange(0, 133, 2))] = vB2
    # pass C: odd,odd
    oo = np.ix_(od, od)
    predC = (E[np.ix_(od - 1, od)] + E[np.ix_(od + 1, od)] + E[np.ix_(od, od - 1)] + E[np.ix_(od, od + 1)] + 2) >> 2
    act = actual_full[oo]
    val = valid_full[oo]
    vC = np.where(val, act, predC)
    res.append((vC - predC).ravel())
    E[oo] = vC
    return np.concatenate(res)


def parent_ext(parent_f, qx, qy):
    """Child-extended even grid from the parent's decoded 131x131 array."""
    E = np.zeros((133, 133), np.int32)
    p0x, p0y = qx * 64 - 1, qy * 64 - 1           # parent node for child u=-2
    sub = parent_f[p0y + 1:p0y + 1 + 67, p0x + 1:p0x + 1 + 67]
    E[0:133:2, 0:133:2] = sub
    return E


def encode_child(k, tx, ty, parent_f):
    q, valid = raw_nodes(k, tx, ty, lo=-2, n=133)        # u,v in [-2,130]
    inner = valid[2:131, 2:131]
    if not inner.any():
        return None
    E = parent_ext(parent_f, tx & 1, ty & 1)
    r = interp_child(E, valid, q)
    f = E[1:132, 1:132].copy()                             # decoded child, u,v in [-1,129]
    return r, f, valid[1:132, 1:132]


def tile_record(k, tx, ty, residual_bytes, valid, f):
    vv = valid
    flags, mask = 0, b''
    if not vv.all():
        flags |= 1
        mask = np.packbits(vv.ravel(), bitorder='little').tobytes()
    hmin, hmax = int(f[vv].min()), int(f[vv].max())
    return struct.pack('<BHHBHHI', k, tx, ty, flags, hmin, hmax, len(residual_bytes)) + mask + residual_bytes


def _chunk(t, d):
    return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)


def pack(records):
    raw = b'VDA2' + struct.pack('<H', len(records)) + b''.join(records)
    H = (len(raw) + W_PNG - 1) // W_PNG
    raw += b'\0' * (H * W_PNG - len(raw))
    rows = b''.join(b'\0' + raw[r * W_PNG:(r + 1) * W_PNG] for r in range(H))
    return (b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', struct.pack('>IIBBBBB', W_PNG, H, 8, 0, 0, 0, 0))
            + _chunk(b'IDAT', zlib.compress(rows, 9)) + _chunk(b'IEND', b''))


def ntiles(k):
    H, W = g9().shape
    s = 1 << (9 - k)
    w, h = (W - 1) // s + 1, (H - 1) // s + 1
    return (w - 1 + N - 1) // N, (h - 1 + N - 1) // N


# decoded parents are recomputed per bundle (deterministic), cached per process
_pcache = {}


def decoded_tile(k, tx, ty):
    """Decoded 131x131 array for a tile (None if the tile is not stored)."""
    key = (k, tx, ty)
    if key in _pcache:
        return _pcache[key]
    if k == 0:
        q, valid = raw_nodes(0, tx, ty)
        if not valid[1:130, 1:130].any():
            out = None
        else:
            _, f = encode_root(q, valid)
            out = f
    else:
        p = decoded_tile(k - 1, tx >> 1, ty >> 1)
        if p is None:
            out = None
        else:
            e = encode_child(k, tx, ty, p)
            out = None if e is None else e[1]
    _pcache[key] = out
    return out


def do_bundle(args):
    k, ax, ay = args
    _pcache.clear()
    recs, bits = [], 0
    for dy in range(GRP):
        for dx in range(GRP):
            tx, ty = ax * GRP + dx, ay * GRP + dy
            p = decoded_tile(k - 1, tx >> 1, ty >> 1)
            if p is None:
                continue
            e = encode_child(k, tx, ty, p)
            if e is None:
                continue
            r, f, valid = e
            recs.append(tile_record(k, tx, ty, varbytes(r), valid, f))
            bits |= 1 << (dy * GRP + dx)
    if not recs:
        return k, ax, ay, 0, 0
    png = pack(recs)
    d = os.path.join(outdir, 't', str(k))
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f'{ax}_{ay}.png'), 'wb').write(png)
    return k, ax, ay, bits, len(png)


if __name__ == '__main__':
    os.makedirs(os.path.join(outdir, 't'), exist_ok=True)
    t0 = time.time()
    J = json.load(open(g9path + '.json'))
    meta = J['hdr']
    cs = float(meta['cellsize'])
    man = {'v': 2, 'n': N, 'apron': 1, 'group': GRP, 'levels': 10, 'q': Q, 'cell': cs,
           'x0': meta['xllcorner'] + cs / 2, 'y0': meta['yllcorner'] + int(meta['nrows']) * cs - cs / 2,
           'w': int(meta['ncols']), 'h': int(meta['nrows']), 'crs': J.get('crs', 'EPSG:23032'), 'bundles': {}, 'stats': {}}
    # base: levels 0..4 in parent-first order
    recs, base = [], []
    q, valid = raw_nodes(0, 0, 0)
    rb, f = encode_root(q, valid)
    recs.append(tile_record(0, 0, 0, rb, valid, f)); base.append([0, 0, 0])
    _pcache[(0, 0, 0)] = f
    for k in range(1, 5):
        nx, ny = ntiles(k)
        for ty in range(ny):
            for tx in range(nx):
                p = decoded_tile(k - 1, tx >> 1, ty >> 1)
                if p is None:
                    continue
                e = encode_child(k, tx, ty, p)
                if e is None:
                    continue
                r, fc, vc = e
                _pcache[(k, tx, ty)] = fc
                recs.append(tile_record(k, tx, ty, varbytes(r), vc, fc)); base.append([k, tx, ty])
    png = pack(recs)
    open(os.path.join(outdir, 't', 'base.png'), 'wb').write(png)
    man['base'] = base
    man['stats']['base'] = len(png)
    print('base', len(base), len(png), flush=True)
    _pcache.clear()
    for k in range(5, 10):
        nx, ny = ntiles(k)
        jobs = [(k, ax, ay) for ay in range((ny + GRP - 1) // GRP) for ax in range((nx + GRP - 1) // GRP)]
        if LIMIT:
            jobs = jobs[len(jobs) // 2: len(jobs) // 2 + LIMIT]
        tot, bund = 0, {}
        with Pool(os.cpu_count() or 2) as pool:
            for kk, ax, ay, bits, clen in pool.imap_unordered(do_bundle, jobs, chunksize=1):
                if bits:
                    bund[f'{ax}_{ay}'] = format(bits, '064x')
                    tot += clen
        man['bundles'][str(k)] = bund
        man['stats'][str(k)] = [len(bund), tot]
        print(k, len(bund), 'bundles', round(tot / 1e6, 2), 'MB', f'{time.time()-t0:.0f}s', flush=True)
    json.dump(man, open(os.path.join(outdir, 'manifest.json'), 'w'), separators=(',', ':'))
