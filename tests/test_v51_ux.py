"""5.1, plain words before finals (the non-technical wording package): a chat that is too big says so in pages, not
tokens or windows; an answer the app can't use says so without "JSON"; the commands to type for Claude's helper app
come only after its automatic install failed twice (or once with words that point there); a quiet recording's note
has no dBFS, and the page gets each note's code so it can word old ones again; Report a problem makes a short report
with nothing personal in it. (The page side: test_v51_ux_page.py.)"""

import datetime as dt
import threading
import time

import pytest

from studia import ai, ai_setup, chatlimits, i18n, report
from studia.chat import ChatService
from studia.config import Settings
from studia.domain import Recording
from studia.views import recording_view


@pytest.fixture
def turkish():
    i18n.set_language("tr")
    yield
    i18n.set_language("en")


# ------------------------------------------------------------------ "too much for one chat", in pages
def test_sizes_are_said_in_pages_as_the_page_says_them():
    assert chatlimits.PAGE_TOKENS == 650                             # app.js pagesOf: the same
    assert chatlimits.pages(412 * 650) == "412 pages"
    assert chatlimits.pages(200) == "1 page" and chatlimits.pages(0) == "1 page"
    assert chatlimits.pages(1_000_000) == "1,538 pages"


def test_sizes_in_pages_in_turkish(turkish):
    assert chatlimits.pages(412 * 650) == "412 sayfa" and chatlimits.pages(1_000_000) == "1.538 sayfa"


def test_a_whole_course_too_big_for_one_chat_is_said_in_pages():
    """Finals week: a whole course with its files, more than the model reads. Before 5.1: "~412k tokens, the limit is
    200k"."""
    ctx = {"tokens": 412_000, "limit": 200_000,
           "parts": {"uploads": {"items": [{"name": "book.pdf", "tokens": 65_000}]}}}
    said = ChatService._too_much(ctx)
    assert said == ("That is too much for one chat: about 634 pages, and one chat holds about 308 pages. Pick fewer "
                    "lectures in Change. Your files take about 100 pages of it: book.pdf.")
    assert "token" not in said and "k)" not in said
    assert ChatService._too_much({**ctx, "parts": {"uploads": None}}).endswith("Pick fewer lectures in Change.")


def test_too_much_for_one_chat_in_turkish(turkish):
    said = ChatService._too_much({"tokens": 412_000, "limit": 200_000, "parts": {"uploads": None}})
    assert said == "Bu, tek bir sohbet için fazla: yaklaşık 634 sayfa, bir sohbet ise en fazla yaklaşık 308 sayfa alıyor. " \
                   "Değiştir'den daha az ders seç."
    assert "token" not in said


def test_the_ais_own_too_long_says_no_window():
    assert "bigger window" not in ai.TOO_LONG and "reads more at once" in ai.TOO_LONG


# ------------------------------------------------------------------ an answer the app can't use: no "JSON"
def test_an_answer_that_cant_be_used_is_said_without_json(turkish):
    tr = i18n.table("tr")
    new = "{ai} answered in a form IEUStudia couldn't use. Try again."
    assert "JSON" not in new and "JSON" not in tr[new]
    # a card set that failed before 5.1 keeps the old English as its error (cards.py): its Turkish is the new sentence
    assert tr["{ai}'s answer could not be read (it was not valid JSON). Try again."] == tr[new]


# ------------------------------------------------------------------ the commands to type: after two failed installs
@pytest.fixture
def jobs():
    ai_setup._jobs.clear()
    yield
    ai_setup._jobs.clear()


def _wait(which="claude"):
    t0 = time.monotonic()
    while time.monotonic() - t0 < 10:
        j = ai_setup.job(which)
        if j.get("state") in ("done", "error", "cancelled"):
            return j
        time.sleep(0.02)
    raise AssertionError("install did not finish")


def _install_fails(monkeypatch, exc):
    def boom(emit, cancel):
        raise exc
    monkeypatch.setattr(ai_setup, "_install_claude", boom)


def test_the_commands_to_type_come_after_the_second_failed_install(monkeypatch, jobs):
    _install_fails(monkeypatch, RuntimeError("the installer stopped"))
    events = []
    ai_setup.start_install("claude", events.append)
    first = _wait()
    assert first["state"] == "error" and first["failed"] == 1 and first["manual"] is False
    assert events[-1]["manual"] is False                            # (the page's event says it too)
    ai_setup.start_install("claude", events.append)
    second = _wait()
    assert second["failed"] == 2 and second["manual"] is True and events[-1]["manual"] is True
    release = threading.Event()

    def slow(emit, cancel):                      # (fails too, after the look: no real install is ever checked)
        release.wait(5)
        raise RuntimeError("the installer stopped")
    monkeypatch.setattr(ai_setup, "_install_claude", slow)
    ai_setup.start_install("claude", events.append)
    running = ai_setup.job("claude")
    assert running["state"] == "running" and running["manual"] is True      # kept while it tries once more
    release.set()
    _wait()


def test_a_failure_that_points_to_the_commands_shows_them_at_once(monkeypatch, jobs):
    """downloads.claude.ai blocked on this network: its words send the student to "Rather do it yourself?"."""
    _install_fails(monkeypatch, ai_setup.ByHand("downloads.claude.ai did not answer"))
    ai_setup.start_install("claude", lambda e: None)
    j = _wait()
    assert j["failed"] == 1 and j["manual"] is True


# ------------------------------------------------------------------ a quiet recording, and the codes the page gets
def _rec():
    return Recording(delivery_id="r1", course_id="c", folder_id="f", folder_path="", name="Lecture",
                     start=dt.datetime(2026, 12, 1, 10, 30), duration_s=3000, viewer_url="https://v/r1")


def test_the_page_gets_each_notes_code():
    """A lecture transcribed before 5.1 keeps "very quiet (−38.2 dBFS); boosted ×3.2" as its stored words: the page
    words it again by its code (app.js warnText)."""
    old = [{"code": "quiet", "level": "info", "message": "The recording is very quiet (-38.2 dBFS); the volume was "
            "boosted ×3.2 before transcription."}]
    v = recording_view(_rec(), Settings(), True, None, 1, None, old, False)
    assert v["warnings"] == [{"code": "quiet", "level": "info", "message": old[0]["message"]}]
    v = recording_view(_rec(), Settings(), True, None, 1, None, [{"level": "warning", "message": "x"}], False)
    assert v["warnings"] == [{"code": "", "level": "warning", "message": "x"}]        # (one without a code: "")


# ------------------------------------------------------------------ Report a problem: nothing personal in it
def test_the_report_leaves_out_what_could_name_the_student():
    home = r"C:\Users\student01"
    line = (r"2026-12-20 10:00:00,123 ERROR   [main] Could not read C:\Users\student01\Documents\IEUStudia\x.md for "
            "s.one@std.ieu.edu.tr (number 20221234567), see https://ieu.example/login?code=abc&state=xyz, user "
            "student01, at C:/Users/student01/AppData")
    said = report.scrub(line, home, "student01")
    assert "student01" not in said and "s.one@" not in said and "20221234567" not in said and "abc" not in said
    assert r"~\Documents\IEUStudia\x.md" in said and "(email)" in said and "(number)" in said
    assert "https://ieu.example/login?…" in said and "user (user)" in said and "~/AppData" in said
    assert "2026-12-20 10:00:00,123 ERROR" in said                  # (its time stays: it is no long number)


def test_a_student_number_goes_wherever_it_sits_in_a_line():
    # (made-up numbers) in a file's name, joined by _, -, . or letters, in a path, a web address and a quote
    line = (r"Opening D:\Odev\20210601012_HW1.pdf failed; Lab-20210601012.pdf; hw.20190402033.zip; "
            "no20200101999x; C:/up/20231111222/a.txt; https://ieu.example/u/20221234567/files; '20181231000'")
    said = report.scrub(line)
    for n in ("20210601012", "20190402033", "20200101999", "20231111222", "20221234567", "20181231000"):
        assert n not in said, said
    assert r"D:\Odev\(number)_HW1.pdf" in said and "Lab-(number).pdf" in said and "hw.(number).zip" in said
    # what a log line needs stays: its time, a version, a short number, a size
    keep = "2026-12-20 10:00:00,123 ERROR IEUStudia 5.1.0 on Windows 10.0.26100: 3 of 1234567 bytes"
    assert report.scrub(keep) == keep


def test_the_report_has_the_version_the_start_up_error_and_the_last_problems(tmp_path):
    log = tmp_path / "studia.log"
    lines = [f"2026-12-20 10:00:{i:02d},000 INFO    [main] step {i}" for i in range(30)]
    lines += ["2026-12-20 10:01:00,000 WARNING [main] the first warning"]
    lines += [f"2026-12-20 10:02:{i:02d},000 ERROR   [main] error {i}" for i in range(10)]
    lines += ["Traceback (most recent call last):", *[f'  File "x.py", line {i}' for i in range(20)], "OSError: disk full"]
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    text = report.report("The library is locked by another program.", log)
    assert text.startswith("IEUStudia ") and "Start-up failed: The library is locked by another program." in text
    assert "Last warnings and errors in the log (8):" in text
    assert "step " not in text and "the first warning" not in text   # only the last 8 warnings and errors
    assert "error 2" in text and "error 9" in text and "error 1\n" not in text
    assert text.count('File "x.py"') == report.ENTRY_LINES - 2      # a long traceback is cut
    assert report.report("", tmp_path / "none.log").endswith("Start-up: fine\nNo warnings or errors in the log.")


def test_a_long_report_drops_its_oldest_problems_first(tmp_path):
    log = tmp_path / "studia.log"
    log.write_text("\n".join(f"2026-12-20 10:02:{i:02d},000 ERROR   [main] error {i} " + "x" * 1500 for i in range(8)),
                   encoding="utf-8")
    text = report.report("", log)
    assert len(text) <= report.MOST and "error 7" in text and "error 0 " not in text


def test_report_a_problem_works_on_the_start_up_screen(monkeypatch):
    """The start failed (no services): the report still comes, with the start's error, and goes on the clipboard."""
    from studia import api as api_mod

    copied = []
    monkeypatch.setattr(api_mod, "set_clipboard", lambda text: copied.append(text) or True)
    a = api_mod.Api.__new__(api_mod.Api)                 # (no services: as when the start failed)
    a._startup_error = "IEUStudia could not open its library."
    r = api_mod.Api.problem_report(a)
    assert r["ok"] and r["copied"] and copied == [r["text"]]
    assert "Start-up failed: IEUStudia could not open its library." in r["text"]


def test_no_thread_is_left_running():
    """(The install tests above wait for their thread: none outlives its test.)"""
    assert not [x for x in threading.enumerate() if x.name.startswith("install-")]
