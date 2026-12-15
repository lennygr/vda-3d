"""Bridge decks for the viewer: the DTM has no bridges, so roads and railways would dip into the rivers.

usage: python3 bridges.py <strade.json.gz> <repo root> <out bridges.json>
Input : OSM lines (ramo osm, osm/strade.json.gz); ground heights read back from the published tiles (tools/dtm_read.py).
Output: {"v":1,"b":[[kind, width, z0, z1, [E,N, E,N, ...], [s,zg, s,zg, ...]], ...]}
  kind  0 road, 1 minor road / track, 2 path / footway, 3 railway
  width deck width (m); z0, z1 deck height at the two ends (m); the deck goes linearly with the length between them
  E,N   UTM (crs of manifest.json) vertices (m, 1 decimal); s,zg piers: distance along the deck (m) and ground height under it (m)
Consecutive OSM bridge ways that share an end are joined first, so a bridge split in several ways gets its
heights from the two real abutments. Deck heights never go below the ground + 0.3 m.
"""
import sys, json, gzip, math
from collections import defaultdict
import numpy as np
from pyproj import Transformer
from dtm_read import Pyramid

ROAD_W = {'motorway': 12, 'trunk': 10, 'primary': 8, 'secondary': 7, 'tertiary': 6, 'motorway_link': 6, 'trunk_link': 6,
          'primary_link': 6, 'secondary_link': 5, 'tertiary_link': 5, 'unclassified': 5, 'residential': 5,
          'living_street': 4, 'pedestrian': 4, 'service': 3.5, 'track': 3, 'path': 1.6, 'footway': 1.8, 'cycleway': 2.2,
          'bridleway': 1.6, 'steps': 1.6}
MINOR = ('living_street', 'pedestrian', 'service', 'track')
PATH = ('path', 'footway', 'cycleway', 'bridleway', 'steps')
RAIL = ('rail', 'narrow_gauge', 'light_rail', 'funicular', 'disused', 'abandoned', 'preserved')

src, root, out = sys.argv[1:4]
P = Pyramid(root)
tr = Transformer.from_crs(4326, int(str(P.M.get('crs', 'EPSG:23032')).split(':')[-1]), always_xy=True)


def kind_width(t):
    hw, rw = t.get('highway'), t.get('railway')
    if rw in RAIL:
        k, w = 3, 4.5 if rw not in ('narrow_gauge', 'funicular') else 3.5
    elif hw in ROAD_W:
        k, w = (2 if hw in PATH else 1 if hw in MINOR else 0), ROAD_W[hw]
    else:
        return None
    try:
        w = float(str(t.get('width', w)).replace(',', '.').split()[0])
    except (ValueError, IndexError):
        pass
    return k, max(1.2, min(w, 30.0))


ways = []
with gzip.open(src, 'rt', encoding='utf-8') as f:
    els = json.load(f)['elements']
for el in els:
    t = el.get('tags', {})
    if t.get('bridge') in (None, 'no', 'razed', 'low_water_crossing', 'aqueduct', 'proposed') or t.get('tunnel') not in (None, 'no'):
        continue
    if t.get('highway') in ('via_ferrata', 'construction', 'proposed'):
        continue
    kw = kind_width(t)
    g = [p for p in el.get('geometry', []) if p]
    if kw is None or len(g) < 2:
        continue
    E, Nn = tr.transform([p['lon'] for p in g], [p['lat'] for p in g])
    ways.append({'k': kw[0], 'w': kw[1], 'layer': t.get('layer', '1'), 'pts': np.stack([E, Nn], 1)})
del els
print('bridge ways', len(ways), flush=True)

# ---- join ways that continue each other (same kind and layer, shared end, no third way at the joint)
key = lambda p: (round(p[0], 1), round(p[1], 1))
ends = defaultdict(list)
for i, w in enumerate(ways):
    ends[key(w['pts'][0])].append(i); ends[key(w['pts'][-1])].append(i)
used = [False] * len(ways)
chains = []
for i in range(len(ways)):
    if used[i]:
        continue
    used[i] = True
    pts, k, wd, ly = ways[i]['pts'], ways[i]['k'], ways[i]['w'], ways[i]['layer']
    for front in (False, True):
        while True:
            e = key(pts[0] if front else pts[-1])
            nxt = [j for j in ends[e] if not used[j] and ways[j]['k'] == k and ways[j]['layer'] == ly]
            if len(ends[e]) != 2 or len(nxt) != 1:
                break
            j = nxt[0]; used[j] = True; q = ways[j]['pts']
            if key(q[0]) != e:
                q = q[::-1]
            pts = np.vstack([q[::-1][:-1], pts]) if front else np.vstack([pts, q[1:]])
            wd = max(wd, ways[j]['w'])
    chains.append((k, wd, pts))
print('bridges', len(chains), flush=True)

# ---- heights
rows, nskip = [], 0
for n, (k, wd, pts) in enumerate(chains):
    seg = np.hypot(*np.diff(pts, axis=0).T)
    L = float(seg.sum())
    if L < 2 or L > 3000:
        nskip += 1; continue
    s = np.concatenate([[0], np.cumsum(seg)])

    def end_z(p, q):                          # ground at the abutment: the end, or 3 m beyond it, whichever is higher
        d = (p - q) / max(1e-6, np.hypot(*(p - q)))
        zs = [P.height(*p), P.height(*(p + d * 3))]
        zs = [z for z in zs if z is not None]
        return max(zs) if zs else None
    z0, z1 = end_z(pts[0], pts[1]), end_z(pts[-1], pts[-2])
    if z0 is None or z1 is None:
        nskip += 1; continue
    # ground along the deck every ~8 m: the deck stays above it; piers where the deck is high
    m = max(2, int(math.ceil(L / 8)))
    ss = np.linspace(0, L, m + 1)
    xs, ys = np.interp(ss, s, pts[:, 0]), np.interp(ss, s, pts[:, 1])
    zg = np.array([P.height(x, y) or -1e9 for x, y in zip(xs, ys)])
    zl = z0 + (z1 - z0) * ss / L
    lift = float(max(0.0, (zg + 0.3 - zl).max()))
    if lift > 0:                              # ground above the straight deck (e.g. a bridge over a cutting): raise it evenly
        z0 += lift; z1 += lift; zl += lift
    piers = []
    if L > 30:
        npier = int(L // 35)
        for i in range(1, npier + 1):
            sp = L * i / (npier + 1)
            zp = z0 + (z1 - z0) * sp / L
            g = P.height(float(np.interp(sp, s, pts[:, 0])), float(np.interp(sp, s, pts[:, 1])))
            if g is not None and zp - g > 4:
                piers += [round(sp, 1), round(g, 1)]
    rows.append([k, round(wd, 1), round(z0, 2), round(z1, 2), [round(float(v), 1) for v in pts.ravel()], piers])
    if n % 500 == 0:
        print(n, len(P.done), 'files decoded', flush=True)
json.dump({'v': 1, 'b': rows}, open(out, 'w'), separators=(',', ':'))
print('written', len(rows), 'skipped', nskip)
