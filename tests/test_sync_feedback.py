"""A sync you ask for while the app's own quiet sync runs is yours: its result comes aloud (errors, the sign-in
screen), and if the quiet one had already told its result, one more sync runs for you right after it."""

import threading
import types

from studia.api import Api


def _ns(sync, sync_content):
    lock = threading.Lock()
    pushed = []
    ns = types.SimpleNamespace(_push=pushed.append, _sync_lock=lock, _sync_ask=threading.Lock(), _sync_asked=False,
                               _remind=lambda: None, _courses_dirty=threading.Event(), _course_views=lambda: [],
                               _own_new=lambda views, ids: 0,
                               _s=types.SimpleNamespace(sync=types.SimpleNamespace(sync=sync, sync_content=sync_content),
                                                        lib=types.SimpleNamespace(get_meta=lambda k: "")))
    ns._run_sync = lambda quiet=False: Api._run_sync(ns, quiet)
    return ns, pushed


def _content(progress=None):
    return {"new_materials": [], "new_announcements": [], "errors": []}


def test_pressing_sync_while_the_quiet_sync_lists_recordings_makes_its_result_yours():
    runs = []

    def sync(progress, on_courses):
        runs.append(1)
        assert Api.sync(ns) == {"ok": True, "running": True}       # F5 while the half-hourly sync runs
        progress("EEE 215")
        return types.SimpleNamespace(new_ids=[], profile=None, errors=["Panopto isn't answering right now."])

    ns, pushed = _ns(sync, _content)
    assert ns._sync_lock.acquire(blocking=False)
    assert Api._run_sync(ns, quiet=True) is True
    assert runs == [1] and not ns._sync_lock.locked() and not ns._sync_asked
    assert pushed[0]["phase"] == "start" and pushed[0]["quiet"]            # (before you asked)
    done = next(e for e in pushed if e["type"] == "sync" and e["phase"] == "done")
    assert "quiet" not in done and done["errors"] == ["Panopto isn't answering right now."]
    assert not any(e.get("quiet") for e in pushed[1:])


def test_a_need_login_after_you_asked_shows_the_sign_in_screen():
    def sync(progress, on_courses):
        Api.sync(ns)
        from studia.ieulearn import NeedLogin
        raise NeedLogin("Sign in again")

    ns, pushed = _ns(sync, _content)
    assert ns._sync_lock.acquire(blocking=False)
    assert Api._run_sync(ns, quiet=True) is False
    assert pushed[-1]["phase"] == "error" and pushed[-1]["need_login"] and "quiet" not in pushed[-1]
    assert not ns._sync_lock.locked()


def test_a_sync_that_stops_at_the_sign_in_says_why_in_the_log_without_its_words(caplog):
    """5.0.1, 19 Dec: the log ended at "signing in again" and the sign-in screen showed, with nothing said of why."""
    from studia.ieulearn import AuthError

    def sync(progress, on_courses):
        raise AuthError("ali.veli@std.ieu.edu.tr: E-posta veya şifre hatalı.")

    ns, pushed = _ns(sync, _content)
    assert ns._sync_lock.acquire(blocking=False)
    with caplog.at_level("INFO", logger="studia"):
        assert Api._run_sync(ns, quiet=False) is False
    assert pushed[-1]["need_login"]
    assert "Sync stopped at the sign-in: AuthError (refused)" in caplog.text
    assert "ali.veli" not in caplog.text and "hatalı" not in caplog.text


def test_ieulearn_not_signing_you_in_is_one_line_in_the_log_without_its_words(caplog):
    """A kept password is said as a Busy (a NetworkError): it was logged as "sync failed" with its traceback, which
    carried IEULearn's words and the refusal behind it (its words can hold your username)."""
    from studia import sync as sync_mod
    from studia.ieulearn import AuthError

    for refusal, reason in [(AuthError("ali.veli@std.ieu.edu.tr: E-posta veya şifre hatalı."), "refused_once"),
                            (AuthError("ali.veli@std.ieu.edu.tr: Kimlik servisine ulaşılamadı.", server_error=True),
                             "server_error")]:
        held = sync_mod.SyncService._held(types.SimpleNamespace(_doubted=None), refusal, "pw")
        assert held is not None and held.reason == reason

        def sync(progress, on_courses):
            try:
                raise refusal
            except AuthError:
                raise held                               # (even with the refusal behind it, as context)

        ns, pushed = _ns(sync, _content)
        ns._tell_found = lambda found: None
        assert ns._sync_lock.acquire(blocking=False)
        caplog.clear()
        with caplog.at_level("INFO", logger="studia"):
            assert Api._run_sync(ns, quiet=False) is False
        assert f"Sync stopped, IEULearn didn't sign in: Busy ({reason})" in caplog.text
        for words in ("ali.veli", "hatalı", "ulaşılamadı", "Traceback", "sync failed"):
            assert words not in caplog.text, words
        assert not any(r.exc_info for r in caplog.records)
        assert pushed[-1]["phase"] == "error" and not pushed[-1].get("need_login")   # (the page still says it)
        if reason == "server_error":
            assert "ulaşılamadı" in pushed[-1]["message"]

    def broken(progress, on_courses):                    # any other error keeps its traceback in the log
        raise RuntimeError("boom")

    ns, _ = _ns(broken, _content)
    ns._tell_found = lambda found: None
    assert ns._sync_lock.acquire(blocking=False)
    caplog.clear()
    with caplog.at_level("INFO", logger="studia"):
        Api._run_sync(ns, quiet=False)
    assert "sync failed" in caplog.text and any(r.exc_info for r in caplog.records)


def test_pressing_sync_after_the_quiet_sync_told_its_result_runs_one_more_for_you():
    runs, contents, ended = [], [], threading.Event()

    def sync(progress, on_courses):
        runs.append(1)
        return types.SimpleNamespace(new_ids=[], profile=None, errors=[])

    def sync_content(progress=None):
        contents.append(1)
        if len(contents) == 1:
            assert Api.sync(ns)["running"]                          # the files and announcements were being checked
        else:
            ended.set()
        return _content()

    ns, pushed = _ns(sync, sync_content)
    assert ns._sync_lock.acquire(blocking=False)
    assert Api._run_sync(ns, quiet=True) is True
    assert ended.wait(10)
    for _ in range(200):
        if not ns._sync_lock.locked():
            break
        threading.Event().wait(0.02)
    assert runs == [1, 1] and not ns._sync_lock.locked() and not ns._sync_asked
    starts = [e for e in pushed if e["type"] == "sync" and e["phase"] == "start"]
    assert [bool(e.get("quiet")) for e in starts] == [True, False]       # the second one is yours, aloud
    assert ns._last_sync_ok is True


def test_a_sync_nobody_asked_about_runs_once():
    ns, pushed = _ns(lambda p, c: types.SimpleNamespace(new_ids=[], profile=None, errors=[]), _content)
    assert ns._sync_lock.acquire(blocking=False)
    assert Api._run_sync(ns, quiet=True) is True
    assert sum(1 for e in pushed if e["type"] == "sync" and e["phase"] == "start") == 1
    assert all(e["quiet"] for e in pushed if e["type"] in ("sync", "content")) and not ns._sync_lock.locked()
