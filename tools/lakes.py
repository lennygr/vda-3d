"""Lakes as flat water surfaces for the viewer.

usage: python3 lakes.py <copertura.json.gz> <repo root> <out lakes.json>
Input : OSM areas (ramo osm, osm/copertura.json.gz): natural=water (lake, reservoir, pond, basin or untagged), landuse=reservoir/basin.
        Rivers (water=river, stream, canal) are left out: they are not flat and are drawn as lines.
        Ground heights are read back from the published tiles (tools/dtm_read.py).
Output: {"v":1,"l":[[z, [E,N, E,N, ...outer], [hole], ...], ...]}  UTM (crs of manifest.json) metres (1 decimal), z water level (m)
The level is the 25th percentile of the terrain sampled inside the lake (the laser DTM is flat or slightly
sloped on the water), so the surface meets the shore without flooding the banks.
"""
import sys, json, gzip
import numpy as np
from pyproj import Transformer
from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import unary_union, transform
import shapely
from dtm_read import Pyramid

src, root, out = sys.argv[1:4]
P = Pyramid(root)
tr = Transformer.from_crs(4326, int(str(P.M.get('crs', 'EPSG:23032')).split(':')[-1]), always_xy=True)
SKIP = ('river', 'stream', 'canal', 'waterfall', 'wastewater', 'stream_pool', 'rapids', 'ditch', 'drain')


def ring(geom):
    g = [p for p in geom if p]
    if len(g) < 4:
        return None
    E, Nn = tr.transform([p['lon'] for p in g], [p['lat'] for p in g])
    return list(zip(E, Nn))


def join(segs):
    segs = [s for s in segs if s]
    rings = []
    while segs:
        cur = segs.pop(0)
        changed = True
        while changed and np.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) > 0.05:
            changed = False
            for i, s in enumerate(segs):
                if np.hypot(cur[-1][0] - s[0][0], cur[-1][1] - s[0][1]) < 0.05:
                    cur = cur + s[1:]; segs.pop(i); changed = True; break
                if np.hypot(cur[-1][0] - s[-1][0], cur[-1][1] - s[-1][1]) < 0.05:
                    cur = cur + s[::-1][1:]; segs.pop(i); changed = True; break
        if len(cur) >= 4:
            rings.append(cur)
    return rings


with gzip.open(src, 'rt', encoding='utf-8') as f:
    els = json.load(f)['elements']
polys = []
for el in els:
    t = el.get('tags', {})
    if not (t.get('natural') == 'water' or t.get('landuse') in ('reservoir', 'basin')) or t.get('water') in SKIP:
        continue
    if el['type'] == 'way':
        r = ring(el.get('geometry', []))
        shapes = [Polygon(r)] if r else []
    else:
        mem = el.get('members', [])
        outs = join([ring(m.get('geometry', [])) for m in mem if m.get('role') in ('outer', '')])
        ins = join([ring(m.get('geometry', [])) for m in mem if m.get('role') == 'inner'])
        shapes = []
        for o in outs:
            po = Polygon(o)
            shapes.append(Polygon(o, [i for i in ins if po.contains(Polygon(i).representative_point())]))
    for s in shapes:
        s = s.buffer(0)
        if s.is_valid and s.area >= 150:
            polys.append(s)
del els
merged = unary_union(polys)
parts = list(merged.geoms) if isinstance(merged, MultiPolygon) else [merged]
print('lake polygons', len(polys), '->', len(parts), flush=True)

rows, nskip = [], 0
for n, p in enumerate(parts):
    x0, y0, x1, y1 = p.bounds
    step = max(2.0, np.sqrt(p.area / 300))                  # about 300 samples per lake
    xs, ys = np.meshgrid(np.arange(x0 + step / 2, x1, step), np.arange(y0 + step / 2, y1, step))
    inner = p.buffer(-min(4.0, step))                       # keep away from the shore
    xs, ys = xs.ravel(), ys.ravel()
    ok = shapely.contains_xy(inner, xs, ys) if not inner.is_empty else np.zeros(len(xs), bool)
    pts = list(zip(xs[ok], ys[ok])) or [p.representative_point().coords[0]]
    zs = [z for z in (P.height(x, y) for x, y in pts) if z is not None]
    if not zs:
        nskip += 1; continue
    z = float(np.percentile(zs, 25)) + 0.15
    s = p.simplify(0.8, preserve_topology=True)
    if s.is_empty or s.geom_type != 'Polygon':
        nskip += 1; continue
    rg = lambda r: [round(v, 1) for xy in list(r.coords)[:-1] for v in xy]
    rows.append([round(z, 2), rg(s.exterior)] + [rg(i) for i in s.interiors if Polygon(i).area > 20])
    if n % 200 == 0:
        print(n, len(P.done), 'files decoded', flush=True)
json.dump({'v': 1, 'l': rows}, open(out, 'w'), separators=(',', ':'))
print('written', len(rows), 'skipped', nskip)
