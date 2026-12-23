"""CUDA out-of-memory backoff: batches are split until they fit, results stay in order, and an error the next call on
the card meets right after (the half batch's, or with one passage the next call's) is said as the out-of-memory error
it is."""

import types

import numpy as np
import pytest

from studia import jobs
from studia.engine import Engine
from studia.engine.core import SR, DecodeOptions, Decoded, Unit


class FakeDecoder:
    def __init__(self, max_batch):
        self.max_batch = max_batch
        self.calls = []

    def features(self, audio, batch):
        return np.zeros((len(batch), 1), dtype=np.float32)

    def encode(self, feats):
        return len(feats)

    def generate(self, enc, batch, langs, opts):
        self.calls.append(len(batch))
        if len(batch) > self.max_batch:
            raise RuntimeError("CUDA failed with error out of memory")
        return [Decoded(l, f"unit {u.start // SR} {l}", -0.1, 0.0, 1.0, 5) for u, l in zip(batch, langs)]


def test_out_of_memory_halves_the_batch_and_keeps_order():
    e = Engine("large-v3")
    e._decoder = FakeDecoder(max_batch=2)
    units = [Unit(i * SR, (i + 1) * SR) for i in range(5)]
    passes = e._encode_generate(np.zeros(5 * SR, dtype=np.float32), units, [["en"] * 5, ["tr"] * 5], DecodeOptions())
    assert [d.text for d in passes[0]] == [f"unit {i} en" for i in range(5)]
    assert [d.text for d in passes[1]] == [f"unit {i} tr" for i in range(5)]
    assert 0 < e._oom_batch <= 2


def test_other_runtime_errors_are_not_swallowed():
    class Broken(FakeDecoder):
        def generate(self, *a):
            raise RuntimeError("something else")

    e = Engine("large-v3-turbo")
    e._decoder = Broken(8)
    try:
        e._encode_generate(np.zeros(SR, dtype=np.float32), [Unit(0, SR)], [["en"]], DecodeOptions())
    except RuntimeError as exc:
        assert "something else" in str(exc)
    else:
        raise AssertionError("expected RuntimeError")


ORDINAL = "parallel_for failed: cudaErrorInvalidDevice: invalid device ordinal"
FULL = "CUDA failed with error out of memory"


class LeftBehind(FakeDecoder):
    """23 Dec 2026, the owner's RTX 4070 Laptop with Blender and an emulator on it: a batch ran out of memory, and the
    half batch tried right after failed with what that left behind (the card worked on afterwards)."""

    def __init__(self, max_batch, after=ORDINAL):
        super().__init__(max_batch)
        self.after, self.full = after, False

    def generate(self, enc, batch, langs, opts):
        if self.full:
            raise RuntimeError(self.after)
        try:
            return super().generate(enc, batch, langs, opts)
        except RuntimeError:
            self.full = True
            raise


@pytest.mark.parametrize("device", ["cuda", "cpu", "mps"])
def test_an_error_right_after_running_out_of_memory_is_said_as_out_of_memory_on_the_card(device):
    """It failed two lectures with CUDA's raw text ("parallel_for failed: … invalid device ordinal."), which jobs.py
    didn't know: no fresh model, no plain words. On the graphics card it is the out-of-memory error now; a Mac's GPU
    and the processor keep their own errors."""
    e = Engine("large-v3")
    e._device, e._decoder = device, LeftBehind(max_batch=2)
    units = [Unit(i * SR, (i + 1) * SR) for i in range(4)]
    with pytest.raises(RuntimeError) as got:
        e._encode_generate(np.zeros(4 * SR, dtype=np.float32), units, [["en"] * 4], DecodeOptions())
    if device != "cuda":
        assert str(got.value) == ORDINAL
        return
    assert str(got.value) == f"{FULL} (then: {ORDINAL})" and str(got.value.__cause__) == ORDINAL
    _said_as_out_of_memory(got.value)


def _said_as_out_of_memory(exc):
    card = types.SimpleNamespace(device="cuda")              # what jobs.py does with it: a fresh model, plain words
    assert jobs._card_stopped(card, exc) and jobs._out_of_memory(exc)
    assert jobs._card_stopped_text(exc).startswith("The graphics card ran out of memory")


class Scripted(FakeDecoder):
    """Each call fails with the next of ``errors`` (None: it works)."""

    def __init__(self, errors):
        super().__init__(max_batch=99)
        self.errors = list(errors)

    def generate(self, enc, batch, langs, opts):
        error = self.errors.pop(0) if self.errors else None
        if error:
            raise RuntimeError(error)
        return super().generate(enc, batch, langs, opts)


@pytest.mark.parametrize("device", ["cuda", "cpu"])
def test_the_call_after_running_out_of_memory_with_one_passage_is_said_as_out_of_memory_too(device):
    """With one passage there is no half batch to meet what running out of memory left behind: the next call does,
    wherever it is (the second listen after the retries, or the next lecture's first batch after a second listen
    that stopped). On the card it is the out-of-memory error until a call works again; the processor keeps its own."""
    e = Engine("large-v3")
    e._device, e._decoder = device, Scripted([FULL, ORDINAL, None, ORDINAL])

    def one():
        return e._encode_generate(np.zeros(SR, dtype=np.float32), [Unit(0, SR)], [["en"]], DecodeOptions())

    with pytest.raises(RuntimeError, match="out of memory$"):
        one()                                                # (one passage: no smaller batch to try)
    with pytest.raises(RuntimeError) as got:
        one()
    if device == "cuda":
        assert str(got.value) == f"{FULL} (then: {ORDINAL})" and str(got.value.__cause__) == ORDINAL
        _said_as_out_of_memory(got.value)
    else:
        assert str(got.value) == ORDINAL
    assert one()[0][0].text == "unit 0 en"                   # the call after it works
    with pytest.raises(RuntimeError) as got:
        one()                                                # and after that the card's errors are its own again
    assert str(got.value) == ORDINAL


def test_a_fresh_model_forgets_that_the_card_was_full():
    e = Engine("large-v3")
    e._device, e._decoder = "cuda", Scripted([FULL])
    with pytest.raises(RuntimeError):
        e._encode_generate(np.zeros(SR, dtype=np.float32), [Unit(0, SR)], [["en"]], DecodeOptions())
    assert e._card_full == FULL
    e.unload()
    assert e._card_full == ""


def test_running_out_of_memory_again_in_the_half_batch_stays_that_error():
    e = Engine("large-v3")
    e._device = "cuda"
    e._decoder = LeftBehind(max_batch=2, after="CUDA failed with error out of memory (again)")
    units = [Unit(i * SR, (i + 1) * SR) for i in range(4)]
    with pytest.raises(RuntimeError, match=r"\(again\)$"):
        e._encode_generate(np.zeros(4 * SR, dtype=np.float32), units, [["en"] * 4], DecodeOptions())
