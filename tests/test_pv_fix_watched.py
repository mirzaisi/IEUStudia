"""My study's "2 of 7 watched" counts a video plan's videos as its page does (plans.js): a blocked channel's videos
left out first, then the backups of a video still there, so a backup of a blocked video is a video of its own."""

from studia.practice import _watched
from studia.ytprefs import Prefs

BLOCKED = "UC" + "b" * 22


def test_watched_leaves_out_blocked_channels_first_then_the_backups():
    v = lambda n, **k: {"n": n, "video": f"v{n}", "channel_id": "UC" + "a" * 22, "channel": "Fine", "role": "required", **k}
    items = [v(1), v(2), v(3, channel_id=BLOCKED, channel="Gone"), v(4, channel_id=BLOCKED, channel="Gone"),
             v(5, role="alternative", alternative_to=4), v(6, role="alternative", alternative_to=1), v(7), v(8),
             {"n": 9, "kind": "lecture", "role": "required"}]
    plan = {"result": {"items": items}, "marks": {"v:1": True, "v:5": True}}
    assert _watched(plan) == [1, 7]                                      # (no list: 5 and 6 hang under 4 and 1)
    blocked = Prefs(block=[{"id": BLOCKED, "name": "Gone", "handle": "", "avatar": ""}])
    assert _watched(plan, blocked) == [2, 6]                             # 3 and 4 out; 5 stands for 4; 6 hangs under 1
