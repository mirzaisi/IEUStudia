"""Drawings in chat answers, the Python side: the chat's AI is told it may draw (Claude, ChatGPT and Codex; not the
offline model, not a Teach me this chat, which has its own instructions, and not where the window can't keep drawings
off the network); the window keeps everything but the app's picture servers off the network, never fetches a page from
it, lets a frame open nothing but its own document and holds back frames made inside a drawing (app.py), and says so
(drawing.guarded, get_bootstrap's "draw"); an exported chat keeps a drawing's code."""

import os
import re
import sys
import types
from pathlib import Path

import pytest

from studia import ai, app, chat as chat_mod, drawing
from studia.outputs import doc as D
from test_chat import DAY1, env  # noqa: F401 - the chat service with a library and a fake Claude

SVG = '<svg viewBox="0 0 100 40"><rect x="5" y="5" width="30" height="20"/><text x="50" y="20">R1</text></svg>'
ANSWER = f"Here is the circuit:\n\n```svg\n{SVG}\n```\n\nR1 is in series."


# ------------------------------------------------------------------ what the AI is told
def test_the_drawing_line_says_what_may_be_drawn_and_how():
    line = chat_mod.DRAW_LINE
    for words in ("circuit", "graph", "diagram", "timeline", "slider", "ONE fenced block", "```svg", "```html",
                  "self-contained", "inline CSS and JavaScript only", "no external files, fonts, images, links or network",
                  "only when a picture really helps", "never in a quiz"):
        assert words in line, words
    assert "—" not in line
    assert line in chat_mod.system_prompt(1, "full", False, draw=True)
    assert line not in chat_mod.system_prompt(1, "full", False) and "```svg" not in chat_mod.system_prompt(2, "course", True)


@pytest.fixture
def guarded(monkeypatch):
    """The window's guards are in (as app.py sets them once WebView2 has started)."""
    monkeypatch.setattr(drawing, "_guarded", True)


@pytest.mark.parametrize("provider, told", [("claude", True), ("chatgpt", True), ("codex", True), ("local", False)])
def test_each_ai_is_told_it_may_draw_except_the_offline_model(env, guarded, provider, told):  # noqa: F811
    env.mp.setattr(ai, "provider", lambda: provider)
    system = env.svc.context("c", [DAY1])["system"]
    instructions = system.split("=== COURSE ===")[0].split("=== LECTURES ===")[0]
    assert (chat_mod.DRAW_LINE in instructions) is told
    assert "Use lists or tables when they help." in instructions          # (the rest of the instructions as they were)


@pytest.mark.parametrize("provider", ["claude", "chatgpt"])
def test_no_ai_is_told_it_may_draw_where_the_window_can_t_keep_drawings_off_the_network(env, provider):  # noqa: F811
    """Linux, or a guard that could not be hooked in: the page shows drawings as code, so the AI isn't asked for them."""
    env.mp.setattr(ai, "provider", lambda: provider)
    assert drawing.guarded() is False
    assert chat_mod.DRAW_LINE not in env.svc.context("c", [DAY1])["system"]
    assert chat_mod.may_draw(False) is False and chat_mod.may_draw(True) is False


def test_may_draw(guarded):
    assert chat_mod.may_draw(False) is True and chat_mod.may_draw(True) is False


def test_the_drawing_line_asks_for_a_viewbox_and_keeps_tables_and_code_examples_as_they_were():
    line = chat_mod.DRAW_LINE
    assert "that has a viewBox" in line and "A plain table stays a Markdown table" in line
    assert "goes in a ```text block" in line


def test_a_teach_me_this_chat_keeps_its_own_instructions():
    from studia import teach

    assert "```svg" not in teach.system_prompt(1, "material") and "```html" not in teach.system_prompt(2, "")


# ------------------------------------------------------------------ the window: nothing reaches the network
WEB = Path(app.__file__).parent / "web"


def test_the_window_reaches_no_network_but_the_app_page_s_picture_servers():
    """WebView2 starts with every address but a few picture servers sent to a proxy that isn't there: a drawing that
    navigates itself (which nothing in a page can stop) makes no connection and no DNS lookup (checked in WebView2).
    127.0.0.1 (the lecture player) is reached directly, as Chromium always does."""
    args = app.NO_NETWORK.split()
    assert args[0] == "--proxy-server=http://127.0.0.1:1"
    bypass = args[1].split("=", 1)[1].split(";")
    assert args[1].startswith("--proxy-bypass-list=") and bypass == list(app.WEB_PICTURES)
    assert "--force-webrtc-ip-handling-policy=disable_non_proxied_udp" in args and len(args) == 3
    assert "<-loopback>" not in app.NO_NETWORK and "<local>" not in app.NO_NETWORK
    for host in bypass:                           # no wildcard that a stranger's page could live under
        assert re.fullmatch(r"(i\.ytimg\.com|yt\d\.(ggpht|googleusercontent)\.com)", host), host
    # the hosts the page itself shows pictures from are all among them
    page = "".join(p.read_text(encoding="utf-8") for p in WEB.glob("*.js"))
    assert "https://i.ytimg.com/vi/" in page
    from studia import videos

    assert r'r"https://yt\d\.(?:ggpht|googleusercontent)\.com/"' in Path(videos.__file__).read_text(encoding="utf-8")


def test_a_page_from_the_network_is_never_fetched(monkeypatch):
    core = types.ModuleType("Microsoft.Web.WebView2.Core")
    core.CoreWebView2WebResourceContext = types.SimpleNamespace(Document="Document", Image="Image")
    core.CoreWebView2WebResourceRequestSourceKinds = types.SimpleNamespace(All="All")
    monkeypatch.setitem(sys.modules, "Microsoft.Web.WebView2.Core", core)
    made = []
    sender = types.SimpleNamespace(Environment=types.SimpleNamespace(
        CreateWebResourceResponse=lambda *a: made.append(a) or ("blocked", a)))

    def ask(uri, ctx="Document"):
        args = types.SimpleNamespace(ResourceContext=ctx, Request=types.SimpleNamespace(Uri=uri), Response=None)
        app._on_page_request(sender, args)
        return args.Response

    for page in ("https://example.com/?d=x", "http://127.0.0.1:8000/", "https://i.ytimg.com/vi/x/a.jpg?d=x", "ws://x/"):
        assert ask(page) == ("blocked", (None, 403, "Blocked", "")), page
    for ok in ("file:///C:/app/web/index.html", "about:srcdoc", "about:blank", "data:text/html,x", "blob:null/1"):
        assert ask(ok) is None, ok
    assert ask("https://i.ytimg.com/vi/x/mqdefault.jpg", "Image") is None        # the page's thumbnails load
    assert app.page_request_allowed("FILE:///x") and not app.page_request_allowed("") and not app.page_request_allowed(None)

    class Broken:                                  # unreadable: left alone (NO_NETWORK still holds), no crash
        ResourceContext = "Document"

        @property
        def Request(self):                         # noqa: N802 - .NET's name
            raise RuntimeError("gone")

    app._on_page_request(sender, Broken())
    # hooked with the overload that sees a frame's request too (with its source kinds), for documents only
    calls = []
    hooked = types.SimpleNamespace(AddWebResourceRequestedFilter=lambda *a: calls.append(a), WebResourceRequested=Event())
    app._hook_page_requests(hooked)
    assert calls == [("*", "Document", "All")] and hooked.WebResourceRequested.handlers == [app._on_page_request]


# ------------------------------------------------------------------ the window: a frame opens only its own document
def test_a_frame_may_open_only_its_own_document():
    for ok in ("about:srcdoc", "about:blank", "ABOUT:SRCDOC", " about:srcdoc ", "about:srcdoc#part2"):
        assert app.frame_navigation_allowed(ok), ok
    for bad in ("https://example.com/", "http://127.0.0.1:8080/", "file:///C:/Users/x/secret.txt", "data:text/html,<b>",
                "javascript:alert(1)", "blob:null/1234", "about:srcdoc?x", "about:blankx", "ftp://x/", "", None):
        assert not app.frame_navigation_allowed(bad), bad


def test_a_frame_s_navigation_elsewhere_is_cancelled_and_one_unread_too():
    asks = [types.SimpleNamespace(Uri=u, Cancel=False) for u in ("about:srcdoc", "https://example.com/x", "data:,x")]
    for a in asks:
        app._on_frame_navigation(None, a)
    assert [a.Cancel for a in asks] == [False, True, True]

    class Broken:                                  # its address can't be read: stopped all the same
        Cancel = False

        @property
        def Uri(self):                             # noqa: N802 - .NET's name
            raise RuntimeError("gone")

    b = Broken()
    app._on_frame_navigation(None, b)
    assert b.Cancel is True


class Event:                                      # a .NET event: handlers are added with +=
    def __init__(self):
        self.handlers = []

    def __iadd__(self, f):
        self.handlers.append(f)
        return self


def test_frames_made_inside_a_drawing_never_navigate():
    """A drawing's frame (made by the page) gets FrameCreated hooked; a frame made inside it gets every navigation
    cancelled, so it never has a document (a srcdoc frame there would run past the CSP, with WebRTC)."""
    drawing = types.SimpleNamespace(FrameCreated=Event())
    app._on_frame(None, types.SimpleNamespace(Frame=drawing))
    assert drawing.FrameCreated.handlers == [app._on_nested_frame]
    inner = types.SimpleNamespace(NavigationStarting=Event())
    app._on_nested_frame(drawing, types.SimpleNamespace(Frame=inner))
    assert inner.NavigationStarting.handlers == [app._cancel_navigation]
    nav = types.SimpleNamespace(Uri="about:srcdoc", Cancel=False)
    app._cancel_navigation(inner, nav)
    assert nav.Cancel is True
    app._on_frame(None, types.SimpleNamespace(Frame=types.SimpleNamespace()))     # an older WebView2: said, no crash


def _window(monkeypatch, env_before=None):
    """A fake pywebview whose WebView2 starts: (EdgeChrome, what its own on_webview_ready saw, the env at start)."""
    seen = {}

    class EdgeChrome:
        def on_webview_ready(self, sender, args):      # pywebview's own: it loads the page
            core = sender.CoreWebView2
            seen["hooked_first"] = (core.FrameNavigationStarting.handlers == [app._on_frame_navigation]
                                    and core.WebResourceRequested.handlers == [app._on_page_request])
            seen["guarded"] = drawing.guarded()

    edge = types.ModuleType("webview.platforms.edgechromium")
    edge.EdgeChrome = EdgeChrome
    monkeypatch.setitem(sys.modules, "webview.platforms.edgechromium", edge)
    core = types.ModuleType("Microsoft.Web.WebView2.Core")
    core.CoreWebView2WebResourceContext = types.SimpleNamespace(Document="Document")
    core.CoreWebView2WebResourceRequestSourceKinds = types.SimpleNamespace(All="All")
    monkeypatch.setitem(sys.modules, "Microsoft.Web.WebView2.Core", core)
    monkeypatch.setattr(drawing, "_guarded", False)
    if env_before is None:
        monkeypatch.delenv(app.WEBVIEW2_ARGS, raising=False)
    else:
        monkeypatch.setenv(app.WEBVIEW2_ARGS, env_before)
    at_start = {}
    fake = types.SimpleNamespace(initialize=lambda *a, **k: at_start.update(env=os.environ.get(app.WEBVIEW2_ARGS)))
    app._answer_permissions(fake)
    fake.initialize("edgechromium")
    return EdgeChrome, seen, at_start


def _core(**broken):
    core = types.SimpleNamespace(PermissionRequested=Event(), FrameNavigationStarting=Event(), FrameCreated=Event(),
                                 WebResourceRequested=Event(), filters=[])
    core.AddWebResourceRequestedFilter = lambda *a: core.filters.append(a)
    for k in broken:
        delattr(core, k)
    return core


def test_the_window_starts_off_the_network_and_hooks_its_guards_before_the_page_loads(monkeypatch):
    EdgeChrome, seen, at_start = _window(monkeypatch)
    assert at_start["env"] == app.NO_NETWORK                       # WebView2 starts with it
    core = _core()
    EdgeChrome().on_webview_ready(types.SimpleNamespace(CoreWebView2=core), types.SimpleNamespace(IsSuccess=True))
    assert seen == {"hooked_first": True, "guarded": True}       # before pywebview's part, which loads the page
    assert core.FrameNavigationStarting.handlers == [app._on_frame_navigation]
    assert core.FrameCreated.handlers == [app._on_frame]
    assert core.PermissionRequested.handlers == [app._on_permission]
    assert core.filters == [("*", "Document", "All")]
    assert app.WEBVIEW2_ARGS not in os.environ                    # the programs the app starts later don't get it
    assert drawing.guarded() is True


def test_the_student_s_own_webview2_arguments_are_kept(monkeypatch):
    EdgeChrome, seen, at_start = _window(monkeypatch, env_before="--lang=tr")
    assert at_start["env"] == "--lang=tr " + app.NO_NETWORK
    EdgeChrome().on_webview_ready(types.SimpleNamespace(CoreWebView2=_core()), types.SimpleNamespace(IsSuccess=True))
    assert os.environ[app.WEBVIEW2_ARGS] == "--lang=tr"


def test_without_its_guards_the_window_shows_no_drawings(monkeypatch):
    """An older WebView2 without one of the events: the page shows drawings as code (get_bootstrap's "draw")."""
    EdgeChrome, seen, _ = _window(monkeypatch)
    EdgeChrome().on_webview_ready(types.SimpleNamespace(CoreWebView2=_core(FrameCreated=True)),
                                  types.SimpleNamespace(IsSuccess=True))
    assert seen["guarded"] is False and drawing.guarded() is False
    EdgeChrome, seen, _ = _window(monkeypatch)
    EdgeChrome().on_webview_ready(types.SimpleNamespace(CoreWebView2=_core()), types.SimpleNamespace(IsSuccess=False))
    assert drawing.guarded() is False


def test_the_page_is_told_whether_it_may_show_drawings():
    from studia import api

    src = Path(api.__file__).read_text(encoding="utf-8")
    assert '"draw": drawing.guarded()' in src


# ------------------------------------------------------------------ exports keep the code
def test_an_exported_chat_keeps_a_drawing_as_its_code(env):  # noqa: F811
    chat = env.svc.create("c", [DAY1])
    env.lib.add_chat_message(chat["id"], "user", "Draw the circuit")
    env.lib.add_chat_message(chat["id"], "assistant", ANSWER, usage={"provider": "claude"})
    md = env.svc.export(chat["id"]).read_text(encoding="utf-8")
    assert f"```svg\n{SVG}\n```" in md
    blocks = D.Markdown(ANSWER).blocks()               # Word, PDF and text: a code block with the code as written
    assert any(isinstance(b, D.Code) and b.text == SVG for b in blocks)
    page = D.to_html(D.Doc("Chat", blocks=[D.Markdown(ANSWER)]))
    assert "<svg viewBox" not in page and "&lt;svg viewBox=" in page   # in the PDF's page: shown as text, never drawn
