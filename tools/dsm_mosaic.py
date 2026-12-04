"""Mosaic the regional DSM 2 m tiles (zip with one .ASC each) onto the DTM 2 m grid.
Output: uint16 .npy in decimetres, 0 = no data; same shape/origin as the DTM UNICO grid.
usage: python3 dsm_mosaic.py <zipdir> <out.npy> <index.json>
"""
import sys, os, json, glob, subprocess, time
import numpy as np

X0, Y0, W, H = 329117, 5093888, 44174, 28557   # centre of the DTM's top-left cell, grid size
zipdir, outp, idxp = sys.argv[1:4]
g = np.lib.format.open_memmap(outp, mode='w+', dtype=np.uint16, shape=(H, W))
index = {}
t0 = time.time()
for n, zp in enumerate(sorted(glob.glob(os.path.join(zipdir, '*.zip')))):
    sid = os.path.basename(zp)[-10:-4]
    names = subprocess.run(['unzip', '-Z1', zp], capture_output=True, text=True).stdout.split()
    asc = [x for x in names if x.lower().endswith('.asc')]
    if not asc:
        print('no asc in', zp, flush=True); continue
    p = subprocess.Popen(['unzip', '-p', zp, asc[0]], stdout=subprocess.PIPE)
    f = p.stdout
    hdr = {}
    for _ in range(6):
        k, v = f.readline().decode().split()
        hdr[k.lower()] = float(v.replace(',', '.'))
    nc, nr = int(hdr['ncols']), int(hdr['nrows'])
    data = f.read().replace(b',', b'.')
    p.wait()
    a = np.fromstring(data, dtype=np.float64, sep=' ')
    if a.size != nc * nr:
        print('bad size', sid, a.size, nc * nr, flush=True); continue
    a = a.reshape(nr, nc)
    q = np.rint(a * 10.0)
    q[a == hdr['nodata_value']] = 0
    q = np.clip(q, 0, 65535).astype(np.uint16)
    cx = round((hdr['xllcorner'] + hdr['cellsize'] / 2 - X0) / 2)
    ty = hdr['yllcorner'] + nr * hdr['cellsize'] - hdr['cellsize'] / 2
    ry = round((Y0 - ty) / 2)
    index[sid] = [cx, ry, nc, nr]
    # clip to grid
    r0, c0 = max(0, ry), max(0, cx)
    r1, c1 = min(H, ry + nr), min(W, cx + nc)
    if r1 <= r0 or c1 <= c0:
        continue
    sub = q[r0 - ry:r1 - ry, c0 - cx:c1 - cx]
    cur = g[r0:r1, c0:c1]
    g[r0:r1, c0:c1] = np.where(sub > 0, sub, cur)
    if n % 25 == 0:
        print(n, sid, f'{time.time()-t0:.0f}s', flush=True)
g.flush()
json.dump(index, open(idxp, 'w'))
print('done', len(index), f'{time.time()-t0:.0f}s', flush=True)
