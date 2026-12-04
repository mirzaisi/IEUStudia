"""Whether chat answers may show drawings (web/chatdraw.js): only in a window that keeps them off the network, which
app.py's guards do in WebView2 on Windows (see app.py, NO_NETWORK). Elsewhere (Linux, or a guard that could not be
hooked in) a drawing's code shows as code, and the chat's AI is not told it may draw (chat.may_draw)."""

_guarded = False


def guarded() -> bool:
    """True once the window's guards for drawings are all in (set by app.py when WebView2 has started)."""
    return _guarded


def set_guarded(on: bool) -> None:
    global _guarded
    _guarded = bool(on)
