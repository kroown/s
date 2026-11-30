import os, re, sys

p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 '_asar', 'src', 'app', 'main', 'index.js')
src = open(p, encoding='utf-8', errors='replace').read()
print('len', len(src))

for pat in [r'argv', r'app\.quit', r'devTools', r'commandLine', r'requestSingleInstanceLock',
            r'disableHardwareAcceleration', r'exit\(']:
    hits = [m.start() for m in re.finditer(pat, src)]
    print(f"\n### {pat}  ({len(hits)})")
    for h in hits[:6]:
        print('   ...' + src[max(0, h - 220):h + 220].replace('\n', ' ') + '...')
