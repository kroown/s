import json
import os
import struct
import sys

BASE = os.path.join(os.environ['LOCALAPPDATA'], r'Exodus\app-26.11.20\resources')
SRC = os.path.join(BASE, 'app.asar')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_asar')

data = open(SRC, 'rb').read()
header_size = struct.unpack('<I', data[4:8])[0]
dec = json.JSONDecoder()
header, json_end = dec.raw_decode(data[16:16 + 400000].decode('utf-8'))
base_off = 8 + header_size
print('asar', len(data), 'header', header_size, 'data at', base_off)


def walk(node, prefix=''):
    for name, meta in node.get('files', {}).items():
        path = prefix + '/' + name
        if 'files' in meta:
            yield from walk(meta, path)
        else:
            yield path, meta


files = list(walk(header))
print('files', len(files))

tot = 0
for path, meta in files:
    if meta.get('unpacked'):
        continue
    size = int(meta.get('size', 0))
    off = base_off + int(meta.get('offset', 0))
    if size > 4_000_000:
        print('  big:', path, round(size / 1e6, 1), 'MB')
    tot += size
print('total', round(tot / 1e6, 1), 'MB')

os.makedirs(OUT, exist_ok=True)
n = 0
for path, meta in files:
    if meta.get('unpacked'):
        continue
    size = int(meta.get('size', 0))
    off = base_off + int(meta.get('offset', 0))
    rel = path.lstrip('/').replace('/', os.sep)
    dst = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        with open(dst, 'wb') as f:
            f.write(data[off:off + size])
        n += 1
    except OSError as e:
        print('skip', path, e)
print('extracted', n, '->', OUT)
