"""The chat box's model menu on the page (r6; Edge with the preview's made-up data, edge_page.py): one "Model · Level"
button for every AI that has more than one model (Claude's three, the ChatGPT models the account lists, the offline
models on this PC), the levels the picked model takes, a new chat sent with its model, a change in a chat sent as the
chat's own, and no button when there is nothing to pick."""

from edge_page import browser, run

SETUP = """
  const calls = [];
  const spy = (name) => { const own = St.Mock[name] ? St.Mock : St.mocks, was = own[name]; own[name] = (...a) => { calls.push([name, ...a]); return was(...a); }; };
  ["chat_start", "chat_update", "chat_auto"].forEach(spy);
  const called = (name) => calls.filter((c) => c[0] === name).map((c) => c.slice(1));
  const text = (el) => (el ? el.textContent.replace(/\\s+/g, " ").trim() : "");
  const as = (p) => { S.system.ai = { ...S.system.ai, provider: p, label: { chatgpt: "ChatGPT", codex: "ChatGPT", local: "Offline model" }[p] || "Claude", chat_models: St.mockModels(p) }; };
  localStorage.setItem("studia-effort-ok", JSON.stringify(["chatgpt.here.max", "chatgpt.here.xhigh", "chatgpt.here.high"]));
  const open = async () => { S.chat.draft = null; S.chat.id = null; S.chat.data = null; St.go({ name: "chat" }); await until(() => S.chat.draft && $("#chat-input")); await tick(60); };
  const menu = async () => { $("#ca-model").click(); await until(() => $("#menu")); return $$("#menu [data-menu]").map((b) => b.dataset.menu); };
  const pick = async (id) => { if (!$("#menu")) await menu(); $(`#menu [data-menu='${id}']`).click(); await tick(120); };
"""


@browser
def test_chatgpt_picks_a_model_and_its_levels_in_the_box(tmp_path):
    out = run(tmp_path, SETUP + """
    as("chatgpt"); await open();
    out.btn = text($("#ca-model"));
    out.items = await menu();
    out.heads = $$("#menu .ca-menu-h").map(text);
    await pick("e-max");                                          // Sol takes Max
    out.max = text($("#ca-model"));
    await pick("m-gpt-6-mini");                                   // Mini takes Low and Medium: the nearest shown
    out.mini = text($("#ca-model"));
    out.miniItems = await menu(); key("Escape"); await tick(60);
    out.chip = [...$("#eff-chip select").options].map((o) => o.value);
    // the first question makes the chat with that model
    $("#chat-input").value = "What is on the quiz?";
    A["chat-suggest"]({ dataset: { text: "What is on the quiz?" } });
    await until(() => S.chat.data && !S.chat.draft);
    out.start = called("chat_start").map((c) => c[3]);
    out.preview = called("chat_auto").map((c) => c[3]).slice(-1);
    out.pick = S.chat.data.pick;
    await pick("m-gpt-6-luna");
    out.update = called("chat_update").map((c) => c[1]);
    out.after = [S.chat.data.pick, text($("#ca-model"))];
    out.toast = text($("#toasts")) || text($(".toast"));
""")
    assert out["btn"] == "GPT-6.1 Sol · Medium"
    assert out["items"] == ["m-gpt-6.1-sol", "m-gpt-6-luna", "m-gpt-6-mini", "e-low", "e-medium", "e-high", "e-xhigh", "e-max"]
    assert out["heads"] == ["Model", "Reasoning"]
    assert out["max"] == "GPT-6.1 Sol · Max" and out["mini"] == "GPT-6 Mini · Medium"
    assert out["miniItems"] == ["m-gpt-6.1-sol", "m-gpt-6-luna", "m-gpt-6-mini", "e-low", "e-medium"]
    assert out["chip"] == ["low", "medium"]
    assert out["start"] == ["gpt-6-mini"] and out["preview"] == ["gpt-6-mini"] and out["pick"] == "gpt-6-mini"
    assert out["update"] == [{"model": "gpt-6-luna"}]
    assert out["after"][0] == "gpt-6-luna" and out["after"][1].startswith("GPT-6 Luna · ")


@browser
def test_claude_codex_and_the_offline_model(tmp_path):
    out = run(tmp_path, SETUP + """
    as("claude"); await open();
    out.claude = [text($("#ca-model")), await menu()]; key("Escape"); await tick(60);
    as("codex"); await open();
    out.codex = [text($("#ca-model")), await menu(), $$("#menu [data-menu] .d").map(text)[0]]; key("Escape"); await tick(60);
    as("local"); await open();
    out.local = [text($("#ca-model")), await menu(), $$("#menu .ca-menu-h").map(text)]; key("Escape"); await tick(60);
    // one offline model on this PC: nothing to pick, the level chip alone
    S.system.ai.chat_models = { default: "qwen3-1.7b", models: [St.mockModels("local").models[0]] };
    await open();
    out.one = [!!$("button#ca-model"), !!$("#eff-chip") && getComputedStyle($("#eff-chip")).display !== "none"];
""", size="1024,768")
    assert out["claude"][0] == "Sonnet · Medium"
    assert out["claude"][1][:3] == ["m-haiku", "m-sonnet", "m-opus"] and len(out["claude"][1]) == 8
    assert out["codex"][0] == "Default · Medium" and out["codex"][1][:3] == ["m-default", "m-gpt-6.1-sol", "m-gpt-6-luna"]
    assert out["codex"][2] == "ChatGPT picks it"
    assert out["local"][0] == "Basic · Thinking off" and out["local"][1] == ["m-qwen3-1.7b", "m-qwen3-4b", "e-off", "e-on"]
    assert out["local"][2] == ["Model", "Thinking"]                  # (5.1.0: no "Reasoning" over Thinking off / on)
    assert out["one"] == [False, True]


ASK = """
  const ask = async (q) => { $("#chat-input").value = q; A["chat-suggest"]({ dataset: { text: q } }); await until(() => S.chat.data && !S.chat.draft); await tick(80); };
"""


@browser
def test_review_the_ai_changed_in_settings_and_the_default_picked_again(tmp_path):
    out = run(tmp_path, SETUP + ASK + """
    as("chatgpt"); await open();
    await pick("m-gpt-6.1-sol");                                  // the ticked one (Settings'): nothing changes
    out.draftPick = S.chat.draft.pick;
    await ask("What is on the quiz?");
    out.startArg = called("chat_start").map((c) => c[3]);
    await pick("m-gpt-6.1-sol");
    out.updates = called("chat_update").length;
    out.chatPick = S.chat.data.pick;
    // the AI changed in Settings, the same chat again: the offline model's list and levels
    const id = S.chat.id, gets = calls.length;
    as("local"); St.go({ name: "settings" }); await tick(80);
    out.guard = text(document.createRange().createContextualFragment(St.chatModelBtn()).firstElementChild);
    St.go({ name: "chat", chatId: id });
    await until(() => S.chat.data && S.chat.data.chat_models && S.chat.data.chat_models.provider === "local"); await tick(80);
    out.btn = text($("#ca-model"));
    out.items = await menu(); key("Escape"); await tick(60);
    out.chip = [...$("#eff-chip select").options].map((o) => o.value);
""")
    assert out["draftPick"] == "" and out["startArg"] == [""]
    assert out["updates"] == 0 and out["chatPick"] == ""
    assert out["guard"].startswith("Basic")                         # (before the reload too: not the old AI's list)
    assert out["btn"].startswith("Basic · ")
    assert out["items"] == ["m-qwen3-1.7b", "m-qwen3-4b", "e-off", "e-on"]
    assert out["chip"] == ["off", "on"]


@browser
def test_review_haiku_offers_low_to_high(tmp_path):
    out = run(tmp_path, SETUP + """
    localStorage.setItem("studia-effort-ok", JSON.stringify(["claude.here.max", "claude.here.xhigh", "claude.here.high"]));
    as("claude"); await open();
    await pick("e-max");
    out.max = text($("#ca-model"));
    await pick("m-haiku");
    out.haiku = text($("#ca-model"));
    out.items = await menu(); key("Escape"); await tick(60);
    out.chip = [...$("#eff-chip select").options].map((o) => o.value);
""")
    assert out["max"] == "Sonnet · Max" and out["haiku"] == "Haiku · High"
    assert out["items"] == ["m-haiku", "m-sonnet", "m-opus", "e-low", "e-medium", "e-high"]
    assert out["chip"] == ["low", "medium", "high"]
