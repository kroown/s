#!/usr/bin/env python3
"""
exodus-larp -- live text overrides inside the Exodus desktop wallet.

Exodus is an Electron app, so it ships a full Chrome DevTools Protocol server.
Relaunch it with --remote-debugging-port, attach over CDP, and inject an
in-page picker that rewrites the renderer's text nodes: click a balance,
type a different one, done. A MutationObserver re-applies every override
when React re-renders, so live price/balance pushes don't undo the flex.

Commands
    python larp.py            attach (or launch with the debug port) + inject picker
    python larp.py launch     force-restart Exodus with the debug port
    python larp.py attach     attach to an already-debuggable Exodus
    python larp.py list       list debuggable targets
    python larp.py rules      print saved overrides
    python larp.py clear      wipe saved overrides (and live ones, if attached)
    python larp.py dump       dump visible text nodes (finding numbers by hand)
    python larp.py demo       open a mock wallet page in Edge to try the picker

Options
    --port N       debug port (default 9333)
    --exe PATH     path to Exodus.exe
    --no-picker    attach and poll only, don't open the picker

Nothing is written into the Exodus installation: the flags are a normal
Chromium launch argument and every change lives in the renderer's memory.
"""

import argparse
import base64
import json
import os
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse

APP = "Exodus.exe"
DEFAULT_PORT = 9333
HERE = os.path.dirname(os.path.abspath(__file__))
RULES_PATH = os.path.join(HERE, "rules.json")
PICKER_PATH = os.path.join(HERE, "picker.js")

GREEN = "\033[38;5;42m"
DIM = "\033[38;5;244m"
RED = "\033[38;5;203m"
BOLD = "\033[1m"
OFF = "\033[0m"


def paint(s, color):
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return s
    return color + s + OFF


def say(msg):
    print(msg, flush=True)


def info(msg):
    say(paint("  " + msg, DIM))


def ok(msg):
    say(paint("  " + msg, GREEN))


def err(msg):
    say(paint("  " + msg, RED))


# --------------------------------------------------------------------------- #
# Minimal RFC6455 client -- no third-party deps
# --------------------------------------------------------------------------- #
class WebSocket:
    def __init__(self, url, timeout=15.0):
        u = urlparse(url)
        host, port = u.hostname, u.port or 80
        path = (u.path or "/") + (("?" + u.query) if u.query else "")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            "GET %s HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Key: %s\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n" % (path, host, port, key)
        )
        self.sock.sendall(req.encode("latin-1"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("handshake: connection closed")
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        status = head.split(b"\r\n", 1)[0].decode("latin-1", "replace")
        if "101" not in status:
            raise ConnectionError("websocket handshake failed: " + status)
        self.buf = rest

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(1 << 16)
            if not chunk:
                raise ConnectionError("socket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode, payload):
        n = len(payload)
        hdr = bytearray([0x80 | opcode])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        body = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(hdr) + body)

    def send(self, text):
        self._frame(0x1, text.encode("utf-8"))

    def recv(self):
        parts = []
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            masked, ln = b2 & 0x80, b2 & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._read(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._read(8))[0]
            mk = self._read(4) if masked else None
            data = self._read(ln) if ln else b""
            if mk:
                data = bytes(c ^ mk[i & 3] for i, c in enumerate(data))
            if op == 0x9:
                self._frame(0xA, data)
                continue
            if op == 0xA:
                continue
            if op == 0x8:
                raise ConnectionError("closed by peer")
            parts.append(data)
            if fin:
                return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        try:
            self._frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


class CDP:
    def __init__(self, ws_url, timeout=20.0):
        self.ws = WebSocket(ws_url, timeout)
        self.n = 0
        self.timeout = timeout

    def call(self, method, params=None, timeout=None):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + (timeout or self.timeout)
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError(method)
            self.ws.sock.settimeout(left)
            try:
                msg = json.loads(self.ws.recv())
            except socket.timeout:
                raise TimeoutError(method)
            if msg.get("id") != mid:
                continue  # event frame
            if "error" in msg:
                raise RuntimeError("%s -> %s" % (method, msg["error"]))
            return msg.get("result", {})

    def js(self, expr, await_promise=False):
        r = self.call("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": await_promise,
            "userGesture": True,
        })
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError("js error: %s" % (
                d.get("exception", {}).get("description") or d.get("text")))
        return r.get("result", {}).get("value")

    def close(self):
        self.ws.close()


# --------------------------------------------------------------------------- #
# Target discovery / launching
# --------------------------------------------------------------------------- #
def http_json(port, path, timeout=2.0):
    url = "http://127.0.0.1:%d%s" % (port, path)
    with urllib.request.urlopen(url, timeout=timeout) as f:
        return json.loads(f.read().decode("utf-8", "replace"))


def debug_alive(port):
    try:
        http_json(port, "/json/version", 1.0)
        return True
    except Exception:
        return False


def list_pages(port):
    try:
        targets = http_json(port, "/json/list")
    except Exception:
        return []
    pages = [t for t in targets
             if t.get("type") == "page"
             and t.get("webSocketDebuggerUrl")
             and not str(t.get("url", "")).startswith("devtools://")]
    pages.sort(key=lambda t: (
        0 if "exodus" in (str(t.get("title", "")) + str(t.get("url", ""))).lower() else 1,
        0 if str(t.get("title", "")).strip() else 1,
    ))
    return pages


def find_page(port, budget=45.0):
    deadline = time.time() + budget
    while time.time() < deadline:
        pages = list_pages(port)
        if pages:
            return pages[0]
        time.sleep(0.35)
    return None


def proc_running(name):
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq " + name, "/NH"],
            capture_output=True, text=True, timeout=10,
        ).stdout.lower()
        return name.lower() in out
    except Exception:
        return False


def find_exodus():
    la = os.environ.get("LOCALAPPDATA", "")
    pf = os.environ.get("PROGRAMFILES", "")
    pfx86 = os.environ.get("PROGRAMFILES(X86)", "")
    cands = [
        os.path.join(la, "Programs", "Exodus", "Exodus.exe"),
        os.path.join(la, "Exodus", "Exodus.exe"),
        os.path.join(pf, "Exodus", "Exodus.exe"),
        os.path.join(pfx86, "Exodus", "Exodus.exe"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    # Squirrel-style versioned layout
    root = os.path.join(la, "Exodus")
    if os.path.isdir(root):
        vers = [d for d in os.listdir(root) if d.lower().startswith("app-")]
        vers.sort(key=lambda d: [int(x) for x in d[4:].split(".") if x.isdigit()] or [0], reverse=True)
        for v in vers:
            p = os.path.join(root, v, "Exodus.exe")
            if os.path.isfile(p):
                return p
    # registry DisplayIcon
    try:
        import winreg
        keys = [
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for hive, path in keys:
            try:
                with winreg.OpenKey(hive, path) as k:
                    for i in range(winreg.QueryInfoKey(k)[0]):
                        try:
                            sub = winreg.EnumKey(k, i)
                            with winreg.OpenKey(k, sub) as sk:
                                disp = str(winreg.QueryValueEx(sk, "DisplayName")[0])
                                if "exodus" in disp.lower():
                                    icon = str(winreg.QueryValueEx(sk, "DisplayIcon")[0])
                                    exe = icon.split(",")[0].strip('"')
                                    if os.path.isfile(exe):
                                        return exe
                        except Exception:
                            continue
            except Exception:
                continue
    except Exception:
        pass
    return None


def launch(exe, port, restart):
    if proc_running(APP):
        if debug_alive(port) and not restart:
            ok("Exodus already running with debug port %d" % port)
            return
        info("closing the running Exodus...")
        subprocess.run(["taskkill", "/IM", APP, "/F"], capture_output=True)
        time.sleep(2.0)
    info("launching %s" % exe)
    DETACHED = 0x00000008
    subprocess.Popen(
        [exe, "--remote-debugging-port=%d" % port, "--remote-allow-origins=*"],
        creationflags=DETACHED,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    deadline = time.time() + 40
    while time.time() < deadline:
        if debug_alive(port):
            ok("debug port %d is up" % port)
            return
        time.sleep(0.5)
    err("Exodus started but the debug port never opened (is the exe the real app?)")


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
def load_rules():
    try:
        with open(RULES_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_rules(rules):
    tmp = RULES_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rules, f, indent=2, ensure_ascii=False)
    os.replace(tmp, RULES_PATH)


def summarize(rules):
    for i, r in enumerate(rules):
        before = (r.get("text0") or "").strip().replace("\n", " ")
        after = (r.get("fake") or "").strip().replace("\n", " ")
        if len(before) > 26:
            before = before[:26] + "\u2026"
        if len(after) > 26:
            after = after[:26] + "\u2026"
        say("  %2d. %s%s%s  %s -> %s" % (
            i + 1, BOLD, r.get("tag", "?"), OFF,
            paint(before, DIM), paint(after, GREEN)))


# --------------------------------------------------------------------------- #
# Injection + poll loop
# --------------------------------------------------------------------------- #
POLL = ("(function(){var l=window.__larp;return JSON.stringify({"
        "ok:!!(l&&l.api),dirty:!!window.__larpDirty,"
        "rules:window.__larpRules||null});})()")

inject_js = None


def load_picker():
    global inject_js
    if inject_js:
        return inject_js
    with open(PICKER_PATH, "r", encoding="utf-8") as f:
        inject_js = f.read()
    return inject_js


def inject(cdp, rules, show_picker):
    cdp.js("window.__larpSeed = %s;" % json.dumps(rules, ensure_ascii=False))
    cdp.js(load_picker())
    if not show_picker:
        cdp.js(
            "(function(){try{var l=window.__larp;l.setPicking(false);"
            "l.setHud(false);l.hush();}catch(e){}})()")


def attach(port, show_picker=True):
    target = find_page(port, budget=8.0)
    if not target:
        err("no debuggable page on port %d" % port)
        return None
    cdp = CDP(target["webSocketDebuggerUrl"])
    info("attached: %s" % (target.get("title") or target.get("url")))
    return cdp


def run(port, show_picker=True, exe=None):
    rules = load_rules()
    cdp = None
    injected = False
    last_state = None

    say("")
    say(paint("  exodus-larp", BOLD) + paint("  port %d" % port, DIM))
    if rules:
        info("%d saved override(s) will be applied" % len(rules))
    else:
        info("no saved overrides yet")
    say("")
    info("in the wallet: click a number, type the fake, press Enter")
    info("Alt+Shift+L pick mode   Alt+Shift+H hide hud   Alt+Shift+R reset")
    info("Ctrl+C here to detach (the page keeps whatever is on screen)")
    say("")

    try:
        while True:
            try:
                if cdp is None:
                    cdp = attach(port, show_picker)
                    if cdp is None:
                        time.sleep(1.0)
                        continue
                    injected = False

                if not injected:
                    inject(cdp, rules, show_picker)
                    injected = True
                    ok("picker injected")

                raw = cdp.js(POLL)
                st = json.loads(raw) if raw else {}
                if not st.get("ok"):
                    injected = False
                    time.sleep(0.3)
                    continue

                if st.get("dirty") and st.get("rules") is not None:
                    new_rules = json.loads(st["rules"])
                    if new_rules != rules:
                        rules = new_rules
                        save_rules(rules)
                        say("")
                        ok("%d override(s) saved to rules.json" % len(rules))
                        summarize(rules)
                        say("")
                    cdp.js("window.__larpDirty=false;")
                    cdp.js("window.__larpSeed=%s;" % json.dumps(rules, ensure_ascii=False))

                time.sleep(0.4)

            except (ConnectionError, OSError, TimeoutError, RuntimeError, ValueError) as e:
                if cdp is not None:
                    info("link dropped (%s) -- reconnecting" % type(e).__name__)
                    try:
                        cdp.close()
                    except Exception:
                        pass
                    cdp = None
                    injected = False
                time.sleep(1.2)

    except KeyboardInterrupt:
        say("")
        info("detached")
    finally:
        if cdp is not None:
            try:
                cdp.close()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_list(port, exe):
    if not debug_alive(port):
        err("nothing listening on %d -- start with: python larp.py launch" % port)
        return 1
    pages = list_pages(port)
    if not pages:
        err("no page targets")
        return 1
    for p in pages:
        say("  %s" % (p.get("title") or "(untitled)"))
        info(p.get("url", ""))
    return 0


def cmd_dump(port, exe):
    cdp = attach(port)
    if not cdp:
        return 1
    expr = r"""
    (function(){
      var out=[], all=document.querySelectorAll('body *');
      for (var i=0;i<all.length;i++){
        var el=all[i];
        if (el.children.length) continue;
        var t=(el.textContent||'').replace(/\s+/g,' ').trim();
        if (!t || t.length>60) continue;
        if (!/[\d]/.test(t)) continue;
        var r=el.getBoundingClientRect();
        if (r.width<1||r.height<1) continue;
        out.push([el.tagName.toLowerCase(), t, Math.round(r.left),Math.round(r.top)]);
      }
      return JSON.stringify(out.slice(0,120));
    })()"""
    rows = json.loads(cdp.js(expr) or "[]")
    say("")
    for tag, text, x, y in rows:
        say("  %-8s %-34s %s" % (paint(tag, DIM), text, paint("@%d,%d" % (x, y), DIM)))
    say("")
    info("%d text nodes with digits" % len(rows))
    cdp.close()
    return 0


def cmd_clear(port, exe):
    save_rules([])
    ok("rules.json cleared")
    if debug_alive(port):
        try:
            cdp = attach(port, show_picker=False)
            if cdp:
                cdp.js("window.__larp && window.__larp.clear()")
                cdp.js("window.__larpDirty=false;")
                cdp.close()
                ok("live overrides removed")
        except Exception:
            pass
    return 0


def cmd_demo(port, exe):
    edge = None
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.isfile(p):
            edge = p
            break
    if not edge:
        err("Edge not found -- demo needs Chromium")
        return 1
    page = os.path.join(HERE, "demo", "wallet.html")
    if not os.path.isfile(page):
        err("missing %s" % page)
        return 1
    subprocess.Popen(
        [edge, "--remote-debugging-port=%d" % port, "--remote-allow-origins=*",
         "--user-data-dir=" + os.path.join(HERE, "demo", "profile"),
         "--no-first-run", "--no-default-browser-check", "--new-window",
         "file:///" + page.replace("\\", "/")],
        creationflags=0x00000008,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    info("opening mock wallet in Edge...")
    return run(port, show_picker=True)


def cmd_launch(port, exe, restart=True):
    exe = exe or find_exodus()
    if not exe:
        err("Exodus.exe not found -- pass --exe \"C:\\path\\to\\Exodus.exe\"")
        return 1
    launch(exe, port, restart)
    return run(port)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="larp", description="live text overrides inside the Exodus wallet")
    ap.add_argument("cmd", nargs="?", default="run",
                    choices=["run", "launch", "attach", "list", "rules", "clear", "dump", "demo"])
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--exe", default=None)
    ap.add_argument("--no-picker", action="store_true")
    a = ap.parse_args(argv)

    if not os.path.isfile(PICKER_PATH):
        err("picker.js missing next to larp.py")
        return 1

    if a.cmd == "rules":
        rules = load_rules()
        if not rules:
            info("no saved overrides")
            return 0
        say("")
        summarize(rules)
        say("")
        return 0

    if a.cmd == "list":
        return cmd_list(a.port, a.exe)
    if a.cmd == "dump":
        return cmd_dump(a.port, a.exe)
    if a.cmd == "clear":
        return cmd_clear(a.port, a.exe)
    if a.cmd == "demo":
        return cmd_demo(a.port, a.exe)
    if a.cmd == "launch":
        return cmd_launch(a.port, a.exe, True)

    if a.cmd == "attach":
        if not debug_alive(a.port):
            err("no debug port on %d -- run: python larp.py launch" % a.port)
            return 1
        return run(a.port, not a.no_picker)

    # default: attach if possible, otherwise launch
    if debug_alive(a.port):
        return run(a.port, not a.no_picker)
    exe = a.exe or find_exodus()
    if exe:
        launch(exe, a.port, restart=False)
    else:
        err("Exodus not found; pass --exe, or use: python larp.py demo")
        return 1
    return run(a.port, not a.no_picker)


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except KeyboardInterrupt:
        sys.exit(130)
