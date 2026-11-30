"""
Neutralise Exodus's argv allowlist in app.asar (same-length byte patch) and
fix up the asar integrity block hashes so the embedded validator stays happy.

    python _patch_test.py patch
    python _patch_test.py restore
    python _patch_test.py info
"""
import hashlib
import json
import os
import shutil
import struct
import sys

RES = os.path.join(os.environ['LOCALAPPDATA'], r'Exodus\app-26.11.20\resources')
ASAR = os.path.join(RES, 'app.asar')
BAK = os.path.join(RES, 'app.asar.larpbackup')

NEEDLE = b'JSON.stringify(g)),o.app.exit())'
_base = b'JSON.stringify(g)),void 0'
PATCHED = _base + b' ' * (len(NEEDLE) - len(_base) - 1) + b')'
assert len(NEEDLE) == len(PATCHED)

ENTRY = 'src/app/main/index.js'


def read_asar(path):
    data = bytearray(open(path, 'rb').read())
    header_size = struct.unpack('<I', data[4:8])[0]
    header, _ = json.JSONDecoder().raw_decode(bytes(data[16:16 + 400000]).decode('utf-8'))
    return data, header_size, header


def find_entry(header, want):
    def walk(node, prefix=''):
        for name, meta in node.get('files', {}).items():
            path = prefix + name
            if 'files' in meta:
                r = walk(meta, path + '/')
                if r:
                    return r
            elif path == want:
                return meta
        return None
    return walk(header, '')


def block_hashes(buf, block_size):
    return [hashlib.sha256(buf[i:i + block_size]).hexdigest()
            for i in range(0, len(buf), block_size)]


def patch():
    if not os.path.exists(BAK):
        shutil.copy2(ASAR, BAK)
        print('backup ->', BAK)
    data, header_size, header = read_asar(ASAR)
    if data.count(PATCHED) and data.count(NEEDLE) == 0:
        print('already patched')
        return 0

    pos = data.find(NEEDLE)
    if pos < 0 or data.find(NEEDLE, pos + 1) >= 0:
        print('needle not unique:', pos, data.count(NEEDLE))
        return 1
    before = len(data)
    print('patching at', pos, 'len', len(NEEDLE))
    data[pos:pos + len(NEEDLE)] = PATCHED
    if len(data) != before:
        print('SIZE CHANGED -- aborting, restore from backup')
        return 1

    meta = find_entry(header, ENTRY)
    if not meta:
        print('entry not found'); return 1
    off = 8 + header_size + int(meta['offset'])
    fsize = int(meta['size'])
    integ = meta.get('integrity')
    if integ:
        bs = integ.get('blockSize') or 4194304
        new = block_hashes(bytes(data[off:off + fsize]), bs)
        old = integ['blocks']
        print('integrity blocks:', len(old), '->', len(new))
        if len(old) != len(new):
            print('block count mismatch, aborting'); return 1
        for o, n in zip(old, new):
            if o == n:
                continue
            idx = bytes(data[:8 + header_size]).find(o.encode())
            if idx < 0:
                print('hash not found in header:', o); return 1
            data[idx:idx + 64] = n.encode()
        print('integrity updated')

    open(ASAR, 'wb').write(bytes(data))
    print('written', os.path.getsize(ASAR))
    return 0


def restore():
    if not os.path.exists(BAK):
        print('no backup')
        return 1
    shutil.copy2(BAK, ASAR)
    print('restored from backup')
    return 0


def info():
    data, header_size, header = read_asar(ASAR)
    print('size      ', len(data))
    print('header    ', header_size)
    print('patched   ', data.count(b'void 0      )') > 0)
    print('guard     ', data.count(NEEDLE), 'raw guard occurrence(s)')
    meta = find_entry(header, ENTRY)
    print('entry     ', meta and {k: meta[k] for k in meta if k != 'integrity'})
    print('integrity ', bool(meta and meta.get('integrity')))
    print('backup    ', os.path.exists(BAK))
    return 0


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'info'
    sys.exit({'patch': patch, 'restore': restore, 'info': info}[cmd]())
