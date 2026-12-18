"""Course materials (slides, PDFs, PowerPoints, Word files) from IEULearn: downloaded on demand into the
course folder, their text extracted (per page / slide) for search and AI, page images rendered for Claude.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import re
import threading
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlparse

import requests

from .cancel import check
from .i18n import t
from .library import ANN_UNIT
from .outputs.writer import MAX_PATH_CHARS, course_dir, fit_name, safe_name
from .paths import app_dir

log = logging.getLogger("studia")
LEARN_HOST = "learn.ieu.edu.tr"
TEXT_KINDS = {"pdf", "pptx", "docx", "txt", "md"}
# PDFium (pypdfium2) is not thread-safe, and the viewer, a chat, an upload and a study pack can each be in it at once:
# every use of it holds this lock (a crash in it would close the whole app)
PDFIUM_LOCK = threading.RLock()


# ------------------------------------------------------------------ weeks
def week_starts(units: list[dict[str, Any]]) -> Optional[dt.date]:
    """The first day of week 1: the earliest dated unit."""
    starts = [dt.date.fromisoformat(u["start_date"]) for u in units if u.get("start_date")]
    return min(starts) if starts else None


def week_of(day: dt.date, first: Optional[dt.date]) -> Optional[int]:
    if first is None:
        return None
    n = (day - first).days // 7 + 1
    return n if 1 <= n <= 30 else None


_NUMBERED = re.compile(r"^\s*(?:(?:hafta|week|konu|topic|unit|ünite|bölüm|chapter)\s*(\d{1,2})\b"
                       r"|(\d{1,2})\s*\.?\s*(?:hafta|week|konu|ünite|bölüm)\b)", re.I)


def unit_week(unit: dict[str, Any], first: Optional[dt.date]) -> Optional[int]:
    """A unit's week: from its dates (their middle, so a plan whose week starts a day early still lands right),
    else from a numbered title ("Konu 5", "Hafta 5", "Week 5", "5. Hafta")."""
    if unit.get("start_date"):
        start = dt.date.fromisoformat(unit["start_date"])
        end = dt.date.fromisoformat(unit["end_date"]) if unit.get("end_date") else start
        return week_of(start + (end - start) / 2 if end > start else start, first)
    m = _NUMBERED.match(unit.get("title") or "")
    n = int(m.group(1) or m.group(2)) if m else 0
    return n if 1 <= n <= 30 else None


# ------------------------------------------------------------------ class lists: kept away from the AI
# A course file that lists students by number (a lab's grades, the project groups) is classmates' data: no AI tool
# sends it (quizzes, cards, packs, cheatsheets, review sheets and video plans: studypack.gather and plans.gather; a
# chat's course files and uploads; Export for AI chat), unless the student says to include it anyway. Told by what it
# holds, not by its name ("Ders Notları" and "Lab results template" are study material): many different numbers of one
# length of 8 to 11 digits, as student numbers are (not the fractional part of a number, "3,14159265", and not binary,
# "10110010")
_STUDENT_NO = re.compile(r"(?<!\d)(?<!\d[.,])\d{8,11}(?!\d)")
STUDENTS_MIN = 20                # different ones of one length
# an announcement naming this many students by number (a make-up exam list, the lab groups, the marks) is classmates'
# data too: its text stays out of the zip for ChatGPT (course_export) and the exam kit's brief (kit.py)
ANNOUNCED_MIN = 3


def text_lists_students(texts: Any, least: int = STUDENTS_MIN) -> bool:
    """Is this the text of a list of students (their numbers with marks or groups)? (``least``: how many different
    numbers of one length make one.)"""
    from collections import defaultdict

    seen: dict[int, set[str]] = defaultdict(set)
    for text in texts:
        for n in _STUDENT_NO.findall(text or ""):
            if not set(n) <= {"0", "1"}:
                seen[len(n)].add(n)
    return any(len(v) >= least for v in seen.values())


OLE_KINDS = {".xls", ".doc", ".ppt"}     # the old Office files: one binary "compound file" each


def ole_numbers(data: bytes) -> list[str]:
    """The student-number-like numbers in an old Office file (.xls, .doc, .ppt), read without a library: the digits
    of its text (one byte per letter, or two: UTF-16) and, in an Excel 97-2003 workbook, the numbers in its cells
    (BIFF records NUMBER, RK and MULRK, where Excel keeps a number typed as a number)."""
    import struct

    out = [m.decode("ascii") for m in re.findall(rb"(?<![0-9.,])[0-9]{8,11}(?![0-9])", data)]
    out += [m.decode("utf-16-le") for m in re.findall(rb"(?<![0-9.,]\x00)(?:[0-9]\x00){8,11}(?![0-9]\x00)", data)]

    def rk(v: int) -> float:
        x = float(v >> 2 if v < 1 << 31 else (v >> 2) - (1 << 30)) if v & 2 else \
            struct.unpack("<d", struct.pack("<Q", (v & 0xFFFFFFFC) << 32))[0]
        return x / 100 if v & 1 else x

    values: list[float] = []
    for m in re.finditer(rb"\x03\x02\x0e\x00", data):                       # NUMBER: row, column, format, the double
        if m.end() + 14 <= len(data):
            values.append(struct.unpack_from("<d", data, m.end() + 6)[0])
    for m in re.finditer(rb"\x7e\x02\x0a\x00", data):                       # RK: row, column, format, the RK value
        if m.end() + 10 <= len(data):
            values.append(rk(struct.unpack_from("<I", data, m.end() + 6)[0]))
    for m in re.finditer(rb"\xbd\x00(..)", data, re.S):                     # MULRK: row, first column, (format, RK)…
        size = struct.unpack_from("<H", m.group(1))[0]
        if 12 <= size <= 2048 and (size - 6) % 6 == 0 and m.end() + size <= len(data):
            values += [rk(struct.unpack_from("<I", data, m.end() + 4 + 6 * i + 2)[0]) for i in range((size - 6) // 6)]
    out += [f"{v:.0f}" for v in values if v == v and 1e7 <= v < 1e11 and float(v).is_integer()]
    return out


def file_cells(path: Path) -> list[str]:
    """The text of a course file whose text the app doesn't keep: an Excel workbook's cells (also an OpenDocument
    sheet's, and an old .xls one's numbers), a CSV's fields, an old Word or PowerPoint file's numbers."""
    ext = path.suffix.lower()
    if ext in (".ods", ".odt", ".odp"):
        with zipfile.ZipFile(path) as z:
            xml = z.read("content.xml").decode("utf-8", "replace") if "content.xml" in z.namelist() else ""
        return re.findall(r">([^<]+)<", xml) + re.findall(r'office:value="([^"]*)"', xml)
    if ext in OLE_KINDS:
        return [" ".join(ole_numbers(path.read_bytes()[:64 * 1024 * 1024]))]
    if ext == ".xlsx":
        out: list[str] = []
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                sheet = info.filename == "xl/sharedStrings.xml" or re.fullmatch(r"xl/worksheets/sheet\d+\.xml",
                                                                               info.filename)
                if sheet and info.file_size < 64 * 1024 * 1024:
                    xml = z.read(info).decode("utf-8", "replace")
                    for v in re.findall(r"<(?:t|v)\b[^>]*>([^<]*)</(?:t|v)>", xml):
                        if re.fullmatch(r"\d(?:\.\d+)?E\+?\d+", v):          # 2.0210602014E10: a number Excel wrote so
                            v = f"{float(v):.0f}"
                        out.append(v)
        return out
    if ext in (".csv", ".tsv"):
        text = path.read_text(encoding="utf-8", errors="replace")[:20_000_000]
        sep = ";" if text.count(";") > text.count(",") else ","
        return re.split(rf"[{sep}\t|\n]", text)
    return []


def lists_students(lib: Any, resource_id: str, path: str = "") -> bool:
    """Does this course file list students? From the text the app keeps of it, else from the file itself (one not read
    yet, its text not read when it came (a chat reads the file itself then), or a kind the app keeps no text of: an
    Excel workbook). Kept per file and download (meta "students:<resource id>"), so the dialogs can ask for every
    file of a course. False for a file not on this PC."""
    import json

    m = lib.get_material(resource_id) or {}
    path = path or m.get("local_path") or ""
    status = m.get("text_status") or ""
    if not path or status == "no-text":                     # not here; a scan
        return False
    # (the "2": read again since old Office and OpenDocument files are read too)
    stamp = f"2|{m.get('downloaded_at') or ''}|{status}|{m.get('pages') or 0}|{path}"
    try:
        kept = json.loads(lib.get_meta(f"students:{resource_id}") or "{}")
    except ValueError:
        kept = {}
    if isinstance(kept, dict) and kept.get("at") == stamp:
        return bool(kept.get("v"))
    try:
        p = Path(path)
        if status == "done":
            texts = lib.material_pages(resource_id)
        elif p.suffix.lower().lstrip(".") in TEXT_KINDS:
            texts = extract_pages(p) if p.is_file() else []
        else:
            texts = file_cells(p) if p.is_file() else []
        found = text_lists_students(texts)
    except Exception as exc:  # noqa: BLE001 - a file that can't be read is put in as before (and asked again)
        log.warning("%s could not be read to check for a list of students: %s", resource_id, exc)
        return False
    lib.set_meta(f"students:{resource_id}", json.dumps({"at": stamp, "v": found}))
    return found


def students_allowed(lib: Any, resource_id: str) -> bool:
    """The student said to include this file anyway (it isn't a class list, or they want it read)."""
    return lib.get_meta(f"students-ok:{resource_id}") == "1"


def allow_students(lib: Any, resource_id: str, on: bool = True) -> None:
    import time

    lib.set_meta(f"students-ok:{resource_id}", "1" if on else "")
    lib.set_meta("students-ok-at", str(time.time()))          # (a chat's material is made again: chat._signature)


# A course file whose name or title says it holds grades, scores, results or a list of students ("Lab Grades
# 22.10.26.pdf", "Vize Sonuçları", "Yoklama") is kept away from the AI by its name too, also before it is on this PC:
# no tool picks it on its own (a chat's course files, Make, study guides, cheatsheets, quizzes, cards, Read
# everything) and none downloads it for the AI. It goes only when the student adds it by hand (Include anyway).
# "Notlar" / "Notları" is also "notes" ("Ders Notları", "Hafta 5 Notları"): grades only next to an assessment
# ("Vize Notları", "Lab Notları"). A "z score" table is study material. A file attached to an announcement is also
# told by the announcement's title ("Quiz 3 Sonuçları" with "EEE215_Q3.pdf": announcement_title).
# The words are matched with no letter beside them (a digit may be: "Grades22.10", "Quiz1Scores"), and may be glued to
# an assessment's name ("FINALGRADES", "midterm1grades").
_GLUED = r"(?:final|midterm|quiz|qz|exam|lab|hw|homework|vize|odev|sinav)?"
_PRIVATE_NAME = re.compile(
    r"(?<![a-z])" + _GLUED + r"(?:grades?|gradebook|gradesheets?|grade sheets?|grading|scores?|results|marks"
    r"|marksheets?|mark sheets?|scoresheets?|score sheets?"
    r"|attendance|(?:students?|class) list|roster|participants?"
    r"|not listesi|not cizelgesi|not dagilimi|not ortalamasi|not tablosu|notlandirma|harf notu|harf notlari"
    r"|sonuclar|sonuclari|puanlar|puanlari|yoklama|devamsizlik\w*|ogrenci listesi|sinif listesi|katilim listesi"
    r"|imza listesi)(?![a-z])")
_NOT_A_SCORE = re.compile(r"(?<![a-z])[ztf] scores?(?![a-z])")
_NOTES_WORD = re.compile(r"(?<![a-z])not(?:lar|lari|u)(?![a-z])")
_ASSESSED = re.compile(r"(?<![a-z])(?:vize|final|quiz|kisa sinav|sinav|odev|proje|lab|laboratuvar|deney|butunleme|but"
                       r"|telafi|make ?up|midterm|exam|homework|hw)")


def _fold_name(text: Any) -> str:
    """A file's name or title as plain lower-case words: "LabGrades_22.10.26.pdf" → "lab grades 22 10 26 pdf",
    "Vize Sonuçları" → "vize sonuclari", "Quiz1Scores" → "quiz 1 scores"."""
    import unicodedata

    s = re.sub(r"(?<=[a-zçğıöşü])(?=[A-ZÇĞİÖŞÜ])", " ", str(text or ""))      # "LabGrades": two words
    s = unicodedata.normalize("NFKD", s.lower().replace("ı", "i"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"(?<=[a-z])(?=[0-9])|(?<=[0-9])(?=[a-z])", " ", s)                   # "grades22", "1grades"
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def private_name(*names: Any) -> bool:
    """Does a file's name or title (or its announcement's title) say it holds grades, scores, results or a list of
    students (EN and TR)?"""
    for name in names:
        s = _NOT_A_SCORE.sub(" ", _fold_name(name))
        if _PRIVATE_NAME.search(s) or (_NOTES_WORD.search(s) and _ASSESSED.search(s)):
            return True
    return False


_ANN_FILE_LINK = re.compile(r"https?://[^\s<>\"]+")


def announcement_files(course_id: str, anns: Any) -> dict[str, dict[str, Any]]:
    """The course files attached to announcements, by their resource id (library._merge_announcement_files names
    them from the links in the announcement's text): {resource id: the announcement}."""
    import hashlib

    out: dict[str, dict[str, Any]] = {}
    for a in anns or []:
        for url in _ANN_FILE_LINK.findall(a.get("body") or ""):
            url = url.rstrip(").,;:!?'\"]")
            m = re.search(r"/announcements/(\d+)/file/(\d+)", url)
            rid = f"ann-{course_id}-{m.group(1)}-{m.group(2)}" if m else \
                f"ann-{course_id}-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:12]}"
            out.setdefault(rid, a)
    return out


def announcement_title(lib: Any, m: Any) -> str:
    """The title of the announcement a course file is attached to ("" for any other file): views.course_detail puts
    it in a course page's file as "ann_title"; for a material row it is looked up."""
    if not isinstance(m, dict):
        return ""
    if "ann_title" in m:
        return str(m.get("ann_title") or "")
    rid = str(m.get("resource_id") or m.get("id") or "")
    if not rid.startswith("ann-") or lib is None:
        return ""
    row = m if m.get("course_id") else (lib.get_material(rid) or {})
    cid = str(row.get("course_id") or "")
    if not cid:
        return ""
    try:
        a = announcement_files(cid, lib.announcements(cid, 1000)).get(rid)
    except Exception:  # noqa: BLE001 - then only its own name says
        log.debug("No announcement for %s", rid, exc_info=True)
        return ""
    return str((a or {}).get("title") or "")


def private_file(lib: Any, m: Any) -> bool:
    """Does this course file's name or title, or its announcement's title, say grades or a class list?"""
    if not isinstance(m, dict):
        return False
    return private_name(m.get("title"), m.get("file_name")) or private_name(announcement_title(lib, m))


def names_allowed(lib: Any, resource_id: str) -> bool:
    """The student said to include this file anyway after the warning about its name ("named-ok:", apart from the
    warning about what it holds: that check still runs once it is here), or after the one about what it holds."""
    return lib.get_meta(f"named-ok:{resource_id}") == "1" or students_allowed(lib, resource_id)


def allow_named(lib: Any, resource_id: str, on: bool = True) -> None:
    import time

    lib.set_meta(f"named-ok:{resource_id}", "1" if on else "")
    lib.set_meta("students-ok-at", str(time.time()))          # (a chat's material is made again: chat._signature)


def name_left_out(lib: Any, m: Any) -> bool:
    """Is this course file (a material row or a course page's file: its "title" and "file_name", its id as
    "resource_id" or "id") kept away from the AI by its name, the student not having added it by hand?"""
    if not private_file(lib, m):
        return False
    rid = str(m.get("resource_id") or m.get("id") or "")
    return not (rid and names_allowed(lib, rid))


def left_out(lib: Any, resource_id: str, path: str = "") -> bool:
    """Is this course file kept away from the AI: its name says grades or a class list (name_left_out, unless
    included after that warning), or it lists students (unless included after that warning)?"""
    m = lib.get_material(resource_id) or {}
    if name_left_out(lib, {**m, "resource_id": resource_id}):
        return True
    return not students_allowed(lib, resource_id) and lists_students(lib, resource_id, path)


# ------------------------------------------------------------------ text extraction
def _xml_text(xml: str, para_tag: str, text_tag: str) -> str:
    paras = []
    for p in re.findall(rf"<{para_tag}\b[^>]*>(.*?)</{para_tag}>", xml, re.S):
        text = "".join(re.findall(rf"<{text_tag}\b[^>]*>(.*?)</{text_tag}>", p, re.S))
        if text.strip():
            paras.append(text)
    import html

    return html.unescape("\n".join(paras))


def extract_pages(path: Path) -> list[str]:
    """Text of each page (PDF), slide (PPTX) or ~page (DOCX/TXT). Empty strings for pages without text."""
    ext = path.suffix.lower().lstrip(".")
    if ext == "pdf":
        import pypdfium2 as pdfium

        with PDFIUM_LOCK:
            pdf = pdfium.PdfDocument(str(path))
            try:
                out = []
                for i in range(len(pdf)):
                    page = pdf[i]
                    tp = page.get_textpage()
                    out.append(re.sub(r"[ \t]+\n", "\n", tp.get_text_range().replace("\r\n", "\n")).strip())
                    tp.close()
                    page.close()
                return out
            finally:
                pdf.close()
    if ext == "pptx":
        with zipfile.ZipFile(path) as z:
            names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                           key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
            out = []
            for n in names:
                text = _xml_text(z.read(n).decode("utf-8", "replace"), "a:p", "a:t")
                notes = n.replace("slides/slide", "notesSlides/notesSlide")
                if notes in z.namelist():
                    extra = _xml_text(z.read(notes).decode("utf-8", "replace"), "a:p", "a:t")
                    if extra.strip():
                        text += "\n[Speaker notes] " + extra
                out.append(text.strip())
            return out
    if ext in ("docx", "txt", "md"):
        if ext == "docx":
            with zipfile.ZipFile(path) as z:
                text = _xml_text(z.read("word/document.xml").decode("utf-8", "replace"), "w:p", "w:t")
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
        chunks, cur = [], ""
        for para in text.split("\n"):                       # ~3000 characters per "page"
            if len(cur) + len(para) > 3000 and cur:
                chunks.append(cur.strip())
                cur = ""
            cur += para + "\n"
        return chunks + ([cur.strip()] if cur.strip() else [])
    return []


PAGE_COPIES = 1500              # page pictures kept (about 150 KB each); beyond that the oldest go


def page_image(pdf_path: Path, page_no: int, width: int = 1280, folder: Optional[Path] = None) -> Optional[Path]:
    """A JPEG of one PDF page (cached under a name that stays the same between runs), for Claude to look at
    diagrams, tables and handwriting. ``folder``: kept there instead of the shared cache (a student's own PDF: its
    pages go when it is removed)."""
    import hashlib

    cache = folder or app_dir() / "cache" / "pages"
    cache.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(str(pdf_path).encode("utf-8")).hexdigest()[:10]
    out = cache / f"{safe_name(pdf_path.stem, 60)}-{key}-{page_no}-{width}.jpg"
    if out.exists() and out.stat().st_mtime >= pdf_path.stat().st_mtime:
        return out
    if folder is None and sum(1 for _ in os.scandir(cache)) > PAGE_COPIES + 100:   # now and then, not for every page
        from .ai import _prune_copies

        _prune_copies(cache, PAGE_COPIES)
    import av
    import pypdfium2 as pdfium

    from .slides import save_jpeg

    with PDFIUM_LOCK:
        if out.exists() and out.stat().st_mtime >= pdf_path.stat().st_mtime:
            return out                                  # drawn by another caller while this one waited: not replaced under a reader
        pdf = pdfium.PdfDocument(str(pdf_path))
        try:
            if not 1 <= page_no <= len(pdf):
                return None
            page = pdf[page_no - 1]
            scale = width / max(1.0, page.get_width())
            arr = page.render(scale=scale, rev_byteorder=True).to_numpy()
            page.close()
        finally:
            pdf.close()
        frame = av.VideoFrame.from_ndarray(arr[:, :, :3].copy(), format="rgb24")
        save_jpeg(frame, out, max_width=width)          # the same page drawn twice at once never shares its file
    return out


# ------------------------------------------------------------------ downloads
PART = ".part"           # a course file being downloaded (renamed when it is complete)
NAME_ROOM = 60           # a course file's name keeps this much before its unit's folder name is shortened
OLD_ROOM = 30            # ... and at least this much in a folder its unit's earlier files are already in
MIN_LABEL = 12           # a unit's folder name keeps at least this much ("Week 05 - Co")


def check_answer(r: requests.Response) -> None:
    """The answer to a file's link: the file, or why it isn't, in words for the student. Only IEULearn's own sign-in
    page means the session ran out (NeedLogin: signing in again helps). A material can also be a link to another
    site: one that wants its own sign-in (OneDrive, Microsoft Forms: login.microsoftonline.com) or a web page is no
    file to download, and signing in to IEULearn again would never change that."""
    from .ieulearn import NeedLogin
    from .net import NetworkError

    final = urlparse(r.url or "")
    host = (final.hostname or "").lower()
    page = "text/html" in r.headers.get("content-type", "")
    if host == LEARN_HOST:
        if "/login" in final.path:
            raise NeedLogin(t("Your IEULearn session has expired."))
        if r.status_code >= 500 or r.status_code == 429:            # the rest of the files would fail the same way
            raise NetworkError(t("IEULearn isn't responding right now (it may be down for maintenance). Try again later."))
        if r.status_code in (404, 410):
            raise RuntimeError(t("This file is no longer on IEULearn (it was removed or replaced). Sync to see the "
                                 "course's files as they are now."))
        if r.status_code in (401, 403):
            raise RuntimeError(t("IEULearn didn't let IEUStudia download this file: you may no longer have access "
                                 "to it. Open the course on learn.ieu.edu.tr to check."))
        if page:
            raise RuntimeError(t("IEULearn showed a page instead of this file: it may have been removed, or its "
                                 "course can't be opened any more. Open the course on learn.ieu.edu.tr to check."))
    elif host:
        if page and "login" in f"{host}{final.path}".lower():
            raise RuntimeError(t("This material is a link to {host}, which wants you to sign in there, so IEUStudia "
                                 "can't download it. Open it from the course's page on learn.ieu.edu.tr.", host=host))
        if r.status_code in (401, 403):
            raise RuntimeError(t("{host} refused this file, so IEUStudia couldn't download it. Open it from the "
                                 "course's page on learn.ieu.edu.tr.", host=host))
        if r.status_code in (404, 410):
            raise RuntimeError(t("This material's link ({host}) leads nowhere any more. Open it from the course's page "
                                 "on learn.ieu.edu.tr, or ask your lecturer.", host=host))
        if r.status_code >= 500 or r.status_code == 429:
            raise RuntimeError(t("{host} isn't responding right now, so this material couldn't be downloaded. Try "
                                 "again later, or open it from the course's page on learn.ieu.edu.tr.", host=host))
        if page:
            raise RuntimeError(t("This material is a link to a web page on {host}, not a file IEUStudia can download. "
                                 "Open it from the course's page on learn.ieu.edu.tr.", host=host))
    r.raise_for_status()


class MaterialStore:
    def __init__(self, services: Any) -> None:
        self._s = services
        self._lock = threading.Lock()
        self._busy: set[str] = set()

    @property
    def lib(self) -> Any:
        return self._s.lib

    def busy(self, resource_id: str) -> bool:
        """Is this file being downloaded right now (by the course page, or an export)?"""
        with self._lock:
            return resource_id in self._busy

    def folder_for(self, material: dict[str, Any]) -> Path:
        course = self.lib.get_course(material["course_id"])
        units = self.lib.units(material["course_id"])
        unit = next((u for u in units if u["unit_id"] == material["unit_id"]), None)
        first = week_starts(units)
        week = unit_week(unit, first) if unit else None
        label = ((f"Week {week:02d} - {unit['title']}" if week else unit["title"]) if unit else
                 "From announcements" if material.get("unit_id") == ANN_UNIT else "Other")
        base = course_dir(self._s.output_root, course, self.lib.courses(True)) / "Materials"
        # the whole path must stay within Windows' limit (see fit_name): under a deep output folder the unit's name
        # gives way first, so its files keep NAME_ROOM characters of their own names (".part" while downloading)
        room = MAX_PATH_CHARS - len(PART) - len(str(base)) - 2 - NAME_ROOM
        new = base / safe_name(label, max(MIN_LABEL, min(90, room)))
        # the unit's earlier files were saved under its folder name as it was before the path limit counted the whole
        # path (90 characters): its new files go there too while that still fits, not to an almost identical second
        # folder ("Week 01 - <88 characters>" beside "Week 01 - <90 characters>"); its files' names then give way a
        # little more (OLD_ROOM of their own at least)
        for m in self.lib.materials(material["course_id"], include_gone=True):
            if m.get("unit_id") != material.get("unit_id") or not m.get("local_path"):
                continue
            old = Path(m["local_path"]).parent
            if (old != new and old.parent == base and old.name.startswith(new.name.rstrip(" .-"))
                    and len(str(old)) + 2 + OLD_ROOM + len(PART) <= MAX_PATH_CHARS):
                return old
            break
        return new

    def target_path(self, material: dict[str, Any]) -> Path:
        """Where a course file is saved: its own name (a long one is shortened before the extension, which Windows
        needs to open it, also to keep the whole path within Windows' limit), and the IEULearn id added when another
        file of the course already has that name. Raises outputs.writer.PathTooLong (with what to do) when the output
        folder is too deep for any name."""
        name = material.get("file_name") or f"{material['title']}.{material.get('ext') or 'bin'}"
        if material.get("ext") and not name.lower().endswith("." + material["ext"]):
            name += "." + material["ext"]
        stem, ext = os.path.splitext(name)
        ext = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]', "", ext)[:12]
        folder = self.folder_for(material)
        path = folder / fit_name(folder, stem, ext, 120, spare=len(PART))
        others = self.lib.materials(material.get("course_id"), include_gone=True)
        taken = {os.path.normcase(m["local_path"]) for m in others
                 if m.get("local_path") and m.get("resource_id") != material.get("resource_id")}
        if os.path.normcase(str(path)) in taken:
            rid = f" ({material.get('resource_id')}){ext}"
            path = folder / fit_name(folder, stem, rid, 100 + len(rid) - len(ext), spare=len(PART))
        return path

    def download(self, resource_id: str, session: requests.Session,
                 progress: Callable[[int, int], None] = lambda a, b: None,
                 cancel: Optional[threading.Event] = None) -> Path:
        m = self.lib.get_material(resource_id)
        if m is None:
            raise RuntimeError(t("This material is no longer listed on IEULearn."))
        with self._lock:
            if resource_id in self._busy:
                raise RuntimeError(t("Already downloading."))
            self._busy.add(resource_id)
        part: Optional[Path] = None
        try:
            dest = self.target_path(m)
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = dest.with_name(dest.name + ".part")
            # IEULearn gives a file two addresses: its download link and its own (the one it opens in the browser).
            # When the download link no longer gives the file (gone, refused, a page instead), the other is tried
            # before the first one's reason is said; a sign-in that ran out or IEULearn being down is said at once
            links = list(dict.fromkeys(u for u in (m.get("download_url"), m.get("url")) if u))
            if not links:
                raise RuntimeError(t("This material is no longer listed on IEULearn."))
            first: Optional[RuntimeError] = None
            for n, url in enumerate(links):
                r = session.get(urljoin(f"https://{LEARN_HOST}/", url), stream=True, timeout=60)
                try:
                    check_answer(r)
                except RuntimeError as exc:
                    getattr(r, "close", lambda: None)()        # (the answer's connection goes back)
                    first = first or exc
                    if n + 1 < len(links):
                        log.info("A course file's download link didn't give the file (%s); trying its other link", exc)
                        continue
                    raise first from None
                except BaseException:
                    getattr(r, "close", lambda: None)()        # (the answer's connection goes back)
                    raise
                if n:
                    log.info("A course file came from its other link")
                break
            with r:
                total = int(r.headers.get("content-length") or 0)
                done = 0
                try:
                    with open(part, "wb") as f:
                        for chunk in r.iter_content(256 * 1024):
                            check(cancel)
                            f.write(chunk)
                            done += len(chunk)
                            progress(done, total)
                except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
                    from .net import NetworkError        # (it stopped halfway: not a raw "HTTPSConnectionPool(...)")

                    host = urlparse(r.url or "").hostname or LEARN_HOST
                    err = NetworkError(t("The connection to {host} broke off during the download. Check your internet "
                                         "connection.", host=host))
                    err.host = host
                    raise err from exc
            os.replace(part, dest)
            self.lib.set_material_file(resource_id, str(dest), dest.stat().st_size, m.get("url") or "")
            log.info("Downloaded %s (%d KB)", dest.name, dest.stat().st_size // 1024)
            return dest
        finally:
            with self._lock:
                self._busy.discard(resource_id)
            if part is not None and part.exists():             # an interrupted download leaves nothing behind
                try:
                    part.unlink()
                except OSError:
                    pass

    def index_text(self, resource_id: str) -> int:
        """Extract and index the text of a downloaded material; returns the number of pages."""
        m = self.lib.get_material(resource_id)
        if not m or not m.get("local_path") or not os.path.isfile(m["local_path"]):
            return 0
        path = Path(m["local_path"])
        if path.suffix.lower().lstrip(".") not in TEXT_KINDS:
            self.lib.set_material_text(resource_id, [], "unsupported")
            return 0
        try:
            pages = extract_pages(path)
        except Exception as exc:  # noqa: BLE001 - a broken file must not stop the rest
            log.warning("Text extraction failed for %s: %s", path.name, exc)
            self.lib.set_material_text(resource_id, [], "failed")
            return 0
        self.lib.set_material_text(resource_id, pages, "done" if any(p.strip() for p in pages) else "no-text")
        return len(pages)
