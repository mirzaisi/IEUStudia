"""A file's page cited in a chat answer ("[Week11_Student.pdf p.2]", the owner 16 Dec: it read as plain text): a chip
that opens the chat's file viewer at that page. Which file it is: one the student added to the chat first, else one of
the course's files, by its name, title or label (no case, no extension, "_" and spaces alike)."""
from __future__ import annotations

import json
import re
import types
from pathlib import Path

import pytest

from studia import chatfiles, chatinputs

WEB = Path(__file__).resolve().parents[1] / "src" / "studia" / "web"
CID = "0123456789ab"                       # (a chat's id: 12 hex digits, as chat-files wants)


class Lib:
    def __init__(self, course_id: str, materials: list[dict]):
        self.chat = {"id": CID, "course_id": course_id, "scope": {}}
        self._materials = materials

    def get_chat(self, chat_id):
        return self.chat if chat_id == CID else None

    def materials(self, course_id=None, include_gone=False):
        return [m for m in self._materials if m["course_id"] == course_id]


def svc(course_id="17933", materials=()):
    return types.SimpleNamespace(lib=Lib(course_id, list(materials)), _model_of=lambda chat: "")


def upload(target: str, uid: str, name: str) -> None:
    box = chatfiles.folder(target) / uid
    box.mkdir(parents=True, exist_ok=True)
    (box / "meta.json").write_text(json.dumps({"id": uid, "name": name, "kind": "pdf", "ext": "pdf", "added": 1}),
                                   encoding="utf-8")


MATS = [{"resource_id": "m1", "course_id": "17933", "file_name": "Week11_Student.pdf", "title": "Week 11 Student", "ext": "pdf"},
        {"resource_id": "m2", "course_id": "17933", "file_name": "", "title": "Bayes examples", "ext": "pptx"},
        {"resource_id": "m3", "course_id": "99999", "file_name": "Other.pdf", "title": "Other", "ext": "pdf"}]


def test_a_course_file_is_found_by_its_name_title_or_label():
    s = svc(materials=MATS)
    assert chatinputs.cite_ref(s, CID, "Week11_Student.pdf") == "material:m1"
    assert chatinputs.cite_ref(s, CID, "week11 student") == "material:m1"                 # case, "_", no extension
    assert chatinputs.cite_ref(s, CID, "Bayes examples.pptx") == "material:m2"            # its label (title + ext)
    with pytest.raises(RuntimeError, match="isn't among this chat's files"):
        chatinputs.cite_ref(s, CID, "Other.pdf")                                         # another course's file


def test_a_file_the_student_added_comes_first_and_a_general_chat_has_only_those():
    upload(CID, "u1", "Week11_Student.pdf")
    assert chatinputs.cite_ref(svc(materials=MATS), CID, "Week11_Student.pdf") == "upload:u1"
    assert chatinputs.cite_ref(svc(course_id="", materials=MATS), CID, "week11_student") == "upload:u1"
    with pytest.raises(RuntimeError):
        chatinputs.cite_ref(svc(course_id="", materials=MATS), CID, "Bayes examples.pptx")


def test_the_answer_draws_a_chip_for_a_files_page_only_in_a_chat():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    rx = re.search(r"const FILE_CITE = (/.*/i);", js).group(1)
    # (5.0.1: in notes a file's page is a chip too, one that only says it: opts.files decides whether it opens)
    assert "fileCites(a, hold, opts.days, opts)" in js and "if (!opts.files) return `<span class=\"cite file static\"" in js
    assert js.count("cites: true, files: true") == 3                 # a question, an answer, a waiting quote
    assert "mdToHtml(shown.md, { cites: true, streaming" in js       # (a lecture's notes: no chip, no chat to open it in)
    assert '"cite-file": (el) =>' in js and "St.chatOpenCite = async (name, page)" in (WEB / "chatfiles.js").read_text(encoding="utf-8")
    assert rx.startswith("/^(.{1,120}?\\.(?:pdf|pptx?|docx?|txt|md))")


@pytest.mark.parametrize("text, chip", [
    ("[Week11_Student.pdf p.2]", ["Week11_Student.pdf", "2"]),
    ("[notes.pdf pp.3–4]", ["notes.pdf", "3"]),
    ("[Week06_Student.pdf p.14 (on screen at P2 14:05)]", ["Week06_Student.pdf", "14"]),
    ("[Bayes examples.pptx slide 5]", ["Bayes examples.pptx", "5"]),
    ("[see the slides]", None),
])
def test_which_brackets_become_a_files_chip(text, chip):
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("node is not installed")
    js = (WEB / "app.js").read_text(encoding="utf-8")
    rx = re.search(r"const FILE_CITE = (/.*/i);", js).group(1)
    out = subprocess.run(["node", "-e", f"const m = {rx}.exec({json.dumps(text[1:-1])}); console.log(JSON.stringify(m && [m[1].trim(), m[2] || '1']))"],
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert json.loads(out.stdout) == chip
