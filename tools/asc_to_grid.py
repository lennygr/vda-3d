"""Stream the regional ASC grid (decimal comma) out of the zip into a uint16 memmap.
Values are stored in decimetres; NODATA -> 0.
usage: python3 asc_to_grid.py <zipfile> <out.u16>
"""
import sys, time, subprocess, json
import numpy as np

zipf, outp = sys.argv[1], sys.argv[2]
p = subprocess.Popen(['unzip', '-p', zipf, 'DTM0508_002_UNICO.ASC'], stdout=subprocess.PIPE,
                     stderr=open(outp + '.unzip.log', 'wb'), bufsize=1 << 24)
f = p.stdout
hdr = {}
for _ in range(6):
    k, v = f.readline().decode().split()
    hdr[k.lower()] = float(v.replace(',', '.'))
ncols, nrows = int(hdr['ncols']), int(hdr['nrows'])
nodata = hdr['nodata_value']
print(hdr, flush=True)
g = np.lib.format.open_memmap(outp, mode='w+', dtype=np.uint16, shape=(nrows, ncols))
t0 = time.time()
r = 0
while r < nrows:
    line = f.readline()
    if not line:
        break
    a = np.fromstring(line.replace(b',', b'.'), dtype=np.float64, sep=' ')
    if a.size != ncols:
        print('row', r, 'size', a.size, flush=True)
        break
    q = np.rint(a * 10.0)
    q[a == nodata] = 0
    np.clip(q, 0, 65535, out=q)
    g[r] = q.astype(np.uint16)
    r += 1
    if r % 2000 == 0:
        print(f'row {r}/{nrows} {time.time()-t0:.0f}s', flush=True)
g.flush()
json.dump({'hdr': hdr, 'rows_read': r}, open(outp + '.json', 'w'))
print('done rows', r, 'of', nrows, f'{time.time()-t0:.0f}s', flush=True)
p.wait()
print('unzip exit', p.returncode, flush=True)
