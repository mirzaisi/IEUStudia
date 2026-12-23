"""Parts of IEUStudia that are turned off for now, each behind one switch here. Their code stays, so they can come back.

A module of its own, with nothing to import: the window (app.py) and the first screen (api.get_bootstrap) read it at
start-up without loading what the parts need (dictate.py loads numpy)."""

# The chat's mic, "Talk instead of typing" (web/mic.js, dictate.py). The owner turned it off in 5.3.0: its words came
# too slowly, even on his own PC with a graphics card. While it is off the chat's box has no mic button, whatever the
# page kept from earlier use (studia-mic-live, studia-mic-used); its speech model is never loaded or warmed for it;
# lectures never wait for it; every dictate_* call refuses; and the window doesn't let the page use the microphone.
# To bring it back, set this to True, put it back in README.md (What it does, The chat, the speech models, Privacy
# and the parts listed under the anonymous counts) and say so in the release notes. The tests turn it on for the mic's
# own tests (tests/test_r4_mic.py, tests/test_r6_mic.py) and check it off by default (tests/test_mic_off.py).
CHAT_MIC = False
