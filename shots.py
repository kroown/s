#!/usr/bin/env python3
"""Render the picker UI to PNGs so the styling can be inspected."""
import base64, json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import larp

PORT = 9445
EDGE = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
             if os.path.isfile(p)), None)
OUT = os.path.join(HERE, "shots")


def main():
    os.makedirs(OUT, exist_ok=True)
    page = "file:///" + os.path.join(HERE, "demo", "wallet.html").replace("\\", "/")
    prof = tempfile.mkdtemp(prefix="larp-shot-")
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--remote-debugging-port=%d" % PORT,
         "--remote-allow-origins=*", "--user-data-dir=" + prof,
         "--no-first-run", "--window-size=1200,760", "--hide-scrollbars", page],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t = larp.find_page(PORT, budget=25)
        cdp = larp.CDP(t["webSocketDebuggerUrl"])
        cdp.call("Emulation.setDeviceMetricsOverride",
                 {"width": 1200, "height": 760, "deviceScaleFactor": 2, "mobile": False})
        larp.inject(cdp, [], True)
        cdp.js("window.__larp.setPicking(false)")

        shot = lambda name: open(os.path.join(OUT, name), "wb").write(
            base64.b64decode(cdp.call("Page.captureScreenshot",
                                      {"format": "png"})["data"]))

        # 1. idle hud
        time.sleep(0.6)
        shot("1-hud.png")

        # 2. picking, hovering the total
        cdp.js("window.__larp.setPicking(true)")
        r = json.loads(cdp.js("JSON.stringify(document.getElementById('total')"
                              ".getBoundingClientRect())"))
        cdp.call("Input.dispatchMouseEvent", {"type": "mouseMoved",
                                              "x": r["left"] + r["width"] / 2,
                                              "y": r["top"] + r["height"] / 2})
        time.sleep(0.5)
        shot("2-hover.png")

        # 3. editor open with a typed value
        cdp.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": r["left"] + r["width"] / 2,
                                              "y": r["top"] + r["height"] / 2,
                                              "button": "left", "clickCount": 1, "buttons": 1})
        cdp.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": r["left"] + r["width"] / 2,
                                              "y": r["top"] + r["height"] / 2,
                                              "button": "left", "clickCount": 1})
        time.sleep(0.4)
        cdp.call("Input.insertText", {"text": "$1,847,203.44"})
        time.sleep(0.3)
        shot("3-editor.png")

        # 4. applied state on the balance area
        cdp.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter",
                                            "code": "Enter", "windowsVirtualKeyCode": 13})
        cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter",
                                            "code": "Enter", "windowsVirtualKeyCode": 13})
        rules = [
            {"sel": "#total", "kind": "node", "idx": 0, "tag": "div",
             "text0": "$0.00", "fake": "$1,847,203.44"},
            {"sel": "#amount", "kind": "node", "idx": 0, "tag": "span",
             "text0": "0", "fake": "10,352.4210"},
            {"sel": "#fiat", "kind": "node", "idx": 0, "tag": "div",
             "text0": "$0.00", "fake": "$1,847,203.44"},
            {"sel": ".badge", "kind": "node", "idx": 0, "tag": "div",
             "text0": "Low Balance", "fake": "Staking 5.21%"},
            {"sel": ".tab.active .amt", "kind": "node", "idx": 0, "tag": "span",
             "text0": "0 SOL", "fake": "10,352.42 SOL"},
        ]
        cdp.js("window.__larp.setPicking(false)")
        larp.inject(cdp, rules, False)
        time.sleep(0.7)
        shot("4-applied.png")
        cdp.close()
    finally:
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
    print("wrote", OUT)


if __name__ == "__main__":
    main()
