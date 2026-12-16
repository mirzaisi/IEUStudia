"""The README's pictures, made from the browser preview (src/studia/web/index.html with its made-up data) in Edge
without a window. Only the YouTube thumbnails in Videos come from the internet. No account, nothing of yours is read.

    uv run --no-project --with playwright --with pillow python scripts/readme_shots.py
    uv run --no-project --with playwright --with pillow python scripts/readme_shots.py --only home,ask
    uv run --no-project --with playwright --with pillow python scripts/readme_shots.py --gif     also docs/demo.gif

Writes docs/screenshots/<name>.png: English, light theme, a 1280x800 window at 2x (2560x1600), made smaller with
Pillow (256 colours) when it is installed. Each picture is checked before it is saved: the made-up student only
("Test Student"), no card for the maker's other app, no "Loading", no script errors. A failed check stops the run.

Run it again after the interface changes, then look at every picture before committing them."""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "src" / "studia" / "web"
OUT = ROOT / "docs" / "screenshots"
W, H = 1280, 800

# English, light; the maker's other app hidden (it never goes in the README)
INIT = """
(() => {
  try {
    localStorage.setItem('studia-lang', 'en'); localStorage.setItem('studia-theme', 'light');
    localStorage.setItem('studia-sq-hide', String(Date.now() + 365 * 864e5));
  } catch (e) {}
  const hide = () => { const st = document.createElement('style'); st.textContent = '.sq { display: none !important; }'; document.head.appendChild(st); };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', hide); else hide();
})();
"""

# what must never be in a picture: the maker's other app, a half-loaded page, a real-looking student
CHECK = """() => {
  const t = document.body.innerText, bad = ['Loading'].filter((x) => t.includes(x));
  if ([...document.querySelectorAll('.sq')].some((e) => e.checkVisibility())) bad.push("the maker's other app");
  for (const m of t.match(/\\b20\\d{9}\\b/g) || []) if (m !== '20230000000') bad.push('student number ' + m);
  const who = document.querySelector('#nav') ? document.body.innerText.includes('Test Student') : true;
  if (!who) bad.push('not the made-up student');
  return bad;
}"""


class Page:
    """One fresh preview page, so no picture depends on what an earlier one clicked."""

    def __init__(self, browser, scale: float, hash_: str = ""):
        self.ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=scale, locale="en-GB",
                                       reduced_motion="reduce")
        self.ctx.add_init_script(INIT)
        self.g = self.ctx.new_page()
        self.g.set_default_timeout(90_000)
        self.errors: list[str] = []
        self.g.on("pageerror", lambda e: self.errors.append(str(e)))
        self.g.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        self.g.goto((WEB / "index.html").as_uri() + (f"#{hash_}" if hash_ else ""), wait_until="domcontentloaded",
                    timeout=120_000)
        self.g.wait_for_selector("[data-act=su-accept]" if hash_ == "setup" else "#nav .nav-item")
        self.wait(1200)

    def wait(self, ms: int) -> None:
        self.g.wait_for_timeout(ms)

    def click(self, sel: str, nth: int = 0, after: int = 900) -> None:
        self.g.locator(sel).nth(nth).click()
        self.wait(after)

    def go(self, view: str) -> None:
        self.click(f"#nav [data-view={view}]", after=1200)

    def top(self) -> None:
        """Every scrolled part of the page back to its top, and the pointer away from any tooltip."""
        self.g.evaluate("""() => { for (const e of document.querySelectorAll('main, main *'))
          if (e.scrollHeight > e.clientHeight + 5 && getComputedStyle(e).overflowY !== 'visible') e.scrollTop = 0; }""")
        self.g.mouse.move(W - 4, H - 4)
        self.wait(600)

    def png(self, clip: dict | None = None) -> bytes:
        bad = self.g.evaluate(CHECK) + self.errors
        if bad:
            raise SystemExit(f"Not saved, the page shows or logged: {bad}")
        return self.g.screenshot(clip=clip) if clip else self.g.screenshot()

    def close(self) -> None:
        self.ctx.close()


def save(png: bytes, name: str, out: Path) -> Path:
    """The picture as a small PNG: 256 colours when Pillow is there (the app's flat colours survive it)."""
    path = out / f"{name}.png"
    try:
        from PIL import Image
    except ImportError:
        path.write_bytes(png)
    else:
        im = Image.open(io.BytesIO(png)).convert("RGB")
        im.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(path, optimize=True)
    print(f"{path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}  {path.stat().st_size // 1024} KB")
    return path


# ------------------------------------------------------------------ the pictures, by name


def home(p: Page) -> bytes:
    p.top()
    return p.png()


def ask(p: Page) -> bytes:
    """Ask, asked to make something: it starts at once, with Change and Stop."""
    p.go("chat")
    p.click("#chat-input", after=300)
    p.g.keyboard.type("Make a video plan for Quiz 3")
    p.g.keyboard.press("Enter")
    p.g.get_by_text("Being made").first.wait_for(state="visible")
    p.g.mouse.move(W - 4, H - 4)
    p.wait(1200)
    return p.png()


def exam(p: Page) -> bytes:
    p.click("main [data-act=ready-open]", after=1800)
    p.top()
    return p.png()


def make(p: Page) -> bytes:
    """The Make window, opened from the exam's page: set to that exam and its weeks."""
    p.click("main [data-act=ready-open]", after=1800)
    p.click("main [data-act=pg-make][data-kind=videos]", after=1500)
    p.g.mouse.move(W - 4, H - 4)
    p.wait(500)
    return p.png()


def course(p: Page) -> bytes:
    p.click("#nav [data-view=course]", nth=2, after=2000)      # the third course: MATH 240, with Quiz 3 coming
    p.top()
    return p.png()


def transcript(p: Page) -> bytes:
    """A transcribed lecture (Home's New this week: Read), scrolled so its first part's header is on top, with the slide
    from the screen recording above the text."""
    p.click("main [data-act=open-day]", after=2000)
    p.top()
    # the preview's made-up slide title has an em dash in it ("Bayes' theorem, dash, slide 1"): none in the README's pictures
    p.g.evaluate("""() => { for (const i of document.querySelectorAll('main img'))
      if (i.src.includes('%E2%80%94')) i.src = i.src.replace('theorem%20%E2%80%94%20slide', 'theorem%3A%20slide'); }""")
    head = p.g.evaluate_handle("""() => [...document.querySelectorAll('main *')].find((e) =>
      e.childElementCount === 0 && e.textContent.trim() === 'Part 1' && !e.closest('a, button'))""").as_element()
    if head is None:
        raise SystemExit("Not saved: the lecture's 'Part 1' header wasn't found")
    head.evaluate("(e) => e.scrollIntoView({block: 'start'})")
    # (the scrolled pane's top sits under the page's bar: bring the header back below it)
    p.g.evaluate("""() => { for (const e of document.querySelectorAll('main, main *'))
      if (e.scrollHeight > e.clientHeight + 5 && getComputedStyle(e).overflowY !== 'visible' && e.scrollTop > 0) e.scrollTop -= 24; }""")
    p.g.mouse.move(W - 4, H - 4)
    p.wait(800)
    return p.png()


def videos(p: Page) -> bytes:
    # Home's Carry on: Videos for Quiz 3 (found by its words: the list's order follows what can be carried on)
    p.g.locator("main [data-act=plan-open]", has_text="Videos for Quiz 3").first.click()
    p.wait(2500)
    p.top()
    # the preview draws its own thumbnails (made-up channels); a real plan's come from YouTube, so wait for every
    # picture in sight (the lazy ones further down never load)
    p.g.wait_for_function("""() => [...document.querySelectorAll('main img')]
      .filter((i) => i.getBoundingClientRect().top < innerHeight).every((i) => i.complete && i.naturalWidth > 0)""",
                          timeout=30_000)
    return p.png()


def setup_ai(p: Page) -> bytes:
    """The first start's AI step with ChatGPT picked: its checklist, cut out."""
    p.click("[data-act=su-accept]")
    for _ in range(10):
        if p.g.locator(".su-ai").count():
            break
        p.click("[data-act=su-next]", after=1200)
    p.click("[data-act=su-ai][data-id=chatgpt]", after=1200)
    p.g.mouse.move(5, H - 10)
    r = p.g.locator(".su-ai.on").bounding_box()
    pad = 12
    return p.png({"x": r["x"] - pad, "y": r["y"] - pad, "width": r["width"] + 2 * pad, "height": r["height"] + 2 * pad})


SHOTS = {"home": (home, ""), "ask": (ask, ""), "make": (make, ""), "exam": (exam, ""), "course": (course, ""),
         "transcript": (transcript, ""), "videos": (videos, ""), "setup-ai": (setup_ai, "setup")}


# ------------------------------------------------------------------ docs/demo.gif: a short walk with a drawn pointer

GW, GH = 880, 550
CURSOR = """
(() => { if (document.getElementById('__cur')) return; const d = document.createElement('div'); d.id = '__cur';
  d.style.cssText = 'position:fixed;left:900px;top:600px;width:26px;height:26px;z-index:2147483647;pointer-events:none';
  d.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2 L4 19 L8.5 14.8 L11.6 21.5 L14.4 20.3 L11.3 13.7 L17.5 13.4 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  const r = document.createElement('div'); r.id = '__ring';
  r.style.cssText = 'position:fixed;width:34px;height:34px;margin:-17px 0 0 -17px;border-radius:50%;background:rgba(17,17,17,.18);z-index:2147483646;pointer-events:none;display:none';
  document.body.append(d, r); })()
"""


def demo_gif(browser, out: Path) -> None:
    """Home, the Quiz 3 page, Make videos, then Ask "Make a video plan for Quiz 3", which starts it."""
    from PIL import Image

    p = Page(browser, 1)
    frames: list[tuple[Image.Image, int]] = []
    pos = [900.0, 600.0]

    def grab(ms: int) -> None:
        p.png()                                                   # (the same checks as the pictures)
        im = Image.open(io.BytesIO(p.g.screenshot())).convert("RGB").resize((GW, GH), Image.LANCZOS)
        frames.append((im, ms))

    def pointer(x: float, y: float, ring: bool = False) -> None:
        pos[:] = [x, y]
        p.g.evaluate(CURSOR)
        p.g.evaluate("""([x, y, ring]) => { const d = document.getElementById('__cur'); d.style.left = (x - 4) + 'px'; d.style.top = (y - 2) + 'px';
          const r = document.getElementById('__ring'); r.style.display = ring ? 'block' : 'none'; r.style.left = x + 'px'; r.style.top = y + 'px'; }""", [x, y, ring])

    def move(sel: str, nth: int = 0, steps: int = 7) -> tuple[float, float]:
        box = p.g.locator(sel).nth(nth).bounding_box()
        tx, ty = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        sx, sy = pos
        for i in range(1, steps + 1):
            k = i / steps
            k = k * k * (3 - 2 * k)
            pointer(sx + (tx - sx) * k, sy + (ty - sy) * k)
            grab(45)
        return tx, ty

    def press(sel: str, nth: int = 0) -> None:
        x, y = move(sel, nth)
        grab(250)
        pointer(x, y, ring=True)
        grab(160)
        p.g.locator(sel).nth(nth).click()
        pointer(x, y)

    p.top()
    pointer(900, 600)
    grab(2300)                                                    # Home
    press("main [data-act=ready-open]")
    p.wait(1200)
    p.top()
    grab(2200)                                                    # the quiz's page
    press("main [data-act=pg-make][data-kind=videos]")
    p.wait(1200)
    grab(1400)
    move("#overlay [data-act=mk-go]")
    grab(1400)                                                    # the Make window, set to Quiz 3
    p.g.keyboard.press("Escape")
    p.wait(600)
    grab(300)
    press("#nav [data-view=chat]")
    p.wait(1200)
    grab(1300)                                                    # Ask
    press("#chat-input")
    msg = "Make a video plan for Quiz 3"
    for i in range(0, len(msg), 2):
        p.g.keyboard.type(msg[i:i + 2])
        grab(55)
    grab(600)
    p.g.keyboard.press("Enter")
    pointer(1150, 330)
    p.g.get_by_text("Being made").first.wait_for(state="visible")
    p.wait(600)
    grab(3200)                                                    # it starts, with Change and Stop
    p.close()

    # one palette for every frame and no dithering, so what doesn't change stays the same and the GIF stores only changes
    sample = Image.new("RGB", (GW, GH * 4))
    for i, k in enumerate((0, len(frames) // 3, 2 * len(frames) // 3, len(frames) - 1)):
        sample.paste(frames[k][0], (0, GH * i))
    pal = sample.quantize(colors=255, method=Image.Quantize.MEDIANCUT)
    qs = [im.quantize(palette=pal, dither=Image.Dither.NONE) for im, _ in frames]
    path = out.parent / "demo.gif" if out == OUT else out / "demo.gif"
    qs[0].save(path, save_all=True, append_images=qs[1:], duration=[ms for _, ms in frames], loop=0, optimize=True,
               disposal=1)
    print(f"{path}  {len(frames)} frames, {sum(ms for _, ms in frames) / 1000:.0f} s, {path.stat().st_size // 1024} KB")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", help="comma-separated names: " + ", ".join(SHOTS))
    ap.add_argument("--gif", action="store_true", help="also docs/demo.gif (needs Pillow)")
    ap.add_argument("--out", type=Path, default=OUT, help="folder for the pictures (default docs/screenshots)")
    ap.add_argument("--scale", type=float, default=2, help="pixels per CSS pixel (default 2)")
    a = ap.parse_args()
    names = [n.strip() for n in a.only.split(",")] if a.only else list(SHOTS)
    unknown = [n for n in names if n not in SHOTS]
    if unknown:
        ap.error(f"unknown picture(s): {', '.join(unknown)}")
    a.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        # no GPU: a busy PC's software renderer made the page stall; the pictures look the same
        browser = pw.chromium.launch(channel="msedge", args=["--disable-gpu"])
        try:
            for name in names:
                fn, hash_ = SHOTS[name]
                page = Page(browser, a.scale, hash_)
                try:
                    save(fn(page), name, a.out)
                finally:
                    page.close()
            if a.gif:
                demo_gif(browser, a.out)
        finally:
            browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
