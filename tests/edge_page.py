"""The page (index.html with the browser preview's made-up data) run in Edge or Chrome, headless, for what node's
stand-ins can't show: which element is kept, where things are scrolled to, the focus, marks in the text. ``run`` adds a
script at the page's end and gives back what it put in ``out``. No window, no network, a profile of its own. Frames
hardly come in this mode: a timer stands in for them, and motion is reduced (a smooth scroll would never end)."""

import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n, search
from studia.export import find_browser

WEB = Path(i18n.__file__).parent / "web"

SCRIPT = """
<pre id="edge-out"></pre>
<script>
window.requestAnimationFrame = (f) => setTimeout(() => f(performance.now()), 16);
window.cancelAnimationFrame = clearTimeout;
window.addEventListener("load", async () => {
  const St = Studia, S = St.S, A = St.A, M = St.Mock, out = {}, $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
  const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
  const until = async (f, ms = 8000) => { for (const t0 = Date.now(); Date.now() - t0 < ms; await tick(20)) if (f()) return true; throw new Error("never: " + f); };
  const act = (name, data) => { const el = document.createElement("button"); Object.assign(el.dataset, data || {}); el.dataset.act = name; return A[name](el, { preventDefault() {}, stopPropagation() {} }); };
  const key = (k, o = {}) => (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));
  try {
    await until(() => S.mode === "app" && $("#nav") && !S.sync.running && S.system.ai && S.system.ai.available);
    Match.load(%(rules)s);
%(body)s
  } catch (e) { out.error = String(e && e.stack || e); }
  document.getElementById("edge-out").textContent = JSON.stringify(out);
  document.title = "done";
});
</script>
"""

browser = pytest.mark.skipif(not find_browser(), reason="no Edge or Chrome here")

# ``today``: the page's clock set to that local time (and running on from it) before any of its scripts, for what the
# preview's made-up term puts relative to today (this week is week 7, the quiz four days ahead, the midterm next week:
# from Thursday on the quiz falls after the midterm's Monday)
CLOCK = """<script>(() => {
  const Real = Date, shift = Real.parse(%(at)s) - Real.now();
  class Clock extends Real { constructor(...a) { if (a.length) super(...a); else super(Real.now() + shift); } static now() { return Real.now() + shift; } }
  window.Date = Clock;
})();</script>"""


# STUDIA_TEST_WIDE_FONT=1: every element in Verdana, wider than Linux's DejaVu Sans and Windows' Segoe UI, for a test
# of where text breaks that holds whatever font the runner has (Ubuntu's runners failed what Windows passed)
WIDE_FONT = "<style>*, *::before, *::after { font-family: Verdana, 'DejaVu Sans', sans-serif !important; }</style>"


def run(tmp_path, body, size="1280,800", budget=40000, today=None):
    page = (WEB / "index.html").read_text(encoding="utf-8")
    clock = CLOCK % {"at": json.dumps(today)} if today else ""
    if os.environ.get("STUDIA_TEST_WIDE_FONT") == "1":
        page = page.replace("</head>", WIDE_FONT + "</head>", 1)
    page = page.replace("<head>", f'<head>\n<base href="{WEB.as_uri()}/">{clock}', 1)
    page = page.replace("</body>", SCRIPT % {"rules": json.dumps(search.rules()), "body": body} + "</body>", 1)
    file = tmp_path / "page.html"
    file.write_text(page, encoding="utf-8")
    profile = tmp_path / "profile"
    try:
        r = subprocess.run([find_browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--no-sandbox", "--lang=en-US", "--allow-file-access-from-files",
                            "--disable-background-networking", "--force-prefers-reduced-motion", f"--window-size={size}", f"--user-data-dir={profile}",
                            f"--virtual-time-budget={budget}", "--dump-dom", file.as_uri()], capture_output=True, timeout=120)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    dom = r.stdout.decode("utf-8", "replace")
    m = re.search(r'<pre id="edge-out">(.*?)</pre>', dom, re.S)
    assert m and m.group(1).strip(), dom[-2000:] + r.stderr.decode("utf-8", "replace")[-2000:]
    out = json.loads(html.unescape(m.group(1)))
    assert "error" not in out, out
    return out
