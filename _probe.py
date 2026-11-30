import os, re, json, struct

base = os.path.join(os.environ['LOCALAPPDATA'], r'Exodus\app-26.11.20\resources')
p = os.path.join(base, 'app.asar')
data = open(p, 'rb').read()
print("asar size", len(data))

# asar header: 4-byte size + json
hl = struct.unpack('<I', data[:4])[0]
try:
    header = json.loads(data[8:8 + hl].decode('utf-8'))
    print("header files:", len(header.get('files', {})))
except Exception as e:
    header = None
    print("header parse failed", e)

for needle in [b'remote-debugging', b'openDevTools', b'--inspect', b'devtools']:
    idxs = [m.start() for m in re.finditer(re.escape(needle), data)]
    print(f"{needle.decode():20} {len(idxs)} hits", idxs[:8])

# print context around the remote-debugging hits
for m in list(re.finditer(rb'remote-debugging', data))[:4]:
    s = max(0, m.start() - 320)
    e = min(len(data), m.start() + 320)
    chunk = data[s:e].decode('utf-8', 'replace')
    print("\n--- ctx @%d ---" % m.start())
    print(chunk.replace('\n', ' '))

print("\n--- unpacked? ---")
print(os.path.isdir(os.path.join(base, 'app.asar.unpacked')))
for root, dirs, files in os.walk(os.path.join(base, 'app.asar.unpacked')):
    for f in files[:5]:
        print(os.path.join(root, f))
    break
