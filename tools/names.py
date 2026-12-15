"""Place names for the viewer labels and search box.

usage: python3 names.py <names.geojsonseq> <boundaries.geojsonseq> <out names.json> [EPSG] [province,...]
(Piemonte Nord: 32632 and Verbano-Cusio-Ossola,Novara,Biella,Vercelli; default: Valle d'Aosta, 23032)
Inputs come from `osmium export -f geojsonseq` (see .github/workflows/nomi.yml).
Output names.json: {"v":1,"c":[class names],"p":[[cls, E, N, ele|0, weight, name, alt], ...]}
  E, N  UTM ED50 (EPSG:23032), metres; ele  metres from the OSM tag (0 = unknown, the viewer samples the terrain)
  weight  importance inside the class (peaks: ele, lakes/glaciers: area in ha, places: population or 0)
  alt   other names joined by '|' (search only), may be ''
Only features inside the Valle d'Aosta boundary (plus 1 km) are kept.
"""
import sys, json, re
from pyproj import Transformer
from shapely.geometry import shape, Point
from shapely.ops import unary_union, transform

CLS = ['citta', 'comune', 'paese', 'frazione', 'cima', 'colle', 'rifugio', 'bivacco', 'lago', 'ghiacciaio']
EPSG = int(sys.argv[4]) if len(sys.argv) > 4 else 23032
PROV = set(sys.argv[5].split(',')) if len(sys.argv) > 5 else None
tr = Transformer.from_crs(4326, EPSG, always_xy=True)
proj = lambda g: transform(tr.transform, g)


def feats(path):
    with open(path, 'rb') as f:
        for line in f:
            line = line.strip(b'\x1e \n\r')
            if line:
                yield json.loads(line)


def num(v):
    m = re.match(r'\s*(-?\d+(?:[.,]\d+)?)', str(v or ''))
    return float(m.group(1).replace(',', '.')) if m else 0.0


src, bsrc, out = sys.argv[1:4]
region, comuni = None, set()
for ft in feats(bsrc):
    t = ft.get('properties') or {}
    if t.get('boundary') != 'administrative' or ft['geometry']['type'] not in ('Polygon', 'MultiPolygon'):
        continue
    if (PROV is None and t.get('admin_level') == '4' and 'Aost' in t.get('name', '')) or (PROV and t.get('admin_level') == '6' and t.get('name') in PROV):
        g = proj(shape(ft['geometry']))
        region = g if region is None else unary_union([region, g])
    elif t.get('admin_level') == '8':
        for n in re.split(r'\s*/\s*', t.get('name', '')):
            comuni.add(n.lower())
if region is None:
    sys.exit('area boundary not found')
zone = region.buffer(1000).simplify(50)
print('region area km2', round(region.area / 1e6), 'comuni', len(comuni), flush=True)

rows, seen = [], {}
for ft in feats(src):
    t = ft.get('properties') or {}
    name = (t.get('name') or '').strip()
    if not name:
        continue
    g = shape(ft['geometry'])
    gp = proj(g)
    p = gp.representative_point() if gp.geom_type in ('Polygon', 'MultiPolygon') else gp.centroid
    if not zone.contains(p):
        continue
    area_ha = gp.area / 1e4 if gp.geom_type in ('Polygon', 'MultiPolygon') else 0
    pl, nat, tour = t.get('place'), t.get('natural'), t.get('tourism')
    ele, w = num(t.get('ele')), 0.0
    if pl in ('city', 'town'):
        c, w = 0, num(t.get('population'))
    elif pl == 'village':
        c, w = (1 if any(n.lower() in comuni for n in re.split(r'\s*/\s*', name)) else 2), num(t.get('population'))
    elif pl == 'hamlet':
        c = 3
    elif nat == 'peak':
        c, w = 4, ele
    elif nat == 'saddle' or t.get('mountain_pass') == 'yes':
        c, w = 5, ele
    elif tour == 'alpine_hut':
        c = 6
    elif tour == 'wilderness_hut':
        c = 7
    elif nat == 'glacier':
        c, w = 9, area_ha
    elif nat == 'water' and t.get('water', 'lake') in ('lake', 'reservoir', 'pond', 'lagoon') or t.get('water') in ('lake', 'reservoir'):
        if area_ha < 0.3:
            continue
        c, w = 8, area_ha
    else:
        continue
    it = (t.get('name:it') or '').strip()
    if c in (4, 5, 8, 9) and it and it != name:            # natural features: the Italian name when there is one (Cervino, not Matterhorn)
        name = it
    alt = sorted({v.strip() for k, v in t.items() if (k.startswith('name') or k in ('alt_name', 'official_name', 'old_name', 'loc_name'))
                  and isinstance(v, str) and v.strip() and v.strip() != name})
    E, Nn = round(p.x), round(p.y)
    k = (c, name.lower())
    if k in seen:                          # same name, same class within 1.5 km: keep the more important one
        j = seen[k]
        if abs(rows[j][1] - E) < 1500 and abs(rows[j][2] - Nn) < 1500:
            if w > rows[j][4]:
                rows[j] = [c, E, Nn, round(ele), round(w, 1), name, '|'.join(alt)[:200]]
            continue
    seen[k] = len(rows)
    rows.append([c, E, Nn, round(ele), round(w, 1), name, '|'.join(alt)[:200]])

rows.sort(key=lambda r: (r[0], -r[4], r[5]))
json.dump({'v': 1, 'c': CLS, 'p': rows}, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
from collections import Counter
print('names', len(rows), dict(Counter(CLS[r[0]] for r in rows)))
