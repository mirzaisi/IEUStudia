"""The file and folder pickers ask pywebview with its FileDialog kinds: its old OPEN_DIALOG and FOLDER_DIALOG names log a
warning each time they are read (twice for one pick in 5.0.0's log). An older pywebview without FileDialog gets the
old names."""

import sys
import types

import pytest

from studia.api import Api


class _Webview(types.ModuleType):
    def __init__(self, new: bool) -> None:
        super().__init__("webview")
        self.read = []
        if new:
            self.FileDialog = types.SimpleNamespace(OPEN=10, FOLDER=20, SAVE=30)

    def __getattr__(self, name):                         # (only the old names are missing as attributes)
        if name in ("OPEN_DIALOG", "FOLDER_DIALOG"):
            self.read.append(name)
            return {"OPEN_DIALOG": 10, "FOLDER_DIALOG": 20}[name]
        raise AttributeError(name)


def _api(asked):
    window = types.SimpleNamespace(create_file_dialog=lambda kind, **kw: asked.append(kind) or [])
    return types.SimpleNamespace(_window=window, _s=types.SimpleNamespace(
        jobs=types.SimpleNamespace(enqueue_local=lambda p: None), settings=types.SimpleNamespace(output_dir="")))


@pytest.mark.parametrize("new", [True, False])
def test_the_pickers_use_pywebviews_dialog_kinds(monkeypatch, new):
    fake = _Webview(new)
    monkeypatch.setitem(sys.modules, "webview", fake)
    asked = []
    assert Api.transcribe_local_file(_api(asked))["ok"] and Api.pick_folder(_api(asked))["ok"]
    assert asked == [10, 20]
    assert fake.read == ([] if new else ["OPEN_DIALOG", "FOLDER_DIALOG"])
