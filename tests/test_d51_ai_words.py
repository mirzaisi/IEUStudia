"""5.1.0, the owner's choices of 20 Dec 2026 (in node, with app.js, effort.js and chatauto.js; and plans.model_shown):
(A) the AI model and the reasoning level stay two pickers with the real model names, in words that can't be mixed up:
in Turkish a level says it is how long it thinks ("Orta düşünme", as the offline model's "Düşünme kapalı"), so the box's
"Sonnet · Orta düşünme" can't read as a medium Sonnet, the five levels read apart, and they are not the speech model's
"Medium"; the models' hints are the same words everywhere (no "heavy" beside a level the warnings call heavy); the
video checks' level (ux.md M6) says what it is for. The values saved stay as they were, so nobody's choice changes.
(B) the line under an answer saying how much it read and wrote shows only under a heavy answer (ux.md D6)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n, plans

WEB = Path(i18n.__file__).parent / "web"
node = pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
TR = json.dumps(i18n.table("tr"), ensure_ascii=False)

HARNESS = r"""
const web = %(web)s;
const stub = () => new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => "" : k === "length" ? 0 : stub(),
  apply: () => stub(), construct: () => stub() });
globalThis.window = globalThis;
const els = {};
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "querySelector" ? (s) => els[s] || stub()
  : k === "getElementById" ? () => null
  : k === "querySelectorAll" ? () => []
  : k === "addEventListener" ? () => {} : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;
for (const f of ["i18n.js", "icons.js", "app.js", "effort.js", "chatauto.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
S.system.ai = { available: true, provider: "claude", label: "Claude", efforts: ["low", "medium", "high", "xhigh", "max"] };
S.settings = { ...(S.settings || {}), ai_model: "sonnet", ai_effort: { "claude.chat": "medium", "claude.verify": "low" } };
const TR = %(tr)s;
const out = {};
(async () => {
%(body)s
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "words.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "tr": TR, "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


LEVELS = ["low", "medium", "high", "xhigh", "max"]


@node
def test_the_levels_read_apart_from_the_models_and_from_each_other_in_turkish(tmp_path):
    out = run(tmp_path, """
  const levels = ["low", "medium", "high", "xhigh", "max", "off", "on"];
  out.en = levels.map(St.effortName);
  S.chat.draft = { auto: true, effort: "medium", model: "" };
  out.enBtn = St.chatModelBtn();
  t.load({ lang: "tr", table: TR });
  out.tr = levels.map(St.effortName);
  out.speech = t("Medium");                          // the speech model's "Medium": its own word
  out.trBtn = St.chatModelBtn();
  out.settings = St.aiLevelsHTML(S.system, S.settings, "");
  out.verify = St.effortField("mkv", "verify", "", { attrs: 'data-mk="verify_effort"' });
  out.plan = St.effortField("mk", "plan", "", { attrs: 'data-mk="effort"' });
""")
    # English: the vendors' own names, as before
    assert out["en"] == ["Low", "Medium", "High", "Extra high", "Max", "Thinking off", "Thinking on"]
    assert ">Sonnet · Medium<" in out["enBtn"]
    # Turkish: each level says what it is, the five all different, in the offline model's pattern
    tr = out["tr"]
    assert tr[:5] == ["Kısa düşünme", "Orta düşünme", "Uzun düşünme", "Çok uzun düşünme", "En uzun düşünme"]
    assert tr[5:] == ["Düşünme kapalı", "Düşünme açık"] and len(set(tr)) == 7
    assert out["speech"] == "Orta"                       # (not changed for the speech model)
    assert ">Sonnet · Orta düşünme<" in out["trBtn"] and "Düşünme süresi: Orta düşünme" in out["trBtn"]
    # Settings: the real model names, one word for the most capable everywhere ("ağır" was also a heavy level)
    s = out["settings"]
    for name in ("Haiku (en hafif)", "Sonnet (önerilen)", "Opus (en iyi sonuç, en çok kullanım)"):
        assert name in s
    assert "ağır" not in s and "Akıl yürütme" not in s
    # what is saved is the same as before: the levels' values and the models'
    for v in LEVELS:
        assert f'<option value="{v}"' in s and f'<option value="{v}"' in out["plan"]
    for v in ("haiku", "sonnet", "opus"):
        assert f'<option value="{v}"' in s
    # M6: the video checks' own level, said as what it is for, beside the plan's "Düşünme süresi"
    assert "Bulduğu videoları kontrol ederken düşünme süresi" in out["verify"] and 'data-mk="verify_effort"' in out["verify"]
    assert '<div class="t">Düşünme süresi</div>' in out["plan"]
    assert "Kısa düşünme (varsayılan)" in out["verify"] and "Orta düşünme (varsayılan)" in out["plan"]


@node
def test_the_heavy_level_question_and_the_saved_labels_read_well_in_turkish(tmp_path):
    out = run(tmp_path, """
  t.load({ lang: "tr", table: TR });
  out.ask = t("Use {level} reasoning?", { level: St.effortName("xhigh") });
  out.keep = t("Keep {level}", { level: St.effortName("medium") });
  out.label = St.modelLabel("Claude Opus, extra high effort");
  out.gpt = St.modelLabel("ChatGPT, low reasoning");
""")
    assert out["ask"] == "Çok uzun düşünme kullanılsın mı?" and out["keep"] == "Orta düşünme kalsın"
    assert out["label"] == "Claude Opus, çok uzun düşünme" and out["gpt"] == "ChatGPT, kısa düşünme"


def test_a_plan_s_progress_names_the_level_as_the_page_does(monkeypatch):
    monkeypatch.setattr("studia.ai.provider", lambda: "claude")
    assert plans.model_shown("sonnet", "medium") == "Sonnet · Medium"
    i18n.set_language("tr")
    try:
        assert plans.model_shown("sonnet", "medium") == "Sonnet · Orta düşünme"
        assert plans.model_shown("haiku", "max") == "Haiku · En uzun düşünme"
        assert plans.model_shown("opus", "") == "Opus"
    finally:
        i18n.set_language("en")


@node
def test_the_usage_line_shows_only_under_a_heavy_answer(tmp_path):
    """D6: "≈ 37 pages read · 1 page written" under every answer was noise and a cost worry each time. It shows when
    the answer read about 92 pages or more (60,000 tokens: what the new chat's dialog calls a lot to read; cached
    reading counts, as a whole course's chat reads it all again for each question) or wrote about 12 pages or more."""
    out = run(tmp_path, """
  const u = (i, c, r, o) => ({ input_tokens: i, cache_creation_input_tokens: c, cache_read_input_tokens: r, output_tokens: o });
  const cases = {
    usual: u(9, 24100, 0, 412),              // a lecture read, a short answer
    again: u(9, 140, 24100, 600),            // the next question of that chat
    course: u(12, 160000, 0, 900),           // a whole course read for the first question
    courseAgain: u(9, 300, 158000, 700),     // and again for the next one (from the cache)
    edge: u(0, 59999, 0, 7999),              // just under both
    long: u(9, 3000, 0, 9000),               // a long answer written
    none: {},
  };
  out.heavy = Object.fromEntries(Object.entries(cases).map(([k, v]) => [k, St.heavyAnswer(v)]));
  S.view = { name: "chat" };
  S.chat.data = { id: "c1", messages: Object.entries(cases).map(([k, v], i) => ({ seq: i + 1, role: "assistant", text: "Answer " + k, status: "done", usage: v })) };
  const node = { outerHTML: "" };
  els["#chat-msgs"] = { querySelector: () => node, scrollHeight: 0, scrollTop: 0, clientHeight: 0 };
  out.lines = {};
  for (const m of S.chat.data.messages) { St.renderChatMsg(m); out.lines[m.text.slice(7)] = /class="tok"/.test(node.outerHTML); }
  St.renderChatMsg(S.chat.data.messages[2]);
  out.course = node.outerHTML;
""")
    assert out["heavy"] == {"usual": False, "again": False, "course": True, "courseAgain": True, "edge": False,
                            "long": True, "none": False}
    assert out["lines"] == out["heavy"]
    assert "≈246 pages read · 1 page written" in out["course"]          # (the words as before, the tokens on hover)
    assert "tokens read" in out["course"]
