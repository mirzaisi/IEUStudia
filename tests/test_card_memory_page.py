"""The queue bar while IEUStudia paused the queue itself, because the graphics card's memory stayed full
(jobs.JobManager._wait_for_card): it says why and what to do for as long as the queue is paused. Before, that was only
in a toast that went after a few seconds: a student back after the waits saw "Paused" and "Your PC may sleep until you
continue.", and may have thought they paused it. A pause of the student's own says what a pause does, as before.
app.js in node, and the bar in Edge for where the words break."""

import json

from edge_page import browser
from edge_page import run as edge
from test_v4_pages import node, run

from studia import i18n

NOTE = ("Paused: the graphics card's memory stayed full. Close programs that use it (games, video editors, virtual "
        "machines), then press Continue.")
SLEEP = "Your PC may sleep until you continue."


@node
def test_the_queue_bar_says_why_the_app_paused_the_queue(tmp_path):
    out = run(tmp_path, """
  const NOTE = %s;
  const bar = { innerHTML: "", hidden: false, offsetHeight: 40, style: {}, dataset: {}, contains: () => false,
    classList: { add: (c) => { if (c === "hidden") bar.hidden = true; }, remove: (c) => { if (c === "hidden") bar.hidden = false; },
      toggle() {}, contains: (c) => c === "hidden" && bar.hidden }, querySelector: () => null, querySelectorAll: () => [] };
  els["#queue"] = bar;
  const shown = () => plain(bar.innerHTML.replace(/<[^>]*>/g, " ").replace(/\\s+/g, " ").trim());
  const job = { id: "r1", title: "EEE 215 · lecture", stage: "transcribing", progress: 0.4, step: "turn", detail: NOTE };
  const batch = { finished: 0, done: 0, failed: 0, total: 1 };
  ev({ type: "queue", jobs: [job], batch, paused: true, pause_note: NOTE });
  out.card = shown(); out.html = plain(bar.innerHTML);
  ev({ type: "queue", jobs: [{ ...job, step: "transcribe", detail: "Transcribing passage 5 of 10" }], batch, paused: false, pause_note: "" });
  out.going = shown();
  ev({ type: "queue", jobs: [job], batch, paused: true, pause_note: "" });     // the student's own pause
  out.own = shown();
  ev({ type: "queue", jobs: [job], batch, paused: true });                    // an older Python says nothing about it
  out.older = shown();
""" % json.dumps(NOTE))
    # (the bar's second line still says what a pause does; the reason is a line of its own under the bar's row)
    assert NOTE in out["card"] and SLEEP in out["card"]
    assert '<div class="q-why">' in out["html"] and f"<span>{NOTE}</span></div>" in out["html"]
    assert "Transcribing passage 5 of 10" in out["going"] and NOTE not in out["going"]
    for own in (out["own"], out["older"]):
        assert SLEEP in own and NOTE not in own


@browser
def test_the_reason_is_not_cut_and_leaves_the_bars_row_as_it_was(tmp_path):
    """At 1280 by 800 and 1024 by 640, in English and Turkish: the reason and what to do are all there, on at most two
    lines under the bar's row (beside its buttons it had 320 px at 1024 wide: three lines, cut), and the row itself,
    the lecture's title and its second line, are as they are without it."""
    tr = i18n.table("tr")
    body = """
    const notes = { en: %s, tr: %s };
    const job = { id: "r1", title: "EEE 215 · 13 Oct 11:00", stage: "transcribing", progress: 0.4, step: "turn", detail: "" };
    const batch = { finished: 0, done: 0, failed: 0, total: 1 };
    const box = (s) => { const e = $(s); return e ? e.getBoundingClientRect() : { width: 0, height: 0 }; };
    const look = async (note) => { window.__lsEvent({ type: "queue", jobs: [job], batch, paused: true, pause_note: note }); await tick(80);
      const w = $(".q-why span");
      return { text: w ? w.textContent : "", cut: !!w && (w.scrollWidth > w.clientWidth + 1 || w.scrollHeight > w.clientHeight + 1),
        lines: w ? Math.round(w.getBoundingClientRect().height / parseFloat(getComputedStyle(w).lineHeight)) : 0,
        row: Math.round(box(".q-main").height), title: Math.round(box(".q-main .q-title").width),
        detail: Math.round(box(".q-main .q-detail").width) }; };
    out.en = [await look(""), await look(notes.en)];
    t.load({ lang: "tr", table: %s }); St.render();
    out.tr = [await look(""), await look(notes.tr)];
    window.__lsEvent({ type: "queue", jobs: [], batch: {} });
""" % (json.dumps(NOTE), json.dumps(tr[NOTE], ensure_ascii=False), json.dumps(tr, ensure_ascii=False))
    for size in ("1280,800", "1024,640"):
        out = edge(tmp_path, body, size=size)
        for lang in ("en", "tr"):
            own, why = out[lang]
            assert not own["text"] and why["text"] == (NOTE if lang == "en" else tr[NOTE]), (size, lang, out[lang])
            assert not why["cut"] and 1 <= why["lines"] <= 2, (size, lang, out[lang])
            assert all(abs(why[k] - own[k]) <= 1 for k in ("row", "title", "detail")), (size, lang, out[lang])
