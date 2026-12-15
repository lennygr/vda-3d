"""Union of the provinces that make up the area, from `osmium export` of the administrative boundaries.
usage: python3 pn_area.py adm.geojsonseq out.geojson [names...]
default names: Verbano-Cusio-Ossola, Novara, Biella, Vercelli (admin_level 6)
"""
import sys, json
src, out = sys.argv[1:3]
want = set(sys.argv[3:]) or {'Verbano-Cusio-Ossola', 'Novara', 'Biella', 'Vercelli'}
feats = {}
for line in open(src, 'rb'):
    line = line.strip(b'\x1e \n\r')
    if not line:
        continue
    f = json.loads(line); p = f.get('properties') or {}
    if p.get('admin_level') != '6' or f['geometry']['type'] not in ('Polygon', 'MultiPolygon'):
        continue
    for n in (p.get('name'), p.get('name:it'), p.get('official_name')):
        if n in want and n not in feats:
            feats[n] = {'type': 'Feature', 'properties': {'name': n, 'ref': p.get('ref'), 'istat': p.get('ref:ISTAT')}, 'geometry': f['geometry']}
missing = want - set(feats)
print('found', sorted(feats), 'missing', sorted(missing))
if missing:
    sys.exit('missing provinces: %s' % sorted(missing))
json.dump({'type': 'FeatureCollection', 'features': list(feats.values())}, open(out, 'w'))
