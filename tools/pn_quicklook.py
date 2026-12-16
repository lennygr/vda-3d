"""Small hillshade of the grid (1 pixel = f cells) to check coverage by eye: python3 pn_quicklook.py g9.npy out.png [f]"""
import sys
import numpy as np
from PIL import Image
g = np.load(sys.argv[1], mmap_mode='r'); f = int(sys.argv[3]) if len(sys.argv) > 3 else 16
a = np.asarray(g[::f, ::f]).astype(np.float32) / 10
v = a > 0
gy, gx = np.gradient(np.where(v, a, np.nan), 5.0 * f)
sh = np.clip(0.55 + (gx * -0.7 + gy * 0.7) * 1.2, 0, 1)
col = np.zeros(a.shape + (3,), np.uint8)
el = np.clip(a / 4000, 0, 1)
base = np.stack([0.35 + 0.5 * el, 0.55 + 0.35 * el, 0.3 + 0.6 * el], -1)
col[v] = (np.nan_to_num(sh)[v, None] * base[v] * 255).astype(np.uint8)
Image.fromarray(col).save(sys.argv[2])
print('quicklook', a.shape, 'valid km2', round(v.sum() * (5 * f) ** 2 / 1e6))
