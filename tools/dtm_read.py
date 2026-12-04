"""Read terrain heights back from the published tile pyramid (t/, format VDA2), without the source DTM.

Python port of the decoder in index.html. Used by tools that need ground heights (bridges, lakes).
    from dtm_read import Pyramid
    P = Pyramid('.')                 # repository root (manifest.json, t/)
    z = P.height(E, N)               # metres, bilinear on the 2 m grid (level 9); None outside the DTM
"""
import os, json, struct
import numpy as np
from PIL import Image

N, A, EW = 128, 131, 133


class Pyramid:
    def __init__(self, root, level=9):
        self.root = root
        self.M = json.load(open(os.path.join(root, 'manifest.json')))
        self.level = level
        self.tiles = {}          # (k, tx, ty) -> (h int32 A x A, mask or None)
        self.done = set()        # decoded bundle files
        self._decode_file(os.path.join(root, 't', 'base.png'))

    # ---------------------------------------------------------------- decoding
    @staticmethod
    def _raw(path):
        im = Image.open(path)
        return np.asarray(im, dtype=np.uint8).tobytes()

    @staticmethod
    def _residuals(raw, p, end, count):
        out = np.empty(count, np.int64)
        i = 0
        while p < end:
            z = raw[p]; p += 1
            if z == 254:
                z = 254 + (raw[p] | raw[p + 1] << 8); p += 2
            elif z == 255:
                z = raw[p] | raw[p + 1] << 8 | raw[p + 2] << 16; p += 3
            out[i] = (z >> 1) ^ -(z & 1); i += 1
        return out[:i]

    @staticmethod
    def _root(res):
        h = np.zeros(A * A, np.int64)
        r = iter(res.tolist())
        for j in range(A):
            for i in range(A):
                x = j * A + i
                if j == 0:
                    P = 0 if i == 0 else h[x - 1]
                elif i == 0:
                    P = h[x - A]
                elif i < A - 1:
                    P = h[x - 1] + ((h[x - A + 1] - h[x - A - 1]) >> 1)
                else:
                    P = h[x - 1] + h[x - A] - h[x - A - 1]
                h[x] = P + next(r)
        return h.reshape(A, A)

    @staticmethod
    def _child(par, qx, qy, res):
        E = np.zeros((EW, EW), np.int64)
        E[0:EW:2, 0:EW:2] = par[qy * 64:qy * 64 + 67, qx * 64:qx * 64 + 67]
        od = np.arange(1, EW, 2)
        edge = (od < 3) | (od + 3 > 132)
        a_i, d_i = np.where(od < 3, od - 1, od - 3), np.minimum(od + 3, 132)

        def pred(b, c, a, d):
            return np.where(edge, (b + c + 1) >> 1, (-a + 9 * b + 9 * c - d + 8) >> 4)
        o = 0
        # pass 1: even rows, odd columns (residuals only for rows 1..65)
        R = E[0:EW:2]
        P1 = pred(R[:, od - 1], R[:, od + 1], R[:, a_i], R[:, d_i])          # 67 x 66
        n1 = 65 * 66
        P1[1:66] += res[o:o + n1].reshape(65, 66); o += n1
        E[0:EW:2, 1:EW:2] = P1
        # pass 2: odd rows, even columns; stream order is column-major over (o, C) with o outer
        C = E[:, 0:EW:2]
        P2 = pred(C[od - 1, :].T, C[od + 1, :].T, C[a_i, :].T, C[d_i, :].T).T  # 66 x 67 (rows o, cols C)
        n2 = 66 * 65
        P2[:, 1:66] += res[o:o + n2].reshape(66, 65); o += n2
        E[1:EW:2, 0:EW:2] = P2
        # pass 3: odd rows, odd columns
        P3 = (E[0:EW - 1:2, 1:EW:2] + E[2:EW:2, 1:EW:2] + E[1:EW:2, 0:EW - 1:2] + E[1:EW:2, 2:EW:2] + 2) >> 2
        n3 = 66 * 66
        P3 += res[o:o + n3].reshape(66, 66); o += n3
        E[1:EW:2, 1:EW:2] = P3
        return E[1:A + 1, 1:A + 1].copy()

    def _decode_file(self, path):
        if path in self.done:
            return
        self.done.add(path)
        if not os.path.exists(path):
            return
        raw = self._raw(path)
        assert raw[:4] == b'VDA2', path
        n = struct.unpack_from('<H', raw, 4)[0]
        p = 6
        mlen = (A * A + 7) // 8
        for _ in range(n):
            k, tx, ty, fl, hmin, hmax, nb = struct.unpack_from('<BHHBHHI', raw, p); p += 14
            mask = None
            if fl & 1:
                mask = np.unpackbits(np.frombuffer(raw, np.uint8, mlen, p), bitorder='little')[:A * A].reshape(A, A).astype(bool); p += mlen
            end = p + nb
            if k == 0:
                h = self._root(self._residuals(raw, p, end, A * A))
            else:
                par = self._tile(k - 1, tx >> 1, ty >> 1)
                if par is None:
                    raise ValueError(f'missing parent of {k}/{tx}/{ty}')
                h = self._child(par[0], tx & 1, ty & 1, self._residuals(raw, p, end, 13000))
            p = end
            self.tiles[(k, tx, ty)] = (h, mask)

    def _tile(self, k, tx, ty):
        t = self.tiles.get((k, tx, ty))
        if t is None and k >= 5:
            b = self.M['bundles'].get(str(k), {}).get(f'{tx >> 4}_{ty >> 4}')
            if b is None:
                return None
            self._tile(k - 1, tx >> 1, ty >> 1)          # make sure the parents are there
            self._decode_file(os.path.join(self.root, 't', str(k), f'{tx >> 4}_{ty >> 4}.png'))
            t = self.tiles.get((k, tx, ty))
        return t

    # ---------------------------------------------------------------- sampling
    def height(self, E, Nn, level=None):
        k = self.level if level is None else level
        s = self.M['cell'] * 2 ** (9 - k)
        u, v = (E - self.M['x0']) / s, (self.M['y0'] - Nn) / s
        tx, ty = int(u // N), int(v // N)
        t = self._tile(k, tx, ty)
        if t is None:
            return None
        h, mask = t
        fu, fv = u - tx * N, v - ty * N
        i, j = min(N - 1, int(fu)), min(N - 1, int(fv))
        a, b = fu - i, fv - j
        if mask is not None and not (mask[j + 1, i + 1] and mask[j + 1, i + 2] and mask[j + 2, i + 1] and mask[j + 2, i + 2]):
            return None
        z = (h[j + 1, i + 1] * (1 - a) + h[j + 1, i + 2] * a) * (1 - b) + (h[j + 2, i + 1] * (1 - a) + h[j + 2, i + 2] * a) * b
        return float(z) * self.M['q']


if __name__ == '__main__':
    import sys, time
    P = Pyramid(sys.argv[1] if len(sys.argv) > 1 else '.')
    t = time.time()
    for E, Nn in [(368750, 5066450), (342600, 5074000), (334280, 5077875), (369400, 5065300)]:
        print(E, Nn, P.height(E, Nn))
    print('s', round(time.time() - t, 1))
