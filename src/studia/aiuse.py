"""How much the AI read and wrote on this PC, in tokens: a small tally per day and per AI in ai-usage.json, shown in
Settings → AI → Advanced for anyone who wants to look (nothing leaves the PC).

Every request is counted where it is made: ai.one_shot (notes, study packs, plans, checks, a chat's reading of pages)
and a chat's answer (chat.ChatService). A chat's own answers keep their usage too (chat_messages.usage), so the totals of
every chat, also the ones from before this tally began, come from the library."""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("studia")

KEEP_DAYS = 400
_lock = threading.Lock()


def _file() -> Path:
    from .paths import app_dir

    return app_dir() / "ai-usage.json"


def _load() -> dict[str, Any]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: dict[str, Any]) -> None:
    p = _file()
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        log.debug("Could not save %s", p, exc_info=True)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def split(usage: Any) -> dict[str, int]:
    """A request's usage as {"read", "again", "wrote"}: everything it read (of it, "again": read from the AI's cache, text
    it had read just before in the same chat, which counts much less) and what it wrote."""
    u = usage if isinstance(usage, dict) else {}

    def n(k: str) -> int:
        try:
            return max(0, int(u.get(k) or 0))
        except (TypeError, ValueError):
            return 0
    again = n("cache_read_input_tokens")
    return {"read": n("input_tokens") + n("cache_creation_input_tokens") + again, "again": again,
            "wrote": n("output_tokens")}


def _add(into: dict[str, Any], part: dict[str, int]) -> None:
    for k, v in part.items():
        into[k] = int(into.get(k) or 0) + int(v)


def note(ai: str, usage: Any, today: Optional[dt.date] = None) -> None:
    """Count one request's tokens for ``ai`` (claude, chatgpt, codex, local) today. Never raises."""
    try:
        part = split(usage)
        if not part["read"] and not part["wrote"]:
            return
        day = (today or dt.date.today()).isoformat()
        with _lock:
            st = _load()
            st.setdefault("since", day)
            days = st.setdefault("days", {})
            _add(days.setdefault(day, {}).setdefault(ai or "ai", {}), part)
            if len(days) > KEEP_DAYS:              # (a year and a bit; older days go into "before")
                for old in sorted(days)[:len(days) - KEEP_DAYS]:
                    for who, p in (days.pop(old) or {}).items():
                        _add(st.setdefault("before", {}).setdefault(who, {}), p)
            _save(st)
    except Exception:  # noqa: BLE001 - a count must never break an answer
        log.debug("Could not count the AI's tokens", exc_info=True)


def _sum(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tot: dict[str, Any] = {"read": 0, "again": 0, "wrote": 0, "by": {}}
    for row in rows:
        for who, p in (row or {}).items():
            if isinstance(p, dict):
                part = {k: int(p.get(k) or 0) for k in ("read", "again", "wrote")}
                _add(tot, part)
                _add(tot["by"].setdefault(who, {}), part)
    return tot


def summary(today: Optional[dt.date] = None) -> dict[str, Any]:
    """Today, the last 7 and 30 days and everything since the tally began, each {"read", "again", "wrote", "by": {ai:
    {...}}}."""
    st = _load()
    days = st.get("days") if isinstance(st.get("days"), dict) else {}
    now = today or dt.date.today()

    def within(n: int) -> list[dict[str, Any]]:
        first = (now - dt.timedelta(days=n - 1)).isoformat()
        return [v for k, v in days.items() if first <= k <= now.isoformat()]
    return {"since": st.get("since") or "", "today": _sum(within(1)), "week": _sum(within(7)),
            "month": _sum(within(30)), "all": _sum([*days.values(), st.get("before") or {}])}


def chat_total(messages: list[dict[str, Any]]) -> dict[str, int]:
    """One chat's tokens: its answers and the reading of its pages."""
    tot = {"read": 0, "again": 0, "wrote": 0}
    for m in messages:
        u = m.get("usage") if isinstance(m.get("usage"), dict) else {}
        _add(tot, split(u))
        r = u.get("read")
        if isinstance(r, dict):
            _add(tot, split(r.get("usage")))
    return tot
