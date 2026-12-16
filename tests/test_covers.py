"""covers.js: each course's hue comes from its code, and the courses a student has never share one (the browser
preview's made-up courses, and a term where two codes want the same hue)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from studia import i18n

WEB = Path(i18n.__file__).parent / "web"

SCRIPT = r"""
globalThis.window = globalThis;
require(%(covers)s);
const out = {};
for (const [name, codes] of Object.entries(%(sets)s)) {
  window.Studia = { S: { courses: codes.map((code, i) => ({ id: String(i), code })) } };
  out[name] = codes.map((code) => window.Covers.hue({ code }));
}
window.Studia = { S: { courses: [] } };
out.alone = window.Covers.hue({ code: "EEE 215" });
process.stdout.write(JSON.stringify(out));
"""


def hues(sets):
    script = SCRIPT % {"covers": json.dumps(str(WEB / "covers.js")), "sets": json.dumps(sets)}
    run = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_the_courses_shown_together_get_distinct_hues():
    app = (WEB / "app.js").read_text(encoding="utf-8")
    preview = sorted(set(re.findall(r'course\("\d+", "([A-Z]+ \d+)"', app)))
    assert len(preview) >= 5, preview
    many = [f"ENG {100 + i}" for i in range(10)]
    out = hues({"preview": preview, "many": many, "twelve": many + ["PHYS 101", "PHYS 102"]})
    assert len(set(out["preview"])) == len(preview), dict(zip(preview, out["preview"]))
    assert len(set(out["many"])) == 10                     # ten codes, all ten hues
    assert len(set(out["twelve"])) == 10                   # more codes than hues: they repeat, nothing breaks
    # the same code keeps its hue in the same set, and alone it has its own
    assert hues({"again": preview})["again"] == out["preview"]
    assert isinstance(out["alone"], int)
