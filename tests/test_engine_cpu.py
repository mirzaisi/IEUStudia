"""Low-end PCs: no retries of passages that end up [unclear] anyway, transcription on the processor makes way for the
offline AI, and a PC with little memory keeps one decoded lecture. A graphics card that runs out of memory in the
second listen or the retries keeps the lecture's main pass."""

import logging
import threading
import time

import numpy as np
import pytest

from studia.engine import Engine
from studia.engine import core
from studia.engine import transcriber as tr
from studia.engine.core import SR, DecodeOptions, Decoded, Unit


class FakeDecoder:
    def __init__(self, results):
        self.results = results          # lang -> Decoded per unit index
        self.encoded = []

    def features(self, audio, batch):
        return [u.start for u in batch]

    def encode(self, feats):
        self.encoded.append(list(feats))
        return feats

    def generate(self, enc, batch, langs, opts):
        return [self.results[lang][u.start // SR] for u, lang in zip(batch, langs)]


def _d(lang, text, lp, cr=1.3):
    return Decoded(lang, text, lp, 0.0, cr, 8)


def test_a_passage_that_ends_up_unclear_is_not_decoded_again():
    # 0: clear English; 1: makes no sense in either language (becomes [unclear]); 2: a confident repetition loop
    loop = "go on go on go on go on go on go on go on go on go on go on go on go on"
    res = {"en": [_d("en", "So the pivot is here.", -0.2), _d("en", "We are going to look at the thing here now.", -1.2),
                  _d("en", loop, -0.3, cr=2.6)],
           "tr": [_d("tr", "Pivot burada.", -0.9), _d("tr", "Şimdi burada şuna bakacağız arkadaşlar tamam mı.", -1.3),
                  _d("tr", "Devam devam.", -1.4)]}
    e = Engine("small")
    e._device = "cpu"
    e._decoder = FakeDecoder(res)
    units = [Unit(k * SR, k * SR + 5 * SR) for k in range(3)]
    chosen, best = e._decode_units(np.zeros(10 * SR, dtype=np.float32), units, lambda *a: None, None)
    again = e._decoder.encoded[1:]                              # encoder passes after the first batch: the retries
    # the hopeless passage is not retried at two temperatures: since 18 Dec it is listened to again once (without the
    # prompt, _relisten), and what was understood stays as a marked guess
    assert again and sum(1 * SR in r for r in again) == 1 and chosen[1].unsure
    assert sum(2 * SR in r for r in again) == 2                 # the loop is retried at both temperatures
    assert best[1] < tr.MIN_CONF and chosen[0].text == "So the pivot is here."


def test_transcription_on_the_processor_waits_while_the_offline_ai_writes(monkeypatch):
    from studia.cancel import Cancelled

    monkeypatch.setattr(tr, "detect_gpu", lambda *a, **k: {"vram_mb": 8000})
    res = {"en": [_d("en", "One.", -0.2), None, _d("en", "Two.", -0.2)],
           "tr": [_d("tr", "Bir.", -0.9), None, _d("tr", "İki.", -0.9)]}
    units = [Unit(0, SR), Unit(2 * SR, 3 * SR)]
    audio = np.zeros(4 * SR, dtype=np.float32)
    released, details = threading.Event(), []

    def ai():
        with core.processor_for_ai():
            released.wait(5)

    def run(device, cancel=None, release_after=None):
        e = Engine("small")
        e._device = device
        e._decoder = FakeDecoder(res)
        writer = threading.Thread(target=ai)
        writer.start()
        while not core.ai_writing():
            time.sleep(0.01)
        if release_after:                                           # the AI is done writing after this long
            threading.Timer(release_after, released.set).start()
        started = time.monotonic()
        try:
            e._decode_units(audio, units, lambda stage, frac, detail: details.append(detail), cancel)
            return time.monotonic() - started
        finally:
            released.set()
            writer.join()
            released.clear()

    assert run("cpu", release_after=0.5) >= 0.45                    # the first batch waited until the AI was done
    assert details[0] == "Waiting while the offline AI writes" and not core.ai_writing()
    details.clear()
    run("cuda")
    assert details and "Waiting while the offline AI writes" not in details      # on the GPU it doesn't wait
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    try:
        run("cpu", stop)
        raise AssertionError("cancel should work while it waits")
    except Cancelled:
        pass


def test_retries_on_the_processor_wait_while_the_offline_ai_writes_too():
    # a confident repetition loop: tried again at two temperatures, one encoder pass each
    loop = "go on go on go on go on go on go on go on go on go on go on go on go on"
    res = {"en": [_d("en", loop, -0.3, cr=2.6)]}
    released = threading.Event()

    def ai():
        with core.processor_for_ai():
            released.wait(5)

    def run(device, release_after=None):
        e = Engine("small")
        e._device = device
        e._decoder = dec = FakeDecoder(res)
        encode, writing, details = dec.encode, [], []
        dec.encode = lambda feats: writing.append(core.ai_writing()) or encode(feats)
        writer = threading.Thread(target=ai)
        writer.start()
        while not core.ai_writing():
            time.sleep(0.01)
        if release_after:                                           # the AI is done writing after this long
            threading.Timer(release_after, released.set).start()
        started = time.monotonic()
        try:
            e._retry_bad(np.zeros(6 * SR, dtype=np.float32), [Unit(0, 5 * SR)], [res["en"][0]],
                         DecodeOptions(batch_size=4), None, lambda stage, frac, detail: details.append(detail), [0.9])
            return time.monotonic() - started, writing, details
        finally:
            released.set()
            writer.join()
            released.clear()

    took, writing, details = run("cpu", release_after=0.5)
    assert took >= 0.45 and writing == [False, False]             # no retry ran while the AI wrote
    assert details == ["Waiting while the offline AI writes"] + ["Checking 1 unclear passage again"] * 2
    took, writing, details = run("cuda")
    assert writing == [True, True] and "Waiting while the offline AI writes" not in details   # the GPU doesn't wait


def test_the_offline_ai_keeps_the_processor_between_the_parts_it_condenses(monkeypatch):
    from studia import local_llm

    def generate(msgs, key, max_tokens=900, on_text=None, cancel=None):
        with core.processor_for_ai():                     # as generate() does on the processor
            return {"text": "notes", "usage": {"input_tokens": 1, "output_tokens": 1}}

    monkeypatch.setattr(local_llm, "generate", generate)
    monkeypatch.setattr(local_llm, "budget", lambda key: 500)
    monkeypatch.setattr(local_llm, "count_tokens", lambda text, key: len(text.split()))
    text = "\n".join(f"[00:{i:02d}] a sentence about the topic of the lecture, number {i}" for i in range(60))
    for device in ("cpu", "cuda"):
        monkeypatch.setattr(local_llm, "device_of", lambda key: device)
        between = []                    # before each part, where a waiting transcription would start a batch
        local_llm.one_shot("S", text, "k", on_text=lambda s: between.append(core.ai_writing()))
        assert len(between) > 2 and between == [device == "cpu"] * len(between) and not core.ai_writing()


def test_a_pc_with_little_memory_keeps_one_decoded_lecture(tmp_path, monkeypatch):
    from studia import jobs
    from studia.config import Settings
    from studia.library import Library

    lib = Library(tmp_path / "lib.db")
    make = lambda: jobs.JobManager(lib, None, lambda: Settings(), lambda s: None, lambda e: None,  # noqa: E731
                                   lambda did: {}, lambda *a: [])
    monkeypatch.setattr(jobs, "_memory_gb", lambda: 3.9)
    assert make()._places == 1
    monkeypatch.setattr(jobs, "_memory_gb", lambda: 7.7)
    assert make()._places == jobs.DECODED_MAX == 2
    monkeypatch.setattr(jobs, "_memory_gb", lambda: 15.7)      # one more: a second lecture on the graphics card
    assert make()._places == 3


# ------------------------------------------------------------------ the graphics card's memory full after the main pass
FULL = "CUDA failed with error out of memory"
UNITS20 = [Unit(k * 6 * SR, k * 6 * SR + 5 * SR) for k in range(20)]
AUDIO20 = np.zeros(120 * SR, dtype=np.float32)


class SecondListen:
    """A lecture of 20 passages whose main pass heard 17-19 as nothing (RELISTEN_SHARE of 20: all three are listened
    to again, _relisten). A second listen hears them clearly: plainly (RelistenOptions at temperature 0) or sampled (a
    little surer). ``fail(kind, k)``: the error the call of that kind ("main", "plain" or "sampled") raises for passage
    ``k``, or None."""

    def __init__(self, fail=lambda kind, k: None):
        self.fail, self.calls = fail, []

    def features(self, audio, batch):
        return [u.start for u in batch]

    def encode(self, feats):
        return feats

    def generate(self, enc, batch, langs, opts):
        relisten = isinstance(opts, core.RelistenOptions)
        kind = ("sampled" if opts.temperature > 0 else "plain") if relisten else "main"
        ks = [u.start // (6 * SR) for u in batch]
        self.calls.append((kind, ks))
        for k in ks:
            error = self.fail(kind, k)
            if error is not None:
                raise error
        if kind == "main":
            return [_d(lang, f"Passage {k} is clear.", -0.2) if k < 17 else _d(lang, "Hmm.", -2.0)
                    for k, lang in zip(ks, langs)]
        return [_d(lang, f"The {kind} listen heard passage {k}.", -0.2 if kind == "sampled" else -0.3)
                for k, lang in zip(ks, langs)]


def _relisten(device, fail):
    """The second listen of SecondListen's lecture after its main pass, one passage at a time."""
    e = Engine("small")
    e._device, e._decoder = device, SecondListen(fail)
    chosen = [_d("en", f"Passage {k} is clear.", -0.2) if k < 17 else _d("en", "Hmm.", -2.0) for k in range(20)]
    best = [0.82 if k < 17 else 0.0 for k in range(20)]
    out = e._relisten(AUDIO20, UNITS20, [[d] for d in chosen], chosen, best, core.DecodeOptions(batch_size=1), None)
    return e, out


@pytest.mark.parametrize("where", ["plain", "sampled"])
def test_the_card_running_out_of_memory_in_the_second_listen_keeps_what_it_heard(caplog, where):
    """23 Dec 2026: the second listen's sampled call ran out of memory (another program used the card) and threw away
    a lecture whose passages were all decoded. Now it only ends the second listen."""
    fail = lambda kind, k: RuntimeError(FULL) if kind == where and k == 18 else None     # noqa: E731
    with caplog.at_level(logging.WARNING, logger="studia"):
        e, out = _relisten("cuda", fail)
    assert [d.text for d in out[:17]] == [f"Passage {k} is clear." for k in range(17)]          # the main pass's
    assert out[17].text == "The sampled listen heard passage 17."            # heard before the card was full
    # the group whose sampled decode failed keeps its plain one; the passages after it stay as they were
    assert out[18].text == ("The plain listen heard passage 18." if where == "sampled" else "Hmm.")
    assert out[19].text == "Hmm." and not [c for c in e._decoder.calls if c[1] == [19]]
    said = [r.getMessage() for r in caplog.records if "while listening again" in r.getMessage()]
    assert len(said) == 1 and f": {2 if where == 'sampled' else 1} of 3 passages were listened to again" in said[0]


def test_a_lecture_whose_second_listen_runs_out_of_memory_is_still_transcribed(monkeypatch, caplog):
    """The whole decode on the graphics card: its main pass, then a second listen whose sampled call can't get the
    card's memory at any batch size."""
    monkeypatch.setattr(tr, "detect_gpu", lambda *a, **k: {"vram_mb": 8000})
    e = Engine("small")
    e._device, e._decoder = "cuda", SecondListen(lambda kind, k: RuntimeError(FULL) if kind == "sampled" else None)
    with caplog.at_level(logging.WARNING, logger="studia"):
        chosen, best = e._decode_units(AUDIO20, UNITS20, lambda *a: None, None)
    assert [d.text for d in chosen] == ([f"Passage {k} is clear." for k in range(17)]
                                        + [f"The plain listen heard passage {k}." for k in (17, 18, 19)])
    assert min(best[17:]) >= tr.RELISTEN_SURE and "3 of 3 passages were listened to again" in caplog.text


ORDINAL = "parallel_for failed: cudaErrorInvalidDevice: invalid device ordinal"


class FullAtTheRetry(SecondListen):
    """SecondListen's lecture with a repetition loop at passage 5 as well: its retry at a temperature (one passage, so
    no smaller batch to try) can't get the card's memory, and the call after it fails with what that left behind (23
    Dec 2026: "parallel_for failed: … invalid device ordinal")."""

    def __init__(self):
        super().__init__()
        self.left = False

    def generate(self, enc, batch, langs, opts):
        ks = [u.start // (6 * SR) for u in batch]
        if self.left:
            self.left = False
            self.calls.append(("after", ks))
            raise RuntimeError(ORDINAL)
        if not isinstance(opts, core.RelistenOptions) and opts.temperature > 0:
            self.calls.append(("retry", ks))
            self.left = True
            raise RuntimeError(FULL)
        out = super().generate(enc, batch, langs, opts)
        return [_d(d.lang, LOOP, -0.3, cr=2.6) if k == 5 and self.calls[-1][0] == "main" else d
                for k, d in zip(ks, out)]


def test_the_card_full_at_the_retries_leaves_the_second_listen_out_and_the_next_lecture_gets_a_fresh_model(
        monkeypatch, caplog):
    """The second listen right after the retries ran out of memory with one passage was the call that met what that
    left behind: CUDA's raw text failed the lecture, with no fresh model. It is left out now (the card is full: it
    would be there too), and the next lecture's first batch that meets it says it as running out of memory, which
    jobs.py knows (a fresh model, plain words)."""
    import types

    from studia import jobs

    monkeypatch.setattr(tr, "detect_gpu", lambda *a, **k: {"vram_mb": 8000})
    e = Engine("small")
    e._device, e._decoder = "cuda", FullAtTheRetry()
    with caplog.at_level(logging.WARNING, logger="studia"):
        chosen, best = e._decode_units(AUDIO20, UNITS20, lambda *a: None, None)
    assert [d.text for d in chosen[:5]] == [f"Passage {k} is clear." for k in range(5)] and chosen[5].text == LOOP
    kinds = [kind for kind, ks in e._decoder.calls]
    assert kinds.count("retry") == 1 and not {"plain", "sampled", "after"} & set(kinds)       # no second listen
    assert "and the second listen is left out" in caplog.text
    with pytest.raises(RuntimeError) as got:                 # the next lecture, on the same model
        e._decode_units(AUDIO20, UNITS20, lambda *a: None, None)
    assert str(got.value) == f"{FULL} (then: {ORDINAL})" and str(got.value.__cause__) == ORDINAL
    assert jobs._card_stopped(types.SimpleNamespace(device="cuda"), got.value)


def test_the_next_lecture_after_a_second_listen_that_ran_out_of_memory_gets_a_fresh_model():
    """A second listen out of memory with one passage keeps the lecture, and the model stays loaded: the next
    lecture's first call met what that left behind, and failed with CUDA's raw text."""
    import types

    from studia import jobs

    e, out = _relisten("cuda", lambda kind, k: RuntimeError(FULL) if kind == "sampled" and k == 18 else None)
    assert out[17].text == "The sampled listen heard passage 17."
    e._decoder.fail = lambda kind, k: RuntimeError(ORDINAL)
    with pytest.raises(RuntimeError) as got:
        e._encode_generate(AUDIO20, UNITS20[:4], [["en"] * 4], DecodeOptions())
    assert str(got.value) == f"{FULL} (then: {ORDINAL})"
    assert jobs._card_stopped(types.SimpleNamespace(device="cuda"), got.value)


@pytest.mark.parametrize("device, error", [("cuda", "other"), ("cuda", "cancelled"), ("cpu", FULL), ("mps", FULL)])
def test_other_errors_in_the_second_listen_still_stop_the_lecture(device, error):
    """A mistake, a cancel, the processor running out of memory and a Mac's GPU (whose MLX errors jobs.py handles)
    are not a full graphics card."""
    from studia.cancel import Cancelled
    from studia.engine import mlx_decoder

    exc = {"other": RuntimeError("something else"), "cancelled": Cancelled()}.get(error) or (
        mlx_decoder.MlxError("out of memory: [METAL] Insufficient Memory") if device == "mps" else RuntimeError(FULL))
    with pytest.raises(type(exc)):
        _relisten(device, lambda kind, k: exc if kind == "plain" and k == 18 else None)


class Retries:
    """Two repetition loops, one in each language (so two groups, English first): a retry at a temperature hears the
    English one clearly; ``turkish`` is what the Turkish one's retry raises."""

    def __init__(self, turkish):
        self.turkish = turkish

    def features(self, audio, batch):
        return [u.start for u in batch]

    def encode(self, feats):
        return feats

    def generate(self, enc, batch, langs, opts):
        if "tr" in langs:
            raise self.turkish
        return [_d(lang, "So we go on with the proof.", -0.2) for lang in langs]


LOOP = "go on go on go on go on go on go on go on go on go on go on go on go on"


def _retry(device, turkish):
    e = Engine("small")
    e._device, e._decoder = device, Retries(turkish)
    chosen = [_d("en", LOOP, -0.3, cr=2.6), _d("tr", LOOP, -0.3, cr=2.6)]
    return e._retry_bad(np.zeros(12 * SR, dtype=np.float32), [Unit(0, 5 * SR), Unit(6 * SR, 11 * SR)], chosen,
                        DecodeOptions(batch_size=4), None, lambda *a: None, [0.9, 0.9])


def test_the_card_running_out_of_memory_while_checking_passages_again_keeps_them(caplog):
    with caplog.at_level(logging.WARNING, logger="studia"):
        out = _retry("cuda", RuntimeError(FULL))
    assert out[0].text == "So we go on with the proof." and out[1].text == LOOP and out[1].lang == "tr"
    assert "ran out of memory while checking passages again" in caplog.text


@pytest.mark.parametrize("device, error", [("cuda", "other"), ("cuda", "cancelled"), ("cpu", FULL)])
def test_other_errors_while_checking_passages_again_still_stop_the_lecture(device, error):
    from studia.cancel import Cancelled

    exc = {"other": RuntimeError("something else"), "cancelled": Cancelled()}.get(error) or RuntimeError(FULL)
    with pytest.raises(type(exc)):
        _retry(device, exc)
