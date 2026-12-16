"""Build the 'virtual world' layers on top of the terrain tiles.

Inputs : DTM grid (g9, uint16 dm), DSM grid (uint16 dm, 0 = no data), OSM json.gz (Overpass 'out geom').
Outputs: c/base.png, c/{k}/{ax}_{ay}.png  land-cover class per terrain-tile vertex (same bundles as t/)
         f/{ax}_{ay}.png                  per 4 km area: trees (grouped by 256 m tile), buildings, water and cable lines
         features.json                    index of written areas

usage: python3 features.py g9.npy dsm.npy osmdir manifest.json outdir [--win r0 r1 c0 c1] [--dsm-off R C] [--max-cls-level K]
--win      restricts processing to a sub-grid (rows/cols of the 2 m grid); use multiples of 512 so coarse levels align
--dsm-off  global row/col of dsm[0,0] when the DSM file is a crop
"""
import sys, os, json, gzip, zlib, struct, time, argparse
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

_M = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else {'x0': 329117, 'y0': 5093888, 'w': 44174, 'h': 28557, 'cell': 2.0, 'crs': 'EPSG:23032'}
X0, Y0, GW, GH = _M['x0'], _M['y0'], _M['w'], _M['h']   # centre of top-left DTM cell, grid size
CELL = float(_M.get('cell', 2.0))                       # metres per level-9 node
CRS = int(str(_M.get('crs', 'EPSG:23032')).split(':')[-1])
UNIT = 0.1 if CELL <= 2 else 0.25                       # metres per unit of the local feature coordinates (uint16)
N, NN, GRP = 128, 129, 16
OFF = 2000                                       # local coords offset (0.1 m units) so features may stick out of their area
t0 = time.time()


def log(*a):
    print(f'[{time.time()-t0:6.0f}s]', *a, flush=True)


# ---------------------------------------------------------------- projection
try:
    from pyproj import Transformer
    _tr = Transformer.from_crs(4326, CRS, always_xy=True)

    def project(lon, lat):
        return _tr.transform(np.asarray(lon), np.asarray(lat))
    PROJ = 'pyproj'
except Exception:                                      # fallback: 3-parameter shift + UTM (about 5 m accuracy)
    PROJ = 'fallback'

    def project(lon, lat):
        lon = np.radians(np.asarray(lon, float)); lat = np.radians(np.asarray(lat, float))
        a, f = 6378137.0, 1 / 298.257223563
        e2 = f * (2 - f)
        Nn = a / np.sqrt(1 - e2 * np.sin(lat) ** 2)
        x = Nn * np.cos(lat) * np.cos(lon); y = Nn * np.cos(lat) * np.sin(lon); z = Nn * (1 - e2) * np.sin(lat)
        if CRS == 23032: x, y, z = x + 87.0, y + 98.0, z + 121.0         # WGS84 -> ED50
        a2, f2 = (6378388.0, 1 / 297.0) if CRS == 23032 else (a, f)
        e22 = f2 * (2 - f2)
        p = np.hypot(x, y); lo = np.arctan2(y, x); la = np.arctan2(z, p * (1 - e22))
        for _ in range(5):
            N2 = a2 / np.sqrt(1 - e22 * np.sin(la) ** 2)
            la = np.arctan2(z + e22 * N2 * np.sin(la), p)
        k0, lon0 = 0.9996, np.radians(9.0)
        ep2 = e22 / (1 - e22)
        N2 = a2 / np.sqrt(1 - e22 * np.sin(la) ** 2)
        T = np.tan(la) ** 2; C = ep2 * np.cos(la) ** 2; A = np.cos(la) * (lo - lon0)
        e4, e6 = e22 ** 2, e22 ** 3
        M = a2 * ((1 - e22 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * la - (3 * e22 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * np.sin(2 * la)
                  + (15 * e4 / 256 + 45 * e6 / 1024) * np.sin(4 * la) - (35 * e6 / 3072) * np.sin(6 * la))
        E = 500000 + k0 * N2 * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A ** 5 / 120)
        Nn_ = k0 * (M + N2 * np.tan(la) * (A * A / 2 + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24
                                          + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A ** 6 / 720))
        return E, Nn_


def to_grid(E, Nn):
    return (np.asarray(E) - X0) / CELL, (Y0 - np.asarray(Nn)) / CELL  # col, row (float, node units)


# ---------------------------------------------------------------- OSM loading
def load_osm(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)['elements']


def geom_xy(geom):
    pts = [p for p in geom if p]
    if len(pts) < 2:
        return None
    E, Nn = project([p['lon'] for p in pts], [p['lat'] for p in pts])
    c, r = to_grid(E, Nn)
    return np.stack([c, r], 1)


def join_rings(segs):
    """Join relation member ways into closed rings."""
    segs = [s for s in segs if s is not None and len(s) >= 2]
    rings = []
    while segs:
        cur = segs.pop(0)
        changed = True
        while changed and not np.allclose(cur[0], cur[-1], atol=1e-3):
            changed = False
            for i, s in enumerate(segs):
                if np.allclose(cur[-1], s[0], atol=1e-3):
                    cur = np.vstack([cur, s[1:]]); segs.pop(i); changed = True; break
                if np.allclose(cur[-1], s[-1], atol=1e-3):
                    cur = np.vstack([cur, s[::-1][1:]]); segs.pop(i); changed = True; break
        if len(cur) >= 3:
            rings.append(cur)
    return rings


def polygons(el):
    """-> list of (outer_rings, inner_rings) in grid coords."""
    if el['type'] == 'way':
        g = geom_xy(el.get('geometry', []))
        return [([g], [])] if g is not None and len(g) >= 3 else []
    if el['type'] == 'relation':
        outs = [geom_xy(m.get('geometry', [])) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') in ('outer', '')]
        ins = [geom_xy(m.get('geometry', [])) for m in el.get('members', []) if m.get('type') == 'way' and m.get('role') == 'inner']
        o, i = join_rings(outs), join_rings(ins)
        return [(o, i)] if o else []
    return []


def lines(el):
    if el['type'] == 'way':
        g = geom_xy(el.get('geometry', []))
        return [g] if g is not None else []
    if el['type'] == 'relation':
        return [g for g in (geom_xy(m.get('geometry', [])) for m in el.get('members', []) if m.get('type') == 'way') if g is not None]
    return []


# ---------------------------------------------------------------- classes
CL = dict(none=0, forest=1, scrub=2, meadow=3, crop=4, rock=5, glacier=6, water=7, wetland=8, urban=9,
          road=10, minor=11, track=12, rail=13, building=14, sport=15)


def area_class(t):
    n, lu, le, am = t.get('natural'), t.get('landuse'), t.get('leisure'), t.get('amenity')
    if n == 'glacier': return 'glacier'
    if n == 'water' or lu in ('reservoir', 'basin'): return 'water'
    if n == 'wetland': return 'wetland'
    if n in ('bare_rock', 'scree', 'shingle', 'sand') or lu == 'quarry': return 'rock'
    if n == 'wood' or lu == 'forest': return 'forest'
    if n in ('scrub', 'heath'): return 'scrub'
    if n == 'grassland' or lu in ('meadow', 'grass', 'farmland', 'allotments'): return 'meadow'
    if lu in ('vineyard', 'orchard'): return 'crop'
    if lu in ('residential', 'industrial', 'commercial', 'retail', 'farmyard', 'construction', 'railway', 'cemetery'): return 'urban'
    if le in ('park', 'pitch', 'golf_course', 'garden', 'track'): return 'sport'
    if am == 'parking': return 'minor'
    return None


ORDER = ['meadow', 'crop', 'scrub', 'forest', 'rock', 'glacier', 'urban', 'sport', 'minor', 'wetland', 'water']
MAJOR = ('motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'motorway_link', 'trunk_link', 'primary_link',
         'secondary_link', 'tertiary_link', 'unclassified', 'residential')
ROAD_W = {'motorway': 12, 'trunk': 10, 'primary': 8, 'secondary': 7, 'tertiary': 6, 'motorway_link': 6, 'trunk_link': 6,
          'primary_link': 6, 'secondary_link': 5, 'tertiary_link': 5, 'unclassified': 5, 'residential': 5,
          'living_street': 4, 'pedestrian': 4, 'service': 3.5, 'track': 3, 'path': 1.5, 'footway': 1.5, 'cycleway': 2,
          'bridleway': 1.5, 'steps': 1.5}
WATER_W = {'river': 10, 'canal': 4, 'stream': 2.5, 'ditch': 1.5, 'drain': 1.5}
LEAF = {'needleleaved': 1, 'broadleaved': 2, 'mixed': 3}


def draw_poly(dr, ring, off, val):
    pts = [(float(x - off[1]), float(y - off[0])) for x, y in ring]
    if len(pts) >= 3:
        dr.polygon(pts, fill=val)


def draw_line(dr, pts, off, val, width_nodes):
    p = [(float(x - off[1]), float(y - off[0])) for x, y in pts]
    dr.line(p, fill=val, width=max(1, int(round(width_nodes))), joint='curve')


def mode4(a, b, c, d):
    return np.where((a == b) | (a == c) | (a == d), a, np.where((b == c) | (b == d), b, np.where(c == d, c, a)))


def reduce2(P, shift_back):
    """2x2 mode reduction; shift_back picks blocks [2r-1, 2r] instead of [2r, 2r+1] to keep levels centred."""
    if shift_back:
        P = np.pad(P, ((1, 0), (1, 0)), mode='edge')
    P = np.pad(P, ((0, P.shape[0] & 1), (0, P.shape[1] & 1)), mode='edge')
    return mode4(P[0::2, 0::2], P[0::2, 1::2], P[1::2, 0::2], P[1::2, 1::2])


def pack(payload):
    W_PNG = 1024
    Hh = (len(payload) + W_PNG - 1) // W_PNG
    raw = payload + b'\0' * (Hh * W_PNG - len(payload))
    rows = b''.join(b'\0' + raw[r * W_PNG:(r + 1) * W_PNG] for r in range(Hh))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', W_PNG, Hh, 8, 0, 0, 0, 0))
            + ch(b'IDAT', zlib.compress(rows, 9)) + ch(b'IEND', b''))


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('g9'); ap.add_argument('dsm'); ap.add_argument('osmdir'); ap.add_argument('manifest'); ap.add_argument('outdir')
    ap.add_argument('--win', nargs=4, type=int, default=[0, GH, 0, GW])
    ap.add_argument('--dsm-off', nargs=2, type=int, default=[0, 0])
    ap.add_argument('--max-cls-level', type=int, default=9)
    ap.add_argument('--tree-p', type=float, default=0.15, help='trees per forest cell without DSM (cells >= 4 m)')
    ap.add_argument('--dsm-trees-only', action='store_true', help='the DSM is a canopy model: do not use it for buildings')
    ap.add_argument('--canopy-p', type=float, default=0.10, help='extra trees per canopy cell (cells >= 4 m)')
    A = ap.parse_args()
    r0, r1, c0, c1 = A.win
    h, w = r1 - r0, c1 - c0
    off = (r0, c0)
    outdir = A.outdir
    man = json.load(open(A.manifest))
    dtm_m = np.load(A.g9, mmap_mode='r')
    dsm_m = np.load(A.dsm, mmap_mode='r') if A.dsm != 'none' else np.zeros((1, 1), np.uint16)
    dR, dC = A.dsm_off

    def dtm_rows(a, b):
        return np.asarray(dtm_m[r0 + a:r0 + b, c0:c1])

    def dsm_rows(a, b):
        out = np.zeros((b - a, w), np.uint16)
        ra, rb = r0 + a - dR, r0 + b - dR
        ca, cb = c0 - dC, c1 - dC
        sa, sb = max(0, ra), min(dsm_m.shape[0], rb)
        ta, tb = max(0, ca), min(dsm_m.shape[1], cb)
        if sb > sa and tb > ta:
            out[sa - ra:sb - ra, ta - ca:tb - ca] = dsm_m[sa:sb, ta:tb]
        return out

    log('window', A.win, 'projection', PROJ)

    # ---- OSM
    osm = {}
    for n in ('copertura', 'acque', 'strade', 'edifici'):
        p = os.path.join(A.osmdir, f'{n}.json.gz')
        if os.path.exists(p):
            osm[n] = load_osm(p)
    log('osm', {k: len(v) for k, v in osm.items()})

    # ---- class raster + leaf type raster
    img = Image.new('L', (w, h), 0); dr = ImageDraw.Draw(img)
    leaf_img = Image.new('L', (w, h), 0); dl = ImageDraw.Draw(leaf_img)
    buckets = {k: [] for k in ORDER}
    for el in osm.get('copertura', []):
        c = area_class(el.get('tags', {}))
        if c:
            buckets[c].append(el)
    for c in ORDER:
        for el in buckets[c]:
            lt = LEAF.get(el.get('tags', {}).get('leaf_type'), 0)
            for outs, ins in polygons(el):
                for r in outs:
                    draw_poly(dr, r, off, CL[c])
                    if c == 'forest': draw_poly(dl, r, off, lt)
                for r in ins:
                    draw_poly(dr, r, off, 0)
                    if c == 'forest': draw_poly(dl, r, off, 0)
    del buckets
    log('landcover drawn')
    water_lines = []
    for el in osm.get('acque', []):
        t = el.get('tags', {})
        ww = WATER_W.get(t.get('waterway'))
        if not ww or t.get('tunnel') in ('yes', 'culvert') or str(t.get('layer', '0')).startswith('-'):
            continue
        try:
            ww = float(str(t.get('width', ww)).replace(',', '.').split()[0])
        except (ValueError, IndexError):
            pass
        for ln in lines(el):
            water_lines.append((t.get('waterway'), min(ww, 40.0), ln))
            if ww >= 5:
                draw_line(dr, ln, off, CL['water'], ww / CELL)
    roads, cables = [], []
    for el in osm.get('strade', []):
        t = el.get('tags', {})
        if t.get('tunnel') in ('yes', 'building_passage') or str(t.get('layer', '0')).startswith('-') or t.get('covered') == 'yes':
            continue
        if 'aerialway' in t and t['aerialway'] not in ('pylon', 'station', 'goods'):
            for ln in lines(el): cables.append((t['aerialway'], ln))
            continue
        hw = t.get('highway')
        if CELL >= 4 and hw in ('path', 'footway', 'cycleway', 'bridleway', 'steps'):
            continue                                         # too thin for 5 m cells
        if hw in ROAD_W:
            v = CL['road'] if hw in MAJOR else CL['minor'] if hw in ('service', 'living_street', 'pedestrian') else CL['track']
            for ln in lines(el): roads.append((ROAD_W[hw], v, ln))
        elif t.get('railway') in ('rail', 'narrow_gauge', 'light_rail', 'funicular'):
            for ln in lines(el): roads.append((4, CL['rail'], ln))
    roads.sort(key=lambda r: (r[1] == CL['road'], r[0]))          # big roads drawn last
    for wd, v, ln in roads:
        draw_line(dr, ln, off, v, wd / CELL)
    log('roads drawn', len(roads), 'cables', len(cables))
    bpolys = []
    for el in osm.get('edifici', []):
        for outs, ins in polygons(el):
            if outs:
                bpolys.append((el.get('tags', {}), outs[0]))
                draw_poly(dr, outs[0], off, CL['building'])
    del osm
    cls = np.array(img, dtype=np.uint8); del img, dr
    leaf = np.array(leaf_img, dtype=np.uint8); del leaf_img, dl
    log('buildings drawn', len(bpolys))

    # ---- nDSM -> canopy, forest colouring, tree tops (row stripes, bounded memory)
    NAT = np.array([CL[k] for k in ('none', 'forest', 'scrub', 'meadow', 'crop', 'sport', 'wetland', 'urban')], np.uint8)
    TX, TY, TH, TE, TL = [], [], [], [], []
    S, MG = 1024, 8
    st = ndimage.generate_binary_structure(2, 1)
    ncan = nsyn = 0
    for a in range(0, h, S):
        b = min(h, a + S); aa, bb = max(0, a - MG), min(h, b + MG); ia, ib = a - aa, b - aa
        dt = dtm_rows(aa, bb); ds = dsm_rows(aa, bb); cc = cls[aa:bb]
        valid = (dt > 0) & (ds > 0)
        ndsm = np.clip(ds.astype(np.int32) - dt.astype(np.int32), 0, 600).astype(np.int16)
        ndsm[~valid] = 0
        gy, gx = np.gradient(dt.astype(np.float32), CELL * 10.0)        # dm / (cell m * 10) -> tan(slope)
        slope = np.hypot(gx, gy); del gx, gy
        bdil = ndimage.binary_dilation(cc == CL['building'], st, iterations=2)
        canopy = valid & np.isin(cc, NAT) & ~bdil & (ndsm >= 25) & (slope < 1.4) & (dt < 25000)
        del bdil, slope
        canopy = ndimage.binary_opening(canopy, st, iterations=1)
        smooth = ndimage.binary_opening(ndimage.binary_closing(canopy, st, iterations=2), st, iterations=1)
        near = ndimage.binary_dilation(canopy, st, iterations=4)
        inner = cls[a:b]
        sm, nr, cv = smooth[ia:ib], near[ia:ib], valid[ia:ib]
        inner[sm & np.isin(inner, [CL['none'], CL['scrub'], CL['meadow'], CL['forest']])] = CL['forest']
        inner[(inner == CL['forest']) & ~nr & cv] = CL['meadow']
        ncan += int(canopy[ia:ib].sum())
        # tree tops: local maxima of canopy height in a 5x5 window; fixed jitter breaks ties
        yy = np.arange(aa, bb, dtype=np.int64)[:, None] + r0; xx = np.arange(w, dtype=np.int64)[None, :] + c0
        jit = ((yy * 73856093 ^ xx * 19349663) & 7).astype(np.int32)
        score = np.where(canopy, ndsm.astype(np.int32) * 8 + jit, -1)
        mx = ndimage.maximum_filter(score, size=5 if CELL <= 2 else 3, mode='constant', cval=-1)
        tops = (score == mx) & canopy & (ndsm >= 30)
        if CELL >= 4:                                                   # coarse grid: one crown per cell is too sparse
            hx = ((yy * 2654435761 ^ xx * 40503 ^ (yy * xx) * 97) & 0xffffffff).astype(np.int64)
            tops |= canopy & (ndsm >= 40) & (((hx >> 4) & 1023) < int(A.canopy_p * 1024))
        tops[:ia] = False; tops[ib:] = False
        ty, tx = np.nonzero(tops)
        TX.append(tx.astype(np.int32)); TY.append((ty + aa).astype(np.int32))
        TH.append(ndsm[ty, tx]); TE.append(dt[ty, tx]); TL.append(leaf[ty + aa, tx])
        # no DSM here: plant OSM forests with one tree per 8x8 m block (jittered), height decreasing with altitude
        if CELL >= 4:                                                   # coarse grid: each forest cell may hold one tree
            hb = ((yy * 2654435761 ^ xx * 40503 ^ (yy * xx) * 97) & 0xffffffff).astype(np.int64)
            pick = ((hb >> 4) & 1023) < int(A.tree_p * 1024)
        else:
            hb = (((yy // 4) * 2654435761 ^ (xx // 4) * 40503) & 0xffffffff).astype(np.int64)
            pick = ((yy % 4) == (hb & 3)) & ((xx % 4) == ((hb >> 2) & 3)) & (((hb >> 4) & 255) < 190)
        syn = pick & (ds == 0) & (dt > 0) & (dt < 24000) & (cc == CL['forest'])
        syn[:ia] = False; syn[ib:] = False
        sy, sx = np.nonzero(syn)
        if len(sy):
            el = dt[sy, sx].astype(np.float32) / 10.0
            hs = (220 - np.clip(el - 1300, 0, None) * 0.12 + ((hb[sy, sx] >> 12) & 127) - 63).clip(50, 320).astype(np.int16)
            TX.append(sx.astype(np.int32)); TY.append((sy + aa).astype(np.int32))
            TH.append(hs); TE.append(dt[sy, sx]); TL.append(leaf[sy + aa, sx])
            nsyn += len(sy)
    del leaf
    tx, ty, th, te, tl = (np.concatenate(v) for v in (TX, TY, TH, TE, TL))
    del TX, TY, TH, TE, TL
    log('canopy cells', ncan, 'trees', len(tx), 'of which without DSM', nsyn)

    # ---- buildings with heights from the DSM
    buildings = []
    for tags, ring in bpolys:
        xs, ys = ring[:, 0] - c0, ring[:, 1] - r0
        bx0, by0 = int(np.floor(xs.min())) - 1, int(np.floor(ys.min())) - 1
        bx1, by1 = int(np.ceil(xs.max())) + 2, int(np.ceil(ys.max())) + 2
        if bx1 <= 0 or by1 <= 0 or bx0 >= w or by0 >= h:
            continue
        cxm, cym = xs.mean(), ys.mean()
        if not (0 <= cxm < w and 0 <= cym < h):
            continue
        bx0c, by0c, bx1c, by1c = max(0, bx0), max(0, by0), min(w, bx1), min(h, by1)
        mimg = Image.new('1', (bx1 - bx0, by1 - by0), 0)
        ImageDraw.Draw(mimg).polygon([(float(x - bx0), float(y - by0)) for x, y in zip(xs, ys)], fill=1)
        m = np.asarray(mimg, dtype=bool)[by0c - by0:by1c - by0, bx0c - bx0:bx1c - bx0]
        if not m.any():
            m = np.zeros((by1c - by0c, bx1c - bx0c), bool)
            m[min(m.shape[0] - 1, max(0, int(round(cym)) - by0c)), min(m.shape[1] - 1, max(0, int(round(cxm)) - bx0c))] = True
        d_t = np.asarray(dtm_m[r0 + by0c:r0 + by1c, c0 + bx0c:c0 + bx1c])
        d_s = np.zeros_like(d_t)
        ra, ca = r0 + by0c - dR, c0 + bx0c - dC
        sa, sb, ta, tb = max(0, ra), min(dsm_m.shape[0], ra + d_t.shape[0]), max(0, ca), min(dsm_m.shape[1], ca + d_t.shape[1])
        if sb > sa and tb > ta and not A.dsm_trees_only:
            d_s[sa - ra:sb - ra, ta - ca:tb - ca] = dsm_m[sa:sb, ta:tb]
        ring_dil = ndimage.binary_dilation(m, iterations=1)
        tv = d_t[ring_dil & (d_t > 0)]
        if tv.size == 0:
            continue
        base = int(tv.min())
        core = ndimage.binary_erosion(m) if m.sum() >= 9 else m
        sv = d_s[core & (d_s > 0)]
        lv = tags.get('building:levels')
        try:
            lvh = float(str(tags['height']).replace(',', '.').split()[0]) * 10 if tags.get('height') else (float(lv) * 30 + 10 if lv else None)
        except (ValueError, IndexError):
            lvh = None
        if sv.size:
            roof = int(np.percentile(sv, 95)); wall = int(np.percentile(sv, 35))
        else:
            roof = wall = 0
        if roof - base < 25 or roof - base > 900:
            bt = tags.get('building')
            fa = float(m.sum()) * CELL * CELL                           # footprint m2 (approximate)
            try:
                fa = max(fa, 0.5 * abs(np.dot(xs, np.roll(ys, 1)) - np.dot(ys, np.roll(xs, 1))) * CELL * CELL)
            except Exception:
                pass
            if lvh and 20 < lvh < 1500: hh = int(lvh)
            elif bt in ('garage', 'garages', 'shed', 'hut', 'carport', 'kiosk', 'roof'): hh = 30
            elif bt in ('apartments', 'hotel', 'office', 'hospital', 'dormitory'): hh = 130 if fa > 150 else 90
            elif bt in ('church', 'cathedral', 'chapel'): hh = 140 if fa > 150 else 70
            elif bt in ('industrial', 'warehouse', 'retail', 'commercial', 'supermarket', 'farm_auxiliary', 'barn', 'greenhouse'): hh = 80
            elif bt in ('house', 'detached', 'semidetached_house', 'terrace', 'farm'): hh = 65
            else: hh = 35 if fa < 40 else 65 if fa < 300 else 90 if fa < 1500 else 85
            pitched = CELL >= 4 and fa < 600 and bt not in ('industrial', 'warehouse', 'retail', 'commercial', 'supermarket', 'greenhouse', 'roof')
            wall = base + hh
            roof = wall + (int(min(45, max(15, np.sqrt(fa) * 1.6))) if pitched else 0)
        wall = max(base + 22, min(wall, roof))
        buildings.append((ring, base, wall, roof))
    del bpolys
    log('buildings', len(buildings))

    # ---- class rasters for every terrain tile in the window (mode pyramid keeps coarse levels clean and centred)
    os.makedirs(os.path.join(outdir, 'c'), exist_ok=True)
    levels = {9: (cls, 0.0)}
    P, o = cls, 0.0
    for k in range(9, 0, -1):
        s_k = 1 << (9 - k)
        back = o > 0
        P = reduce2(P, back)
        o = o - s_k / 2 if back else o + s_k / 2
        levels[k - 1] = (P, o)
    WATER_CLS = cls; del cls                                         # kept for the water lines (see below)

    def cls_tile(k, tx_, ty_):
        P, o = levels[k]
        s = 1 << (9 - k)
        gx_ = (tx_ * N + np.arange(NN)) * s; gy_ = (ty_ * N + np.arange(NN)) * s
        u = np.rint((gx_ - c0 - o) / s).astype(np.int64)
        v = np.rint((gy_ - r0 - o) / s).astype(np.int64)
        okx = (gx_ >= c0) & (gx_ < c1); oky = (gy_ >= r0) & (gy_ < r1)
        out = np.zeros((NN, NN), np.uint8)
        if okx.any() and oky.any():
            out[np.ix_(oky, okx)] = P[np.ix_(np.clip(v[oky], 0, P.shape[0] - 1), np.clip(u[okx], 0, P.shape[1] - 1))]
        return out

    def in_win(k, tx_, ty_):
        s = 1 << (9 - k)
        return (tx_ * N + N) * s >= c0 and tx_ * N * s < c1 and (ty_ * N + N) * s >= r0 and ty_ * N * s < r1

    recs = [struct.pack('<BHH', k, x, y) + cls_tile(k, x, y).tobytes() for k, x, y in man['base']]
    open(os.path.join(outdir, 'c', 'base.png'), 'wb').write(pack(b'VDC1' + struct.pack('<H', len(recs)) + b''.join(recs)))
    csize = {}
    for k in range(5, A.max_cls_level + 1):
        os.makedirs(os.path.join(outdir, 'c', str(k)), exist_ok=True)
        for key, bits in man['bundles'][str(k)].items():
            ax, ay = map(int, key.split('_'))
            bv = int(bits, 16)
            recs = []
            for i in range(256):
                if not (bv >> i) & 1:
                    continue
                x, y = ax * GRP + (i % GRP), ay * GRP + (i // GRP)
                if in_win(k, x, y):
                    recs.append(struct.pack('<BHH', k, x, y) + cls_tile(k, x, y).tobytes())
            if recs:
                data = pack(b'VDC1' + struct.pack('<H', len(recs)) + b''.join(recs))
                open(os.path.join(outdir, 'c', str(k), f'{key}.png'), 'wb').write(data)
                csize[k] = csize.get(k, 0) + len(data)
    del levels
    log('class tiles MB', {k: round(v / 1e6, 1) for k, v in csize.items()})

    # ---- feature areas (4 km): trees per 256 m tile, buildings, lines
    AREA = N * GRP
    areas = {}

    def area(ak):
        return areas.setdefault(ak, {'trees': [], 'bld': [], 'lines': []})

    gcol, grow = tx.astype(np.int64) + c0, ty.astype(np.int64) + r0
    tkx, tky = gcol // N, grow // N
    keyarr = tky * 10000 + tkx
    srt = np.argsort(keyarr, kind='stable')
    uniq, starts = np.unique(keyarr[srt], return_index=True)
    ends = np.append(starts[1:], len(srt))
    rng = np.random.default_rng(7)
    p_con = np.clip((te.astype(np.float32) / 10.0 - 700.0) / 700.0, 0.15, 0.95)       # mixed / unknown: by elevation
    p_con = np.where(tl == 1, 0.97, np.where(tl == 2, 0.04, np.where(tl == 3, np.clip(p_con, 0.35, 0.65), p_con)))
    conifer = rng.random(len(tx)) < p_con
    for kk, s0, s1 in zip(uniq, starts, ends):
        sel = srt[s0:s1]
        tkx_, tky_ = int(kk % 10000), int(kk // 10000)
        u = (gcol[sel] - tkx_ * N).astype(np.uint8)
        v = (grow[sel] - tky_ * N).astype(np.uint8)
        hh = np.clip(np.rint(th[sel] / 2.5), 1, 255).astype(np.uint8)       # 0.25 m units
        fl = conifer[sel].astype(np.uint8)
        rec = struct.pack('<HHH', tkx_, tky_, len(sel)) + u.tobytes() + v.tobytes() + hh.tobytes() + fl.tobytes()
        area((tkx_ // GRP, tky_ // GRP))['trees'].append(rec)

    def local(ak, pts):
        xy = np.rint((pts - [ak[0] * AREA, ak[1] * AREA]) * (CELL / UNIT)).astype(np.int64) + OFF      # UNIT m units
        return np.clip(xy, 0, 65535).astype(np.uint16)

    nb = 0
    for ring, base, wall, roof in buildings:
        ak = (int(ring[:, 0].mean() // AREA), int(ring[:, 1].mean() // AREA))
        r = ring[:-1] if np.allclose(ring[0], ring[-1]) else ring
        if len(r) < 3 or len(r) > 255:
            continue
        area(ak)['bld'].append(struct.pack('<BHHH', len(r), base, wall, roof) + local(ak, r).tobytes()); nb += 1
    del buildings

    def dtm_at(pts):
        c = pts[:, 0]; r = pts[:, 1]
        ci = np.clip(np.floor(c).astype(np.int64), 0, GW - 2); ri = np.clip(np.floor(r).astype(np.int64), 0, GH - 2)
        a = np.clip(c - ci, 0, 1); b = np.clip(r - ri, 0, 1)
        z00, z01 = dtm_m[ri, ci].astype(float), dtm_m[ri, ci + 1].astype(float)
        z10, z11 = dtm_m[ri + 1, ci].astype(float), dtm_m[ri + 1, ci + 1].astype(float)
        z = (z00 * (1 - a) + z01 * a) * (1 - b) + (z10 * (1 - a) + z11 * a) * b
        z[(z00 == 0) | (z01 == 0) | (z10 == 0) | (z11 == 0)] = 0
        return z

    def densify(ln, step):
        out = [ln[0]]
        for p, q in zip(ln[:-1], ln[1:]):
            n = int(np.ceil(np.hypot(*(q - p)) / step))
            for i in range(1, n + 1):
                out.append(p + (q - p) * i / n)
        return np.array(out)

    def emit(typ, wd, d, z):
        akx = (d[:, 0] // AREA).astype(int); aky = (d[:, 1] // AREA).astype(int)
        start = 0
        for i in range(1, len(d) + 1):
            if i == len(d) or akx[i] != akx[start] or aky[i] != aky[start]:
                seg, zs = d[max(0, start - 1):i], z[max(0, start - 1):i]
                if len(seg) >= 2:
                    ak = (akx[start], aky[start])
                    area(ak)['lines'].append(struct.pack('<BBH', typ, int(min(255, wd * 4)), len(seg)) + local(ak, seg).tobytes()
                                             + np.clip(np.rint(zs), 0, 65535).astype(np.uint16).tobytes())
                start = i

    LT = {'river': 1, 'canal': 2, 'stream': 3, 'ditch': 4, 'drain': 4}
    nl = 0
    for typ, wd, ln in water_lines:
        if ln is None or len(ln) < 2:
            continue
        d = densify(ln, 4.0 / CELL)                                         # a point every 4 m
        ok = (d[:, 0] >= c0) & (d[:, 0] < c1 - 1) & (d[:, 1] >= r0) & (d[:, 1] < r1 - 1)
        if ok.sum() < 2:
            continue
        z = np.zeros(len(d)); z[ok] = dtm_at(d[ok]); ok &= z > 0
        if WATER_CLS is not None and CELL >= 4:                             # no line over lakes and wide rivers (blue already)
            ci = np.clip(np.rint(d[:, 0]).astype(np.int64) - c0, 0, WATER_CLS.shape[1] - 1)
            ri = np.clip(np.rint(d[:, 1]).astype(np.int64) - r0, 0, WATER_CLS.shape[0] - 1)
            ok &= WATER_CLS[ri, ci] != CL['water']
        # split at the gaps instead of joining across them with a straight segment
        idx = np.flatnonzero(ok)
        if len(idx) < 2:
            continue
        for run in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1):
            if len(run) >= 2:
                emit(LT.get(typ, 3), wd, d[run], z[run] + 3); nl += 1
    for typ, ln in cables:
        d = ln[(ln[:, 0] >= c0) & (ln[:, 0] < c1 - 1) & (ln[:, 1] >= r0) & (ln[:, 1] < r1 - 1)]
        if len(d) < 2:
            continue
        z = dtm_at(d)
        if (z <= 0).any():
            continue
        zz = z + 120; zz[0] = z[0] + 50; zz[-1] = z[-1] + 50
        emit(9, 0, d, zz); nl += 1
    log('lines', nl)

    os.makedirs(os.path.join(outdir, 'f'), exist_ok=True)
    index, fsize = {}, 0
    for ak, a in sorted(areas.items()):
        payload = (b'VDF1' + struct.pack('<III', len(a['trees']), len(a['bld']), len(a['lines']))
                   + b''.join(a['trees']) + b''.join(a['bld']) + b''.join(a['lines']))
        data = pack(payload)
        open(os.path.join(outdir, 'f', f'{ak[0]}_{ak[1]}.png'), 'wb').write(data)
        index[f'{ak[0]}_{ak[1]}'] = [len(a['bld']), sum(struct.unpack('<HHH', r[:6])[2] for r in a['trees']), len(a['lines'])]
        fsize += len(data)
    json.dump({'v': 1, 'off': OFF, 'u': UNIT, 'cell': CELL, 'areas': index, 'classes': CL}, open(os.path.join(outdir, 'features.json'), 'w'), separators=(',', ':'))
    log('feature areas', len(index), round(fsize / 1e6, 1), 'MB', 'buildings', nb)


if __name__ == '__main__':
    main()
