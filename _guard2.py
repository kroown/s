import os, re

p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 '_asar', 'src', 'app', 'main', 'index.js')
src = open(p, encoding='utf-8', errors='replace').read()

for pat in [r'\.debug\b', r'toggleDevTools', r'Developer Tools', r'openDevTools',
            r'role:"toggle', r'"debug"', r'devtools']:
    hits = [m.start() for m in re.finditer(pat, src)]
    print(f"\n###### {pat}  ({len(hits)})")
    for h in hits[:5]:
        print('   ...' + src[max(0, h - 260):h + 260].replace('\n', ' ') + '...')
