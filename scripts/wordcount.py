"""How many words each screen shows: the page (src/studia/web/index.html) with its browser preview's made-up data, in
English and Turkish, opened in Edge or Chrome without a window. No network, no account, nothing of yours is read.

    python scripts/wordcount.py              each screen's words in both languages; fails when one is over its target
    python scripts/wordcount.py --json       the same as JSON
    python scripts/wordcount.py --text DIR   also writes what each screen says to DIR/<lang>-<screen>.txt

A screen's words are the visible words of the page beside the sidebar (or of the dialog on top), all of it, also what
is scrolled out of view; a Settings section's are its card's. The targets below are the counts of 5.0's first look
(December 2026), rounded up to the next 10: a change that adds words to a screen has to take as many away somewhere
on it, and a screen made shorter lowers its target. (Home, My study and the course's Study tab count the preview's
made-up flashcards and quizzes too.)"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "src" / "studia" / "web"
LOCALES = WEB.parent / "locales"

# the most words a screen may show (the larger of English and Turkish is checked against it)
# (set again when the 5.0 tracks were merged: Ask's empty chat, the Make window's kinds, My study and each Settings
# section with its Advanced folded take the place of the old chat page, dialogs, Study plans, Practice and cards)
# (Home 200 → 240 with the approved preview's Home: the next exam's four parts and its next step, Carry on, and the
# lecturer's name on each course card; less a section said only where a course has several)
# (after the look review, 14 Dec: the made-up term now reaches today, as a real one does in term time, so each Home
# course card says this week's topic (+24) and Coming up has the Calendar's Lab 3 and the midterm (+14), and the
# course's current week is open (course-weeks +37); preview d's parts: the exam page's four parts with their counts
# (+14, less 6 on its day line), the course page's IEULearn % and the next quiz's Get ready (+4 on each course tab),
# Home's This week button (+2). Home 240 → 280, exam 100 → 110, course tabs +10 to +20)
# course-practice: 150 -> 240 (rs-lecture) because the made-up data now has 3 missed questions and 2 weak spots to show;
# the page's own words went down (142 -> 136 on the old data)
# (dialogs, 14 Dec: Get lectures ready and Export for AI chat counted for the first time, their Change and Options folded)
# (look sweep, 14 Dec: shorter model, AI and background lines, the Study tab's ⋯ menus, the quiz start without its AI
# line, the old plan dialog's one-line kinds: setup-speech 160 -> 130, setup-background 140 -> 110, setup-ai 220 -> 190,
# settings-tx 140 -> 120, course-practice 240 -> 210, quiz-start 60 -> 50, dialog-video-plan 240 -> 190)
# (round 2, 14 Dec: the owner put the contact card back in About's main part, settings-about 50 -> 60; the old plan
# dialog is gone, and "plan" is a video plan's page, as it was meant to be)
# (round 2 merged, 14 Dec: the next quiz's button says "Open Quiz 3", not "Get ready": course-practice 210 -> 211)
# (made-up lecturer names, 14 Dec: MATH 250's lecturer is "Dr. Ece Kaya", one word more than before: home 280 -> 281)
# (round 4, 15 Dec: the owner wants the maker's other app's line in About's main part again, not folded under
# Advanced: settings-about 60 -> 78)
# (round 4, 15 Dec, owner's request: the course page shows Transcribe missing lectures beside its lecture count, and a
# week its Transcribe week: course-weeks 230 -> 232, course-overview 320 -> 321, course-practice 211 -> 214)
# (round 4 merged, 15 Dec: Make's Cards shows its weeks' topics where a blank gap was, as the cheatsheet does: make-cards 60 -> 64)
# (live test, 15 Dec: Carry on lists only what you can carry on with, so the made-up cheatsheet still being written
# ("Writing the formulas", 7 words) gives its place to the finished short study guide (12 words): home 281 -> 286)
# (round 6, 15 Dec, owner's request for a nicer study window: Show the answer says its key, Space: flashcard 30 -> 31)
# (w-chat, 18 Dec, owner's request for a memory the student can see and edit: Settings -> Chat memory is new; its first
# count with the preview's three made-up notes and the Add box: settings-memory 75)
# (d51-finals, 20 Dec, the owner's finals list: the course page's Grading card has "What do I need on the final?",
# seven words: course-overview 321 -> 328. Home's Finals and the streak show only in the finals fortnight and from the
# first study day, so the preview's term counts neither)
# (d51-practice, 20 Dec, the finals plan's F4: a card asks "How sure are you?" with Sure / Not sure / Guessing before
# its answer shows, 7 words: flashcard 31 -> 39; the Study tab's Mixed practice and the quiz start's Timed exam fit)
# (5.1 plain words, 20 Dec: About's Logs button became Report a problem, a short report to send instead of a folder
# of log files: settings-about 78 -> 80)
# (d52, 21 Dec, the owner's decision to bring IEULearn's grades and progress in: the Grading card says "IEULearn 2 of
# 4 graded, 6 of 15 items opened" from IEULearn's own tabs, 10 words: course-overview 328 -> 338)
# (5.3: every Transcribe button says how long it takes on this PC, "4–10 min", two words each:
# the course's Transcribe missing lectures on every course tab, Transcribe week and the All lectures rows' Transcribe:
# course-overview 338 -> 340, course-weeks 232 -> 236, course-lectures 160 -> 164; and Home's cover has a Transcribe
# button of its own with that time beside it, "Transcribe 1 lecture" and "About 2–5 min on this PC", where "Next:
# transcribe 1 lecture" was: home 286 -> 292)
TARGETS = {
    "calendar": 160, "chat": 100, "course-alerts": 340, "course-announcements": 340, "course-lectures": 164,
    "course-materials": 230, "course-overview": 340, "course-practice": 214, "course-weeks": 236,
    "dialog-export": 60, "dialog-quick-videos": 40, "dialog-ready": 70, "digest": 110, "exam": 110,
    "flashcard": 39, "home": 292, "lecture": 310, "make-cards": 64,
    "make-guide": 70, "make-quiz": 70, "make-sheet": 70, "make-videos": 70, "new": 140, "plan": 220, "quiz-start": 50, "search": 90,
    "settings-about": 80, "settings-account": 40, "settings-ai": 50, "settings-files": 40, "settings-general": 60,
    "settings-look": 30, "settings-memory": 75, "settings-notify": 40, "settings-study": 30, "settings-tx": 120, "study": 120,
    # the screens before the app (pv-entry, 14 Dec; their first count, after their leads were cut to one line). The
    # welcome step is mostly "Before you start", kept whole on purpose; the AI step lists every kind of AI with its steps
    # (setup-speech 150 -> 160, merge check: its made-up models now carry the app's own descriptions, a little longer)
    # (setup-welcome 250 -> 260, 5.0 release: on Linux and macOS its words for running from source are a few more)
    # (5.3, the owner's decision of 22 Dec: the notice says the anonymous counts now include the kind of graphics, its
    # maker and whether it can transcribe, 11 words more; a notice of what is sent says all of it. Windows 260, macOS
    # 263, Linux 264: setup-welcome 260 -> 265; d53-ui-c: "and, once a month," as Settings and the note after an
    # update say it, 3 words more, Linux 267: 265 -> 268)
    "signin": 100, "setup-welcome": 268, "setup-pc": 60, "setup-speech": 130, "setup-ai": 190, "setup-background": 110,
    "setup-download": 60, "setup-signin": 50,
}

# the screens, as the page's own functions open them (St = window.Studia; act() presses a button with these data-*)
TOUR = r"""
const CID = "17933";
const screens = [
  ["home", () => St.go({ name: "home" })],
  ["new", () => St.go({ name: "new" })],
  ...["weeks", "alerts", "overview", "lectures", "materials", "announcements", "practice"].map((tab) =>
    ["course-" + tab, () => St.go({ name: "course", courseId: CID, tab })]),
  ["lecture", () => { const d = S.courses.flatMap((c) => c.days || []).find((x) => x.any_done); act("open-day", { day: d.day_key }); }],
  ["chat", () => St.go({ name: "chat" })],
  ["study", () => St.go({ name: "study" })],
  // a video plan's page (plans.js's made-up plan; My study's first item is a cheatsheet)
  ["plan", () => St.go({ name: "plan", planId: "pl1" })],
  ["digest", () => St.go({ name: "digest" })],
  ["search", () => St.go({ name: "library" })],
  ["calendar", () => St.go({ name: "calendar" })],
  ["exam", () => { St.go({ name: "course", courseId: CID }); act("ready-open", { cid: CID, name: "Quiz 3" }); }],
  // the Make window (create.js) for each kind (the old creation dialogs are gone: everything opens it)
  ...["videos", "guide", "sheet", "quiz", "cards"].map((kind) => ["make-" + kind, () => { St.go({ name: "course", courseId: CID }); return St.make.open({ cid: CID, kind }); }]),
  // a practice quiz's start and a flashcard (practice.js's made-up quiz and cards)
  ["quiz-start", () => { St.go({ name: "course", courseId: CID }); return act("qz-play", { id: "q1" }); }],
  ["flashcard", () => { St.go({ name: "course", courseId: CID }); return act("fc-study", { cid: CID }); }],
  ["dialog-quick-videos", () => { St.go({ name: "course", courseId: CID }); act("qv-pick", { id: CID }); }],
  // Get lectures ready and Export for AI chat, with their Change and Options folded (rs-dialogs)
  ["dialog-ready", () => act("full-sync")],
  ["dialog-export", () => { St.go({ name: "course", courseId: CID }); return act("cx-open", { id: CID }); }],
  ["settings", () => St.go({ name: "settings" })],
];
const words = (root) => {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let s = "";
  while (w.nextNode()) { const p = w.currentNode.parentElement; if (p && p.checkVisibility({ checkVisibilityCSS: true })) s += " " + w.currentNode.data; }
  return s.replace(/\s+/g, " ").trim();
};
const close = () => { $$("[data-act=modal-close]").forEach((b) => b.click()); if (St.closeModal) St.closeModal(); };
out.screens = {};
for (const [name, open] of screens) {
  close(); await tick(150);
  try { await open(); } catch (e) { out.screens[name] = { error: String(e) }; continue; }
  await tick(1200);
  const modal = $$(".modal").pop();
  if (name === "settings") {        // each section, one at a time, its Advanced folded (settings.js)
    for (const id of $$("#view .set5-nav [data-act=set-sec]").map((b) => b.dataset.id)) {
      act("set-sec", { id }); await tick(300);
      const card = $("#view .set-sec"), s = card ? words(card) : "";
      out.screens["settings-" + id.replace(/^sec-/, "")] = { words: s ? s.split(" ").length : 0, text: s };
    }
    continue;
  }
  const s = words(modal || $("#view"));
  out.screens[name] = { words: s ? s.split(" ").length : 0, text: s, dialog: !!modal };
}
// the screens before the app: the sign-in card, and each setup step's sheet (its list of steps beside it not counted)
const keep = (name, root) => { const s = root ? words(root) : ""; out.screens[name] = { words: s ? s.split(" ").length : 0, text: s }; };
close(); S.mode = "signin"; S.signin = { busy: false, error: "" }; St.render(); await tick(300);
keep("signin", $(".signin-card"));
await St.startSetup(); await tick(300);
for (const [i, key] of ["welcome", "pc", "speech", "ai", "background", "download", "signin"].entries()) {
  St.setup.step = i; St.setup.accepted = i > 0;
  if (key === "download" && !St.setup.plan) St.setup.plan = await St.call("setup_plan", St.setup.ch.speech, "");
  St.render(); await tick(400);
  keep("setup-" + key, $(".su-body"));
}
S.mode = "app"; St.render();
"""

SCRIPT = """
<pre id="wc-out"></pre>
<script>
window.requestAnimationFrame = (f) => setTimeout(() => f(performance.now()), 16);
window.cancelAnimationFrame = clearTimeout;
%(table)s
window.addEventListener("load", async () => {
  const St = Studia, S = St.S, A = St.A, out = {}, $ = (s) => document.querySelector(s), $$ = (s) => [...document.querySelectorAll(s)];
  const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
  const act = (name, data) => { const el = document.createElement("button"); Object.assign(el.dataset, data || {}); el.dataset.act = name; return A[name](el, { preventDefault() {}, stopPropagation() {} }); };
  try {
    for (const t0 = Date.now(); !(S.mode === "app" && $("#nav") && !S.sync.running) && Date.now() - t0 < 15000;) await tick(50);
%(tour)s
  } catch (e) { out.error = String(e && e.stack || e); }
  document.getElementById("wc-out").textContent = JSON.stringify(out);
  document.title = "done";
});
</script>
"""

# the page's clock, before its own scripts: the preview's made-up term is built around today (app.js mockPlan, the
# Calendar), so a screen's words changed with the day of the week (20 Dec, a Sunday: the midterm's week and its "In 4
# days" showed on course-weeks). Every count is made on the same Wednesday morning, its time still running.
CLOCK = """<script>
(() => {
  const Real = Date, shift = new Real(2026, 11, 16, 10, 0, 0).getTime() - Real.now();
  class Fixed extends Real {
    constructor(...a) { if (a.length) super(...a); else super(Real.now() + shift); }
    static now() { return Real.now() + shift; }
  }
  window.Date = Fixed;
})();
</script>
"""

BROWSERS = [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%LocalAppData%\Google\Chrome\Application\chrome.exe"]


def browser() -> str | None:
    for p in BROWSERS:
        if os.path.isfile(os.path.expandvars(p)):
            return os.path.expandvars(p)
    for name in ("msedge", "chrome", "google-chrome", "chromium", "microsoft-edge"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def turkish() -> dict[str, str]:
    """English → Turkish, as i18n.table("tr") merges the catalogs (without importing the app)."""
    table: dict[str, str] = {}
    for f in sorted((LOCALES / "tr").glob("*.json")):
        table.update({k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items() if isinstance(v, str) and v and not k.startswith("_")})
    return table


def count(lang: str, size: str = "1280,800") -> dict:
    """Each screen's words in one language: {screen: {"words", "text"}}."""
    exe = browser()
    if not exe:
        raise SystemExit("No Edge or Chrome here.")
    table = f"window.__I18N_PREVIEW = {json.dumps({'lang': 'tr', 'table': turkish()})};" if lang == "tr" else ""
    page = (WEB / "index.html").read_text(encoding="utf-8")
    page = page.replace("<head>", f'<head>\n<base href="{WEB.as_uri()}/">\n{CLOCK}', 1)
    page = page.replace("</body>", SCRIPT % {"table": table, "tour": TOUR} + "</body>", 1)
    with tempfile.TemporaryDirectory(prefix="wordcount-") as tmp:
        file = Path(tmp) / "page.html"
        file.write_text(page, encoding="utf-8")
        r = subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-sandbox", f"--lang={'tr-TR' if lang == 'tr' else 'en-US'}",
                            "--allow-file-access-from-files", "--disable-background-networking", "--force-prefers-reduced-motion",
                            f"--window-size={size}", f"--user-data-dir={Path(tmp) / 'profile'}", "--virtual-time-budget=120000",
                            "--dump-dom", file.as_uri()], capture_output=True, timeout=300)
    m = re.search(r'<pre id="wc-out">(.*?)</pre>', r.stdout.decode("utf-8", "replace"), re.S)
    if not m or not m.group(1).strip():
        raise SystemExit("The page gave no counts:\n" + r.stderr.decode("utf-8", "replace")[-2000:])
    out = json.loads(html.unescape(m.group(1)))
    if out.get("error"):
        raise SystemExit("The page failed: " + out["error"])
    return out["screens"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--text", metavar="DIR", help="write each screen's words to DIR")
    a = ap.parse_args(argv)
    got = {lang: count(lang) for lang in ("en", "tr")}
    if a.text:
        folder = Path(a.text)
        folder.mkdir(parents=True, exist_ok=True)
        for lang, screens in got.items():
            for name, s in screens.items():
                (folder / f"{lang}-{name}.txt").write_text(s.get("text", s.get("error", "")) + "\n", encoding="utf-8")
    rows, over = [], []
    for name in sorted(set(got["en"]) | set(got["tr"]) | set(TARGETS)):
        en, tr = (got[lang].get(name, {}) for lang in ("en", "tr"))
        n = max(en.get("words", 0), tr.get("words", 0))
        target = TARGETS.get(name)
        bad = en.get("error") or tr.get("error") or (target is not None and n > target) or target is None or not (en or tr)
        rows.append({"screen": name, "en": en.get("words"), "tr": tr.get("words"), "target": target, "error": en.get("error") or tr.get("error"), "over": bool(bad)})
        if bad:
            over.append(name)
    if a.json:
        print(json.dumps(rows, indent=1, ensure_ascii=False))
    else:
        for r in rows:
            print(f"{r['screen']:<24} en {r['en'] if r['en'] is not None else '-':>5}  tr {r['tr'] if r['tr'] is not None else '-':>5}  target {r['target'] if r['target'] is not None else '-':>5}"
                  + ("   OVER" if r["over"] else "") + (f"  ({r['error']})" if r["error"] else ""))
    if over:
        print(f"\n{len(over)} screen(s) over their target, missing, or new without one: {', '.join(over)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
