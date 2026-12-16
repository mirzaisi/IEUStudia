"""Cheatsheets: the pipeline with the AI replaced by a fake (topics, entries a few topics at a time, the missing items
asked for once more; resume after a failure), the checks of what the AI answers (empty, duplicate and unreadable
entries, items no entry holds), the document's HTML, and its layout on paper through the real Edge print path (A4,
three columns, the sample on one page, a formula too wide for its column made smaller)."""

import copy
import re
import sys
import types
from pathlib import Path

import pytest

import cheatsheet_sample as SAMPLE
from studia import cheatsheet as cs, studypack
from studia.plans import PlanRunner, Scope
from test_studypack import env, wait_done  # noqa: F401 - the study pack's course, files, lecture and fakes

FACTS = {"files": [{"ref": "F1", "pages": 5, "pdf": True}], "lectures": [{"ref": "L1", "parts": [{"part": 1, "slides": 0}]}],
         "span": "weeks 4–6"}


def fake_ai(log, fail_on=None, drop=("supermesh",)):
    """Answers like the AI: the sample's topics, then its entries for the topics asked for - minus the entries of
    ``drop`` (asked for again by the check), plus an empty entry, a duplicate and a formula that doesn't close."""
    hits = []

    def ask(system, prompt, model="sonnet", cancel=None, effort="", **kw):
        usage = {"usage": {"input_tokens": 1000, "output_tokens": 300}, "model": model}
        if prompt.startswith("TASK: List everything"):
            log.append(("topics", prompt))
            return copy.deepcopy(SAMPLE.TOPICS), usage
        if prompt.startswith("TASK: These items are missing"):
            log.append(("check", prompt))
            return {"topics": [{"id": "t2", "entries": [e for e in SAMPLE.ENTRIES["t2"] if e["name"] == "Supermesh"]}]}, usage
        ids = re.findall(r"^(t\d+) · ", prompt, re.M)
        log.append(("entries " + ",".join(ids), prompt))
        if fail_on and fail_on in ids:
            hits.append(1)
            if len(hits) == 1:
                raise RuntimeError("usage limit")
        ans = SAMPLE.answer_for(prompt)
        for g in ans["topics"]:
            g["entries"] = [e for e in g["entries"] if not set(map(str.lower, e["covers"])) & set(drop)]
            if g["id"] == "t1":
                g["entries"] += [{"kind": "formula", "name": "", "tex": "", "text": ""},                        # empty
                                 {**g["entries"][0], "name": "Ohm again", "tex": "v  =  i R"},                   # same formula
                                 {"kind": "formula", "name": "Broken", "tex": r"\frac{a}{b", "covers": []}]     # unreadable
        return ans, usage

    return ask


def test_cheatsheet_pipeline_end_to_end(env):  # noqa: F811
    log = []
    runner = PlanRunner(env.svc, ask=fake_ai(log))
    pid = runner.create("c", {"kind": "sheet", "weeks": [1], "files": ["r1"]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    plan = env.lib.plan(pid)
    r, data = plan["result"], plan["data"]
    assert r["kind"] == "sheet" and plan["title"] == r["title"] == SAMPLE.TOPICS["title"]
    asked = [k for k, _ in log]
    assert asked[0] == "topics" and asked[-1] == "check" and len(asked) == 4      # two batches of topics, one repair
    assert sorted(asked[1:3]) == ["entries t1,t2,t3,t4,t5,t6", "entries t7"]
    first = dict(log)["entries t1,t2,t3,t4,t5,t6"]
    assert "t1 · Basic laws: Ohm's law; power; KCL" in first and "[F1 p.1] Conditional probability" in first
    assert "supermesh" in dict(log)["check"] and "Ohm's law" not in dict(log)["check"].split("\n", 3)[1]
    assert [x["title"] for x in r["topics"]] == [x["title"] for x in SAMPLE.TOPICS["topics"]]
    assert r["entries"] == sum(len(v) for v in SAMPLE.ENTRIES.values()) and r["uncovered"] == []
    assert r["repaired"] == 1 and r["duplicates"] == 1 and r["empty"] == 2          # the broken formula had no text
    assert plan["message"].startswith(f"{r['entries']} entries")
    folder = env.tmp / "out" / "MATH 240" / "Cheatsheets"
    page = next(folder.glob("*.html")).read_text(encoding="utf-8")
    assert "Cheatsheet</span><b>Circuit analysis" in page and "data:font/woff2" in page and 'src="katex/' not in page and "file:" not in page and "StudiaSheetFit" in page
    assert "Week01.pdf" in page and "lecture 23 Sep" in page                       # the material it was made from
    assert page.index("Basic laws") < page.index("Nodal and mesh") < page.index("Sinusoids and phasors")
    assert page.index('id="t2"') < page.index("Supermesh")                         # the repaired entry in its topic
    assert env.printed and r["pdf"] == ""                                           # the fake printer makes none
    assert studypack.shown_body(env.svc, plan).startswith('<header class="cs-head">')
    assert plan["usage"]["entries"]["input_tokens"] == 2000 and plan["usage"]["check"]["input_tokens"] == 1000
    info = studypack.progress_info(data, "sheet")
    assert info["stages_done"] == ["gather", "topics", "entries", "check"] and all(c["done"] for c in info["chapters"])


def test_two_cheatsheets_with_the_same_title_on_the_same_day_keep_their_own_files(env):  # noqa: F811
    runner = PlanRunner(env.svc, ask=fake_ai([]))
    ids = [runner.create("c", {"kind": "sheet", "weeks": [1], "files": ["r1"]}) for _ in range(2)]
    for pid in ids:
        runner.start(pid)
        assert wait_done(env.lib, pid)["status"] == "done"
    files = [env.lib.plan(pid)["result"]["file"] for pid in ids]
    assert files[0] != files[1] and files[1].endswith(" (2).html")
    assert len(list((env.tmp / "out" / "MATH 240" / "Cheatsheets").glob("*.html"))) == 2


def test_a_stopped_cheatsheet_resumes_where_it_stopped(env):  # noqa: F811
    log = []
    runner = PlanRunner(env.svc, ask=fake_ai(log, fail_on="t7", drop=()))
    pid = runner.create("c", {"kind": "sheet", "weeks": [1]})
    runner.start(pid)
    p = wait_done(env.lib, pid)
    assert p["status"] == "error" and "usage limit" in p["error"]
    data = env.lib.plan(pid)["data"]
    assert "topics" in data and len(data["batches"]) == 2 and set(data["entries"]) <= {"0"}
    log.clear()
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    asked = [k for k, _ in log]
    assert "topics" not in asked and asked.count("entries t7") == 1 and "check" not in asked     # nothing was missing
    assert asked.count("entries t1,t2,t3,t4,t5,t6") == (0 if data["entries"] else 1)


def _made_on(lib, pid, day):
    with lib._lock:
        lib.db.execute("UPDATE plans SET created_at=? WHERE id=?", (f"{day}T18:29:00", pid))
        lib.db.commit()


def test_an_old_sheets_pdf_is_laid_out_again_from_its_saved_data_when_it_is_opened(env, monkeypatch):  # noqa: F811
    """A 3.2.1 sheet kept printing its symbols' meanings over the next column: Open PDF, Save PDF and Show in folder
    gave the stored PDF, and a deleted one was printed again from the stored HTML (its stylesheet inside)."""
    log = []
    runner = PlanRunner(env.svc, ask=fake_ai(log))
    pid = runner.create("c", {"kind": "sheet", "weeks": [1], "files": ["r1"]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    printed = []

    def printer(html_path, pdf_path):                    # Edge: a PDF of what the HTML holds now
        printed.append(pdf_path.name)
        pdf_path.write_bytes(b"%PDF new " + html_path.read_bytes()[-40:])
        return True

    monkeypatch.setattr(studypack, "print_pdf", printer)
    plan = env.lib.plan(pid)
    r = plan["result"]
    html_path, pdf_path = Path(r["file"]), Path(r["file"]).with_suffix(".pdf")
    html_path.write_text("<style>.cs-w > span { white-space: nowrap; }</style> 3.2.1", encoding="utf-8")
    pdf_path.write_bytes(b"%PDF old")
    old = {k: v for k, v in r.items() if k not in ("layout", "made")}      # as a sheet made before 4.0 has it
    env.lib.update_plan(pid, result={**old, "pdf": str(pdf_path)})
    _made_on(env.lib, pid, "2026-11-06")
    log.clear()
    got = studypack.make_pdf(env.svc, env.lib.plan(pid))
    assert got == pdf_path and pdf_path.read_bytes().startswith(b"%PDF new") and log == []      # no AI
    page = html_path.read_text(encoding="utf-8")
    assert "cs-wrap" in page and "nowrap; }</style> 3.2.1" not in page and "· 6 Nov 2026</div>" in page
    assert printed == [pdf_path.name + ".part"]                                  # the old one replaced when whole
    again = env.lib.plan(pid)["result"]
    assert again["layout"] == cs.layout() and again["made"] == "2026-11-06" and again["file"] == str(html_path)
    assert sorted(p.name for p in html_path.parent.iterdir() if p.suffix in (".html", ".pdf", ".part")) == \
        sorted([html_path.name, pdf_path.name])                                  # the same names, no copies
    assert "· 6 Nov 2026</div>" in studypack.shown_body(env.svc, env.lib.plan(pid))   # the app's page: its day too
    printed.clear()
    assert studypack.make_pdf(env.svc, env.lib.plan(pid)) == pdf_path and printed == []   # laid out: as it is
    html_path.unlink()
    pdf_path.unlink()                                                            # both deleted: made again
    assert studypack.make_pdf(env.svc, env.lib.plan(pid)) == pdf_path and html_path.is_file() and printed


def test_an_old_sheets_pdf_stays_when_it_cant_be_printed_again(env, monkeypatch):  # noqa: F811
    runner = PlanRunner(env.svc, ask=fake_ai([]))
    pid = runner.create("c", {"kind": "sheet", "weeks": [1], "files": ["r1"]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    r = env.lib.plan(pid)["result"]
    pdf_path = Path(r["file"]).with_suffix(".pdf")
    pdf_path.write_bytes(b"%PDF old")
    env.lib.update_plan(pid, result={**r, "pdf": str(pdf_path), "pages": 2, "layout": "1-old"})
    monkeypatch.setattr(studypack, "print_pdf", lambda h, p: False)             # Edge busy
    assert studypack.make_pdf(env.svc, env.lib.plan(pid)) == pdf_path and pdf_path.read_bytes() == b"%PDF old"
    kept = env.lib.plan(pid)["result"]
    assert kept["layout"] == "1-old" and kept["pdf"] == str(pdf_path) and kept["pages"] == 2   # tried again next time


def test_the_topics_are_checked():
    raw = {"title": "", "topics": [
        {"id": "a", "title": "One", "items": ["Ohm's law", {"name": "KCL"}, "", "ohm’s  law"],
         "sources": {"files": [{"ref": "F1", "pages": [4, 99]}, {"ref": "F9"}], "lectures": [{"ref": "L1", "part": 1, "from": "1:00"}]}},
        {"id": "b", "title": "", "items": ["no title"]},
        {"id": "c", "title": "Only repeats", "items": ["KCL"]},
        {"id": "d", "title": "Two", "items": ["KVL"]}]}
    out = cs.clean_topics(raw, FACTS)
    assert out["title"] == "Weeks 4–6" and [x["id"] for x in out["topics"]] == ["t1", "t2"]
    one = out["topics"][0]
    assert one["items"] == ["Ohm's law", "KCL"]                        # "ohm’s  law" is the same item
    assert one["sources"] == {"files": [{"ref": "F1", "pages": [4, 5]}], "lectures": [{"ref": "L1", "part": 1, "from": 60, "to": None}]}
    with pytest.raises(RuntimeError):
        cs.clean_topics({"topics": [{"title": "x", "items": []}]}, FACTS)


def test_the_sheet_holds_what_one_looks_up_for_this_exam():
    def weeks(n):
        return {**FACTS, "pack": "M", "weeks": [{"no": i + 1} for i in range(n)]}

    assert [cs.entry_target(weeks(n)) for n in (0, 1, 3, 7, 15)] == [20, 20, 60, 76, 100]
    p = cs.topics_prompt(weeks(7))
    assert "76" in p and "look up" in cs.SYSTEM
    # far over what was asked for: the longest topics lose their last items, a short one none
    raw = {"topics": [{"title": "Long", "items": [f"long {i}" for i in range(55)]}, {"title": "Short", "items": ["a", "b"]},
                      {"title": "Middle", "items": [f"middle {i}" for i in range(30)]}]}
    got = {tp["title"]: tp["items"] for tp in cs.clean_topics(raw, weeks(2))["topics"]}
    assert sum(map(len, got.values())) <= 80 and got["Short"] == ["a", "b"]
    assert got["Long"] == [f"long {i}" for i in range(len(got["Long"]))] and len(got["Middle"]) >= 28
    # signs that contradict each other are looked for in the same request
    sheet = {"title": "S", "language": "en", "topics": []}
    assert "same sign" in cs.entries_prompt(sheet, [], "M", "weeks 1-2")


def test_entries_are_checked():
    topics = [{"id": "t1", "items": ["a"]}, {"id": "t2", "items": ["b"]}]
    stats, seen = {}, set()
    raw = {"topics": [
        {"id": "t1", "entries": [
            {"kind": "law", "name": "Area", "tex": "$$A = \\pi r^2$$", "where": [{"sym": "$r$", "means": "radius (m)"},
                                                                           ["\\theta", "angle"], "x: unknown", {"sym": "", "means": "?"}],
             "when": "If r > 0", "covers": ["area"]},
            {"name": "Product", "tex": "a\times b \frac{1}{2}", "text": "costs $5 and"},       # JSON read \t and \f
            {"name": "Area again", "tex": "A=\\pi  r^{2}"},                                   # spacing aside: Area
            {"name": "Broken", "tex": "\\left( x", "text": ""},
            {"name": "Dollars inside", "tex": "x $y$"},
            {"name": "", "text": "no name, no covers"},
            "not an entry"]},
        {"id": "zz", "entries": [{"name": "Moved", "text": "to the first topic", "kind": "?"}]},
        {"id": "t2", "entries": [{"name": "Area", "tex": "A = \\pi r^2"}]}]}
    out = cs.clean_entries(raw, topics, seen, stats)
    names = [e["name"] for e in out["t1"]]
    assert names == ["Area", "Product", "Moved"] and out["t2"] == []
    area, prod, moved = out["t1"]
    assert area["kind"] == "formula" and area["tex"] == "A = \\pi r^2" and area["when"] == "r > 0"
    assert area["where"] == [{"sym": "r", "means": "radius (m)"}, {"sym": "\\theta", "means": "angle"}, {"sym": "x", "means": "unknown"}]
    assert prod["tex"] == "a\\times b \\frac{1}{2}" and prod["text"] == "costs 5 and"     # a dollar that doesn't close
    assert moved["kind"] == "concept"
    assert stats == {"duplicates": 2, "empty": 4}
    assert cs.missing_items([{"id": "t1", "items": ["area", "Product rule", "volume"]}], out) == {"t1": ["volume"]}


def test_latex_outside_a_formula_in_the_text_is_drawn():
    e = cs.clean_entry({"kind": "formula", "name": "Mesh", "tex": "[R]\\mathbf{i} = \\mathbf{v}", "text": "costs \\$5, $x$ in \\mu\\mathrm{F}",
                        "where": [{"sym": "R", "means": "branch resistance (\\Omega)"}, {"sym": "x", "means": "$x_1$ to \\omega_0^2 (k\\Omega)"}],
                        "when": "\\alpha > 0"})
    assert [w["means"] for w in e["where"]] == ["branch resistance (\\(\\Omega\\))", "$x_1$ to \\(\\omega_0^2\\) (k\\(\\Omega\\))"]
    assert e["text"] == "costs \\$5, $x$ in \\(\\mu\\mathrm{F}\\)" and e["when"] == "\\(\\alpha\\) > 0"
    page = cs.entry_html(e)
    assert "(⁠\\(\\Omega\\)⁠)" in page and "(\\Omega)" not in page      # (kept on one line with its brackets)


def test_a_long_symbol_legend_keeps_its_unit_and_a_cut_one_never_prints_latex():
    """Legends were cut at 90 characters mid-word, and a cut inside the unit's $...$ printed the LaTeX source of every
    formula in it (a real sheet: "…; $\\mathrm{A}$ for current ")."""
    long = "inductor voltage, positive at the terminal where the referenced current enters ($\\mathrm{V}$)"
    real = "real sinusoidal response amplitudes ($\\mathrm{V}$ for voltage responses; $\\mathrm{A}$ for current responses)"
    e = cs.clean_entry({"kind": "rule", "name": "Inductor", "tex": "v_L = L\\frac{di}{dt}", "text": "",
                        "where": [{"sym": "v_L", "means": long}, {"sym": "P_1", "means": real}]})
    assert [w["means"] for w in e["where"]] == [long, real]
    assert cs._line("the amplitude of the underdamped response in the series circuit", 40) == "the amplitude of the underdamped…"
    assert cs._line("current $i_1$, then $\\mathrm{A}$ for current responses", 28) == "current $i_1$, then…"
    cut = cs._line("the matrix $I_n=\\begin{bmatrix}\\mathbf{e}_1&\\cdots&\\mathbf{e}_n\\end{bmatrix}$ of columns", 60)
    assert cut == "the matrix…" and "\\begin" not in cs.entry_html({**e, "where": [{"sym": "I_n", "means": cut}]})


def test_a_formula_must_close():
    assert cs.balanced(r"\frac{a}{b} \left( \begin{pmatrix} 1 \\ 2 \end{pmatrix} \right) \{x\}")
    for bad in (r"\frac{a}{b", r"a}{", r"\begin{cases} x", r"\left( x", r"\begin{bmatrix} 1 \end{pmatrix}"):
        assert not cs.balanced(bad), bad
    assert cs.clean_tex(r"\[ \displaystyle x \]") == "x" and cs.clean_tex(r"\newcommand{\x}{1}") == ""
    # a row starting with a bracket is not a row gap (a real answer: "\\[LC]&=\mathrm{s}^2" was KaTeX's error)
    assert cs.clean_tex(r"\begin{aligned}a&=1,\\[LC]&=s^2\\[4pt] b&=2\end{aligned}") == \
        r"\begin{aligned}a&=1,\\{}[LC]&=s^2\\[4pt] b&=2\end{aligned}"


def test_topics_go_in_batches_by_their_material():
    assert cs.make_batches([10_000, 10_000, 20_000, 40_000, 1_000]) == [[0, 1], [2], [3], [4]]
    assert cs.make_batches([100] * 8, most=6) == [[0, 1, 2, 3, 4, 5], [6, 7]]
    merged = cs.merge_sources([
        {"sources": {"files": [{"ref": "F1", "pages": [1, 3]}, {"ref": "F2", "pages": [5, 5]}],
                     "lectures": [{"ref": "L1", "part": 1, "from": 0, "to": 60}]}},
        {"sources": {"files": [{"ref": "F1", "pages": [4, 6]}, {"ref": "F1", "pages": [9, 9]}],
                     "lectures": [{"ref": "L1", "part": 1, "from": 0, "to": 60}]}}])
    assert merged["files"] == [{"ref": "F1", "pages": [1, 6]}, {"ref": "F1", "pages": [9, 9]}, {"ref": "F2", "pages": [5, 5]}]
    assert len(merged["lectures"]) == 1


def sample_sheet(copies=1):
    topics, entries, seen, stats = [], {}, set(), {}
    for k in range(copies):
        for tp in SAMPLE.TOPICS["topics"]:
            tid = f"t{len(topics) + 1}"
            topics.append({**tp, "id": tid, "sources": {"files": [], "lectures": []}})
            raw = [{"id": tid, "entries": [{**e, "tex": e["tex"] + (f"+{k}" if k and e["tex"] else ""),
                                             "text": e["text"] + (f" ({k})" if k and e["text"] else "")}
                                            for e in SAMPLE.ENTRIES[tp["id"]]]}]
            entries.update(cs.clean_entries({"topics": raw}, [topics[-1]], seen, stats))
    return {"title": SAMPLE.TOPICS["title"], "topics": topics}, entries


META = {"course": "EEE 215 · Circuit Analysis I", "span": "Weeks 4–6", "date": "4 Nov 2026",
        "files": [{"name": f"Week0{n}.pdf"} for n in range(1, 8)], "lectures": [{"date": "2026-10-14"}]}


def test_the_document():
    sheet, entries = sample_sheet()
    sheet["topics"].append({"id": "t9", "title": "Empty topic", "items": ["x"]})
    entries["t2"][0] = {**entries["t2"][0], "name": "<img src=x onerror=alert(1)> **bold**"}
    body = cs.document_body(sheet, entries, META)
    assert body.startswith('<header class="cs-head"><div class="cs-title"><span class="cs-course">EEE 215 · Circuit Analysis I')
    assert "Weeks 4–6 · Week01.pdf, Week02.pdf, Week03.pdf, Week04.pdf, Week05.pdf and 2 more files · lecture 14 Oct · 4 Nov 2026" in body
    assert body.count('<section class="cs-topic"') == 7 and "Empty topic" not in body
    assert '<div class="cs-keep"><h2><span class="n">1</span>Basic laws</h2><div class="cs-e cs-rule">' in body
    assert "<b class=\"cs-n\">Ohm's law</b> <span class=\"cs-x\">\\(v = iR\\)</span>" in body      # short: in the line
    assert '<div class="cs-tex">\\[v_2 = \\frac{R_2}{R_1 + R_2}\\, v_s\\]</div>' in body           # a fraction: displayed
    assert '<div class="cs-if"><b>if</b> $R_1$⁠, $R_2$ in series, no load</div>' in body    # (its comma kept with it)
    assert '<span>\\(v_s\\) source <span class="cs-nb">voltage (V)</span></span>' in body     # (5.0: a unit stays with its word)
    assert "&lt;img src=x onerror=alert(1)&gt; <strong>bold</strong>" in body and "<img" not in body
    assert '<i class="cs-k">Method</i>' in body and '<i class="cs-k">Unit</i>' in body
    e = {"kind": "formula", "name": "n", "tex": "x", "text": "", "when": "Series RLC circuit", "covers": [],
         "where": [{"sym": "R", "means": "resistance"}, {"sym": "L", "means": "inductance"}]}
    seen = {"R"}
    one = cs.entry_html(e, seen)                       # R was explained above it in its topic
    assert "resistance" not in one and "inductance" in one and seen == {"R", "L"}
    assert "<b>if</b> series RLC circuit" in one and "<b>if</b> RLC" in cs.entry_html({**e, "when": "RLC"})
    page = cs.document_html(body, "T")
    assert page.index("katex.min.js") < page.index("StudiaSheetFit") and "body class=\"cs-page\"" in page


def _taught_sheet(env, sources):  # noqa: F811
    """A sheet of the study pack's course (week 1: Week01.pdf as F1, the lecture of 23 Sep as L1) whose topics have
    these sources."""
    facts = studypack.gather(env.lib, env.svc.settings, "c", Scope(kind="sheet", weeks=[1], files=["r1"]))
    topics = [{"id": f"t{i}", "title": f"Topic {i}", "items": ["x"], "sources": s} for i, s in enumerate(sources, 1)]
    return facts, {"title": "T", "topics": topics}


MOMENT = {"id": "s1", "kind": "exam", "text": "This will be on the midterm: the total probability rule.", "day_key": "c|2026-09-23|lecture",
          "day": "2026-09-23", "date": "2026-09-23T09:10", "part": 1, "t": 610.0, "ts": "10:10", "score": 6.0, "n": 1, "again": []}


def test_each_topic_says_where_it_was_taught_with_buttons_in_the_app_and_off_paper(env, monkeypatch):  # noqa: F811
    """4.3.0, N4: the sources a sheet's topic list keeps (and never showed) under each heading: the file's pages and
    the lecture passages, buttons in the app that open the page or the moment, text in the file, hidden on paper; a
    star where the lecturer stressed something in its passages; a sheet made before 4.3 gets it too (no AI)."""
    monkeypatch.setattr("studia.stressed.course_items", lambda lib, cid: [MOMENT, {**MOMENT, "id": "s2", "t": 3000.0},
                                                                          {**MOMENT, "id": "s3", "t": 900.0, "score": 0.6}])
    facts, sheet = _taught_sheet(env, [
        {"files": [{"ref": "F1", "pages": [1, 2]}], "lectures": [{"ref": "L1", "part": 1, "from": 250.0, "to": 2677.0}]},
        {"files": [{"ref": "F1", "pages": [2, 2]}], "lectures": [{"ref": "L1", "part": 1, "from": 0, "to": None}]}])
    taught = cs.taught_in(env.lib, env.svc.settings, facts, sheet)
    assert [m["t"] for m in taught["t1"]["stressed"]] == [610.0]        # in its passage; the weak cue doesn't count
    assert len(taught["t2"]["stressed"]) == 2 and taught["t1"]["note"] == ""
    entries = {"t1": [{"kind": "concept", "name": "Bayes", "tex": "", "text": "a rule", "where": [], "when": "", "covers": []}],
               "t2": [{"kind": "concept", "name": "Tree", "tex": "", "text": "a diagram", "where": [], "when": "", "covers": []}]}
    meta = {**cs.meta_of(facts), "taught": taught}
    app = cs.document_body(sheet, entries, meta, app=True)
    assert '<section class="cs-topic cs-stressed" id="t1">' in app and app.count('class="cs-star"') == 2
    line = re.search(r'<div class="cs-src">.*?</div>', app).group(0)
    assert re.sub(r"<[^>]+>", "", line) == "Taught in Week01 p.1–2 · 23 Sep 4:10–44:37 · ★ stressed in class"
    assert 'data-act="pr-page" data-cid="c" data-id="r1" data-page="1" data-cite="Week01.pdf p.1–2"' in line
    assert 'data-act="pr-moment" data-day="c|2026-09-23|lecture" data-part="1" data-t="250"' in line
    assert 'data-t="610" title="“This will be on the midterm' in line          # the star opens what was said
    second = re.findall(r'<div class="cs-src">.*?</div>', app)[1]           # a whole part: its day
    assert re.sub(r"<[^>]+>", "", second) == "Taught in Week01 p.2 · 23 Sep · ★ stressed in class"
    paper = cs.document_body(sheet, entries, meta)
    assert "<button" not in paper and '<span class="cs-ref">Week01 p.1–2</span>' in paper and "★ stressed" not in paper
    assert "@media print { .cs-src { display: none; } }" in cs.CSS_FILE.read_text(encoding="utf-8")
    env.lib.create_plan("old", "c", {"kind": "sheet", "weeks": [1]})      # a sheet made before 4.3: from its saved data
    env.lib.update_plan("old", status="done", data={"gather": facts, "topics": sheet, "entries": {"0": entries}})
    shown = studypack.shown_body(env.svc, env.lib.plan("old"))
    assert 'data-act="pr-page"' in shown and 'class="cs-star"' in shown


def _usual(monkeypatch, usual):
    """The course's usual class day set to ``usual`` ({kind: seconds}, any weekday; the course page's days stay the
    real ones)."""
    real = cs._usual_days
    monkeypatch.setattr(cs, "_usual_days", lambda lib, settings, cid: (lambda kind, day: usual.get(kind, 0.0),
                                                                       real(lib, settings, cid)[1]))


def test_a_topic_never_heard_in_class_is_said_so_only_when_its_weeks_lectures_are_whole(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr("studia.stressed.course_items", lambda lib, cid: [])
    only_pages = {"files": [{"ref": "F1", "pages": [2, 2]}], "lectures": []}
    facts, sheet = _taught_sheet(env, [only_pages])
    _usual(monkeypatch, {"lecture": 3600.0})
    assert cs.taught_in(env.lib, env.svc.settings, facts, sheet)["t1"]["note"] == "unheard"    # 50 of 60 min
    _usual(monkeypatch, {"lecture": 7560.0})                                                     # 50 of 126 min
    got = cs.taught_in(env.lib, env.svc.settings, facts, sheet)["t1"]
    assert got["note"] == "incomplete" and got["day"] == "2026-09-23"
    _usual(monkeypatch, {})                                                                      # no usual day yet
    assert cs.taught_in(env.lib, env.svc.settings, facts, sheet)["t1"]["note"] == "incomplete"
    _usual(monkeypatch, {"lecture": 3600.0})
    no_lectures = {**facts, "lectures": [], "days_missing": []}                                  # (files only)
    assert cs.taught_in(env.lib, env.svc.settings, no_lectures, sheet)["t1"]["note"] == ""
    untranscribed = {**no_lectures, "days_missing": [{"day_key": "c|2026-09-23|lecture", "date": "2026-09-23", "week": 1}]}
    got = cs.taught_in(env.lib, env.svc.settings, untranscribed, sheet)["t1"]
    assert (got["note"], got["day"]) == ("unread", "2026-09-23")       # a whole recording the sheet didn't read
    meta = cs.meta_of(facts)
    with_note = lambda note, day="": cs.document_body(sheet, {"t1": [{"kind": "concept", "name": "n", "tex": "", "text": "x", "where": [], "when": "", "covers": []}]},  # noqa: E731
                                                     {**meta, "taught": {"t1": {"files": [], "lectures": [], "stressed": [], "note": note, "day": day}}})
    assert '<span class="cs-unheard">not heard in the recorded lectures</span>' in with_note("unheard")
    assert '<span class="cs-gap">the recording of 21 Oct is incomplete</span>' in with_note("incomplete", "2026-10-21")
    assert '<span class="cs-gap">the lecture of 30 Sep wasn\'t read in full</span>' in with_note("unread", "2026-09-30")
    tr = cs.document_body(sheet, {"t1": [{"kind": "concept", "name": "n", "tex": "", "text": "x", "where": [], "when": "", "covers": []}]},
                          {**meta, "language": "Turkish", "taught": {"t1": {"files": [], "lectures": [], "stressed": [], "note": "incomplete", "day": "2026-10-21"}}})
    assert "Anlatıldığı yer</span> <span class=\"cs-gap\">21 Eki kaydı eksik</span>" in tr
    tr = cs.document_body(sheet, {"t1": [{"kind": "concept", "name": "n", "tex": "", "text": "x", "where": [], "when": "", "covers": []}]},
                          {**meta, "language": "Turkish", "taught": {"t1": {"files": [], "lectures": [], "stressed": [], "note": "unread", "day": "2026-09-30"}}})
    assert "<span class=\"cs-gap\">30 Eyl dersi tam okunmadı</span>" in tr


def _second_lecture(env, day=25, transcribed=False):
    """Another recorded class day of the student's in week 1 (Friday 25 Sep, 50 min), transcribed or not."""
    import datetime as dt

    from studia import store
    from studia.domain import Recording, Segment, Transcript

    rec = Recording(delivery_id=f"d{day}", course_id="c", folder_id="f", folder_path="", name="n",
                    start=dt.datetime(2026, 9, day, 9, 0), duration_s=3000, viewer_url="v")
    env.lib.merge_recordings("c", [rec], first_sync=False)
    if transcribed:
        tr = Transcript(delivery_id=f"d{day}", segments=[Segment(0, 5, "Friday: the total probability rule.", "en", 0.9)],
                        duration_s=3000, speech_s=5, language_seconds={"en": 5}, model="m", device="cpu",
                        engine_version="t", created_at=f"2026-09-{day}T12:00:00")
        env.lib.save_transcript(tr, store.save_transcript(tr))
        env.lib.set_status(f"d{day}", "done")
    return f"c|2026-09-{day}|lecture"


def test_a_topic_is_not_called_unheard_when_the_sheet_left_out_a_recorded_day_of_its_week(env, monkeypatch):  # noqa: F811
    """Review teach-1: a sheet made from picked lectures that leaves out a recorded day of the student's own section
    (here never transcribed, so never picked) didn't read that week's lectures: no "not heard" for a topic of it,
    but which lecture it didn't read."""
    monkeypatch.setattr("studia.stressed.course_items", lambda lib, cid: [])
    _second_lecture(env)
    _usual(monkeypatch, {"lecture": 3600.0})
    facts = studypack.gather(env.lib, env.svc.settings, "c", Scope(kind="sheet", weeks=[1], files=["r1"],
                                                                     days=["c|2026-09-23|lecture"], picked=True))
    assert [x["date"] for x in facts["lectures"]] == ["2026-09-23"] and facts["days_missing"] == []   # (in neither)
    sheet = {"title": "T", "topics": [{"id": "t1", "title": "Topic", "items": ["x"],
                                       "sources": {"files": [{"ref": "F1", "pages": [2, 2]}], "lectures": []}}]}
    got = cs.taught_in(env.lib, env.svc.settings, facts, sheet)["t1"]
    assert (got["note"], got["day"]) == ("unread", "2026-09-25")
    every = studypack.gather(env.lib, env.svc.settings, "c", Scope(kind="sheet", weeks=[1], files=["r1"]))
    got = cs.taught_in(env.lib, env.svc.settings, every, sheet)["t1"]      # all of them: the Friday isn't transcribed
    assert (got["note"], got["day"]) == ("unread", "2026-09-25") and every["days_missing"][0]["date"] == "2026-09-25"


def test_a_topic_is_not_called_unheard_when_its_weeks_lecture_was_cut_or_left_out(env, monkeypatch):  # noqa: F811
    """Review teach-1: a lecture the sheet read only as an excerpt (facts["cut"]) or not at all (facts["left_out"])
    doesn't count as heard; one week read whole doesn't speak for another week of the topic."""
    monkeypatch.setattr("studia.stressed.course_items", lambda lib, cid: [])
    _usual(monkeypatch, {"lecture": 3600.0})
    facts, sheet = _taught_sheet(env, [{"files": [{"ref": "F1", "pages": [2, 2]}], "lectures": []}])
    assert cs.taught_in(env.lib, env.svc.settings, facts, sheet)["t1"]["note"] == "unheard"
    for key in ("cut", "left_out"):
        got = cs.taught_in(env.lib, env.svc.settings, {**facts, key: ["L1"]}, sheet)["t1"]
        assert (got["note"], got["day"]) == ("unread", "2026-09-23"), key
    _usual(monkeypatch, {"lecture": 7560.0})          # a cut recording that is short too: reading it whole won't help
    assert cs.taught_in(env.lib, env.svc.settings, {**facts, "cut": ["L1"]}, sheet)["t1"]["note"] == "incomplete"
    _usual(monkeypatch, {"lecture": 3600.0})
    # a topic of weeks 1 and 2: week 1 read whole, week 2's recorded lecture (30 Sep) not in the sheet at all
    import datetime as dt

    from studia.coursesite import Resource, Unit
    from studia.domain import Recording

    env.lib.merge_units("c", [Unit("u1", 0, "Hafta 1", dt.date(2026, 9, 21), dt.date(2026, 9, 27), "Ch. 2",
                                   [Resource("r1", "Week01", "Week01.pdf", "pdf", "pdf", "u", "d"),
                                    Resource("r2", "Extra", "Extra.pdf", "pdf", "pdf", "u2", "d2")]),
                              Unit("u2", 1, "Hafta 2", dt.date(2026, 9, 28), dt.date(2026, 10, 4), "Ch. 3")], first_sync=False)
    env.lib.merge_recordings("c", [Recording(delivery_id="w2", course_id="c", folder_id="f", folder_path="", name="n",
                                             start=dt.datetime(2026, 9, 30, 9, 0), duration_s=3000, viewer_url="v")],
                             first_sync=False)
    weeks = {w["no"]: [x["date"] for x in w["days"]] for w in cs._usual_days(env.lib, env.svc.settings, "c")[1]["weeks"]}
    assert weeks[1] == ["2026-09-23"] and weeks[2] == ["2026-09-30"]
    two = {**facts, "files": [*facts["files"], {**facts["files"][0], "ref": "F2", "week": 2}]}
    both = {"title": "T", "topics": [{"id": "t1", "title": "Topic", "items": ["x"], "sources": {
        "files": [{"ref": "F1", "pages": [2, 2]}, {"ref": "F2", "pages": [3, 3]}], "lectures": []}}]}
    got = cs.taught_in(env.lib, env.svc.settings, two, both)["t1"]
    assert (got["note"], got["day"]) == ("unread", "2026-09-30")


def _split_course(monkeypatch):
    """A course that meets Monday and Wednesday for 110 minutes and Friday for 50, every class recorded whole, 4 weeks
    (its course page's days); week 3's days as the sheet would read them whole, and a library that knows their
    recordings."""
    import datetime as dt

    weeks = []
    for w in range(4):
        days = []
        for off, mins in ((0, 110), (2, 110), (4, 50)):
            day = (dt.date(2026, 9, 21) + dt.timedelta(days=7 * w + off)).isoformat()
            days.append({"day_key": f"c|{day}|lecture", "date": day, "mine": None, "live": False,
                         "duration_s": mins * 60})
        weeks.append({"no": w + 1, "days": days})
    monkeypatch.setattr("studia.views.course_detail", lambda lib, settings, cid: {"weeks": weeks})
    week3 = weeks[2]["days"]
    length = {f"r{i}": x["duration_s"] for i, x in enumerate(week3)}
    lib = types.SimpleNamespace(get_recording=lambda i: types.SimpleNamespace(duration_s=length[i]))
    read = [{"day_key": x["day_key"], "date": x["date"], "ref": f"L{i + 1}", "week": 3,
             "parts": [{"delivery_id": f"r{i}"}]} for i, x in enumerate(week3)]
    return lib, read


def test_a_short_weekday_of_a_split_schedule_is_no_incomplete_recording(monkeypatch):
    """Review backend-4: a whole 50-minute Friday of a course whose Mondays and Wednesdays run 110 minutes is judged
    by the usual Friday, as the Exam room judges it (taught.usual_lengths), not by the course's 110."""
    lib, read = _split_course(monkeypatch)
    usual, d = cs._usual_days(None, None, "c")
    assert (usual("lecture", "2026-10-05"), usual("lecture", "2026-10-09")) == (6600.0, 3000.0)    # Monday, Friday
    assert usual("lab", "2026-10-09") == 0.0                                                         # no usual lab day
    assert cs._lecture_note(lib, {"lectures": read}, {3}, usual, d) == ("unheard", "")


def test_a_short_weekday_the_sheet_did_not_read_is_unread_not_incomplete(monkeypatch):
    """Review backend-4: the same course with week 3's Friday not read by the sheet: that Friday wasn't read (it is
    whole for a Friday), not "the recording of Fri 9 Oct is incomplete"."""
    lib, read = _split_course(monkeypatch)
    usual, d = cs._usual_days(None, None, "c")
    assert cs._lecture_note(lib, {"lectures": read[:2]}, {3}, usual, d) == ("unread", "2026-10-09")


def test_a_sheet_whose_sources_cant_be_read_still_shows(env, monkeypatch):  # noqa: F811
    facts, sheet = _taught_sheet(env, [{"files": [{"ref": "F1", "pages": [1, 1]}], "lectures": []}])
    monkeypatch.setattr(cs, "taught_in", lambda *a: 1 / 0)
    env.lib.create_plan("odd", "c", {"kind": "sheet", "weeks": [1]})
    env.lib.update_plan("odd", status="done", data={"gather": facts, "topics": sheet, "entries": {"0": {
        "t1": [{"kind": "concept", "name": "Bayes", "tex": "", "text": "a rule", "where": [], "when": "", "covers": []}]}}})
    shown = studypack.shown_body(env.svc, env.lib.plan("odd"))
    assert "Bayes" in shown and "cs-src" not in shown


def test_a_file_name_on_the_sheet_loses_its_course_code_and_extension():
    assert cs._short_name("EEE 215 Week 5 v3.pdf", "EEE 215 · Circuits") == "Week 5 v3"
    assert cs._short_name("MATH_250_Week 1.pdf", "MATH 250 · Linear Algebra") == "Week 1"
    assert cs._short_name("EEE242_03.pdf", "EEE 242 · Digital") == "EEE242_03"
    assert cs._short_name("Revision MTv1.pdf", "EEE 215 · Circuits") == "Revision MTv1"
    assert cs._clock(250) == "4:10" and cs._clock(2677) == "44:37" and cs._clock(3726) == "1:02:06" and cs._clock(5) == "0:05"


def test_the_estimate_shows_the_cost_up_front(env):  # noqa: F811
    e = cs.estimate(env.lib, env.svc.settings, "c", Scope(kind="sheet", weeks=[1]))
    assert e["requests"] == 3 and e["main_input"] > 3_000 and e["files"] == 1 and e["lectures"] == 1
    from studia.plans import estimate

    assert estimate(env.lib, env.svc.settings, "c", {"kind": "sheet", "weeks": [1]})["requests"] == 3


# ------------------------------------------------------------------ the pages that are pictures (EE slides' formulas)
def _slides_file(env, pages, pictures=None):  # noqa: F811
    """Week01.pdf with these pages' text, as gathered (``pictures``: the pages with a picture; None: unknown)."""
    env.lib.set_material_text("r1", pages)
    f = {"ref": "F1", "id": "r1", "name": "Week01.pdf", "pdf": True, "path": str(env.tmp / "Week01.pdf"),
         "pages": len(pages)}
    return {"files": [f if pictures is None else {**f, "pictures": pictures}], "lectures": [], "span": "week 1"}


def _topic(tid, a, b):
    return {"id": tid, "title": tid, "items": ["x"], "sources": {"files": [{"ref": "F1", "pages": [a, b]}], "lectures": []}}


def test_pages_whose_text_says_little_go_as_pictures_best_first(env):  # noqa: F811
    words = "The Thevenin equivalent of a one-port network is found by turning off the independent sources. " * 3
    facts = _slides_file(env, ["Solution of second order systems",          # 1: its title only: all formulas
                               words,                                       # 2: its text says it
                               "Example 4", "Example 4 (cont.)",            # 3, 4: a worked example, last
                               "Underdamped system R < 4L/C roots are complex conjugates of each other here",  # 5
                               "Phasors", "Phasors",                        # 6, 7: one slide built up: its last page
                               "",                                          # 8: no picture on it
                               "Impedance"], pictures=[1, 2, 3, 4, 5, 6, 7, 9])
    got = cs.sheet_pictures(env.lib, facts, [_topic("t1", 1, 9)], most=8)
    assert [label for label, _ in got] == ["[F1 p.1]", "[F1 p.3]", "[F1 p.4]", "[F1 p.5]", "[F1 p.7]", "[F1 p.9]"]
    assert all(path == env.tmp / "page.jpg" for _, path in got) and ("Week01.pdf", 2) not in env.rendered
    few = cs.sheet_pictures(env.lib, facts, [_topic("t1", 1, 9)], most=3)
    assert [label for label, _ in few] == ["[F1 p.1]", "[F1 p.7]", "[F1 p.9]"]        # title-only slides first
    assert cs.sheet_pictures(env.lib, facts, [_topic("t1", 1, 9)], most=0) == []


def test_each_topic_of_a_request_gets_its_share_of_the_pictures(env):  # noqa: F811
    facts = _slides_file(env, [f"Slide {n}" for n in range(1, 13)])
    got = [label for label, _ in cs.sheet_pictures(env.lib, facts, [_topic("t1", 1, 10), _topic("t2", 11, 12)], most=6)]
    assert got == ["[F1 p.2]", "[F1 p.4]", "[F1 p.7]", "[F1 p.9]", "[F1 p.11]", "[F1 p.12]"]     # spread over t1's
    shared = [label for label, _ in cs.sheet_pictures(env.lib, facts, [_topic("t1", 1, 3), _topic("t2", 2, 4)], most=8)]
    assert shared == ["[F1 p.1]", "[F1 p.2]", "[F1 p.3]", "[F1 p.4]"]                # a page two topics share: once


def test_a_topic_taught_only_in_class_gets_its_captured_slides(env):  # noqa: F811
    from studia import store
    from studia.slides import Slide

    shots = env.tmp / "shots"
    shots.mkdir()
    for n in (1, 2, 3):
        (shots / f"{n}.jpg").write_bytes(b"jpg")
    store.save_slides("r", [Slide(1, 0.0, 100.0, "s/1.jpg", str(shots / "1.jpg")),
                            Slide(2, 100.0, 300.0, "s/2.jpg", str(shots / "2.jpg")),
                            Slide(3, 900.0, 1000.0, "s/3.jpg", str(shots / "3.jpg")),
                            Slide(2, 300.0, 400.0, "s/2.jpg", str(shots / "2.jpg"))])        # shown again
    store.save_screens("r", {"v": 1, "screens": {"1": {"title": "", "text": "Kirchhoff's laws in words. " * 12},
                                                 "2": {"title": "", "text": "v = L di/dt"}}})
    facts = {"files": [], "lectures": [{"ref": "L1", "parts": [{"part": 1, "delivery_id": "r", "slides": 3}]}]}
    topic = {"id": "t1", "sources": {"files": [], "lectures": [{"ref": "L1", "part": 1, "from": 50, "to": 600}]}}
    got = cs.sheet_pictures(env.lib, facts, [topic], most=8)
    assert got == [("[L1 part 1, slide 2]", shots / "2.jpg")]          # its screen text is short; 1 says it in words


def test_the_entries_are_written_with_the_pictures_of_their_pages(env, monkeypatch):  # noqa: F811
    from studia import ai

    monkeypatch.setattr(ai, "image_block", lambda p: {"type": "image", "source": {"data": str(p)}})
    monkeypatch.setattr(ai, "provider", lambda: "claude")
    log, given = [], []
    real = fake_ai(log)

    def ask(system, prompt, **kw):
        if prompt.startswith(("TASK: Write the entries", "TASK: These items")):
            given.append([b["text"] for b in kw.get("pictures") or [] if b["type"] == "text"])
        return real(system, prompt, **kw)

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"kind": "sheet", "weeks": [1], "files": ["r1"]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    entries = [p for k, p in log if k.startswith("entries")]
    assert len(entries) == 2 and all("attached as pictures, labelled [F1 p.1], [F1 p.2]" in p for p in entries)
    assert given == [["[F1 p.1]", "[F1 p.2]"]] * 2 + [["[F1 p.2]"]]          # the repair: its topic's page
    # an AI that doesn't read pictures gets none
    monkeypatch.setattr(ai, "provider", lambda: "local")
    log.clear(), given.clear()
    pid = runner.create("c", {"kind": "sheet", "weeks": [1], "files": ["r1"]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert given == [[], [], []] and not any("attached as pictures" in p for _, p in log)


def test_asking_with_pictures_sends_them_after_the_task_and_asks_again_for_json(monkeypatch):
    from studia import ai

    sent = []
    answers = iter(["Sure, here it is", '{"topics": []}'])
    monkeypatch.setattr(ai, "one_shot", lambda system, content, *a, **k: sent.append(content)
                        or {"text": next(answers), "usage": {"input_tokens": 10}})
    pics = [{"type": "text", "text": "[F1 p.3]"}, {"type": "image", "source": {}}]
    data, res = cs.ask_with_pictures("TASK: Write", pics, model="sonnet", effort="low", cancel=None)
    assert data == {"topics": []} and res["usage"]["input_tokens"] == 20
    assert [b["type"] for b in sent[0]] == ["text", "text", "image"] and sent[0][1:] == pics
    assert sent[1][0]["text"].endswith("Reply with the JSON object only.") and sent[1][1:] == pics


# ------------------------------------------------------------------ on paper (Edge, as the app prints it)
def printed(tmp_path, sheet, entries, name="s"):
    import pypdfium2 as pdfium

    page = tmp_path / f"{name}.html"
    page.write_text(cs.document_html(cs.document_body(sheet, entries, META), "T"), encoding="utf-8")
    pdf = tmp_path / f"{name}.pdf"
    assert studypack.print_pdf(page, pdf)
    return pdfium.PdfDocument(str(pdf))


def boxes(doc, i, text):
    """Where ``text`` is on page ``i``: (left, bottom, right, top) of its first character, in points."""
    tp = doc[i].get_textpage()
    found = tp.search(text).get_next()
    return tp.get_charbox(found[0]) if found else None


def need_browser():
    from studia.export import find_browser

    if not find_browser():
        pytest.skip("no Edge or Chrome to print with")


@pytest.fixture
def edge():
    """The layout on paper, as the app prints it on Windows: Edge with Segoe UI (another system's fonts are wider)."""
    need_browser()
    if sys.platform != "win32":
        pytest.skip("the layout is checked with Windows' fonts; test_a_sheet_prints_to_a_pdf prints elsewhere")


def test_a_sheet_prints_to_a_pdf(tmp_path):
    need_browser()
    doc = printed(tmp_path, *sample_sheet())
    try:
        assert len(doc) >= 1 and "Basic laws" in doc[0].get_textpage().get_text_range()
    finally:
        doc.close()


def test_the_sample_fits_one_a4_page_in_three_columns(tmp_path, edge):
    doc = printed(tmp_path, *sample_sheet())
    try:
        w, h = doc[0].get_size()
        assert len(doc) == 1 and round(w) == 595 and round(h) == 842                   # A4, one page
        text = doc[0].get_textpage().get_text_range()
        for tp in SAMPLE.TOPICS["topics"]:
            assert tp["title"] in text
        lefts = sorted({round(boxes(doc, 0, t)[0] / (w / 3)) for t in ("Basic laws", "Circuit theorems", "Sinusoids and phasors")})
        assert lefts == [0, 1, 2]                                                      # three columns
        assert "EEE 215" in text and "4 Nov 2026" in text and "1 / 1" in text
    finally:
        doc.close()


def test_a_whole_term_takes_a_few_pages(tmp_path, edge):
    doc = printed(tmp_path, *sample_sheet(4), name="term")                             # ~160 entries
    try:
        assert 3 <= len(doc) <= 5
    finally:
        doc.close()


def test_a_formula_too_wide_for_its_column_is_made_smaller(tmp_path, edge):
    wide = " + ".join(f"\\frac{{a_{{{i}}}}}{{b_{{{i}}}}}" for i in range(1, 16))
    sheet = {"title": "Wide", "topics": [{"id": "t1", "title": "Only", "items": ["x"]}]}
    entries = {"t1": [{"kind": "formula", "name": "Long sum", "tex": wide, "text": "", "where": [], "when": "", "covers": []}]}
    doc = printed(tmp_path, sheet, entries, "wide")
    try:
        w = doc[0].get_size()[0]
        tp = doc[0].get_textpage()
        name = boxes(doc, 0, "Long sum")
        chars = [tp.get_charbox(i) for i in range(tp.count_chars())]
        formula = [c for c in chars if c[3] < name[1] and c[1] > 60 and c[2] > c[0]]   # below its name, above the footer
        assert len(formula) > 40 and max(c[2] for c in formula) < 8 / 25.4 * 72 + (w - 16 / 25.4 * 72) / 3 + 2
        assert "a15" in tp.get_text_range() and "b15" in tp.get_text_range()          # all of it (not cut off)
    finally:
        doc.close()


def test_a_long_symbol_legend_wraps_inside_its_column(tmp_path, edge):
    """A symbol's meaning used to stay on one line and ran over the next column (and off the page in the last one)."""
    long = "inductor voltage, positive where the referenced current enters the terminal of the element (V)"
    sheet = {"title": "S", "topics": [{"id": "t1", "title": "One"}]}
    entries = {"t1": [{"kind": "rule", "name": "Inductor", "tex": "v_L = 0", "text": "",
                       "where": [{"sym": "v_L", "means": long}], "when": "", "covers": []}]}
    doc = printed(tmp_path, sheet, entries, "legend")
    try:
        w = doc[0].get_size()[0]
        tp = doc[0].get_textpage()
        words = [tp.get_charbox(i) for i in range(tp.count_chars())]
        col_right = 8 / 25.4 * 72 + (w - 16 / 25.4 * 72) / 3 + 2
        assert "terminal of the element" in " ".join(tp.get_text_range().split())   # all of it
        name = boxes(doc, 0, "Inductor")
        below = [c for c in words if c[3] < name[1] and c[1] > 60 and c[2] > c[0]]    # below its name, above the footer
        assert len(below) > 40 and max(c[2] for c in below) < col_right               # none of it in the next column
    finally:
        doc.close()


def test_conditions_keep_their_abbreviations():
    """"in lowercase" made the model write "source-free rl circuit" and "dc steady state"."""
    prompt = cs.ENTRIES_RULES if hasattr(cs, "ENTRIES_RULES") else ""
    source = Path(cs.__file__).read_text(encoding="utf-8")
    assert "in lowercase, without" not in source and "keeping names and abbreviations" in source + prompt


@pytest.mark.parametrize("when, shown", [
    ("Thevenin resistance seen by C", "Thevenin resistance seen by C"),
    ("Norton equivalent known", "Norton equivalent known"),
    ("Kirchhoff's laws at each node", "Kirchhoff's laws at each node"),
    ("Bayes' theorem with a partition", "Bayes' theorem with a partition"),
    ("Gauss-Jordan elimination", "Gauss-Jordan elimination"),
    ("Poisson limit", "Poisson limit"),
    ("A is invertible", "A is invertible"),
    ("Ax = b consistent", "Ax = b consistent"),
    ("DC steady state", "DC steady state"),
    ("Series RLC circuit", "series RLC circuit"),
    ("Source-free RL circuit", "source-free RL circuit"),
    ("No load on the output", "no load on the output"),
])
def test_a_condition_keeps_the_name_it_starts_with(when, shown):
    """"if thevenin resistance…", "if bayes' theorem…": only a common first word is written in lowercase after "if"."""
    e = {"kind": "formula", "name": "n", "tex": "x", "text": "", "where": [], "when": when, "covers": []}
    assert f"<b>if</b> {shown}</div>" in cs.entry_html(e)


def test_a_formula_too_wide_even_made_smaller_is_broken_over_lines_not_cut(tmp_path, edge):
    """The three-event addition rule needs about two columns: at the smallest size it was still cut at the column's
    edge ("…+P(A∩B∩"). It is broken over lines after its signs instead, at its own size."""
    add3 = r"P(A\cup B\cup C)=P(A)+P(B)+P(C)-P(A\cap B)-P(A\cap C)-P(B\cap C)+P(A\cap B\cap C)"
    sheet = {"title": "Wide", "topics": [{"id": "t1", "title": "Only", "items": ["x"]}]}
    entries = {"t1": [{"kind": "rule", "name": "Three events", "tex": add3, "text": "", "where": [], "when": "",
                       "covers": []}]}
    doc = printed(tmp_path, sheet, entries, "add3")
    try:
        w = doc[0].get_size()[0]
        tp = doc[0].get_textpage()
        name = boxes(doc, 0, "Three events")
        chars = [tp.get_charbox(i) for i in range(tp.count_chars())]
        formula = [c for c in chars if c[3] < name[1] and c[1] > 60 and c[2] > c[0]]   # below its name, above the footer
        col_right = 8 / 25.4 * 72 + (w - 16 / 25.4 * 72) / 3 + 2
        assert len(formula) > 40 and max(c[2] for c in formula) < col_right             # none of it past the column
        assert "+P(A∩B∩C)" in "".join(tp.get_text_range().split())                     # all of it
        rows = {round(c[1] / 6) for c in formula}
        assert len(rows) >= 3                                                           # on more than one line
        heights = sorted(c[3] - c[1] for c in formula)
        assert heights[len(heights) // 2] > 5                                           # not shrunk to 4.5 pt
    finally:
        doc.close()
