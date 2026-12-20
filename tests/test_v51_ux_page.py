"""5.1, plain words before finals, on the page (in node, as test_v4_ux.py and test_connect_cli_page.py run it): the
Codex way folded under "Other ways to connect"; Claude Code is "Claude's helper app", ready without a version, and
connected says the plan; the commands to type only after two failed installs; NVIDIA's download starts from its hint;
a quiet recording's old dBFS note is worded again by its code; Report a problem in place of the logs."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from test_connect_cli_page import HARNESS as SETUP_HARNESS
from test_connect_cli_page import _step
from test_v4_ux import run

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
TR = json.dumps(i18n.table("tr"), ensure_ascii=False)


# ------------------------------------------------------------------ the setup's AI step and Settings → AI
AI = SETUP_HARNESS + """
const fresh = { available: false, version: "", logged_in: false, plan: "", email: "", job: {}, test: {}, login: {},
  plan_status: { ok: null, label: "", note: "" } };
(async () => {
  // the setup's AI step: four choices, the Codex one folded away; open while it is the choice
  S.mode = "setup"; U.step = 3; U.ch = { ai: "chatgpt", llm: "qwen3-1.7b" };
  U.st = { verdict: { recommended_llm: "qwen3-1.7b", gpu: false }, catalog: { speech: [], llm: [] } };
  U.ai = null;
  out.step = St.setupHTML();
  U.ch.ai = "codex"; out.stepCodex = St.setupHTML();
  // Settings → AI with Claude: not set up, set up and signed out, connected with Max
  S.mode = "app"; S.boot.app.ai_provider = "claude";
  U.ai = { claude: { ...fresh } }; out.none = card();
  U.ai = { claude: { ...fresh, available: true, version: "2.1.318" } }; out.signedOut = card();
  U.ai = { claude: { ...fresh, available: true, version: "2.1.318", logged_in: true, plan: "max",
    plan_status: { ok: true, label: "Claude Max", note: "" } } };
  out.max = card();
  U.ai.claude.plan_status = { ok: true, label: "Anthropic Console (API)", note: "" }; out.api = card();
  // the commands to type: not after one failed install, after two (ai_setup's job: manual)
  U.ai = { claude: { ...fresh, job: { state: "error", error: "Installing Claude Code did not work: x", failed: 1, manual: false } } };
  out.failedOnce = card();
  U.ai.claude.job = { ...U.ai.claude.job, failed: 2, manual: true }; out.failedTwice = card();
  // Codex: connected through it, and its commands always there
  S.boot.app.ai_provider = "codex";
  U.ai = { codex: { ...fresh, available: true, version: "0.157.0", logged_in: true, models: [] } };
  out.codex = card();
  t.load({ lang: "tr", table: %(tr)s });
  S.boot.app.ai_provider = "claude";
  U.ai = { claude: { ...fresh, available: true, version: "2.1.318", logged_in: true, plan: "max",
    plan_status: { ok: true, label: "Claude Max", note: "" } } };
  out.maxTr = card();
  console.log(JSON.stringify(out));
  process.stdout.write("", () => process.exit(0));
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_ai_choices_and_claudes_helper_app_in_plain_words(tmp_path):
    path = tmp_path / "page.js"                    # (as test_connect_cli_page's _run, with the Turkish table too)
    path.write_text(AI % {"i18n": json.dumps(str(WEB / "i18n.js")), "setup": json.dumps(str(WEB / "setup.js")),
                          "which": json.dumps("claude"), "tr": TR}, encoding="utf-8")
    out = json.loads(subprocess.run(["node", str(path)], capture_output=True, text=True, encoding="utf-8",
                                    check=True, timeout=60).stdout)
    step = out["step"]
    # four main choices; the Codex card under "Other ways to connect", last and closed
    assert step.index('data-id="chatgpt"') < step.index('data-id="claude"') < step.index('data-id="local"') \
        < step.index('data-id="none"') < step.index('class="su-other"') < step.index('data-id="codex"')
    assert "Other ways to connect" in step and '<details class="su-other" >' in step
    assert "ChatGPT for developers (Codex)" in step and "through the Codex CLI" not in step
    assert '<details class="su-other" open>' in out["stepCodex"]              # (chosen: open)
    # Settings: Codex last, in its own group of the menu
    assert '<optgroup label="Other ways to connect"><option value="codex" >ChatGPT for developers (Codex)</option></optgroup>' \
        in out["none"]
    # Claude's helper app: the step, its button and the status say it plainly
    assert "Claude&#39;s helper app (Claude Code) isn&#39;t set up yet." in out["none"] or \
        "Claude's helper app (Claude Code) isn't set up yet." in out["none"]
    assert "IEUStudia sets up Claude's free helper app (Claude Code) for you." in out["none"]
    tool = _step(out["none"], "claude:tool")
    assert "<b>Claude helper</b>" in tool and "Set it up" in tool and "Install Claude Code" not in tool
    assert "Claude's helper app is set up, but you aren't signed in yet." in out["signedOut"]
    ready = _step(out["signedOut"], "claude:tool")
    assert '<span title="Claude Code 2.1.318">Ready</span>' in ready and "Version" not in ready
    # connected: the plan, no version (that is in the hover text)
    assert '<div class="d" title="Claude Code 2.1.318">Connected: Claude Max plan.</div>' in out["max"]
    assert "Connected to Claude." in out["api"] and "Anthropic Console (API) plan" not in out["api"]
    assert '<div class="d" title="Codex CLI 0.157.0">Connected: ChatGPT (through Codex).</div>' in out["codex"]
    assert "Bağlı: Claude Max planı." in out["maxTr"] and "Claude yardımcısı" in out["maxTr"]
    # the commands to type: Claude's only after two failed installs, Codex's always
    assert "Rather do it yourself?" not in out["none"] and "Rather do it yourself?" not in out["failedOnce"]
    assert "Rather do it yourself?" in out["failedTwice"] and "irm https://claude.ai/install.ps1 | iex" in out["failedTwice"]
    assert "Rather do it yourself?" in out["codex"] and "npm install -g @openai/codex" in out["codex"]


# ------------------------------------------------------------------ NVIDIA's download from its hint
GPU = """
  globalThis.setTimeout = later;
  require(web + "/setup.js");
  S.settings = { theme: "system", text_size: 100, device: "auto", capture_slides: true, ask_before_closing: true, min_duration_s: 60,
    write_srt: true, keep_audio: false, quiz_questions: 15, cards_per_day: 20, ai_model: "sonnet", plan_model: "", verify_model: "haiku",
    ai_model_light: "haiku", ai_effort: {}, output_dir: "C:/x" };
  S.system.gpu = { available: true, name: "NVIDIA GeForce RTX 3060", vram_mb: 6144, libraries: false, used: false, fits: true,
    old: false, failed: false, cuda_mb: 560 };
  S.boot = { app: { onboarded: true, tray: true } }; S.profiles = [];
  S.view = { name: "settings" }; S.set5.sec = "sec-tx";
  St.renderView(); await tick(); St.renderView();
  out.tx = els["#view"].innerHTML;
  const note = St.topNotes().find((n) => n.id === "gpu");
  out.note = [note.label, note.desc];
  const dl = [];
  St.mocks.setup_download = (ids) => { dl.push(ids); return { ok: true }; };
  note.run(); await tick();
  out.dl = dl; out.overlay = overlay();
  St.renderView(); out.busy = els["#view"].innerHTML;
  St.onEvents.setup({ id: "cuda", state: "done" }); St.onEvents.setup({ id: "", state: "idle", ok: true }); await tick();
  S.system.gpu = { ...S.system.gpu, libraries: true, used: true };
  St.renderView(); out.after = els["#view"].innerHTML;
  out.notesAfter = St.topNotes().map((n) => n.id);
  delete S.system.gpu.cuda_mb; S.system.gpu.libraries = false; S.system.gpu.used = false;
  out.noSize = St.gpuDownloadButton();
"""


@node
def test_nvidias_download_starts_from_its_hint(tmp_path):
    out = run(tmp_path, GPU)
    tx = out["tx"]
    assert "needs a one-time download from NVIDIA before it can transcribe" in tx and "Run setup again" not in tx
    assert 'data-act="gpu-download"' in tx and "Download now (560 MB)" in tx
    assert out["note"][0] == "Graphics card not set up"
    assert "(560 MB). Click to download it now." in out["note"][1] and "Run setup again" not in out["note"][1]
    assert out["dl"] == [["cuda"]]                                   # NVIDIA's files alone, not the whole setup
    assert "NVIDIA graphics card support (from NVIDIA)" in out["overlay"] and "Cancel" in out["overlay"]
    assert 'data-act="dl-open"' in out["busy"] and "Downloading…" in out["busy"] and 'data-act="gpu-download"' not in out["busy"]
    assert "one-time download" not in out["after"] and "gpu" not in out["notesAfter"]
    assert "Download now<" in out["noSize"] and "MB" not in out["noSize"]


# ------------------------------------------------------------------ a quiet recording's note, by its code
QUIET = """
  const old = { code: "quiet", level: "info", message: "The recording is very quiet (-38.2 dBFS); the volume was boosted ×3.2 before transcription." };
  out.en = [St.warnText(old), St.warnText({ code: "noisy", level: "warning", message: "There is a lot of background noise." }), St.warnText({})];
  t.load({ lang: "tr", table: %(tr)s });
  out.tr = St.warnText(old);
  t.load({ lang: "en", table: {} });
  // a lecture's row: its note's hover text
  const rec = { id: "r1", part: 1, time: "10:30", end_time: "11:18", duration_s: 2900, status: "done", warnings: [old, { code: "noisy", level: "warning", message: "Noise." }],
    warn_level: "warning", anomalies: [], replaced: false };
  const day = { day_key: "m|2026-12-01|lecture", date: "2026-12-01", label: "Tuesday, 1 December 2026", kind: "lecture", parts: 1, duration_s: 2900, any_done: true, recordings: [rec] };
  out.card = St.dayCardHTML(day, { id: "m", show_mode: "all" });
"""


@node
def test_an_old_quiet_note_loses_its_dbfs(tmp_path):
    out = run(tmp_path, QUIET.replace("%(tr)s", TR))
    assert out["en"] == ["The recording was very quiet, so IEUStudia made it louder before transcribing.",
                         "There is a lot of background noise.", ""]
    assert out["tr"] == "Kaydın sesi çok kısıktı; IEUStudia yazıya dökmeden önce sesi yükseltti."
    assert "dBFS" not in out["card"] and "made it louder" in out["card"] and "Noise." in out["card"]


# ------------------------------------------------------------------ Report a problem
REPORT = """
  globalThis.setTimeout = later;
  require(web + "/setup.js");
  require(web + "/contact.js");
  const calls = [];
  els["#splash .splash-actions"] = null; els["#splash .splash-said"] = null;      // (the app is up: no start-up screen)
  St.mocks.problem_report = () => { calls.push("report"); return { ok: true, copied: true, text: "IEUStudia 5.1.0, Windows-11\\nStart-up: fine" }; };
  S.boot = { app: { onboarded: true, tray: true }, version: "5.1.0" }; S.update = {};
  out.about = St.settingsParts.about();
  await A["problem-report"](); await tick();
  out.dialog = els["#overlay"].innerHTML;
  await A.logs(); await tick();
  St.mocks.problem_report = () => ({ ok: true, copied: false, text: "IEUStudia 5.1.0" });
  await A["problem-report"](); await tick();
  out.notCopied = overlay();
  out.calls = calls;
  // the start-up screen: said under its buttons, with who to send it to (the sidebar's links don't show yet)
  const said = []; els["#splash .splash-actions"] = { insertAdjacentHTML: (where, h) => said.push(h) };
  St.mocks.problem_report = () => ({ ok: true, copied: true, text: "IEUStudia 5.1.0" });
  await A["problem-report"](); await tick();
  out.splash = said.join("");
"""


@node
def test_report_a_problem_in_place_of_the_logs(tmp_path):
    out = run(tmp_path, REPORT)
    assert 'data-act="problem-report"' in out["about"] and "Report a problem" in out["about"]
    assert 'data-act="logs"' not in out["about"] and ">Logs<" not in out["about"]
    d = out["dialog"]
    assert "Report a problem" in d and "Details copied. Paste them into your message when you ask for help." in d
    assert "IEUStudia 5.1.0, Windows-11" in d and "readonly" in d                 # the student sees what they send
    assert 'data-act="logs"' in d and "Open the log folder" in d                # (the folder: one click away)
    # who to send it to: both links, named, opened by the app (5.1, the owner's call)
    send = d.split('class="ct-send"')[1].split("</div>")[0]
    assert "Send it to me:" in send and "Instagram</button>" in send and "LinkedIn</button>" in send
    assert 'data-url="https://www.instagram.com/mirzaisi"' in send and 'data-url="https://www.linkedin.com/in/mirzaisi/"' in send
    assert send.count('data-act="url"') == 2
    assert "Copy it from the box yourself" in out["notCopied"]
    assert out["calls"] == ["report"]                       # (the second one: its own stand-in, not copied)
    s = out["splash"]
    assert "Details copied." in s and "Message me." in s and 'data-act="url"' in s and "instagram.com" in s


def test_the_start_up_screen_offers_report_a_problem():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    assert 'data-act="problem-report">${I("alert-circle", "sm")} ${t("Report a problem")}' in app
    assert 't("Open logs")' not in app and '"Open logs"' not in app
