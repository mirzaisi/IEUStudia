"""Stand-in for the Claude Code CLI in stream-json mode (tests only).

Usage: fake_claude.py <system prompt file>. Each user message is answered with
"Answer <n> (images <k>, replay <bool>, lectures <m>): <question>", streamed in small text deltas.
A question containing SLOW streams slowly (so it can be interrupted), CRASH exits with an error,
LIMIT returns Claude's usage-limit error. With FAKE_CLAUDE_LOG set, each message's blocks (without their data) are
written to that file, one message per line. With FAKE_CLAUDE_ANSWER set (a UTF-8 file), every answer is that file's
text, word for word, streamed the same way.
"""

import collections
import json
import os
import queue
import sys
import threading
import time


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


STATE = {"effort": None}


def control_ok(msg):
    # (w-chat) a reasoning level changed in place, as Claude Code 2.1.332 does it: apply_flag_settings, then
    # get_settings says the level "applied"; FAKE_CLAUDE_NO_EFFORT plays an older Claude Code that refuses it
    req = msg.get("request") or {}
    payload = {}
    if req.get("subtype") == "apply_flag_settings" and os.environ.get("FAKE_CLAUDE_NO_EFFORT"):
        out({"type": "control_response", "response": {"subtype": "error", "request_id": msg.get("request_id"),
                                                      "error": "Unsupported control request subtype"}})
        return
    if req.get("subtype") == "apply_flag_settings":
        STATE["effort"] = (req.get("settings") or {}).get("effortLevel") or STATE["effort"]
    if req.get("subtype") == "get_settings":
        payload = {"applied": {"effort": STATE["effort"]}}
    out({"type": "control_response", "response": {"subtype": "success", "request_id": msg.get("request_id"),
                                                  "response": payload}})


def main():
    # the app writes UTF-8, as Claude Code reads it; without this the fake read Windows' code page (a GitHub runner
    # has no PYTHONIOENCODING), so "…" came in as three characters and notes looked longer than they were sent
    sys.stdin.reconfigure(encoding="utf-8")
    with open(sys.argv[1], encoding="utf-8") as f:
        system = f.read()
    lines = queue.Queue()

    def reader():
        for line in sys.stdin:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=reader, daemon=True).start()
    backlog = collections.deque()
    turns = 0
    while True:
        line = backlog.popleft() if backlog else lines.get()
        if line is None:
            return
        msg = json.loads(line)
        if msg.get("type") == "control_request":
            control_ok(msg)
            continue
        if msg.get("type") != "user":
            continue
        turns += 1
        content = msg["message"]["content"]
        if os.environ.get("FAKE_CLAUDE_LOG"):            # what Claude Code got, block by block (no picture data: its size)
            with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as f:
                f.write(json.dumps([{**{k: v for k, v in b.items() if k != "source"},
                                     **({"size": len((b.get("source") or {}).get("data") or "")} if "source" in b else {})}
                                    for b in content]) + "\n")
        texts = [b["text"] for b in content if b.get("type") == "text"]
        question = texts[-1] if texts else ""
        flaky = os.environ.get("FAKE_CLAUDE_FLAKY_MARKER", "")
        if "CRASH" in question or ("FLAKY" in question and flaky and not os.path.exists(flaky)):
            if flaky:
                open(flaky, "w").close()                  # FLAKY: fail only the first time
            sys.stderr.write("boom: simulated crash\n")
            sys.stderr.flush()
            sys.exit(3)
        if "LIMIT" in question:
            out({"type": "result", "subtype": "success", "is_error": True,
                 "result": "Claude AI usage limit reached|1792568400", "usage": {}})
            continue
        out({"type": "system", "subtype": "init"})
        if "RETRY" in question:                           # Claude Code asks again by itself (Anthropic overloaded)
            out({"type": "system", "subtype": "api_retry", "attempt": 1, "max_retries": 10, "retry_delay_ms": 2000,
                 "error_status": 529, "error": "overloaded"})
        out({"type": "rate_limit_event", "rate_limit_info": {
            "status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.25, "resetsAt": 1792568400},
                                                    "seven_day": {"utilization": 0.5, "resetsAt": 1792965600}}}})
        out({"type": "stream_event", "event": {"type": "message_start", "message": {"role": "assistant"}}})
        if "THINK" in question:                           # its thinking, summarized (--thinking-display summarized)
            out({"type": "stream_event", "event": {"type": "content_block_start", "index": 0,
                                                   "content_block": {"type": "thinking", "thinking": ""}}})
            for piece in ("**Reading the lecture**\n\nIt covers", " the quiz topics."):
                out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                       "delta": {"type": "thinking_delta", "thinking": piece}}})
            out({"type": "stream_event", "event": {"type": "content_block_stop", "index": 0}})
        images = sum(1 for b in content if b.get("type") == "image")
        replay = any("conversation so far" in t for t in texts)
        slow = "SLOW" in question
        answer = (" ".join(["word"] * 300) if slow else
                  f"Answer {turns} (images {images}, replay {replay}, lectures {system.count(chr(10) + '# ')}): "
                  f"{question}")
        if os.environ.get("FAKE_CLAUDE_ANSWER") and not slow:
            with open(os.environ["FAKE_CLAUDE_ANSWER"], encoding="utf-8") as f:
                answer = f.read()
        out({"type": "stream_event", "event": {"type": "content_block_start", "index": 0,
                                               "content_block": {"type": "text", "text": ""}}})
        interrupted = False
        for i in range(0, len(answer), 8):
            try:
                pending = lines.get_nowait()
            except queue.Empty:
                pending = None
            if pending is not None:
                m = json.loads(pending)
                if m.get("type") == "control_request" and (m.get("request") or {}).get("subtype") == "interrupt":
                    control_ok(m)
                    interrupted = True
                    break
                backlog.append(pending)
            out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                                   "delta": {"type": "text_delta", "text": answer[i:i + 8]}}})
            if slow:
                time.sleep(0.03)
        if interrupted:
            out({"type": "user", "message": {"role": "user", "content": [{"type": "text",
                                                                          "text": "[Request interrupted by user]"}]}})
            out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": None,
                 "usage": {"input_tokens": 0, "output_tokens": 0}})
            continue
        out({"type": "assistant", "message": {"content": [{"type": "text", "text": answer}]}})
        out({"type": "result", "subtype": "success", "is_error": False, "result": answer,
             "usage": {"input_tokens": 12, "output_tokens": 7, "cache_read_input_tokens": 100 * (turns - 1),
                       "cache_creation_input_tokens": 50}})


if __name__ == "__main__":
    main()
