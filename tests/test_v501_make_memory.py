"""The student's memory in Make (v501-more, the owner's list, item 18): the notes the chat keeps about the student
(Settings → Chat memory) go into a study guide's, a cheatsheet's, a quiz's, the cards' and a video plan's requests, the
struggles first, kept short, never with memory off, never a note that holds health, beliefs and the like (5.3.0)
(fake AI, no network)."""

import json
import time

from test_studypack import env, fake_ai, wait_done  # noqa: F401 - env is a fixture

from studia import cards, cheatsheet, memory, plans, quizzes, studypack
from studia.plans import PlanRunner, Scope


def notes(lib):
    memory.add(lib, "Wants every symbol explained from zero, with worked examples", "preference", source="student")
    memory.add(lib, "Struggles with Bayes denominators", "struggle")
    memory.add(lib, "Only for another course: likes German examples", "preference", course_id="other", source="student")


def test_the_block_puts_struggles_first_keeps_to_its_course_and_is_short(env):  # noqa: F811
    assert memory.make_block(env.lib, "c") == ""                               # nothing kept yet
    notes(env.lib)
    got = memory.make_block(env.lib, "c", local=False)
    assert got.splitlines() == [memory.MAKE_HEAD, "- (struggle) Struggles with Bayes denominators",
                                "- (preference) Wants every symbol explained from zero, with worked examples"]
    assert "German" not in got and "German" in memory.make_block(env.lib, "other", local=False)
    for i in range(30):                                                       # many notes: within MAKE_CHARS
        memory.add(env.lib, f"Keeps revision notebook number{i}x for chapter{i}y every week{i}z", "habit", source="student")
    assert len(memory.make_block(env.lib, "c", local=False)) <= len(memory.MAKE_HEAD) + 1 + memory.MAKE_CHARS
    small = memory.make_block(env.lib, "c", local=True)                        # the offline model: only a few short ones
    assert len(small) <= len(memory.MAKE_HEAD) + 1 + memory.LOCAL_MAKE_CHARS and "Bayes denominators" in small
    memory.set_on(env.lib, False)
    assert memory.make_block(env.lib, "c") == ""
    assert memory.in_prompt({"student": ""}) == memory.in_prompt({}) == memory.in_prompt(None) == ""


def test_a_study_guide_s_outline_and_chapters_get_the_notes(env):  # noqa: F811
    notes(env.lib)
    log = []
    ask, ask_text = fake_ai(log)
    runner = PlanRunner(env.svc, ask=ask, ask_text=ask_text)
    pid = runner.create("c", {"kind": "pack", "weeks": [1], "files": ["r1"]})
    runner.start(pid)
    assert wait_done(env.lib, pid)["status"] == "done"
    for kind, prompt in log:
        if kind != "figures":
            assert memory.MAKE_HEAD in prompt and "- (struggle) Struggles with Bayes denominators" in prompt, kind
            assert "German" not in prompt


def test_memory_off_keeps_the_notes_out_of_make(env):  # noqa: F811
    notes(env.lib)
    memory.set_on(env.lib, False)
    facts = studypack.gather(env.lib, env.svc.settings, "c", Scope(kind="pack", weeks=[1], files=["r1"]))
    assert facts["student"] == "" and memory.MAKE_HEAD not in studypack.outline_prompt(Scope(kind="pack"), facts)


def test_every_kind_of_make_says_them(env):  # noqa: F811
    notes(env.lib)
    scope = Scope(kind="pack", weeks=[1], files=["r1"])
    facts = studypack.gather(env.lib, env.svc.settings, "c", scope)
    assert facts["student"] == memory.make_block(env.lib, "c")
    asked = {
        "study guide": studypack.outline_prompt(scope, facts),
        "cheatsheet": cheatsheet.topics_prompt(facts),
        "quiz": quizzes.write_prompt(scope, facts, 4, {"mc": 4, "short": 0, "problem": 0}),
        "cards": cards.cards_prompt(facts, {"text": "[F1 p.1] Conditional probability"}, 5, []),
    }
    video = plans.gather(env.lib, env.svc.settings, "c", Scope(kind="plan", weeks=[1]))
    asked["video plan"] = plans.concepts_prompt(Scope(kind="plan", weeks=[1], video_lang="en"), video)
    asked["review sheet"] = plans.prep_prompt(Scope(kind="prep", weeks=[1]), video)
    for kind, prompt in asked.items():
        assert "- (struggle) Struggles with Bayes denominators" in prompt, kind
    # a job gathered before (its facts kept without the notes) asks as it did
    old = {k: v for k, v in facts.items() if k != "student"}
    assert memory.MAKE_HEAD not in quizzes.write_prompt(scope, old, 4, {"mc": 4, "short": 0, "problem": 0})


def test_a_note_that_holds_health_or_beliefs_goes_into_no_make_request(env):  # noqa: F811
    """5.3.0 (KVKK md. 6/1): a note kept before that the special-category filter refuses stays in Settings (held) and
    goes into none of Make's requests; a job gathered before 5.3.0 with it in its facts, picked up again, leaves out
    its line and asks with the others."""
    notes(env.lib)
    raw = json.loads(env.lib.get_meta(memory.KEY))
    raw.pop(memory.SCREENED, None)                                            # (as 5.2.0 kept it)
    raw["items"].append({"id": "h", "text": "Takes Ritalin before class", "kind": "struggle", "course_id": "",
                         "source": "chat", "at": time.time()})
    env.lib.set_meta(memory.KEY, json.dumps(raw))
    assert [x["held"] for x in memory.state(env.lib)["items"] if x.get("held")] == ["health"]
    scope = Scope(kind="pack", weeks=[1], files=["r1"])
    facts = studypack.gather(env.lib, env.svc.settings, "c", scope)
    assert "Ritalin" not in facts["student"] and "- (struggle) Struggles with Bayes denominators" in facts["student"]
    before = {**facts, "student": facts["student"] + "\n- (struggle) Takes Ritalin before class"}
    video = plans.gather(env.lib, env.svc.settings, "c", Scope(kind="plan", weeks=[1]))
    assert "Ritalin" not in video["student"]
    asked = {
        "study guide": studypack.outline_prompt(scope, before),
        "cheatsheet": cheatsheet.topics_prompt(before),
        "quiz": quizzes.write_prompt(scope, before, 4, {"mc": 4, "short": 0, "problem": 0}),
        "cards": cards.cards_prompt(before, {"text": "[F1 p.1] Conditional probability"}, 5, []),
        "video plan": plans.concepts_prompt(Scope(kind="plan", weeks=[1], video_lang="en"),
                                            {**video, "student": before["student"]}),
    }
    for kind, prompt in asked.items():
        assert "Ritalin" not in prompt and "- (struggle) Struggles with Bayes denominators" in prompt, kind
