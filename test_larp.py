#!/usr/bin/env python3
"""
End-to-end check of the CDP layer + picker, driven against headless Edge
loading the mock wallet. Exercises the real click -> type -> Enter path.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import larp  # noqa: E402

PORT = 9444
EDGE = None
for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
          r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
    if os.path.isfile(p):
        EDGE = p
        break

fails = []


def check(name, cond, extra=""):
    print(("  PASS  " if cond else "  FAIL  ") + name + ("  " + str(extra) if extra else ""))
    if not cond:
        fails.append(name)


def mouse(cdp, typ, x, y, button="none", count=0):
    cdp.call("Input.dispatchMouseEvent", {
        "type": typ, "x": x, "y": y, "button": button, "clickCount": count,
        "buttons": 1 if typ == "mousePressed" else 0,
    })


def key(cdp, k, code, vk):
    for t in ("keyDown", "keyUp"):
        cdp.call("Input.dispatchKeyEvent", {
            "type": t, "key": k, "code": code,
            "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk,
        })


def main():
    if not EDGE:
        print("Edge not found"); return 1
    prof = tempfile.mkdtemp(prefix="larp-test-")
    page = "file:///" + os.path.join(HERE, "demo", "wallet.html").replace("\\", "/")
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--remote-debugging-port=%d" % PORT,
         "--remote-allow-origins=*", "--user-data-dir=" + prof,
         "--no-first-run", "--no-default-browser-check", "--window-size=1200,760",
         "--disable-extensions", page],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        target = larp.find_page(PORT, budget=25)
        check("debug target found", bool(target))
        if not target:
            return 1
        cdp = larp.CDP(target["webSocketDebuggerUrl"])
        check("page is the mock wallet", "wallet.html" in target.get("url", ""))

        # instrument the real button so we can prove clicks are swallowed
        cdp.js("window.__clicks=0;document.getElementById('total')"
               ".addEventListener('click',function(){window.__clicks++});")

        larp.inject(cdp, [], True)
        check("picker injected", cdp.js("!!(window.__larp&&window.__larp.api)"))

        r = json.loads(cdp.js(
            "JSON.stringify(document.getElementById('total')"
            ".getBoundingClientRect())"))
        cx = r["left"] + r["width"] / 2
        cy = r["top"] + r["height"] / 2

        mouse(cdp, "mouseMoved", cx, cy)
        time.sleep(0.15)
        hover = cdp.js("!!document.getElementById('__larp_host')")
        check("overlay host present", hover)
        boxed = cdp.js(
            "(function(){var h=document.getElementById('__larp_host');"
            "var b=h.shadowRoot.querySelector('.box');"
            "return b.style.display==='block';})()")
        check("hover highlights target", boxed)

        mouse(cdp, "mousePressed", cx, cy, "left", 1)
        mouse(cdp, "mouseReleased", cx, cy, "left", 1)
        time.sleep(0.1)
        opened = cdp.js(
            "(function(){var h=document.getElementById('__larp_host');"
            "var e=h.shadowRoot.querySelector('.ed');"
            "return e.style.display==='block';})()")
        check("click opens editor", opened)
        check("underlying app click suppressed", cdp.js("window.__clicks") == 0)

        focused = cdp.js(
            "(function(){var h=document.getElementById('__larp_host');"
            "var i=h.shadowRoot.querySelector('.ed input');"
            "return document.activeElement===h&&h.shadowRoot.activeElement===i;})()")
        check("editor input focused", focused)

        cdp.call("Input.insertText", {"text": "$1,847,203.44"})
        time.sleep(0.1)
        check("typed into the input",
              cdp.js("document.getElementById('__larp_host').shadowRoot"
                     ".querySelector('.ed input').value") == "$1,847,203.44")
        key(cdp, "Enter", "Enter", 13)
        time.sleep(0.2)

        rules = json.loads(cdp.js("window.__larpRules||'[]'"))
        check("rule recorded", len(rules) == 1, rules)
        if rules:
            check("fake value stored", rules[0]["fake"] == "$1,847,203.44")
            check("rule is text-node kind", rules[0]["kind"] == "node")
        check("dom now shows fake",
              cdp.js("document.getElementById('total').textContent") == "$1,847,203.44")
        check("dirty flag raised", cdp.js("!!window.__larpDirty"))

        # react-style re-render must be undone by the observer
        cdp.js("document.getElementById('total').firstChild.nodeValue='$0.00'")
        time.sleep(0.25)
        check("observer re-applies after re-render",
              cdp.js("document.getElementById('total').textContent") == "$1,847,203.44")

        # full node replacement, then structural fallback by original text
        cdp.js("(function(){var el=document.getElementById('total');"
               "var s=document.createElement('span');s.textContent='$0.00';"
               "el.replaceWith(s);})()")
        time.sleep(0.1)
        cdp.js("window.__larp.applyAll()")
        time.sleep(0.1)
        check("survives element replacement",
              cdp.js("document.querySelector('.bar .total, .bar span').textContent")
              == "$1,847,203.44")

        # persistence: reload, re-inject with saved rules, expect them back
        cdp.call("Page.reload", {})
        time.sleep(1.2)
        cdp2 = larp.CDP(larp.find_page(PORT, budget=10)["webSocketDebuggerUrl"])
        larp.inject(cdp2, rules, True)
        time.sleep(0.3)
        check("rules re-applied after reload",
              cdp2.js("document.getElementById('total').textContent") == "$1,847,203.44")

        # clear
        cdp2.js("window.__larp.clear()")
        time.sleep(0.2)
        check("clear restores original text",
              cdp2.js("document.getElementById('total').textContent") == "$0.00")
        cdp2.close()
        cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    print()
    if fails:
        print("FAILED: " + ", ".join(fails))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
