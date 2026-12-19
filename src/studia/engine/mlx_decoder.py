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
language (each language has its own prompt). An error inside MLX comes out as MlxError (a RuntimeError, so the lecture
counts it as the Mac's GPU stopping: jobs._card_stopped), with "out of memory" in its words when it was about memory (a
batch is then halved, as on an NVIDIA card).
"""

from __future__ import annotations

import contextlib
import threading
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

import numpy as np

from .core import Decoded, DecodeOptions, Unit, UnitDecoder, compression_ratio

N_FRAMES = 3000                     # a 30-second window's features
_MEMORY = ("insufficient memory", "out of memory", "outofmemory", "malloc", "not enough memory", "failed to allocate")


class MlxError(RuntimeError):
    """MLX (Apple's GPU) failed; the words are MLX's own, after "out of memory: " when it was about memory."""


def memory_error(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in _MEMORY)


@contextlib.contextmanager
def _mlx_errors() -> Iterator[None]:
    """Any error of MLX as MlxError (MLX raises RuntimeError and ValueError for the GPU's own failures)."""
    try:
        yield
    except MlxError:
        raise
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as exc:  # noqa: BLE001 - said as the GPU's failure, in its own words
        text = str(exc) or exc.__class__.__name__
        raise MlxError(f"out of memory: {text}" if memory_error(text) and "out of memory" not in text.lower()
                       else text) from exc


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
    """Give MLX's cached GPU memory back (after a model is let go, or a failed load)."""
    try:
        import mlx.core as mx

        (getattr(mx, "clear_cache", None) or mx.metal.clear_cache)()
    except Exception:  # noqa: BLE001 - only memory
        pass


class MlxWhisper:
    """A loaded MLX model with what the decoder needs (the Engine's ``whisper``): its network, its tokenizer, its
    features' size and its languages."""

    def __init__(self, path: Path) -> None:
        import mlx.core as mx
        from faster_whisper.feature_extractor import FeatureExtractor
        from faster_whisper.tokenizer import _LANGUAGE_CODES
        from tokenizers import Tokenizer

        from .mlx_model import load_model

        self.path = Path(path)
        with _mlx_errors():
            self.model: Any = load_model(self.path, mx.float16)
            # (not parameters, so load_model left them to be computed: made now, in this thread)
            mx.eval(self.model.encoder._positional_embedding, self.model.decoder._mask)
        self.dims = self.model.dims
        self.hf_tokenizer = Tokenizer.from_file(str(self.path / "tokenizer.json"))
        self.feature_extractor = FeatureExtractor(feature_size=self.dims.n_mels)
        self.is_multilingual = bool(self.model.is_multilingual)
        self.supported_languages = list(_LANGUAGE_CODES) if self.is_multilingual else ["en"]
        self.max_length = int(self.dims.n_text_ctx)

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
    """The model in ``path`` loaded on the GPU and tried once (MlxError when it can't be)."""
    wm = MlxWhisper(path)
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
        self._suppress = mx.array(mask)
        self._blank = mx.array(blank)
        self._eot, self._sot, self._no_speech = base.eot, base.sot, base.no_speech
        self._lock = threading.Lock()                              # one batch on the GPU at a time

    # ------------------------------------------------------------------ the encoder
    def encode(self, feats: np.ndarray) -> Any:
        """The encoder's output for a batch's features (batch, mels, 3000), as MLX's (batch, 3000, mels) in float16."""
        import mlx.core as mx

        with self._lock, _mlx_errors():
            x = mx.array(np.ascontiguousarray(np.asarray(feats, dtype=np.float32).transpose(0, 2, 1)))
            enc = self.wm.model.encoder(x.astype(mx.float16))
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
        with self._lock, _mlx_errors():
            for lang, idx in groups.items():
                prompt = self.prompt(lang, previous)
                budget = max(1, min(max_new, self.max_length - len(prompt)))
                enc = encoder_output if len(idx) == len(langs) else encoder_output[mx.array(idx)]
                for i, d in zip(idx, self._decode(enc, prompt, lang, budget, opts)):
                    out[i] = d
        return out  # type: ignore[return-value]

    def _decode(self, enc: Any, prompt: list[int], lang: str, budget: int, opts: DecodeOptions) -> list[Decoded]:
        """One language's passages: greedy, or ``best_of`` samples at ``opts.temperature`` (the likeliest kept)."""
        import mlx.core as mx

        n = int(enc.shape[0])
        group = max(1, int(opts.best_of)) if opts.temperature > 0 else 1
        if group > 1:
            enc = mx.repeat(enc, group, axis=0)          # (passage i's tries are rows i*group ... i*group+group-1)
        rows = n * group
        penalties = opts.repetition_penalty != 1.0 or opts.no_repeat_ngram_size > 0
        sot_at = prompt.index(self._sot)
        inputs = mx.array([prompt] * rows)
        kv = None
        done = np.zeros(rows, dtype=bool)
        ids: list[list[int]] = [[] for _ in range(rows)]
        total = np.zeros(rows, dtype=np.float64)
        no_speech = np.zeros(rows, dtype=np.float64)
        for step in range(budget):
            logits, kv, _ = self.wm.model.decoder(inputs, enc, kv_cache=kv)
            last = logits[:, -1].astype(mx.float32) + self._suppress
            if step == 0:
                last = last + self._blank
                speech = mx.softmax(logits[:, sot_at].astype(mx.float32), axis=-1)[:, self._no_speech]
            if penalties:
                last = mx.array(penalize(np.array(last), ids, opts))
            logprobs = last - mx.logsumexp(last, axis=-1, keepdims=True)
            nxt = (mx.random.categorical(last / opts.temperature) if opts.temperature > 0
                   else mx.argmax(last, axis=-1))
            lp = mx.take_along_axis(logprobs, nxt[:, None], axis=-1)[:, 0]
            if step == 0:
                mx.eval(nxt, lp, speech)
                no_speech = np.array(speech, dtype=np.float64)
            else:
                mx.eval(nxt, lp)
            got, gain = np.array(nxt).astype(np.int64), np.array(lp, dtype=np.float64)
            for r in np.flatnonzero(~done):
                total[r] += gain[r]
                if got[r] == self._eot:
                    done[r] = True
                else:
                    ids[r].append(int(got[r]))
            if done.all():
                break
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
