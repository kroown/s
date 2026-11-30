import json, sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import larp

time.sleep(2)
targets = larp.http_json(9333, "/json/list")
for t in targets:
    url = str(t.get("url", ""))
    if t.get("type") != "page" or "devtools://" in url:
        continue
    if not any(k in url for k in ("exodus-prod", "wallet.html", "unlock")):
        continue
    c = larp.CDP(t["webSocketDebuggerUrl"], timeout=8)
    out = c.js("JSON.stringify({h:location.href.split('/').pop(),"
               "html:(document.body?document.body.innerHTML:'').slice(0,700),"
               "frames:window.frames.length,"
               "apps:document.querySelectorAll('webview,iframe').length})")
    c.close()
    d = json.loads(out)
    print("=" * 20, d["h"], "frames=%s media=%s" % (d["frames"], d["apps"]))
    print(d["html"])
    print()
