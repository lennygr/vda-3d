"""Pseudo-DSM for features.py from DTM + canopy height: dsm = dtm + chm where the canopy map has data, 0 elsewhere
(features.py then plants synthetic trees in OSM forests only where the canopy map is missing).
usage: python3 pn_pseudodsm.py g9.npy chm.npy out_dsm.npy
"""
import sys
import numpy as np
g = np.load(sys.argv[1], mmap_mode='r'); c = np.load(sys.argv[2], mmap_mode='r')
o = np.lib.format.open_memmap(sys.argv[3], mode='w+', dtype=np.uint16, shape=g.shape)
for r in range(0, g.shape[0], 2048):
    a = np.asarray(g[r:r + 2048]).astype(np.int32); h = np.asarray(c[r:r + 2048]).astype(np.int32)
    v = (a > 0) & (h != 65535)
    o[r:r + 2048] = np.where(v, np.clip(a + h, 1, 65535), 0).astype(np.uint16)
o.flush(); print('pseudo-DSM written', g.shape)
