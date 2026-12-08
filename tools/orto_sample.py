"""Compression test: tiles of 256x256 texels aligned to the terrain tiles, at several texel sizes.
usage: python3 orto_sample.py warped_0.25m.tif outdir"""
import sys, os, io
import numpy as np
from osgeo import gdal
from PIL import Image

X0, Y0 = 329117, 5093888
ds = gdal.Open(sys.argv[1]); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
gt = ds.GetGeoTransform()
a = ds.ReadAsArray().astype(np.float32)          # 4,H,W
tag = os.path.basename(sys.argv[1]).split('.')[0]
for tex in (0.25, 0.5, 1.0, 2.0):
    f = int(round(tex / 0.25))
    al = a[3] / 255
    H, W = (a.shape[1] // f) * f, (a.shape[2] // f) * f
    pm = a[:3, :H, :W] * al[None, :H, :W]
    pm = pm.reshape(3, H // f, f, W // f, f).sum((2, 4))
    aw = al[:H, :W].reshape(H // f, f, W // f, f).sum((1, 3))
    rgb = np.where(aw > 0, pm / np.maximum(aw, 1e-6), 0)
    alpha = aw / (f * f)
    ox, oy = gt[0], gt[3]
    span = 256 * tex
    # first tile boundary inside the raster
    tx0 = int(np.ceil((ox - X0) / span)); ty0 = int(np.ceil((Y0 - oy) / span))
    stats = {}
    n = 0
    for ty in range(ty0, ty0 + 200):
        for tx in range(tx0, tx0 + 200):
            c = int(round((X0 + tx * span - ox) / tex)); r = int(round((oy - (Y0 - ty * span)) / tex))
            if c + 256 > rgb.shape[2] or r + 256 > rgb.shape[1]:
                continue
            if c < 0 or r < 0:
                continue
            al_t = alpha[r:r + 256, c:c + 256]
            if al_t.min() < 0.999:
                continue
            im = Image.fromarray(np.clip(rgb[:, r:r + 256, c:c + 256].transpose(1, 2, 0) + .5, 0, 255).astype(np.uint8))
            for q in (55, 65, 75, 85):
                b = io.BytesIO(); im.save(b, 'WEBP', quality=q, method=6); stats.setdefault(f'webp{q}', []).append(b.tell())
            for q in (75, 85):
                b = io.BytesIO(); im.save(b, 'JPEG', quality=q, optimize=True); stats.setdefault(f'jpg{q}', []).append(b.tell())
            if n < 2:
                im.save(f'{out}/{tag}_{tex}_{n}_q75.webp', quality=75, method=6)
                im.save(f'{out}/{tag}_{tex}_{n}.png')
            n += 1
    print(tag, 'texel', tex, 'tiles', n, ' '.join(f'{k}={np.mean(v)/1024:.1f}KB' for k, v in stats.items()), flush=True)
