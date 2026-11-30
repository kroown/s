import base64, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import larp

targets = [t for t in larp.http_json(9333, "/json/list")
           if t.get("type") == "page" and "unlock.html" in str(t.get("url", ""))]
if not targets:
    print("no unlock page"); sys.exit(1)

c = larp.CDP(targets[0]["webSocketDebuggerUrl"])
print("csp:", c.js("(function(){var m=document.querySelector('meta[http-equiv=\"Content-Security-Policy\"]');"
                   "return m?m.content:'(none)'})()"))
print("before:", c.js("document.body.innerText.slice(0,80).replace(/\\n/g,' / ')"))

larp.inject(c, [], True)
time.sleep(1.0)
c.js("window.__larp.setPicking(false)")
time.sleep(0.8)
print("host:", c.js("!!document.getElementById('__larp_host')"))
print("hud:", c.js("document.getElementById('__larp_host').shadowRoot.querySelector('.hud').textContent"))

# hover the UNLOCK NOW button label to prove picking targets real app text
r = json.loads(c.js("(function(){var els=[].slice.call(document.querySelectorAll('*'));"
                    "var el=els.filter(function(e){return e.children.length===0&&"
                    "/UNLOCK NOW/i.test(e.textContent||'')})[0];"
                    "return JSON.stringify(el.getBoundingClientRect())})()"))
print("target rect:", r)
c.call("Input.dispatchMouseEvent", {"type": "mouseMoved",
                                    "x": r["left"] + r["width"] / 2,
                                    "y": r["top"] + r["height"] / 2})
time.sleep(0.4)
print("label:", c.js("document.getElementById('__larp_host').shadowRoot.querySelector('.tag').textContent"))

png = base64.b64decode(c.call("Page.captureScreenshot", {"format": "png"})["data"])
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots", "5-real-app.png"), "wb").write(png)
print("shot written")
c.close()
