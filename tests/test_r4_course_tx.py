"""5.0 round 4 (owner's from-scratch run): on a course page each week with lectures not transcribed has its own visible
Transcribe week, and the course its Transcribe missing lectures beside the lecture count (no ⋯ needed), queued as the exam
page queues them; once pressed, each says what the queue is doing. Python (api) and the page (course.js in node)."""

import json
import shutil
import subprocess
import types
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")

FILES = ["course.js"]


def bare_api(jobs=None):
    from studia.api import Api

    api = Api()
    api._services = types.SimpleNamespace(jobs=jobs)
    api._ready.set()
    return api


# ------------------------------------------------------------------ 1. the course page's Transcribe week / missing lectures


def test_transcribe_days_queues_each_class_day_once_as_the_exam_page_does():
    api = bare_api()
    calls = []

    def day(k, batch=False):
        calls.append((k, batch))
        return {"ok": True, "queued": {"c|a": 2, "c|b": 0, "c|c": 1}.get(k, 0), "unknown": 1 if k == "c|c" else 0,
                "needs_section": k == "c|b"}
    api.transcribe_day = day
    r = api.transcribe_days(["c|a", "c|b", "c|a", "", "c|c"])
    assert calls == [("c|a", True), ("c|b", True), ("c|c", True)]       # your section's, as a batch; each day once
    assert r == {"ok": True, "lectures": 2, "queued": 3, "unknown": 1, "needs_section": True}


def test_cancel_takes_only_the_waiting_days_off_and_leaves_a_running_one_with_its_day():
    class Jobs:
        def __init__(self):
            self.gone = []
            job = lambda i, day, stage, p=0.0: {"id": i, "day": day, "stage": stage, "progress": p}  # noqa: E731
            self.jobs = [job("a1", "c|a", "transcribing", 0.3), job("a2", "c|a", "queued"), job("b1", "c|b", "queued"),
                         job("x1", "other|b", "queued")]

        def snapshot(self):
            return [j for j in self.jobs if j["id"] not in self.gone]

        def cancel(self, job_id=None):
            self.gone.append(job_id)
    api = bare_api(Jobs())
    assert api.transcribe_cancel_days(["c|a", "c|b"]) == {"ok": True, "cancelled": 1}
    assert api._s.jobs.gone == ["b1"]                    # c|a goes on (its part is being transcribed); another course's stays


# ------------------------------------------------------------------ 3. the speech model the student picked


HARNESS = """
const web = %(web)s;
const FILES = %(files)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const listeners = {}, els = {};
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "querySelector" ? (s) => els[s] || stub()
  : k === "querySelectorAll" ? () => []
  : k === "getElementById" ? (id) => els["#" + id] || null
  : k === "activeElement" ? null
  : k === "addEventListener" ? (n, f) => { (listeners[n] = listeners[n] || []).push(f); } : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
const calls = [];
let micAllowed = true;
const stream = { getTracks: () => [{ stop() { calls.push(["track-stop"]); } }] };
Object.defineProperty(globalThis, "navigator", { configurable: true, writable: true, value: { userAgent: "node", platform: "Win32", mediaDevices: { getUserMedia: async (c) => {
  calls.push(["getUserMedia", c]); if (!micAllowed) { const e = new Error("no"); e.name = "NotAllowedError"; throw e; } return stream; } } } });
globalThis.MediaRecorder = class {
  static isTypeSupported(x) { return x === "audio/webm;codecs=opus"; }
  constructor(s, o) { this.mimeType = (o && o.mimeType) || ""; calls.push(["recorder", this.mimeType]); }
  start(ms) { calls.push(["start", ms]); }
  stop() { this.ondataavailable({ data: new Blob([new Uint8Array([1, 2, 3, 4])]) }); this.onstop(); }
};
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0; globalThis.clearInterval = () => {};
for (const f of ["i18n.js", "icons.js", "app.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
const toasts = [];
St.toast = (m, level, action) => toasts.push([m, level, action ? action.act : null]);
for (const f of FILES) require(web + "/" + f);
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const spy = (name, answer) => { St.mocks[name] = (...a) => { calls.push([name, ...a]); return typeof answer === "function" ? answer(...a) : answer; }; };
const strip = (h) => h.replace(/<[^>]+>/g, " ").replace(/\\s+/g, " ").trim();
const day = (n, o = {}) => ({ day_key: `c1|2026-12-${n}|lecture`, date: `2026-12-${n}`, parts: 1, transcribed: false, any_done: false, no_sound: false, live: false, ready: true, mine: true, ...o });
const out = {};
(async () => {
%(body)s
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "r4.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "files": json.dumps(FILES), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


COURSE = """
  const days = [day(1), day(3), day(4, { transcribed: true, any_done: true }), day(5, { no_sound: true }), day(6, { mine: false }),
    day(7, { live: true, ready: false })];
  const c = { id: "c1", code: "EEE 215", display_name: "Circuits", days, counts: {} };
  St.findCourse = (id) => (id === "c1" ? c : null);
  S.cd.c1 = { weeks: [{ no: 1, days: days.slice(0, 3), units: [] }, { no: 2, days: days.slice(2), units: [] }] };
  S.view = { name: "course", courseId: "c1" };
"""


@node
def test_a_week_with_lectures_not_transcribed_has_its_own_visible_transcribe_week(tmp_path):
    out = run(tmp_path, COURSE + """
  const T = St.courseTx;
  out.w1 = T.weekTxHTML(c, S.cd.c1.weeks[0]); out.w2 = T.weekTxHTML(c, S.cd.c1.weeks[1]);
  out.top = T.crsTxHTML(c);
  S.queue = [{ id: "j1", day: days[0].day_key, stage: "transcribing", progress: 0.42 }, { id: "j2", day: days[1].day_key, stage: "queued", progress: 0 }];
  out.w1busy = strip(T.weekTxHTML(c, S.cd.c1.weeks[0])); out.topbusy = T.crsTxHTML(c); out.topbusyText = strip(out.topbusy);
  S.queue = [{ id: "j2", day: days[1].day_key, stage: "queued", progress: 0 }];
  out.w1wait = strip(T.weekTxHTML(c, S.cd.c1.weeks[0]));
""")
    assert 'data-act="wk-tx"' in out["w1"] and "Transcribe week" in out["w1"] and '<span class="count">2</span>' in out["w1"]
    assert "2 lectures not transcribed yet" in out["w1"]
    # a week with nothing to do (transcribed, no speech, another section's, still being recorded): nothing shows
    assert out["w2"] == '<span class="wk-tx" data-no="2"></span>'
    assert "Transcribe missing lectures" in out["top"] and '<span class="count">2</span>' in out["top"]
    # one of the week being transcribed and one more waiting: both said ("+1", and to a screen reader in words)
    assert out["w1busy"] == "Transcribing… , 1 lecture queued 42% +1"
    assert "1 lecture being transcribed · 1 lecture queued" in out["topbusyText"] and 'data-act="crs-tx-cancel"' in out["topbusy"]
    assert "waiting lectures off the queue" in out["topbusy"]         # (Cancel says whose: all of the course's)
    assert out["w1wait"] == "1 lecture queued"


@node
def test_a_busy_week_says_what_the_queue_does_and_only_its_words_are_read_out(tmp_path):
    out = run(tmp_path, COURSE + """
  const T = St.courseTx, w1 = S.cd.c1.weeks[0];
  S.queue = [{ id: "j1", day: days[0].day_key, stage: "downloading", progress: 0.3 }];
  out.down = strip(T.weekTxHTML(c, w1));
  S.queue = [{ id: "j1", day: days[0].day_key, stage: "transcribing", progress: 0.42 }];
  out.run = T.weekTxHTML(c, w1); out.top = T.crsTxHTML(c);
  S.paused = true;
  out.paused = strip(T.weekTxHTML(c, w1));
""")
    assert out["down"] == "Downloading"                         # (not "Transcribing…" while it downloads)
    assert out["paused"] == "Paused"
    # role="status" on the words only: the percent changes every second, Cancel is a button
    assert '<span role="status">Transcribing…</span><span class="wk-tx-p" data-job="j1" aria-hidden="true"> 42%</span>' in out["run"]
    assert 'class="wk-tx busy" data-no="1">' in out["run"] and out["run"].count("role=") == 1
    assert '<span role="status">1 lecture being transcribed</span>' in out["top"] and out["top"].count("role=") == 1


@node
def test_transcribe_week_queues_its_days_at_once_and_the_course_asks_first_when_they_are_many(tmp_path):
    out = run(tmp_path, COURSE + """
  spy("transcribe_days", { ok: true, lectures: 2, queued: 2, unknown: 0, needs_section: false });
  await A["wk-tx"]({ dataset: { cid: "c1", no: "1", act: "wk-tx" } });
  out.week = calls.filter((x) => x[0] === "transcribe_days");
  out.asked = St.courseTx.weekTxHTML(c, S.cd.c1.weeks[0]).includes("queued");     // until the queue says so
  calls.length = 0; S.queue = [];
  const many = Array.from({ length: 8 }, (_, i) => day(10 + i, { day_key: `c2|2026-12-${10 + i}|lecture` }));
  const c2 = { id: "c2", code: "MATH 250", days: many, counts: {} };
  St.findCourse = (id) => (id === "c2" ? c2 : c);
  let asked = 0; St.ask = async (o) => { asked++; out.ask = o.title; out.askText = o.text; return false; };
  await A["crs-tx"]({ dataset: { id: "c2", act: "crs-tx" } });
  out.manyCalls = calls.filter((x) => x[0] === "transcribe_days").length; out.asked2 = asked;
  St.ask = async () => true;
  await A["crs-tx"]({ dataset: { id: "c2", act: "crs-tx" } });
  out.manyKeys = (calls.find((x) => x[0] === "transcribe_days") || [])[1];
  S.queue = [{ id: "q1", day: many[0].day_key, stage: "transcribing", progress: 0.1 }, { id: "q2", day: many[1].day_key, stage: "queued", progress: 0 },
    { id: "q3", day: "other|2026-12-01|lecture", stage: "queued", progress: 0 }];
  spy("transcribe_cancel_days", { ok: true, cancelled: 1 });
  await A["crs-tx-cancel"]({ dataset: { id: "c2" } });
  out.cancel = calls.find((x) => x[0] === "transcribe_cancel_days");
""")
    assert out["week"] == [["transcribe_days", ["c1|2026-12-1|lecture", "c1|2026-12-3|lecture"]]]
    assert out["asked"]
    assert out["asked2"] == 1 and out["manyCalls"] == 0 and out["ask"] == "Transcribe 8 class days of MATH 250 on this PC?"
    assert out["askText"] == ("Transcribed one after another on this PC; this can take hours. Leaving it overnight? "
                              "Keep the lid open and plug in: Windows sleeps when the lid closes.")    # (d53-awake)
    assert len(out["manyKeys"]) == 8
    assert out["cancel"] == ["transcribe_cancel_days", [f"c2|2026-12-10|lecture", f"c2|2026-12-11|lecture"]]
