"""Dump the app's own skill tooltips as plain text, for comparing with in-game screenshots.

python tools/tip_dump.py [out.json] [--rank 0]
Serves the app (../tools/app/_serve.py, in memory) with app.js patched to expose buildTooltipHTML, renders every named
node of every mastery at the given rank (0 = the game's 'Next Level: 1' view) in headless Chrome / Edge, and writes
{mastery: [{name, x, y, requires, lines: [...]}]} (one entry per text line, tags stripped).
"""
import argparse, html, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(APP, "..", "tools", "app"))
from _serve import serve  # noqa: E402
from flow import BROWSERS  # noqa: E402

DUMP = """<pre id="tip-out"></pre>
<script>
addEventListener('load', () => setTimeout(() => {
  const out = {}, R = %(rank)d;
  try {
    const T = window.__TIP;
    for (const [cid, c] of Object.entries(T.ST.classes)) {
      out[c.name] = c.nodes.filter((n) => n.name).map((n) => {
        const d = document.createElement('div');
        d.innerHTML = T.tip(n, cid, R, true);
        d.querySelectorAll('li, div, h1, h2, h3, h4, p, br').forEach((e) => e.insertAdjacentText('afterend', '\\n'));
        const lines = d.textContent.split('\\n').map((s) => s.replace(/\\s+/g, ' ').trim()).filter(Boolean);
        return {name: n.name, x: n.x, y: n.y, tier: n.tier, requires: n.requires || null, skill: n.skill, lines};
      });
    }
  } catch (e) { out.error = String(e && e.stack || e); }
  document.getElementById('tip-out').textContent = 'TIP_RESULT' + JSON.stringify(out) + 'TIP_END';
}, 300));
</script>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", nargs="?", default=None)
    ap.add_argument("--rank", type=int, default=0)
    a = ap.parse_args()
    src = open(os.path.join(APP, "app.js"), encoding="utf-8").read()
    i = src.rstrip().rfind("})();")
    if i < 0: sys.exit("tip_dump: app.js closing '})();' not found")
    patched = src[:i] + "window.__TIP = {tip: buildTooltipHTML, ST};\n" + src[i:]
    browser = next((b for b in BROWSERS if os.path.exists(b)), None)
    if not browser: sys.exit("no Chrome / Edge found")
    # the real page, its app.js swapped for the patched copy and the dump script appended; analytics beacon dropped
    page = open(os.path.join(APP, "index.html"), encoding="utf-8").read()
    page = re.sub(r'src="app\.js[^"]*"', 'src="_tip_app.js"', page)
    page = re.sub(r"<script[^>]*cloudflareinsights[^>]*></script>", "", page)
    page = page.replace("</body>", DUMP % dict(rank=a.rank) + "</body>")
    srv = serve(APP, {"/_tip.html": page, "/_tip_app.js": patched})
    try:
        r = subprocess.run([browser, "--headless=new", "--disable-gpu", "--virtual-time-budget=15000", "--dump-dom",
                            f"http://127.0.0.1:{srv.server_address[1]}/_tip.html"],
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
    finally:
        srv.shutdown()
    m = re.search(r"TIP_RESULT(.*?)TIP_END", r.stdout or "", re.S)
    if not m: sys.exit("tip_dump: no result")
    res = json.loads(html.unescape(m.group(1)))
    if "error" in res: sys.exit("tip_dump: " + res["error"])
    txt = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt)
        print(f"wrote {sum(len(v) for v in res.values())} tooltips over {len(res)} masteries to {a.out}")
    else:
        print(txt)


if __name__ == "__main__":
    main()
