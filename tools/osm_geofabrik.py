"""Convert `osmium export -f geojsonseq` output into the Overpass-like files used by features.py.
usage: python3 osm_geofabrik.py <export.geojsonseq> <outdir>
writes <outdir>/{copertura,acque,strade,edifici}.json.gz with elements {type, tags, geometry|members}
"""
import sys, json, gzip, os, re

NAT = re.compile(r'^(wood|scrub|glacier|water|bare_rock|scree|wetland|grassland|heath|shingle|sand)$')
LU = re.compile(r'^(forest|meadow|grass|residential|farmland|vineyard|orchard|industrial|commercial|retail|quarry|reservoir|basin|allotments|cemetery|farmyard|construction|railway)$')
LE = re.compile(r'^(park|pitch|golf_course|garden|track)$')


def ring(coords):
    return [{'lon': round(x, 7), 'lat': round(y, 7)} for x, y in coords]


src, outdir = sys.argv[1:3]
os.makedirs(outdir, exist_ok=True)
out = {k: [] for k in ('copertura', 'acque', 'strade', 'edifici')}
with open(src, 'rb') as f:
    for line in f:
        line = line.strip(b'\x1e \n\r')
        if not line:
            continue
        ft = json.loads(line)
        g, t = ft.get('geometry') or {}, ft.get('properties') or {}
        typ = g.get('type')
        if typ == 'LineString':
            el = {'type': 'way', 'tags': t, 'geometry': ring(g['coordinates'])}
            if 'waterway' in t:
                out['acque'].append(el)
            if 'highway' in t or 'railway' in t or 'aerialway' in t:
                out['strade'].append(el)
        elif typ in ('Polygon', 'MultiPolygon'):
            polys = [g['coordinates']] if typ == 'Polygon' else g['coordinates']
            members = []
            for p in polys:
                members.append({'type': 'way', 'role': 'outer', 'geometry': ring(p[0])})
                members += [{'type': 'way', 'role': 'inner', 'geometry': ring(r)} for r in p[1:]]
            if 'building' in t:
                for p in polys:                                    # one element per building part, simple rings
                    out['edifici'].append({'type': 'way', 'tags': t, 'geometry': ring(p[0])})
            if NAT.match(t.get('natural', '')) or LU.match(t.get('landuse', '')) or LE.match(t.get('leisure', '')) or t.get('amenity') == 'parking':
                if typ == 'Polygon' and len(polys[0]) == 1:
                    out['copertura'].append({'type': 'way', 'tags': t, 'geometry': ring(polys[0][0])})
                else:
                    out['copertura'].append({'type': 'relation', 'tags': t, 'members': members})
for k, v in out.items():
    with gzip.open(os.path.join(outdir, f'{k}.json.gz'), 'wt', encoding='utf-8', compresslevel=9) as f:
        json.dump({'elements': v}, f, separators=(',', ':'))
    print(k, len(v), flush=True)
