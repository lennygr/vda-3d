"""Add 1 m (level 10) and 0.5 m (level 11) terrain tiles where the 0.5 m DTM exists.

Same hierarchical coding as the 2 m pyramid (tiles_h.py): every tile keeps its parent's nodes and stores
residuals for the new ones. Nodes without 0.5 m data take the interpolated value (residual 0), so tiles
never get holes where the 2 m model has data.

usage: python3 fine.py g9.npy npzdir manifest.json outdir [--only r0 r1 c0 c1]
  npzdir: one npz per 0.5 m tile with h (uint16 dm, 0 = no data) and hdr [xllcorner, yllcorner, cellsize]
  --only: restrict to a window of the 2 m grid (rows/cols), for tests
Writes outdir/t/10/*.png, outdir/t/11/*.png and updates manifest bundles '10', '11'.
"""
import sys, os, json, zlib, struct, time, argparse
import numpy as np

N, NN, A, GRP, W_PNG = 128, 129, 131, 16, 1024
X0, Y0 = 329117, 5093888
B = 2048                               # fine block size (= one level-11 bundle)
t0 = time.time()


def log(*a):
    print(f'[{time.time()-t0:6.0f}s]', *a, flush=True)


# ---------------------------------------------------------------- coding (as tiles_h.py, Q = 0.1 m -> lossless dm)
def varbytes(r):
    r = r.astype(np.int64)
    z = (r << 1) ^ (r >> 63)
    lens = np.where(z < 254, 1, np.where(z - 254 < 65536, 3, 4))
    offs = np.cumsum(lens) - lens
    out = np.zeros(int(lens.sum()), np.uint8)
    s = lens == 1; out[offs[s]] = z[s]
    m = lens == 3; zm = z[m] - 254
    out[offs[m]] = 254; out[offs[m] + 1] = zm & 255; out[offs[m] + 2] = zm >> 8
    b = lens == 4; zb = z[b]
    out[offs[b]] = 255; out[offs[b] + 1] = zb & 255; out[offs[b] + 2] = (zb >> 8) & 255; out[offs[b] + 3] = zb >> 16
    return out.tobytes()


def _ffill_rows(f, valid):
    idx = np.where(valid, np.arange(f.shape[1])[None, :], 0)
    np.maximum.accumulate(idx, axis=1, out=idx)
    return np.take_along_axis(f, idx, axis=1), np.maximum.accumulate(valid, axis=1)


def fill(f, valid):
    a, ha = _ffill_rows(f, valid)
    b, hb = _ffill_rows(f[:, ::-1], valid[:, ::-1]); b = b[:, ::-1]
    g = np.where(valid, f, np.where(ha, a, b))
    rowok = valid.any(axis=1)
    if not rowok.all():
        idx = np.where(rowok, np.arange(len(rowok)), 0)
        np.maximum.accumulate(idx, out=idx)
        idx[:int(np.argmax(rowok))] = int(np.argmax(rowok))
        g = g[idx]
    return g


def encode_root(q, valid):
    f = fill(q, valid) if not valid.all() else q.copy()
    return f


def interp_child(E, valid_full, actual_full):
    od = np.arange(1, 132, 2)
    edge = (od < 3) | (od + 3 > 132)
    R = E[0:133:2, :]
    a, b, c, d = R[:, od - 3 + (od < 3) * 2], R[:, od - 1], R[:, od + 1], R[:, np.minimum(od + 3, 132)]
    predB1 = np.where(edge[None, :], (b + c + 1) >> 1, (-a + 9 * b + 9 * c - d + 8) >> 4)
    C = E[:, 0:133:2]
    a, b, c, d = C[od - 3 + (od < 3) * 2, :], C[od - 1, :], C[od + 1, :], C[np.minimum(od + 3, 132), :]
    predB2 = np.where(edge[:, None], (b + c + 1) >> 1, (-a + 9 * b + 9 * c - d + 8) >> 4)
    res = []
    act = actual_full[2:131:2, :][:, od]; val = valid_full[2:131:2, :][:, od]
    vB1 = predB1.copy(); vB1[1:66] = np.where(val, act, predB1[1:66])
    res.append((vB1[1:66] - predB1[1:66]).ravel())
    act = actual_full[:, 2:131:2][od, :]; val = valid_full[:, 2:131:2][od, :]
    vB2 = predB2.copy(); vB2[:, 1:66] = np.where(val, act, predB2[:, 1:66])
    res.append((vB2[:, 1:66] - predB2[:, 1:66]).ravel())
    E[np.ix_(np.arange(0, 133, 2), od)] = vB1
    E[np.ix_(od, np.arange(0, 133, 2))] = vB2
    oo = np.ix_(od, od)
    predC = (E[np.ix_(od - 1, od)] + E[np.ix_(od + 1, od)] + E[np.ix_(od, od - 1)] + E[np.ix_(od, od + 1)] + 2) >> 2
    vC = np.where(valid_full[oo], actual_full[oo], predC)
    res.append((vC - predC).ravel())
    E[oo] = vC
    return np.concatenate(res)


def parent_ext(parent_f, qx, qy):
    E = np.zeros((133, 133), np.int32)
    E[0:133:2, 0:133:2] = parent_f[qy * 64:qy * 64 + 67, qx * 64:qx * 64 + 67]
    return E


def tile_record(k, tx, ty, rb, valid, f):
    flags, mask = 0, b''
    if not valid.all():
        flags |= 1
        mask = np.packbits(valid.ravel(), bitorder='little').tobytes()
    hmin, hmax = int(f[valid].min()), int(f[valid].max())
    return struct.pack('<BHHBHHI', k, tx, ty, flags, hmin, hmax, len(rb)) + mask + rb


def pack(records):
    raw = b'VDA2' + struct.pack('<H', len(records)) + b''.join(records)
    H = (len(raw) + W_PNG - 1) // W_PNG
    raw += b'\0' * (H * W_PNG - len(raw))
    rows = b''.join(b'\0' + raw[r * W_PNG:(r + 1) * W_PNG] for r in range(H))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', W_PNG, H, 8, 0, 0, 0, 0))
            + ch(b'IDAT', zlib.compress(rows, 9)) + ch(b'IEND', b''))


# ---------------------------------------------------------------- 2 m pyramid (decoded parents, levels 0..9)
G9 = None


def raw_nodes(k, tx, ty, lo=-1, n=A):
    H, W = G9.shape
    s = 1 << (9 - k)
    u = (tx * N + lo + np.arange(n)) * s
    v = (ty * N + lo + np.arange(n)) * s
    okx, oky = (u >= 0) & (u < W), (v >= 0) & (v < H)
    out = np.zeros((n, n), np.int32)
    if okx.any() and oky.any():
        cols, rows = u[okx], v[oky]
        blk = np.asarray(G9[rows[0]:rows[-1] + 1:s, cols[0]:cols[-1] + 1:s])
        out[np.ix_(oky, okx)] = blk
    return out, out > 0


_pc = {}


def decoded9(k, tx, ty):
    key = (k, tx, ty)
    if key in _pc:
        return _pc[key]
    if k == 0:
        q, valid = raw_nodes(0, tx, ty)
        out = encode_root(q, valid) if valid[1:130, 1:130].any() else None
    else:
        p = decoded9(k - 1, tx >> 1, ty >> 1)
        out = None
        if p is not None:
            q, valid = raw_nodes(k, tx, ty, lo=-2, n=133)
            if valid[2:131, 2:131].any():
                E = parent_ext(p, tx & 1, ty & 1)
                interp_child(E, valid, q)
                out = E[1:132, 1:132].copy()
    _pc[key] = out
    return out


# ---------------------------------------------------------------- 0.5 m store
class Fine:
    def __init__(self):
        self.blocks = {}

    def put(self, r0, c0, a):
        """write array a (uint16 dm) with top-left at fine node (r0, c0); 0 = no data never overwrites."""
        h, w = a.shape
        for by in range(r0 // B, (r0 + h - 1) // B + 1):
            for bx in range(c0 // B, (c0 + w - 1) // B + 1):
                ra, rb = max(r0, by * B), min(r0 + h, by * B + B)
                ca, cb = max(c0, bx * B), min(c0 + w, bx * B + B)
                if ra >= rb or ca >= cb:
                    continue
                src = a[ra - r0:rb - r0, ca - c0:cb - c0]
                if not src.any():
                    continue
                blk = self.blocks.get((by, bx))
                if blk is None:
                    blk = self.blocks[(by, bx)] = np.zeros((B, B), np.uint16)
                dst = blk[ra - by * B:rb - by * B, ca - bx * B:cb - bx * B]
                np.copyto(dst, src, where=src > 0)

    def get(self, rows, cols):
        """values at the outer product of fine node rows x cols (int arrays, may be out of range)."""
        out = np.zeros((len(rows), len(cols)), np.int32)
        rb, cb = rows // B, cols // B
        for by in np.unique(rb):
            ri = np.nonzero(rb == by)[0]
            for bx in np.unique(cb):
                blk = self.blocks.get((int(by), int(bx)))
                if blk is None:
                    continue
                ci = np.nonzero(cb == bx)[0]
                out[np.ix_(ri, ci)] = blk[np.ix_(rows[ri] - by * B, cols[ci] - bx * B)]
        return out


def load_tiles(npzdir, fine, only):
    stats = []
    for f in sorted(os.listdir(npzdir)):
        if not f.endswith('.npz'):
            continue
        z = np.load(os.path.join(npzdir, f))
        h, (xll, yll, cs) = z['h'], z['hdr']
        assert abs(cs - 0.5) < 1e-6, (f, cs)
        nr, nc = h.shape
        cx0 = (xll + cs / 2 - X0) / 0.5                       # fine col of first cell centre
        ry0 = (Y0 - (yll + nr * cs - cs / 2)) / 0.5           # fine row of first cell centre
        fx, fy = cx0 - np.floor(cx0), ry0 - np.floor(ry0)
        if only:
            r0, r1, c0, c1 = only
            if ry0 > r1 * 4 or ry0 + nr < r0 * 4 or cx0 > c1 * 4 or cx0 + nc < c0 * 4:
                continue
        if fx < 1e-6 and fy < 1e-6:
            a, R0, C0 = h, int(round(ry0)), int(round(cx0))
        else:
            # nodes fall between cell centres: bilinear from the 2x2 surrounding cells (all must be valid)
            hf = h.astype(np.float32); v = h > 0
            ax = 1 - fx if fx > 1e-6 else 0.0; ay = 1 - fy if fy > 1e-6 else 0.0
            ix, iy = (1 if fx > 1e-6 else 0), (1 if fy > 1e-6 else 0)
            p00, p01 = hf[:nr - iy, :nc - ix], hf[:nr - iy, ix:]
            p10, p11 = hf[iy:, :nc - ix], hf[iy:, ix:]
            ok = v[:nr - iy, :nc - ix] & v[:nr - iy, ix:] & v[iy:, :nc - ix] & v[iy:, ix:]
            val = (p00 * (1 - ax) + p01 * ax) * (1 - ay) + (p10 * (1 - ax) + p11 * ax) * ay
            a = np.where(ok, np.rint(val), 0).astype(np.uint16)
            R0, C0 = int(np.ceil(ry0)), int(np.ceil(cx0))
        fine.put(R0, C0, a)
        stats.append((f, nr, nc, round(fx, 3), round(fy, 3), float((h > 0).mean())))
    return stats


# ---------------------------------------------------------------- main
def main():
    global G9
    ap = argparse.ArgumentParser()
    ap.add_argument('g9'); ap.add_argument('npzdir'); ap.add_argument('manifest'); ap.add_argument('outdir')
    ap.add_argument('--only', nargs=4, type=int)
    a = ap.parse_args()
    G9 = np.load(a.g9, mmap_mode='r')
    man = json.load(open(a.manifest))
    assert man['q'] == 0.1, 'fine levels assume lossless dm coding'
    fine = Fine()
    st = load_tiles(a.npzdir, fine, a.only)
    log('tiles', len(st), 'blocks', len(fine.blocks), 'offsets', sorted({(s[3], s[4]) for s in st}))

    # agreement between the 0.5 m and 2 m models at the shared 2 m nodes
    diffs = []
    for (by, bx), blk in list(fine.blocks.items())[:400]:
        sub = blk[::4, ::4].astype(np.int32)
        r0, c0 = by * B // 4, bx * B // 4
        g = np.asarray(G9[r0:r0 + sub.shape[0], c0:c0 + sub.shape[1]]).astype(np.int32)
        sub = sub[:g.shape[0], :g.shape[1]]
        m = (sub > 0) & (g > 0)
        if m.any():
            diffs.append((sub - g)[m])
    if diffs:
        d = np.abs(np.concatenate(diffs))
        log('|0.5 m - 2 m| at 2 m nodes (dm): median', float(np.median(d)), 'p90', float(np.percentile(d, 90)), 'p99', float(np.percentile(d, 99)))

    # which tiles have 0.5 m data: per level-11 tile (128 fine nodes) and level-10 tile (256)
    has11, has10 = set(), set()
    for (by, bx), blk in fine.blocks.items():
        cov = (blk > 0).reshape(B // N, N, B // N, N).any(axis=(1, 3))
        for j, i in zip(*np.nonzero(cov)):
            tx, ty = bx * (B // N) + int(i), by * (B // N) + int(j)
            if a.only:
                r0, r1, c0, c1 = a.only
                if not (c0 * 4 <= tx * N < c1 * 4 and r0 * 4 <= ty * N < r1 * 4):
                    continue
            has11.add((tx, ty)); has10.add((tx >> 1, ty >> 1))
    log('level-10 tiles', len(has10), 'level-11 tiles', len(has11))

    bund10 = {}
    for tx, ty in has10:
        bund10.setdefault((tx // GRP, ty // GRP), []).append((tx, ty))
    out_b = {'10': {}, '11': {}}
    size = {'10': 0, '11': 0}
    for d in ('10', '11'):
        os.makedirs(os.path.join(a.outdir, 't', d), exist_ok=True)
    for n, ((ax, ay), lst) in enumerate(sorted(bund10.items())):
        _pc.clear()
        dec10, recs, bits = {}, [], 0
        for tx, ty in sorted(lst, key=lambda t: (t[1], t[0])):
            p = decoded9(9, tx >> 1, ty >> 1)
            if p is None:
                continue
            u = np.arange(-2, 131)
            rows, cols = (ty * N + u) * 2, (tx * N + u) * 2
            q = fine.get(rows, cols)
            fv = q > 0
            # nodes count as valid where the 2 m model has data nearby, so tiles get no holes
            cr = np.clip(np.rint(rows / 4).astype(np.int64), 0, G9.shape[0] - 1)
            cc = np.clip(np.rint(cols / 4).astype(np.int64), 0, G9.shape[1] - 1)
            gvalid = np.asarray(G9[cr[0]:cr[-1] + 1, cc[0]:cc[-1] + 1])[np.ix_(cr - cr[0], cc - cc[0])] > 0
            E = parent_ext(p, tx & 1, ty & 1)
            r = interp_child(E, fv, q)
            f = E[1:132, 1:132].copy()
            mask = (fv | gvalid)[1:132, 1:132]
            if not mask[1:130, 1:130].any():
                continue
            dec10[(tx, ty)] = f
            recs.append(tile_record(10, tx, ty, varbytes(r), mask, f))
            bits |= 1 << ((ty - ay * GRP) * GRP + (tx - ax * GRP))
        if recs:
            data = pack(recs)
            open(os.path.join(a.outdir, 't', '10', f'{ax}_{ay}.png'), 'wb').write(data)
            out_b['10'][f'{ax}_{ay}'] = format(bits, '064x'); size['10'] += len(data)
        # the four level-11 bundles under this level-10 bundle
        for qy in range(2):
            for qx in range(2):
                bx2, by2 = ax * 2 + qx, ay * 2 + qy
                recs, bits = [], 0
                for ty in range(by2 * GRP, by2 * GRP + GRP):
                    for tx in range(bx2 * GRP, bx2 * GRP + GRP):
                        if (tx, ty) not in has11:
                            continue
                        p = dec10.get((tx >> 1, ty >> 1))
                        if p is None:
                            continue
                        u = np.arange(-2, 131)
                        rows, cols = ty * N + u, tx * N + u
                        q = fine.get(rows, cols)
                        fv = q > 0
                        cr = np.clip(np.rint(rows / 4).astype(np.int64), 0, G9.shape[0] - 1)
                        cc = np.clip(np.rint(cols / 4).astype(np.int64), 0, G9.shape[1] - 1)
                        gvalid = np.asarray(G9[cr[0]:cr[-1] + 1, cc[0]:cc[-1] + 1])[np.ix_(cr - cr[0], cc - cc[0])] > 0
                        E = parent_ext(p, tx & 1, ty & 1)
                        r = interp_child(E, fv, q)
                        f = E[1:132, 1:132]
                        mask = (fv | gvalid)[1:132, 1:132]
                        if not mask[1:130, 1:130].any():
                            continue
                        recs.append(tile_record(11, tx, ty, varbytes(r), mask, f))
                        bits |= 1 << ((ty - by2 * GRP) * GRP + (tx - bx2 * GRP))
                if recs:
                    data = pack(recs)
                    open(os.path.join(a.outdir, 't', '11', f'{bx2}_{by2}.png'), 'wb').write(data)
                    out_b['11'][f'{bx2}_{by2}'] = format(bits, '064x'); size['11'] += len(data)
        if n % 20 == 0:
            log('bundle', n, '/', len(bund10), {k: round(v / 1e6, 1) for k, v in size.items()})
    man['bundles']['10'], man['bundles']['11'] = out_b['10'], out_b['11']
    man['levels'] = 12
    man['stats']['10'] = [len(out_b['10']), size['10']]; man['stats']['11'] = [len(out_b['11']), size['11']]
    json.dump(man, open(os.path.join(a.outdir, 'manifest.json'), 'w'), separators=(',', ':'))
    log('done', {k: (len(out_b[k]), round(v / 1e6, 1)) for k, v in size.items()})


if __name__ == '__main__':
    main()
