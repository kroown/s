import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import larp

t = [x for x in larp.http_json(9333, "/json/list")
     if x.get("type") == "page" and "unlock.html" in str(x.get("url", ""))][0]
c = larp.CDP(t["webSocketDebuggerUrl"])

probe = r"""
(function(){
  var h = document.getElementById('__larp_host');
  if (!h) return JSON.stringify({err:'no host'});
  var r = h.shadowRoot;
  var hud = r.querySelector('.hud');
  var ed  = r.querySelector('.ed');
  var out = {
    adopted: r.adoptedStyleSheets ? r.adoptedStyleSheets.length : 'n/a',
    styleTags: r.querySelectorAll('style').length,
    hostPos: getComputedStyle(h).position,
    hudPos: getComputedStyle(hud).position,
    hudBg: getComputedStyle(hud).backgroundColor,
    edPos: getComputedStyle(ed).position,
    hostRect: h.getBoundingClientRect().toJSON(),
    hostPE: getComputedStyle(h).pointerEvents,
    sheetRules: r.adoptedStyleSheets && r.adoptedStyleSheets[0]
        ? r.adoptedStyleSheets[0].cssRules.length : -1
  };
  // can we set an inline property at all?
  ed.style.setProperty('outline','2px solid red');
  out.inlineProp = getComputedStyle(ed).outline;
  h.style.cssText = 'position:fixed;inset:0;pointer-events:none';
  out.afterCssTextPos = getComputedStyle(h).position;
  return JSON.stringify(out);
})()
"""
print(json.dumps(json.loads(c.js(probe)), indent=2))

print("\nelementFromPoint at hud centre:")
print(c.js("""(function(){
  var h=document.getElementById('__larp_host');
  var b=h.shadowRoot.querySelector('.hud').getBoundingClientRect();
  var el=document.elementFromPoint(b.left+b.width/2, b.top+b.height/2);
  return JSON.stringify({hit: el && el.tagName, inHost: h.contains(el),
    text: el ? (el.textContent||'').slice(0,40) : null});
})()"""))

print("\ncaret at x=350,y=367:")
print(c.js("""(function(){
  var r=document.caretRangeFromPoint(350,367);
  if(!r) return 'null range';
  return JSON.stringify({type:r.startContainer.nodeType,
     txt:(r.startContainer.nodeValue||'').slice(0,30),
     parent:r.startContainer.parentElement && r.startContainer.parentElement.tagName});
})()"""))
c.close()
