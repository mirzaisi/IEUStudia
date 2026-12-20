"""Report a problem (5.1, in place of "Open logs", which opened a folder of log files and led nowhere): a short report
for whoever helps a student with IEUStudia, put on the clipboard to paste into a message. It says which version runs
on which system, why the start failed when it did, and the last warnings and errors of the log, with nothing personal
in them: the user folder and the Windows user name, email addresses, long numbers (a student number) and the query
part of web addresses (a sign-in's codes) are left out. The start-up screen offers it too, so it must work without the
app's services (they may be what failed)."""

from __future__ import annotations

import os
import platform
import re
from pathlib import Path
from typing import Optional

ENTRIES = 8                   # the last warnings and errors in the report
ENTRY_LINES = 12              # lines of one (a traceback is cut there)
MOST = 6000                   # characters in all (a message box takes it whole)
_STAMP = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")
_LEVEL = re.compile(r"^\S+ \S+ (WARNING|ERROR|CRITICAL)\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# (bounded by digits only: a student number in a file's name, "20210601012_HW1.pdf" or "Lab-20210601012.pdf", goes
# too; a log's times and versions never have eight digits in a row, and part of a hash going costs nothing)
_LONG_NUMBER = re.compile(r"(?<!\d)\d{8,}(?!\d)")
_QUERY = re.compile(r"(https?://[^\s?#\"']+)[?#][^\s\"']*")


def scrub(text: str, home: str = "", user: str = "") -> str:
    """``text`` without what could name the student: their user folder (as ``~``), their Windows user name, email
    addresses, long numbers and the query of web addresses."""
    for h in {home, home.replace("\\", "/")} - {""}:
        text = re.sub(re.escape(h), "~", text, flags=re.I)
    if len(user) >= 3:                       # (a very short name would cut ordinary words)
        text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(user)}(?![A-Za-z0-9])", "(user)", text, flags=re.I)
    text = _EMAIL.sub("(email)", text)
    text = _QUERY.sub(r"\1?…", text)
    return _LONG_NUMBER.sub("(number)", text)


def _entries(lines: list[str]) -> list[list[str]]:
    """The log's entries: a line with its time, and the lines under it (a traceback)."""
    out: list[list[str]] = []
    for line in lines:
        if _STAMP.match(line) or not out:
            out.append([line])
        else:
            out[-1].append(line)
    return out


def last_problems(log_file: Path) -> list[str]:
    """The last ENTRIES warnings and errors of ``log_file``, each at most ENTRY_LINES lines (none when it can't be
    read)."""
    try:
        with open(log_file, "rb") as f:             # (the end is enough: the log rotates at 1 MB)
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 400_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    picked = [e[:ENTRY_LINES] for e in _entries(lines) if _LEVEL.match(e[0])][-ENTRIES:]
    return ["\n".join(e) for e in picked]


def report(startup_error: str = "", log_file: Optional[Path] = None) -> str:
    """The report's text, in English (it is read by whoever helps, whatever the interface's language)."""
    from . import __version__
    from .i18n import language

    if log_file is None:
        from .paths import logs_dir

        log_file = logs_dir() / "studia.log"
    head = [f"IEUStudia {__version__}, {platform.platform()}, language {language()}",
            f"Start-up failed: {startup_error}" if startup_error else "Start-up: fine"]
    home, user = str(Path.home()), os.environ.get("USERNAME") or os.environ.get("USER") or ""
    problems = last_problems(log_file)
    while True:                              # too long: the oldest go first (the newest is what went wrong now)
        said = (f"Last warnings and errors in the log ({len(problems)}):" if problems else
                "No warnings or errors in the log.")
        text = scrub("\n".join([*head, said, *problems]), home, user)
        if len(text) <= MOST or len(problems) <= 1:
            return text if len(text) <= MOST else text[:MOST - 1] + "…"
        problems = problems[1:]
