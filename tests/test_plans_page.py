"""A video study plan on the page (plans.js with youtube.js and notices.js, run in node with a stand-in for app.js): the
steps while it is made, an item in one line, the second explanation under its video, the notes between the videos, the
student's own lecture opened in the app's player, how few words it shows, and a plan saved before 5.0."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import plan_cases
from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
# how the app works inside, and what 4.x showed: not in a text the student reads
FORBIDDEN = re.compile(r"caption|subtitle|transcript\b|excerpt|supplement|skill|coverage|complete for|verified", re.I)

SCRIPT = """
globalThis.window = globalThis;
globalThis.document = { documentElement: {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
  getElementById: () => null };
const cases = require(%(cases)s);
require(%(web)s + "/i18n.js");
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const S = { view: { name: "plan", planId: "p1" }, courses: [], plans: [], system: {} }, opened = [], went = [];
window.Studia = { S, A: {}, I: (name) => `<i:${name}>`, esc, SPIN: () => "<spin>", toast() {}, modal() {}, closeModal() {},
  go: (v) => went.push(v), renderView() {}, renderSidebar() {}, emptyHTML: () => "", skeleton: () => "", fmtK: (n) => n,
  call: () => Promise.resolve({ ok: true }), findCourse: () => ({ code: "MATH 240" }), views: {}, onGo: {}, onEvents: {},
  mocks: {}, mdToHtml: (s) => s, player: { open: (...a) => opened.push(a) } };
for (const f of ["notices.js", "plans.js", "youtube.js"]) require(%(web)s + "/" + f);
const St = window.Studia, out = {};
S.yt.prefs = { lang: "en", allow: [], block: [] };
if (%(lang)s === "tr") t.load({ lang: "tr", table: cases.tr });
const base = { course_id: "c", progress: 1, created_at: "2026-11-08", scope: { weeks: [6, 7, 8], minutes: 180 }, stages_done: [], concepts: [] };
for (const [name, p, tab] of cases.plans) {
  S.planCache[name] = { ...base, ...p, id: name };
  S.planTab = tab;
  out[name] = St.views.plan({ planId: name });
}
const btn = (out.new || "").match(/<button class="pl-thumb lec" ([^>]*)>/);
if (btn) {
  const dataset = Object.fromEntries([...btn[1].matchAll(/data-(\\w+)="([^"]*)"/g)].map((m) => [m[1], m[2]]));
  St.A["plan-lecture"]({ dataset });
  opened[0][3].back.run();
}
process.stdout.write(JSON.stringify({ ...out, opened, went }), () => process.exit(0));
"""
RUNNING = {"status": "running", "stage": "listen", "progress": 0.58, "message": "Listening to 3 videos: 2 of 3 · transcribing it",
           "stages_done": ["gather", "concepts", "search", "inspect"]}


CHECKED, SKILL = "forgets that the endpoints must be checked too", "calls this skill the chain rule"


def draw(folder, lang="en"):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    done = {"status": "done", "stage": "done", "title": "T"}
    new, old = plan_cases.new_plan(), plan_cases.old_plan()
    # mistakes and texts in the course's own words ("checked", "skill"), in a new plan and in one from before 5.0
    marked = {**plan_cases.new_plan(), "summary": "First you learn how a heap is checked, then hashing.", "materials_cut": 2}
    marked["changes"] = {"added": [2, 99], "replaced": [], "removed": []}           # (99: a backup, it has no number)
    marked["items"][1].update(why="Say how each rule is checked.", errors=[{"t": 5, "text": CHECKED, "url": ""}, {"t": 9, "text": SKILL, "url": ""}])
    marked_old = plan_cases.old_plan()
    marked_old["items"][1]["errors"] = [{"t": 3, "text": "The video's transcript stops early.", "url": ""}, {"t": 5, "text": CHECKED, "url": ""}]
    sheet = {**done, "scope": {"kind": "prep", "weeks": [6]}, "result": {"markdown": "SHEET", "materials_cut": 1}}
    extra = plan_cases.new_plan()
    extra["items"][2]["practice"] = True                                             # the Make window's Extra practice
    (folder / "cases.json").write_text(json.dumps({"tr": i18n.table("tr"), "plans": [
        ("progress", RUNNING, "watch"), ("new", {**done, "result": new}, "watch"), ("old", {**done, "result": old}, "coverage"),
        ("marked", {**done, "result": marked}, "watch"), ("marked_old", {**done, "result": marked_old}, "watch"), ("sheet", sheet, "watch"),
        ("checklist", {**done, "result": new}, "checklist"), ("practice", {**done, "result": new}, "practice"),
        ("extra", {**done, "result": extra}, "watch")]}), encoding="utf-8")
    script = folder / "plans.js"
    script.write_text(SCRIPT % {"web": json.dumps(WEB.as_posix()), "cases": json.dumps((folder / "cases.json").as_posix()),
                                "lang": json.dumps(lang)}, encoding="utf-8")
    run = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    return draw(tmp_path_factory.mktemp("plans"))


def text(h):
    """What can be read: the tags and their titles off, and the letter standing in for a channel's picture."""
    h = re.sub(r'<span class="yt-av [^>]*>.</span>', "", h)
    h = re.sub(r"<i:[\w-]+>", " ", h).replace("&#39;", "'").replace("&quot;", '"').replace("&amp;", "&")
    return " ".join(re.sub(r"<[^>]*>", " ", h).split())


def closed(h):
    """The page with nothing opened: of each <details> only its summary."""
    return re.sub(r"<details[^>]*>\s*<summary[^>]*>(.*?)</summary>.*?</details>", r"\1", h, flags=re.S)


def test_the_steps_while_a_plan_is_made(page):
    h = page["progress"]
    assert '<div class="pl-step now"><span class="dot"><spin></span>Listening</div>' in h
    assert '<div class="pl-step done"><span class="dot"><i:check></span>Videos</div>' in h
    assert h.index("Listening<") < h.index("Comparing") < h.index("More videos") < h.index("Your videos")
    assert "Listening to 3 videos: 2 of 3" in h and not FORBIDDEN.search(text(h))


def test_an_item_is_its_title_channel_minutes_part_and_one_line(page):
    h = closed(page["new"])
    item = text(h[h.index("Hash tables: chaining and probing") - 40:h.index("Heaps and heap sort in full")])
    # (18 Dec, parts start where they can be followed: planpicks.openings starts the part at 7:30 45 s earlier, 6:45,
    # which leaves 25 s after the part ending at 6:20, less than the 30 s that keeps two parts apart: one part, 14 min)
    assert "Hash tables: chaining and probing Algo Lectures · 14 min · 0:00–13:40" in item
    assert "Map a key to a slot, compute a load factor" in item                         # (the AI's line was about captions)
    assert "Your lecture of Wed 4 Nov, part 1 Likely in the exam 12 min" in item       # the announced topic: the lecturer's part
    assert "Trace linear probing on a small example, step by step." in item
    heaps = text(h[h.index("Heaps and heap sort in full") - 40:h.index("Graph basics")])
    assert "Read: Heap sort" in heaps
    # the announced type's quote on the mark, not on the page
    assert "you will see it again in the exam" in h and "you will see it again in the exam" not in text(h)
    # a mistake stays in sight, the second explanation is under the video it stands in for and has no number of its own
    assert "Mistake at 1:00 : writes 2i where it means 2i + 1." in text(h)
    assert text(h).count("Didn't get it? Try this: dfs edges tiny channel · ") == 1
    assert re.findall(r'<span class="n">(\d+)</span>', h) == ["1", "2", "3", "4", "5", "6"]


def test_the_page_shows_few_words_and_none_about_its_own_making(page):
    h = closed(page["new"])
    seen = text(h[h.index('class="pl-sum"') - 3:])
    for title in (v[1] for v in plan_cases.VIDEOS):                      # the videos' own titles and channels aside
        seen = seen.replace(title, "")
    for channel in {v[2] for v in plan_cases.VIDEOS}:
        seen = seen.replace(channel, "")
    words = [w for w in seen.split() if re.search(r"\w", w)]
    # 6 items (with a mistake and a mark on two of them), and since 16 Dec the line of how much it covers (owner)
    assert len(words) <= 6 * 15 + 60 + 25 + 9, (len(words), seen)
    for name in ("new", "checklist", "practice"):
        assert not FORBIDDEN.search(text(page[name])), FORBIDDEN.search(text(page[name]))
    assert not re.search(r"\bchecked\b", text(page["new"]).replace("How was this checked?", ""), re.I)
    assert page["new"].count("How was this checked?") == 1


def test_a_presenters_mistake_stays_whatever_its_words(page):
    h = closed(page["marked"])
    assert CHECKED in h and SKILL not in h and SKILL in page["marked"]            # the first in sight, the others behind the link
    assert "First you learn how a heap is checked, then hashing." in h and "Say how each rule is checked." in h
    old = closed(page["marked_old"])
    assert CHECKED in old and "stops early" not in page["marked_old"]


def test_files_read_in_part_are_said_in_one_line(page):
    assert "2 files were read only in part." in page["marked"] and "read only in part" not in page["new"]
    assert "1 file was read only in part." in page["sheet"]


def test_one_warning_says_what_to_do(page):
    h = page["new"]
    assert h.count('class="ntc ') == 1 and "Week 7's lecture is not transcribed." in text(h) and "Transcribe…" in h


def test_the_students_own_lecture_opens_in_the_apps_player_and_comes_back(page):
    h = text(page["new"])
    assert "Your lecture of Wed 4 Nov, part 1" in h and h.index("Hash tables: chaining") < h.index("Your lecture of")
    (day, part, start, opts), = page["opened"]
    assert (day, part, start, opts["until"]) == (plan_cases.DAYS[0]["day_key"], 1, 1850, 2600)
    assert opts["back"]["label"] == "Back to the videos" and page["went"] == [{"name": "plan", "planId": "new"}]


def test_the_days_stop_before_the_exam_and_count_the_shown_numbers(page):
    days = re.findall(r'<div class="pl-day"><b>([^<]+)</b><span[^>]*>([^<]+)</span>', page["new"])
    assert days == [("Mon 16 Nov", "#1 #2"), ("Tue 17 Nov", "#3 #4 #5 #6")]


def test_a_plan_saved_before_5_opens_in_the_new_layout(page):
    """Its tab was Coverage, its texts about captions and 35 words long, its alternative a row of its own."""
    h = page["old"]
    assert 'class="tab on" data-act="plan-tab" data-tab="watch"' in h and "Coverage" not in h and "Supplements" not in h
    assert not FORBIDDEN.search(text(h)), FORBIDDEN.search(text(h))
    assert "Three videos teach hashing." in h and "Complete for" not in h
    assert [int(n) for n in re.findall(r'<span class="n">(\d+)</span>', h)] == [1, 2, 3, 4]     # the alternative: under 2
    assert h.index("Didn't get it?") < h.index("Probing, again") < h.index("Probing homework")
    for line in re.findall(r'<div class="pl-why">([^<]*)</div>', h):
        assert 0 < len(line.split()) <= 15, line
    assert "writes h(k) = 4" in h and "four for five" not in h                # the mistake of the captions is no mistake
    assert "Read: Linear probing" in text(h) and "Chosen by its title only." in h and "1 lecture is not transcribed." in h
    assert "Added: #3" in h and "No longer needed: An older one" in h          # (item 4 is shown as 3)


def test_the_time_shown_is_the_real_total_and_the_picked_time_a_ceiling(page):
    """Owner, 13 Dec: the time picked is a ceiling; a made plan shows what it really gives ("34 min", not "60 min")."""
    chips = lambda h: re.findall(r'<span class="chip">([^<]*)</span>', h[h.index('class="pl-chips"'):h.index('class="pl-acts"')])
    total = plan_cases.new_plan()["total_minutes"]
    assert 0 < total < 180
    want = f"{total} min" if total < 60 else f"{total // 60} h {total % 60} min" if total % 60 else f"{total // 60} h"
    assert want in chips(page["new"]) and not any("3 h" in c for c in chips(page["new"]))
    assert "at most 3 h" in chips(page["progress"])                       # still being made: the ceiling, said as one
    assert "of viewing" not in page["new"] + page["progress"]


def test_an_extra_practice_video_says_so(page):
    h = text(closed(page["extra"]))
    assert h.count("Extra practice") == 1 and "Extra practice" not in text(closed(page["new"]))


def test_what_changed_names_only_numbers_on_the_page(page):
    assert "Added: #2" in page["marked"] and "#99" not in page["marked"]


def test_the_turkish_page_has_no_english_left(tmp_path):
    h = text(draw(tmp_path, "tr")["new"])
    for tr in ("Sınavda çıkabilir", "Anlamadın mı? Bunu dene:", "Bu nasıl kontrol edildi?", "7. haftanın dersi yazıya dökülmemiş."):
        assert tr in h, tr
    assert not re.search(r"Didn't|Likely|How was|lecture of|not transcribed", h)
    assert not re.search(r"altyazı|beceri|ek açıklama", h, re.I)
