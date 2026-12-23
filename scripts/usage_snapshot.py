"""The public usage page: a daily snapshot of GitHub's download counters, kept on the repo's "usage" branch.

GitHub keeps only each file's total downloads, so this keeps them day by day: .github/workflows/usage.yml runs it
every day (and by hand), with the releases as GitHub's API lists them, and it

  1. appends the day's counters to data/usage.csv (date,file,count; a second run the same day replaces that day's),
  2. writes USAGE.md (the figures, and how to read them) and usage.svg (active copies a day and a week).

The files counted are the "counts" release's (src/studia/usage.py says which, and why: day, week, month, install,
the parts used and, once a month, the kind of graphics), each version's active.txt and its installers. Only the standard
library, no network:

    python scripts/usage_snapshot.py --files                       the "counts" release's file names, one a line
    python scripts/usage_snapshot.py --releases releases.json --out <folder of the usage branch> [--date 2026-12-15]

The day's snapshot is taken at 00:17 in Türkiye (21:17 UTC), so the difference between two snapshots is about one
calendar day of the students' own clock, and it is dated by that day: the Türkiye date 12 hours earlier, so a run
GitHub starts late (after midnight UTC) still has the day it is for. A figure needs the snapshots at both its ends
(the day before its first day, and its last day): when one is missing, it shows "-" rather than a wrong number."""

from __future__ import annotations

import argparse
import ast
import csv
import datetime as dt
import io
import json
import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"ask": "Asked a question in a chat", "mic": "Used the mic", "transcribe": "Transcribed a lecture",
          "make-videos": "Made a video plan", "make-guide": "Made a study guide", "make-cheatsheet": "Made a cheatsheet",
          "make-review": "Made a review sheet", "make-quiz": "Made a quiz", "make-cards": "Made flashcards",
          "quiz-taken": "Took a quiz", "cards-studied": "Studied flashcards", "exam-page": "Opened an exam's page",
          "calendar": "Opened the Calendar", "export": "Exported something"}
DEVICE_LABELS = {"nvidia": "An NVIDIA card that can transcribe", "mac": "A Mac (Apple's graphics)",
                 "cpu-nvidia": "Processor: an NVIDIA card it can't use", "cpu-amd": "Processor: AMD graphics",
                 "cpu-intel": "Processor: Intel graphics", "cpu-other": "Processor: other or unknown graphics"}
WEEKS_SHOWN = 8
DAILY_COLOR, WEEKLY_COLOR = "#f47230", "#257de0"      # (the dataviz palette's slots 2 and 1, checked on white)


# ----------------------------------------------------------------------------- the files
def _app(root: Path = ROOT) -> dict[str, Any]:
    """The app's own names (src/studia/usage.py: TAG, BRANCH, PERIODS, INSTALL, FEATURES, DEVICES), without importing
    it."""
    tree = ast.parse((root / "src" / "studia" / "usage.py").read_text(encoding="utf-8"))
    names: dict[str, Any] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                names[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return names


_NAMES = _app()
TAG, BRANCH = _NAMES["TAG"], _NAMES["BRANCH"]      # the release with the files, the branch with the page


def files(root: Path = ROOT) -> list[str]:
    """The "counts" release's files, read from the app's own list."""
    names = _app(root)
    return [*names["PERIODS"], names["INSTALL"], *(f"f-{k}.txt" for k in names["FEATURES"]),
            *(f"dev-{k}.txt" for k in names.get("DEVICES", ()))]


def features(root: Path = ROOT) -> list[str]:
    return [n[2:-4] for n in files(root) if n.startswith("f-")]


def devices(root: Path = ROOT) -> list[str]:
    """The kinds of PC (usage.py's DEVICES): each copy downloads one dev-<kind>.txt a month."""
    return [n[4:-4] for n in files(root) if n.startswith("dev-")]


# ----------------------------------------------------------------------------- one day's counters
def snapshot(releases: list[dict[str, Any]]) -> dict[str, int]:
    """{"usage/day.txt": n, ..., "v5.0.0/active.txt": n, "v5.0.0/installer": n, "v5.0.0/portable": n}"""
    out: dict[str, int] = {}
    for rel in releases:
        if rel.get("draft"):
            continue
        tag = str(rel.get("tag_name") or "")
        assets = {str(a.get("name") or ""): int(a.get("download_count") or 0) for a in rel.get("assets") or []}
        if tag == TAG:
            out.update({f"{TAG}/{k}": n for k, n in assets.items() if k.endswith(".txt")})
            continue
        if "active.txt" in assets:
            out[f"{tag}/active.txt"] = assets["active.txt"]
        out[f"{tag}/installer"] = sum(n for k, n in assets.items() if k.startswith("IEUStudia-Setup") and k.endswith(".exe"))
        out[f"{tag}/portable"] = sum(n for k, n in assets.items() if k.endswith("-portable.zip"))
    return out


History = dict[dt.date, dict[str, int]]


def read_csv(text: str) -> History:
    out: History = {}
    for row in csv.DictReader(io.StringIO(text)):
        try:
            out.setdefault(dt.date.fromisoformat(row["date"]), {})[row["file"]] = int(row["count"])
        except (KeyError, ValueError, TypeError):
            continue
    return out


def write_csv(history: History) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["date", "file", "count"])
    for day in sorted(history):
        for name in sorted(history[day]):
            w.writerow([day.isoformat(), name, history[day][name]])
    return buf.getvalue()


# ----------------------------------------------------------------------------- the figures
def delta(history: History, name: str, start: dt.date, end: dt.date) -> Optional[int]:
    """Downloads of ``name`` from the start of ``start`` to the end of ``end``; None unless there are snapshots of
    both the day before ``start`` and ``end`` itself (an earlier snapshot in place of a missing one would move a
    period's downloads into the next). A file not there yet had 0."""
    a, b = history.get(start - dt.timedelta(days=1)), history.get(end)
    if a is None or b is None:
        return None
    n = b.get(name, 0) - a.get(name, 0)
    return n if n >= 0 else None            # (a file made again starts from 0: that period isn't known)


def delta_sum(history: History, suffix: str, start: dt.date, end: dt.date) -> Optional[int]:
    names = {k for snap in history.values() for k in snap if k.endswith(suffix) and not k.startswith(f"{TAG}/")}
    known = [n for k in names if (n := delta(history, k, start, end)) is not None]
    return sum(known) if known else None


def day_delta(history: History, name: str, day: dt.date) -> Optional[int]:
    """Downloads on ``day``: only with its snapshot and the one of the day before."""
    return delta(history, name, day, day)


def monday(day: dt.date) -> dt.date:
    return day - dt.timedelta(days=day.weekday())


def week_name(day: dt.date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def month_start(day: dt.date) -> dt.date:
    return day.replace(day=1)


def figures(history: History, root: Path = ROOT) -> dict[str, Any]:
    last = max(history)
    mon = monday(last)
    m0 = month_start(last)
    prev_m0 = month_start(m0 - dt.timedelta(days=1))
    weeks = []
    for i in range(WEEKS_SHOWN):
        start = mon - dt.timedelta(days=7 * i)
        end = min(start + dt.timedelta(days=6), last)
        nxt = start + dt.timedelta(days=7)      # a week's parts are sent in the week after it
        parts = {k: delta(history, f"{TAG}/f-{k}.txt", nxt, min(nxt + dt.timedelta(days=6), last))
                 if nxt <= last else None for k in features(root)}
        weeks.append({"week": week_name(start), "start": start, "so_far": end < start + dt.timedelta(days=6),
                      "active": delta(history, f"{TAG}/week.txt", start, end),
                      "installs": delta(history, f"{TAG}/install.txt", start, end),
                      "installer": delta_sum(history, "/installer", start, end),
                      "parts": parts, "parts_so_far": nxt <= last < nxt + dt.timedelta(days=6)})
    versions = sorted({k.split("/")[0] for k in history[last] if k.endswith("/active.txt")}, key=_version_key, reverse=True)
    per_version = [(v, day_delta(history, f"{v}/active.txt", last)) for v in versions]
    # the kind of PC: each copy downloads one dev-<kind>.txt a calendar month, so a month's add up to its copies
    kinds = devices(root)
    last_devices = {k: delta(history, f"{TAG}/dev-{k}.txt", prev_m0, m0 - dt.timedelta(days=1)) for k in kinds}
    this_devices = {k: delta(history, f"{TAG}/dev-{k}.txt", m0, last) for k in kinds}
    return {"last": last, "first": min(history),
            "day": day_delta(history, f"{TAG}/day.txt", last),
            "day_all": delta_sum(history, "/active.txt", last, last),   # every version's active.txt: 4.x copies too
            "week": delta(history, f"{TAG}/week.txt", mon, last), "week_name": week_name(mon),
            "last_week": delta(history, f"{TAG}/week.txt", mon - dt.timedelta(days=7), mon - dt.timedelta(days=1)),
            "last_week_name": week_name(mon - dt.timedelta(days=7)),
            "month": delta(history, f"{TAG}/month.txt", m0, last), "month_name": m0.strftime("%Y-%m"),
            "last_month": delta(history, f"{TAG}/month.txt", prev_m0, m0 - dt.timedelta(days=1)),
            "last_month_name": prev_m0.strftime("%Y-%m"),
            "weeks": weeks, "versions": [(v, n) for v, n in per_version if n],
            "devices": this_devices, "last_devices": last_devices}


def split(counts: dict[str, Optional[int]]) -> dict[str, Optional[tuple[int, int]]]:
    """Each kind's copies and its share of the month's in whole percent ({kind: (n, percent)}); None for a kind not
    known (a snapshot missing), and every share None when none of the month's is known or none counted in."""
    known = [n for n in counts.values() if n is not None]
    total = sum(known)
    return {k: (None if n is None or not total else (n, round(100 * n / total))) for k, n in counts.items()}


def _version_key(tag: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in tag.lstrip("v").split("."))
    except ValueError:
        return ()


def series(history: History) -> tuple[list[tuple[dt.date, int]], list[tuple[dt.date, int]]]:
    """Active copies each day (a snapshot and the one the day before), and each whole week (dated by its Monday)."""
    daily = [(d, n) for d in sorted(history) if (n := day_delta(history, f"{TAG}/day.txt", d)) is not None]
    weekly = []
    last = max(history)
    start = monday(min(history))
    while start + dt.timedelta(days=6) <= last:
        n = delta(history, f"{TAG}/week.txt", start, start + dt.timedelta(days=6))
        if n is not None:
            weekly.append((start, n))
        start += dt.timedelta(days=7)
    return daily, weekly


# ----------------------------------------------------------------------------- the page
def _n(v: Optional[int]) -> str:
    return "-" if v is None else str(v)


def _share(v: Optional[tuple[int, int]]) -> str:
    return "-" if v is None else f"{v[0]} ({v[1]}%)"


HOW_TO_READ = """## How to read this

- **Copies, not people.** Each number counts copies of IEUStudia, not students: one student with IEUStudia on two
  PCs is 2.
- **Only copies that count in.** A copy run from source, the portable zip, a copy with *Count me in, anonymously*
  turned off, and a PC that was offline that day are not here, so the real use is higher.
- **How a copy is counted.** An installed copy downloads a tiny file from the
  [counts release](https://github.com/mirzaisi/IEUStudia/releases/tag/counts): `day.txt` at most once a calendar day,
  `week.txt` once a week, `month.txt` once a month, `install.txt` once after its setup (an update is not an install),
  once a week one `f-<part>.txt` for each part used the week before, and once a month one `dev-<kind>.txt` for its
  kind of graphics (5.3 and later). GitHub counts the downloads of each file;
  this page is the difference between two days' totals. No ID and nothing about the student is sent; GitHub sees the
  address of any download, as with any file on GitHub. Details: the README's
  [Privacy](https://github.com/mirzaisi/IEUStudia#privacy) section, the code: `src/studia/usage.py`.
- **A few downloads can be bots** or someone opening a file's link by hand. The maker's own copy counts too.
- **Parts used** are counted in the week after their use (that is when a copy sends them), so the latest week fills
  in over the following week. "Copies" there means copies that used that part at least once that week.
- **Kind of graphics** is its maker (NVIDIA, AMD, Intel, Apple, or other; graphics built into the processor count
  too) and whether it can transcribe the lectures (an NVIDIA card, a Mac's own graphics, or only the processor),
  nothing more: no model, no memory size, no processor name. "An NVIDIA card that can transcribe" counts a card the
  speech model can run on, also when Settings has the processor transcribe or the NVIDIA libraries aren't downloaded
  yet. "An NVIDIA card it can't use" is one too old, with too little memory or too old a driver, or one that failed
  to run the speech model (no NVIDIA driver at all counts here too). A copy says it once a calendar month, so a
  month's column is its copies (only those on 5.3 or later); the share is of that column.
- **Installer downloads** include updates the app downloads itself, so they are more than new installs.
- **Copies per version** come from each version's own `active.txt` (once a day): what the copies that counted in
  ran that day.
- **Copies older than 5.0** download only `active.txt`, so they are only in the "every version" row and the
  version table. Until most copies run 5.0, that row is the better daily number.
- The snapshot is taken every day at 00:17 in Türkiye; GitHub sometimes runs it late, which moves a few counts into
  the next day. A day without a snapshot shows "-" in every figure that needs it. The raw numbers are in
  [data/usage.csv](data/usage.csv).
"""


def markdown(history: History, root: Path = ROOT) -> str:
    f = figures(history, root)
    lines = ["# IEUStudia usage", "",
             f"Updated {f['last'].isoformat()}, from GitHub's download counters (kept every day since "
             f"{f['first'].isoformat()}). How the counting works, and what it misses: [below](#how-to-read-this).", "",
             "| Active copies | |", "|---|---:|",
             f"| on {f['last'].isoformat()} | {_n(f['day'])} |",
             f"| on {f['last'].isoformat()}, every version (`active.txt`) | {_n(f['day_all'])} |",
             f"| this week so far ({f['week_name']}) | {_n(f['week'])} |",
             f"| last week ({f['last_week_name']}) | {_n(f['last_week'])} |",
             f"| this month so far ({f['month_name']}) | {_n(f['month'])} |",
             f"| last month ({f['last_month_name']}) | {_n(f['last_month'])} |", "",
             "![Active copies a day and a week](usage.svg)", "",
             "## Week by week", "",
             "| Week | Active copies | New installs | Installer downloads |", "|---|---:|---:|---:|"]
    for w in f["weeks"]:
        if w["active"] is None and w["installs"] is None and w["installer"] is None:
            continue                                  # (from before the first snapshot)
        name = w["week"] + (" (so far)" if w["so_far"] else "")
        lines.append(f"| {name} | {_n(w['active'])} | {_n(w['installs'])} | {_n(w['installer'])} |")
    shown = [w for w in f["weeks"] if not w["so_far"]][:6]
    lines += ["", "## Parts used, week by week", "",
              "How many copies used each part at least once that week.", "",
              "| Part | " + " | ".join(w["week"] + (" (so far)" if w["parts_so_far"] else "") for w in shown) + " |",
              "|---|" + "---:|" * len(shown)]
    for k in features(root):
        lines.append(f"| {LABELS.get(k, k)} | " + " | ".join(_n(w["parts"].get(k)) for w in shown) + " |")
    lines += ["", "## Kind of graphics, month by month", "",
              "Its maker, and whether it can transcribe the lectures: each copy says it once a month (from 5.3).",
              ""]
    months = [(f["last_month_name"], split(f["last_devices"])), (f"{f['month_name']} (so far)", split(f["devices"]))]
    if any(v for _, s in months for v in s.values()):
        lines += ["| Kind of graphics | " + " | ".join(name for name, _ in months) + " |", "|---|" + "---:|" * len(months)]
        for k in devices(root):
            lines.append(f"| {DEVICE_LABELS.get(k, k)} | " + " | ".join(_share(s.get(k)) for _, s in months) + " |")
    else:
        lines.append("Not known yet.")
    lines += ["", f"## Copies per version on {f['last'].isoformat()}", ""]
    if f["versions"]:
        lines += ["| Version | Copies |", "|---|---:|"] + [f"| {v} | {n} |" for v, n in f["versions"]]
    else:
        lines.append("Not known yet (it needs two days of snapshots).")
    return "\n".join(lines + ["", HOW_TO_READ])


def _nice(top: int) -> int:
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000):
        if top <= step * 4:
            return step
    return 10 ** len(str(top))


def svg(history: History) -> str:
    """A small line chart: active copies a day and a week, on one axis (both are copies)."""
    w, h, left, right, top, bottom = 720, 260, 44, 80, 20, 34
    daily, weekly = series(history)
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            'font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="12" role="img" '
            'aria-labelledby="t"><title id="t">IEUStudia: active copies a day and a week</title>'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>')
    if len(daily) + len(weekly) < 2:
        return head + (f'<text x="{w / 2}" y="{h / 2}" text-anchor="middle" fill="#666666">Not enough days yet: '
                       'the chart starts after two days of snapshots.</text></svg>\n')
    days = [d for d, _ in daily + weekly]
    x0, x1 = min(days), max(max(days), min(days) + dt.timedelta(days=1))
    peak = max(n for _, n in daily + weekly) or 1
    step = _nice(peak)
    ymax = step * -(-peak // step)
    pw, ph = w - left - right, h - top - bottom

    def x(d: dt.date) -> float:
        return left + pw * (d - x0).days / max(1, (x1 - x0).days)

    def y(n: int) -> float:
        return top + ph * (1 - n / ymax)

    out = [head]
    for v in range(0, ymax + 1, step):                  # the grid: recessive
        out.append(f'<line x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#e6e6e6" stroke-width="1"/>'
                   f'<text x="{left - 6}" y="{y(v) + 4:.1f}" text-anchor="end" fill="#666666">{v}</text>')
    ticks = sorted({x0, x1} | {d for d in days if d.day == 1})
    for d in ticks:
        out.append(f'<text x="{x(d):.1f}" y="{h - 12}" text-anchor="middle" fill="#666666">{d.isoformat()}</text>')
    for pts, color, name in ((weekly, WEEKLY_COLOR, "a week"), (daily, DAILY_COLOR, "a day")):
        if not pts:
            continue
        path = " ".join(f"{'M' if i == 0 else 'L'}{x(d):.1f},{y(n):.1f}" for i, (d, n) in enumerate(pts))
        out.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" '
                   'stroke-linecap="round"/>')
        if len(pts) <= 40:
            out += [f'<circle cx="{x(d):.1f}" cy="{y(n):.1f}" r="4" fill="{color}" stroke="#ffffff" stroke-width="2">'
                    f'<title>{d.isoformat()}: {n}</title></circle>' for d, n in pts]
        d, n = pts[-1]
        out.append(f'<text x="{x(d) + 9:.1f}" y="{y(n) + 4:.1f}" fill="#191919">{name}: {n}</text>')
    lx = left                                            # the legend, above the plot
    for color, name in ((DAILY_COLOR, "Active copies a day"), (WEEKLY_COLOR, "Active copies a week (by its Monday)")):
        out.append(f'<rect x="{lx}" y="4" width="10" height="10" rx="2" fill="{color}"/>'
                   f'<text x="{lx + 14}" y="13" fill="#191919">{name}</text>')
        lx += 14 + 7 * len(name) + 18
    return "".join(out) + "</svg>\n"


# ----------------------------------------------------------------------------- the run
def run(releases: list[dict[str, Any]], out: Path, day: dt.date, root: Path = ROOT) -> History:
    data = out / "data" / "usage.csv"
    history = read_csv(data.read_text(encoding="utf-8")) if data.exists() else {}
    history[day] = snapshot(releases)
    data.parent.mkdir(parents=True, exist_ok=True)
    data.write_text(write_csv(history), encoding="utf-8", newline="\n")
    (out / "USAGE.md").write_text(markdown(history, root), encoding="utf-8", newline="\n")
    (out / "usage.svg").write_text(svg(history), encoding="utf-8", newline="\n")
    return history


def _releases(path: Path) -> list[dict[str, Any]]:
    """GitHub's release list, as `gh api --paginate` writes it (one JSON array a page, one after the other)."""
    text, out, i = path.read_text(encoding="utf-8").strip(), [], 0
    decoder = json.JSONDecoder()
    while i < len(text):
        page, i = decoder.raw_decode(text, i)
        out += page if isinstance(page, list) else [page]
        while i < len(text) and text[i].isspace():
            i += 1
    return out


def snapshot_day(now: Optional[dt.datetime] = None) -> dt.date:
    """The day a run is for: the Türkiye date (UTC+3) 12 hours earlier. The run at 00:17 in Türkiye is for the day
    that just ended, and so is one GitHub starts hours late; the next evening's run is for the next day."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return (now.astimezone(dt.timezone.utc) + dt.timedelta(hours=3 - 12)).date()


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="The daily snapshot of IEUStudia's download counters (usage.yml).")
    p.add_argument("--files", action="store_true", help="print the counts release's file names and stop")
    p.add_argument("--releases", type=Path, help="GitHub's release list (JSON)")
    p.add_argument("--out", type=Path, help="the folder of the usage branch")
    p.add_argument("--date", type=dt.date.fromisoformat, default=None,
                   help="the day (default: the day the run is for, snapshot_day)")
    args = p.parse_args(argv)
    if args.files:
        print("\n".join(files()))
        return 0
    if not args.releases or not args.out:
        p.error("--releases and --out are needed")
    day = args.date or snapshot_day()
    history = run(_releases(args.releases), args.out, day)
    f = figures(history)
    print(f"{day}: {len(history[day])} counters; active {_n(f['day'])} that day, {_n(f['week'])} this week")
    return 0


if __name__ == "__main__":
    sys.exit(main())
