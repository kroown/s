/*
 * exodus-larp :: in-page override engine + element picker
 * Injected into the Exodus renderer over the Chrome DevTools Protocol.
 *
 * Rules look like: { id, sel, kind: "node"|"el", idx, text0, tag, fake }
 * The engine re-applies every rule whenever the DOM mutates, so React
 * re-renders (price ticks, balance pushes, route changes) don't undo it.
 */
(function () {
  "use strict";

  var prev = window.__larp;
  if (prev && prev.destroy) { try { prev.destroy(); } catch (e) {} }

  var HOST_ID = "__larp_host";
  var rules = [];
  try {
    rules = JSON.parse(JSON.stringify(window.__larpSeed || []));
  } catch (e) { rules = []; }
  if (!Array.isArray(rules)) rules = [];

  var picking = false;
  var hudVisible = true;
  var applying = false;
  var pending = null;   // current pick target
  var raf = 0;
  var tick = 0;
  var observer = null;
  var host, root, styleEl, box, label, editor, toastEl, hud;

  /* ------------------------------------------------------------------ *
   * CSS
   * ------------------------------------------------------------------ */
  var CSS = [
    ":host{all:initial}",
    "*{box-sizing:border-box;font-family:'Segoe UI',system-ui,-apple-system,sans-serif}",
    ".box{position:fixed;pointer-events:none;border:1px solid #23d5a0;",
    "background:rgba(35,213,160,.13);border-radius:3px;z-index:2147483646;display:none;",
    "box-shadow:0 0 0 1px rgba(0,0,0,.55),0 0 18px rgba(35,213,160,.35)}",
    ".tag{position:fixed;pointer-events:none;z-index:2147483646;display:none;",
    "background:#0d1017;color:#23d5a0;border:1px solid rgba(35,213,160,.45);",
    "border-radius:5px;padding:3px 7px;font-size:11px;line-height:1.35;max-width:420px;",
    "white-space:nowrap;overflow:hidden;text-overflow:ellipsis;",
    "box-shadow:0 6px 18px rgba(0,0,0,.6)}",
    ".tag b{color:#e8edf5;font-weight:600}",
    ".ed{position:fixed;z-index:2147483647;pointer-events:auto;width:372px;",
    "background:#12151d;border:1px solid #2b3140;border-radius:10px;padding:12px;",
    "box-shadow:0 24px 60px rgba(0,0,0,.75);display:none;color:#e8edf5}",
    ".ed .hd{display:flex;align-items:center;gap:7px;font-size:11px;letter-spacing:.09em;",
    "text-transform:uppercase;color:#8b95a7;margin-bottom:9px}",
    ".dot{width:7px;height:7px;border-radius:50%;background:#23d5a0;box-shadow:0 0 8px #23d5a0}",
    ".ed input{width:100%;background:#0a0c11;border:1px solid #2b3140;border-radius:7px;",
    "color:#fff;font-size:15px;padding:9px 10px;outline:none}",
    ".ed input:focus{border-color:#23d5a0;box-shadow:0 0 0 3px rgba(35,213,160,.13)}",
    ".row{display:flex;align-items:center;gap:7px;margin-top:9px}",
    ".row .sp{flex:1}",
    "button{background:#1b2029;color:#cfd6e2;border:1px solid #2b3140;border-radius:6px;",
    "padding:6px 11px;font-size:12px;cursor:pointer}",
    "button:hover{background:#232a35;border-color:#3a4252}",
    "button.p{background:#23d5a0;border-color:#23d5a0;color:#04130d;font-weight:600}",
    "button.p:hover{background:#2ee6ae}",
    "button.d{color:#f2777a}",
    ".hint{margin-top:9px;font-size:10.5px;color:#6c7688;line-height:1.5}",
    "kbd{background:#1b2029;border:1px solid #2b3140;border-bottom-width:2px;border-radius:4px;",
    "padding:1px 5px;font-size:10px;color:#aab4c4;font-family:ui-monospace,Consolas,monospace}",
    ".hud{position:fixed;left:14px;bottom:14px;z-index:2147483645;pointer-events:auto;",
    "display:flex;align-items:center;gap:9px;background:rgba(12,15,21,.93);",
    "border:1px solid #262c38;border-radius:999px;padding:6px 13px 6px 9px;",
    "font-size:11px;color:#9aa5b7;cursor:default;transition:opacity .25s;",
    "box-shadow:0 10px 26px rgba(0,0,0,.55);backdrop-filter:blur(6px)}",
    ".hud .n{color:#23d5a0;font-weight:600}",
    ".hud .k{cursor:pointer;padding:1px 6px;border-radius:5px;border:1px solid #262c38;color:#cfd6e2}",
    ".hud .k:hover{background:#1b2029}",
    ".hud .k.on{background:#23d5a0;color:#04130d;border-color:#23d5a0}",
    ".toast{position:fixed;left:50%;bottom:64px;transform:translateX(-50%) translateY(10px);",
    "z-index:2147483647;pointer-events:none;background:#12151d;border:1px solid #2b3140;",
    "color:#e8edf5;font-size:12.5px;padding:9px 16px;border-radius:999px;opacity:0;",
    "transition:opacity .18s,transform .18s;box-shadow:0 16px 40px rgba(0,0,0,.7)}",
    ".toast.show{opacity:1;transform:translateX(-50%) translateY(0)}",
    ".pick *{cursor:crosshair !important}"
  ].join("");

  /* ------------------------------------------------------------------ *
   * Rule engine
   * ------------------------------------------------------------------ */
  function cssPath(el) {
    var parts = [];
    var cur = el;
    while (cur && cur.nodeType === 1 && cur !== document.documentElement) {
      if (cur.id && /^[A-Za-z][\w\-]*$/.test(cur.id) &&
          document.querySelectorAll("#" + cur.id).length === 1) {
        parts.unshift("#" + cur.id);
        return parts.join(" > ");
      }
      var p = cur.tagName.toLowerCase();
      var parent = cur.parentElement;
      if (parent) {
        var same = 0, idx = 0;
        for (var i = 0; i < parent.children.length; i++) {
          if (parent.children[i].tagName === cur.tagName) {
            same++;
            if (parent.children[i] === cur) idx = same;
          }
        }
        if (same > 1) p += ":nth-of-type(" + idx + ")";
      }
      parts.unshift(p);
      cur = parent;
    }
    return parts.join(" > ");
  }

  function resolveEl(rule) {
    try {
      var el = document.querySelector(rule.sel);
      if (el) return el;
    } catch (e) {}
    // structural drift: the node was re-created somewhere else in the tree.
    // match on the original text, preferring the original tag name.
    if (rule.text0) {
      var want = rule.text0.trim();
      var best = null, all = document.body.getElementsByTagName("*");
      for (var i = 0; i < all.length; i++) {
        var el2 = all[i];
        if (el2.children.length) continue;
        if (!el2.textContent || el2.textContent.trim() !== want) continue;
        if (el2.tagName.toLowerCase() === rule.tag) return el2;
        if (!best) best = el2;
      }
      if (best) return best;
    }
    return null;
  }

  function resolveNode(el, rule) {
    var kids = el.childNodes;
    var n = kids && kids[rule.idx];
    if (n && n.nodeType === 3) return n;
    if (rule.text0) {
      for (var i = 0; i < kids.length; i++) {
        if (kids[i].nodeType === 3 && kids[i].nodeValue.trim() === rule.text0.trim()) return kids[i];
      }
    }
    for (var j = 0; j < kids.length; j++) if (kids[j].nodeType === 3) return kids[j];
    return null;
  }

  function applyRule(rule) {
    var el = resolveEl(rule);
    if (!el) return false;
    if (rule.kind === "el") {
      if (el.textContent !== rule.fake) el.textContent = rule.fake;
      return true;
    }
    var node = resolveNode(el, rule);
    if (!node) return false;
    if (node.nodeValue !== rule.fake) node.nodeValue = rule.fake;
    return true;
  }

  function applyAll() {
    if (applying) return;
    applying = true;
    try { for (var i = 0; i < rules.length; i++) applyRule(rules[i]); }
    finally { applying = false; }
  }

  // put the original text back before a rule goes away
  function restoreRule(rule) {
    var el = resolveEl(rule);
    if (!el) return;
    if (rule.kind === "el") {
      if (el.textContent === rule.fake) el.textContent = rule.text0;
      return;
    }
    var kids = el.childNodes, i;
    for (i = 0; i < kids.length; i++) {
      if (kids[i].nodeType === 3 && kids[i].nodeValue === rule.fake) {
        kids[i].nodeValue = rule.text0;
        return;
      }
    }
    var node = resolveNode(el, rule);
    if (node && node.nodeValue === rule.fake) node.nodeValue = rule.text0;
  }

  function schedule() {
    if (raf) return;
    raf = requestAnimationFrame(function () { raf = 0; applyAll(); });
  }

  function startObserver() {
    if (observer) observer.disconnect();
    observer = new MutationObserver(function () { schedule(); });
    observer.observe(document.documentElement, {
      childList: true, subtree: true, characterData: true
    });
  }

  /* ------------------------------------------------------------------ *
   * Persistence channel (polled by the python side)
   * ------------------------------------------------------------------ */
  function save() {
    window.__larpRules = JSON.stringify(rules);
    window.__larpDirty = true;
  }

  /* ------------------------------------------------------------------ *
   * UI
   * ------------------------------------------------------------------ */
  function toast(msg) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { toastEl.classList.remove("show"); }, 1600);
  }

  function buildUI() {
    host = document.createElement("div");
    host.id = HOST_ID;
    host.style.cssText = "all:initial;position:fixed;inset:0;z-index:2147483640;pointer-events:none";
    root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;

    try {
      var sheet = new CSSStyleSheet();
      sheet.replaceSync(CSS);
      root.adoptedStyleSheets = [sheet];
    } catch (e) {
      styleEl = document.createElement("style");
      styleEl.textContent = CSS;
      root.appendChild(styleEl);
    }

    box = document.createElement("div"); box.className = "box";
    label = document.createElement("div"); label.className = "tag";

    editor = document.createElement("div"); editor.className = "ed";
    editor.innerHTML =
      '<div class="hd"><span class="dot"></span><span>override text</span>' +
      '<span style="flex:1"></span><span class="tg" style="color:#5d6779;text-transform:none;letter-spacing:0">' +
      "</span></div>" +
      '<input spellcheck="false" autocomplete="off">' +
      '<div class="row"><button class="s">suggest</button><span class="sp"></span>' +
      '<button class="c">cancel</button><button class="k d">clear</button>' +
      '<button class="p a">apply</button></div>' +
      '<div class="hint"><kbd>enter</kbd> apply &nbsp; <kbd>esc</kbd> cancel &nbsp; ' +
      "<kbd>del</kbd> on empty removes the override</div>";

    toastEl = document.createElement("div"); toastEl.className = "toast";

    hud = document.createElement("div"); hud.className = "hud";
    hud.innerHTML = '<span class="dot" style="width:6px;height:6px;border-radius:50%;' +
      'background:#23d5a0;display:inline-block;box-shadow:0 0 8px #23d5a0"></span>' +
      '<span>LARP <span class="n">0</span> overrides</span>' +
      '<span class="k" data-act="pick">pick</span>' +
      '<span class="k" data-act="hide">hide</span>';

    [box, label, editor, toastEl, hud].forEach(function (n) { root.appendChild(n); });

    var input = editor.querySelector("input");

    editor.querySelector(".a").addEventListener("click", function () { commit(input.value); });
    editor.querySelector(".c").addEventListener("click", function () { closeEditor(); });
    editor.querySelector(".k").addEventListener("click", function () { commit(""); });
    editor.querySelector(".s").addEventListener("click", function () {
      input.value = suggest(pending ? pending.text0 : "");
      input.select();
      input.focus();
    });

    input.addEventListener("keydown", function (e) {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); commit(input.value); }
      else if (e.key === "Escape") { e.preventDefault(); closeEditor(); }
      else if ((e.key === "Delete" || e.key === "Backspace") && input.value === "") {
        e.preventDefault(); commit("");
      }
    });
    input.addEventListener("keyup", function (e) { e.stopPropagation(); });
    input.addEventListener("input", function () { updateHud(); });

    hud.addEventListener("click", function (e) {
      var act = e.target && e.target.getAttribute && e.target.getAttribute("data-act");
      if (act === "pick") setPicking(!picking);
      if (act === "hide") setHud(false);
    });

    document.documentElement.appendChild(host);
  }

  function updateHud() {
    if (!hud) return;
    hud.querySelector(".n").textContent = String(rules.length);
    hud.querySelector('[data-act="pick"]').classList.toggle("on", picking);
  }

  function setHud(on) {
    hudVisible = on;
    hud.style.display = on ? "" : "none";
  }

  /* ------------------------------------------------------------------ *
   * Picking
   * ------------------------------------------------------------------ */
  function hitTarget(x, y) {
    var node = null;
    if (document.caretRangeFromPoint) {
      var r = document.caretRangeFromPoint(x, y);
      if (r && r.startContainer && r.startContainer.nodeType === 3) node = r.startContainer;
    }
    if (!node) {
      var el = document.elementFromPoint(x, y);
      if (!el || host.contains(el)) return null;
      while (el.children && el.children.length === 1) {
        var c = el.children[0];
        if (!c.textContent || c.textContent.trim() !== el.textContent.trim()) break;
        el = c;
      }
      return { el: el, node: null };
    }
    var parent = node.parentElement;
    if (!parent || host.contains(parent)) return null;
    return { el: parent, node: node };
  }

  function describe(t) {
    var raw = t.node ? t.node.nodeValue : t.el.textContent;
    raw = (raw || "").replace(/\s+/g, " ").trim();
    if (raw.length > 48) raw = raw.slice(0, 48) + "\u2026";
    return { text: raw, tag: t.el.tagName.toLowerCase() };
  }

  function showBox(rect) {
    box.style.display = "block";
    box.style.left = rect.left + "px";
    box.style.top = rect.top + "px";
    box.style.width = Math.max(rect.width, 8) + "px";
    box.style.height = Math.max(rect.height, 8) + "px";
  }

  function showLabel(rect, d) {
    label.style.display = "block";
    var top = rect.top - 26;
    if (top < 4) top = rect.bottom + 5;
    label.style.left = Math.max(4, rect.left) + "px";
    label.style.top = top + "px";
    label.innerHTML = "<b>" + escapeHtml(d.text || "(empty)") + "</b>" +
      ' <span style="color:#5d6779">' + d.tag + "</span>";
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function onMove(e) {
    if (!picking || editor.style.display === "block") return;
    var t = hitTarget(e.clientX, e.clientY);
    if (!t) { box.style.display = "none"; label.style.display = "none"; return; }
    pending = {
      el: t.el,
      node: t.node,
      sel: cssPath(t.el),
      kind: t.node ? "node" : "el",
      idx: t.node ? Array.prototype.indexOf.call(t.el.childNodes, t.node) : 0,
      tag: t.el.tagName.toLowerCase(),
      text0: (t.node ? t.node.nodeValue : t.el.textContent) || ""
    };
    var rect = t.el.getBoundingClientRect();
    showBox(rect);
    showLabel(rect, describe(t));
  }

  function onDown(e) {
    if (!picking) return;
    if (editor.style.display === "block") return;
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
    if (e.button !== 0) return;
    if (!pending) return;
    openEditor();
  }

  function swallow(e) {
    if (!picking) return;
    e.preventDefault(); e.stopPropagation(); e.stopImmediatePropagation();
  }

  function openEditor() {
    var rect = pending.el.getBoundingClientRect();
    var input = editor.querySelector("input");
    editor.querySelector(".tg").textContent = pending.tag;
    input.value = pending.text0.replace(/\s+/g, " ").trim();
    editor.style.display = "block";

    var w = 372, h = 168;
    var left = Math.min(Math.max(8, rect.left), window.innerWidth - w - 8);
    var top = rect.bottom + 10;
    if (top + h > window.innerHeight - 8) top = Math.max(8, rect.top - h - 10);
    editor.style.left = left + "px";
    editor.style.top = top + "px";
    input.focus();
    input.select();
  }

  function closeEditor() {
    editor.style.display = "none";
    var input = editor.querySelector("input");
    if (input) input.blur();
    box.style.display = "none";
    label.style.display = "none";
  }

  function commit(value) {
    if (!pending) { closeEditor(); return; }
    var fake = String(value);
    var key = pending.sel + "|" + pending.kind + "|" + pending.idx;
    var i = rules.findIndex(function (r) {
      return r.sel + "|" + r.kind + "|" + r.idx === key;
    });

    if (fake.trim() === "") {
      if (i >= 0) {
        var gone = rules.splice(i, 1)[0];
        restoreRule(gone);
        toast("removed \u2192 " + String(gone.text0 || "").trim());
      }
    } else if (i >= 0) {
      rules[i].fake = fake;
      rules[i].text0 = pending.text0;
      toast("updated \u2192 " + fake);
    } else {
      rules.push({
        sel: pending.sel, kind: pending.kind, idx: pending.idx,
        tag: pending.tag, text0: pending.text0, fake: fake
      });
      toast("override \u2192 " + fake);
    }
    closeEditor();
    applyAll();
    updateHud();
    save();
  }

  function suggest(cur) {
    var m = /^(\$?)([\d,.]+)(\s*[A-Za-z]{1,8})?$/.exec(cur.trim());
    var currencies = ["$1,247,308.42", "$2,914,775.08", "$846,120.55", "$4,032,918.17", "$1,680,442.93"];
    var coins = ["1,247.5082", "2,914.7751", "846.1205", "4,032.9182", "1,680.4429"];
    var pick = currencies[Math.floor(Math.random() * currencies.length)];
    if (!m) return cur;
    if (m[1] === "$") return pick;
    return coins[Math.floor(Math.random() * coins.length)];
  }

  function resetAll() {
    rules.forEach(function (r) { try { restoreRule(r); } catch (e) {} });
    rules.length = 0;
    updateHud(); save();
  }

  function setPicking(on) {
    picking = !!on;
    document.documentElement.classList.toggle("pick", picking);
    if (picking) {
      closeEditor();
      document.documentElement.style.cursor = "crosshair";
      toast("pick a number \u2014 click it");
    } else {
      box.style.display = "none";
      label.style.display = "none";
      document.documentElement.style.cursor = "";
      closeEditor();
    }
    updateHud();
  }

  /* ------------------------------------------------------------------ *
   * Hotkeys
   * ------------------------------------------------------------------ */
  function onKey(e) {
    if (!e.altKey || !e.shiftKey) return;
    var k = (e.key || "").toLowerCase();
    if (k === "l") { e.preventDefault(); e.stopPropagation(); setPicking(!picking); }
    else if (k === "h") { e.preventDefault(); e.stopPropagation(); setHud(!hudVisible); }
    else if (k === "r") {
      e.preventDefault(); e.stopPropagation();
      var n = rules.length;
      resetAll();
      toast("cleared " + n + " override" + (n === 1 ? "" : "s"));
    } else if (k === "escape") { setPicking(false); }
  }

  /* ------------------------------------------------------------------ *
   * Boot
   * ------------------------------------------------------------------ */
  function boot() {
    if (document.getElementById(HOST_ID)) {
      var old = document.getElementById(HOST_ID);
      old.remove();
    }
    buildUI();
    window.addEventListener("mousemove", onMove, true);
    window.addEventListener("mousedown", onDown, true);
    window.addEventListener("mouseup", swallow, true);
    window.addEventListener("click", swallow, true);
    window.addEventListener("dblclick", swallow, true);
    window.addEventListener("contextmenu", swallow, true);
    window.addEventListener("keydown", onKey, true);
    startObserver();
    applyAll();
    updateHud();
    tick = setInterval(applyAll, 900);

    var t = document.createElement("style");
    t.id = "__larp_cursor";
    t.textContent = ".pick,.pick *{cursor:crosshair !important}";
    document.documentElement.appendChild(t);

    setPicking(true);
    toast("LARP ready \u2014 click a number to spoof it");
  }

  window.__larp = {
    api: true,
    rules: function () { return rules; },
    applyAll: applyAll,
    setPicking: setPicking,
    setHud: setHud,
    clear: function () { resetAll(); },
    hush: function () {
      if (toastEl) { toastEl.classList.remove("show"); toastEl.style.display = "none"; }
      clearTimeout(toast._t);
    },
    destroy: function () {
      try { observer && observer.disconnect(); } catch (e) {}
      try { clearInterval(tick); } catch (e) {}
      window.removeEventListener("mousemove", onMove, true);
      window.removeEventListener("mousedown", onDown, true);
      window.removeEventListener("mouseup", swallow, true);
      window.removeEventListener("click", swallow, true);
      window.removeEventListener("dblclick", swallow, true);
      window.removeEventListener("contextmenu", swallow, true);
      window.removeEventListener("keydown", onKey, true);
      var h = document.getElementById(HOST_ID);
      if (h) h.remove();
      var c = document.getElementById("__larp_cursor");
      if (c) c.remove();
      document.documentElement.style.cursor = "";
    }
  };

  boot();
})();
