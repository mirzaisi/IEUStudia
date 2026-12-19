"""5.0.2 on a Mac, the page (node): the setup and Settings never point a Mac to Small; Settings says what "Processor
only" costs there and when Metal can't be reached; a lecture whose Mac GPU couldn't transcribe it offers the processor
once on its row (and in its toast); Home says once that Small became Fast & accurate."""

import json
import re
import subprocess

from test_examroom_page import HARNESS, WEB, node

SETUP = """
globalThis.window = globalThis;
globalThis.location = { hash: "" };
globalThis.document = { documentElement: {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
  getElementById: () => null };
require(%(i18n)s);
const S = { mode: "setup", view: { name: "home" }, boot: { app: {} }, settings: { output_dir: "/Users/x/IEUStudia" } };
window.Studia = { S, A: {}, I: (n) => `[${n}]`, SPIN: () => "(spin)", esc: (s) => String(s), onEvents: {}, mocks: {},
  toast() {}, renderView() {}, render() {}, renderTop() {}, modal() {}, closeModal() {}, skeleton: () => "(skeleton)",
  sq: { about: () => "" }, call: () => Promise.resolve({ ok: true }) };
require(%(setup)s);
const St = window.Studia, U = St.setup;
const MODELS = ["large-v3-turbo", "large-v3", "medium", "small"];
const mac = (apple) => {
  U.st = { facts: { disk: { data_dir: "/Users/x" } }, output_dir: "/Users/x/IEUStudia",
    catalog: { speech: MODELS.map((id) => ({ id, label: id, description: "", size_mb: 1000 })), cuda: { ready: true, size_mb: 0 } },
    verdict: { blockers: [], warnings: apple ? [] : ["IEUStudia can't reach your Mac's graphics processor (Metal)."], gpu: false,
      apple_gpu: apple, mac: true, recommended_model: "large-v3-turbo", models: Object.fromEntries(MODELS.map((id) => [id, { ok: true, why: "" }])),
      summary: [] } };
  U.ch = { speech: "large-v3-turbo", ai: "none" };
};
const out = {};
for (const apple of [true, false]) {
  mac(apple);
  U.step = 1; out["pc" + apple] = St.setupHTML();
  U.step = 2; out["speech" + apple] = St.setupHTML();
}
process.stdout.write(JSON.stringify(out), () => process.exit(0));
"""


def _setup(tmp_path):
    script = tmp_path / "setup.js"
    script.write_text(SETUP % {"i18n": json.dumps(str(WEB / "i18n.js")), "setup": json.dumps(str(WEB / "setup.js"))},
                      encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@node
def test_the_setup_on_a_mac_recommends_turbo_on_its_gpu_and_never_small(tmp_path):
    out = _setup(tmp_path)
    assert "Everything works. Your Mac's graphics processor transcribes lectures." in out["pctrue"]
    speech = out["speechtrue"]
    assert speech.count("on the Mac's graphics processor") == 4 and "per lecture hour" not in speech
    turbo = re.search(r'data-id="large-v3-turbo".*?</button>', speech, re.S).group(0)
    assert "Recommended" in turbo and "Metal" not in speech
    # Metal can't be reached: no "Everything works", the speech step says so, and nothing points to Small
    assert "Everything works" not in out["pcfalse"]
    assert "can't reach your Mac's graphics processor (Metal)" in out["speechfalse"]
    assert "on the Mac's graphics processor" not in out["speechfalse"] and "per lecture hour" not in out["speechfalse"]
    for html in out.values():
        assert "Small" not in html and "takes minutes" not in html


def run(tmp_path, body):
    harness = HARNESS.replace('"mystudy.js"]', '"mystudy.js", "home.js"]')
    script = tmp_path / "page.js"
    script.write_text(harness % {"web": json.dumps(WEB.as_posix()), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


PRESETS = """
  S.system.presets = ["large-v3-turbo", "large-v3", "medium", "small"].map((id) => ({ id, label: id === "small" ? "Small" : id, description: "d", size_mb: 1000, downloaded: true }));
  const tx = () => text(St.settingsSections().find((x) => x.id === "sec-tx").main);
"""


@node
def test_settings_on_a_mac_never_points_to_small_and_says_what_processor_only_costs(tmp_path):
    out = run(tmp_path, PRESETS + """
  S.system.gpu = { available: true, name: "Apple GPU", vram_mb: 0, libraries: true, used: true, fits: true, old: false, failed: false, apple: true, mac: true, metal_missing: false };
  S.settings = { model: "medium", device: "auto" };
  out.gpu = tx();
  S.settings = { model: "large-v3-turbo", device: "cpu" }; S.system.gpu = { ...S.system.gpu, used: false };
  out.cpu = tx();
  S.system.gpu = { available: false, name: "", vram_mb: 0, libraries: false, used: false, mac: true, metal_missing: true };
  S.settings = { model: "large-v3-turbo", device: "auto" };
  out.metal = tx();
""")
    assert "Your Mac's graphics processor (Apple silicon)" in out["gpu"]
    assert "On this PC large-v3-turbo is quicker and better." in out["gpu"]           # (Medium picked: Turbo is better)
    assert ("Processor only, as chosen here: your Mac's graphics processor is not used, so a lecture can take hours. "
            "Choose Automatic to use it.") in out["cpu"]
    assert "can't reach your Mac's graphics processor (Metal)" in out["metal"]
    for html in out.values():
        assert "is the one for it" not in html and "May be slow" not in html and "Apple GPU" not in html


@node
def test_a_lecture_its_mac_gpu_couldnt_transcribe_offers_the_processor_once(tmp_path):
    out = run(tmp_path, """
  St.Mock.transcribe = (...a) => { calls.push(["transcribe", ...a]); return { ok: true, queued: 1 }; };
  const rec = { id: "r1", part: 0, time: "11:00", end_time: "12:00", duration_s: 3600, viewer_url: "u", status: "failed",
    error: "Your Mac's graphics processor couldn't load the speech model (Metal).", warnings: [] };
  const day = { day_key: "c|2026-11-16|lecture", date: "2026-11-16", kind: "lecture", kind_label: "Lecture", label: "", recordings: [rec], parts: 1 };
  out.plain = St.dayCardHTML(day, S.courses[0]);
  rec.cpu_offer = true;
  out.offer = St.dayCardHTML(day, S.courses[0]);
  await A["tx-cpu"]({ dataset: { id: "r1" } }); await tick();
  out.calls = called("transcribe"); out.toasts = toasts.slice();
""")
    assert 'data-act="tx-cpu"' not in out["plain"]
    assert 'data-act="tx-cpu" data-id="r1"' in out["offer"] and "Transcribe on the processor (slow)" in out["offer"]
    assert "about 3 times the lecture" in out["offer"]
    assert out["calls"] == [[["r1"], True]]
    assert any("Transcribing on the processor: it can take about 3 times the lecture" in t for t in out["toasts"])


@node
def test_the_processor_s_time_is_given_in_numbers_only_for_fast_and_accurate(tmp_path):
    """"About 3 times the lecture's length" was measured with Fast & accurate (an M3's processor): another model in
    Settings gets no number."""
    out = run(tmp_path, """
  St.Mock.transcribe = (...a) => ({ ok: true, queued: 1 });
  const rec = { id: "r1", part: 0, time: "11:00", end_time: "12:00", duration_s: 3600, viewer_url: "u", status: "failed",
    error: "x", warnings: [], cpu_offer: true };
  const day = { day_key: "c|2026-11-16|lecture", date: "2026-11-16", kind: "lecture", kind_label: "Lecture", label: "", recordings: [rec], parts: 1 };
  for (const model of ["large-v3-turbo", "large-v3"]) {
    S.settings = { ...S.settings, model };
    out[model] = St.dayCardHTML(day, S.courses[0]);
    toasts.length = 0;
    await A["tx-cpu"]({ dataset: { id: "r1" } }); await tick();
    out[model + " toast"] = toasts.join("\\n");
  }
""")
    assert "about 3 times the lecture" in out["large-v3-turbo"] and "about 3 times" in out["large-v3-turbo toast"]
    assert "3 times" not in out["large-v3"] and "3 times" not in out["large-v3 toast"]
    assert "much longer than on the graphics processor" in out["large-v3"]
    assert "it takes much longer than on the graphics processor" in out["large-v3 toast"]


@node
def test_a_done_lecture_its_mac_gpu_couldnt_transcribe_again_offers_the_processor_in_its_toast(tmp_path):
    out = run(tmp_path, """
  const rec = { id: "r1", part: 0, time: "11:00", end_time: "12:00", duration_s: 3600, viewer_url: "u", status: "transcribing",
    warnings: [], mine: true };
  const day = { day_key: "c|2026-11-16|lecture", date: "2026-11-16", kind: "lecture", kind_label: "Lecture", label: "", recordings: [rec], parts: 1 };
  S.courses = [{ ...S.courses[0], days: [day] }];
  toasts.length = 0;
  window.__lsEvent({ type: "job", id: "r1", final: true, stage: "failed", status: "done", title: "EEE 215 · 16 Nov",
    error: "Your Mac's graphics processor stopped while this lecture was transcribed.", cpu_offer: true });
  out.offer = toasts.join("\\n"); out.status = rec.status;
  toasts.length = 0; rec.status = "transcribing";
  window.__lsEvent({ type: "job", id: "r1", final: true, stage: "failed", status: "done", title: "EEE 215 · 16 Nov",
    error: "Something else.", cpu_offer: false });
  out.plain = toasts.join("\\n");
""")
    assert out["status"] == "done" and "The earlier transcript is kept." in out["offer"]
    assert 'data-act="tx-cpu"' in out["offer"] and "Transcribe on the processor (slow)" in out["offer"]
    assert "The earlier transcript is kept." in out["plain"] and "tx-cpu" not in out["plain"]


STORAGE = """
globalThis.window = globalThis;
globalThis.location = { hash: "" };
globalThis.document = { documentElement: {}, querySelector: () => null, querySelectorAll: () => [], addEventListener() {},
  getElementById: () => null };
require(%(i18n)s);
const S = { mode: "app", view: { name: "settings" }, boot: { app: { tray: false, ai_provider: "claude" } }, settings: { model: "large-v3-turbo" } };
// a Mac: Turbo's MLX copy in use; Small only as the processor's copy from 5.0.1 (not "ready" for the GPU), with a
// GPU download of it not finished: 500 MB in all; Medium nowhere
const storage = { ok: true, usage: { speech_models: 2.1e9 }, free_gb: 80, data_dir: "/Users/x", codex: { bytes: 0, in_use: false },
  catalog: { cuda: {}, llm: [], speech: [{ id: "large-v3-turbo", label: "Fast & accurate", size_mb: 1617, ready: true, own: true, disk_mb: 1617 },
    { id: "medium", label: "Medium", size_mb: 1525, ready: false, own: false, disk_mb: 0 },
    { id: "small", label: "Small", size_mb: 481, ready: false, own: true, disk_mb: 500 }] } };
window.Studia = { S, A: {}, I: (n) => `[${n}]`, SPIN: () => "(spin)", esc: (s) => String(s ?? "").replace(/"/g, "&quot;"), onEvents: {}, mocks: {},
  toast() {}, renderView() {}, render() {}, renderTop() {}, modal() {}, closeModal() {}, skeleton: () => "(skeleton)", sq: { about: () => "" },
  call: (name) => Promise.resolve(name === "storage" ? storage : { ok: true }) };
require(%(setup)s);
const St = window.Studia, tick = () => new Promise((r) => setTimeout(r, 5));
(async () => {
  St.settingsParts.removable(); await tick();
  process.stdout.write(JSON.stringify({ removable: St.settingsParts.removable() }), () => process.exit(0));
})().catch((e) => { console.error(e); process.exit(1); });
"""


@node
def test_storage_on_a_mac_offers_to_remove_a_model_s_processor_copy_with_both_copies_size(tmp_path):
    script = tmp_path / "storage.js"
    script.write_text(STORAGE % {"i18n": json.dumps(str(WEB / "i18n.js")), "setup": json.dumps(str(WEB / "setup.js"))},
                      encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    html = json.loads(r.stdout)["removable"]
    assert re.findall(r'data-act="del-component" data-id="([^"]+)"', html) == ["speech:small"]
    assert "500 MB · not in use" in html and "481 MB" not in html          # (what removing it frees: both copies)
    assert "Hugging Face" not in html


@node
def test_home_says_once_that_a_mac_s_small_became_fast_and_accurate(tmp_path):
    out = run(tmp_path, """
  St.Mock.update_settings = (patch) => { calls.push(["update_settings", patch]); return { ok: true, settings: { ...S.settings, ...patch } }; };
  S.settings = { mac_model_raised: "new" };
  St.go({ name: "home" }); await tick();
  out.before = view();
  await A["mac-raised-ok"](); await tick();
  out.sent = called("update_settings"); out.after = view();
""")
    said = "Fast &amp; accurate now transcribes on your Mac's graphics processor; it downloads once, 1.6 GB."
    assert said in out["before"].replace("&#39;", "'") and said not in out["after"].replace("&#39;", "'")
    assert out["sent"] == [[{"mac_model_raised": "done"}]]
