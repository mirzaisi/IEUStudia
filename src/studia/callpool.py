"""Threads started ahead of time for the page's calls into Python.

pywebview runs every call from the page (call() in app.js) on a new thread. A new thread can't start while another
thread holds Windows' loader lock, which a big library holds while it loads: the graphics card's cuBLAS and cuDNN when
the speech model first runs there, onnxruntime for the speech search. Measured on made-up audio (Dec 2026, owner's PC,
scratch script measure_parts.py): a cheap call waited up to 2.7 s during the speech model's first run on the card when
it needed a new thread, and 4 ms on a thread already running. Python's lock (the GIL) was not what held it: decoding
and the speech search kept that wait under 11 ms.

So the page's calls run on threads started at launch (``CallThreads``); a call that finds all of them busy (a long call)
gets a new thread, as before, and that thread stays for later calls.

A call that starts background work (chat send, Transcribe, Make, From your lecturer, marking, the digest, AI notes)
started its thread itself, so it still waited for the loader: up to 1.45 s during the model's load and 0.9 s during
the first speech search (the review's measure_nest.py, Dec 2026). ``spawn`` hands that start to one thread started at
launch (``Spawner``): the call returns at once and the work starts as soon as the loader lets it.
"""

from __future__ import annotations

import itertools
import logging
import queue
import threading
from typing import Any, Callable, Optional

log = logging.getLogger("studia")

READY = 8          # threads started ahead (the page rarely has more calls running at once)


class CallThreads:
    """A few threads that wait for work; more are started only when all of them are busy."""

    def __init__(self, ready: int = READY, name: str = "page-call") -> None:
        self._q: "queue.SimpleQueue[tuple[Callable[..., Any], tuple, dict]]" = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._idle = 0                 # threads waiting for work
        self._claimed = 0              # work put in for them that no thread has taken yet
        self._names = itertools.count(1)
        self._name = name
        self.threads = 0
        for _ in range(ready):
            self._add()

    def _add(self) -> None:
        with self._lock:
            self.threads += 1
        threading.Thread(target=self._run, name=f"{self._name}-{next(self._names)}", daemon=True).start()

    def _run(self) -> None:
        while True:
            with self._lock:
                self._idle += 1
            fn, args, kwargs = self._q.get()
            with self._lock:
                self._idle -= 1
                self._claimed -= 1
            try:
                fn(*args, **kwargs)
            except Exception:  # noqa: BLE001 - one call's failure never stops the thread (pywebview logs its own)
                log.exception("A call from the page failed")

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        with self._lock:
            spare = self._idle > self._claimed
            self._claimed += 1
        if not spare:                      # all busy: one more thread (the spawner's to start: no wait here)
            st = _spawner
            if st is not None:
                with self._lock:
                    self.threads += 1
                st.start(self._run, name=f"{self._name}-{next(self._names)}")
            else:
                self._add()
        self._q.put((fn, args, kwargs))


_pool: Optional[CallThreads] = None
_pool_lock = threading.Lock()


def pool() -> CallThreads:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = CallThreads()
        return _pool


class PooledThread:
    """Stands in for threading.Thread where only ``start()`` is used (pywebview's util module): the target runs on
    one of the threads started ahead (see CallThreads)."""

    def __init__(self, group: Any = None, target: Optional[Callable[..., Any]] = None, name: Optional[str] = None,
                 args: tuple = (), kwargs: Optional[dict] = None, *, daemon: Optional[bool] = None) -> None:
        self._target, self._args, self._kwargs = target, tuple(args), dict(kwargs or {})
        self.name, self.daemon = name, daemon

    def start(self) -> None:
        if self._target is not None:
            pool().submit(self._target, *self._args, **self._kwargs)


class Spawned:
    """What ``spawn`` gives back: alive from the call until its work returns (also before its thread has started)."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._done = threading.Event()

    def is_alive(self) -> bool:
        return not self._done.is_set()

    def join(self, timeout: Optional[float] = None) -> None:
        self._done.wait(timeout)


class Spawner:
    """One thread, started at launch, that starts the threads ``spawn`` is asked for, in the order asked."""

    def __init__(self) -> None:
        self._q: "queue.SimpleQueue[tuple[Callable[..., Any], str, bool]]" = queue.SimpleQueue()
        threading.Thread(target=self._run, name="thread-starter", daemon=True).start()

    def _run(self) -> None:
        while True:
            fn, name, daemon = self._q.get()
            try:
                threading.Thread(target=fn, name=name, daemon=daemon).start()
            except Exception:  # noqa: BLE001 - (out of threads) the work runs here rather than never
                log.exception("A thread could not be started: %s", name)
                fn()

    def start(self, fn: Callable[[], Any], name: str, daemon: bool = True) -> None:
        self._q.put((fn, name, daemon))


_spawner: Optional[Spawner] = None


def start_spawner() -> Spawner:
    """At launch, before any big library loads (pool_page_threads calls it)."""
    global _spawner
    with _pool_lock:
        if _spawner is None:
            _spawner = Spawner()
        return _spawner


def spawn(target: Callable[..., Any], name: str = "", args: tuple = (), kwargs: Optional[dict] = None,
          daemon: bool = True) -> Spawned:
    """``threading.Thread(target=…, name=…, args=…, kwargs=…, daemon=True).start()`` for a call from the page: the
    start goes to the spawner's thread, so the call never waits for Windows' loader lock. Before the spawner is
    running (tests, scripts) the thread starts here, as before."""
    handle = Spawned(name or getattr(target, "__name__", "work"))
    kw = dict(kwargs or {})

    def run() -> None:
        try:
            target(*args, **kw)
        finally:
            handle._done.set()

    st = _spawner
    if st is None:
        threading.Thread(target=run, name=handle.name, daemon=daemon).start()
    else:
        st.start(run, handle.name, daemon)
    return handle


def pool_page_threads(util: Any) -> bool:
    """pywebview's util module (``webview.util``) starts its threads on the pool from now on. True if put in now."""
    if util is None or getattr(util, "Thread", None) is PooledThread or not hasattr(util, "Thread"):
        return False
    start_spawner()                         # (its thread too: the background work's starts, see spawn)
    pool()                                  # its threads start now, at launch, long before any big library loads
    util.Thread = PooledThread
    return True
