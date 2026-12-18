"""What a video plan decides in code (planpicks.py, and plans.py around it): which pages of a file go, the announced
question first, which videos are worth it, the lecturer's own explanation, proofs inside the part, the free exam day."""

import copy
import datetime as dt
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

import plan_cases
from studia import planpicks as picks, plans
from studia.plans import Scope, match_quote
from test_plans import env  # noqa: F401 - a fixture

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import plan_quality  # noqa: E402

FORBIDDEN = re.compile(r"caption|subtitle|excerpt|supplement|skill|\bchecked\b", re.I)


# ------------------------------------------------------------------ the material
def _long_file(env, monkeypatch, star):  # noqa: F811
    """Week 1's file as 26 pages of 1,000 characters, and what the lecturer said about it in class."""
    from studia import store
    from studia.domain import Segment, Transcript

    pages = [f"Page {n} of the notes. " + f"filler{n} " * 110 for n in range(1, 27)]
    pages[6] = "Example 6. Solve the recurrence with the master method. " + "recurrence " * 80
    env.lib.set_material_text("r1", pages)
    segs = [Segment(i * 10, i * 10 + 5, f"Nothing special about point {i}.", "en", 0.9) for i in range(20)]
    segs[12] = Segment(120, 126, star, "en", 0.9)
    tr = Transcript(delivery_id="r", segments=segs, duration_s=3000, speech_s=100, language_seconds={"en": 100}, model="m",
                    device="cpu", engine_version="t", created_at="2026-09-23T12:00:00")
    env.lib.save_transcript(tr, store.save_transcript(tr))
    return pages


def test_a_file_goes_whole_and_says_nothing_is_left_out(env, monkeypatch):  # noqa: F811
    _long_file(env, monkeypatch, "Nothing at all.")
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1]))
    assert [int(n) for n in re.findall(r"\[p\.(\d+)\]", facts["pack"])] == list(range(1, 27)) and facts["materials_cut"] == []
    assert "left out" not in facts["pack"] and "(cut)" not in facts["pack"]


def test_the_page_the_lecturer_marked_reaches_the_ai_when_not_all_fits(env, monkeypatch):  # noqa: F811
    """Page 7 of a 26,000-character file held the example the lecturer announced: the first 9,000 characters were sent."""
    pages = _long_file(env, monkeypatch, "Example 6 with the recurrence, this will be on the quiz, look at it again.")
    assert sum(map(len, pages)) > 24_000
    monkeypatch.setattr(plans, "PACK_CHARS", 12_000)
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1]))
    sent = [int(n) for n in re.findall(r"\[p\.(\d+)\]", facts["pack"])]
    assert 7 in sent and "master method" in facts["pack"] and len(facts["pack"]) <= 12_000
    assert len(sent) >= 5 and min(sent) <= 5 and max(sent) >= 20 and sent == sorted(sent)       # and pages from all over
    assert "rest of the file left out" not in facts["pack"] and facts["materials_cut"][0]["title"] == "Week01"
    assert "⭐" in facts["pack"] and "Example 6 with the recurrence" in facts["pack"]               # the lecture's own words too


def test_the_pages_that_matter_by_what_was_shown_and_said():
    pages = ["cover", "a) series b) parallel c) bridge d) delta networks", "Example 2 voltage", "plain text", "more text here"]
    assert picks.page_scores(pages, [], [4])[3] >= 4                              # on screen at the starred moment
    said = picks.page_scores(pages, ["case C or D will come in the exam"])
    assert max(range(5), key=lambda i: said[i]) == 1 and said[4] == 0
    text, left = picks.file_excerpt([(n, "x" * 100) for n in range(1, 11)], [0] * 6 + [5, 0, 0, 0], 420)
    assert 7 not in left and len(text) <= 420 and sorted([*left, 7]) != list(range(1, 11))


@pytest.mark.parametrize("said,cases", [
    ("in case a student asks, the recurrence relation is solved by unrolling", set()), ("In case B is zero, stop", set()),
    ("in this case a wire is cut", set()), ("part a of it", set()), ("case C or D will come", {"c", "d"}),
    ("look at part A", {"a"}), ("case (a) is the hard one", {"a"}), ("in part b you need it", {"b"}), ("cases a and b", {"a", "b"})])
def test_in_case_a_student_asks_is_no_case_a(said, cases):
    assert picks._cases(said) == cases


def test_in_case_takes_no_page_before_the_one_the_lecturer_names():
    pages = ["intro a) first b) second", "The recurrence relation of merge sort, solved by unrolling", "plain text"]
    scores = picks.page_scores(pages, ["in case a student asks, the recurrence relation is solved by unrolling"])
    assert scores[0] == 0 and scores[1] > 0


@pytest.mark.parametrize("said", ["örnek 6 sınavda çıkacak", "6. örnek sınavda çıkacak", "6. örneğe tekrar bakın"])
def test_turkish_speech_points_to_an_example_of_english_slides(said):
    pages = ["cover", "Example 5. A lamp.", "Example 6. A motor.", "6. Example 7", "plain text"]
    scores = picks.page_scores(pages, [said])
    assert scores[2] == 4 and scores[1] == 1 and scores[3] == 1 and scores[0] == scores[4] == 0


def test_numbers_are_matched_whatever_the_word_order_and_language():
    pages = ["a", "Problem 3", "Alıştırma 4", "Soru 12", "Örnek 2"]
    at = lambda said: [i for i, x in enumerate(picks.page_scores(pages, [said])) if x >= 3]  # noqa: E731
    assert at("3. soruya bakın") == [1] and at("exercise 4 is like the quiz") == [2] and at("question 12") == [3]
    assert at("example 2") == [4] and at("5. sayfadaki") == [4] and at("slayt 1") == [0]
    assert at("cevap 12. Örneğin böyle") == [] and at("toplam 3. Örnek 2 ise") == [4]      # "for example"; a sentence's end


def test_the_page_a_turkish_lecturer_marked_reaches_the_ai(env, monkeypatch):  # noqa: F811
    _long_file(env, monkeypatch, "6. örnek sınavda çıkacak, ona tekrar bakın, this will be on the quiz.")
    env.lib.set_material_text("r1", [f"Example {6 if n == 20 else 100 + n}. " + f"filler{n} " * 110 for n in range(1, 27)])
    monkeypatch.setattr(plans, "PACK_CHARS", 12_000)
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1]))
    assert "[p.20] Example 6." in facts["pack"] and "[p.19]" not in facts["pack"]      # (every page has an example)


def test_smaller_models_get_what_their_window_holds(monkeypatch):
    from studia import appconfig, chatlimits
    from studia.config import Settings

    appconfig.update({"ai_provider": "claude"})
    big = plans.pack_room(Scope(), Settings(ai_model="sonnet"))
    assert big <= plans.PACK_CHARS
    real = chatlimits.of
    monkeypatch.setattr(chatlimits, "of", lambda p, m="": type("L", (), {**vars(real(p, m)), "window": 32_000})())
    assert plans.pack_room(Scope(), Settings(ai_model="sonnet")) < min(big, 70_000)


# ------------------------------------------------------------------ what was announced
def test_announced_types_need_their_evidence_and_put_their_topics_first():
    cs = plan_cases.concepts()
    pack = "=== LECTURE L2 (week 7) ===\n[31:10] a table like this one, with linear probing, you will see it again in the exam"
    days = [{"ref": "L2", "date": "2026-11-11"}]
    raw = {"likely": [
        {"type": "Graph proofs", "concepts": ["c8"], "quote": "graphs are certainly on the final exam this year", "where": "L2"},
        {"type": "Linear probing on a table", "concepts": ["c7", "zz"], "quote": "with linear probing, you will see it again in the exam",
         "where": "L2, 31:10"}, {"type": "", "concepts": ["c1"], "quote": "you will see it again in the exam"}, "x"]}
    got = plans.clean_likely(raw, cs, pack, days)
    assert [(x["type"], x["concepts"], x["where"]) for x in got] == [("Linear probing on a table", ["c7"], "2026-11-11, 31:10")]
    assert cs[6]["likely"] == 1 and not cs[7].get("likely")                          # the made-up quote: not announced
    order = picks.study_order(cs)
    assert order[:2] == ["c5", "c7"] and sorted(order) == sorted(c["id"] for c in cs)  # what it needs, then it
    cs[0]["needs"], cs[1]["needs"] = ["c2"], ["c1"]                                  # two that need each other: no loop
    assert len(picks.study_order(cs)) == 10


# ------------------------------------------------------------------ the videos
def _rows(**views):
    return {"c1": [{"video": v, "state": "verified", "coverage": "full", "skills": sk, "quality": q, "views": n, "minutes": 5,
                    "preferred": pref, "received": 0.5, "errors": []} for v, (n, sk, q, pref) in views.items()]}


def test_a_hardly_watched_video_stays_only_when_nothing_better_teaches_half_of_it():
    c = [{"id": "c1", "name": "A", "skills": ["a", "b", "c", "d"], "in_scope": True}]
    low, all4 = 120, ["a", "b", "c", "d"]
    ids = lambda rows: [r["video"] for r in picks.drop_unwatched(rows, c)["c1"]]  # noqa: E731
    assert ids(_rows(low=(low, all4, 5, False), big=(50_000, ["a", "b"], 4, False))) == ["big"]        # half: enough
    assert ids(_rows(low=(low, all4, 5, False), big=(50_000, ["a"], 4, False))) == ["low", "big"]      # too little
    assert ids(_rows(low=(low, all4, 5, False), big=(50_000, all4, 2, False))) == ["low", "big"]       # badly explained
    assert ids(_rows(low=(low, all4, 5, True), big=(50_000, all4, 4, False))) == ["low", "big"]        # a preferred channel
    assert ids(_rows(low=(None, all4, 5, False), big=(50_000, all4, 4, False))) == ["low", "big"]      # views not known
    assert ids(_rows(low=(999, all4, 5, False), other=(1_000, all4, 4, False))) == ["other"]


def _video(v, skills, views=50_000, coverage="partial", quality=4):
    return {"video": v, "state": "verified", "coverage": coverage, "skills": skills, "quality": quality, "views": views,
            "minutes": 5, "preferred": False, "received": 0.5, "errors": []}


def test_a_hardly_watched_video_stays_for_the_concept_nothing_else_teaches():
    cs = [{"id": "c", "name": "C", "skills": ["a", "b", "x", "y"]}, {"id": "e", "name": "E", "skills": ["p", "q"]}]
    rows = {"c": [_video("low", ["a", "b", "x", "y"], 900, "full"), _video("big", ["a", "b", "x", "y"], coverage="full")],
            "e": [_video("low", ["p", "q"], 900, "full")]}
    left = picks.drop_unwatched(rows, cs)
    assert {cid: [r["video"] for r in rs] for cid, rs in left.items()} == {"c": ["big"], "e": ["low"]}
    chosen = picks.choose(cs, left, ["c", "e"])
    assert [(it["video"], it["concepts"]) for it in chosen] == [("big", ["c"]), ("low", ["e"])]
    assert picks.untaught(cs, chosen, left) == {}


def test_a_skill_two_videos_teach_on_the_side_stays_in_the_plan():
    """Each of the two dropped the concept because of the other: the skill was in no part to watch and in no note."""
    cs = [{"id": "c", "name": "C", "summary": "", "cues": [], "skills": ["a", "b", "d"]},
          {"id": "e", "name": "E", "summary": "", "cues": [], "skills": ["e1", "e2", "e3"]},
          {"id": "f", "name": "F", "summary": "", "cues": [], "skills": ["f1", "f2", "f3"]}]
    rows = {"c": [_video("v1", ["a", "b"]), _video("v2", ["d"]), _video("v3", ["d"])],
            "e": [_video("v2", ["e1", "e2", "e3"], coverage="full")], "f": [_video("v3", ["f1", "f2", "f3"], coverage="full")]}
    for k, rs in enumerate(rows.values()):
        for r in rs:
            r.update(start=100 * k, end=100 * k + 60, title=r["video"], channel="")
    items, notes = plans.choose_items(Scope(), cs, rows)
    of = {it["video"]: it["concepts"] for it in items}
    assert of["v1"] == ["c"] and len([v for v in ("v2", "v3") if "c" in of[v]]) == 1 and notes == {}   # one of them, once
    verdicts = {cid: {r["video"]: r for r in rs} for cid, rs in rows.items()}
    r = plans.finalize({}, cs, {v: {"title": v, "duration_s": 900} for v in of}, [], "", items=items, verdicts=verdicts, notes=notes)
    assert r["completeness"]["missing_list"] == [] and r["completeness"]["complete"]
    assert picks.untaught(cs, [{**it, "concepts": [c for c in it["concepts"] if c != "c" or it["video"] == "v1"]} for it in items],
                          rows) == {"c": ["d"]}                          # on no item about it: a note, never silence


def test_each_topic_once_by_the_video_worth_its_time():
    """(Until 14 Dec: the fewest videos. BFS in 5 minutes now teaches BFS; the long one stays for DFS alone.)"""
    r = plan_cases.new_plan(lecture=False)
    required = [it for it in r["items"] if it["role"] == "required"]
    assert [it["video"] for it in required] == ["hashall0001", "heapall0001", "graphs00001", "bfsonly0001", "bfsdfs00001"]
    assert [it["concepts"] for it in required][-2:] == [["c9"], ["c10"]]
    q = plan_quality.quality(r)
    assert q["low_views"] == [] and q["twice"] == [] and q["adds_little"] == []
    # a skill only one more video would teach: a note, not a video
    assert {s["concept"] for s in r["supplements"]} == {"c4", "c7"}
    backups = [it for it in r["items"] if it["role"] == "alternative"]
    assert len({it["alternative_to"] for it in backups}) == len(backups) and all(not it["errors"] for it in backups)
    # every topic of the chosen weeks is in the plan, whatever was announced (the owner's decision)
    assert {c for it in required for c in it["concepts"]} == {f"c{i}" for i in range(1, 11)} and r["completeness"]["complete"]


def test_an_update_gives_numbers_only_of_what_has_one_on_the_page():
    items = plan_cases.normal_plan(minutes=60)["items"]
    backup = next(it for it in items if it["role"] == "alternative")
    was = {"items": [it for it in items if it["video"] != backup["video"]] + [{"video": "gone0000001", "title": "Gone"}]}
    assert plans.changes_since(was, items) == {"added": [], "replaced": [], "removed": ["Gone"]}
    was["items"] = [it for it in was["items"] if it["video"] != items[0]["video"]]
    assert plans.changes_since(was, items)["added"] == [items[0]["n"]]


def test_the_line_in_the_list_counts_the_lecture_parts_apart():
    r = plan_cases.new_plan()
    own = sum(it.get("kind") == "lecture" for it in r["items"])
    n = sum(it["role"] != "alternative" for it in r["items"]) - own
    assert own == 1 and plans.done_line(r) == f"{n} videos + 1 part of your lectures · {r['total_minutes']} min"
    r = plan_cases.new_plan(lecture=False)
    n = sum(it["role"] != "alternative" for it in r["items"])
    assert plans.done_line(r) == f"{n} videos · {r['total_minutes']} min"
    only = {"items": [{"role": "required", "kind": "lecture"}], "total_minutes": 9}
    assert plans.done_line(only) == "1 part of your lectures · 9 min"


def test_two_needed_videos_never_share_their_only_skill():
    c = [{"id": "c1", "name": "A", "skills": ["a"], "in_scope": True}]
    rows = _rows(x=(9_000, ["a"], 4, False), y=(90_000, ["a"], 4, False), z=(900_000, ["a"], 3, False))
    chosen = picks.choose(c, rows, ["c1"])
    assert [(it["video"], it["role"]) for it in chosen] == [("y", "required"), ("x", "alternative")]


def test_an_update_keeps_the_video_the_student_already_has():
    c = [{"id": "c1", "name": "A", "skills": ["a"], "in_scope": True}]
    rows = _rows(x=(9_000, ["a"], 4, False), y=(90_000, ["a"], 4, False))
    assert picks.choose(c, rows, ["c1"], kept=["x"])[0]["video"] == "x"


def test_a_topic_nobody_could_look_into_gets_its_likeliest_video_as_optional():
    c = [{"id": "c1", "name": "A", "skills": ["a"], "in_scope": True}]
    rows = {"c1": [{"video": "low", "state": "unverified", "views": 10}, {"video": "ok", "state": "unverified", "views": 5_000}]}
    assert picks.choose(c, rows, ["c1"]) == [{"video": "ok", "concepts": ["c1"], "role": "optional"}]


# ------------------------------------------------------------------ the owner's rules (13 Dec 2026)
def test_one_video_of_each_kind_and_the_real_total_under_the_time():
    """Three channels explain the normal table and two work the same example (one of them re-uploaded): the plan
    keeps one of each kind, the others are no more than "Didn't get it? Try this", and its total stays under the time."""
    r = plan_cases.normal_plan(minutes=60)
    watch = [it for it in r["items"] if it["role"] != "alternative"]
    assert [it["video"] for it in watch] == ["ztable00001", "normex00001"]
    taught = [{s for x in it["teaches"] for s in x["skills"]} for it in watch]
    assert taught[0] and taught[1] and not taught[0] & taught[1]                # the second adds a kind of question
    assert all(it["alternative_to"] for it in r["items"] if it not in watch)   # a backup sits under its video
    assert "normex00003" not in {it["video"] for it in r["items"]}              # the re-upload: nowhere
    assert r["total_minutes"] == sum(it["minutes"] for it in watch) < 60       # the real total, not the time picked
    q = plan_quality.quality(r)
    assert q["adds_little"] == [] and q["twice"] == [] and q["minutes"] == r["total_minutes"]
    tight = plan_cases.normal_plan(minutes=15)                                  # room for one: the explanation
    assert [it["video"] for it in tight["items"] if it["role"] == "required"] == ["ztable00001"]
    assert tight["total_minutes"] <= 15


def test_extra_practice_only_when_asked_and_still_under_the_time():
    plain = plan_cases.normal_plan(minutes=60)
    assert not any(it.get("practice") for it in plain["items"]) and plans.Scope().extra_practice is False
    more = plan_cases.normal_plan(minutes=60, extra_practice=True)
    practice = [it for it in more["items"] if it.get("practice")]
    assert [(it["video"], it["role"]) for it in practice] == [("normex00002", "required")]     # the same topic, worked again
    assert more["total_minutes"] <= 60 and more["total_minutes"] > plain["total_minutes"]
    assert plan_quality.quality(more)["adds_little"] == []                       # (asked for: not counted as a repeat)
    tight = plan_cases.normal_plan(minutes=25, extra_practice=True)               # no room: the extra practice goes first
    assert not any(it.get("practice") for it in tight["items"]) and tight["total_minutes"] <= 25
    assert Scope.from_json({"extra_practice": "true"}).extra_practice and not Scope.from_json({}).extra_practice


def test_a_re_upload_is_one_video():
    def v(title, minutes):
        return {"title": title, "duration_s": minutes * 60}
    same = picks.same_upload
    assert same(v("Avalanche Breakdown and Zener Breakdown Effect Explained", 9),
                v("Avalanche breakdown and Zener breakdown effect explained (Re-upload)", 9.1))
    assert same(v("Normal distribution worked example HD", 10), v("Normal Distribution - Worked Example", 10))
    assert not same(v("Heap sort part 1", 12), v("Heap sort part 2", 12))                   # numbers differ
    assert not same(v("Linear probing", 8), v("Linear probing", 14))                        # another video of that name
    assert not same(v("Bayes theorem", 8), v("Total probability", 8)) and not same(v("", 5), v("", 5))
    assert same(v("How to read a z table", 0), v("How to read a z table", 0))
    assert not same(v("Linear probing", 0), v("Linear probing", 0))                      # too short a title to tell
    hits = [v("Avalanche Breakdown Explained", 9), v("Zener diodes", 7), v("Avalanche breakdown explained!", 9)]
    assert picks.first_uploads(hits) == hits[:2]
    cs, _, _, rows = plan_cases.normal_case()
    kept = {r["video"] for r in picks.drop_copies(rows, cs)["n1"]}
    assert "normex00001" in kept and "normex00003" not in kept                   # the copy with 3,000 views goes
    kept = {r["video"] for r in picks.drop_copies(rows, cs, kept=["normex00003"])["n1"]}
    assert "normex00003" in kept and "normex00001" not in kept                   # an update keeps the one it has
    q = plan_quality.quality({"items": [{"video": "a", "title": "Heap sort HD", "duration_s": 600, "role": "required"},
                                        {"video": "b", "title": "Heap sort", "duration_s": 604, "role": "required"}]})
    assert q["twice"] == ["Heap sort", "Heap sort HD"]                           # the script counts as the app does


@pytest.mark.parametrize("a, b", [
    ("How to insert a node in a binary search tree", "How to delete a node in a binary search tree"),
    ("Half Wave Rectifier with capacitor filter explained with examples",
     "Full Wave Rectifier with capacitor filter explained with examples"),
    ("Hypothesis test for the mean, known variance", "Hypothesis test for the mean, unknown variance"),
    ("Confidence interval for the mean when sigma is known", "Confidence interval for the mean when sigma is unknown"),
    ("Red black tree insertion step by step", "Red black tree deletion step by step"),
    ("NPN transistor biasing circuits explained", "PNP transistor biasing circuits explained"),
    ("Normal distribution: find P(X < a)", "Normal distribution: find P(X > a)"),
    ("Stacks in C", "Stacks in C++"), ("Stacks in C", "Stacks in C#")])
def test_one_word_apart_is_two_videos(a, b):
    assert not picks.same_upload({"title": a, "duration_s": 600}, {"title": b, "duration_s": 606})


def test_a_copy_stays_where_it_is_the_only_video_of_a_topic():
    cs = [{"id": "c1", "name": "A", "skills": ["a"]}, {"id": "c2", "name": "B", "skills": ["b"]}]
    rows = {"c1": [{**_video("A", ["a"], coverage="full"), "title": "Binomial distribution worked", "duration_s": 600}],
            "c2": [{**_video("B", ["b"], 900, "full"), "title": "Binomial distribution worked (HD)", "duration_s": 600}]}
    left = picks.drop_copies(rows, cs)
    assert {cid: [r["video"] for r in rs] for cid, rs in left.items()} == {"c1": ["A"], "c2": ["B"]}
    rows["c2"].append({**_video("A", ["b"], coverage="full"), "title": "Binomial distribution worked", "duration_s": 600})
    left = picks.drop_copies(rows, cs)                                           # the kept one is there and teaches it all
    assert {cid: [r["video"] for r in rs] for cid, rs in left.items()} == {"c1": ["A"], "c2": ["A"]}


def test_a_new_plan_has_no_deadline_and_an_old_one_still_opens(env):  # noqa: F811
    from studia.plans import PlanRunner

    runner = PlanRunner(env.svc)
    pid = runner.create("c", {"weeks": [1], "minutes": 60, "deadline": "2026-12-20", "extra_practice": True})
    scope = env.lib.plan(pid)["scope"]
    assert scope["deadline"] == "" and scope["extra_practice"] is True and scope["minutes"] == 60
    old = Scope.from_json({"weeks": [1], "deadline": "2026-11-20", "allow_tr": False})
    assert old.deadline == "2026-11-20" and old.extra_practice is False


# ------------------------------------------------------------------ the lecturer's own explanation
DAY = "# X 101\n\n## Part 1 (09:00)\n" + "\n".join(
    f"[{m:02d}:00] now we look at step {m} of linear probing and move on to the next free slot of the table" for m in range(40)) + \
    "\n\n## Part 2 (10:00)\n[00:10] welcome back"


def test_a_lecture_passage_is_borne_out_by_its_transcript():
    days = [{"ref": "L1", "day_key": "k", "date": "2026-11-04"}]
    say = {"ref": "L1", "part": 1, "from": "10:00", "to": "20:30", "quote": "we look at step 11 of linear probing"}

    def at(**more):
        return picks.passage({**say, **more}, days, lambda key: DAY, match_quote)

    got = at()
    # 45 s early, at the start of the lecturer's paragraph (18 Dec: 20 s early came in mid-sentence, hard to follow)
    assert (got["part"], got["start"], got["end"], got["t"]) == (1, 540, 1230, 660) and got["day_key"] == "k"
    assert at(part=2)["part"] == 1                                       # the quote is in part 1, whatever the AI said
    assert at(quote="we look at step 35 of linear probing") is None      # said, but not in those minutes
    assert at(quote="a red black tree keeps its height") is None and at(ref="L9") is None and at(to="09:00") is None
    assert at(**{"from": "50:00", "to": "59:00"}) is None                # past the recording's words
    assert picks.passage(None, days, lambda key: DAY, match_quote) is None


def test_the_lecture_part_teaches_its_topic_alone_right_after_what_it_needs():
    """(Until 14 Dec a video about the same topic came after the lecturer's part: the same thing twice.)"""
    r = plan_cases.new_plan()
    first, part = r["items"][:2]
    assert "c5" in first["concepts"] and "c7" not in first["concepts"]              # what the announced one needs
    assert part["kind"] == "lecture" and part["concepts"] == ["c7"] and part["url"] == "https://p.example/v?id=1&start=1850"
    assert part["minutes"] == 12 and [it["n"] for it in r["items"] if "c7" in it["concepts"]] == [2]
    assert plan_quality.quality(r)["likely"] == [{"type": plan_cases.LIKELY[0]["type"], "item": 2,
                                                  "minutes_before": first["minutes"]}]
    assert "c7" not in {s["concept"] for s in r["supplements"]}                   # the lecturer teaches it all
    joined = picks.lecture_items([{"id": "a", "lecture": {"day_key": "k", "part": 1, "start": 0, "end": 300}},
                                  {"id": "b", "lecture": {"day_key": "k", "part": 1, "start": 200, "end": 500}},
                                  {"id": "c", "lecture": {"day_key": "k", "part": 2, "start": 200, "end": 500}}])
    assert [(x["concepts"], x["lecture"]["start"], x["lecture"]["end"]) for x in joined] == [(["a", "b"], 0, 500), (["c"], 200, 500)]


# ------------------------------------------------------------------ truth
def test_every_proof_is_inside_the_part_to_watch():
    r = plan_cases.new_plan()
    stretched = 0
    for it in (it for it in r["items"] if it["video"]):
        inside = [(s["start"], s["end"]) for s in it["segments"]]
        for x in it["teaches"]:
            for p in x["proofs"]:
                assert any(a <= p["t"] <= b for a, b in inside), (it["title"], p, inside)
                stretched += it["video"] == "heapall0001"
    assert stretched                                    # (the video whose proofs the AI's own parts left out)
    assert picks.with_proofs([[100, 200]], [250], 900) == [[100, 310]]              # near: stretched
    assert picks.with_proofs([[100, 200]], [700], 900) == [[100, 200], [680, 790]]  # far: a part of its own
    assert picks.with_proofs([[100, 200]], [150], 900) == [[100, 200]]


def test_what_was_not_seen_is_not_said_to_be_missing_from_a_video():
    r = plan_cases.new_plan()
    part = next(x for it in r["items"] for x in it["teaches"] if x["concept"] == "c4")
    assert part["not_seen"] == ["trace heap sort on an array"] and "missing" not in part
    assert "never write that the video lacks it" in plans.verify_prompt([], {}, {})


# ------------------------------------------------------------------ the days and the words
def test_nothing_is_planned_for_the_exam_day():
    items = [{"n": n, "role": "required", "minutes": 50} for n in range(1, 7)] + [{"n": 7, "role": "optional", "minutes": 5}]
    today, days = dt.date(2026, 11, 16), picks.study_days
    got = days(items, today, "2026-11-19")                              # three days: Monday, Tuesday, Wednesday
    assert [d["date"] for d in got] == ["2026-11-16", "2026-11-17", "2026-11-18"]
    assert [n for d in got for n in d["items"]] == [1, 2, 3, 4, 5, 6] and [d["minutes"] for d in got] == [100, 100, 100]
    assert len(days(items, today, "2026-11-17")) == 1 and days(items, today, "2026-11-16") == []      # today: no plan
    assert all(d["date"] < plan_cases.EXAM for d in plan_cases.new_plan()["schedule"])
    assert len(days(items[:1], today, "2026-11-30")) == 1 and days([], today, "") == []


def _course_with(monkeypatch, **e):
    """A course with one quiz in the week of Mon 23 Nov."""
    from studia import views

    week = {"no": 10, "start": "2026-11-23", "end": "2026-11-29", "classes": [{"date": x} for x in e.pop("classes", [])]}
    quiz = {"key": "q2", "name": "Quiz 2", "kind": "quiz", "no": 2, "week": 10, "ahead": True, **e}
    monkeypatch.setattr(views, "course_detail", lambda *a, **k: {"id": "c", "weeks": [week], "assessments": [quiz], "alerts": {}})


def test_the_days_stop_before_the_quiz_not_at_the_end_of_its_week(env, monkeypatch):  # noqa: F811
    """The dialog's deadline is the last day of the quiz's week: the quiz on Wednesday had videos on it and after it."""
    scope = Scope(focus="Quiz 2", focus_key="q2", deadline="2026-11-29")
    day = lambda today, sc=scope: plans.exam_day(env.lib, env.svc.settings, "c", sc, dt.date.fromisoformat(today))  # noqa: E731
    _course_with(monkeypatch, date="2026-11-25")
    assert day("2026-11-20") == day("2026-11-20", Scope(focus="Quiz 2")) == "2026-11-25"           # by its key, or its name
    assert day("2026-11-25") == "2026-11-25" and day("2026-11-26") == ""                          # today; over
    assert day("2026-11-20", Scope(deadline="2026-11-29")) == "" == day("2026-11-20", Scope(focus="Quiz 7"))
    _course_with(monkeypatch, classes=["2026-11-24", "2026-11-26"])
    assert [day(x) for x in ("2026-11-20", "2026-11-24", "2026-11-25")] == ["2026-11-24", "2026-11-26", "2026-11-26"]
    _course_with(monkeypatch, kind="midterm")                                                     # only its week is known
    assert [day(x) for x in ("2026-11-20", "2026-11-24", "2026-11-29", "2026-11-30")] == \
        ["2026-11-23", "2026-11-25", "2026-11-29", ""]

    cs, videos, verdicts, rows = plan_cases.case()
    items, notes = plans.choose_items(scope, cs, rows)

    def dates(deadline, exam):
        r = plans.finalize({}, cs, videos, [], "", items=items, verdicts=verdicts, notes=notes, today=dt.date(2026, 11, 24),
                           scope=Scope(deadline=deadline), exam_day=exam)
        return [d["date"] for d in r["schedule"]]
    # a deadline of the scope (plans from before 5.0) no longer counts: the exam's day does, with no exam no end day
    assert dates("2026-11-29", "") == dates("", "") == ["2026-11-24", "2026-11-25"]
    assert dates("2026-11-29", "2026-11-25") == dates("", "2026-11-25") == ["2026-11-24"]
    assert dates("2026-11-25", "2026-11-29") == dates("", "2026-11-29") == ["2026-11-24", "2026-11-25"]


COURSE_WORDS = ["All three conditions must be checked before a set is a subspace.", "First you learn how a subspace is checked, then bases.",
                "The supplement of an angle of 30 degrees is 150 degrees.", "The RNA transcript leaves the nucleus.",
                "Read the excerpt and name the author's tone.", "Negotiation is a skill a manager learns.",
                "Alt uzay olduğu üç koşulla kontrol edilir.", "Beceri gerektiren işlerde ücret artar."]
APP_WORDS = ["The captions show the method.", "It covers the listed skills.", "The plan was checked twice.", "See the supplement.",
             "This is explained in a written supplement.", "The video's transcript stops early.", "The excerpt was cut.",
             "The proof is not shown in the excerpt.", "Altyazılarda bu adım yok.", "Eksik beceriler notta.", "Videolar tek tek kontrol edildi."]


def test_only_sentences_about_the_app_go_not_the_courses_own_words():
    for s in COURSE_WORDS:
        assert picks.plain(s) == s == picks.plain_note(s) and not picks.OF_CAPTIONS.search(s), s
    for s in APP_WORDS:
        assert picks.plain(s + " Then bases.") == "Then bases.", s


def test_a_checklist_row_never_loses_its_explanation():
    cs = [{"id": "c1", "name": "Subspaces", "summary": "Test a set.", "cues": ["is it a subspace?"], "skills": []}]
    row = lambda **x: plans.finalize({"checklist": [{"concept": "c1", **x}]}, cs, {}, [], "", items=[])["checklist"][0]  # noqa: E731
    got = row(explain=COURSE_WORDS[0], recognize=["closure has to be checked"])
    assert got["explain"] == COURSE_WORDS[0] and got["recognize"] == ["closure has to be checked"]
    got = row(explain="The captions show it.", recognize=["the excerpt was cut"])
    assert got["explain"] == "Test a set." and got["recognize"] == ["is it a subspace?"]


def test_the_texts_are_short_and_not_about_the_app():
    r = plan_cases.new_plan()
    assert len(r["summary"].split()) <= picks.SUMMARY_WORDS and "captions" not in r["summary"]
    for it in r["items"]:
        assert 0 < len(it["why"].split()) <= picks.LINE_WORDS, it["why"]
    shown = [r["summary"], r["title"], *(it["why"] for it in r["items"]), *(s["text"] for s in r["supplements"]),
             *(e["text"] for it in r["items"] for e in it["errors"])]
    assert not [x for x in shown if FORBIDDEN.search(x)]
    md = plans.plan_markdown(r, {"code": "X 101", "name": "Y"}, Scope(weeks=[6, 7, 8]))
    assert not FORBIDDEN.search(md.replace("How was this checked?", "")), FORBIDDEN.search(md)
    assert md.index("Hash tables: chaining") < md.index("Your lecture of 2026-11-04") < md.index("Heaps and heap sort")
    normal = plans.plan_markdown(plan_cases.normal_plan(minutes=60), {"code": "X 101", "name": "Y"}, Scope(weeks=[9]))
    assert "Try this: [How to read a z table]" in normal
    assert "> Not used: 1 lecture of week 7 (not transcribed)." in md
    assert picks.shorten("One two three. Four five six seven.", 4) == "One two three."
    assert picks.shorten("Solve $a + b = c$ for every a and b in the plane", 4) == "Solve…"     # no formula cut open


def test_an_announced_topic_keeps_every_other_topic_in_the_plan():
    cs, _, _, rows = plan_cases.case()
    plain, _ = plans.choose_items(Scope(), copy.deepcopy(cs), rows)
    cs[6]["likely"] = 1
    announced, _ = plans.choose_items(Scope(), cs, rows)
    topics = [{c for it in items for c in it["concepts"]} for items in (plain, announced)]
    assert topics[0] == topics[1] == {f"c{i}" for i in range(1, 11)}
    assert "c7" in announced[0]["concepts"] and "c7" not in plain[0]["concepts"]


def test_the_time_is_a_ceiling_and_what_does_not_fit_gets_a_note():
    """(Until 13 Dec a short time dropped no topic and the plan took longer than the time picked.)"""
    cs, videos, verdicts, rows = plan_cases.case()
    cs[6]["likely"] = 1
    for minutes in (15, 40, 60):
        scope = Scope(minutes=minutes)
        items, notes = plans.choose_items(scope, cs, rows)
        r = plans.finalize({}, cs, videos, [], "", items=items, verdicts=verdicts, notes=notes, scope=scope)
        assert 0 < r["total_minutes"] <= minutes and r["completeness"]["budget"] == minutes
        videoed = {c for it in items if it["role"] == "required" for c in it["concepts"]}
        assert videoed | set(notes) == {f"c{i}" for i in range(1, 11)}         # every topic: a video or a note
        first = next(i for i, it in enumerate(items) if "c7" in it["concepts"])
        assert all("c5" in it["concepts"] for it in items[:first])             # the announced one first, after what it needs
        assert {it["backup_of"] for it in items if it["role"] == "alternative"} <= {it["video"] for it in items}
    roomy, _ = plans.choose_items(Scope(minutes=600), cs, rows)
    assert roomy == plans.choose_items(Scope(minutes=180), cs, rows)[0]        # time left over adds nothing


def test_a_short_video_that_went_first_comes_back_when_a_long_one_goes_too():
    many = [f"b{i}" for i in range(10)]
    cs = [{"id": "a", "name": "A", "skills": ["a1"]}, {"id": "b", "name": "B", "skills": many},
          {"id": "c", "name": "C", "skills": ["c1"], "likely": 1}]
    rows = {"a": [_video("A", ["a1"], coverage="full")], "b": [_video("B", many, coverage="full")],
            "c": [_video("C", ["c1"], coverage="full")]}
    length = {"A": 10, "B": 50, "C": 20}
    got = picks.choose(cs, rows, ["c", "b", "a"], 45, cost=lambda it: length[it["video"]])
    assert sorted(it["video"] for it in got) == ["A", "C"]                       # A went first, then B: A fits again


# ------------------------------------------------------------------ each topic once, the lecturer's part or a video (14 Dec 2026)
def _lectured(lecture_min, likely=(), practice=False, n=6):
    """``n`` topics of two skills, each with a part of class of ``lecture_min`` minutes (a list: one each) and a
    4-minute video that teaches both; with ``practice`` a second video of worked examples each. Made up."""
    mins = lecture_min if isinstance(lecture_min, list) else [lecture_min] * n
    cs, videos, verdicts, rows = [], {}, {}, {}
    for i in range(1, n + 1):
        cid, skills = f"t{i}", [f"rule {i}", f"example {i}"]
        cs.append({"id": cid, "name": f"Topic {i}", "summary": "", "cues": [], "skills": skills, "in_scope": True,
                   "importance": "core", "likely": (likely.index(cid) + 1) if cid in likely else 0,
                   "lecture": {"day_key": "k", "date": "2026-11-04", "part": i, "start": 600, "end": 600 + 60 * mins[i - 1],
                               "t": 620, "quote": f"now topic {i}"}})
        for vid, examples in ((f"vid{i:08d}", False), (f"ex{i:09d}", True))[:1 + practice]:
            videos[vid] = {"title": f"{'Worked examples' if examples else 'Explained'}: topic {i}", "channel": "C", "duration_s": 300}
            vd = {"coverage": "full", "skills": skills, "start": 30, "end": 270, "quality": 4, "quotes": [], "errors": [],
                  "examples": examples, "proofs": {s: {"t": 60 + 60 * j, "text": f"so {s}"} for j, s in enumerate(skills)}}
            verdicts.setdefault(cid, {})[vid] = vd
            rows.setdefault(cid, []).append({"video": vid, "title": videos[vid]["title"], "channel": "C", "duration_s": 300,
                                             "views": 50_000 - 10_000 * examples, "likes": None, "preferred": False,
                                             "received": 0.5, "state": "verified", "minutes": 4, **vd})
    return cs, videos, verdicts, rows


def _made(case, minutes, practice=False):
    cs, videos, verdicts, rows = case
    # (these weigh the lecturer's parts against videos: since 18 Dec only a plan that asks for the parts has them)
    scope = Scope(minutes=minutes, extra_practice=practice, own_lectures=True)
    items, notes = plans.choose_items(scope, cs, rows)
    return items, notes, plans.finalize({}, cs, videos, [], "", items=items, verdicts=verdicts, notes=notes, scope=scope)


def _taught_by(items):
    """{concept: the items (not backups) that teach it}"""
    out = {}
    for it in items:
        if it["role"] != "alternative":
            for c in it["concepts"]:
                out.setdefault(c, []).append("lecture" if it.get("lecture") or it.get("kind") == "lecture" else it["video"])
    return out


def test_long_lecture_parts_do_not_crowd_out_the_videos():
    """The real Quiz 3 plan of 14 Dec: every part of class went in first, filled the time and left no video (and two
    topics out). A 4-minute video that teaches the whole topic is worth more than a 15-minute part of class."""
    items, notes, r = _made(_lectured(15), 60)
    by = _taught_by(items)
    assert sorted(by) == [f"t{i}" for i in range(1, 7)] and notes == {}                # every topic
    assert all(len(x) == 1 and x[0].startswith("vid") for x in by.values())             # once, by its short video
    assert r["total_minutes"] <= 60


def test_a_lecture_part_about_as_short_wins_and_the_topic_gets_no_video_too():
    items, notes, _ = _made(_lectured(5), 120)
    by = _taught_by(items)
    assert all(x == ["lecture"] for x in by.values()) and len(by) == 6 and notes == {}     # no video after it: twice
    assert not [it for it in items if it.get("video")]                                   # (nor a backup of nothing)


def test_the_announced_topic_keeps_the_lecturers_part_a_little_longer():
    items, _, _ = _made(_lectured(8, likely=["t2"]), 120)
    by = _taught_by(items)
    assert by["t2"] == ["lecture"] and by["t1"] == ["vid00000001"]                       # 8 min against 4: only when announced
    assert next(i for i, it in enumerate(items) if "t2" in it["concepts"]) == 0         # and first


def test_a_mix_of_parts_and_videos_each_topic_once_under_the_time():
    case = _lectured([5, 15, 5, 15, 15, 5])
    items, notes, r = _made(case, 60)
    by = _taught_by(items)
    assert {c: x[0][:3] for c, x in by.items()} == {"t1": "lec", "t2": "vid", "t3": "lec", "t4": "vid", "t5": "vid", "t6": "lec"}
    assert all(len(x) == 1 for x in by.values()) and notes == {}
    assert r["total_minutes"] == sum(it["minutes"] for it in r["items"] if it["role"] == "required") <= 60


def test_what_does_not_fit_goes_least_important_first_and_is_named():
    case = _lectured(15, likely=["t5"])
    case[0][3]["importance"] = "supporting"
    for minutes in (15, 20):
        items, notes, r = _made(case, minutes)
        by = _taught_by(items)
        assert r["total_minutes"] <= minutes and "t5" in by                              # never over; the announced one stays
        assert set(by) | set(notes) == {f"t{i}" for i in range(1, 7)} and not set(by) & set(notes)
        assert all(notes[c] == [f"rule {c[1]}", f"example {c[1]}"] for c in notes)      # what was left out, all of it
        assert "t4" in notes                                                             # the supporting one went first
        assert all(len(x) == 1 for x in by.values())


def test_the_time_left_adds_nothing_and_extra_practice_one_video_per_topic():
    case = _lectured(15, practice=True)
    plain, _, r = _made(case, 60)
    assert plain == _made(case, 600)[0] and r["total_minutes"] < 60                      # a ceiling, not a target
    assert not any(it.get("practice") for it in plain)
    items, _, more = _made(case, 600, practice=True)
    practice = [it for it in items if it.get("practice")]
    assert sorted(c for it in practice for c in it["concepts"]) == [f"t{i}" for i in range(1, 7)]
    assert all(it["video"].startswith("ex") for it in practice) and more["total_minutes"] > r["total_minutes"]
    tight = _made(case, 40, practice=True)[2]
    assert tight["total_minutes"] <= 40 and 0 < sum(it["practice"] for it in tight["items"] if it.get("video")) < 6


def _part(start_min, end_min, part=1):
    return {"day_key": "k", "date": "2026-11-20", "part": part, "start": 60 * start_min, "end": 60 * end_min}


def _minutes(length):
    """An item's minutes: a part of class by its length, a video by ``length``."""
    return lambda it: (round((it["lecture"]["end"] - it["lecture"]["start"]) / 60) if it.get("lecture")
                       else length[it["video"]])


def _timed(v, skills, minutes, coverage="partial"):
    return {**_video(v, skills, coverage=coverage), "minutes": minutes}


def test_a_part_of_class_two_topics_share_is_left_for_a_video_when_time_is_short():
    """The real Quiz 3 plan at 30 min (review of 14 Dec): two topics on one 17-minute part of class; alone, each kept
    it (the other made it cheap), so the announced topics after them went out. The first one's 10-minute video leaves
    room for them."""
    cs = [{"id": "a", "name": "A", "skills": ["a1", "a2", "a3", "a4"], "likely": 1, "lecture": _part(0, 17)},
          {"id": "b", "name": "B", "skills": ["b1"], "lecture": _part(5, 17)},
          {"id": "c", "name": "C", "skills": ["c1"], "likely": 2},
          {"id": "d", "name": "D", "skills": ["d1"], "likely": 3}]
    rows = {"a": [_timed("VA", ["a1", "a2"], 10)], "c": [_timed("VC", ["c1"], 10, "full")],
            "d": [_timed("VD", ["d1"], 9, "full")]}
    length = {"VA": 10, "VC": 10, "VD": 9}
    got = picks.choose(cs, rows, ["a", "b", "c", "d"], 30, cost=_minutes(length))
    assert _taught_by(got) == {"a": ["VA"], "c": ["VC"], "d": ["VD"]}                  # every announced topic
    assert sum(_minutes(length)(it) for it in got if it["role"] == "required") <= 30
    assert picks.untaught(cs, got, rows) == {"a": ["a3", "a4"], "b": ["b1"]}
    roomy = picks.choose(cs, rows, ["a", "b", "c", "d"], 40, cost=_minutes(length))
    assert _taught_by(roomy) == {"a": ["lecture"], "b": ["lecture"], "c": ["VC"], "d": ["VD"]}   # with the time: the part


def test_a_video_already_in_the_plan_does_not_take_the_announced_topics_part_of_class():
    """The real Quiz 3 plan at 120 min (review of 14 Dec): a video another topic had cost the announced topic nothing,
    so it beat the lecturer's 4-minute part though it teaches 2 of 5 skills, and the minutes went to a less important
    topic's long part of class."""
    cs = [{"id": "a", "name": "A", "skills": ["a1", "a2", "a3", "a4", "a5"], "likely": 1, "lecture": _part(0, 4, 1)},
          {"id": "e", "name": "E", "skills": ["e1", "e2", "e3", "e4"], "importance": "core", "lecture": _part(0, 18, 2)},
          {"id": "b", "name": "B", "skills": ["b1"], "importance": "supporting"}]
    rows = {"a": [_timed("U", ["a1", "a2"], 2)], "b": [_timed("U", ["b1"], 2, "full")],
            "e": [_timed("VE", ["e1", "e2"], 10)]}
    length = {"U": 2, "VE": 10}
    got = picks.choose(cs, rows, ["a", "e", "b"], 20, cost=_minutes(length))
    assert _taught_by(got) == {"a": ["lecture"], "e": ["VE"], "b": ["U"]}
    assert sum(_minutes(length)(it) for it in got if it["role"] == "required") <= 20


def test_a_part_of_class_comes_at_its_first_topic_not_at_a_later_topics_practice_video():
    """(Review of 14 Dec: at 240 min with extra practice a part of class for two topics went down to item 25, before
    its later topic's practice video.)"""
    items = [{"lecture": _part(0, 10), "concepts": ["x", "y"], "role": "required"},
             {"video": "Z", "concepts": ["z"], "role": "required"},
             {"video": "P", "concepts": ["y"], "role": "required", "practice": True}]
    order = ["w", "x", "z", "y"]
    assert [it.get("video", "lecture") for it in picks.in_order(items, order)] == ["lecture", "Z", "P"]
    both = [*items, {"video": "W", "concepts": ["w", "y"], "role": "required"}]
    assert [it.get("video", "lecture") for it in picks.in_order(both, order)] == ["lecture", "W", "Z", "P"]  # W is about y


def test_the_file_says_what_was_read_only_in_part():
    assert plans.missing_line({}) == "" and plans.missing_line({"materials_cut": 1}) == "1 file was read only in part."
    assert plans.missing_line({"days_missing": [{"week": 7}], "materials_missing": [{"id": "a"}], "materials_left_out": 2,
                               "days_left_out": 1, "materials_cut": 2}) == \
        "Not used: 1 lecture of week 7 (not transcribed), 1 file (not on this PC), 1 lecture (did not fit), " \
        "2 files (did not fit). 2 files were read only in part."


# ------------------------------------------------------------------ the prompts
def test_the_review_sheet_has_four_parts_sized_to_the_weeks():
    def prompt(n):
        return plans.prep_prompt(Scope(kind="prep"), {"weeks": [{"no": i + 1} for i in range(n)], "pack": "P",
                                                      "course": {"code": "X", "name": "Y"}})

    p = prompt(2)
    assert re.findall(r"^## (.+)$", p, re.M) == ["What to expect", "How to solve them", "Formulas", "Practice"]
    assert "about 900 words" in p and "about 1700 words" in prompt(7) and plans.prep_words(15) == 2_500
    assert "Nothing about the files" in p and "announced" in p


# ------------------------------------------------------------------ the numbers by hand
def test_plan_quality_reads_old_and_new_plans_and_writes_nothing(tmp_path, capsys):
    old, new = plan_cases.old_plan(), plan_cases.new_plan()
    q = plan_quality.quality(old)
    assert len(q["low_views"]) == 5 and q["minutes"] == 67 and q["likely"] == [] and q["adds_little"] == ["Probing, long", "Probing homework"]
    assert plan_quality.quality(new)["words"]["items"] < q["words"]["items"]
    path, db = tmp_path / "plan.json", tmp_path / "lib.db"
    path.write_text(json.dumps({"title": "x", "result": old}), encoding="utf-8")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE plans(id TEXT, result TEXT)")
    con.execute("INSERT INTO plans VALUES('p1', ?)", (json.dumps(new),))
    con.commit()
    con.close()
    before = db.read_bytes()
    assert plan_quality.main([str(path), "--db", str(db), "--plan", "p1"]) == 0
    out = capsys.readouterr().out
    after = new["items"][0]["minutes"]                  # (the hash table video c7 needs comes first)
    assert "under 1000 views: 5" in out and f"announced: Insert keys with linear probing: item 2, after {after} min" in out
    assert db.read_bytes() == before and "import studia" not in Path(plan_quality.__file__).read_text(encoding="utf-8")


# ------------------------------------------------------------------ YouTube first, and parts that can be followed
def test_the_lecturer_s_parts_only_when_the_student_asks_for_them():
    """The owner (18 Dec 2026): most of a plan came from the student's own Panopto recordings; YouTube is the default
    and the lectures only when asked for (Make's switch, or "from my lectures" in the chat). Old scopes read as off."""
    assert Scope.from_json({"weeks": [1]}).own_lectures is False
    assert Scope.from_json({"weeks": [1], "own_lectures": True}).own_lectures is True
    assert Scope.from_json({"weeks": [1], "own_lectures": "true"}).own_lectures is True
    asked = plan_cases.new_plan()                       # (own_lectures=True)
    assert any(it.get("kind") == "lecture" for it in asked["items"])
    cs, videos, verdicts, rows = plan_cases.case()
    cs[6]["lecture"] = {"day_key": "k", "date": "2026-11-04", "part": 1, "start": 1850, "end": 2600, "t": 1870, "quote": "q"}
    items, _ = plans.choose_items(Scope(weeks=[6, 7, 8]), cs, rows)
    assert not any(it.get("lecture") for it in items) and any("c7" in it["concepts"] for it in items if it.get("video"))
    assert cs[6]["lecture"]["start"] == 1850            # (the passage stays saved, for an Update that asks for it)
    # YouTube has nothing for it and the lectures are off: the plan keeps the short note for it (the owner, 18 Dec)
    cid = cs[6]["id"]
    items, notes = plans.choose_items(Scope(weeks=[6, 7, 8]), cs, {k: v for k, v in rows.items() if k != cid})
    assert not any(cid in it["concepts"] for it in items) and cid in notes
    assert cid not in plans.choose_items(Scope(weeks=[6, 7, 8], own_lectures=True), cs,
                                         {k: v for k, v in rows.items() if k != cid})[1]       # (its lecture part)


def test_a_plan_from_before_5_0_1_with_lecture_parts_keeps_them_on_update(tmp_path):
    """own_lectures defaults to False, and a plan made before 5.0.1 has none in its scope: its Update replaced its
    lecture parts with YouTube. Such a plan with lecture parts gets own_lectures True, once, its date untouched."""
    from studia.library import Library

    lib = Library(tmp_path / "lib.db")
    lib.create_plan("old1", "c", {"kind": "videos", "weeks": [6]})
    lib.update_plan("old1", status="done", result={"items": [{"kind": "lecture", "day_key": "k"}, {"video": "v1"}]})
    lib.create_plan("old2", "c", {"kind": "videos", "weeks": [7]})
    lib.update_plan("old2", status="done", result={"items": [{"video": "v2"}]})
    lib.create_plan("new1", "c", {**Scope(weeks=[8]).to_json()})            # (5.0.1: own_lectures False, said)
    lib.update_plan("new1", status="done", result={"items": [{"kind": "lecture"}]})
    lib.create_plan("sheet", "c", {"kind": "prep", "weeks": [6]})
    stamp = lib.plan("old1")["updated_at"]
    assert plans.keep_own_lectures(lib) == 1
    assert Scope.from_json(lib.plan("old1")["scope"]).own_lectures is True and lib.plan("old1")["updated_at"] == stamp
    assert "own_lectures" not in lib.plan("old2")["scope"] and lib.plan("new1")["scope"]["own_lectures"] is False
    assert "own_lectures" not in lib.plan("sheet")["scope"]
    lib.set_plan_scope("old2", {"kind": "videos", "weeks": [7]})
    assert plans.keep_own_lectures(lib) == 0                                # (once)


def test_a_part_starts_where_it_can_be_followed():
    """The owner (18 Dec 2026): parts started mid-video, hard to follow without what came before."""
    chapters = [{"start": 0, "end": 600, "title": "Intro"}, {"start": 600, "end": 1800, "title": "Linear probing"}]
    assert picks.opening(300, 600) == 0.0                                # a short video: from 0:00
    assert picks.opening(200, 3600) == 0.0                               # near the beginning: from 0:00
    assert picks.opening(900, 3600, chapters) == 600.0                   # its chapter's start
    assert picks.opening(1500, 3600, chapters) == 1500 - picks.VIDEO_LEAD_S      # the chapter began long before
    cues = [{"start": s, "end": s + 4, "text": "and so on" if s != 1452 else "that is the idea."} for s in range(1400, 1500, 4)]
    assert picks.opening(1500, 3600, cues=cues) == 1456.0                # after a sentence's end
    cues = [{"start": s, "end": s + 4, "text": "words"} for s in range(1400, 1500, 4)]
    assert picks.opening(1500, 3600, cues=cues) == 1452.0                # never inside a caption line
    assert picks.openings([[300, 400], [500, 560]], 600) == [[0.0, 560]]