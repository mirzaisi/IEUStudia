"""5.0, first start on the page (r3-app): setup.js in node with a stand-in for app.js, and the Make window's "Quiz
started · Open" in Edge.

- From source or a test home (startup_here false) the setup and Settings neither offer nor claim Start with Windows.
- "Tick ... first" is said under the tick, not in a toast over its row.
- The welcome tick saves the day here, not the UTC day (00:10 in Türkiye stored yesterday).
- The Download step lets you go on when the chosen speech model is on this PC already.
- The speech model picked first: one on this PC only when this PC can run it.
- "Quiz started · Open" opened "Course not found"."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from edge_page import browser, run

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"

SCRIPT = """
globalThis.window = globalThis;
globalThis.location = { hash: "" };
globalThis.document = { documentElement: {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
  getElementById: () => null };
const FIXED = Date.UTC(2026, 11, 14, 21, 10);          // 00:10 on 15 Dec in Türkiye (UTC+3), 14 Dec in UTC
const RealDate = Date;
globalThis.Date = class extends RealDate { constructor(...a) { super(...(a.length ? a : [FIXED])); } static now() { return FIXED; } };
require(%(i18n)s);
const calls = [], toasts = [];
const answers = {
  setup_plan: () => ({ ok: true, items: [], total_mb: 0, free_gb: 80, blockers: [] }),
  app_config: (patch) => ({ ok: true, app: { tray: true, ...(patch || {}) }, startup: false, startup_here: answers.here }),
};
answers.here = false;
const S = { mode: "setup", view: { name: "home" }, boot: { app: {} }, settings: {} };
window.Studia = { S, A: {}, I: (n) => `[${n}]`, SPIN: () => "(spin)", esc: (s) => String(s), onEvents: {}, mocks: {},
  toast: (m, kind) => toasts.push([m, kind]), renderView() {}, render() {}, renderTop() {}, modal() {}, closeModal() {},
  skeleton: () => "(skeleton)", sq: { about: () => "" },
  call: (name, ...args) => { calls.push([name, ...args]); return Promise.resolve(answers[name] ? answers[name](...args) : { ok: true }); } };
require(%(setup)s);
const St = window.Studia, A = St.A, U = St.setup, tick = () => new Promise((r) => setTimeout(r, 5));
St.render = () => {};
const SPEECH = (ready) => [["large-v3-turbo", "Fast & accurate"], ["large-v3", "Maximum accuracy"], ["small", "Small"]].map(([id, label]) => ({ id, label, size_mb: 500, ready: ready.includes(id) }));
const state = (o) => ({ ok: true, model: "large-v3-turbo", output_dir: "C:\\\\x", frozen: o.here !== false, startup: false, startup_here: o.here,
  app: { onboarded: false, tray: false, notify_reminders: true }, facts: { disk: { data_dir: "C:\\\\x" } },
  verdict: { blockers: [], warnings: [], summary: [], gpu: !!o.gpu, recommended_model: o.gpu ? "large-v3-turbo" : "small", recommended_llm: "",
    models: o.gpu ? {} : { "large-v3-turbo": { ok: false, why: "needs an NVIDIA graphics card" }, "large-v3": { ok: false, why: "x" } } },
  catalog: { speech: SPEECH(o.ready || []), cuda: { needed: !!o.gpu, ready: false, size_mb: 560 }, llm: [] } });
const out = {};
(async () => {
  // from source or a test home: the Background step has no Start with Windows, and Continue asks for none
  answers.setup_state = () => state({ here: false, gpu: true });
  await St.startSetup(); await tick();
  out.startupChosen = U.ch.startup;
  U.step = 4;
  out.backgroundSource = St.setupHTML();
  calls.length = 0; toasts.length = 0;
  await A["su-next"]({ dataset: {} }); await tick();
  out.backgroundCalls = JSON.parse(JSON.stringify(calls.filter((c) => c[0] === "app_config")));
  out.backgroundToasts = toasts.slice();
  U.step = 6; out.summary = St.setupHTML();
  // Settings in that mode: no Start with Windows row and no "Windows doesn't start it" note
  S.mode = "app"; S.view = { name: "settings" }; S.boot = { app: { tray: true, start_with_windows: true }, startup_here: false };
  U.startupReal = false; U.startupAt = FIXED;
  out.settingsSource = St.settingsParts.background();
  calls.length = 0;
  await A["bg-on"](); await A["app-bool"]({ dataset: { key: "tray" }, checked: false }); await tick();
  out.settingsSourceCalls = JSON.parse(JSON.stringify(calls.filter((c) => c[0] === "app_config")));
  S.boot = { app: { tray: true, start_with_windows: true } }; U.st = null;
  out.settingsRelease = St.settingsParts.background();
  S.mode = "setup";
  // an installed copy: offered and on, as before
  answers.setup_state = () => state({ here: true, gpu: true });
  await St.startSetup(); await tick();
  out.startupChosenRelease = U.ch.startup;
  U.step = 4;
  out.backgroundRelease = St.setupHTML();
  // the welcome step: Continue without the tick says so under it, no toast; the tick saves today's date here
  U.step = 0; U.accepted = false; toasts.length = 0;
  await A["su-next"]({ dataset: {} });
  out.tickToasts = toasts.slice();
  out.welcome = St.setupHTML();
  calls.length = 0;
  A["su-accept"]({ checked: true });
  out.accepted = JSON.parse(JSON.stringify(calls));
  out.welcomeTicked = St.setupHTML();
  A["su-accept"]({ checked: false });                      // unticked again: no hint until Continue is pressed
  out.welcomeUnticked = St.setupHTML();
  A["su-accept"]({ checked: true });
  out.localDay = new Date().getDate();
  // the first speech model: a CPU-only PC where Fast & accurate is in the shared folder: not that one (it can't run)
  answers.setup_state = () => state({ here: true, gpu: false, ready: ["large-v3-turbo"] });
  await St.startSetup(); await tick();
  out.cpuPick = U.ch.speech;
  // an NVIDIA PC with only Small here: the recommended one (better, and fast there)
  answers.setup_state = () => state({ here: true, gpu: true, ready: ["small"] });
  await St.startSetup(); await tick();
  out.gpuPick = U.ch.speech;
  // the Download step: the chosen model is here, only the NVIDIA files are missing: Download, or go on without them
  U.step = 5; U.running = false; U.done = false; U.dl = {};
  U.ch.speech = "small";
  U.plan = { items: [{ id: "cuda", label: "NVIDIA graphics card support", size_mb: 560 }], total_mb: 560, free_gb: 80, blockers: [] };
  out.modelHere = St.setupHTML();
  calls.length = 0;
  A["su-skip-dl"](); await tick();
  out.modelHereSkip = JSON.parse(JSON.stringify(calls));
  // the chosen model is missing but Small is here (first-start-check's RTX 4070): said, and it can be skipped
  U.step = 5; U.ch.speech = "large-v3-turbo";
  U.plan = { items: [{ id: "speech:large-v3-turbo", label: "Speech model", size_mb: 1620 }, { id: "cuda", label: "NVIDIA", size_mb: 560 }], total_mb: 2180, free_gb: 80, blockers: [] };
  out.otherHere = St.setupHTML();
  // a Mac with Small here (5.0.1's): never offered, its GPU transcribes with Fast & accurate (5.0.2)
  U.st.verdict.mac = true;
  out.otherHereMac = St.setupHTML();
  U.st.verdict.mac = false;
  // no speech model here at all: only Download, as before
  U.st.catalog.speech = SPEECH([]);
  out.modelMissing = St.setupHTML();
  console.log(JSON.stringify(out));
  process.stdout.write("", () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_first_start_setup(tmp_path):
    script = tmp_path / "setup.js"
    script.write_text(SCRIPT % {"i18n": json.dumps(str(WEB / "i18n.js")), "setup": json.dumps(str(WEB / "setup.js"))},
                      encoding="utf-8")
    run_ = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60,
                          env={**os.environ, "TZ": "Europe/Istanbul"})
    assert run_.returncode == 0, run_.stderr
    out = json.loads(run_.stdout)
    # from source / a test home: nothing offered, nothing asked, nothing claimed
    assert out["startupChosen"] is False
    assert "sign in to Windows" not in out["backgroundSource"] and "Keep checking" in out["backgroundSource"]
    # (review) nor saved: app.json keeps what the installed app set (its Settings would say off, its Run entry starts it)
    assert out["backgroundCalls"] and all("start_with_windows" not in c[1] for c in out["backgroundCalls"])
    assert out["settingsSourceCalls"] == [["app_config", {"tray": True}], ["app_config", {"tray": False}]]
    assert not any("Startup apps" in m for m, _ in out["backgroundToasts"])
    assert "starts with Windows" not in out["summary"]
    assert "Start with Windows" not in out["settingsSource"] and "startup-fix" not in out["settingsSource"]
    assert "Start with Windows" in out["settingsRelease"] and "startup-fix" in out["settingsRelease"]
    # an installed copy: as before
    assert out["startupChosenRelease"] is True and "sign in to Windows" in out["backgroundRelease"]
    # the tick: said under it, no toast; saved as the day here
    assert out["tickToasts"] == []
    assert "su-accept-hint" in out["welcome"] and "first." in out["welcome"]
    assert "su-accept-hint" not in out["welcomeTicked"] and "su-accept-hint" not in out["welcomeUnticked"]
    assert out["localDay"] == 15, "node ignored TZ here"
    assert ["app_config", {"terms_accepted": "2026-12-15"}] in out["accepted"]
    # the first speech model
    assert out["cpuPick"] == "small" and out["gpuPick"] == "large-v3-turbo"
    # the Download step
    assert 'data-act="su-skip-dl"' in out["modelHere"] and 'data-act="su-download"' in out["modelHere"]
    assert ["app_config", {"pending_downloads": ["cuda"]}] in out["modelHereSkip"]
    assert "su-other-here" not in out["modelHere"]
    assert 'data-act="su-skip-dl"' in out["otherHere"] and 'data-act="su-download"' in out["otherHere"]
    assert "Small is already on this PC" in out["otherHere"] and "go Back" in out["otherHere"]
    assert "su-other-here" not in out["otherHereMac"] and "Small is already" not in out["otherHereMac"]
    assert "su-skip-dl" not in out["modelMissing"] and 'data-act="su-download"' in out["modelMissing"]
    assert "su-other-here" not in out["modelMissing"]


@browser
def test_quiz_started_open_goes_to_the_courses_study_tab(tmp_path):
    """The toast when the quiz's own page can't open (another window came up meanwhile): Open went to "Course not
    found" (no course id); now the course's Study tab."""
    out = run(tmp_path, """
    const was = St.mocks.quiz_create;
    St.mocks.quiz_create = (cid, sc) => { St.modal("<h2>Another window</h2>"); return was ? was(cid, sc) : { ok: true, plan: { id: "q1" } }; };
    act("qz-new", { cid: "17933" });
    await until(() => St.make.state() && $(".modal.mk #mk-go"));
    await tick(60);
    $("#mk-go").click();
    await until(() => $(".toast [data-act='go']"), 15000);
    St.closeModal();
    $(".toast [data-act='go']").click();
    await tick(80);
    out.view = { name: S.view.name, courseId: S.view.courseId, tab: S.view.tab };
    out.notFound = document.body.innerText.includes("Course not found");
""")
    assert out["view"] == {"name": "course", "courseId": "17933", "tab": "practice"}
    assert not out["notFound"]
