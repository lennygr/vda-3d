"""Print header and value stats of the ASC inside each zip; convert selected ones to npz (uint16 dm).
usage: python3 asc_info.py zipdir outdir [id ...]"""
import sys, os, zipfile, io, numpy as np
zd, od, sel = sys.argv[1], sys.argv[2], set(sys.argv[3:])
os.makedirs(od, exist_ok=True)
for f in sorted(os.listdir(zd)):
    if not f.endswith('.zip'):
        continue
    z = zipfile.ZipFile(os.path.join(zd, f))
    names = [n for n in z.namelist() if n.lower().endswith('.asc')]
    if not names:
        print(f, 'no asc', z.namelist()[:4]); continue
    with z.open(names[0]) as fh:
        hdr, rawh = {}, []
        for _ in range(6):
            k, v = fh.readline().decode().split()
            hdr[k.lower()] = float(v.replace(',', '.')); rawh.append(f'{k}={v}')
        cs = hdr['cellsize']
        if 'xllcenter' in hdr:                      # convert cell-centre header to corner
            hdr['xllcorner'] = hdr['xllcenter'] - cs / 2; hdr['yllcorner'] = hdr['yllcenter'] - cs / 2
        tid = f.split('_')[-1][:-4]
        info = f"{f} {z.getinfo(names[0]).file_size} " + ' '.join(rawh)
        if tid in sel:
            txt = fh.read().decode().replace(',', '.')
            a = np.array(txt.split(), dtype=np.float32).reshape(int(hdr['nrows']), int(hdr['ncols']))
            nd = hdr.get('nodata_value', -9999)
            v = a != nd
            dm = np.where(v, np.rint(a * 10), 0).astype(np.uint16)
            np.savez_compressed(os.path.join(od, f'{tid}.npz'), h=dm, hdr=np.array([hdr['xllcorner'], hdr['yllcorner'], hdr['cellsize']]))
            info += f' valid={v.mean():.3f} min={a[v].min() if v.any() else 0:.1f} max={a[v].max() if v.any() else 0:.1f}'
        print(info, flush=True)
