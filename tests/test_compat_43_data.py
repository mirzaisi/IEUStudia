"""What 4.3.0 stored, opened with this version's code: settings and app.json, plans stopped half-way (videos, study
guides, study packs, cheatsheets) resumed, finished ones shown, laid out again and updated, chats read and asked on,
quizzes with their tries and card sets with their reviews.

The library rows in ROWS43 were made by 4.3.0's own code: its tests' fakes (test_plans, test_chat, test_quizzes,
test_cards, test_studypack, test_cheatsheet at the tag v4.3.0) driving its PlanRunner, ChatService, practice and cards,
then each table's rows read out as they were saved. They are kept compressed; the temp folder they were made in reads
"TMP43" (a path that is not there: as on a PC where the old files were moved)."""

import base64
import gzip
import json

import pytest

import test_cards
import test_chat
import test_cheatsheet
import test_plans
import test_quizzes
import test_studypack
from studia import appconfig, cards, cheatsheet, config, made, practice, quizzes, studypack
from studia.library import Library
from studia.plans import PlanRunner


def rows43(name):
    return json.loads(gzip.decompress(base64.b64decode("".join(ROWS43))).decode("utf-8"))[name]


def plant(lib, table, rows):
    """Rows as 4.3.0 saved them, every column as it was (JSON columns still text)."""
    with lib._lock:
        for r in rows:
            cols = list(r)
            lib.db.execute(f"INSERT OR REPLACE INTO {table}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                           [r[c] for c in cols])
        lib.db.commit()


def plant_plan(lib, p, pid):
    """One plan as 4.3.0 left it (its scope, its saved stages, result, state)."""
    lib.create_plan(pid, "c", p["scope"], p.get("title") or "", "")
    lib.update_plan(pid, status=p["status"], stage=p["stage"], data=p["data"], result=p["result"],
                    usage=p.get("usage") or {}, marks=p.get("marks") or {})
    return pid


def practice_api(svc):
    from studia.practice import PracticeApi

    a = PracticeApi()
    a._s, a._push = svc, (lambda e: None)
    return a


@pytest.fixture(autouse=True)
def _in_tmp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)          # ("TMP43\..." is relative: anything that went there would stay in the test's folder)


# ------------------------------------------------------------------ settings.json, app.json
SETTINGS43 = {"output_dir": "", "model": "large-v3-turbo", "device": "auto", "languages": ["tr", "en"], "keep_audio": False,
              "ask_before_closing": True, "write_srt": False, "capture_slides": True, "min_duration_s": 60, "theme": "system",
              "text_size": 100, "parallel_downloads": 2, "first_run_done": True, "ai_model": "sonnet", "plan_model": "",
              "verify_model": "haiku", "ai_model_light": "haiku", "course_prefs": {"c": {"show_mode": "all", "my_section": "1"}},
              "ai_effort": {"chatgpt.chat": "xhigh", "claude.chat": "low", "claude.plan": "low", "claude.verify": "low"}}
APP43 = {"onboarded": True, "terms_accepted": "2026-10-01", "ai_provider": "claude", "codex_model": "", "local_model": "",
         "tray": True, "start_with_windows": True, "notify_recordings": True, "notify_announcements": True,
         "notify_materials": True, "notify_reminders": True, "sync_minutes": 30, "check_updates": True,
         "pending_downloads": [], "language": "", "version": 1}


def test_a_43_settings_file_loads_keeps_every_key_and_moves_claudes_low_once(tmp_path):
    path = config.settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**SETTINGS43, "output_dir": str(tmp_path / "out")}), encoding="utf-8")
    s = config.load_settings()
    assert not config.unreadable() and not config.replaced_model() and s.model == "large-v3-turbo"
    assert s.ai_effort["claude.chat"] == s.ai_effort["claude.plan"] == "medium"          # 5.0's one move
    assert s.ai_effort["claude.verify"] == "low" and s.ai_effort["chatgpt.chat"] == "xhigh" and s.claude_raised == "new"
    assert s.course_prefs["c"].my_section == "1" and s.languages == ["tr", "en"]
    config.save_settings(s)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert set(SETTINGS43) <= set(saved)                       # 4.3.0 reads every key it knows back (rollback)
    again = config.load_settings()
    assert again.ai_effort == s.ai_effort and again.claude_raised == "new"
    path.write_text(json.dumps({**saved, "claude_raised": "done",
                                "ai_effort": {**saved["ai_effort"], "claude.chat": "low"}}), encoding="utf-8")
    assert config.load_settings().ai_effort["claude.chat"] == "low"        # a low chosen in 5.0 stays


def test_a_43_app_json_loads_with_the_new_keys_at_their_defaults():
    path = appconfig._path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(APP43), encoding="utf-8")
    c = appconfig.load()
    assert (c.ai_provider, c.sync_minutes, c.terms_accepted, c.version) == ("claude", 30, "2026-10-01", 1)
    assert c.usage_counts is True and c.usage_notice == ""


def test_weeks_a_student_set_for_an_exam_in_43_stay_theirs(tmp_path):
    lib = Library(tmp_path / "lib.db")
    lib.set_meta("exam-weeks:c:quiz-2", json.dumps([3, 4]))           # 4.3.0's shape: a plain list
    assert quizzes.kept_weeks(lib, "c", "quiz-2") == {"weeks": [3, 4], "from": "yours"}
    assert quizzes.own_weeks(lib, "c", "quiz-2") == [3, 4]


# ------------------------------------------------------------------ plans stopped in 4.3.0, resumed now
@pytest.fixture
def plans_env(tmp_path, monkeypatch):
    return test_plans.env.__wrapped__(tmp_path, monkeypatch)


@pytest.mark.parametrize("name", ["videos_err_assemble", "videos_err_verify", "prep_err_write"])
def test_a_plan_stopped_in_43_resumes(plans_env, name):
    old = rows43(name)
    assert old["status"] == "error" and old["stage"] in ("assemble", "verify", "write")
    pid = plant_plan(plans_env.lib, old, "old43")
    runner = PlanRunner(plans_env.svc, ask=test_plans.fake_ask([]),
                        ask_text=lambda *a, **k: {"text": "## What to expect\n" + "More. " * 60})
    runner.start(pid)
    p = test_plans.wait_done(plans_env.lib, pid)
    assert p["status"] == "done", p
    r = plans_env.lib.plan(pid)["result"]
    assert r["title"] and (r.get("items") or r.get("markdown"))
    if old["stage"] == "assemble":                             # the stages 4.3.0 finished were not done again
        assert plans_env.calls["search"] == 0 and plans_env.calls["inspect"] == 0


@pytest.mark.parametrize("kind", ["videos", "prep"])
def test_a_plan_whose_material_was_read_before_43_resumes(plans_env, kind):
    """A plan made with an older version stopped right after reading the material: its saved gather has no "language",
    "taught_in", "materials_students" nor "materials_left_out" (as on the owner's PC: a video plan left in "error" at
    its concepts, a study guide paused at writing)."""
    old = rows43("videos_err_verify" if kind == "videos" else "prep_err_write")
    gather = {k: v for k, v in old["data"]["gather"].items()
              if k not in ("language", "taught_in", "materials_students", "materials_left_out")}
    pid = plant_plan(plans_env.lib, {**old, "data": {"gather": gather}, "stage": "concepts" if kind == "videos" else "write"},
                     "older")
    runner = PlanRunner(plans_env.svc, ask=test_plans.fake_ask([]),
                        ask_text=lambda *a, **k: {"text": "## What to expect\n" + "More. " * 60})
    runner.start(pid)
    assert test_plans.wait_done(plans_env.lib, pid)["status"] == "done"


def test_a_finished_43_video_plan_is_shown_and_updated(plans_env):
    old = rows43("videos_done")
    pid = plant_plan(plans_env.lib, old, "done43")
    plan = plans_env.lib.plan(pid)
    assert "Bayes" in made.text_of(plan)
    seen = practice._watched({**plan, "marks": {"v:1": True}})
    assert seen == [1, len([it for it in old["result"]["items"] if it["role"] != "alternative"])]
    runner = PlanRunner(plans_env.svc, ask=test_plans.fake_ask([]))
    new = runner.create("c", {**plan["scope"], "minutes": 90}, parent_id=pid)    # Update: a new version of it
    runner.start(new)
    assert test_plans.wait_done(plans_env.lib, new)["status"] == "done"
    assert plans_env.lib.plan(pid)["result"] == old["result"]              # the old version stays as it was


# ------------------------------------------------------------------ study packs and cheatsheets
@pytest.mark.parametrize("name", ["packs", "sheets"])
def test_43_packs_and_cheatsheets_are_laid_out_again_and_resume(tmp_path, monkeypatch, name):
    env = test_studypack.env.__wrapped__(tmp_path, monkeypatch)
    rows = rows43(name)
    plant(env.lib, "plans", rows)
    assert sorted(r["status"] for r in rows) == ["done", "error"]
    for r in rows:
        p = env.lib.plan(r["id"])
        kind = p["scope"]["kind"]
        assert studypack.progress_info(p["data"], kind)["stages_done"][:1] == ["gather"]
        if p["status"] == "done":
            assert made.text_of(p).strip()
            if kind == "sheet":
                assert "cs-topic" in cheatsheet.shown_body(env.svc, p)
            new = studypack.relayout(env.svc, p)                   # its PDF opened: laid out again, no AI
            assert new and new["file"].startswith(str(tmp_path / "out"))
            continue
        ask, ask_text = test_studypack.fake_ai([]) if kind == "pack" else (test_cheatsheet.fake_ai([]), None)
        PlanRunner(env.svc, ask=ask, ask_text=ask_text).start(r["id"])
        assert test_studypack.wait_done(env.lib, r["id"])["status"] == "done"


# ------------------------------------------------------------------ chats
@pytest.fixture
def chat_env(tmp_path, monkeypatch):
    gen = test_chat.env.__wrapped__(tmp_path, monkeypatch)
    yield next(gen)
    next(gen, None)


def test_43_chats_are_listed_shown_and_go_on(chat_env):
    rows = rows43("chats")
    plant(chat_env.lib, "chats", [r["chat"] for r in rows])
    plant(chat_env.lib, "chat_messages", [m for r in rows for m in r["messages"]])
    assert {c["id"] for c in chat_env.svc.list()} == {r["chat"]["id"] for r in rows}
    levels = {}
    for r in rows:
        cid = r["chat"]["id"]
        v = chat_env.svc.view(cid)
        assert [m["text"] for m in v["messages"]] == [m["text"] for m in r["messages"]]
        assert v["reading"]["auto"] is False and v["days"]
        e = test_chat.ask(chat_env, cid, "And the homework?")
        assert e["state"] == "done" and "replay True" in e["text"]          # the conversation so far goes with it
        levels[json.loads(r["chat"]["scope"]).get("effort") or ""] = v["effort"]
    assert levels == {"medium": "medium", "high": "high", "": "medium"}       # its own level; "" is Settings' (5.0: medium)


# ------------------------------------------------------------------ quizzes, tries, cards
def test_a_43_quiz_with_its_tries_and_missed_question(tmp_path, monkeypatch):
    env = test_quizzes.env.__wrapped__(tmp_path, monkeypatch)
    env.svc.day_files = lambda key: {}
    x = rows43("quiz")
    for table in ("plans", "quiz_attempts", "card_state", "card_reviews", "meta"):
        plant(env.lib, table, x[table])
    pid = x["plans"][0]["id"]
    tries = practice.attempts(env.lib, pid)
    assert [(a["score"], a["total"]) for a in tries] == [(1.0, 1), (0.5, 2)]
    assert practice.quiz_brief(env.lib.plan_brief(pid), tries)["best"]["score"] == 0.5
    assert len(practice.mistakes(env.lib, "c")) == 1 and quizzes.document_body(env.lib.plan(pid))
    # the missed question's card keeps its id, so its review state still counts
    assert x["card_state"][0]["card_id"] in {c["id"] for c in cards.deck(env.svc, "c")}
    api = practice_api(env.svc)
    for call in (lambda: api.practice_course("c"), api.study_list, lambda: api.quiz_get(pid),
                 lambda: api.practice_weak("c"), lambda: api.cards_session("c"), lambda: api.practice_summary(True)):
        assert call()["ok"]
    row = next(i for i in api.study_list()["items"] if i["id"] == pid)
    assert row["kind"] == "quiz" and row["tries"] == 2


def test_a_43_card_set_keeps_its_cards_reviews_and_edits(tmp_path):
    env = test_cards.env.__wrapped__(tmp_path)
    x = rows43("cards")
    env.notes.write_text(x["notes"], encoding="utf-8")
    for table in ("plans", "card_state", "card_reviews", "meta"):
        plant(env.lib, table, x[table])
    deck = cards.deck(env.svc, "c")
    assert sorted(c["id"] for c in deck) == sorted(x["deck_ids"])           # same ids: the reviews still count
    assert set(cards.states(env.lib, "c")) == {r["card_id"] for r in x["card_state"]}
    assert any(c["q"] == "Edited front?" for c in deck)
    api = practice_api(env.svc)
    assert api.cards_session("c")["ok"] and api.practice_course("c")["ok"]
    assert [(i["kind"], i["title"]) for i in api.study_list()["items"]] == [("cards", "Week 1 cards")]


# 4.3.0's rows (see the top): gzip, then base64
ROWS43 = (
    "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"
)
