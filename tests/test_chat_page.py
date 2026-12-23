"""A chat on the page (app.js + chatfiles.js run in node against the browser preview's stand-ins): the files the
student adds to a new chat stay with it, and its first question waits until they are added."""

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
const listeners = {}, els = {};                         // els: the page's elements a test reads (by selector)
globalThis.document = new Proxy({}, { get: (t, k) => k === "compatMode" ? "CSS1Compat"
  : k === "querySelector" ? (s) => els[s] || stub()
  : k === "addEventListener" ? (n, f) => { (listeners[n] = listeners[n] || []).push(f); } : stub() });
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.navigator = { userAgent: "node", platform: "Win32" };
globalThis.addEventListener = () => {}; globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
const later = setTimeout;
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0;      // no boot, no polling
globalThis.FileReader = class { readAsDataURL(b) { b.arrayBuffer().then((a) => { this.result = "data:x;base64," + Buffer.from(a).toString("base64"); this.onload(); }); } };
for (const f of ["i18n.js", "icons.js", "app.js", "effort.js", "notices.js", "chatfiles.js"]) require(web + "/" + f);
const St = globalThis.Studia, S = St.S, A = St.A;
St.aiName = () => "Claude";
const tick = (ms = 30) => new Promise((r) => later(r, ms));
const drop = (...names) => listeners.drop.forEach((f) => f({ preventDefault() {},
  dataTransfer: { types: ["Files"], files: names.map((n) => new File(["notes of " + n], n)) } }));
const DAY = "17933|x|lecture";
const draft = () => St.startDraft({ course_id: "17933", course_code: "MATH 240", days: [DAY], focus: "full", slides: false, model: "sonnet",
  labels: [{ key: DAY, n: 1, label: "Wed 14 Oct", kind: "Lecture" }] });
const names = () => ((St.mocks.chat_inputs(S.chat.draft ? { uploads: S.chat.draft.uploads } : { chat_id: S.chat.id }).uploads) || []).map((u) => u.name);
const out = {};
(async () => {
  S.view = { name: "chat" };
%(body)s
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""


def run(tmp_path, body):
    script = tmp_path / "chat.js"
    script.write_text(HARNESS % {"web": json.dumps(WEB.as_posix()), "body": body}, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_new_chat_s_first_question_waits_for_its_files(tmp_path):
    out = run(tmp_path, """
  draft(); await tick();
  const part = St.mocks.chat_upload_part; let release;
  St.mocks.chat_upload_part = (...a) => new Promise((r) => { release = () => r(part(...a)); });
  drop("big.pdf"); await tick();
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick();
  out.waiting = { draft: !!S.chat.draft, id: S.chat.id, uploading: St.chatUploading() };
  release(); await tick(100);
  out.added = { uploading: St.chatUploading(), files: names() };
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick(100);
  out.sent = { draft: !!S.chat.draft, id: !!S.chat.id };
""")
    assert out["waiting"] == {"draft": True, "id": None, "uploading": True}       # not sent while the file is added
    assert out["added"] == {"uploading": False, "files": ["big.pdf"]}
    assert out["sent"] == {"draft": False, "id": True}


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_preview_s_new_chat_keeps_its_files_after_the_first_question(tmp_path):
    out = run(tmp_path, """
  draft(); await tick();
  drop("notes.txt", "pic.png"); await tick(150);
  A["chat-suggest"]({ dataset: { text: "Check my notes" } }); await tick(100);
  out.chat = !!S.chat.id; out.files = names();
""")
    assert out["chat"] is True and sorted(out["files"]) == ["notes.txt", "pic.png"]   # (in the order they finished)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_text_pasted_with_a_picture_of_itself_is_pasted_as_text(tmp_path):
    """Word, Excel, PowerPoint and OneNote copy text with a picture of it: the question box got a "Screenshot" file
    and no text. A screenshot, Edge's Copy image (HTML and the picture) and a copied file are still added."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  draft(); await tick();
  const paste = (types, files, text) => { let stopped = false;
    const e = { target: { id: "chat-input" }, preventDefault() { stopped = true; },
      clipboardData: { types, files, getData: (k) => (k === "text/plain" ? text : "") } };
    listeners.paste.forEach((f) => f(e)); return stopped; };
  const pic = () => new File(["png"], "image.png", { type: "image/png" });
  out.office = paste(["text/plain", "text/html", "text/rtf", "Files"], [pic()], "x = 3, y = 4: what is the norm?");
  await tick(150); out.officeFiles = names();
  out.shot = paste(["Files"], [pic()], "");
  await tick(150); out.shotFiles = names();
  out.copied = paste(["text/html", "Files"], [pic()], "");
  out.blank = paste(["text/plain", "Files"], [pic()], " \\r\\n");
  out.file = paste(["text/plain", "Files"], [new File(["x"], "notes.pdf", { type: "application/pdf" })], "notes.pdf");
  out.text = paste(["text/plain"], [], "hello");
""")
    assert out["office"] is False and out["officeFiles"] == []          # the text goes into the box as usual
    assert out["shot"] is True and len(out["shotFiles"]) == 1 and out["shotFiles"][0].startswith("Screenshot ")
    assert out["copied"] is True and out["blank"] is True and out["file"] is True
    assert out["text"] is False


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_chat_s_panel_is_read_again_when_the_chat_is_opened_again(tmp_path):
    out = run(tmp_path, """
  globalThis.setTimeout = later;                         // the panel reads what the chat sees a moment after it is drawn
  const r = await St.call("chat_create", "17933", [DAY], "full", false, "sonnet", "", null, "");
  const read = St.mocks.chat_inputs; let reads = 0;
  St.mocks.chat_inputs = (...a) => { reads++; return read(...a); };
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  out.opened = reads;
  St.renderView(); await tick(300);                      // drawn again: nothing changed, not read again
  out.redrawn = reads;
  St.go({ name: "settings" }); await tick(50);
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  out.reopened = reads;
""")
    assert out == {"opened": 1, "redrawn": 1, "reopened": 2}


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_teach_chat_has_no_paperclip_or_slide_choice_and_its_panel_says_what_it_reads(tmp_path):
    """Review teach-4: a Teach me this chat reads only what the words picked point to. No paperclip, no slide picker,
    no Read everything; a file dropped on it isn't sent to the app; "What this chat sees" lists what it reads instead
    of "No transcript", "Send slides" and "Matching passages". Another chat is as before."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  els["#cf-side"] = { querySelector: () => null };
  let checks = 0; const check = St.mocks.chat_upload_check; St.mocks.chat_upload_check = (...a) => { checks++; return check(...a); };
  const r = await St.call("chat_create", "17933", [DAY], "teach", false, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  out.panel = els["#cf-side"].innerHTML;
  out.clip = St.chatAttachBtn();
  drop("notes.txt"); await tick(100);
  out.checks = checks; out.files = names();
  const o = await St.call("chat_create", "17933", [DAY], "full", false, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: o.chat.id }); await tick(300);
  out.panel2 = els["#cf-side"].innerHTML;
  out.clip2 = St.chatAttachBtn();
""")
    p = out["panel"]
    assert "What it reads" in p and "Week04_Student.pdf, pages 11–13" in p and "with its picture" in p
    assert "Lecture of Wed 14 Oct, part 1, 18:41" in p and "It reads only the pages and lecture minutes" in p
    for gone in ("No transcript", "Send slides", "Matching passages", "Course slides from IEULearn", "Your files",
                 "Read everything", "Transcript of"):
        assert gone not in p, gone
    assert "Instructions for Claude" in p and "cf-total" in p
    assert out["clip"] == ""
    assert out["checks"] == 0 and out["files"] == []                    # refused before anything is sent
    assert "Matching passages" in out["panel2"] and "What it reads" not in out["panel2"]
    assert "cf-attach" in out["clip2"] and "Course slides from IEULearn" in out["panel2"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_a_lot_to_read_warning_is_for_the_first_question_only(tmp_path):
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  els["#cf-side"] = { querySelector: () => null };
  const r = await St.call("chat_create", "17933", [DAY, "17933|y|lecture"], "full", false, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  out.before = els["#cf-side"].innerHTML;
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick(300);
  out.after = els["#cf-side"].innerHTML;
""")
    assert "A lot to read: about" in out["before"]                 # about 64k tokens with the first question
    assert "A lot to read: about" not in out["after"] and "cf-total" in out["after"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_read_everything_has_its_switch_its_cost_and_its_progress(tmp_path):
    """"Read everything" (chatread.py): on for the whole course, its switch and what it reads in the panel, the chat's
    progress while the pages are read, what an answer says it read, and a stop that keeps what was read."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  els["#cf-side"] = { querySelector: () => null };
  const course = await St.call("chat_create", "17933", [DAY], "course", false, "sonnet", "", null, "", null);
  out.auto = course.chat.read;
  St.go({ name: "chat", chatId: course.chat.id }); await tick(300);
  out.panel = els["#cf-side"].innerHTML;
  const off = await St.call("chat_create", "17933", [DAY], "full", false, "sonnet", "", null, "", null);
  St.go({ name: "chat", chatId: off.chat.id }); await tick(300);
  out.panelOff = els["#cf-side"].innerHTML;
  const now = Date.now() / 1000;
  const reading = (parts) => St.chatReadingHTML({ seq: 2, status: "streaming", text: "", usage: { reading: { done: 1, total: 3, pages: 30, read: 12, eta: 130, at: now, parts } } }).body;
  const pdf = (name, pages) => ({ name, kind: "course", pages });
  out.progress = reading([{ n: 2, from: 11, to: 20, size: 10, files: [pdf("Week04_Student.pdf", [3, 4, 5, 6, 7, 9, 12, 13, 14, 15])], started: now - 65.4, noted: 4, words: 300, try: 1 },
    { n: 3, from: 21, to: 30, size: 10, files: [pdf("Week05_Student.pdf", [1]), pdf("Week06_Student.pdf", [2, 3]), pdf("Week07_Student.pdf", [4])], started: now - 3, noted: 0, words: 0, try: 2 }]);
  out.others = reading([{ n: 1, size: 9, files: [{ name: "video", kind: "video", pages: [1, 2, 3, 4] }, { name: "L2 · Tuesday, 30 September 2026", kind: "lecture", lecture: 2, date: "2026-09-30", pages: [1, 2, 3, 4, 5] }], started: now - 30, noted: 0, words: 850, try: 1 }]);
  out.waiting = reading([{ n: 2, from: 11, to: 20, size: 10, names: [], started: now - 120, noted: 0, try: 1, retry: { why: "dropped", wait: 10, until: now + 7.6, split: true } },
    { n: 3, from: 21, to: 30, size: 10, names: [], started: now - 20, noted: 0, try: 1, retry: { why: "service", status: 502, wait: 12, until: now + 12, split: false } }]);
  out.oldProgress = St.chatReadingHTML({ seq: 2, status: "streaming", text: "", usage: { reading: { done: 1, total: 3, pages: 30, read: 12 } } }).body;
  out.failed = St.chatReadingHTML({ seq: 2, status: "error", text: "", usage: { read: { pages: 289, read: 240, done: 4, total: 5, failed: true, tries: 4 } } }).foot;
  out.closed = St.chatReadingHTML({ seq: 2, status: "stopped", text: "", usage: { reading_kept: { pages: 289, read: 120, done: 4, total: 10 } } }).body;
  out.reopened = St.chatReadingHTML({ seq: 2, status: "streaming", text: "", usage: { reading_kept: { pages: 289, read: 120 } } }).body;
  out.foot = St.chatReadingHTML({ seq: 2, status: "done", text: "x", usage: { read: { pages: 30, read: 30, cached: 4, done: 3, total: 3 } } }).foot;
  out.again = St.chatReadingHTML({ seq: 4, status: "done", text: "x", usage: { read: { pages: 30, again: true } } });
  out.stopped = St.chatReadingHTML({ seq: 2, status: "stopped", text: "", usage: { read: { pages: 30, read: 12, stopped: true } } }).body;
  // the whole course with a lecture that doesn't fit whole: the panel says it is read in parts, the others go whole
  const realInputs = St.mocks.chat_inputs;
  St.mocks.chat_inputs = (sp) => { const r = realInputs(sp);
    r.days = r.days.map((d, i) => ({ ...d, as: i ? "full" : "notes", pieces: i ? 0 : 9 }));
    r.read = { ...r.read, on: true, pages: 24, lectures: 9, lecture_days: 1, batches: 1, tokens: 30000, output: 4000 }; return r; };
  const both = await St.call("chat_create", "17933", [DAY, "17933|y|lecture"], "course", false, "sonnet", "", null, "", null);
  St.go({ name: "chat", chatId: both.chat.id }); await tick(300);
  out.lectures = els["#cf-side"].innerHTML;
  St.mocks.chat_inputs = realInputs;
  out.big = St.effortBig.read({ batches: 3, tokens: 90000 });
  out.small = St.effortBig.read({ batches: 1, tokens: 9000 });
""")
    assert out["auto"]["on"] and out["auto"]["auto"] and out["auto"]["pages"] == 15
    assert 'data-act="cf-read"' in out["panel"] and "checked" in out["panel"].split('data-act="cf-read"')[1][:40]
    assert "goes through the 15 pages that don" in out["panel"] and "15 read first" in out["panel"]
    assert "Notes of the pages read first" in out["panel"]
    assert "Turn on Read everything" in out["panelOff"] and "15 read first" not in out["panelOff"]
    assert "full transcript" in out["panel"] and "highlights only" not in out["panel"]     # the whole course: whole
    lectures = out["lectures"]
    assert "read in parts first: its notes go with each question" in lectures and "full transcript" in lectures
    assert "1 lecture doesn&#39;t fit whole next to the rest: Claude reads it in parts before it answers" in lectures
    assert "The other 1 go whole." in lectures
    assert "Among them: 1 lecture that doesn&#39;t fit whole, in 9 pieces of its transcript." in lectures
    # while the pages are read: which pages each part has, since when (its clock ticks on the page), how many came,
    # about how long the rest takes, and that Stop keeps them; never a bar without a word
    progress = out["progress"]
    assert "Reading your slides and files: 12 of 30 pages" in progress and 'width:40%' in progress
    assert "Part 2 of 3 · Week04_Student.pdf p. 3–7, 9, 12–15 · " in progress and ">1:05</span> · 4 of 10 pages noted" in progress
    assert "Part 3 of 3 · Week05_Student.pdf p. 1, Week06_Student.pdf p. 2–3, … · " in progress
    # (a lecture named in the page's language: its own name is the AI's, in English)
    assert "Part 1 of 3 · 4 slides from the video, L2 · Wed 30 Sep (5 pieces of its transcript) · " in out["others"]
    assert "about 850 words written" in out["others"]
    assert "Claude is looking at the pages · try 2" in progress
    assert "about 2 minutes left" in progress and "Stop keeps every page read so far: asking again reads only the rest." in progress
    # waiting to ask again after a dropped connection, or after the service's own failure: said, with a countdown
    assert "Part 2 of 3 · The connection to Claude dropped. Asking again in <span data-until=" in out["waiting"]
    assert ">8</span> s, in two smaller parts." in out["waiting"]
    assert "Claude had a problem on its side (error 502). Asking again in " in out["waiting"]
    assert "Reading your slides and files: 12 of 30 pages" in out["oldProgress"]         # an older app's news
    assert out["failed"].count("240 of 289 pages were read and kept: asking again reads only the 49 still missing.") == 1
    assert "IEUStudia had tried that part 4 times." in out["failed"]
    # the app closed while reading: said at the next start like a stop (still reading: the next news shows it)
    assert "Stopped while reading the slides." in out["closed"]
    assert "120 of 289 pages were read and kept: asking again reads only the 169 still missing." in out["closed"]
    assert out["reopened"] == ""
    assert "Went through all 30 pages first" in out["foot"] and "4 read before" in out["foot"]
    assert out["again"] == {"body": "", "foot": ""}                   # a follow-up that reused the notes: nothing to say
    assert "Stopped while reading the slides." in out["stopped"]
    assert "12 of 30 pages were read and kept: asking again reads only the 18 still missing." in out["stopped"]
    assert "about 138 pages before the answer" in out["big"] and out["small"] == ""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_read_everything_on_by_itself_asks_before_a_question_only_when_it_is_huge(tmp_path):
    """Walkthrough 7: "Read everything?" stopped the first question with words a student doesn't know. On by itself,
    a usual reading goes without a question (the line above the box says it, Change turns it off); a huge one asks
    once, in plain words: Answer without them turns it off for that chat, closing sends nothing, and once said yes it
    isn't asked again."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  const kept = {};
  globalThis.localStorage = { getItem: (k) => (k in kept ? kept[k] : null), setItem: (k, v) => { kept[k] = String(v); } };
  const asked = [];
  St.modal = (html) => { asked.push(html); };
  St.closeModal = () => { const h = St.onModalClose; St.onModalClose = null; if (h) h(); };
  let big = false;                                       // a huge reading: as the app counts it (estimate and panel)
  const bigger = (r) => (big && r && r.read ? { ...r, read: { ...r.read, pages: 300, batches: 6, tokens: 200000 } } : r);
  const est = St.Mock.chat_estimate, inputs = St.mocks.chat_inputs;
  St.Mock.chat_estimate = (...a) => bigger(est(...a)); St.mocks.chat_inputs = (...a) => bigger(inputs(...a));
  const course = async (huge) => { big = huge; St.startDraft({ course_id: "17933", course_code: "MATH 240", days: [DAY], focus: "course", slides: false,
    model: "sonnet", labels: [{ key: DAY, n: 1, label: "Wed 14 Oct", kind: "Lecture" }] }); await tick(300); };
  // a usual reading (15 pages, about 61k): sent at once, read on
  await course(false);
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick(200);
  out.usual = { sent: !S.chat.draft, asked: asked.length, on: S.chat.data && S.chat.data.read.on };
  // a huge one: asked; closing the question sends nothing
  await course(true);
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick(100);
  out.first = asked.length; out.ask = asked[0] || "";
  St.closeModal(); await tick(100);
  out.closed = { draft: !!S.chat.draft, id: S.chat.id };
  // Answer without them: sent, with Read everything off for that chat
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick(100);
  window.__eff.no(); await tick(200);
  out.without = { draft: !!S.chat.draft, read_all: S.chat.data && S.chat.data.read_all, asked: asked.length };
  // Read them first: sent with it on, and not asked again
  await course(true);
  A["chat-suggest"]({ dataset: { text: "Explain Bayes" } }); await tick(100);
  window.__eff.yes(); await tick(200);
  out.yes = { read_all: S.chat.data && S.chat.data.read_all, on: S.chat.data && S.chat.data.read.on, asked: asked.length };
  await course(true);
  A["chat-suggest"]({ dataset: { text: "And the posterior?" } }); await tick(200);
  out.again = { sent: !S.chat.draft, asked: asked.length };
""")
    assert out["usual"] == {"sent": True, "asked": 0, "on": True}             # not stopped: decided quietly
    assert out["first"] == 1 and "Read 300 pages first?" in out["ask"] and "Read everything" not in out["ask"]
    assert "It uses a lot of your plan once." in out["ask"] and "Answer without them" in out["ask"]
    assert "Read them first" in out["ask"] and "tokens" not in out["ask"]
    assert out["closed"] == {"draft": True, "id": None}                        # closed: nothing sent
    assert out["without"] == {"draft": False, "read_all": False, "asked": 2}
    assert out["yes"] == {"read_all": None, "on": True, "asked": 3}
    assert out["again"] == {"sent": True, "asked": 3}                          # once said yes: not asked again


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_files_move_onto_the_question_they_went_with(tmp_path):
    """The owner's report: a file added and Enter pressed stayed above the box, as if it hadn't gone. It goes on the
    question (as ChatGPT shows it, a click opens it), the row above the box empties, and a file removed later is said
    to be removed on the questions it went with. Before a question, a line above the box says what it sends; under a
    sent question, what went with it (Claude's follow-ups: what it still had, not sent again)."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  els["#chat-msgs-inner"] = {};
  draft(); await tick();
  drop("notes.txt"); await tick(150);
  out.before = St.chatFilesRowHTML();
  A["chat-suggest"]({ dataset: { text: "Check my notes" } }); await tick(300);
  const c = S.chat.data, q1 = c.messages[0];
  out.q1files = (q1.usage.files || []).map((f) => f.name);
  out.rowAfter = St.chatFilesRowHTML();
  out.page = els["#chat-msgs-inner"].innerHTML;
  out.q1 = St.chatSentHTML(q1);
  A["chat-stop"](); await tick(100);                       // (the preview's answer: not waited for)
  A["chat-suggest"]({ dataset: { text: "And question 2?" } }); await tick(300);
  const q2 = c.messages.find((m) => m.role === "user" && m.text === "And question 2?");
  out.q2 = St.chatSentHTML(q2); out.q2files = q2.usage.files || [];
  A["chat-stop"](); await tick(100);
  drop("b.txt"); await tick(300);
  out.added = St.chatFilesRowHTML();
  const id = q1.usage.files[0].id;
  await A["cf-remove"]({ dataset: { id } }); await tick(100);
  out.removed = St.chatSentHTML(q1);
""")
    assert "notes.txt" in out["before"]
    assert "With your next question: 2 slide files from IEULearn · 1 file you added" in out["before"]
    assert out["q1files"] == ["notes.txt"]
    assert "notes.txt" not in out["rowAfter"]                          # not above the box any more
    assert 'class="msg-files"' in out["page"] and 'class="bubble md"' in out["page"]
    assert "notes.txt" in out["page"].split('class="bubble md"')[0]
    assert 'data-ref="upload:' in out["q1"]["top"] and 'class="x"' not in out["q1"]["top"]     # opens; no remove on it
    assert "Sent with it: 2 slide files from IEULearn · 1 file you added" in out["q1"]["foot"]
    assert "Week04_Student.pdf" in out["q1"]["foot"] and "What this chat sees" in out["q1"]["foot"]
    assert out["q2files"] == [] and out["q2"]["top"] == ""
    assert "Claude still had: 2 slide files from IEULearn · 1 file you added" in out["q2"]["foot"]
    assert "weren&#39;t sent again" in out["q2"]["foot"]
    assert "b.txt" in out["added"] and "notes.txt" not in out["added"]
    assert "With your next question: 2 slide files from IEULearn · 2 files you added" in out["added"]
    assert "cf-chip gone" in out["removed"]["top"] and "Removed from this chat" in out["removed"]["top"]
    # a screen reader says it too (not only the tooltip and the struck-through name)
    assert '<span class="cf-sr"> (Removed from this chat)</span>' in out["removed"]["top"]
    assert "Removed from this chat" in out["removed"]["foot"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_what_went_with_a_question_reaches_it_even_before_the_page_has_it(tmp_path):
    """The app says what went with a question in the answer's news, which can come before chat_send's reply: kept
    for the question, and shown on it once it is there. The offline model's line says it read matching passages."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  const r = await St.call("chat_create", "17933", [DAY], "full", true, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  const send = St.mocks.chat_send;
  St.mocks.chat_send = (id, text) => { const x = send(id, text); const sent = x.sent; delete x.sent;
    window.__lsEvent({ type: "chat", chat_id: id, seq: x.seq, state: "streaming", text: "", asked: { seq: x.user_seq, sent } }); return x; };
  A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } }); await tick(300);
  const q = S.chat.data.messages.find((m) => m.role === "user");
  out.foot = St.chatSentHTML(q).foot;
  out.local = St.chatSentHTML({ role: "user", usage: { sent: { how: "search", ai: "local", video: [], slides: [{ id: "w4", name: "Week04_Student.pdf" }], files: [] } } }).foot;
  out.pages = St.chatSentHTML({ role: "user", usage: { sent: { how: "sent", ai: "chatgpt", video: [{ key: DAY, label: "x", count: 12 }], slides: [], files: [], pages: 3 } } }).foot;
""")
    assert "Sent with it: 12 slides from Wed 14 Oct · 2 slide files from IEULearn" in out["foot"]
    assert "12 slides from the video of Wed 14 Oct" in out["foot"]
    assert "Read the matching passages of: Week04_Student.pdf" in out["local"]          # (one file: by its name, r4-chat)
    assert "12 slides from Wed 14 Oct · 3 pages in full" in out["pages"]
    assert "3 pages in full, as they mattered for this question" in out["pages"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_pages_sent_with_a_follow_up_are_not_said_to_be_kept(tmp_path):
    """Claude kept the slides from an earlier question, but "Read everything"'s pages went with this one: the line
    says them apart, and the hover text says the pages went now."""
    out = run(tmp_path, """
  const line = (sent) => St.chatSentHTML({ role: "user", usage: { sent } }).foot;
  const video = [{ key: DAY, label: "Wed 14 Oct", count: 14 }];
  out.both = line({ how: "kept", ai: "claude", video, slides: [], files: [], pages: 2 });
  out.kept = line({ how: "kept", ai: "claude", video, slides: [], files: [] });
  out.only = line({ how: "sent", ai: "claude", video: [], slides: [], files: [], pages: 2 });
""")
    assert "Claude still had: 14 slides from Wed 14 Oct. Sent with it: 2 pages in full" in out["both"]
    assert "still had: 14 slides from Wed 14 Oct · 2 pages" not in out["both"]
    assert "The pages in full went with this question." in out["both"]
    assert "Claude still had: 14 slides from Wed 14 Oct<" in out["kept"] and "pages in full" not in out["kept"]
    assert "Sent with it: 2 pages in full" in out["only"] and "still had" not in out["only"]
    assert "caret" in out["kept"]                                    # a chevron says the line opens


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_question_waits_for_the_files_still_being_added_to_its_chat(tmp_path):
    """Enter while a file is still being added to a chat (not only a new one): the question waits for it, so the file
    goes on it. Another chat's question doesn't wait for it."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  const r = await St.call("chat_create", "17933", [DAY], "full", false, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  const part = St.mocks.chat_upload_part; let release;
  St.mocks.chat_upload_part = (...a) => new Promise((res) => { release = () => res(part(...a)); });
  drop("big.pdf"); await tick();
  A["chat-suggest"]({ dataset: { text: "What is in it?" } }); await tick(100);
  out.waiting = { questions: S.chat.data.messages.length, here: St.chatUploading(S.chat.id), other: St.chatUploading("another") };
  release(); await tick(200);
  A["chat-suggest"]({ dataset: { text: "What is in it?" } }); await tick(300);
  const q = S.chat.data.messages.find((m) => m.role === "user");
  out.sent = { files: ((q && q.usage.files) || []).map((f) => f.name), row: St.chatFilesRowHTML() };
""")
    assert out["waiting"] == {"questions": 0, "here": True, "other": False}
    assert out["sent"]["files"] == ["big.pdf"] and "big.pdf" not in out["sent"]["row"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_try_again_keeps_what_went_with_the_question_asked_again(tmp_path):
    """Try again: the news of what went with the question asked again can come before chat_retry's reply, while the
    page still shows the failed question of the same seq. The new question gets it all the same."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  const r = await St.call("chat_create", "17933", [DAY], "full", false, "sonnet", "", null, "");
  St.go({ name: "chat", chatId: r.chat.id }); await tick(300);
  const c = S.chat.data;
  c.messages = [{ seq: 1, role: "user", text: "Q", status: "done", usage: {} }, { seq: 2, role: "assistant", text: "", status: "error", usage: {} }];
  c.running = false;
  const sent = { how: "sent", ai: "claude", video: [], slides: [{ id: "w4", name: "Week04_Student.pdf" }], files: [] };
  St.mocks.chat_retry = (id, seq) => {
    window.__lsEvent({ type: "chat", chat_id: id, seq, state: "streaming", text: "", asked: { seq: seq - 1, sent } });
    return { ok: true, user_seq: seq - 1, seq, removed_from: seq - 1, question: "Q", files: [] };
  };
  await A["chat-retry"]({ dataset: { seq: "2" } }); await tick(100);
  const q = c.messages.find((m) => m.role === "user");
  out.sent = (q.usage || {}).sent || null;
  out.foot = St.chatSentHTML(q).foot;
""")
    assert out["sent"] and out["sent"]["slides"] == [{"id": "w4", "name": "Week04_Student.pdf"}]
    assert "Sent with it: Week04_Student.pdf" in out["foot"]          # (one file: by its name, r4-chat)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_clicking_what_goes_shows_those_files_in_the_panel_even_when_it_is_open(tmp_path):
    """The line above the box opens "What this chat sees" on the groups that list what goes. When the panel is open
    already (a wide window), a click still shows them: scrolled to, flashed and focused."""
    out = run(tmp_path, """
  globalThis.setTimeout = later;
  const shown = [];
  els[".chat-layout"] = { classList: { toggle() {} } };
  els["#cf-side"] = { innerHTML: "", querySelector: () => null,
    querySelectorAll(sel) {
      return [...this.innerHTML.matchAll(/class="cf-group" data-g="(\\w+)"/g)].map((m) => ({ dataset: { g: m[1] }, offsetWidth: 0,
        classList: { add: (k) => shown.push(m[1] + ":" + k), remove() {} }, focus() { out.focused = m[1]; }, scrollIntoView() { out.scrolled = m[1]; } }));
    } };
  draft(); await tick();
  drop("notes.txt"); await tick(200);
  A["chat-suggest"]({ dataset: { text: "Check my notes" } }); await tick(300);
  St.chatSideRender(); await tick(300);
  const row = St.chatFilesRowHTML();
  out.to = (row.match(/data-to="([^"]*)"/) || [])[1] || "";
  A["cf-side-open"]({ dataset: { to: out.to } }); await tick(300);
  out.first = shown.splice(0);
  A["cf-side-open"]({ dataset: { to: out.to } }); await tick(100);      // open already: shown again
  out.again = shown.splice(0);
  A["cf-side-open"](); await tick(100);                                  // (opened by other means: nothing flashed)
  out.plain = shown.splice(0);
""")
    assert out["to"] == "slides,files"
    assert out["first"] == ["slides:flash", "files:flash"] == out["again"]
    assert out["scrolled"] == "slides" and out["focused"] == "slides"
    assert out["plain"] == []


# a chat's message list as the page has it: its height grows as an answer's words come (each drawing of a message
# adds 100 px), its view is scrollTop … scrollTop + clientHeight; the button that goes down sits in #chat-jump
SCROLLER = """
  globalThis.katex = require(web + "/vendor/katex/katex.min.js"); require(web + "/math.js");
  let top = 0;                                           // (as a browser does: never past the bottom)
  const box = { id: "chat-msgs", scrollHeight: 1000, clientHeight: 400, glides: [],
    get scrollTop() { return top; }, set scrollTop(v) { top = Math.max(0, Math.min(v, box.scrollHeight - box.clientHeight)); },
    closest: (s) => (s === "#chat-msgs" ? box : null),
    querySelector: () => { const n = {}; Object.defineProperty(n, "outerHTML", { set(h) { box.scrollHeight += 100; box.drawn = h; } }); return n; },
    scrollTo(o) { box.glides.push(o.behavior); box.scrollTop = o.top; } };
  const jump = { dataset: {}, innerHTML: "", querySelector: () => null };
  const input = { id: "chat-input", value: "", style: {}, scrollHeight: 20, focus() { input.focused = true; }, setSelectionRange() {} };
  Object.assign(els, { "#chat-msgs": box, "#chat-jump": jump, "#chat-msgs-inner": {}, "#chat-input": input, "#chat-quote": {}, "#chat-head": {} });
  const fire = (type, e) => (listeners[type] || []).forEach((f) => f(e));
  const scrollTo = (top) => { box.scrollTop = top; fire("scroll", { target: box }); };
  const bottom = () => box.scrollHeight - box.clientHeight;
  const enter = (text) => { input.value = text; fire("keydown", { key: "Enter", target: input, preventDefault() {} }); };
  const sent = [];
  const send = St.Mock.chat_send;
  St.Mock.chat_send = (id, text) => { sent.push(text); return send(id, text); };
  const r = await St.call("chat_create", "17933", [DAY], "full", false, "sonnet", "", null, "");
  S.view = { name: "home" };                             // (the chat is opened from another page)
  St.go({ name: "chat", chatId: r.chat.id }); await tick(100);
  const words = (seq, text, state = "streaming") => window.__lsEvent({ type: "chat", chat_id: r.chat.id, seq, state, text });
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_an_answer_being_written_is_followed_only_while_the_view_is_at_the_bottom(tmp_path):
    """The owner: while an answer is written the chat jumped to the bottom with every word, so it couldn't be scrolled
    up. Now it follows only while the view is at the bottom; scrolled up it stays exactly where it is (a round button
    says the answer is being written and goes down); back at the bottom it follows again. Sending a question and
    opening a chat go to the bottom."""
    out = run(tmp_path, SCROLLER + """
  out.opened = [box.scrollTop, bottom()];
  enter("What is on the quiz?"); await tick();
  out.sentDown = box.scrollTop === bottom();
  words(2, "Bayes"); out.follows = [box.scrollTop === bottom(), jump.dataset.state];
  fire("wheel", { type: "wheel", deltaY: -120, target: box });    // the wheel turns up: no pull down before the scroll
  words(2, "Bayes' theorem"); out.wheel = box.scrollTop === bottom();
  scrollTo(300);
  words(2, "Bayes' theorem is"); words(2, "Bayes' theorem is on it");
  out.stays = box.scrollTop; out.writing = [jump.dataset.state, jump.innerHTML];
  scrollTo(bottom() - 5);                                          // a few pixels from the bottom: following again
  words(2, "Bayes' theorem is on it, surely"); out.again = [box.scrollTop === bottom(), jump.dataset.state];
  scrollTo(100);
  words(2, "Bayes' theorem is on it, surely.", "done");
  out.done = [box.scrollTop, jump.dataset.state, jump.innerHTML];
  A["chat-jump"](null);
  out.jumped = [box.glides, box.scrollTop === bottom(), jump.dataset.state];
  scrollTo(0);
  globalThis.matchMedia = (q) => ({ matches: /reduce/.test(q), addEventListener() {} });
  A["chat-jump"](null);
  out.calm = [box.glides.length, box.scrollTop === bottom()];
  scrollTo(50);
  enter("And question 2?"); await tick();
  out.sentAgain = [box.scrollTop === bottom(), jump.dataset.state];
""")
    assert out["opened"][0] == out["opened"][1]                       # a chat opens at its bottom
    assert out["sentDown"] and out["follows"] == [True, ""]
    assert out["wheel"] is False
    assert out["stays"] == 300                                        # scrolled up: not moved by the new words
    w = out["writing"][1]                     # (the words of the answer's own line; its name says what it does too)
    assert out["writing"][0] == "writing" and "<span>AI is answering…</span>" in w and 'data-act="chat-jump"' in w
    assert 'aria-label="AI is answering… Jump to the latest message"' in w and "is writing" not in w
    assert out["again"] == [True, ""]
    assert out["done"][0] == 100 and out["done"][1] == "down"          # written: the round button only
    assert "is writing" not in out["done"][2] and 'aria-label="Jump to the latest message"' in out["done"][2]
    assert out["jumped"] == [["smooth"], True, ""]
    assert out["calm"] == [1, True]                                   # reduced motion: no glide
    assert out["sentAgain"] == [True, ""]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_scrolled_up_over_a_drawing_the_next_words_leave_the_view_where_it_is(tmp_path):
    """Review: with the pointer over a drawing, the wheel goes to the drawing's frame, so the page hears no wheel and
    its scroll event may come after the next words: they pulled the view back down. The view moved up from where
    following last put it, so it stays; sending a question still goes down."""
    out = run(tmp_path, SCROLLER + """
  enter("What is on the quiz?"); await tick();
  words(2, "Bayes"); out.follows = box.scrollTop === bottom();
  box.scrollTop = bottom() - 200;                                  // scrolled up, no wheel and no scroll event yet
  const up = box.scrollTop;
  words(2, "Bayes' theorem"); words(2, "Bayes' theorem is on it");
  out.stays = [box.scrollTop === up, jump.dataset.state];
  words(2, "Bayes' theorem is on it.", "done");
  enter("And question 2?"); await tick();
  out.sent = box.scrollTop === bottom();
  words(4, "Yes"); out.followsAgain = box.scrollTop === bottom();
""")
    assert out["follows"] is True
    assert out["stays"] == [True, "writing"]
    assert out["sent"] is True and out["followsAgain"] is True


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_sent_question_is_drawn_as_markdown_and_ask_about_this_quotes_above_it(tmp_path):
    """The owner: copied formatting stays formatted, and "Ask about this" quotes the words picked in an answer above
    the question box. The quote goes to the AI as a Markdown quote above the question; the sent question shows it
    drawn (with its formulas), its HTML escaped; a plain question reads as before."""
    out = run(tmp_path, SCROLLER + """
  enter("What is on the quiz?\\nAnd when?"); await tick();
  out.plain = els["#chat-msgs-inner"].innerHTML;
  words(2, "Bayes' theorem.", "done");
  out.can = St.chatCanAsk();
  out.quoted = St.chatQuote("**Bayes' theorem**: $P(A\\\\mid B)$\\n\\n- the prior\\n- the posterior");
  out.card = els["#chat-quote"].innerHTML; out.focused = !!input.focused;
  A["chat-quote-x"](); out.removed = els["#chat-quote"].innerHTML;
  St.chatQuote("**Bayes' theorem**: $P(A\\\\mid B)$\\n\\n- the prior\\n- the posterior");
  enter("Why <b>this</b> one? <img src=x onerror=alert(1)>"); await tick();
  out.sent = sent;
  out.page = els["#chat-msgs-inner"].innerHTML;
  out.after = [els["#chat-quote"].innerHTML, S.chat.quotes[r.chat.id] || null, input.value];
  S.chat.draft = { labels: [] }; out.draft = St.chatCanAsk(); S.chat.draft = null;
""")
    plain = out["plain"]
    assert '<div class="bubble md"><p>What is on the quiz?<br>And when?</p></div>' in plain
    assert out["can"] is True and out["quoted"] is True and out["focused"]
    card = out["card"]
    assert 'class="chat-quote"' in card and "<b>Bayes&#39; theorem</b>" in card and 'class="katex"' in card
    assert "<li>the prior</li>" in card and 'data-act="chat-quote-x"' in card and "Remove the quote" in card
    assert out["removed"] == ""
    assert out["sent"][1] == ("> **Bayes' theorem**: $P(A\\mid B)$\n>\n> - the prior\n> - the posterior\n\n"
                              "Why <b>this</b> one? <img src=x onerror=alert(1)>")
    q = out["page"].split('<div class="msg user"')[-1]
    assert "<blockquote>" in q and "<b>Bayes&#39; theorem</b>" in q and 'class="katex"' in q and "<li>the posterior</li>" in q
    assert q.index("</blockquote>") < q.index("Why")                    # the quote above the question's words
    assert "&lt;b&gt;this&lt;/b&gt;" in q and "<img" not in q and "&lt;img src=x onerror=alert(1)&gt;" in q
    assert out["after"] == ["", None, ""]                               # sent: the quote and the box are empty
    assert out["draft"] is False                                        # a new chat has no answer to ask about


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_sent_question_keeps_its_indentation_empty_lines_and_underscores(tmp_path):
    """Review: drawn as Markdown, a question lost what pre-wrap showed before: the spaces at a line's start (code pasted
    without fences), extra empty lines, and "__init__" turned bold. They show as typed again; an answer is unchanged."""
    out = run(tmp_path, SCROLLER + """
  enter("for i in range(3):\\n    print(i)\\n\\n\\n\\nwhat does __init__ do, or _x_?"); await tick();
  out.q = els["#chat-msgs-inner"].innerHTML.split('<div class="msg user"').pop();
  out.answer = LSRender.md("what does __init__ do, or _x_?");
""")
    assert ('<div class="bubble md"><p>for i in range(3):<br>    print(i)</p><br><br>'
            "<p>what does __init__ do, or _x_?</p></div>") in out["q"]
    assert out["answer"] == "<p>what does <b>init</b> do, or <i>x</i>?</p>"      # (the AI's answers: as before)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_command_is_sent_without_the_quote_which_waits(tmp_path):
    """Review: with a quote waiting, "/quiz 5" went as "> …\\n\\n/quiz 5": no longer a command (chatquiz.COMMAND and
    chatactions.js look at the question's start), so no quiz. A command goes as typed and the quote stays."""
    out = run(tmp_path, SCROLLER + """
  enter("What is on the quiz?"); await tick();
  words(2, "Bayes' theorem.", "done");
  St.chatQuote("**Bayes' theorem**");
  enter("/quiz 5"); await tick();
  out.sent = sent; out.kept = [S.chat.quotes[r.chat.id] || null, !!els["#chat-quote"].innerHTML];
""")
    assert out["sent"][-1] == "/quiz 5"
    assert out["kept"] == [["**Bayes' theorem**"], True]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_up_to_five_quotes_wait_together_and_a_sixth_is_refused(tmp_path):
    """The owner (16 Dec): picking a second "Ask about this" dropped the first. Up to 5 wait together, each with its own
    ×, the same words once; a sixth says so and is not added. They go as one Markdown quote each, in the order picked."""
    out = run(tmp_path, SCROLLER + """
  enter("What is on the quiz?"); await tick();
  words(2, "Bayes' theorem.", "done");
  out.adds = ["one", "two", "two", "three", "four", "five", "six"].map((w) => St.chatQuote(w));
  out.list = S.chat.quotes[r.chat.id].slice(); out.cards = (els["#chat-quote"].innerHTML.match(/class="chat-quote"/g) || []).length;
  A["chat-quote-x"]({ dataset: { i: "1" } });
  out.afterX = S.chat.quotes[r.chat.id].slice();
  enter("Explain these"); await tick();
  out.sent = sent[sent.length - 1]; out.left = S.chat.quotes[r.chat.id] || null;
""")
    assert out["adds"] == [True, True, True, True, True, True, False]
    assert out["list"] == ["one", "two", "three", "four", "five"] and out["cards"] == 5
    assert 'toast(t("Up to {n} quotes go with one question. Remove one to add another.", { n: QUOTES_MAX }), "warning")' in (WEB / "app.js").read_text(encoding="utf-8")
    assert out["afterX"] == ["one", "three", "four", "five"]
    assert out["sent"] == "> one\n\n> three\n\n> four\n\n> five\n\nExplain these"
    assert out["left"] is None

@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_size_watch_follows_the_page_drawn_again_and_ctrl_wheel_is_no_scroll(tmp_path):
    """Review: back on a chat from another page, the chat is drawn by renderView: the size watch kept watching the old,
    removed list, so a picture loading or the box growing no longer kept a following view at the bottom. And Ctrl with
    the wheel (zoom) stopped following, though the view did not move."""
    out = run(tmp_path, "globalThis.__watched = [];"
              "globalThis.ResizeObserver = class { constructor(f) { this.f = f; } observe(x) { __watched.push(x.id || 'inner'); } disconnect() {} };"
              + SCROLLER + """
  box.nodeType = 1; els["#chat-msgs-inner"].nodeType = 1;          // (elements: what the watch takes)
  const before = __watched.length;
  St.go({ name: "home" }); St.go({ name: "chat", chatId: r.chat.id }); await tick(100);
  out.rewatched = __watched.slice(before);
  enter("What is on the quiz?"); await tick();
  fire("wheel", { type: "wheel", deltaY: -120, ctrlKey: true, target: box });
  words(2, "Bayes"); out.zoom = box.scrollTop === bottom();
""")
    assert "chat-msgs" in out["rewatched"] and "inner" in out["rewatched"]
    assert out["zoom"] is True                                        # still following


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_a_stopped_answer_shows_what_it_wrote_with_stopped_under_it(tmp_path):
    """5.3: the owner pressed Stop, the answer stayed empty and he typed his question again. A stopped answer
    shows what it wrote with "Stopped" under it and, as the chat's last answer, Continue (sent as the next question);
    one stopped before it wrote anything says so, with Try again (its question asked again in its place). In Turkish
    too."""
    out = run(tmp_path, SCROLLER.replace("const r = await", "S.system = { ...(S.system || {}), ai: { available: true } };\n  const r = await")
              + """
  const msg = (seq) => S.chat.data.messages.find((m) => m.seq === seq);
  const drawn = (seq) => { St.renderChatMsg(msg(seq)); return box.drawn; };
  enter("Explain Bayes"); await tick();
  words(2, "Bayes turns P(B|A) around");
  words(2, "Bayes turns P(B|A) around: the prior", "stopped");
  out.part = box.drawn; out.running = S.chat.data.running; out.saved = msg(2).text;
  A["chat-suggest"]({ dataset: { text: "Go on from where you stopped." } }); await tick();
  out.sent = sent.slice(); out.older = drawn(2);
  words(4, "", "stopped");
  out.none = box.drawn;
  t.load({ lang: "tr", table: %TR% });
  out.trNone = drawn(4); out.trOlder = drawn(2);
  S.chat.data.messages = S.chat.data.messages.filter((m) => m.seq <= 2); out.trPart = drawn(2);
  t.load({ lang: "en", table: {} });
""".replace("%TR%", json.dumps(i18n.table("tr"), ensure_ascii=False)))
    part = out["part"]
    assert out["saved"] == "Bayes turns P(B|A) around: the prior" and out["running"] is False
    assert "Bayes turns P(B|A) around: the prior" in part and '<span class="pill">Stopped</span>' in part
    assert 'data-act="chat-suggest" data-text="Go on from where you stopped."' in part and "Continue" in part
    assert 'data-act="chat-copy"' in part and "Nothing was written yet." not in part
    assert out["sent"] == ["Explain Bayes", "Go on from where you stopped."]
    assert "Stopped" in out["older"] and "chat-suggest" not in out["older"]        # (an older one: no Continue)
    assert "Nothing was written yet." in out["none"] and 'data-act="chat-retry" data-seq="4"' in out["none"]
    assert "Try again" in out["none"] and "chat-copy" not in out["none"]
    assert "Durduruldu" in out["trNone"] and "Henüz bir şey yazılmamıştı." in out["trNone"] and "Tekrar dene" in out["trNone"]
    assert "Durduruldu" in out["trOlder"] and "Devam et" not in out["trOlder"]
    assert 'data-text="Kaldığın yerden devam et."' in out["trPart"] and "Devam et" in out["trPart"]
    # (5.3 screens) Continue and Try again are the next step: a normal button, not the faint ghost of Copy
    assert '<button class="btn sm ch-next" data-act="chat-suggest"' in part
    assert '<button class="btn sm ch-next" data-act="chat-retry" data-seq="4"' in out["none"]
    assert "ghost sm\" data-act=\"chat-suggest\"" not in part and "ghost sm\" data-act=\"chat-retry\"" not in out["none"]
    css = (WEB / "styles.css").read_text(encoding="utf-8")
    assert ".msg-foot .btn.ch-next { opacity: 1; }" in css and css.index(".msg-foot .btn { opacity: .7; }") < css.index(".msg-foot .btn.ch-next")


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_an_answer_stopped_before_it_wrote_anything_doesnt_say_it_went_through_the_pages(tmp_path):
    """(5.3 screens) An answer stopped after its pages were read but before it wrote a word showed "Went through all 15
    pages first" beside "Nothing was written yet.", as if something had come of them. Now only Stopped, the line and
    Try again; one stopped after it wrote something, and a done answer, still say it."""
    out = run(tmp_path, """
  const read = { pages: 15, read: 15, done: 3, total: 3 };
  out.empty = St.chatReadingHTML({ seq: 2, status: "stopped", text: "", usage: { read } });
  out.blank = St.chatReadingHTML({ seq: 2, status: "stopped", text: "  \\n", usage: { read } });
  out.part = St.chatReadingHTML({ seq: 2, status: "stopped", text: "Bayes", usage: { read } }).foot;
  out.done = St.chatReadingHTML({ seq: 2, status: "done", text: "Bayes", usage: { read } }).foot;
""")
    assert out["empty"] == {"body": "", "foot": ""} and out["blank"] == {"body": "", "foot": ""}
    assert "Went through all 15 pages first" in out["part"] and "Went through all 15 pages first" in out["done"]


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_chat_s_footer_starts_with_a_capital_in_turkish_too(tmp_path):
    """(5.3 screens) Under the box the Turkish said "kendi Claude planın kullanılır", starting with a small letter where
    the English says "Uses your own Claude plan". Now "Kullanılan: …" for Claude, ChatGPT, Codex and the offline model."""
    out = run(tmp_path, """
  t.load({ lang: "tr", table: %TR% });
  out.notes = {};
  for (const provider of ["claude", "chatgpt", "codex", "local", "other"]) {
    S.system = { ...(S.system || {}), ai: { available: true, provider } };
    out.notes[provider] = t.html("Uses {plan}", { plan: St.aiPlan() });
  }
  t.load({ lang: "en", table: {} });
  out.en = t.html("Uses {plan}", { plan: St.aiPlan() });
""".replace("%TR%", json.dumps(i18n.table("tr"), ensure_ascii=False)))
    assert out["notes"] == {"claude": "Kullanılan: kendi Claude planın", "chatgpt": "Kullanılan: kendi ChatGPT planın",
                            "codex": "Kullanılan: kendi ChatGPT planın", "local": "Kullanılan: bu bilgisayardaki çevrimdışı model",
                            "other": "Kullanılan: seçtiğin yapay zeka"}, out
    assert out["en"] == "Uses the AI you chose"
    assert 't.html("Uses {plan}", { plan: aiPlan() })' in (WEB / "app.js").read_text(encoding="utf-8")
