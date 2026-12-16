"""What a saved video study plan asks of the student, in numbers: how many videos and minutes (and the time picked, a
ceiling), videos hardly anyone watched, the same thing taught twice or uploaded twice, where the question the lecturer
announced comes, and how many words the page shows. For judging a change by hand: run it on a plan made before and one
made after. No AI, no network, changes nothing.

    python scripts/plan_quality.py plan.json                     a plan's "result", or the whole plan
    python scripts/plan_quality.py --db copy-of-lib.db --plan ID  from a library file (opened read-only)
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any

LOW_VIEWS = 1_000
NEEDED = ("required", "prerequisite")


def _words(text: Any) -> int:
    return len(str(text or "").split())


def _taught(it: dict[str, Any]) -> set[tuple[str, str]]:
    """What the item was seen teaching: {(concept, skill)} (a concept without skills counts as one)."""
    return {(x["concept"], s) for x in it.get("teaches") or [] if x.get("state") in ("full", "partial")
            for s in x.get("skills") or [""]}


# planpicks.same_upload's rule, copied: this script reads plans without importing the app
_COPY_WORDS = {"reupload", "reuploaded", "re", "upload", "uploaded", "hd", "fullhd", "uhd", "4k", "official", "updated",
               "remastered", "copy", "mirror", "new", "the", "an", "and"}


def _title_words(title: Any) -> set[str]:
    folded = unicodedata.normalize("NFKD", str(title or "").casefold())
    words = re.findall(r"[^\W_]+[+#]*|[<>=≤≥≠]", "".join(ch for ch in folded if not unicodedata.combining(ch)))
    return {w for w in words if w not in _COPY_WORDS and not re.fullmatch(r"\d{3,4}p", w)}


def same_upload(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two plan items that are one upload twice: the same title words but for the copy words, the same length."""
    wa = _title_words(a.get("title"))
    if not wa or wa != _title_words(b.get("title")):
        return False
    da, db = float(a.get("duration_s") or 0), float(b.get("duration_s") or 0)
    return abs(da - db) <= max(10.0, 0.03 * max(da, db)) if da and db else len(wa) >= 4


def visible_words(result: dict[str, Any]) -> dict[str, int]:
    """The words of the Watch tab with nothing opened, without the videos' own titles and channels: {"items": per item
    on average, "page": the rest, "all"}. The fixed labels are counted as the English page has them."""
    items = result.get("items") or []
    main = [it for it in items if it.get("role") != "alternative"]
    likely = {c for x in result.get("likely") or [] for c in x.get("concepts") or []}
    per = 0
    for it in items:
        parts = 0 if it.get("whole") else len(it.get("segments") or [1])
        per += 2 + parts                                                      # "12 min", each part's times
        if it.get("role") == "alternative":
            per += 5                                                          # Didn't get it? Try this:
            continue
        per += 1 + _words(it.get("why")) + (6 if it.get("kind") == "lecture" else 0)
        per += 4 if likely & set(it.get("concepts") or []) else 0             # Likely in the exam
        per += 1 if it.get("role") == "optional" else 0
        per += 3 + _words(it["errors"][0].get("text")) if it.get("errors") else 0
    page = _words(result.get("summary")) + sum(1 + _words(s.get("name")) for s in result.get("supplements") or [])
    days = result.get("schedule") or []
    page += sum(3 + len(d.get("items") or []) for d in days) if len(days) > 1 else 0
    page += 13 + 4                                                            # the tabs and the head; how it was checked
    return {"items": round(per / max(1, len(main))), "page": page, "all": per + page}


def quality(result: dict[str, Any]) -> dict[str, Any]:
    items = [it for it in result.get("items") or [] if isinstance(it, dict)]
    videos = [it for it in items if it.get("video")]
    needed = [it for it in videos if it.get("role") in NEEDED]
    low = [it for it in videos if it.get("view_count") is not None and it["view_count"] < LOW_VIEWS]
    ids = [it["video"] for it in videos]
    same = sorted({v for v in ids if ids.count(v) > 1})
    same += sorted({a.get("title", "") for a in videos for b in videos                                   # re-uploads
                    if a is not b and a["video"] != b["video"] and same_upload(a, b)})
    idle = []                              # needed, but the other needed videos teach all it teaches, or all but one skill
    plain = [it for it in needed if not it.get("practice")]         # extra practice: asked for, a repeat on purpose
    for it in plain:
        mine = _taught(it)
        others = set().union(*(_taught(x) for x in plain if x is not it)) if len(plain) > 1 else set()
        if mine and len(mine - others) < 2 and any(c in {c2 for c2, _ in others} for c, _ in mine):
            idle.append(it)
    likely = []
    for x in result.get("likely") or []:
        before = 0
        for pos, it in enumerate([it for it in items if it.get("role") != "alternative"], 1):
            if set(it.get("concepts") or []) & set(x.get("concepts") or []):
                likely.append({"type": x.get("type", ""), "item": pos, "minutes_before": before})
                break
            before += it.get("minutes") or 0
        else:
            likely.append({"type": x.get("type", ""), "item": None, "minutes_before": None})
    return {"title": result.get("title", ""), "videos": len(videos), "needed": len(needed),
            "lecture_parts": sum(1 for it in items if it.get("kind") == "lecture"),
            "minutes": sum(it.get("minutes") or 0 for it in items if it.get("role") in NEEDED),
            "ceiling": (result.get("completeness") or {}).get("budget"), "practice": sum(1 for it in needed if it.get("practice")),
            "low_views": [f"{it.get('title', '')} ({it['view_count']} views)" for it in low],
            "twice": same, "adds_little": [it.get("title", "") for it in idle], "likely": likely,
            "notes": len(result.get("supplements") or []), "words": visible_words(result)}


def report(q: dict[str, Any]) -> str:
    out = [q["title"] or "(no title)", f"  videos: {q['videos']} ({q['needed']} needed), parts of own lectures: {q['lecture_parts']}",
           f"  minutes needed: {q['minutes']}" + (f" (the time picked: {q['ceiling']})" if q["ceiling"] else ""),
           *([f"  extra practice asked for: {q['practice']} videos"] if q["practice"] else []),
           f"  under {LOW_VIEWS} views: {len(q['low_views'])}", *(f"    {x}" for x in q["low_views"]),
           f"  adds less than two skills to the others: {len(q['adds_little'])}", *(f"    {x}" for x in q["adds_little"]),
           f"  the same video twice (or uploaded twice): {', '.join(q['twice']) or 'none'}"]
    out += [f"  announced: {x['type']}: " + (f"item {x['item']}, after {x['minutes_before']} min" if x["item"] else "in no item")
            for x in q["likely"]] or ["  announced: nothing found in the material (a plan from before 5.0 doesn't say)"]
    w = q["words"]
    out += [f"  notes: {q['notes']}", f"  words on the page: {w['all']} ({w['items']} per item, {w['page']} around them)"]
    return "\n".join(out)


def load(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("result") or data


def load_db(path: Path, plan_id: str) -> dict[str, Any]:
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        row = db.execute("SELECT result FROM plans WHERE id=?", (plan_id,)).fetchone()
    finally:
        db.close()
    if not row or not row[0]:
        raise SystemExit(f"No finished plan {plan_id} in {path}")
    return json.loads(row[0])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--db", type=Path)
    ap.add_argument("--plan", default="")
    args = ap.parse_args(argv)
    if not args.files and not (args.db and args.plan):
        ap.error("give a plan's JSON file, or --db and --plan")
    results = [load(f) for f in args.files] + ([load_db(args.db, args.plan)] if args.db else [])
    sys.stdout.reconfigure(encoding="utf-8")                      # (a title in Turkish, on Windows' console)
    print("\n\n".join(report(quality(r)) for r in results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
