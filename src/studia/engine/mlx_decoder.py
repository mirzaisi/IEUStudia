"""The speech model on a Mac's graphics processor, through Apple's MLX (the owner, 19 Dec 2026).

CTranslate2 on Apple's GPU ("mps") failed on GitHub's Mac runner: batches of four with beam search stopped with
"IndexError: vector", and the rest came out as broken text at random (92 % of the words wrong in a Turkish lecture).
mlx-whisper 0.4.3 on the same runner wrote correct text at 8.5-10x real time (word error rate 0.6 % in English, 5.7 % in
Turkish). So a Mac with Apple silicon runs Whisper's network in MLX (engine/mlx_model.py, copied from mlx-whisper) and
decodes it here, with core.UnitDecoder's interface: the transcriber's passages, both languages, language choice,
checks for made-up text, checkpoints and progress stay as they are. The weights are mlx-community's (engine/models.py
MLX_FILES), the tokenizer is the CTranslate2 model's tokenizer.json (the same token ids).

What differs from CTranslate2: decoding is greedy (mlx-whisper has no beam search; DecodeOptions.beam_size and patience
are not used), a temperature samples ``best_of`` tries and keeps the likeliest, and a batch's passages are decoded per
language (each language has its own prompt). An error MLX raises comes out as MlxError (a RuntimeError, which the
lecture counts as the Mac's GPU stopping: jobs._card_stopped), with "out of memory" in its words when it was about
memory (a batch is then halved, as on an NVIDIA card). Only MLX's own calls are wrapped so: a mistake in this code (an
IndexError, TypeError, ValueError ...) comes out as it is, not as the GPU's failure.

Memory: Metal reports a GPU out of memory on a thread of its own, where MLX can't raise it, and the whole app stops.
So MLX is held to the GPU's recommended working set (set_limits; MLX's own default is 1.5 times that), a model that
wouldn't fit isn't loaded (load: Maximum accuracy then runs as Fast & accurate, transcriber.Engine._mac_again), a
batch holds only as many passages as fit (MlxWhisper.max_batch, max_rows) and the cache is given back after each
lecture (clear_cache). The sizes are generous estimates from the model's dimensions, not measurements.

Threads: since MLX 0.31.2 an array not computed yet belongs to the thread that made it (another one gets "There is no
Stream(gpu, N) in current thread"). The model loads on one thread, and lectures and study plans decode on others: the
model's arrays and the decoder's own are computed when they are made, and sampling uses a key of its own in each
decode, not MLX's global one.
"""

from __future__ import annotations

import contextlib
import json
import threading
import types
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

import numpy as np

from .core import Decoded, DecodeOptions, Unit, UnitDecoder, compression_ratio

N_FRAMES = 3000                     # a 30-second window's features
_MEMORY = ("insufficient memory", "out of memory", "outofmemory", "malloc", "not enough memory", "failed to allocate")
CACHE_LIMIT = 1 << 30               # MLX keeps at most this much freed GPU memory for reuse (1 GB)
RESERVE = 512 << 20                 # kept free besides the model and a batch (the estimates' margin)
SEED = 0                            # a decode's own sampling key (the same tries for the same passage)


class MlxError(RuntimeError):
    """MLX (Apple's GPU) failed; the words are MLX's own, after "out of memory: " when it was about memory."""


def memory_error(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in _MEMORY)


@contextlib.contextmanager
def _mlx_errors() -> Iterator[None]:
    """MLX's own failures as MlxError: MLX raises RuntimeError for the GPU's (and MemoryError when memory runs out).
    Put only around MLX's calls: any other error (a mistake in this code) comes out as it is."""
    try:
        yield
    except MlxError:
        raise
    except (NotImplementedError, RecursionError):       # (RuntimeErrors of Python's own, not the GPU's)
        raise
    except (RuntimeError, MemoryError) as exc:
        text = str(exc) or exc.__class__.__name__
        memory = isinstance(exc, MemoryError) or memory_error(text)
        raise MlxError(f"out of memory: {text}" if memory and "out of memory" not in text.lower() else text) from exc


def available() -> bool:
    """MLX loads and reaches the GPU through Metal (an Apple silicon Mac with a working install)."""
    try:
        import mlx.core as mx

        return bool(mx.metal.is_available())
    except Exception:  # noqa: BLE001 - not installed, or its library doesn't load
        return False


def version() -> str:
    try:
        import mlx.core as mx

        return str(getattr(mx, "__version__", ""))
    except Exception:  # noqa: BLE001
        return ""


def clear_cache() -> None:
    """Give MLX's cached GPU memory back (after a lecture, a model let go, or a failed load)."""
    try:
        import mlx.core as mx

        (getattr(mx, "clear_cache", None) or mx.metal.clear_cache)()
    except Exception:  # noqa: BLE001 - only memory
        pass


# ---------------------------------------------------------------------- memory
def device_info() -> dict[str, Any]:
    """Metal's facts about the GPU (mx.device_info in MLX 0.32, mx.metal.device_info before); {} when MLX can't say."""
    try:
        import mlx.core as mx

        fn = getattr(mx, "device_info", None)
        if fn is None:
            return dict(mx.metal.device_info())
        try:
            return dict(fn(mx.gpu))
        except TypeError:
            return dict(fn())
    except Exception:  # noqa: BLE001 - no MLX, or no answer: no limits set
        return {}


def gpu_budget() -> int:
    """The bytes the GPU should use at most (Metal's recommended working set); 0 when unknown."""
    try:
        return max(0, int(device_info().get("max_recommended_working_set_size") or 0))
    except (TypeError, ValueError):
        return 0


def set_limits() -> int:
    """MLX held to the GPU's recommended working set (past it Metal itself fails, on its own thread) and its cache to
    CACHE_LIMIT. Returns that budget in bytes (0: unknown, and nothing is set)."""
    budget = gpu_budget()
    if not budget:
        return 0
    import mlx.core as mx

    with _mlx_errors():
        (getattr(mx, "set_memory_limit", None) or mx.metal.set_memory_limit)(budget)
        (getattr(mx, "set_cache_limit", None) or mx.metal.set_cache_limit)(min(CACHE_LIMIT, budget // 8))
    return budget


def encode_bytes(dims: Any) -> int:
    """The GPU memory one passage takes in the encoder (its 30-second window), generously: one layer's attention scores
    at a time in float16 and float32 (the softmax), and its activations."""
    ctx, state = int(dims.n_audio_ctx), int(dims.n_audio_state)
    return int(dims.n_audio_head) * ctx * ctx * 10 + ctx * state * 2 * 16


def decode_bytes(dims: Any) -> int:
    """The GPU memory one decode (a row: a passage, or one of its ``best_of`` tries) takes: its copy of the encoder's
    output, the keys and values of every decoder layer (the audio's and its own text's, at the longest), and a step's
    scores over the vocabulary."""
    ctx, state, layers = int(dims.n_audio_ctx), int(dims.n_text_state), int(dims.n_text_layer)
    return (ctx * int(dims.n_audio_state) * 2 + layers * 2 * (ctx + int(dims.n_text_ctx)) * state * 2
            + int(dims.n_vocab) * 4 * 4)


def _dims(path: Path) -> Any:
    raw = json.loads((Path(path) / "config.json").read_text(encoding="utf-8"))
    keys = ("n_mels", "n_audio_ctx", "n_audio_state", "n_audio_head", "n_audio_layer", "n_vocab", "n_text_ctx",
            "n_text_state", "n_text_head", "n_text_layer")
    return types.SimpleNamespace(**{k: int(raw[k]) for k in keys})


def needs(path: Path) -> int:
    """The bytes the model in ``path`` needs on the GPU to transcribe a passage: its weights (as big as their file:
    float16), one passage's encoding and decoding, and RESERVE. 0 when its files can't tell."""
    p = Path(path)
    try:
        weights = next(f for f in (p / "weights.safetensors", p / "weights.npz") if f.is_file())
        return weights.stat().st_size + encode_bytes(_dims(p)) + decode_bytes(_dims(p)) + RESERVE
    except (StopIteration, OSError, ValueError, KeyError, TypeError):
        return 0                    # (loading it says what is wrong with its files)


class MlxWhisper:
    """A loaded MLX model with what the decoder needs (the Engine's ``whisper``): its network, its tokenizer, its
    features' size and its languages, and how much of the GPU's memory is left for batches (``budget``: the GPU's,
    0 when unknown)."""

    def __init__(self, path: Path, budget: int = 0) -> None:
        import mlx.core as mx
        from faster_whisper.feature_extractor import FeatureExtractor
        from faster_whisper.tokenizer import _LANGUAGE_CODES
        from mlx.utils import tree_flatten
        from tokenizers import Tokenizer

        from .mlx_model import load_model

        self.path = Path(path)
        self.budget = int(budget)
        with _mlx_errors():
            self.model: Any = load_model(self.path, mx.float16)
            # (not parameters, so load_model left them to be computed: made now, in this thread, as everything a
            # decode on another thread reads)
            mx.eval(self.model.encoder._positional_embedding, self.model.decoder._mask)
            self.weights_bytes = sum(int(v.nbytes) for _, v in tree_flatten(self.model.parameters()))
        self.dims = self.model.dims
        self.hf_tokenizer = Tokenizer.from_file(str(self.path / "tokenizer.json"))
        self.feature_extractor = FeatureExtractor(feature_size=self.dims.n_mels)
        self.is_multilingual = bool(self.model.is_multilingual)
        self.supported_languages = list(_LANGUAGE_CODES) if self.is_multilingual else ["en"]
        self.max_length = int(self.dims.n_text_ctx)

    def _free(self) -> int:
        return self.budget - self.weights_bytes - RESERVE

    def max_batch(self, most: int = 4) -> int:
        """Passages a batch may hold (encoded together, then decoded a row each), at most ``most``."""
        if not self.budget:
            return most
        return int(max(1, min(most, self._free() // (encode_bytes(self.dims) + decode_bytes(self.dims)))))

    def max_rows(self) -> int:
        """Decodes (rows) that fit on the GPU at once; 0: no limit known."""
        if not self.budget:
            return 0
        return int(max(1, self._free() // decode_bytes(self.dims)))

    def warm(self) -> None:
        """One encoder pass of silence: a GPU that can't run the model fails now, not in the middle of a lecture (and
        MLX prepares its GPU programs)."""
        import mlx.core as mx

        with _mlx_errors():
            mx.eval(self.model.encoder(mx.zeros((1, N_FRAMES, self.dims.n_mels), dtype=mx.float16)))

    def unload(self) -> None:
        self.model = None
        clear_cache()


def load(path: Path) -> MlxWhisper:
    """The model in ``path`` loaded on the GPU and tried once (MlxError when it can't be). MLX is held to the GPU's
    memory first (set_limits), and a model that wouldn't fit in it isn't loaded at all ("out of memory: ...")."""
    budget = set_limits()
    need = needs(path) if budget else 0
    if need > budget > 0:
        raise MlxError(f"out of memory: the model needs about {need / 1e9:.1f} GB of the graphics processor's "
                       f"{budget / 1e9:.1f} GB")
    wm = MlxWhisper(path, budget)
    wm.warm()
    return wm


class MlxDecoder(UnitDecoder):
    """core.UnitDecoder's batched decoding of passages, on MLX (see the module's text for what differs)."""

    def __init__(self, whisper: MlxWhisper) -> None:  # noqa: D107 - (UnitDecoder's own __init__ is CTranslate2's)
        import mlx.core as mx
        from faster_whisper.audio import pad_or_trim
        from faster_whisper.tokenizer import Tokenizer
        from faster_whisper.transcribe import get_suppressed_tokens

        self.wm = whisper
        self.ct2 = None
        self._setup(pad_or_trim, Tokenizer, whisper.is_multilingual)
        base = self.tokenizer("en")
        self.suppress = list(get_suppressed_tokens(base, [-1]))
        self.max_length = whisper.max_length
        vocab = int(whisper.dims.n_vocab)
        mask = np.zeros(vocab, np.float32)
        mask[[i for i in self.suppress if 0 <= i < vocab]] = -np.inf
        mask[min(base.timestamp_begin, vocab):] = -np.inf          # (the prompt asks for no timestamps)
        blank = np.zeros(vocab, np.float32)
        blank[base.encode(" ") + [base.eot]] = -np.inf             # (the first word: not a blank, not the end)
        with _mlx_errors():
            self._suppress = mx.array(mask)
            self._blank = mx.array(blank)
            mx.eval(self._suppress, self._blank)                   # (computed here: other threads decode with them)
        self._eot, self._sot, self._no_speech = base.eot, base.sot, base.no_speech
        self._lock = threading.Lock()                              # one batch on the GPU at a time

    # ------------------------------------------------------------------ the encoder
    def encode(self, feats: np.ndarray) -> Any:
        """The encoder's output for a batch's features (batch, mels, 3000), as MLX's (batch, 3000, mels) in float16."""
        import mlx.core as mx

        x = np.ascontiguousarray(np.asarray(feats, dtype=np.float32).transpose(0, 2, 1))
        with self._lock, _mlx_errors():
            enc = self.wm.model.encoder(mx.array(x).astype(mx.float16))
            mx.eval(enc)
        return enc

    def language_prior(self, encoder_output: Any, langs: Sequence[str] = ("en", "tr")
                       ) -> list[Optional[dict[str, float]]]:
        """The language-ID head's probabilities of ``langs`` per passage, scaled to sum 1 (None: none of them)."""
        import mlx.core as mx

        ids = {lang: self.wm.hf_tokenizer.token_to_id(f"<|{lang}|>") for lang in langs}
        known = [lang for lang in langs if ids[lang] is not None]
        n = int(encoder_output.shape[0])
        if not known:
            return [None] * n
        with self._lock, _mlx_errors():
            logits = self.wm.model.logits(mx.array([[self._sot]] * n), encoder_output)[:, 0].astype(mx.float32)
            picked = np.array(logits[:, mx.array([ids[lang] for lang in known])], dtype=np.float64)
        picked -= picked.max(axis=1, keepdims=True)
        p = np.exp(picked)
        p /= p.sum(axis=1, keepdims=True)
        return [{lang: float(p[i, known.index(lang)]) if lang in known else 0.0 for lang in langs} for i in range(n)]

    # ------------------------------------------------------------------ the decoder
    def generate(self, encoder_output: Any, units: Sequence[Unit], langs: Sequence[str],
                 opts: DecodeOptions) -> list[Decoded]:
        import mlx.core as mx

        previous = getattr(opts, "prompt", True)
        longest = max(u.dur for u in units)
        max_new = int(longest * opts.tokens_per_second) + 24
        out: list[Optional[Decoded]] = [None] * len(langs)
        groups: dict[str, list[int]] = {}
        for i, lang in enumerate(langs):
            groups.setdefault(lang, []).append(i)
        tries = max(1, int(opts.best_of)) if opts.temperature > 0 else 1
        rows = getattr(self.wm, "max_rows", None)
        most = rows() if callable(rows) else 0
        with self._lock:
            for lang, idx in groups.items():
                prompt = self.prompt(lang, previous)
                budget = max(1, min(max_new, self.max_length - len(prompt)))
                # as many passages at once as their decodes (``tries`` each) fit in the GPU's memory
                per = max(1, most // tries) if most else len(idx)
                for k in range(0, len(idx), per):
                    part = idx[k:k + per]
                    with _mlx_errors():
                        enc = encoder_output if len(part) == len(langs) else encoder_output[mx.array(part)]
                    for i, d in zip(part, self._decode(enc, prompt, lang, budget, opts)):
                        out[i] = d
        return out  # type: ignore[return-value]

    def _decode(self, enc: Any, prompt: list[int], lang: str, budget: int, opts: DecodeOptions) -> list[Decoded]:
        """One language's passages: greedy, or ``best_of`` samples at ``opts.temperature`` (the likeliest kept). A
        sample draws with this decode's own key (SEED, split at each step), made in this thread."""
        import mlx.core as mx

        n = int(enc.shape[0])
        sample = opts.temperature > 0
        group = max(1, int(opts.best_of)) if sample else 1
        rows = n * group
        penalties = opts.repetition_penalty != 1.0 or opts.no_repeat_ngram_size > 0
        sot_at = prompt.index(self._sot)
        with _mlx_errors():
            if group > 1:
                enc = mx.repeat(enc, group, axis=0)      # (passage i's tries are rows i*group ... i*group+group-1)
            inputs = mx.array([prompt] * rows)
            key = mx.random.key(SEED) if sample else None
        kv = None
        done = np.zeros(rows, dtype=bool)
        ids: list[list[int]] = [[] for _ in range(rows)]
        total = np.zeros(rows, dtype=np.float64)
        no_speech = np.zeros(rows, dtype=np.float64)
        for step in range(budget):
            with _mlx_errors():
                logits, kv, _ = self.wm.model.decoder(inputs, enc, kv_cache=kv)
                last = logits[:, -1].astype(mx.float32) + self._suppress
                extra = []
                if step == 0:
                    last = last + self._blank
                    speech = mx.softmax(logits[:, sot_at].astype(mx.float32), axis=-1)[:, self._no_speech]
                    extra.append(speech)
                raw = np.array(last) if penalties else None
            if raw is not None:
                fixed = penalize(raw, ids, opts)
                with _mlx_errors():
                    last = mx.array(fixed)
            with _mlx_errors():
                logprobs = last - mx.logsumexp(last, axis=-1, keepdims=True)
                if sample:
                    keys = mx.random.split(key)
                    key, sub = keys[0], keys[1]
                    nxt = mx.random.categorical(last / opts.temperature, key=sub)
                    extra.append(key)
                else:
                    nxt = mx.argmax(last, axis=-1)
                lp = mx.take_along_axis(logprobs, nxt[:, None], axis=-1)[:, 0]
                mx.eval(nxt, lp, *extra)
                got, gain = np.array(nxt).astype(np.int64), np.array(lp, dtype=np.float64)
                if step == 0:
                    no_speech = np.array(speech, dtype=np.float64)
            for r in np.flatnonzero(~done):
                total[r] += gain[r]
                if got[r] == self._eot:
                    done[r] = True
                else:
                    ids[r].append(int(got[r]))
            if done.all():
                break
            with _mlx_errors():
                inputs = mx.array(np.where(done, self._eot, got).astype(np.int32)[:, None])
        tok = self.tokenizer(lang)
        out: list[Decoded] = []
        for i in range(n):
            rows_i = range(i * group, (i + 1) * group)
            best = max(rows_i, key=lambda r: total[r] / (len(ids[r]) + 1))
            text = tok.decode(ids[best]).strip()
            out.append(Decoded(lang, text, float(total[best] / (len(ids[best]) + 1)), float(no_speech[i * group]),
                               compression_ratio(text) if text else 0.0, len(ids[best])))
        return out


def penalize(logits: np.ndarray, seqs: Sequence[Sequence[int]], opts: DecodeOptions) -> np.ndarray:
    """CTranslate2's repetition_penalty and no_repeat_ngram_size on a step's logits (rows, vocab), over each row's tokens
    written so far (``seqs``): a token written before scores divided by the penalty (multiplied when below 0), and a token
    that would repeat an n-gram already written can't come next."""
    x = np.array(logits, dtype=np.float32, copy=True)
    k = int(opts.no_repeat_ngram_size)
    for r, seq in enumerate(seqs):
        if opts.repetition_penalty != 1.0 and seq:
            seen = np.unique(np.asarray(seq, dtype=np.int64))
            v = x[r, seen]
            x[r, seen] = np.where(v > 0, v / opts.repetition_penalty, v * opts.repetition_penalty)
        if k > 0 and len(seq) >= k:
            tail = list(seq[len(seq) - (k - 1):]) if k > 1 else []
            banned = [seq[j + k - 1] for j in range(len(seq) - k + 1) if list(seq[j:j + k - 1]) == tail]
            if banned:
                x[r, banned] = -np.inf
    return x
