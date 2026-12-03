"""The course page's offer to transcribe again the lectures transcribed before the speech engine's fix for read-out
numbers (4.3.0; course.js with app.js in node): asked when the course page opens, said at its top with how long it
takes here, queued with one press, hidden for that course with another; nothing shown when there is none."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"

HARNESS = """
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const toasts = [];
const el = () => ({ innerHTML: "", style: {}, dataset: {}, classList: { toggle() {}, add() {}, remove() {}, contains: () => false }, scrollTo() {},
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, remove() {}, focus() {}, contains: () => false, scrollTop: 0 });
const els = { "#top": el(), "#view": el(), "#overlay": el(), "#toasts": { appendChild: (b) => toasts.push(b.innerHTML) } };
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat" : k === "activeElement" ? null : k === "hidden" ? false
  : k === "createElement" ? () => ({ ...el(), querySelector: () => el() })
  : k === "querySelector" ? (s) => (s in els ? els[s] : stub())
  : k === "getElementById" ? (id) => els["#" + id] || null : k === "querySelectorAll" ? () => []
  : k === "addEventListener" ? () => {} : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.location = { search: "", hash: "", href: "" };
globalThis.CSS = { escape: (s) => s };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.requestAnimationFrame = (f) => f();
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;
for (const f of ["i18n.js", "match.js", "icons.js", "app.js", "effort.js", "course.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
St.aiName = () => "Claude"; St.sq = { card: () => "", line: () => "" };
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const text = (h) => String(h).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/\\s+/g, " ").trim();
const calls = [];
const spy = (name, answer) => { St.mocks[name] = (...a) => { calls.push([name, ...a]); return typeof answer === "function" ? answer(...a) : answer; }; };
const called = (name) => calls.filter((c) => c[0] === name).map((c) => c.slice(1));
const offer = (days, work_s, extra = {}) => ({ ok: true, fix: "numbers", engine: "2.1", lectures: Array.from({ length: days + 1 }, (_, i) => "x" + i),
  days, audio_s: work_s, work_s, dismissed: false, ...extra });
const OFFERS = { c: offer(2, 9000), one: offer(1, 1500), hidden: offer(3, 600, { dismissed: true }), none: offer(0, 0, { lectures: [] }) };
spy("redo_offer", (cid) => OFFERS[cid]);
spy("redo_start", { ok: true, queued: 3 });
spy("redo_dismiss", { ok: true });
spy("course_detail", { ok: false, error: "" });
const course = (id) => ({ id, code: "EEE 215", name: "Circuits", display_name: "Circuits", days: [], counts: { done: 3, total: 4, new: 0 }, content: {}, available_sections: [] });
const page = (cid) => { S.view = { name: "course", courseId: cid }; St.onGo.course(S.view); };
const out = {};
(async () => {
  S.mode = "app"; S.boot = {}; S.settings = {}; S.system.ai = { available: false };
  S.courses = ["c", "one", "hidden", "none"].map(course);
  page("c"); await tick();
  out.c = St.views.course(S.view);
  page("hidden"); await tick();
  out.hidden = St.views.course(S.view);
  page("none"); await tick();
  out.none = St.views.course(S.view);
  page("one"); await tick();
  out.one = St.views.course(S.view);
  // pressed: queued, and the offer goes
  page("c"); await tick();
  await A["redo-start"]({ dataset: { id: "c" } }); await tick();
  out.started = called("redo_start");
  out.afterStart = St.views.course(S.view);
  // hidden for one course
  page("one"); await tick();
  await A["redo-dismiss"]({ dataset: { id: "one" } }); await tick();
  out.dismissed = called("redo_dismiss");
  out.afterHide = St.views.course(S.view);
  out.asked = called("redo_offer").map((c) => c[0]);
  out.toasts = toasts.map(text);
  process.stdout.write(JSON.stringify(out), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def plain(h):
    import re

    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", h)).strip()


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_course_page_offers_to_transcribe_again_the_lectures_made_before_the_fix(tmp_path):
    script = tmp_path / "page.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix())}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    c = plain(out["c"])
    assert "2 lectures were transcribed before a fix for read-out numbers." in c
    assert "Transcribe them again (about 2 h 30 min)" in c                     # the class days, the estimate given
    assert "Your marks, notes and chats stay" in c and 'data-act="redo-dismiss" data-id="c"' in out["c"]
    one = plain(out["one"])
    assert "1 lecture was transcribed before a fix" in one and "Transcribe it again (about 25 min)" in one
    for k in ("hidden", "none", "afterStart", "afterHide"):                   # hidden, none, or done: nothing said
        assert "redo-ask" not in out[k], k
    assert out["started"] == [["c"]] and out["dismissed"] == [["one"]]
    assert [x for x in out["toasts"] if x] == ["3 recordings added to the queue"]     # (empty: course_detail's fake)
    assert set(out["asked"]) == {"c", "one", "hidden", "none"}               # asked only for the course pages opened
