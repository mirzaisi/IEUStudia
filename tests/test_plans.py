"""Video study plans: the pipeline with Claude and YouTube replaced by fakes (no network, no Claude)."""

import dataclasses as dc
import datetime as dt
import re
import sys
import threading
import time
import types

import pytest

import studia
from studia import plans, store
from studia import videos as real_videos
from studia.ai import parse_json
from studia.config import Settings
from studia.coursesite import Resource, Unit
from studia.domain import Course, Recording, Segment, Transcript
from studia.library import Library
from studia.plans import PlanRunner, Scope, clean_concepts, clean_verdicts, find_quote, finalize, match_quote


# ------------------------------------------------------------------ fake YouTube
@dc.dataclass
class Hit:
    id: str
    title: str
    channel: str
    duration_s: float
    url: str = ""
    view_count: int = 1000
    upload_date: str = ""
    description: str = ""
    query: str = ""
    channel_id: str = ""
    like_count: int = None

    def to_json(self):
        return dc.asdict(self)


@dc.dataclass
class Ch:
    start: float
    end: float
    title: str


@dc.dataclass
class Info:
    id: str
    title: str
    channel: str
    duration_s: float
    caption_kind: str = "auto"
    caption_lang: str = "en"
    upload_date: str = ""
    view_count: int = 1
    chapters: list = dc.field(default_factory=list)
    cues: list = dc.field(default_factory=lambda: [real_videos.Cue(0, 5, "Hello and welcome.")])
    like_count: int = None
    channel_id: str = ""
    language: str = ""
    problem: str = ""                   # what videos.caption_problem says of it ("" for one with captions)
    heard: dict = dc.field(default_factory=dict)

    @property
    def has_captions(self):
        return bool(self.caption_kind)


VIDEOS = {"v1": Info("v1", "Bayes' Theorem - The Simplest Case", "Dr. Trefor Bazett", 331, chapters=[Ch(0, 100, "Deriving")]),
          "v2": Info("v2", "Conditional probability explained", "Khan Academy", 600),
          "v3": Info("v3", "No captions here", "Someone", 400, caption_kind="", cues=[])}
HEARD: dict = {}                        # videos the fake listening heard: inspect() gives these


def fake_videos(calls):
    m = types.ModuleType("studia.videos")

    def search_many(queries, limit=8, *, workers=4, cancel=None, progress=None):
        calls["search"] += 1
        calls.setdefault("queries", []).extend(queries)
        out = {}
        for i, q in enumerate(queries, 1):
            if progress:
                progress(i, len(queries), q)
            out[q] = [Hit(v.id, v.title, v.channel, v.duration_s, query=q) for v in VIDEOS.values()]
        return out

    def inspect_many(ids, *, workers=4, langs=("en",), cancel=None, progress=None):
        calls["inspect"] += 1
        calls["langs"] = langs
        calls.setdefault("inspected", []).append(list(ids))
        return {i: VIDEOS.get(i) or Info(i, "Preferred video", "Preferred channel", 500, channel_id="UC" + "p" * 22,
                                         like_count=40) for i in ids}

    def rank(hits, terms, allow=None, block=None, **kw):      # as videos.rank does with the channel lists
        kept = [h for h in hits if not (block and block(h.channel_id, h.channel))]
        return sorted(kept, key=lambda h: not (allow and allow(h.channel_id, h.channel)))

    def channel_search_many(pairs, limit=4, *, workers=4, cancel=None):
        calls.setdefault("channel_searches", []).extend(pairs)
        return {p: [Hit(f"own{i:08d}", f"Preferred: {p[1]}", "Preferred channel", 500, query=p[1], channel_id=p[0])]
                for i, p in enumerate(pairs)}

    m.search_many = search_many
    m.inspect_many = inspect_many
    m.inspect = lambda vid, langs=("en",), cancel=None: HEARD.get(vid) or VIDEOS[vid]
    m.caption_problem = lambda info, langs=("en",): info.problem or ("" if info.has_captions else "none")
    m.VideoError, m.BLOCKING_KINDS = real_videos.VideoError, real_videos.BLOCKING_KINDS
    m.heard = lambda vid: {"cues": HEARD[vid].cues} if vid in HEARD else None
    m.channel_search_many = channel_search_many
    m.channels = lambda ids, **kw: calls.setdefault("channels", []).extend(ids) or {
        "UC" + "p" * 22: real_videos.Channel("UC" + "p" * 22, "Preferred channel", avatar="https://yt3.ggpht.com/p=s88")}
    for name in ("in_languages", "reception", "_terms", "_tokens"):      # pure functions: the real ones
        setattr(m, name, getattr(real_videos, name))
    m.rank = rank
    m.windows = lambda info, terms, window_s=180, top=3: [{"start": 30.0, "end": 150.0, "score": 3, "text": f"{info.title} explained"}]
    m.caption_text = lambda info, start=None, end=None: "text"
    m.fmt_ts = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
    m.stamped_text = lambda info, start=None, end=None, every_s=30, limit=2500: (
        f"[{m.fmt_ts(start or 0)}] {info.title} explained. So the posterior is the prior times the likelihood "
        f"[{m.fmt_ts((start or 0) + 30)}] divided by the evidence, and here is a tree diagram.")
    m.stamped_part = lambda info, start=None, end=None, every_s=30, limit=2500: {
        "start": start or 0, "end": end or 0, "text": m.stamped_text(info, start, end)}
    m.watch_url = lambda vid, start=None: f"https://www.youtube.com/watch?v={vid}" + (f"&t={int(start)}s" if start else "")
    return m


CONCEPTS = {"concepts": [
    {"id": "c1", "name": "Bayes' theorem", "summary": "Invert a conditional probability.", "weeks": [1], "los": [3],
     "needs": ["c2", "c1", "c8"],
     "kind": "procedure", "importance": "core", "in_scope": True, "focus": True, "cues": ["given P(B|A), find P(A|B)"],
     "skills": ["invert a conditional", "use a tree diagram"],
     "terms": ["Bayes", "posterior"], "queries": ["bayes theorem example", "bayes rule intuition"]},
    {"id": "c2", "name": "Conditional probability", "summary": "Use P(A|B).", "weeks": [1], "los": [3],
     "kind": "concept", "importance": "prerequisite", "in_scope": True, "focus": False, "cues": ["given that"],
     "skills": ["compute P(A|B) from a table"], "terms": ["given"], "queries": ["conditional probability"]},
    {"id": "c3", "name": "Independence", "summary": "Check whether events are independent.", "weeks": [1], "los": [4],
     "kind": "concept", "importance": "core", "in_scope": True, "focus": False, "cues": ["independent"],
     "skills": ["check P(A∩B) = P(A)P(B)"], "terms": ["independent"], "queries": ["independent events"]}],
    "practice": [{"concept": "c3", "question": "Are A and B independent?", "answer": "No.", "source": "Week01.pdf p.2"},
                 {"concept": "c1", "question": "A test is 95% accurate…", "answer": "≈0.16", "source": "Week01.pdf p.3"}],
    "gaps": ""}


def fake_ask(log, fail_verify=None, without=()):
    """``without``: the concepts no video of the first check teaches."""
    def ask(system, prompt, model="sonnet", cancel=None, **kw):
        log.append((model, prompt))
        usage = {"usage": {"input_tokens": 100, "output_tokens": 50}, "model": model}
        if prompt.startswith("TASK: List what the student must learn"):
            return CONCEPTS, usage
        if prompt.startswith("TASK: For each concept, judge"):
            if fail_verify and fail_verify.pop():
                raise RuntimeError("Claude hiccup")
            out = {"verdicts": [
                {"concept": "c1", "video": "v1", "coverage": "full", "start": 20, "end": 300,
                 "skills": [{"n": 1, "t": 40, "quote": "so the posterior is the prior times the likelihood"},
                            {"n": 2, "t": 60, "quote": "we draw the tree with all of its branches"}],   # never said
                 "level": "course", "examples": True, "quality": 5, "note": "not shown in the captions",
                 "quotes": [{"t": 40, "text": "so the posterior is the prior times the likelihood"},
                            {"t": 50, "text": "Bayes was a French mathematician who lived in Paris"}],     # not said
                 "errors": [{"t": 100, "text": "says P(A|B) = P(B|A); it is P(B|A)P(A)/P(B)"},
                            {"t": 120, "text": "the captions never show the tree"}]},                         # no mistake
                {"concept": "c1", "video": "v2", "coverage": "none"},
                {"concept": "c2", "video": "v2", "coverage": "partial", "start": 0, "end": 9999, "quality": 3,
                 "skills": [{"n": 1, "t": 30, "quote": "the posterior is the prior times the likelihood divided by the evidence"}]},
                {"concept": "c9", "video": "v1", "coverage": "full"}]}           # never asked: ignored
            return {"verdicts": [{**v, "coverage": "none"} if v["concept"] in without else v for v in out["verdicts"]]}, usage
        if prompt.startswith("TASK: YouTube searches for what the videos checked so far do not teach"):
            return {"searches": [{"concept": c, "queries": [f"{c} narrow", f"{c} other words", "already searched"]}
                                 for c in re.findall(r"^(c\d+) — ", prompt, re.M)]}, usage
        if prompt.startswith("TASK: Build the final video study plan"):
            return {"title": "Bayes for Quiz 2", "summary": "Conditional probability first, then Bayes' theorem.", "items": [
                {"n": 1, "line": "Read P(A|B) off a table."},
                {"n": 2, "line": "The captions show the tree diagram skill."},       # about the app's inside: not shown
                {"n": 9, "video": "zzz", "line": "A video of its own."}],           # the items are the app's: ignored
                "checklist": [{"concept": "c1", "explain": "Flip it.", "recognize": ["P(A|B) from P(B|A)"]}],
                "notes": [{"concept": "c1", "text": "Draw the tree: each branch is a probability."},
                          {"concept": "c2", "text": "Nobody asked for this one."}]}, usage
        raise AssertionError(prompt[:80])
    return ask


@pytest.fixture
def env(tmp_path, monkeypatch):
    lib = Library(tmp_path / "lib.db")
    lib.upsert_courses([Course(id="c", title="2026-1 MATH 240 P 1", code="MATH 240", name="Probability", term="T")])
    lib.merge_units("c", [Unit("u1", 0, "Hafta 1", dt.date(2026, 9, 21), dt.date(2026, 9, 27), "Ch. 2",
                               [Resource("r1", "Week01", "Week01.pdf", "pdf", "pdf", "u", "d")])], first_sync=True)
    lib.set_material_file("r1", str(tmp_path / "Week01.pdf"), 10, "u")
    (tmp_path / "Week01.pdf").write_bytes(b"%PDF")
    lib.set_material_text("r1", ["Bayes theorem: P(A|B) = P(B|A)P(A)/P(B)", "Example: medical test"])
    lib.set_course_info("c", syllabus={"outcomes": ["define probability", "count", "use Bayes' theorem"],
                                       "weeks": [{"no": 1, "subject": "Conditional probability and Bayes", "preparation": ""}]})
    rec = Recording(delivery_id="r", course_id="c", folder_id="f", folder_path="", name="n",
                    start=dt.datetime(2026, 9, 23, 9, 0), duration_s=3000, viewer_url="v")
    lib.merge_recordings("c", [rec], first_sync=True)
    t = Transcript(delivery_id="r", segments=[Segment(0, 5, "Today: Bayes theorem. This will be on the quiz.", "en", 0.9)],
                   duration_s=3000, speech_s=5, language_seconds={"en": 5}, model="m", device="cpu", engine_version="t",
                   created_at="2026-09-23T12:00:00")
    lib.save_transcript(t, store.save_transcript(t))
    lib.set_status("r", "done")
    calls = {"search": 0, "inspect": 0}
    fake = fake_videos(calls)
    monkeypatch.setitem(sys.modules, "studia.videos", fake)
    monkeypatch.setattr(studia, "videos", fake, raising=False)
    events = []
    svc = types.SimpleNamespace(lib=lib, settings=Settings(ai_model="sonnet"), emit=events.append,
                                output_root=tmp_path / "out")
    return types.SimpleNamespace(lib=lib, svc=svc, events=events, calls=calls, tmp=tmp_path)


def wait_done(lib, pid, timeout=10, events=None):
    """The plan once it has ended. ``events``: also wait for the run's last event, the one without a wait (PlanRunner
    saves the end first and emits it a moment later, after the run's wait is gone)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        p = lib.plan_brief(pid)
        last = [e for e in (events or []) if e.get("type") == "plan" and e.get("id") == pid][-1:]
        if p["status"] in ("done", "error", "paused") and (
                events is None or (last and last[0]["status"] == p["status"] and "wait" not in last[0])):
            return p
        time.sleep(0.02)
    raise AssertionError("plan did not finish")


def test_gather_collects_outcomes_weeks_files_and_lectures(env):
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1]))
    pack = facts["pack"]
    assert "LO3: use Bayes' theorem" in pack and "Week 1 (2026-09-21 to 2026-09-27)" in pack
    assert "[p.1] Bayes theorem" in pack and "Today: Bayes theorem" in pack
    assert [m["title"] for m in facts["materials_used"]] == ["Week01"] and len(facts["days_used"]) == 1


def test_plan_pipeline_end_to_end(env):
    asked = []
    runner = PlanRunner(env.svc, ask=fake_ask(asked))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3], "minutes": 60, "difficulties": "Bayes"})
    runner.start(pid)
    p = wait_done(env.lib, pid, events=env.events)
    assert p["status"] == "done", p
    full = env.lib.plan(pid)
    r = full["result"]
    # the items are chosen in code: what Bayes needs first, whatever the AI lists
    assert r["title"] == "Bayes for Quiz 2" and [it["video"] for it in r["items"]] == ["v2", "v1"]
    first, second = r["items"]
    assert second["title"] == "Bayes' Theorem - The Simplest Case" and second["channel"] == "Dr. Trefor Bazett"
    assert [(s["start"], s["end"]) for s in second["segments"]] == [(0, 300)] and second["minutes"] == 5
    assert second["segments"][0]["url"].endswith("watch?v=v1") and not second["whole"]
    # a skill counts with its own quote (the tree diagram's was never said), and one not seen is not called missing
    sentence = "So the posterior is the prior times the likelihood divided by the evidence, and here is a tree diagram."
    assert second["teaches"] == [{"concept": "c1", "state": "partial", "skills": ["invert a conditional"],
                                  "not_seen": ["use a tree diagram"],
                                  "proofs": [{"skill": "invert a conditional", "t": 30, "text": sentence,
                                              "url": "https://www.youtube.com/watch?v=v1&t=30s"}]}]
    assert [q["t"] for q in second["quotes"]] == [30] and second["quotes"][0]["url"].endswith("&t=30s")   # made-up quote dropped
    assert second["quotes"][0]["skill"] == "invert a conditional"
    assert [e["t"] for e in second["errors"]] == [100] and second["state"] == "verified"    # (not "the captions never show")
    assert first["whole"] and first["role"] == second["role"] == "required"
    assert first["why"] == "Read P(A|B) off a table." and second["why"] == "Invert a conditional."   # (its own line: not shown)
    cov = {c["concept"]: c for c in r["coverage"]}
    assert cov["c1"]["state"] == "partial" and [x["how"] for x in cov["c1"]["skills"]] == ["video", "note"]
    assert cov["c2"]["state"] == "verified" and not cov["c3"]["in_scope"] and cov["c3"]["state"] == "skipped"
    cp = r["completeness"]
    assert cp["complete"] and (cp["skills"], cp["video"], cp["note"], cp["missing"]) == (3, 2, 1, 0)
    assert cp["goal"] == "Quiz 2 (LO3)" and cp["missing_list"] == []
    assert [x["name"] for x in cp["extras"]] == ["Independence"]
    assert [x["concept"] for x in r["checklist"]] == ["c2", "c1"] and r["practice"][0]["concept"] == "c1"
    assert [x["name"] for x in r["supplements"]] == ["Bayes' theorem"]                       # only the note asked for
    assert r["practice"][0]["source"] == "Week01.pdf p.3"
    assert r["total_minutes"] == first["minutes"] + second["minutes"] and r["optional_minutes"] == 0
    assert [(d["items"], d["minutes"]) for d in r["schedule"]] == [([1, 2], r["total_minutes"])]
    assert "listened" not in r and not r["refused"] and r["days_missing"] == []
    # the extra topic was not searched; the verifier saw the skills and the timed captions
    assert "independent events" not in env.calls["queries"] and "bayes theorem example" in env.calls["queries"]
    verify = next(q for m, q in asked if q.startswith("TASK: For each concept, judge"))
    assert "skills: 1) invert a conditional; 2) use a tree diagram" in verify and "[0:30] Bayes' Theorem" in verify
    assemble = next(q for m, q in asked if q.startswith("TASK: Build the final video study plan"))
    assert '1. video "Conditional probability explained"' in assemble and "c1 Bayes' theorem: use a tree diagram" in assemble
    # one skill without a video gets a note, not another round of searches
    more = full["data"]["more"]
    assert more["queries"] == {} and more["rounds"] == []
    # the video without captions: no speech model here, so it was not listened to
    assert full["data"]["inspect"]["videos"]["v3"]["listen"] == {"skipped": "no_model"}
    text = next((env.tmp / "out").rglob("*.md")).read_text(encoding="utf-8")
    assert "## Watch (" in text and "Dr. Trefor Bazett" in text and "Mistake at [1:40]" in text
    assert "**Note: Bayes' theorem**" in text and "Also in these weeks, not on Quiz 2 (LO3): Independence." in text
    assert not any(w in text.lower() for w in ("caption", "excerpt", "supplement", "skill", "coverage", "complete for"))
    assert [m for m, _ in asked] == ["sonnet", "haiku", "sonnet"]
    assert full["usage"]["verify"]["model"] == "haiku" and full["usage"]["concepts"]["input_tokens"] == 100
    assert any(e["type"] == "plan" and e["status"] == "done" for e in env.events)


def test_the_pipeline_plans_up_to_the_day_before_the_quiz(env, monkeypatch):
    seen = {}
    real = plans.finalize
    monkeypatch.setattr(plans, "exam_day", lambda lib, settings, cid, scope, today=None: f"{cid} {scope.focus}")
    monkeypatch.setattr(plans, "finalize", lambda *a, **k: seen.update(k) or real(*a, **{**k, "exam_day": ""}))
    runner = PlanRunner(env.svc, ask=fake_ask([]))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2"})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done" and seen["exam_day"] == "c Quiz 2"
    assert env.lib.plan(pid)["result"]["materials_cut"] == 0


def test_extras_are_searched_only_when_asked_for(env):
    runner = PlanRunner(env.svc, ask=fake_ask([]))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3], "extras": True})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert "independent events" in env.calls["queries"]
    r = env.lib.plan(pid)["result"]
    assert [x["name"] for x in r["completeness"]["extras"]] == ["Independence"]
    assert "c3" not in {c for it in r["items"] for c in it["concepts"]}           # searched, but no video teaches it


def test_a_failed_plan_resumes_without_redoing_finished_stages(env):
    asked = []
    runner = PlanRunner(env.svc, ask=fake_ask(asked, fail_verify=[True]))
    pid = runner.create("c", {"weeks": [1]})
    runner.start(pid)
    p = wait_done(env.lib, pid)
    assert p["status"] == "error" and "hiccup" in p["error"]
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert env.calls["queries"].count("bayes theorem example") == 1 and env.calls["inspected"].count(["v1", "v2", "v3"]) == 1
    assert [m for m, _ in asked] == ["sonnet", "haiku", "haiku", "haiku", "sonnet"]       # (c3 has no video: more searches)


def test_finished_verify_requests_are_kept_when_a_plan_stops(env, monkeypatch):
    monkeypatch.setattr(plans, "VERIFY_BATCH", 1)                    # one request per concept
    monkeypatch.setattr(plans, "VERIFY_PARALLEL", 1)
    asked, failed = [], []

    def ask(system, prompt, model="sonnet", cancel=None, **kw):
        if prompt.startswith("TASK: For each concept, judge"):
            cid = re.search(r"^CONCEPT (c\d)", prompt, re.M).group(1)
            asked.append(cid)
            if cid == "c2" and not failed:
                failed.append(cid)
                raise RuntimeError("usage limit")
        return fake_ask([])(system, prompt, model)

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"weeks": [1]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "error"
    data = env.lib.plan(pid)["data"]
    assert "verify" not in data and "c1" in data["verify_parts"] and "c2" not in data["verify_parts"]
    del asked[:]
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert "c1" not in asked and "c2" in asked                       # c1's answer was not asked for again
    full = env.lib.plan(pid)
    assert "verify_parts" not in full["data"] and full["data"]["verify"]["c1"]["v1"]["coverage"] == "partial"
    assert full["result"]["items"][1]["state"] == "verified"
    runner.start(pid, from_stage="verify")                            # redoing the stage asks everything again
    assert wait_done(env.lib, pid)["status"] == "done" and asked.count("c1") == 1


def test_an_update_of_only_the_time_reuses_the_concepts_and_the_checked_videos(env):
    asked = []
    runner = PlanRunner(env.svc, ask=fake_ask(asked))
    pid = runner.create("c", {"weeks": [1], "minutes": 120})
    runner.start(pid)
    wait_done(env.lib, pid)
    del asked[:]
    before = (env.calls["search"], env.calls["inspect"])
    pid2 = runner.create("c", {"weeks": [1], "minutes": 60, "deadline": "2026-10-10", "extra_practice": True}, parent_id=pid)
    runner.start(pid2)
    assert wait_done(env.lib, pid2)["status"] == "done"
    assert len(asked) == 1 and asked[0][1].startswith("TASK: Build the final video study plan")
    assert (env.calls["search"], env.calls["inspect"]) == before
    old, new = env.lib.plan(pid)["data"], env.lib.plan(pid2)["data"]
    assert new["concepts"] == old["concepts"] and new["verify"] == old["verify"] and new["more"] == old["more"]
    assert new["listen"] == old["listen"]
    del asked[:]
    pid3 = runner.create("c", {"weeks": [1], "minutes": 60, "difficulties": "trees"}, parent_id=pid2)
    runner.start(pid3)                                                # another question: everything again
    assert wait_done(env.lib, pid3)["status"] == "done" and [m for m, _ in asked] == ["sonnet", "haiku", "haiku", "sonnet"]


def test_lectures_share_the_pack_and_keep_their_emphasised_moments(env, monkeypatch):
    monday = dt.date(2026, 9, 21)
    env.lib.merge_units("c", [Unit(f"u{w}", w - 1, f"Hafta {w}", monday + dt.timedelta(7 * w - 7),
                                   monday + dt.timedelta(7 * w - 1), "", []) for w in (1, 2, 3)], first_sync=False)
    for w in (1, 2, 3):
        rec = Recording(delivery_id=f"w{w}", course_id="c", folder_id="f", folder_path="", name="n",
                        start=dt.datetime.combine(monday + dt.timedelta(7 * w - 3), dt.time(9)), duration_s=3000,
                        viewer_url="v")
        env.lib.merge_recordings("c", [rec], first_sync=False)
        segs = [Segment(i * 10, i * 10 + 4, f"Week {w} point {i} about trees.", "en", 0.9) for i in range(120)]
        segs[100] = Segment(1000, 1004, f"Week {w}: this will be on the exam.", "en", 0.9)
        t = Transcript(delivery_id=rec.delivery_id, segments=segs, duration_s=3000, speech_s=500,
                       language_seconds={"en": 500}, model="m", device="cpu", engine_version="t", created_at="x")
        env.lib.save_transcript(t, store.save_transcript(t))
        env.lib.set_status(rec.delivery_id, "done")
    pack = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1, 2, 3]))["pack"]
    head = pack.index("\n=== LECTURE")                                # the outcomes, weeks and files before them
    monkeypatch.setattr(plans, "PACK_CHARS", head + 7_000)            # room for about a third of each lecture
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1, 2, 3]))
    assert [d["week"] for d in facts["days_used"]] == [1, 1, 2, 3] and facts["days_left_out"] == []
    pack = facts["pack"]
    for w in (2, 3):                                                  # every week, not only the first ones
        assert f"⭐ Week {w}: this will be on the exam." in pack
        assert f"Week {w} point 3 about" in pack or f"Week {w} point 4 about" in pack     # the start …
        assert f"Week {w} point 115 about" in pack or f"Week {w} point 116 about" in pack  # … and the end
        assert f"Week {w} point 60 about" in pack or f"Week {w} point 61 about" in pack   # … and the middle
    assert pack.count("(Excerpts: the moments the lecturer emphasised") == 3 and len(pack) <= plans.PACK_CHARS
    monkeypatch.setattr(plans, "PACK_CHARS", head + 4_000)            # not enough for all: the short one and two long
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=[1, 2, 3]))   # ones, the first and the last
    assert [d["week"] for d in facts["days_used"]] == [1, 1, 3] and [d["week"] for d in facts["days_left_out"]] == [2]


def test_every_week_of_a_long_scope_sends_its_files_text(env):
    """A final over eight weeks of long slide decks: the files share their part of the pack, so the newest weeks'
    files are read too, each with pages from all over it (they used to send only their first pages)."""
    monday = dt.date(2026, 9, 21)
    env.lib.merge_units("c", [Unit(f"u{w}", w - 1, f"Hafta {w}", monday + dt.timedelta(7 * w - 7),
                                   monday + dt.timedelta(7 * w - 1), "",
                                   [Resource(f"f{w}", f"Week{w:02d}", f"Week{w:02d}.pdf", "pdf", "pdf", f"u{w}", "d")])
                              for w in range(1, 9)], first_sync=False)
    for w in range(1, 9):
        (env.tmp / f"Week{w:02d}.pdf").write_bytes(b"%PDF")
        env.lib.set_material_file(f"f{w}", str(env.tmp / f"Week{w:02d}.pdf"), 10, "u")
        env.lib.set_material_text(f"f{w}", [f"Week {w} page {n}: " + "slide words " * 340 for n in range(1, 11)])
    facts = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=list(range(1, 9))))
    pack = facts["pack"]
    assert len(pack) <= plans.PACK_CHARS and "Today: Bayes theorem" in pack          # the lecture still fits
    sent = {w: [int(n) for n in re.findall(rf"\[p\.(\d+)\] Week {w} page", pack)] for w in range(1, 9)}
    for w in range(1, 9):                                                           # about the same share each, spread
        assert 3 <= len(sent[w]) <= 5 and min(sent[w]) <= 3 and max(sent[w]) >= 8, sent[w]
    assert [(c["week"], sorted([*c["pages"], *sent[c["week"]]])) for c in facts["materials_cut"]] == [
        (w, list(range(1, 11))) for w in range(1, 9)]                               # what did not fit is known
    assert "left out)" not in pack and pack.count("(Some pages are left out to fit") == 8
    assert [m["week"] for m in facts["materials_used"] if m["id"].startswith("f")] == list(range(1, 9))
    assert facts["materials_left_out"] == []
    env.lib.set_material_text("f8", ["One long title page " * 1200])              # longer than its share alone
    pack = plans.gather(env.lib, env.svc.settings, "c", Scope(weeks=list(range(1, 9))))["pack"]
    assert "[p.1] One long title page" in pack and "…(cut)" in pack and len(pack) <= plans.PACK_CHARS
    keep, rooms = plans._fit_days([20_000] * 60, [40] * 60, 50_000, cap=9_000)             # far too many: spread
    assert len(keep) < 60 and keep[0] == 0 and keep[-1] == 59 and min(rooms.values()) >= plans.DAY_MIN


def test_lecture_days_are_split_evenly():
    keep, rooms = plans._fit_days([500, 8_000, 8_000], [0, 0, 0], 10_000)
    assert keep == [0, 1, 2] and rooms == {0: 500, 1: 4_750, 2: 4_750}      # a short day leaves its share to the others
    keep, rooms = plans._fit_days([5_000] * 10, [30] * 10, 9_000)
    assert len(keep) == 5 and keep[0] == 0 and keep[-1] == 9 and min(rooms.values()) >= plans.DAY_MIN
    keep, rooms = plans._fit_days([5_000, 200, 5_000, 5_000], [30] * 4, 3_500)
    assert keep == [0, 1, 3] and rooms[1] == 200                         # a short day costs little: it stays
    assert plans._fit_days([], [], 9_000) == ([], {})
    day = "# MATH 240\n\n## Part 1 (09:00–09:50)\n" + "\n".join(f"[0{i}:00] Line {i}." for i in range(10))
    assert plans._excerpt(day, 10_000) == day
    cut = plans._excerpt(day + "\n[10:00] ⭐ The key idea.", 200)
    assert cut.startswith("# MATH 240\n(Excerpts:") and "## Part 1" in cut and "⭐ The key idea." in cut
    assert [n for n in range(10) if f"Line {n}." in cut] == [2, 7] and len(cut) <= 200      # spread over the lecture


def test_an_update_says_what_changed_and_keeps_the_videos_it_can(env):
    asked = []
    runner = PlanRunner(env.svc, ask=fake_ask(asked))
    pid = runner.create("c", {"weeks": [1]})
    runner.start(pid)
    wait_done(env.lib, pid)
    old = env.lib.plan(pid)["result"]
    assert old["changes"] == {"added": [], "replaced": [], "removed": []}
    old["items"][0].update(video="gone0000001", title="An older video")           # a video the new plan has no more
    env.lib.update_plan(pid, result=old)
    pid2 = runner.create("c", {"weeks": [1], "minutes": 30}, parent_id=pid)
    runner.start(pid2)
    assert wait_done(env.lib, pid2)["status"] == "done"
    r = env.lib.plan(pid2)["result"]
    assert [it["video"] for it in r["items"]] == ["v2", "v1"]
    assert r["changes"] == {"added": [1], "replaced": [], "removed": ["An older video"]}
    assert "No longer in the plan: An older video." in plans.plan_markdown(r, {"code": "M", "name": "n"}, Scope(weeks=[1]))


def test_cancel_before_it_runs(env):
    gate = threading.Event()

    def slow(system, prompt, model="sonnet", cancel=None, **kw):
        gate.wait(5)
        return fake_ask([])(system, prompt, model)

    runner = PlanRunner(env.svc, ask=slow)
    a, b = runner.create("c", {"weeks": [1]}), runner.create("c", {"weeks": [1]})
    runner.start(a)
    runner.start(b)
    runner.cancel(b)                                  # still queued: stops at once
    assert env.lib.plan_brief(b)["status"] == "paused"
    runner.cancel(a)
    gate.set()
    assert wait_done(env.lib, a)["status"] == "paused"


def test_finalize_checks_the_items_against_the_real_data(monkeypatch):
    fake = fake_videos({"search": 0, "inspect": 0})
    monkeypatch.setitem(sys.modules, "studia.videos", fake)
    monkeypatch.setattr(studia, "videos", fake, raising=False)
    concepts = [{"id": "c1", "name": "A", "summary": "s", "importance": "core", "focus": False, "weeks": [], "los": [], "cues": ["x"]},
                {"id": "c2", "name": "B", "summary": "t", "importance": "core", "focus": False, "weeks": [], "los": [], "cues": []}]
    vids = {"v1": {"title": "T1", "channel": "C1", "duration_s": 300, "has_captions": True, "caption_kind": "manual",
                   "caption_lang": "en", "chapters": []}}
    raw = {"items": [{"n": 7, "video": "v1", "start": 100, "end": 9999, "role": "weird", "concepts": ["c1", "nope"]},
                     {"n": 8, "video": "v1", "start": 0, "end": 300, "role": "alternative", "alternative_to": 7, "concepts": ["c1"]},
                     {"n": 9, "video": "v1", "segments": [[50, 40], "x"], "concepts": ["c2"]}]}
    r = finalize(raw, concepts, vids, [], "", verdicts={"c2": {"v1": {"coverage": "none"}}})
    a, b = r["items"]                                  # the third: looked into, and it does not teach c2
    # a 5-minute video is watched from 0:00 (18 Dec: a part from 1:20 came without what it needs first)
    assert (a["start"], a["end"], a["role"], a["concepts"]) == (0, 300, "required", ["c1"])
    assert b["alternative_to"] == 1 and b["whole"] and r["optional_minutes"] == 0   # (a backup: not planned)
    assert a["state"] == "unverified" and a["teaches"][0]["state"] == "unchecked"        # nobody looked into it for c1
    assert {c["concept"]: (c["state"], c["items"]) for c in r["coverage"]} == {"c1": ("unverified", [1, 2]), "c2": ("missing", [])}
    assert [x["concept"] for x in r["checklist"]] == ["c1", "c2"]
    cp = r["completeness"]
    assert not cp["complete"] and cp["missing"] == 2 and cp["missing_list"] == ["A", "B"]


def test_quotes_must_be_in_the_captions():
    parts = [{"start": 60, "end": 240, "text": "[1:00] Now, the pivot columns. [1:30] If a column has NO pivot, its "
                                              "variable is free \u2014 we can choose it. [2:00] Then back-substitute."}]
    assert find_quote("if a column has no pivot its variable is free", parts) == 90
    assert find_quote("\u201cIf a column has no pivot, its variable is free\u2026\u201d", parts) == 90      # case, punctuation
    assert find_quote("the pivot columns", parts) == 60
    assert find_quote("a free variable can be chosen, says the lecturer", parts) is None         # paraphrase
    assert find_quote("determinants are multiplicative", parts) is None and find_quote("", parts) is None
    assert find_quote("then back substitute", [{"start": 5, "text": "Then back-substitute."}]) == 5   # no marks: the start
    # what is shown are the captions' own words (with their sentence), never the AI's version of them
    assert match_quote("if a column has no pivot, the variable is free", parts) == (
        90, "If a column has NO pivot, its variable is free — we can choose it.")
    # a quote stitched from two places keeps the sentence that is really there
    assert match_quote("Everyone loves linear algebra and its many uses today. If a column has no pivot, its variable is free.",
                       parts) == (90, "If a column has NO pivot, its variable is free — we can choose it.")
    assert match_quote("Now, the pivot columns are what matter. Its variable is free, so we choose any number.", parts) is None


def test_verdicts_are_checked():
    concepts = [{"id": "c1", "skills": ["a", "b", "c"]}, {"id": "c2", "skills": ["x"]}, {"id": "c3", "skills": ["y"]}]
    vids = {"v": {"duration_s": 600}}
    text = ("[0:00] hello [1:00] the row echelon form is unique [2:00] so to find it we swap the rows until the "
            "pivot is on top and then we clear the column below it")
    excerpts = {cid: {"v": [{"start": 0, "end": 180, "text": text}]} for cid in ("c1", "c2", "c3")}
    raw = {"verdicts": [
        {"concept": "c1", "video": "v", "coverage": "full", "start": 30, "end": 9000,
         "skills": [{"n": 1, "t": 120, "quote": "we swap the rows until the pivot is on top"},
                    {"n": 3, "t": 130, "quote": "clear it"},                                 # too short to prove it
                    {"n": 2, "t": 140, "quote": "we multiply the matrices together row by column"},   # never said
                    {"n": 9, "quote": "the row echelon form is unique"}, "x"],
         "quotes": [{"t": 3, "text": "the row echelon form is unique"}, {"t": 4, "text": "something never said at all"}],
         "errors": [{"t": 7000, "text": "wrong sign"}, {"t": 5}]},
        {"concept": "c2", "video": "v", "coverage": "full", "skills": [1]},       # numbers only: claimed, not shown
        {"concept": "c3", "video": "v", "coverage": "partial", "skills": [{"n": 1, "quote": "the pivot is on top and "
                                                                                             "then we clear the column"}]},
        {"concept": "c2", "video": "w", "coverage": "full"}]}
    out = clean_verdicts(raw, {"c1": {"v"}, "c2": {"v"}, "c3": {"v"}}, vids, concepts, excerpts)
    v1 = out["c1"]["v"]
    assert v1["coverage"] == "partial" and v1["skills"] == ["a"] and (v1["start"], v1["end"]) == (30, 600)
    assert v1["proofs"] == {"a": {"t": 120, "text": "so to find it we swap the rows until the pivot is on top"}}
    assert v1["claimed"] == ["a", "c", "b"] and v1["said"] == "full" and not v1["unproven"]
    assert v1["quotes"] == [{"t": 60, "text": "the row echelon form is unique"}] and v1["evidence"]
    assert v1["errors"] == [{"t": 600, "text": "wrong sign"}]
    # the AI said it teaches c2's skill, but no quote of it: nothing shows it, so it doesn't count at all
    assert out["c2"]["v"]["coverage"] == "none" and out["c2"]["v"]["unproven"] and out["c2"]["v"]["claimed"] == ["x"]
    assert "w" not in out["c2"]
    # every skill with its quote: "full", whatever the AI called it
    assert out["c3"]["v"]["coverage"] == "full" and out["c3"]["v"]["skills"] == ["y"]


def test_concepts_are_cleaned_and_scope_is_clamped():
    cs, practice, gaps = clean_concepts({"concepts": [{"name": "A"}, {"id": "c1", "name": "B", "importance": "huge"}, {"x": 1}],
                                         "practice": [{"concept": "zz", "question": "q"}, {"question": "free"}]})
    assert [c["id"] for c in cs] == ["c1", "c2"] and cs[1]["importance"] == "core" and cs[0]["queries"] == ["A"]
    assert all(c["in_scope"] and c["skills"] == [] for c in cs)
    assert [p["question"] for p in practice] == ["free"] and gaps == ""
    with pytest.raises(RuntimeError):
        clean_concepts({"concepts": []})
    s = Scope.from_json({"weeks": ["3", 1, "x", 3], "minutes": 5, "los": [2], "unknown": 1})
    assert (s.weeks, s.minutes, s.los, s.extras) == ([1, 3], 15, [2], False)


def test_the_focus_decides_what_is_required():
    raw = {"concepts": [
        {"id": "a", "name": "Row reduction", "los": [1], "in_scope": True, "skills": ["x", "x", "y"]},
        {"id": "b", "name": "Network flow", "los": [4], "in_scope": True},            # another outcome: an extra
        {"id": "c", "name": "Matrix product", "los": [4], "importance": "prerequisite"},  # the focus builds on it
        {"id": "d", "name": "Leontief models", "los": [], "in_scope": False}]}          # the AI's call
    cs, _, _ = clean_concepts(raw, Scope(focus="Quiz 1", los=[1, 2]))
    assert {c["id"]: c["in_scope"] for c in cs} == {"a": True, "b": False, "c": True, "d": False}
    assert cs[0]["skills"] == ["x", "y"]
    cs, _, _ = clean_concepts(raw, Scope(weeks=[1, 2]))                  # no focus: the whole weeks
    assert all(c["in_scope"] for c in cs)
    cs, _, _ = clean_concepts({"concepts": [{"name": "A", "los": [5]}]}, Scope(focus="Quiz 1", los=[1]))
    assert cs[0]["in_scope"]                                             # never an empty plan


def test_parse_json_finds_the_object():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here it is: {"a": [1, 2]} hope it helps') == {"a": [1, 2]}
    assert parse_json("no json") is None


def test_exam_review_sheet(env):
    seen = []

    def write(system, content, model="sonnet", effort="low", cancel=None, on_text=None):
        seen.append((model, content[0]["text"]))
        on_text("## What it covers\n" + "x" * 50)
        return {"text": "## What it covers\nQuiz 2: LO3.\n\n## Practice\n1. Q?\n\n> **Solution.** 42\n" + "More. " * 60,
                "usage": {"input_tokens": 10, "output_tokens": 20}, "model": model}

    runner = PlanRunner(env.svc, ask=fake_ask([]), ask_text=write)
    pid = runner.create("c", {"kind": "prep", "weeks": [1], "focus": "Quiz 2"})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    r = env.lib.plan(pid)["result"]
    assert r["kind"] == "prep" and r["title"] == "Quiz 2 study guide" and "## Practice" in r["markdown"]
    assert seen[0][1].startswith("TASK: Write an exam review sheet") and "[p.1] Bayes theorem" in seen[0][1]
    assert env.calls == {"search": 0, "inspect": 0}
    md = next((env.tmp / "out").rglob("*study guide.md"))
    text = md.read_text(encoding="utf-8")
    assert md.parent.name == "Study guides" and text.startswith("# Quiz 2 study guide") and "**Solution.** 42" in text
    assert r["materials_cut"] == 0 and "Not used" not in text and "in part" not in text


def test_a_review_sheets_file_says_what_it_could_not_read(env, monkeypatch):
    env.lib.set_material_text("r1", [f"Page {n}. " + f"filler{n} " * 110 for n in range(1, 27)])
    env.lib.merge_units("c", [Unit("u1", 0, "Hafta 1", dt.date(2026, 9, 21), dt.date(2026, 9, 27), "Ch. 2",
                                   [Resource("r1", "Week01", "Week01.pdf", "pdf", "pdf", "u", "d"),
                                    Resource("r2", "Week01b", "Week01b.pdf", "pdf", "pdf", "u2", "d")])], first_sync=False)
    monkeypatch.setattr(plans, "PACK_CHARS", 12_000)
    runner = PlanRunner(env.svc, ask=fake_ask([]), ask_text=lambda *a, **k: {"text": "## What to expect\n" + "More. " * 60})
    pid = runner.create("c", {"kind": "prep", "weeks": [1]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert env.lib.plan(pid)["result"]["materials_cut"] == 1
    text = next((env.tmp / "out").rglob("*study guide.md")).read_text(encoding="utf-8")
    line = "> Not used: 1 file (not on this PC). 1 file was read only in part."
    assert line in text and text.index("made with IEUStudia") < text.index(line) < text.index("## What to expect")
    assert line not in env.lib.plan(pid)["result"]["markdown"]                  # (the page has its own lines)
    from studia import studypack

    printed = []
    monkeypatch.setattr(studypack, "_print_to", lambda page, pdf: printed.append(page.read_text(encoding="utf-8")) or True)
    assert plans.prep_pdf(env.svc, env.lib.plan(pid)) and "1 file was read only in part." in printed[0]


def test_what_a_plan_covers_is_counted_by_how_it_covers_it():
    from studia.plans import completeness

    def cov(*how, lecture=False):
        return [{"name": "Bayes", "in_scope": True, "state": "verified", "items": [], "lecture": lecture,
                 "skills": [{"text": f"skill {i}", "how": h} for i, h in enumerate(how)]}]

    cp = completeness(cov("video", "optional", "note"), Scope(focus="Quiz 2"), "Quiz 2", 30)
    assert cp["complete"] and (cp["video"], cp["optional"], cp["note"], cp["missing"]) == (1, 1, 1, 0)
    cp = completeness(cov("video", "missing"), Scope(focus="Quiz 2"), "Quiz 2", 30)
    assert not cp["complete"] and cp["missing_list"] == ["skill 1 (Bayes)"]
    # the lecturer's own explanation is in the plan: nothing to send the student to the slides for
    assert completeness(cov("video", "missing", lecture=True), Scope(focus="Quiz 2"), "Quiz 2", 30)["missing_list"] == []


def test_a_plan_sends_its_reasoning_levels(env):
    from studia import appconfig

    appconfig.update({"ai_provider": "claude"})
    sent = []

    def ask(system, prompt, model="sonnet", cancel=None, effort="", **kw):
        sent.append((prompt.split(":", 1)[1].split()[0], effort))
        return fake_ask([])(system, prompt, model)

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"weeks": [1], "effort": "high", "verify_effort": "medium"})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert {e for w, e in sent if w in ("For", "YouTube")} == {"medium"}       # checking the videos, more searches
    assert {e for w, e in sent if w not in ("For", "YouTube")} == {"high"} and len(sent) >= 3    # concepts, the plan
    est = plans.estimate(env.lib, env.svc.settings, "c", {"weeks": [1], "effort": "xhigh"})
    assert (est["effort"], est["verify_effort"]) == ("xhigh", "low") and est["verify_requests"] >= 1
    assert est["minutes"] == "about 10–20 minutes"           # (with the listening and the more searches, measured)


def test_the_videos_language_and_the_channel_lists_in_the_pipeline(env, monkeypatch):
    from studia import ytprefs

    ytprefs.set_lang("both")                                    # Settings: English and Turkish videos
    ytprefs.set_channel({"id": "UC" + "k" * 22, "name": "Khan Academy"}, "block")
    ytprefs.set_channel({"id": "UC" + "p" * 22, "name": "Preferred channel"}, "allow")
    monkeypatch.setitem(VIDEOS, "v1", dc.replace(VIDEOS["v1"], language="hi", caption_lang="hi"))   # spoken Hindi
    asked, base = [], fake_ask([])

    def ask(system, prompt, model="sonnet", cancel=None, **kw):
        asked.append(prompt)
        raw, usage = base(system, prompt, model, cancel, **kw)
        if prompt.startswith("TASK: For each concept, judge"):
            raw = {"verdicts": [*raw["verdicts"], {"concept": "c1", "video": "own00000000", "coverage": "partial",
                                                   "skills": [{"n": 1, "quote": "the posterior is the prior times the likelihood"}],
                                                   "start": 0, "end": 400, "quality": 4}]}
        return raw, usage

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    full = env.lib.plan(pid)
    assert full["scope"]["video_lang"] == "both" and env.calls["langs"] == ("en", "tr")
    assert "3 YouTube searches" in asked[0] and "the same in Turkish" in asked[0]
    # the preferred channel is searched itself, with each topic's first query
    assert env.calls["channel_searches"][:2] == [("UC" + "p" * 22, "bayes theorem example"),
                                                ("UC" + "p" * 22, "conditional probability")]
    assert ("UC" + "p" * 22, "c2 narrow") in env.calls["channel_searches"][2:]      # (more searches: c2 has no video)
    cands = full["data"]["search"]
    assert cands["c1"][0]["id"] == "own00000000"                                   # preferred: first
    assert all(h["channel"] != "Khan Academy" for hs in cands.values() for h in hs)  # blocked (by name: no id known)
    vids, excerpts = full["data"]["inspect"]["videos"], full["data"]["inspect"]["excerpts"]
    assert vids["v1"]["wrong_lang"] and all("v1" not in per for per in excerpts.values())
    assemble = next(q for q in asked if q.startswith("TASK: Build the final video study plan"))
    assert "Khan Academy" not in assemble and "Simplest Case" not in assemble
    items = full["result"]["items"]
    assert [it["video"] for it in items] == ["own00000000"]                        # v2 (blocked), v1 (Hindi) left out
    assert items[0]["channel_avatar"] == "https://yt3.ggpht.com/p=s88" and items[0]["like_count"] == 40
    assert items[0]["weeks"] == [1] and env.calls["channels"] == ["UC" + "p" * 22]


def test_a_video_in_another_language_is_replaced_by_the_next_candidate(env, monkeypatch):
    monkeypatch.setattr(plans, "INSPECT", 1)
    monkeypatch.setitem(VIDEOS, "v1", dc.replace(VIDEOS["v1"], language="hi", caption_lang="hi"))
    runner = PlanRunner(env.svc, ask=fake_ask([]))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    data = env.lib.plan(pid)["data"]
    assert env.calls["inspected"][:2] == [["v1"], ["v2"]] and data["inspect"]["videos"]["v1"]["wrong_lang"]
    assert {c: list(per) for c, per in data["inspect"]["excerpts"].items()} == {"c1": ["v2"], "c2": ["v2"]}


def test_a_video_without_captions_is_listened_to_and_checked_like_one_with_captions(env, monkeypatch):
    from studia import listen

    plans_heard = []

    def hear(jobs, settings, todo, used, wanted, cancel, progress=None, **kw):     # (**kw: who, and what comes next)
        plans_heard.append(kw.get("who"))                          # (its log names the plan)
        out = {}
        for i, (vid, _, problem) in enumerate(todo, 1):
            progress(i, len(todo), "transcribe", 0.5)
            HEARD[vid] = dc.replace(VIDEOS[vid], caption_kind="speech", caption_lang="en",
                                    heard={"model": "large-v3", "device": "cuda", "why": problem})
            out[vid] = {"heard": True, "model": "large-v3", "device": "cuda"}
        return out

    monkeypatch.setattr(listen, "listen", hear)
    monkeypatch.setitem(HEARD, "_", None)                      # (HEARD is put back after the test)
    asked, base = [], fake_ask([])

    def ask(system, prompt, model="sonnet", cancel=None, **kw):
        asked.append(prompt)
        raw, usage = base(system, prompt, model, cancel, **kw)
        if prompt.startswith("TASK: For each concept, judge"):     # what it says teaches the tree diagram
            raw = {"verdicts": [*raw["verdicts"], {"concept": "c1", "video": "v3", "coverage": "full", "start": 0,
                                                   "end": 400, "quality": 4, "skills": [
                {"n": 1, "quote": "the posterior is the prior times the likelihood"}, {"n": 2, "quote": "and here is a tree diagram"}]}]}
        return raw, usage

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    assert plans_heard and set(plans_heard) == {pid}
    full = env.lib.plan(pid)
    data = full["data"]
    assert data["inspect"]["listen"] == [{"video": "v3", "problem": "none", "concepts": ["c1", "c2"]}]
    assert data["listen"] == {"heard": ["v3"], "skipped": {}}
    row = data["inspect"]["videos"]["v3"]
    assert row["caption_kind"] == "speech" and row["has_captions"] and row["listen"] == {"heard": True}
    assert set(data["inspect"]["excerpts"]["c1"]) == {"v1", "v2", "v3"}
    verify = next(q for q in asked if q.startswith("TASK: For each concept, judge"))
    assert 'VIDEO v3 — "No captions here" by Someone · 6:40 · captions: transcribed from its sound by IEUStudia en' in verify
    # every concept has a video: nothing more to search for
    assert data["more"]["rounds"] == [] and not any(q.startswith("TASK: YouTube searches") for q in asked)
    item = next(it for it in full["result"]["items"] if it["video"] == "v3")
    assert item["state"] == "verified" and item["role"] == "required"
    # v1 teaches half of it but has a mistake: not offered as the second explanation either
    assert [(it["video"], it["role"], it["alternative_to"]) for it in full["result"]["items"]] == [
        ("v2", "required", None), ("v3", "required", None)]
    cov = {c["concept"]: c for c in full["result"]["coverage"]}
    assert cov["c1"]["state"] == "verified" and [r["how"] for r in cov["c1"]["skills"]] == ["video", "video"]
    assert full["result"]["completeness"]["complete"] and full["result"]["supplements"] == []
    msgs = [e["message"] for e in env.events if e["type"] == "plan"]
    assert "Listening to 1 video: 1 of 1 · transcribing it" in msgs


def test_the_video_being_looked_into_is_named_with_a_big_first_letter(env, monkeypatch):
    fake = sys.modules["studia.videos"]
    first = fake.inspect_many

    def inspect_many(ids, **kw):                         # YouTube's title as its uploader wrote it
        kw["progress"](1, 2, "vx8 atmos 3 hours")
        kw["progress"](2, 2, "iPhone tricks for engineers")
        return first(ids, **kw)

    monkeypatch.setattr(fake, "inspect_many", inspect_many)
    runner = PlanRunner(env.svc, ask=fake_ask([]))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    msgs = [e["message"] for e in env.events if e["type"] == "plan"]
    assert "Looking into: Vx8 atmos 3 hours (1/2)" in msgs and "Looking into: iPhone tricks for engineers (2/2)" in msgs
    # Turkish rules only for a title with Turkish letters (a Turkish app shows English titles too)
    assert [plans.shown_cap(s) for s in ("ışık hızı", "ilk ödev", "integral", "https://youtu.be/x", "", "  “bayes”")] == [
        "Işık hızı", "İlk ödev", "Integral", "https://youtu.be/x", "", "  “Bayes”"]


def test_more_searches_find_a_video_for_a_concept_without_one(env, monkeypatch):
    fake = sys.modules["studia.videos"]
    first = fake.search_many

    def search_many(queries, limit=8, **kw):
        out = first(queries, limit, **kw)
        if "c1 narrow" in out:                                     # the narrow search finds a video about the tree
            out["c1 narrow"] = [*out["c1 narrow"], Hit("v4tree00001", "Tree diagrams for Bayes", "Trees", 480)]
        return out

    monkeypatch.setattr(fake, "search_many", search_many)
    asked, base = [], fake_ask([], without=["c1"])

    def ask(system, prompt, model="sonnet", cancel=None, **kw):
        asked.append(prompt)
        if prompt.startswith("TASK: For each concept, judge") and "VIDEO v4tree00001" in prompt:
            assert "VIDEO v1" not in prompt and "CONCEPT c2" not in prompt       # only what is new, for what is missing
            return {"verdicts": [{"concept": "c1", "video": "v4tree00001", "coverage": "full", "start": 0, "end": 480,
                                  "skills": [{"n": 1, "quote": "so the posterior is the prior times the likelihood"},
                                             {"n": 2, "quote": "and here is a tree diagram"}]}]}, {"usage": {}, "model": model}
        return base(system, prompt, model, cancel, **kw)

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    full = env.lib.plan(pid)
    more = full["data"]["more"]
    queries = next(q for q in asked if q.startswith("TASK: YouTube searches"))
    assert "c1 — Bayes' theorem" in queries and "not taught by any video checked so far: invert a conditional; use a tree diagram" in queries
    assert '"bayes theorem example"' in queries and "c2 —" not in queries        # what was searched; only the gaps
    assert [h["id"] for h in more["hits"]["c1"]] == ["v4tree00001"] and more["rounds"][0]["inspected"] == 1
    assert more["verdicts"]["c1"]["v4tree00001"]["skills"] == ["invert a conditional", "use a tree diagram"]
    assert full["data"]["verify"]["c1"].keys() == {"v1", "v2"}                    # the first check is kept apart
    assert len(more["rounds"]) == 1                                               # nothing is missing any more
    r = full["result"]
    cov = {c["concept"]: c for c in r["coverage"]}
    assert cov["c1"]["state"] == "verified" and r["completeness"]["complete"] and r["supplements"] == []
    item = next(it for it in r["items"] if it["video"] == "v4tree00001")
    assert item["state"] == "verified" and [p["skill"] for p in item["teaches"][0]["proofs"]] == [
        "invert a conditional", "use a tree diagram"]
    assert full["usage"]["more"]["input_tokens"] == 100           # the searches' request (the check's had no usage)
    msgs = [e["message"] for e in env.events if e["type"] == "plan"]
    assert "Searching again for 1 topic without a video…" in msgs
    assert any(m.startswith("Comparing more videos with your course (1/1, ") for m in msgs)


def test_a_concept_the_plans_limit_of_extra_checks_left_out_gets_a_note(env, monkeypatch):
    monkeypatch.setattr(plans, "MORE_REQUESTS", 0)
    fake = sys.modules["studia.videos"]
    first = fake.search_many
    monkeypatch.setattr(fake, "search_many", lambda queries, limit=8, **kw: {
        q: [*hits, *([Hit("v4tree00001", "Tree diagrams for Bayes", "Trees", 480)] if q == "c1 narrow" else [])]
        for q, hits in first(queries, limit, **kw).items()})
    asked = []
    runner = PlanRunner(env.svc, ask=fake_ask(asked, without=["c1"]))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    full = env.lib.plan(pid)
    assert full["data"]["more"]["rounds"][0]["requests"] == 0
    assert "c1 Bayes' theorem: invert a conditional; use a tree diagram" in asked[-1][1]        # both in one note
    cov = {c["concept"]: c for c in full["result"]["coverage"]}
    assert [x["how"] for x in cov["c1"]["skills"]] == ["note", "note"]


def test_single_skills_no_chosen_video_teaches_become_one_note_without_more_searches(env, monkeypatch, request):
    """Six skills, five videos of two or three each: the fewest that teach them, no video for one skill alone and no
    extra search for it; a note covers what is left (the search for single skills cost half of a plan's time)."""
    import copy

    concepts = copy.deepcopy(CONCEPTS)
    skills = ["standardize", "read the table", "symmetry", "inverse lookup", "continuity correction",
              "normal approximation of the binomial"]
    concepts["concepts"] = [dict(concepts["concepts"][0], skills=skills)]           # one concept, six skills
    saved = dict(VIDEOS)
    request.addfinalizer(lambda: (VIDEOS.clear(), VIDEOS.update(saved)))
    VIDEOS.clear()
    VIDEOS.update({f"v{i}": Info(f"v{i}", f"Normal video {i}", f"Channel {i}", 600) for i in range(1, 6)})
    monkeypatch.setattr(plans, "INSPECT", 5)                     # five videos in the first check
    said = "So the posterior is the prior times the likelihood"
    first_check = {"v1": [1, 2, 3], "v2": [1, 2], "v3": [2, 3], "v4": [1, 3], "v5": [1, 4]}
    asked, base = [], fake_ask([])

    def ask(system, prompt, model="sonnet", cancel=None, **kw):
        asked.append(prompt)
        usage = {"usage": {"input_tokens": 1, "output_tokens": 1}, "model": model}
        if prompt.startswith("TASK: List what the student must learn"):
            return concepts, usage
        if prompt.startswith("TASK: For each concept, judge"):
            return {"verdicts": [{"concept": "c1", "video": vid, "coverage": "partial", "start": 0, "end": 600, "quality": 4,
                                  "skills": [{"n": n, "quote": said} for n in ns]} for vid, ns in first_check.items()]}, usage
        return base(system, prompt, model, cancel, **kw)

    runner = PlanRunner(env.svc, ask=ask)
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    items = env.lib.plan(pid)["result"]["items"]
    assert [it["video"] for it in items if it["role"] == "required"] == ["v1"] and len(items) == 2     # and one backup
    assert not any(q.startswith("TASK: YouTube searches") for q in asked)
    assert ("c1 Bayes' theorem: inverse lookup; continuity correction; normal approximation of the binomial"
            in next(q for q in asked if q.startswith("TASK: Build the final video study plan")))


def test_more_searches_stop_once_the_plans_limit_of_checks_is_used_up(env, monkeypatch):
    """Round 1 used every extra check; round 2 still ran 30 YouTube searches whose videos nobody read."""
    monkeypatch.setattr(plans, "MORE_REQUESTS", 1)
    fake = sys.modules["studia.videos"]
    first = fake.search_many
    monkeypatch.setattr(fake, "search_many", lambda queries, limit=8, **kw: {   # a new video, teaching nothing
        q: [*hits, *([Hit("v4tree00001", "Tree diagrams for Bayes", "Trees", 480)] if q == "c1 narrow" else [])]
        for q, hits in first(queries, limit, **kw).items()})
    runner = PlanRunner(env.svc, ask=fake_ask([], without=["c1"]))
    pid = runner.create("c", {"weeks": [1], "focus": "Quiz 2", "los": [3]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    more = env.lib.plan(pid)["data"]["more"]
    assert len(more["rounds"]) == 1 and more["rounds"][0]["requests"] == 1
    assert "already searched" not in env.calls["queries"]          # round 2's searches: never made
