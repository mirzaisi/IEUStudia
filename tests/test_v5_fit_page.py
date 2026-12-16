"""What the live test (15 Dec) found cut, moving or empty, on the page itself (index.html with its made-up data, in
Edge), in English and in Turkish: the Make window's missing line keeps one height, Carry on's top line and the top bar's
date are never cut, the course details sit where they leave the least empty, a short study guide's "Want videos?" line
keeps off the card under it, and Home's column watch stops on another page."""

import json

from edge_page import browser, run

from studia import i18n

TR = json.dumps(i18n.table("tr"), ensure_ascii=False)
CUT = """
  const cut = (sel) => $$(sel).filter((e) => e.checkVisibility()).filter((e) => e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1).map((e) => e.textContent.trim());
  const turkish = () => { t.load({ lang: "tr", table: %s }); St.render(); };
""" % TR


@browser
def test_the_make_windows_missing_line_keeps_its_height_when_it_wraps(tmp_path):
    out = run(tmp_path, CUT + """
    turkish();
    const cid = S.courses.find((c) => c.code === "EEE 215").id;
    St.make.open({ cid, kind: "guide" });
    await until(() => St.make.state() && St.make.state().opts && $(".modal.mk #mk-go")); await tick(80);
    const m = $(".modal.mk"), row = $("#mk-missing");
    const where = () => [Math.round(row.getBoundingClientRect().height), Math.round($("#mk-hard").getBoundingClientRect().top), Math.round($("#mk-weeks").getBoundingClientRect().top), Math.round(m.getBoundingClientRect().height)].join(":");
    const lines = () => new Set([...row.children].map((e) => Math.round(e.getBoundingClientRect().top))).size;
    // (a cheatsheet and cards have no "Anything you find hard?" row (r4-study): a shorter window, its own one height)
    out.at = { with: new Set(), without: new Set() }; out.lines = new Set(); out.cut = []; out.over = [];
    const look = (what) => { out.at[$("#mk-hard").classList.contains("unused") ? "without" : "with"].add(where()); out.lines.add(lines());
      out.cut.push(...cut("#mk-missing .mk-miss > span, #mk-missing .btn").map((x) => what + ": " + x));
      if (row.scrollHeight > row.clientHeight + 1) out.over.push(what); };
    for (const k of St.make.kinds) {
      act("mk-kind", { kind: k }); await tick(250); look(k);
      const weeks = $(".modal.mk .for[data-v=weeks]"); if (!weeks) continue;
      weeks.click(); await tick(150);
      const bs = () => $$(".modal.mk .week-pick button");
      for (let i = 0; i < Math.min(bs().length, 10); i++) {
        bs().forEach((b, j) => { if (b.classList.contains("on") !== (j === i)) b.click(); }); await tick(60); look(k + " week " + (i + 1));
      }
      bs().forEach((b) => { if (!b.classList.contains("on")) b.click(); }); await tick(150); look(k + " all weeks");
    }
    out.at = { with: [...out.at.with], without: [...out.at.without] }; out.lines = [...out.lines].sort();
    St.closeModal();
""", size="1280,800")
    for at in out["at"].values():                          # one height, and nothing under it or the window moves
        assert len(at) == 1, out["at"]
        assert at[0].startswith("56:")
    assert 2 in out["lines"], out["lines"]                  # (the Turkish does wrap somewhere: the case is met)
    assert out["cut"] == [] and out["over"] == []


@browser
def test_carry_on_and_the_top_bars_date_are_never_cut(tmp_path):
    body = CUT + """
    const date = () => { const c = $(".topbar .crumbs"), d = c.querySelector(".h5-hello + .dim"), cr = c.getBoundingClientRect(), dr = d.getBoundingClientRect();
      return dr.top >= cr.bottom - 1 ? "hidden" : d.scrollWidth > d.clientWidth + 1 || dr.right > cr.right + 1 ? "cut" : "whole"; };
    const seen = async () => { St.go({ name: "home" }); await tick(400);
      const cards = () => ({ w: Math.round($(".h5-carry").getBoundingClientRect().width), cut: cut(".h5-carry .h5-text small, .h5-carry .h5-dots > span"),
        wraps: $$(".h5-carry .h5-dots").some((e) => e.children.length > 1 && e.lastElementChild.offsetTop > e.firstElementChild.offsetTop) });
      const list = $(".h5-carries"), narrow = []; list.style.gridTemplateColumns = "minmax(0, 1fr)";
      for (const px of [330, 290, 250]) { list.style.width = px + "px"; await tick(80); narrow.push(cards()); }
      list.style.width = ""; list.style.gridTemplateColumns = "";
      return { carry: $$(".h5-carry").length, cut: cut(".h5-carry .h5-text small, .h5-carry .h5-dots > span"), date: date(), narrow }; };
    out.en = await seen();
    S.profile = Object.assign(S.profile || {}, { name: "Bartholomew-Alexandrina Smith" }); out.long = await seen();
    turkish(); out.tr = await seen();
"""
    # (the window as wide as the owner's 1536 px and wider, and as small as the app goes; and the cards themselves as
    # narrow as the 1500 px layout makes them, and narrower)
    for size in ("1600,860", "1900,900", "960,760"):
        out = run(tmp_path, body, size=size)
        for k in ("en", "long", "tr"):
            assert out[k]["carry"] >= 2 and out[k]["cut"] == [], (size, k, out[k])
            assert out[k]["date"] in ("whole", "hidden"), (size, k, out[k])
            assert all(n["cut"] == [] for n in out[k]["narrow"]), (size, k, out[k]["narrow"])
        if size != "960,760":
            assert out["en"]["date"] == "whole"             # (room for both at this size)
        assert any(n["wraps"] for n in out["tr"]["narrow"]), out["tr"]["narrow"]   # (a top line on two lines: the case is met)


@browser
def test_homes_column_watch_stops_on_another_page(tmp_path):
    out = run(tmp_path, """
    let stops = 0; const off = ResizeObserver.prototype.disconnect;
    ResizeObserver.prototype.disconnect = function () { stops++; return off.call(this); };
    St.go({ name: "home" }); await tick(300);
    // (in a busy full run Home's cards came later than 300 ms: no watch yet, so nothing to stop. Wait for them.)
    try { await until(() => document.querySelector(".h5-carry"), 6000); } catch (e) { /* (counted below) */ }
    await tick(200);
    const before = stops;
    St.go({ name: "study" });
    try { await until(() => stops > before, 6000); } catch (e) { /* (counted below) */ }
    out.stopped = stops - before;
""", size="1600,800")
    assert out["stopped"] >= 1, out


@browser
def test_the_course_details_sit_where_they_leave_the_least_empty(tmp_path):
    out = run(tmp_path, """
    const cid = S.courses.find((c) => c.code === "EEE 215").id;
    St.go({ name: "course", courseId: cid, tab: "overview" });
    await until(() => S.cd[cid] && $("#view .ov-grid")); await tick(200);
    const geo = () => { const gr = $("#view .ov-grid"), s = gr.querySelector(".ov-side"), l = gr.firstElementChild, d = gr.querySelector(".ov-details");
      const sb = s.children.length ? s.lastElementChild.getBoundingClientRect().bottom : s.getBoundingClientRect().top;
      return { where: d.parentNode === s ? "side" : "wide", gap: Math.round(Math.abs(l.getBoundingClientRect().bottom - sb)), others: s.children.length - (d.parentNode === s ? 1 : 0),
        moved: (() => { const was = d.parentNode, nx = d.nextSibling; const other = was === s ? gr : s; other.appendChild(d); d.classList.toggle("ov-wide", other === gr);
          const ob = s.children.length ? s.lastElementChild.getBoundingClientRect().bottom : s.getBoundingClientRect().top, g = Math.round(Math.abs(l.getBoundingClientRect().bottom - ob));
          was.insertBefore(d, nx); d.classList.toggle("ov-wide", was === gr); return g; })() }; };
    const d = S.cd[cid], keep = [d.outcomes_en, d.outcomes_tr, d.grading, d.description, d.objectives];
    out.real = geo();
    const long = Array.from({ length: 14 }, (_, i) => `Made-up outcome ${i + 1}: explain and apply a long list of ideas from the lectures to problems that need several steps.`);
    d.outcomes_en = long; d.outcomes_tr = long; St.renderView(); await tick(150); out.many = geo();
    [d.outcomes_en, d.outcomes_tr] = keep; d.grading = []; d.description = ""; d.objectives = ""; St.renderView(); await tick(150); out.bare = geo();
    [, , d.grading, d.description, d.objectives] = keep; d.outcomes_en = d.outcomes_en.slice(0, 2); d.outcomes_tr = d.outcomes_tr.slice(0, 2);
    St.renderView(); await tick(150); out.few = geo();
""", size="1536,900")
    for k in ("real", "many", "bare", "few"):
        assert out[k]["gap"] <= out[k]["moved"], (k, out[k])     # the other place would leave more empty
    assert out["many"]["where"] == "side" and out["bare"]["where"] == "side"
    assert out["few"]["where"] == "wide"                    # (grading and about reach past two outcomes)


@browser
def test_a_short_study_guides_videos_line_keeps_off_the_card(tmp_path):
    out = run(tmp_path, """
    const cid = S.courses.find((c) => c.code === "EEE 215").id;
    const plan = { id: "pg1", course_id: cid, status: "done", title: "Midterm", scope: { kind: "prep", focus: "Midterm", weeks: [3, 4, 5] },
      result: { markdown: "## Week 3\\n\\nA made-up short study guide." } };
    S.planCache.pg1 = plan; const was = St.mocks.plan_get; St.mocks.plan_get = (id) => (id === "pg1" ? { ok: true, plan } : was(id));
    St.go({ name: "plan", planId: "pg1" });
    await until(() => $("#view .pl-prep")); await tick(150);
    const b = $$("#view .note-sm .btn[data-act=plan-new]")[0].getBoundingClientRect(), c = $("#view .pl-prep").getBoundingClientRect();
    out.gap = Math.round(c.top - b.bottom);
""")
    assert out["gap"] >= 8, out
