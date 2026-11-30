import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import larp

targets = larp.http_json(9333, "/json/list")
for t in targets:
    if t.get("type") != "page" or not t.get("webSocketDebuggerUrl"):
        continue
    if str(t.get("url", "")).startswith("devtools://"):
        print("DEVTOOLS  %s" % t.get("url", "")[:60])
        continue
    try:
        c = larp.CDP(t["webSocketDebuggerUrl"], timeout=8)
        info = c.js("JSON.stringify({t:document.title,h:location.href.split('/').pop(),"
                    "n:document.body?document.body.innerText.slice(0,160):'',"
                    "els:document.querySelectorAll('*').length})")
        c.close()
        print(json.dumps(json.loads(info), ensure_ascii=False)[:400])
    except Exception as e:
        print("ERR", t.get("url", "")[:70], e)
