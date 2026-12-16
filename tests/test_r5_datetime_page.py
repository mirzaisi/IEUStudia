"""5.0 round 5, the app's own day and time pickers (datetime5.js, in Edge with the preview's made-up data, edge_page.py):
every <input type="date"> and <input type="time"> keeps its value, id, name and events while our box is drawn over it;
a day is picked with the mouse or the keys in a month (Monday first, today marked, min and max kept, Turkish names in
Turkish), a time is typed, moved with the arrows or clicked; Escape closes the picker, not the dialog under it."""

from edge_page import browser, run

OPEN_ENTRY = """
    St.go({ name: "calendar" }); await tick(150);
    act("cal-new"); await until(() => $("form[data-form=cal-entry]") && $("#ce-date + .dt5-face"));
    const day = $("#ce-date"), dface = $("#ce-date + .dt5-face"), time = $("#ce-time"), tface = $("#ce-time + .dt5-tface");
    const got = []; ["input", "change"].forEach((ev) => document.addEventListener(ev, (e) => { if (["ce-date", "ce-time"].includes(e.target.id)) got.push([e.type, e.target.id, e.target.value]); }));
    const pop = () => $("#dt5-pop");
    const at = () => (pop() && pop().querySelector(".dt5-day.at") || {}).dataset;
    const press = (k, o = {}) => key(k, o);
"""


@browser
def test_a_day_is_picked_with_the_mouse_and_the_input_keeps_its_value_and_events(tmp_path):
    out = run(tmp_path, OPEN_ENTRY + """
    out.kept = [day.type, day.name, day.required, day.closest("form").elements.namedItem("date") === day, time.type, time.name];
    out.face = [dface.tagName, dface.getAttribute("aria-haspopup"), dface.getAttribute("aria-expanded"), !!tface, tface && tface.getAttribute("aria-label")];
    // no day yet: the month of today, today marked
    day.value = ""; out.empty = dface.textContent.trim();
    dface.click(); await tick(30);
    const d0 = new Date(), today = `${d0.getFullYear()}-${String(d0.getMonth() + 1).padStart(2, "0")}-${String(d0.getDate()).padStart(2, "0")}`;
    out.today = [at().d === today, pop().querySelector("[aria-current=date]").dataset.d === today, pop().querySelectorAll("[aria-current]").length];
    press("Escape"); await tick(10);
    day.value = "2026-12-15"; await tick(10);                                      // the page writes a value: our box says it
    out.written = [dface.textContent.trim(), got.length];
    dface.click(); await tick(30);
    const p = pop();
    out.open = [!!p, p && p.getAttribute("role"), p && p.parentElement === document.body, dface.getAttribute("aria-expanded"),
      p && !!p.querySelector("[role=grid] [role=row] [role=gridcell] button"), p && p.querySelector("#dt5-title").textContent,
      p && [...p.querySelectorAll("[role=columnheader]")].map((x) => x.textContent), document.activeElement === p.querySelector(".dt5-day.at"),
      p && p.querySelector(".dt5-day.on").dataset.d, p && p.querySelectorAll(".dt5-day").length];
    const r = p.getBoundingClientRect();
    out.inWindow = r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
    // ‹ › go a month; a click on a day picks it: "input" then "change", the month gone, the focus back on our box
    p.querySelector("[data-nav='1']").click(); await tick(10);
    out.next = pop().querySelector("#dt5-title").textContent;
    pop().querySelector(".dt5-day[data-d='2027-01-08']").click(); await tick(10);
    out.picked = [day.value, got.slice(), !!pop(), document.activeElement === dface, dface.textContent.trim(), dface.getAttribute("aria-expanded")];
    // a press outside closes it and changes nothing
    dface.click(); await tick(10);
    document.body.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
    out.outside = [!!pop(), day.value];
    // the form saves the value the input holds
    $("#ce-title").value = "Study group";
    const asked = [], save = St.mocks.calendar_save; St.mocks.calendar_save = (e) => { asked.push(e); return save(e); };
    $("form[data-form=cal-entry]").requestSubmit(); await tick(60);
    out.saved = asked.length ? [asked[0].date, asked[0].time] : null;
""")
    assert out["kept"] == ["date", "date", True, True, "time", "time"]
    assert out["face"] == ["BUTTON", "dialog", "false", True, "Time (optional)"]
    assert out["written"] == ["Tue 15 Dec 2026", 0]                       # written by the page: no event, as in a browser
    assert out["open"] == [True, "dialog", True, "true", True, "December 2026",
                           ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], True, "2026-12-15", 42]
    assert out["empty"] == "Pick a day" and out["today"] == [True, True, 1]
    assert out["inWindow"] and out["next"] == "January 2027"
    assert out["picked"] == ["2027-01-08", [["input", "ce-date", "2027-01-08"], ["change", "ce-date", "2027-01-08"]], False, True,
                             "Fri 8 Jan 2027", "false"]
    assert out["outside"] == [False, "2027-01-08"]
    assert out["saved"] == ["2027-01-08", ""]


@browser
def test_a_day_is_picked_with_the_keys_and_escape_leaves_the_dialog_open(tmp_path):
    out = run(tmp_path, OPEN_ENTRY + """
    day.value = "2026-12-15"; dface.focus();
    press("ArrowDown"); await tick(10);
    out.opened = [!!pop(), at() && at().d];
    press("ArrowRight"); out.right = at().d;
    press("ArrowDown"); out.down = at().d;
    press("ArrowLeft"); press("ArrowUp"); out.back = at().d;
    press("PageDown"); out.pgdn = [at().d, pop().querySelector("#dt5-title").textContent];
    press("PageUp", { shiftKey: true }); out.year = at().d;
    press("Home"); out.home = at().d;
    press("End"); out.end = at().d;
    out.focus = document.activeElement === pop().querySelector(".dt5-day.at");
    press("Tab"); out.tab = document.activeElement && document.activeElement.dataset.pick;
    press("Tab"); out.tab2 = document.activeElement && document.activeElement.dataset.nav;          // (round: stays in it)
    pop().querySelector(".dt5-day.at").focus();
    press("Escape"); await tick(10);
    out.escape = [!!pop(), day.value, got.length, !!$("form[data-form=cal-entry]"), document.activeElement === dface];
    press("Enter"); await tick(10); press("ArrowRight"); press("Enter"); await tick(10);
    out.enter = [!!pop(), day.value, got.map((g) => g[0])];
    // Turkish: the month's and the days' names
    t.load({ lang: "tr", table: {} }); dface.click(); await tick(10);
    out.tr = [pop().querySelector("#dt5-title").textContent, [...pop().querySelectorAll("[role=columnheader]")].map((x) => x.textContent)];
    press("Escape"); t.load({ lang: "en", table: {} });
""")
    assert out["opened"] == [True, "2026-12-15"]
    assert out["right"] == "2026-12-16" and out["down"] == "2026-12-23" and out["back"] == "2026-12-15"
    assert out["pgdn"] == ["2027-01-15", "January 2027"] and out["year"] == "2026-01-15"
    assert out["home"] == "2026-01-12" and out["end"] == "2026-01-18"            # the week's Monday and Sunday
    assert out["focus"] and out["tab"] == "today" and out["tab2"] == "-1"
    assert out["escape"] == [False, "2026-12-15", 0, True, True]                  # nothing picked, the dialog still open
    assert out["enter"] == [False, "2026-12-16", ["input", "change"]]
    assert out["tr"] == ["Aralık 2026", ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]]


@browser
def test_min_and_max_are_kept(tmp_path):
    out = run(tmp_path, OPEN_ENTRY + """
    day.min = "2026-12-10"; day.max = "2026-12-20"; day.value = "2026-12-12";
    dface.click(); await tick(10);
    out.off = [...pop().querySelectorAll(".dt5-day[aria-disabled=true]")].map((b) => b.dataset.d).filter((d) => d.startsWith("2026-12"));
    out.nav = [pop().querySelector("[data-nav='-1']").disabled, pop().querySelector("[data-nav='1']").disabled];
    pop().querySelector(".dt5-day[data-d='2026-12-09']").click(); await tick(10);
    out.clickOff = [!!pop(), day.value];
    press("ArrowUp"); out.clampLow = at().d;
    press("PageDown"); out.clampHigh = at().d;
    press("Escape");
""")
    assert out["off"] == [f"2026-12-0{d}" for d in range(1, 10)] + [f"2026-12-{d}" for d in range(21, 32)]
    assert out["nav"] == [True, True]
    assert out["clickOff"] == [True, "2026-12-12"]
    assert out["clampLow"] == "2026-12-10" and out["clampHigh"] == "2026-12-20"


@browser
def test_a_time_is_typed_moved_with_the_arrows_or_clicked(tmp_path):
    out = run(tmp_path, OPEN_ENTRY + """
    tface.focus();
    tface.value = "930"; tface.dispatchEvent(new Event("input", { bubbles: true }));
    out.partial = [time.value, got.length];                                       // "930" isn't whole yet
    $("#ce-title").focus(); await tick(10);
    out.blurred = [tface.value, time.value, got.slice()];
    got.length = 0;
    tface.focus(); tface.value = "1415"; tface.dispatchEvent(new Event("input", { bubbles: true }));
    out.live = [tface.value, time.value, got.map((g) => g[0])];
    tface.setSelectionRange(0, 0); press("ArrowUp"); out.hourUp = time.value;
    tface.setSelectionRange(4, 4); press("ArrowDown"); out.minDown = time.value;
    tface.value = "25:99"; tface.dispatchEvent(new Event("input", { bubbles: true })); press("Enter");
    out.bad = [tface.value, time.value];
    time.value = "08:05"; out.written = tface.value;
    // the clock: hours, then minutes
    press("ArrowDown", { altKey: true }); await tick(10);
    const p = pop();
    out.open = [!!p, p && p.getAttribute("role"), p && [...p.querySelectorAll(".dt5-col")].map((c) => c.getAttribute("aria-label")),
      document.activeElement && document.activeElement.dataset.h];
    press("ArrowDown"); press("Enter"); await tick(10);
    out.hour = [time.value, tface.value, document.activeElement && document.activeElement.dataset.m];
    press("ArrowDown"); press("Enter"); await tick(10);
    out.minute = [time.value, !!pop(), document.activeElement === tface];
    $(".dt5-time .dt5-clock").click(); await tick(10);
    pop().querySelector("[data-h='17']").click(); pop().querySelector("[data-m='45']").click(); await tick(10);
    out.mouse = [time.value, tface.value, !!pop()];
    press("ArrowDown", { altKey: true }); press("Escape"); await tick(10);
    out.escape = [!!pop(), !!$("form[data-form=cal-entry]"), time.value];
    tface.value = ""; tface.dispatchEvent(new Event("input", { bubbles: true }));
    out.cleared = time.value;
""")
    assert out["partial"] == ["", 0]
    assert out["blurred"] == ["09:30", "09:30", [["input", "ce-time", "09:30"], ["change", "ce-time", "09:30"]]]
    assert out["live"] == ["14:15", "14:15", ["input", "change"]]
    assert out["hourUp"] == "15:15" and out["minDown"] == "15:14"
    assert out["bad"] == ["15:14", "15:14"]                                       # what can't be a time goes back
    assert out["written"] == "08:05"
    assert out["open"] == [True, "dialog", ["Hours", "Minutes"], "08"]
    assert out["hour"] == ["08:05", "09:05", "05"]                               # the hour shown, kept with a minute
    assert out["minute"] == ["09:10", False, True]
    assert out["mouse"] == ["17:45", "17:45", False]
    assert out["escape"] == [False, True, "17:45"]
    assert out["cleared"] == ""


@browser
def test_the_exam_day_has_it_too_and_the_month_stays_in_a_small_window(tmp_path):
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "17933" }); act("ready-open", { cid: "17933", name: "Quiz 3" });
    await until(() => $("[data-act=er-back]") && $("#view [data-act^=er-]"));
    act("er-day"); await until(() => $("#er-day-in + .dt5-face"));
    const face = $("#er-day-in + .dt5-face");
    face.click(); await tick(30);
    const r = $("#dt5-pop").getBoundingClientRect();
    out.inside = r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight;
    $("#dt5-pop .dt5-day:not(.out)").click(); await tick(10);
    out.value = /^\\d{4}-\\d{2}-01$/.test($("#er-day-in").value);
    out.clear = !!$("#dt5-pop");
""", size="760,560")
    assert out["inside"] and out["value"] and out["clear"] is False


# ------------------------------------------------------------------ the review of round 5
@browser
def test_an_hour_clicked_then_escape_changes_nothing(tmp_path):
    """The clock opened with no time, 14 clicked, Escape: the time was "14:00" with "input" and "change" fired."""
    out = run(tmp_path, OPEN_ENTRY + """
    time.value = ""; tface.focus();
    $(".dt5-time .dt5-clock").click(); await tick(10);
    pop().querySelector("[data-h='14']").click(); await tick(10);
    out.held = [tface.value, time.value, got.length, document.activeElement && document.activeElement.dataset.m];
    press("Escape"); await tick(10);
    out.escape = [!!pop(), tface.value, time.value, got.length, document.activeElement === tface, !!$("form[data-form=cal-entry]")];
    // an hour clicked, then the box left: kept, as a time typed is
    $(".dt5-time .dt5-clock").click(); await tick(10);
    pop().querySelector("[data-h='16']").click(); await tick(10);
    $("#ce-title").focus(); await tick(10);
    out.left = [!!pop(), time.value, got.map((g) => g[0])];
""")
    assert out["held"] == ["14:00", "", 0, "00"]                                 # shown in the box, not yet the time
    assert out["escape"] == [False, "", "", 0, True, True]
    assert out["left"] == [False, "16:00", ["input", "change"]]


@browser
def test_shift_tab_from_the_exam_day_stays_in_its_dialog(tmp_path):
    """The exam day's held input (tabindex -1) was the dialog's first stop: Shift+Tab from the day's box left it."""
    out = run(tmp_path, """
    St.go({ name: "course", courseId: "17933" }); act("ready-open", { cid: "17933", name: "Quiz 3" });
    await until(() => $("[data-act=er-back]") && $("#view [data-act^=er-]"));
    act("er-day"); await until(() => $("#er-day-in + .dt5-face"));
    const face = $("#er-day-in + .dt5-face"), m = $("#overlay .modal");
    face.focus();
    const ev = new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true });
    face.dispatchEvent(ev);
    out.back = [ev.defaultPrevented, m.contains(document.activeElement) && document.activeElement !== face, document.activeElement !== m];
    m.focus(); key("Tab"); await tick(10);
    out.first = document.activeElement === face;
""")
    assert out["back"] == [True, True, True]                                     # round to the dialog's last button
    assert out["first"]


@browser
def test_a_refused_save_keeps_the_focus_in_the_time_box(tmp_path):
    out = run(tmp_path, OPEN_ENTRY + """
    $("#ce-title").value = "Study group"; time.value = "10:30";
    St.mocks.calendar_save = () => ({ ok: false, error: "That day is gone." });
    tface.focus();
    $("form[data-form=cal-entry]").requestSubmit(); await until(() => $("#overlay .callout.error"));
    await tick(30);
    const a = document.activeElement;
    out.focus = [a && a.id, a && a.classList.contains("dt5-tface"), $("#ce-time").value, a && a.value];
""")
    # (a refused new entry is drawn blank and filled again (calendar.js fill): the caret ends up at the end, as in a
    # browser's own box)
    assert out["focus"] == ["ce-time-dt5", True, "10:30", "10:30"]
