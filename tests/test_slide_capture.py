"""Slides captured from Panopto's screen recording: a slide shown for only one keyframe is kept when it stays on screen,
and a slide whose next step only adds to it is kept once, complete. The frames in data/slide_thumbs.npz are the app's
own thumbnails of real lectures (an EEE 215 slide before and after its worked solution appears, two different
slides, and a MATH 240 page scrolled while being written on)."""

import sys
import types
from pathlib import Path

import numpy as np
import pytest

from studia import slides
from studia.hls import Segment

FRAMES = np.load(Path(__file__).parent / "data" / "slide_thumbs.npz")
MADE = {}                                                  # frames made in a test, by name


def _f(name):
    return (MADE[name] if name in MADE else FRAMES[name]).astype(np.int16)


def _dark_screens():
    player = np.full((108, 192), 12, dtype=np.uint8)        # a black video player with a grey control bar
    player[96:104, 8:184] = 70
    header = np.full((108, 192), 20, dtype=np.uint8)        # a dark section slide, its white title on the light
    light = FRAMES["build_a"] > 200                         # slide's background (nothing gets brighter there)
    header[40:60, 30:160] = np.where(light[40:60, 30:160], 255, 20)
    return {"dark_player": player, "dark_header": header}


def test_a_slide_that_only_gains_writing_counts_as_added():
    assert slides.added_only(_f("build_a"), _f("build_b"))                # the solution written under the circuit
    assert slides.changed_fraction(_f("build_a"), _f("build_b")) > 0.06    # (a change the sampler does notice)
    assert not slides.added_only(_f("build_b"), _f("build_a"))             # rubbed out: not the same thing
    assert not slides.added_only(_f("other_a"), _f("other_b"))             # the next slide
    assert not slides.added_only(_f("ink_a"), _f("ink_b"))                 # scrolled while writing: both are kept


def _run(monkeypatch, tmp_path, shown, held=None, real=False, min_slide_s=12.0, offset=0.0, spans=()):
    """extract_slides over 9-second segments whose keyframes are ``shown`` (ints, or names of real frames);
    ``held``: what each segment shows 5 s in (segment index -> frame)."""
    monkeypatch.setattr(slides, "media_playlist", lambda s, u, prefer: types.SimpleNamespace(text=u, url=u))
    monkeypatch.setattr(slides, "parse_playlist", lambda text, url: (("init", 0, 0), [
        Segment(i * 9.0, 9.0, str(i), 0, 10) for i in range(len(shown))]))
    monkeypatch.setattr(slides, "find_avcc", lambda b: b"avcc")
    def fetch(session, seg, avcc):
        if shown[int(seg.url)] is None:                           # None: the request fails
            raise ConnectionError("no connection")
        return shown[int(seg.url)]
    monkeypatch.setattr(slides, "_fetch_keyframe", fetch)
    asked = []

    def after(session, seg, init, s):
        asked.append(int(seg.url))
        return (held or {}).get(int(seg.url))
    monkeypatch.setattr(slides, "_frame_after", after)
    if real:
        monkeypatch.setattr(slides, "thumb", lambda f: _f(f))
        monkeypatch.setattr(slides, "big", lambda f: _f(f))
    else:
        monkeypatch.setattr(slides, "thumb", lambda f: np.full((4, 4), f, dtype=np.float32))
        monkeypatch.setattr(slides, "big", lambda f: np.full((4, 4), f, dtype=np.int16))
        monkeypatch.setattr(slides, "changed_fraction", lambda a, b: float(abs(a - b).mean() > 0))
        monkeypatch.setattr(slides, "same_picture", lambda a, b, ai=None, bi=None: bool((a == b).all()))
        monkeypatch.setattr(slides, "is_blank", lambda t: False)
        monkeypatch.setattr(slides, "added_only", lambda a, b: False)
    monkeypatch.setattr(slides, "save_jpeg", lambda frame, path, max_width=1600: path.write_bytes(str(frame).encode()))
    session = types.SimpleNamespace(get=lambda url: types.SimpleNamespace(content=b""))
    out = slides.extract_slides(session, "m3u8", tmp_path, "slides/x", "s", offset, min_slide_s=min_slide_s,
                                spans=spans)
    return out, asked


def test_a_slide_seen_in_one_keyframe_is_kept_when_it_stays_on_screen(tmp_path, monkeypatch):
    # slide 2 is in one keyframe only (27 s); 5 s later it is still there: a real slide, not a moment of scrolling
    out, asked = _run(monkeypatch, tmp_path, [1, 1, 1, 2, 3, 3, 3], held={3: 2})
    assert [(s.index, s.t) for s in out] == [(1, 0.0), (2, 27.0), (3, 36.0)]
    assert asked == [3]                                       # only that segment was fetched whole
    assert (tmp_path / "s-02.jpg").read_bytes() == b"2"


def test_a_passing_frame_is_not_kept(tmp_path, monkeypatch):
    # 5 s later the screen already shows something else (flicking through, scrolling): as before, it is passed over
    out, asked = _run(monkeypatch, tmp_path, [1, 1, 1, 2, 3, 3, 3], held={3: 3})
    assert [(s.index, s.t) for s in out] == [(1, 0.0), (2, 27.0)]
    assert (tmp_path / "s-02.jpg").read_bytes() == b"3"       # the slide that followed, from 27 s
    # the recording's first moments (the recorder being set up) are never checked
    (tmp_path / "b").mkdir()
    out, asked = _run(monkeypatch, tmp_path / "b", [9, 1, 1, 1], held={0: 9})
    assert asked == [] and [s.index for s in out] == [1]


def test_a_slide_and_its_written_out_version_make_one_picture(tmp_path, monkeypatch):
    shown = ["other_a"] * 3 + ["build_a"] * 3 + ["build_b"] * 3
    out, _ = _run(monkeypatch, tmp_path, shown, real=True)
    assert [(s.index, s.t) for s in out] == [(1, 0.0), (2, 27.0), (2, 54.0)]     # the two stretches share slide 2
    # (the pictures only: the test's app folder, tmp_path / "home", can be made meanwhile by another test's thread)
    assert sorted(p.name for p in tmp_path.glob("*.jpg")) == ["s-01.jpg", "s-02.jpg"]
    assert (tmp_path / "s-02.jpg").read_bytes() == b"build_b"                    # the complete one


def test_a_darker_screen_after_a_light_slide_keeps_the_slide(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "MADE", _dark_screens())
    for name in MADE:
        assert not slides.is_blank(_f(name))
        assert not slides.added_only(_f("build_a"), _f(name))     # nothing got brighter, but the slide is gone
    shown = ["build_a"] * 3 + ["dark_player"] * 3 + ["dark_header"] * 3
    out, _ = _run(monkeypatch, tmp_path, shown, real=True)
    # (the dark title only adds light writing to the dark player: one picture, the later one)
    assert [(s.index, s.t) for s in out] == [(1, 0.0), (2, 27.0), (2, 54.0)]
    assert (tmp_path / "s-01.jpg").read_bytes() == b"build_a"                    # the light slide's own picture
    assert (tmp_path / "s-02.jpg").read_bytes() == b"dark_header"


@pytest.mark.parametrize("name", ["build_a", "other_a", "ink_a"])
def test_real_slides_are_not_blank(name):
    assert not slides.is_blank(_f(name))


def test_a_capture_that_loses_its_connection_is_incomplete(tmp_path, monkeypatch):
    # the connection drops after slide 2: the slides so far come with the error, so they are kept but not final
    with pytest.raises(slides.Incomplete) as err:
        _run(monkeypatch, tmp_path, [1, 1, 2, 2] + [None] * 6, min_slide_s=1)
    assert [s.index for s in err.value.slides] == [1, 2]
    with pytest.raises(slides.Incomplete):                       # no slide at all: the same
        _run(monkeypatch, tmp_path, [None] * 12)
    out, _ = _run(monkeypatch, tmp_path, [1, None, 1, 1, 2, 2, 2, 2, 2, 2, 2], min_slide_s=1)
    assert [s.index for s in out] == [1, 2]                      # one frame missing now and then: complete


def test_a_part_cut_out_of_the_recording_is_left_out_of_its_slides(tmp_path, monkeypatch):
    # 36-54 s of the screen video is cut out of the recording (Panopto's editor, or the recorder paused: 9 is its
    # "Recording paused" screen): that part's slide is not kept and slide 3 comes right after slide 2's text
    spans = ((0.0, 36.0, 0.3), (54.0, 72.0, 36.3))
    out, _ = _run(monkeypatch, tmp_path, [1, 1, 2, 2, 9, 9, 3, 3], min_slide_s=1, offset=0.3, spans=spans)
    assert [(s.index, s.t, s.end) for s in out] == [(1, 0.3, 18.3), (2, 18.3, 36.3), (3, 36.3, 54.3)]
    assert sorted(p.name for p in tmp_path.glob("*.jpg")) == ["s-01.jpg", "s-02.jpg", "s-03.jpg"]
    assert (tmp_path / "s-03.jpg").read_bytes() == b"3"
    out, _ = _run(monkeypatch, tmp_path, [1, 1, 2, 2], min_slide_s=1, offset=0.3)   # none: timed as before
    assert [(s.index, s.t) for s in out] == [(1, 0.3), (2, 18.3)]
    assert _run(monkeypatch, tmp_path, [1, 1], spans=((100.0, 200.0, 0.0),))[0] == []    # all of it cut out

def test_pictures_are_resized_on_one_thread():
    """Every resize asks for one thread (threads=PICTURE_THREADS, or 1 in the tests): left to itself, PyAV has FFmpeg
    start a set of threads, one per core, whenever the size or format changes, and a test run once never came back
    from such a call (saving a chat's photo as a JPEG). to_ndarray, to_image and to_rgb resize too when given sizes
    or a format."""
    import ast

    assert slides.PICTURE_THREADS == 1
    resizing = {"reformat", "to_image", "to_rgb", "to_ndarray"}
    calls = []
    for root in (Path(slides.__file__).parent, Path(__file__).parent):
        for p in sorted(root.rglob("*.py")):
            for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr in resizing):
                    continue
                kw = {k.arg: k.value for k in node.keywords}
                if node.func.attr == "to_ndarray" and not set(kw) - {"channel_last"}:
                    continue                                       # no resize: the picture as it is
                if node.func.attr == "reformat" and not (node.args or kw):
                    continue                                       # (some other object's reformat)
                v = kw.get("threads")
                one = (isinstance(v, ast.Name) and v.id == "PICTURE_THREADS") or (isinstance(v, ast.Constant)
                                                                                   and v.value == 1)
                calls.append((p.name, node.lineno, one))
    assert len(calls) >= 8                                         # slides (3), ocr, chatfiles, the tests' (3)
    assert [c for c in calls if not c[2]] == []


def test_a_picture_is_resized_and_saved_on_one_thread(tmp_path, monkeypatch):
    import av

    real, threads = av.open, []

    class Out:                                                     # the JPEG being written, as save_jpeg sees it
        def __init__(self, c):
            self.c, self.streams = c, []

        def __enter__(self):
            self.c.__enter__()
            return self

        def __exit__(self, *a):
            return self.c.__exit__(*a)

        def add_stream(self, *a, **k):
            self.streams.append(self.c.add_stream(*a, **k))
            return self.streams[-1]

        def mux(self, packet):                                     # the encoder is open by now
            threads.extend(s.codec_context.thread_count for s in self.streams)
            return self.c.mux(packet)

    monkeypatch.setattr(av, "open", lambda *a, **k: Out(real(*a, **k)) if k.get("mode") == "w" else real(*a, **k))
    frame = av.VideoFrame.from_ndarray(np.full((900, 1800, 3), 200, dtype=np.uint8), format="rgb24")
    assert slides.thumb(frame).shape == (108, 192) and slides.big(frame).shape == (192, 384)
    slides.save_jpeg(frame, tmp_path / "s.jpg", max_width=1600)
    assert threads and set(threads) == {1}                         # not one per core
    with real(str(tmp_path / "s.jpg")) as c:
        f = next(c.decode(video=0))
    assert (f.width, f.height) == (1600, 800)
