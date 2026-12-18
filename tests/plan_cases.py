"""Made-up video plans shaped like real ones that went wrong (a three-week scope of ten concepts): videos nobody
watched, four videos for one skill, the question the lecturer announced in the last item, a screen of small print per
video; and the owner's case of one topic taught again and again (normal_case). Invented course, videos and quotes.
``case()`` is what the pipeline has before it picks the items; ``old_plan()`` a plan as 4.x saved it."""

import datetime as dt

from studia import plans
from studia.plans import Scope

TODAY, EXAM = dt.date(2026, 11, 16), "2026-11-20"
DAYS = [{"ref": "L1", "day_key": "x|2026-11-04|lecture", "date": "2026-11-04", "week": 6, "urls": {"1": "https://p.example/v?id=1"}}]

# (name, the skills, what it needs first)
TOPICS = [("Heaps", ["state the heap rule", "draw a heap as an array", "find a parent index"], []),
          ("Heap insert", ["append and sift up", "count the swaps"], ["c1"]),
          ("Heap delete", ["swap root and last", "sift down"], ["c1"]),
          ("Heap sort", ["build a heap in place", "sort by repeated delete", "trace heap sort on an array"], ["c2", "c3"]),
          ("Hash tables", ["map a key to a slot", "compute a load factor"], []),
          ("Chaining", ["insert with chaining", "search a chain"], ["c5"]),
          ("Linear probing", ["insert with probing", "delete with a marker", "spot clustering"], ["c5"]),
          ("Graph storage", ["write an adjacency matrix", "write an adjacency list"], []),
          ("Breadth-first search", ["trace the queue", "read off the distances"], ["c8"]),
          ("Depth-first search", ["trace the stack", "classify the edges"], ["c8"])]

# (video, title, channel, views, quality, minutes, {concept: how many of its skills, from the first})
VIDEOS = [("heapall0001", "Heaps and heap sort in full", "Algo Lectures", 840_000, 5, 24, {"c1": 3, "c2": 2, "c3": 2, "c4": 2}),
          ("heapsmall01", "heap lecture 3 (recording)", "someone", 120, 4, 41, {"c1": 2, "c2": 2}),
          ("heapins0001", "Insert into a heap", "Quick CS", 95_000, 4, 6, {"c2": 2}),
          ("heapins0002", "Heap insertion example", "CS Bites", 41_000, 4, 5, {"c2": 1}),
          ("heapsort001", "Heap sort step by step", "Quick CS", 310_000, 4, 9, {"c4": 3}),
          ("hashall0001", "Hash tables: chaining and probing", "Algo Lectures", 520_000, 5, 22, {"c5": 2, "c6": 2, "c7": 2}),
          ("hashtiny001", "hashing hw help", "student42", 88, 4, 15, {"c5": 2, "c7": 2}),
          ("probing0001", "Linear probing and clustering", "CS Bites", 22_000, 4, 8, {"c7": 3}),
          ("graphs00001", "Graph basics", "Algo Lectures", 270_000, 5, 11, {"c8": 2}),
          ("bfsdfs00001", "BFS and DFS traced", "Algo Lectures", 1_900_000, 5, 18, {"c9": 2, "c10": 2}),
          ("bfsonly0001", "BFS in 5 minutes", "Quick CS", 130_000, 4, 5, {"c9": 2}),
          ("dfslow00001", "dfs edges", "tiny channel", 31_000, 5, 12, {"c10": 2})]   # (the backup of BFS and DFS traced)


def concepts():
    out = []
    for i, (name, skills, needs) in enumerate(TOPICS, 1):
        out.append({"id": f"c{i}", "name": name, "summary": f"Use {name.lower()} on a small example.", "weeks": [6 + (i - 1) // 4],
                    "los": [], "kind": "procedure", "importance": "core", "focus": True, "in_scope": True, "skills": skills,
                    "needs": needs, "cues": ["trace …"], "terms": [], "queries": []})
    return out


def case():
    """(concepts, what the search and the check know of each video, the verdicts, the candidates per concept)."""
    cs = concepts()
    skills = {c["id"]: c["skills"] for c in cs}
    videos, verdicts, rows = {}, {}, {c["id"]: [] for c in cs}
    for vid, title, channel, views, quality, minutes, taught in VIDEOS:
        dur = minutes * 60
        videos[vid] = {"title": title, "channel": channel, "channel_id": "", "duration_s": dur, "view_count": views,
                       "has_captions": True, "caption_kind": "auto", "chapters": []}
        each = dur / len(taught)
        for k, (cid, n) in enumerate(taught.items()):
            got, start = skills[cid][:n], k * each
            vd = {"coverage": "full" if n == len(skills[cid]) else "partial", "skills": got, "start": start + 30,
                  "end": start + each - 60, "quality": quality, "note": "", "quotes": [],
                  # (in one video the last skill of each topic is taught outside the part the AI named)
                  "proofs": {s: {"t": start + each - 5 if vid == "heapall0001" and j == n - 1 else start + 40 + 10 * j, "text": f"so now we {s}, like this"}
                             for j, s in enumerate(got)},
                  "errors": [{"t": 60, "text": "writes 2i where it means 2i + 1."}] if vid == "graphs00001" else []}
            verdicts.setdefault(cid, {})[vid] = vd
            rows[cid].append({"video": vid, "title": title, "channel": channel, "duration_s": dur, "views": views, "likes": None,
                              "preferred": False, "received": 0.5, "state": "verified", **vd, "minutes": max(1, round(each / 60))})
    return cs, videos, verdicts, rows


LIKELY = [{"type": "Insert keys with linear probing", "concepts": ["c7"], "where": "2026-11-04, 31:10",
           "quote": "a table like this one, with probing, you will see it again in the exam"}]


def ai_words(items, notes, cs):
    """The AI's answer to assemble_prompt, as a model that keeps to it (and slips once) writes it."""
    by_id = {c["id"]: c for c in cs}
    lines = [{"n": it["n"], "line": f"Trace {by_id[it['concepts'][0]]['name'].lower()} on a small example, step by step."}
             for it in items]
    lines[0]["line"] = "The captions show the skill is covered, but the excerpt was cut."
    return {"title": "Heaps, hashing and graph search", "items": lines,
            "summary": "Hashing first, because your lecturer announced it, then heaps and the two graph searches. It was checked in the captions.",
            "notes": [{"concept": cid, "text": f"**{by_id[cid]['name']}:** the rule in one line.\n\nExample: keys 3, 7, 11."} for cid in notes],
            "checklist": [{"concept": c["id"], "explain": c["summary"], "recognize": ["a table and some keys"]} for c in cs]}


def new_plan(lecture=True):
    cs, videos, verdicts, rows = case()
    for x in LIKELY:
        for cid in x["concepts"]:
            next(c for c in cs if c["id"] == cid)["likely"] = 1
    if lecture:
        cs[6]["lecture"] = {"day_key": DAYS[0]["day_key"], "date": DAYS[0]["date"], "part": 1, "start": 1850, "end": 2600,
                            "t": 1870, "quote": "a table like this one, with probing"}
    # (since 18 Dec the lecturer's own parts are used only when the student asks for them: this plan asks)
    scope = Scope(weeks=[6, 7, 8], own_lectures=lecture)
    items, notes = plans.choose_items(scope, cs, rows)
    r = plans.finalize(ai_words(items, notes, cs), cs, videos,
                       [{"concept": "c7", "question": "Insert 3, 10, 17 into 7 slots.", "answer": "Slots 3, 4, 5.", "source": "ex.pdf p.2"}],
                       "", items=items, verdicts=verdicts, notes=notes, scope=scope, goal="weeks 6–8", goal_en="weeks 6–8",
                       likely=LIKELY, lectures=DAYS, today=TODAY, exam_day=EXAM)
    return {**r, "days_missing": [{"day_key": "d", "date": "2026-11-11", "week": 7}], "materials_missing": []}


def old_plan():
    """A 4.x plan's result: every field the old page had, long texts about captions, alternatives among the items."""
    def item(n, vid, title, minutes, role, concept, **more):
        return {"n": n, "video": vid, "title": title, "channel": "Someone", "channel_id": "", "view_count": 90 * n, "minutes": minutes,
                "duration_s": minutes * 60, "whole": True, "start": 0, "end": minutes * 60, "url": f"https://www.youtube.com/watch?v={vid}",
                "segments": [{"start": 0, "end": minutes * 60, "url": ""}], "role": role, "alternative_to": None, "concepts": [concept],
                "why": "The captions were checked and it covers the listed skills. Shows the whole method on a table of seven slots "
                       "with five keys, then repeats it with deletion and explains every single step again.",
                "limits": "The excerpt doesn't show the last skill; see the supplement.", "captions": "auto, en", "inspected": "captions (auto, en)",
                "state": "verified", "evidence": "", "errors": [{"t": 30, "text": "The captions say four for five.", "url": ""},
                                                                {"t": 90, "text": "writes h(k) = 4 for 11 mod 7; it is 4 only for 4.", "url": ""}],
                "quotes": [{"t": 20, "text": "so we go to the next free slot", "url": "", "skill": "insert with probing"}],
                "excerpts": [{"start": 0, "end": 60, "text": "[0:20] so we go to the next free slot"}],
                "teaches": [{"concept": concept, "state": "partial", "skills": ["insert with probing"], "missing": ["spot clustering"],
                             "proofs": []}], **more}

    items = [item(1, "aaaaaaaaaa1", "Hashing 1", 12, "prerequisite", "c5"), item(2, "aaaaaaaaaa2", "Probing, long", 40, "required", "c7"),
             item(3, "aaaaaaaaaa3", "Probing, again", 9, "alternative", "c7", alternative_to=2),
             item(4, "aaaaaaaaaa4", "Probing homework", 15, "required", "c7"),
             item(5, "aaaaaaaaaa5", "Not looked at", 8, "optional", "c6", state="unchecked", teaches=[{"concept": "c6", "state": "unchecked",
                  "skills": [], "missing": []}], why="", quotes=[], errors=[])]
    return {"title": "Hashing", "summary": "Three videos teach hashing. What is missing is explained in a written supplement.", "items": items,
            "schedule": [{"day": "Mon 16 Nov", "items": [1, 2], "minutes": 52}, {"day": "Fri 20 Nov", "items": [4], "minutes": 15}],
            "total_minutes": 67, "optional_minutes": 17, "materials_missing": [], "days_missing": 1, "practice": [], "gaps": "",
            "concepts": [{"id": f"c{i}", "name": n, "in_scope": True} for i, (n, _, _) in enumerate(TOPICS, 1)],
            "checklist": [{"concept": "c5", "name": "Hash tables", "explain": "Keys go to slots.", "recognize": []}],
            "coverage": [{"concept": "c7", "name": "Linear probing", "in_scope": True, "state": "partial", "items": [2, 3, 4], "note": "",
                          "skills": [{"text": "spot clustering", "how": "supplement", "items": []}], "why": "Nothing found."}],
            "supplements": [{"concept": "c7", "name": "Linear probing", "text": "Clusters grow: **runs** of full slots."}],
            "completeness": {"goal": "Quiz 2", "headline": "Complete for Quiz 2: all skills are covered.", "level": "full", "complete": True,
                             "skills": 4, "video": 3, "optional": 0, "supplement": 1, "missing": 0, "missing_list": [], "extras": [],
                             "no_video": [], "over_budget": 0},
            "listened": {"heard": 1, "seconds": 9, "skipped": []},
            "changes": {"added": [4], "replaced": [{"old": "An older one", "new": 2, "why": "better"}], "removed": []}}


# The owner's case (13 Dec 2026): three channels explain the normal table, two work through the same example, and one
# of those two is up again on another channel. (video, title, channel, views, quality, minutes, the skills it teaches)
NORMAL_SKILLS = ["standardise a value to z", "read a probability from the table", "find P(a < X < b)",
                 "find x from a probability"]
NORMAL_VIDEOS = [("ztable00001", "The standard normal table explained", "Stats Hall", 640_000, 5, 11, [0, 1]),
                 ("ztable00002", "How to read a z table", "Quick Stats", 380_000, 4, 9, [0, 1]),
                 ("ztable00003", "Z table tutorial for beginners", "Prof Lee", 95_000, 4, 14, [0, 1]),
                 ("normex00001", "Normal distribution worked example: P(a < X < b)", "Math Help", 210_000, 4, 10, [2, 3]),
                 ("normex00002", "Probability between two values of a normal variable, example", "Tutor Den", 120_000, 4, 9, [2, 3]),
                 ("normex00003", "Normal Distribution Worked Example: P(a < X < b) [re-upload]", "Stats Mirror", 3_000, 4, 10, [2, 3])]


def normal_case():
    """The owner's case as case() gives it: (concepts, videos, verdicts, rows). The worked examples say so."""
    c = {"id": "n1", "name": "The normal table", "summary": "Find normal probabilities with the table.", "weeks": [9], "los": [],
         "kind": "procedure", "importance": "core", "focus": True, "in_scope": True, "skills": NORMAL_SKILLS, "needs": [],
         "cues": ["P(X < 12) when X is normal"], "terms": [], "queries": []}
    videos, verdicts, rows = {}, {"n1": {}}, {"n1": []}
    for vid, title, channel, views, quality, minutes, taught in NORMAL_VIDEOS:
        dur = minutes * 60
        videos[vid] = {"title": title, "channel": channel, "channel_id": "", "duration_s": dur, "view_count": views,
                       "has_captions": True, "caption_kind": "auto", "chapters": []}
        got = [NORMAL_SKILLS[i] for i in taught]
        vd = {"coverage": "partial", "skills": got, "start": 20, "end": dur - 30, "quality": quality, "note": "", "quotes": [],
              "examples": vid.startswith("normex"), "errors": [],
              "proofs": {s: {"t": 60 + 90 * j, "text": f"so now we {s}, like this"} for j, s in enumerate(got)}}
        verdicts["n1"][vid] = vd
        rows["n1"].append({"video": vid, "title": title, "channel": channel, "duration_s": dur, "views": views, "likes": None,
                           "preferred": False, "received": 0.5, "state": "verified", **vd, "minutes": max(1, round((dur - 50) / 60))})
    return [c], videos, verdicts, rows


def normal_plan(minutes=60, extra_practice=False):
    cs, videos, verdicts, rows = normal_case()
    scope = Scope(weeks=[9], minutes=minutes, extra_practice=extra_practice)
    items, notes = plans.choose_items(scope, cs, rows)
    return plans.finalize({}, cs, videos, [], "", items=items, verdicts=verdicts, notes=notes, scope=scope, today=TODAY)
