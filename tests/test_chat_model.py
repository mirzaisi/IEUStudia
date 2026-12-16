"""A chat's own model (r6): the box's menu picks the model of the AI chosen now, not only Claude's. ChatGPT's come from
the account's list the app already keeps (chatgpt-models.json, the Codex CLI's models_cache.json), the offline
model's from those downloaded; the choice is kept with the chat, a new chat starts from Settings', and a change goes
to the next question with the conversation so far. The reasoning levels offered and sent are the picked model's."""

import json

import pytest

from studia import ai, appconfig, chatgpt, chatlimits, components, effort
from test_chat import DAY1, ask, env  # noqa: F401 - env is a fixture (the fake Claude Code)

ROWS = [{"slug": "gpt-6-luna", "display_name": "GPT-6 Luna", "levels": ["low", "medium", "high"],
         "context_window": 272_000},
        {"slug": "gpt-6.1-sol", "display_name": "GPT-6.1 Sol", "levels": ["low", "medium", "high", "xhigh", "max"],
         "context_window": 500_000}]


@pytest.fixture
def gpt(env):
    """ChatGPT chosen, with the account's model list as "Continue with ChatGPT" keeps it, and its requests caught:
    (the model each was asked with, its level, its content)."""
    appconfig.update({"ai_provider": "chatgpt", "codex_model": ""})
    chatgpt._models_path().parent.mkdir(parents=True, exist_ok=True)
    chatgpt._models_path().write_text(json.dumps({"at": 0, "models": ROWS}), encoding="utf-8")
    sent = []
    env.mp.setattr(ai, "_chatgpt_one_shot", lambda system, content, model, level, *a, **k: sent.append(
        (model, level, content)) or {"text": f"Answer {len(sent)}", "usage": {}})
    env.sent = sent
    return env


def test_chatgpt_lists_the_account_s_models_with_their_own_levels(gpt):
    got = ai.chat_models("chatgpt")
    assert [(m["id"], m["label"], m["levels"][-1]) for m in got["models"]] == [
        ("gpt-6-luna", "GPT-6 Luna", "high"), ("gpt-6.1-sol", "GPT-6.1 Sol", "max")]
    assert got["default"] == "gpt-6-luna"                               # none in Settings: the account's first
    appconfig.update({"codex_model": "gpt-6.1-sol"})
    assert ai.chat_models("chatgpt")["default"] == "gpt-6.1-sol"
    assert ai.ai_info()["chat_models"]["models"][1]["id"] == "gpt-6.1-sol"
    assert [m["id"] for m in ai.chat_models("claude")["models"]] == ["haiku", "sonnet", "opus"]


def test_a_chatgpt_chat_keeps_its_model_and_a_change_goes_to_the_next_question(gpt):
    chat = gpt.svc.create("c", [DAY1], model="gpt-6.1-sol", level="max")
    saved = gpt.lib.get_chat(chat["id"])
    assert saved["scope"]["models"] == {"chatgpt": "gpt-6.1-sol"} and saved["model"] in ("sonnet", "haiku", "opus")
    assert chat["pick"] == "gpt-6.1-sol" and chat["effort"] == "max"
    assert ask(gpt, chat["id"], "q1")["state"] == "done"
    assert gpt.sent[-1][:2] == ("gpt-6.1-sol", "max")
    # another model mid-chat: the next question goes to it, at the nearest level it takes, with the conversation
    view = gpt.svc.update(chat["id"], {"model": "gpt-6-luna"})
    assert view["pick"] == "gpt-6-luna" and view["effort"] == "high"
    assert ask(gpt, chat["id"], "q2")["state"] == "done"
    model, level, content = gpt.sent[-1]
    assert (model, level) == ("gpt-6-luna", "high") and "[Student]\nq1\n\n[You]\nAnswer 1" in content[-1]["text"]
    # back to Settings' model ("" in the menu), and a model the account doesn't list is refused
    assert gpt.svc.update(chat["id"], {"model": ""})["pick"] == ""
    assert "models" not in gpt.lib.get_chat(chat["id"])["scope"]
    with pytest.raises(RuntimeError, match="doesn't offer this model"):
        gpt.svc.update(chat["id"], {"model": "gpt-9"})


def test_a_new_chat_starts_from_settings_and_change_keeps_the_model(gpt):
    appconfig.update({"codex_model": "gpt-6.1-sol"})
    chat = gpt.svc.create("c", [DAY1], model="sonnet")                  # the page sent no ChatGPT model
    assert chat["pick"] == "" and "models" not in gpt.lib.get_chat(chat["id"])["scope"]
    ask(gpt, chat["id"], "q")
    assert gpt.sent[-1][0] == "sonnet"                                  # chatgpt.one_shot takes Settings' then
    gpt.svc.update(chat["id"], {"model": "gpt-6-luna"})
    gpt.svc.set_sources(chat["id"], {})
    assert gpt.lib.get_chat(chat["id"])["scope"]["models"] == {"chatgpt": "gpt-6-luna"}
    assert gpt.svc.create("c", [DAY1], model="gpt-9")["pick"] == ""      # not listed: Settings'


def test_chatgpt_sends_the_chat_s_model_else_settings(monkeypatch):
    sent = []
    monkeypatch.setattr(chatgpt, "models", lambda refresh=False: [{"slug": "gpt-6-luna"}, {"slug": "gpt-6.1-sol"}])
    monkeypatch.setattr(chatgpt, "_stream", lambda body, *a: sent.append(body["model"]) or ("ok", {}))
    appconfig.update({"codex_model": "gpt-6.1-sol"})
    for model in ("gpt-6-luna", "sonnet", "gone-model"):
        chatgpt.one_shot("S", [{"type": "text", "text": "q"}], model, "low")
    assert sent == ["gpt-6-luna", "gpt-6.1-sol", "gpt-6.1-sol"]


def test_the_window_and_codex_follow_the_chat_s_model(gpt, tmp_path, monkeypatch):
    assert chatlimits.of("chatgpt", "gpt-6.1-sol").window > chatlimits.of("chatgpt", "gpt-6-luna").window
    assert chatlimits.of("chatgpt", "sonnet").window == chatlimits.of("chatgpt", "gpt-6-luna").window   # the smallest
    home = tmp_path / "codex"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    (home / "models_cache.json").write_text(json.dumps({"models": [
        {"slug": s, "visibility": "list", "supported_reasoning_levels": [{"effort": e} for e in lv]}
        for s, lv in (("gpt-6-luna", ["low", "medium", "high"]), ("gpt-6.1-sol", ["low", "high", "max"]))]}),
        encoding="utf-8")
    monkeypatch.setattr(ai, "codex_cli_info", lambda: {"available": True, "path": "codex", "version": "1"})
    cmd = ai._codex_command(tmp_path, "gpt-6.1-sol", "max")
    assert cmd[cmd.index("-m") + 1] == "gpt-6.1-sol"
    assert "-m" not in ai._codex_command(tmp_path, "sonnet", "low")     # none in Settings: Codex's default
    got = ai.chat_models("codex")
    assert [m["id"] for m in got["models"]] == ["", "gpt-6-luna", "gpt-6.1-sol"] and got["default"] == ""
    assert got["models"][2]["levels"] == ["low", "high", "max"]
    assert effort.resolve("chat", "max", provider="codex", model="gpt-6-luna") == "high"


def test_the_offline_model_offers_only_those_on_this_pc(gpt, monkeypatch):
    from studia import local_llm

    keys = list(components.LLM_PRESETS)
    assert len(keys) >= 2
    monkeypatch.setattr(components, "llm_ready", lambda key: key in keys[:2])
    monkeypatch.setattr(local_llm, "budget", lambda key: 2500)
    monkeypatch.setattr(local_llm, "count_tokens", lambda text, key: int(len(text) / 3.5))
    appconfig.update({"ai_provider": "local", "local_model": keys[0]})
    got = ai.chat_models("local")
    assert [m["id"] for m in got["models"]] == keys[:2] and got["default"] == keys[0]
    assert ai.own_model("local", keys[1]) == keys[1] and ai.own_model("local", "sonnet") == ""
    chat = gpt.svc.create("c", [DAY1], model=keys[1])
    assert chat["pick"] == keys[1] and chat["effort"] in ("off", "on")
    made = []
    monkeypatch.setattr(ai, "new_session", lambda system, model="sonnet", effort="": made.append(model) or (_ for _ in ()).throw(RuntimeError("stop")))
    with pytest.raises(RuntimeError):
        gpt.svc._session(gpt.lib.get_chat(chat["id"]))
    assert made == [keys[1]]


def test_claude_s_model_change_starts_a_new_process(env):
    chat = env.svc.create("c", [DAY1], model="sonnet")
    before = env.svc._key(env.lib.get_chat(chat["id"]))
    env.svc.update(chat["id"], {"model": "opus"})
    after = env.svc._key(env.lib.get_chat(chat["id"]))
    assert before[1] == "sonnet" and after[1] == "opus" and before != after
    assert env.svc.view(chat["id"])["pick"] == "opus"


def test_review_haiku_offers_only_the_levels_it_runs_differently(env):
    # Haiku takes no --effort: Low and Medium get a thinking budget, High and above all run alike (ai._thinking_env)
    got = {m["id"]: m["levels"] for m in ai.chat_models("claude")["models"]}
    assert got["haiku"] == ["low", "medium", "high"] and got["sonnet"][-1] == "max" and got["opus"][-1] == "max"
    assert effort.supported("claude", "haiku") == ("low", "medium", "high") and effort.supported("claude") == effort.LEVELS
    chat = env.svc.create("c", [DAY1], model="haiku", level="max")
    assert chat["effort"] == "high"                                     # the nearest Haiku takes, as sent
    assert env.svc.update(chat["id"], {"model": "opus"})["effort"] == "max"   # its own level again on Opus


def test_review_the_list_says_which_ai_it_is_for(gpt):
    assert ai.chat_models("chatgpt")["provider"] == "chatgpt" and ai.chat_models("claude")["provider"] == "claude"
    chat = gpt.svc.create("c", [DAY1], model="gpt-6.1-sol")
    assert gpt.svc.view(chat["id"])["chat_models"]["provider"] == "chatgpt"
    appconfig.update({"ai_provider": "claude"})                         # the AI changed in Settings: the page reloads
    assert gpt.svc.view(chat["id"])["chat_models"]["provider"] == "claude"


def test_review_too_big_points_at_the_box_s_menu_for_chatgpt(gpt):
    lim = chatlimits.of("chatgpt", "")
    said = gpt.svc._too_big({"lim": lim, "tokens": lim.window + 50_000}, "")
    assert "model menu" in said and "Settings" not in said


def test_review_codex_names_and_the_levels_of_the_model_it_really_runs(gpt, tmp_path, monkeypatch):
    home = tmp_path / "codex"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    (home / "models_cache.json").write_text(json.dumps({"models": [
        {"slug": s, "display_name": n, "visibility": "list", "supported_reasoning_levels": [{"effort": e} for e in lv]}
        for s, n, lv in (("gpt-6-luna", "GPT-6 Luna", ["low", "medium", "high"]),
                         ("gpt-6.1-sol", "GPT-6.1 Sol", ["low", "high", "max"]))]}), encoding="utf-8")
    appconfig.update({"ai_provider": "codex", "codex_model": "gpt-6.1-sol"})
    assert [m["label"] for m in ai.chat_models("codex")["models"]] == ["GPT-6 Luna", "GPT-6.1 Sol"]
    # a chat's ChatGPT model Codex doesn't list: Codex runs Settings' (Sol), so Sol's levels, not the list's first
    assert ai._codex_for("gpt-6-mini") == "gpt-6.1-sol"
    assert effort.supported("codex", "gpt-6-mini") == ("low", "high", "max")
    assert effort.resolve("chat", "max", provider="codex", model="gpt-6-mini") == "max"
    assert effort.resolve("chat", "max", provider="codex", model="gpt-6-luna") == "high"
