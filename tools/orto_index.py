"""Index of the Ortofoto 2024 sheets without downloading them: reads the world file (first zip entry)
with an HTTP range request.  usage: python3 orto_index.py ids.txt out.tsv   (id x_ul y_ul px size)"""
import sys, zlib, struct, subprocess
from concurrent.futures import ThreadPoolExecutor
URL = 'https://geoprodotti.regione.vda.it/download/ORTO2024_ED50_005/ORTO2024_ED50_005_{}.zip'


def one(i):
    for _ in range(5):
        r = subprocess.run(['curl', '-s', '-r', '0-4095', '--retry', '4', '--retry-all-errors', '-m', '60', URL.format(i)], capture_output=True)
        b = r.stdout
        if len(b) > 30 and b[:4] == b'PK\x03\x04':
            break
    else:
        return f'{i}\tERR\n'
    meth, csize, nlen, xlen = struct.unpack('<H8xI4xHH', b[8:30])
    name = b[30:30 + nlen].decode()
    d = b[30 + nlen + xlen:30 + nlen + xlen + csize]
    txt = zlib.decompress(d, -15) if meth == 8 else d
    v = [float(x) for x in txt.split()]
    return f'{i}\t{v[4]:.4f}\t{v[5]:.4f}\t{v[0]:.4f}\t{name}\n'


ids = [l.split()[0] for l in open(sys.argv[1]) if l.strip()]
with ThreadPoolExecutor(3) as ex, open(sys.argv[2], 'w') as f:
    for line in ex.map(one, ids):
        f.write(line)
