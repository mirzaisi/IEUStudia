"""5.0 round 4: "while transcribing, the app froze for a moment". pywebview started a thread for every call from the page
on the window's own thread and waited for it to run; a new thread can't run while a big library loads (Windows' loader
lock: the graphics card's libraries when the speech model first runs there), so the window waited too. The calls are
queued now (app.queue_page_calls)."""

import threading
import time
import types


def wait_for(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_a_call_from_the_page_never_waits_on_the_windows_thread():
    from studia.app import queue_page_calls

    gate, seen = threading.Event(), []

    def original(window, name, param, value_id):
        gate.wait(5)                                     # (as a thread start waits for a library that loads)
        seen.append(name)
    platform = types.SimpleNamespace(js_bridge_call=original)
    assert queue_page_calls(platform) and not queue_page_calls(platform)      # once
    t0 = time.monotonic()
    for n in ("a", "b", "c"):
        platform.js_bridge_call(None, n, [], "1")
    assert time.monotonic() - t0 < 0.2 and seen == []   # queued: the window's thread is free at once
    gate.set()
    assert wait_for(lambda: seen == ["a", "b", "c"])     # all of them, in order


# ------------------------------------------------------------------ 4. the chat's mic (a mocked speech model)
