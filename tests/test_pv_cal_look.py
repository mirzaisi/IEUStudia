"""5.0, Settings > Appearance as preview d draws it: the theme is three picture cards (Light, Dark, As Windows) that
still set the one setting, with the current one picked; Language and Reading text stay under them."""

import re

from test_v4_ux import node, run

LOOK = """
  S.settings = { theme: %s, text_size: 100, device: "auto", output_dir: "C:/x" };
  S.profiles = []; S.view = { name: "settings" }; S.set5.sec = "sec-look";
  St.renderView(); await tick(); St.renderView();
  out.html = els["#view"].innerHTML;
  out.page = plain(out.html);
"""


@node
def test_the_theme_is_three_cards_that_set_the_one_setting(tmp_path):
    out = run(tmp_path, LOOK % '"dark"')
    cards = re.findall(r'<button class="th-card ?(on)? ?" data-act="set" data-key="theme" data-val="(\w+)" role="radio" aria-checked="(\w+)"', out["html"])
    assert cards == [("", "light", "false"), ("on", "dark", "true"), ("", "system", "false")]
    assert out["html"].count('class="th-win') == 4                             # As Windows shows both looks
    page = out["page"]
    assert page.index("Light") < page.index("Dark") < page.index("As Windows") < page.index("Language") < page.index("Reading text")
    assert 'data-act="set-lang"' in out["html"] and 'data-act="set-size"' in out["html"]


@node
def test_no_theme_saved_yet_means_as_windows(tmp_path):
    out = run(tmp_path, LOOK % "undefined")
    assert re.search(r'class="th-card on" data-act="set" data-key="theme" data-val="system"', out["html"])
