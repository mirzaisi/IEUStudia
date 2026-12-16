"""Formulas in the Markdown files IEUStudia writes (study notes, chats, study plans, review sheets and study packs): \\(…\\) and \\[…\\],
as ChatGPT often writes them, become $…$ and $$…$$, the form Obsidian, VS Code, Typora and GitHub draw. Code is left
as it is."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

_FENCE = re.compile(r"^\s*(```|~~~)")
_CODE = re.compile(r"(`[^`\n]+`)")
_DISPLAY = re.compile(r"(?<!\\)\\\[(.+?)(?<!\\)\\\]", re.S)
_INLINE = re.compile(r"(?<!\\)\\\((.+?)(?<!\\)\\\)", re.S)


def _convert(text: str) -> str:
    parts = _CODE.split(text)
    for i in range(0, len(parts), 2):                   # the odd ones are `code`
        p = _DISPLAY.sub(lambda m: f"$${m.group(1)}$$", parts[i])
        parts[i] = _INLINE.sub(lambda m: f"${m.group(1).strip()}$" if m.group(1).strip() else m.group(0), p)
    return "".join(parts)


def dollar_math(md: str) -> str:
    """``md`` with \\(…\\) as $…$ and \\[…\\] as $$…$$, outside fenced and inline code."""
    if "\\(" not in md and "\\[" not in md:
        return md
    out: list[str] = []
    text: list[str] = []
    fence = ""
    for line in md.split("\n"):
        m = _FENCE.match(line)
        if fence:
            out.append(line)
            if m and m.group(1) == fence:
                fence = ""
        elif m:
            if text:
                out.append(_convert("\n".join(text)))
            text, fence = [], m.group(1)
            out.append(line)
        else:
            text.append(line)
    if text:
        out.append(_convert("\n".join(text)))
    return "\n".join(out)


_FONT = re.compile(r'src:url\((fonts/[^)]+?\.woff2)\) format\("woff2"\)(?:,url\([^)]+\) format\("[^"]+"\))*')


def _web() -> Path:
    return Path(__file__).resolve().parent.parent / "web"


def _inline_katex(stamp: tuple[float, ...] = ()) -> str:
    """KaTeX's stylesheet (its fonts inside it, the woff2 ones every browser reads), its scripts and math.js, written
    into the page itself: a kept page needs no folder beside it, so the student's folder holds only their files
    (5.0; before, a katex folder of 20 files was copied next to each cheatsheet and study pack). Kept while the app's
    copies are the same (``stamp``: their times)."""
    if _KATEX[0] == stamp and _KATEX[1]:
        return _KATEX[1]
    import base64

    kt = _web() / "vendor" / "katex"

    def font(m: re.Match) -> str:
        data = base64.b64encode((kt / m.group(1)).read_bytes()).decode("ascii")
        return f'src:url(data:font/woff2;base64,{data}) format("woff2")'

    def script(p: Path) -> str:      # (a "</script" inside would end the tag early)
        return "<script>" + re.sub(r"</(script)", r"<\\/\1", p.read_text(encoding="utf-8"), flags=re.I) + "</script>\n"

    css = _FONT.sub(font, (kt / "katex.min.css").read_text(encoding="utf-8"))
    notice = (kt / "LICENSE").read_text(encoding="utf-8").replace("--", "- -").strip()     # (its MIT notice goes with it)
    out = (f"<!-- KaTeX, written into this page by IEUStudia.\n{notice}\n-->\n<style>{css}</style>\n"
           + script(kt / "katex.min.js") + script(kt / "contrib" / "mhchem.min.js")
           + script(_web() / "math.js"))
    _KATEX[:] = [stamp, out]
    return out


_KATEX: list = [None, ""]           # (made once: its stamp and the tags)


def katex_tags(folder: Optional[Path] = None) -> str:
    """For an HTML page that is printed to PDF (export.html_to_pdf): KaTeX's stylesheet and scripts, and the call that
    draws every formula in the page's text ($…$, \\(…\\), $$…$$, \\[…\\]) while it loads. Put it at the end of <body>;
    text in <pre>/<code> stays as written. A page that is kept gives its ``folder``: then they are written into the
    page (it works anywhere, moved, synced or on another PC, with nothing beside it); else they come from the app's
    files."""
    web = _web()
    if folder is not None:
        files = [web / "vendor" / "katex" / "katex.min.css", web / "vendor" / "katex" / "katex.min.js",
                 web / "vendor" / "katex" / "contrib" / "mhchem.min.js", web / "math.js"]
        return _inline_katex(tuple(f.stat().st_mtime for f in files)) + \
            "<script>StudiaMath.renderMath(document.body);</script>\n"
    else:
        kt = web / "vendor" / "katex"
        css, js, mhchem, math = ((kt / "katex.min.css").as_uri(), (kt / "katex.min.js").as_uri(),
                                 (kt / "contrib" / "mhchem.min.js").as_uri(), (web / "math.js").as_uri())
    return (f'<link rel="stylesheet" href="{css}">\n'
            f'<script src="{js}"></script>\n'
            f'<script src="{mhchem}"></script>\n'
            f'<script src="{math}"></script>\n'
            "<script>StudiaMath.renderMath(document.body);</script>\n")
