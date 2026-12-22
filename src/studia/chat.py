"""Free chat with Claude about the student's lectures: one class day, or several days of a course.

A chat's material (instructions + compact transcripts, optionally slide images) is fixed when it starts.
While a chat is in use it keeps one Claude Code process, so follow-up questions read the lectures from
Claude's prompt cache instead of paying for them again. Idle processes are closed after a while; the next
question then starts a fresh process that receives the slides and the earlier conversation again (as text), so
the process is kept for most of the hour Claude Code keeps a subscription's cache.
"""

from __future__ import annotations

import datetime as dt
import glob
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any, Optional

from . import (ai, aiuse, aiwait, appconfig, chatauto, chatfiles, chatintent, chatlimits, chatread, chatslides, effort,
               lookups, memory, notices, slidepages, store, unsure)
from .cancel import STOPPED_EARLY, Cancelled
from .catchup import no_sound
from .domain import Course, Recording
from .i18n import date_long, date_short, language, t, tn
from .knowledge import course_brief, course_now, retrieve
from .outputs.ai_copy import SCREEN_LINES_NAMED, Names, Row, compact_day, part_rows, slide_pictures, with_mark
from .outputs.common import course_display, kind_label, long_date, time_range
from .outputs.markdown import part_views
from .outputs.mathmd import dollar_math
from .outputs.writer import atomic_write, course_dir, safe_name
from .callpool import spawn

log = logging.getLogger("studia")

# a question that starts with a Markdown block (a quote from "Ask about this", a list, a heading, code, a table or a
# formula pasted from an answer): an export puts it under "You:", not on that line, so the block is drawn as one
QUESTION_BLOCK = re.compile(r"\s*(?:>|#{1,6}\s|[-*+]\s|\d+[.)]\s|```|~~~|\||\$\$)")

MAX_CONTEXT_TOKENS = 900_000      # a chat's material at most; each AI's own share of its window comes first
                                  # (chatlimits: 850k on Claude Sonnet and Opus, 160k on Haiku, 80% of ChatGPT's)
MAX_SLIDES = 500                  # pictures per chat at most (each AI's own limit first: chatlimits.Limits.pictures)
INSTRUCTION_TOKENS = 400          # the notes on the slides and files in the instructions (plus 60 a file for the list
                                  # of what the AI got of each)
NATIVE_PAGES = 100                # a PDF sent whole as a file: at most this many pages (Claude's limit on 200k models)
NATIVE_BYTES = 20 * 1024 * 1024   # and at most this big
IDLE_CLOSE_S = 3300               # Claude Code keeps a subscription's prompt cache for an hour: a question after a
                                  # break still reads the slides and the conversation from it in the same process
MAX_LIVE = 2                      # Claude Code processes kept open at once (~160 MB of memory each while idle)
MODELS = ("haiku", "sonnet", "opus")
PICK_AS = {"codex": "chatgpt"}     # a chat's own model is kept per AI (scope "models"); the Codex CLI shares ChatGPT's
FOCUS = ("full", "highlights", "course")      # course: every lecture's full transcript (read in parts first when it
                                              # doesn't fit whole) + the chosen files + search per question
EMIT_EVERY_S = 0.08
SAVE_EVERY_S = 3.0
READING_SAVE_S = 5.0              # how far "Read everything" got, kept with the answer (said after a restart)
ADDED_TEXT_TOKENS = 30_000        # files added to a chat with a live Claude process go with the next question up to
ADDED_PICTURES = 20               # this much text and this many pictures (more: a new process, which budgets them)
BUILT_KEEP = 6                    # chats' material kept once built (context): a whole course's is a few MB of text
PREVIEWS_KEEP = 3                 # and a new chat's, built for its line while the question is typed (kept apart)


_CITES_LECTURE = re.compile(r"[\[(][^\])\n]{0,40}?\bL\d{1,3}\b")    # an answer's "[L2 P1 05:10]" (app.js citeGroup)
MISSING_NAMED = 3                # the chosen files not on this PC named in their notice ("and 6 more")
LOCAL_MADE_CHARS = 2_000         # the offline model's share of a plan or sheet a question is about (made.py)
LEVEL_NAMES = (*effort.LEVELS, *effort.LOCAL_LEVELS)


def _set_level(session: Any, level: str) -> None:
    """A ChatGPT or offline chat's level for its next question (Claude's process keeps its own)."""
    if hasattr(session, "think"):
        session.think = level == "on"
    elif hasattr(session, "effort"):
        session.effort = level


# what the chat's AI is told it may draw (may_draw): the chat page draws such a block in a sandbox without the
# internet (web/chatdraw.js)
DRAW_LINE = ("- You can draw. For a circuit, a graph, a diagram, a timeline, a figure like a table, or a small "
             "interactive demo (a slider that changes a function, say), you may add ONE fenced block next to your "
             "explanation: ```svg with a single self-contained <svg> element that has a viewBox, or ```html with a "
             "self-contained page (inline CSS and JavaScript only; no external files, fonts, images, links or network, "
             "which are blocked). The app draws it in the answer. Size it for about 700 px wide. Do it only when a "
             "picture really helps, never in a quiz. A plain table stays a Markdown table, and HTML or SVG code the "
             "student should read rather than see drawn goes in a ```text block. Style it with the app's classes, no "
             "colours or sizes of your own (the app paints them, light or dark): shapes box (<rect class=\"box "
             "blue\">), group (area round related parts), dot; lines wire, arrow (head added), dash, axis, grid, "
             "curve, area; text title, label, note, value. A hue on a shape, text or <g>: blue, orange, green, red, "
             "purple, teal, gray; two or three per drawing. In ```html, CSS may use var(--ink), var(--muted), "
             "var(--blue)... Labels set apart from lines and from each other, never on top of them. Write a formula "
             "in a label as LaTeX between $ signs (<text>$V = IR$</text>): the app typesets it.")


# how long an answer is: sized to the question (5.0: a plain question had about nine screens of answer). (5.0.1, the
# owner's last chats: one-line questions still got headings and several sections) the short case said in plain
# numbers, with an example, and headings kept for long explanations or when asked
SIZE_LINE = ("- Size the answer to the question. A short or simple question gets a short, focused answer: a one-line "
             "question (what is X, why, which one, is this right) gets 1 to 4 plain sentences or a short list, with no "
             "headings, no bold titles and no closing summary; e.g. \"What does KVL say?\" gets two sentences and its "
             "formula. Use headings only in a long explanation the student asked for (explain in detail, a whole topic "
             "or week, a full solution) or when they ask for them. Go into depth (sections, tables, worked examples, "
             "drawings) only when the student asks for it or the question can't be answered well without it. When "
             "there is clearly more worth knowing, end with one short line offering it (a worked example, the "
             "derivation, the lecturer's own example).")


def may_draw(local: bool) -> bool:
    """Whether the chat's AI is told it may draw: not the offline model, and only where the app's window shows drawings
    safely (drawing.guarded(): WebView2 on Windows with its guards in)."""
    from . import drawing

    return not local and drawing.guarded()


# the question card (r4-chat, 5.0): a real choice is asked with options the student picks (web/chatactions.js); their
# picks come back as their next message, in words
ASK_LINE = ("- When a real choice blocks a good answer and the conversation{course} does not settle it (which quiz or exam, "
            "which weeks, what level, what kind of help, or a message like \"what are these?\" that could point to "
            "several things), ask instead of guessing: one short sentence, then ONE "
            "```ieustudia block holding {{\"action\": \"ask\", \"questions\": [{{\"q\": \"Which quiz is it for?\", "
            "\"options\": [\"Quiz 3 (recommended)\", \"Midterm\"]}}]}}: 1 to 3 questions, each with 2 to 4 short options; "
            "put the option you recommend first and mark it so in the student's language, e.g. \"(recommended)\", "
            "\"(önerilen)\" (the app adds Other for their own words; add \"multi\": true when several may be picked). "
            "The app shows it as a card with buttons and their picks come back as their next message. Ask BEFORE "
            "writing a long answer that a wrong guess would waste, never after it in prose. Don't ask when one reading "
            "is clearly meant (a short question about a term or a figure just shown is answered), never in every "
            "reply, never with \"now\", and never about what they already said.")


def ask_questions(block: dict[str, Any]) -> list[dict[str, Any]]:
    """A question card's questions as the page draws them (web/chatactions.js askOf, the same rules): 1 to 3, each with
    its words and 2 to 4 options. Also taken as an AI writes it otherwise: one question at the top
    ({"question", "options"}), "question"/"text" for "q", "choices" for "options", options as {"label"} objects."""
    raw = block.get("questions")
    if not isinstance(raw, list):
        raw = [block] if any(k in block for k in ("q", "question", "options", "choices")) else []
    out = []
    for q in raw[:3]:
        if not isinstance(q, dict):
            continue
        words = str(q.get("q") or q.get("question") or q.get("text") or "").strip()[:200]
        opts = q.get("options") if isinstance(q.get("options"), list) else q.get("choices")
        names = []
        for o in opts if isinstance(opts, list) else []:
            o = (o.get("label") or o.get("text") or o.get("value") or "") if isinstance(o, dict) else o
            o = str(o or "").strip()[:120]
            if o:
                names.append(o)
        if words and len(names[:4]) >= 2:
            out.append({"q": words, "options": names[:4], "multi": bool(q.get("multi"))})
    return out


def system_prompt(n_days: int, focus: str, slides: bool, draw: bool = False, material: str = "lectures",
                  tools: bool = True) -> str:
    """The chat's instructions. ``material``: "lectures" (a course chat with transcribed lectures), "course" (a course
    none of whose lectures is transcribed yet: its information and files only) or "plain" (no course: a general
    chat). ``tools``: the app's lookups are offered (a course chat: all of lookups.NAMES; the plain chat: find_video;
    not to the offline model)."""
    if material == "plain":
        return "\n".join([
            "You are a friendly, precise study assistant for a university engineering student. This chat is not about "
            "one of their courses: answer from general knowledge, correctly and clearly, and say when you are unsure.",
            "",
            "How to answer:",
            "- Answer directly and concisely in Markdown; formulas in LaTeX: $...$ in a sentence, $$...$$ on lines of "
            "their own for a displayed formula (not \\(...\\) or \\[...\\]). Use lists or tables when they help.",
            SIZE_LINE,
            *([DRAW_LINE] if draw else []),
            "- Reply in the language the student writes in.",
            "- " + notices.ALERTS_MD,
            "",
            "You are inside the IEUStudia app. " + ASK_LINE.format(course="")[2:],
            *([PLAIN_CAN_LINE, FIND_LINE] if tools else []),
        ])
    if material == "course":
        return "\n".join([
            "You are a friendly, precise study assistant for a university engineering student, chatting about one of "
            "their courses. None of its lectures is transcribed yet, so you have no lecture: you have what is under "
            "COURSE (learning outcomes, weekly plan, quizzes and exams, announcements) and the course files when they "
            "are given. Answer from those and from general knowledge, and say plainly which is which. When a question "
            "needs what the lecturer said in class, say once that transcribing the lectures would let you answer it.",
            "",
            "Some questions come with passages from the course files (slides, PDFs), found by keyword search: use the "
            "relevant ones and cite them as labelled, e.g. [Week05_Student.pdf p.12].",
            "",
            "How to answer:",
            "- Answer directly and concisely in Markdown; formulas in LaTeX: $...$ in a sentence, $$...$$ on lines of "
            "their own for a displayed formula (not \\(...\\) or \\[...\\]). Use lists or tables when they help.",
            SIZE_LINE,
            *([DRAW_LINE] if draw else []),
            "- For questions about quizzes or exams, first say what COURSE and the files say, then your own prediction, "
            "clearly labelled as a prediction.",
            "- Reply in the language the student writes in.",
            "- " + notices.ALERTS_MD,
            *app_lines(tools),
        ])
    multi = n_days > 1
    cite = "[L2 P1 05:10] (lecture, part, time)" if multi else "[P2 14:05] (part, time)"
    fmt = ("Format: a line starting with '#' begins a lecture" + (" (L1, L2, … in date order)" if multi else "")
           + ", '## Part N (hh:mm–hh:mm)' begins one recording of it, and every paragraph starts with [mm:ss] "
           "from the start of that part. ⭐ marks moments the lecturer emphasised (exam, quiz, important, homework, "
           "deadlines); ⚠ marks audio that was hard to understand; " + unsure.AI_NOTE + ".")
    if slides:                                   # (a captured slide's names: outputs/ai_copy.py, slidepages.py)
        at = "L2 P1 05:10" if multi else "P2 14:05"
        fmt += (" Slides captured from the lecture video have no numbers of their own: there is no \"slide N\". A "
                "captured slide that shows a page of a course file is named by that page, with the same label that "
                "page has wherever the course files are given, e.g. (Week06_Student.pdf p.14), so the two always mean the "
                "same page; one that matches no page is named by the moment it came on screen, e.g. "
                f"(screen at {at}). Such a mark at the start of a paragraph says what was on screen from there on, "
                "until the next one. The slide images are attached to the student's first message, each labelled "
                f"the same way with the moment it came on screen, e.g. [Week06_Student.pdf p.14 (on screen at {at})] "
                f"or [Screen at {at}]. Cite a slide by its page, [Week06_Student.pdf p.14], or by its moment, [{at}].")
    fmt += " " + SCREEN_LINES_NAMED              # (the screen timeline's lines: outputs/ai_copy.py)
    lines = [
        "You are a friendly, precise study assistant for a university engineering student, chatting about the "
        "student's own lectures. They are given below as automatic speech-recognition transcripts: mostly English, "
        "with Turkish passages tagged [TR]. Names, symbols and formulas may be misheard — fix obvious errors from "
        "context and say when you are guessing.",
        "",
        fmt,
    ]
    if focus == "highlights":
        lines += ["", "Only the moments the lecturer emphasised (⭐) are included, not the full lectures; say so "
                      "when a question needs more than that."]
    lines += [
        "",
        "Under COURSE you get the course's learning outcomes (LO1, LO2, …), its weekly plan, its quizzes and exams (with "
        "the weeks and outcomes each covers and where those weeks come from: when they are only the app's guess, say so "
        "and look for what the lecturer said), what the student already made in the app, and the latest announcements. "
        "Some questions come with the text of one of those, or with passages "
        "from the course files (slides, PDFs) and from other lectures, found by keyword search: use the relevant ones "
        "and cite them as labelled, e.g. [Week05_Student.pdf p.12].",
        "",
        "How to answer:",
        "- Answer directly and concisely in Markdown; formulas in LaTeX: $...$ in a sentence, $$...$$ on lines of their "
        "own for a displayed formula (not \\(...\\) or \\[...\\]). Use lists or tables when they help.",
        SIZE_LINE,
        *([DRAW_LINE] if draw else []),
        f"- Base answers on the lectures and cite the moments you rely on as {cite}, so the student can jump there.",
        "- If the lectures do not cover something, say so; you may then answer from general knowledge, clearly "
        "labelled as such.",
        "- For questions about quizzes or exams, first list what the lecturer explicitly said (brief quotes with "
        "citations), then give your own prediction, clearly labelled as a prediction.",
        "- Reply in the language the student writes in.",
        "- " + notices.ALERTS_MD,
    ]
    return "\n".join(lines + app_lines(tools))


def app_lines(tools: bool = True) -> list[str]:
    """What a course chat's AI is told about the app's actions: the ```ieustudia blocks (web/chatactions.js), the
    question card among them, and the lookups (``tools``: lookups.NAMES)."""
    return [
        "",
        *([CAN_LINE, LOOKUP_LINE] if tools else []),
        "You are inside the IEUStudia app, which can do things for the student. You tell it with a block like this at "
        "the end of your answer:",
        "```ieustudia",
        '{"action": "video_plan", "weeks": [4, 5], "focus": "Quiz 2", "topics": ["Thevenin equivalent circuit", '
        '"Norton equivalent circuit", "maximum power transfer"]}',
        "```",
        "- When the student's latest message clearly asks you to make something the app makes (a video study plan, a "
        "study guide, a cheatsheet, a practice quiz, flashcards, an exam review sheet), e.g. \"make a video study plan "
        "for this\", write exactly ONE block for it with \"now\": true: the app starts it at once and shows what it "
        "used. Work its values out from the whole conversation and COURSE: the quiz or exam as focus with ALL the weeks "
        "it covers (the one the conversation is about: after questions on Quiz 3 it is Quiz 3, never the final or the "
        "next exam; no focus when they named only weeks or a topic), the topics you found as topics (at most 4), what "
        "the student finds hard as \"hard\" (a short phrase), and only "
        "if the student said them \"minutes\" (the most video time), \"length\" or \"questions\"; for videos \"own\": true "
        "only when they ask for parts of their own lectures (recordings) too (videos are from YouTube otherwise). Then say in one short "
        "sentence that it is starting, nothing more: no notes, warnings or lists (the app shows what it used). A video "
        "study plan asked for this way (the app calls it Videos: \"make videos for Quiz 3\") is the full plan for that "
        "quiz or exam and its weeks; add \"quick\": true only when they ask for just a few videos on a topic. If you "
        "cannot tell which quiz or exam or which weeks they mean, write no \"now\" block and do not write the plan or "
        "sheet yourself: ask with one \"ask\" block (below) whose options are the quizzes and exams or weeks under "
        "COURSE.",
        "- Otherwise the blocks are suggestions the student may press. After an answer about a quiz, an exam, a week or "
        "a topic, you may end with up to 3 blocks for the most useful next steps (each a different action or kind), "
        "without \"now\"; when nothing would clearly help, write none.",
        "- \"now\" goes only with video_plan, prep_pack and make. Never write it unless the student clearly asked for "
        "that thing, and never say that you started, made or saved anything unless you wrote \"now\": true for it.",
        "Actions (all for this course): video_plan (YouTube videos for weeks, checked through their transcripts; "
        "weeks, focus, topics: the 2-4 things to learn that you worked out, each a short name in English as one would "
        "search YouTube for it), prep_pack (a written exam review sheet: key ideas, formulas, practice; weeks, focus), "
        "make (the Make window, filled: kind \"guide\" (a study guide; \"length\": \"short\" or \"full\"), \"sheet\" (a "
        "cheatsheet), \"quiz\" (\"questions\": how many), \"cards\" or \"videos\"; weeks, focus), get_ready (checklist for an assessment; "
        "focus), exam_weeks (save which weeks an assessment covers, when you worked them out and COURSE has others or "
        "only a guess; focus, weeks), transcribe (lectures of weeks, or of one date YYYY-MM-DD), download_files (weeks), study_notes "
        "(date), open_lecture (date, part, at \"mm:ss\"), weekly_digest, calendar (put the announced quizzes and "
        "exams in the student's calendar), sync_course (check IEULearn, transcribe and download what is missing). "
        "Use the week numbers and assessment names exactly as listed under COURSE. With a focus, weeks are ALL the weeks "
        "that assessment covers: pressing the button saves them for it in the whole app. For a quiz or exam that is not "
        "under COURSE, give the name the student uses as focus, and its day as \"date\": \"YYYY-MM-DD\" when it is known.",
        ASK_LINE.format(course=" and COURSE"),
    ]


_ACTS = threading.Lock()                      # ChatService.act: a "now" block is claimed once
_BLOCK = re.compile(r"```ieustudia\s*([\s\S]*?)```")
NOW_ACTIONS = ("video_plan", "prep_pack", "make")


MADE_KEEP = 30                                # what was made from a chat, listed in it (note_made): the latest this many

# The app's lookups the AI may ask for in an answer (w-chat): the answer stops at the block, the app looks it up and
# sends the results as the next turn, and the answer goes on (ChatService._use_tools). The owner's chat of 18 Dec: "is
# there a good YouTube video for this question?" got "I can't look at YouTube myself" and channel names from memory,
# while the app searches YouTube and checks videos through their captions (video plans, Quick videos).
# (v501-more, the owner's list, item 16: "the tools should be generalized and usable in every kind of thing") the
# course's lookups beside it, read-only and without AI: its transcripts and files, a file's pages, a quiz or exam, the
# student's practice mistakes, what a week taught (lookups.py). The plain chat and the offline model: find_video only,
# and none (system_prompt's ``tools``).
TOOLS = lookups.NAMES
TOOL_ROUNDS = 2
TOOL_PER_ROUND = 3            # the lookups one message may ask for at once...
TOOL_MOST = 4                 # ...and in one answer (each result stays in the conversation: kept small, lookups.py)
LOOKUP_STOP_S = 30.0          # a lookup stopped (Stop, Steer) ends after the YouTube request it is in (20 s at most)
TOOL_RESULTS_HEAD = ("(From the app, not the student: the results of what you asked it to look up. Go on with your "
                     "answer from here, in the student's language, without repeating what you already wrote; cite "
                     "pages and moments as labelled. For videos: recommend the best one or two as Markdown links, say "
                     "in a line why each fits and where to start. Never name a video, channel, page or result that "
                     "isn't in these results.)")

# What the app does, so the AI never says it can't (w-chat): a compact list, the actions' details follow in app_lines
CAN_LINE = ("- The app does these things for the student, so never say you can't do them or that you have no access: "
            "look things up (below: YouTube videos, the course's lectures, files and exams, the student's practice "
            "mistakes), make video study plans, study guides, cheatsheets, "
            "practice quizzes and flashcards, open a lecture at a moment, transcribe lectures, download the course's "
            "files, sync the course with IEULearn, and put quizzes and exams in the calendar. What you can't do is "
            "browse other websites: say so only for that.")
PLAIN_CAN_LINE = ("- The app can find and check YouTube videos for the student (find_video, below), so never say you "
                  "can't look at YouTube. Video study plans, study guides, quizzes and the lectures are made in a chat "
                  "of one of the student's courses: say so when they ask for one here.")
FIND_LINE = ("- To find a YouTube video yourself (the student asks for one, even a single one, or one would clearly "
             "help), write one block ```ieustudia {\"action\": \"find_video\", \"topic\": \"common emitter amplifier "
             "small signal analysis solved example\"}``` (topic: a short search in English, as one would type it on "
             "YouTube, or in Turkish for Turkish videos) and end your message right after it. The app searches YouTube, "
             "checks the best videos through their captions and gives you the results; you then go on with your "
             "answer. Never make up a video, a channel or a link.")
# a course chat's: every lookup (lookups.py), one line each
LOOKUP_LINE = ("- To look something up, end your message with one block per lookup (at most 3), e.g. ```ieustudia "
               "{\"action\": \"find_video\", \"topic\": \"common emitter amplifier solved example\"}```: the app gives you "
               "the results and you go on. Use one when the student asks (even for a single video) or it clearly helps, "
               "not for what is given above. Never make up a video, link, page or result. Lookups:\n"
               "  find_video (topic: a short YouTube search, English or Turkish; the best videos are checked through "
               "their captions)\n"
               "  search (query: words in the course's lecture transcripts and files)\n"
               "  files (week, or none: the course's files and their pages)\n"
               "  read_page (file, page, to: up to 2 pages more)\n"
               "  exam (name: a quiz or exam's day, weeks, topics, grade share, what the lecturer said of it)\n"
               "  mistakes (focus, optional: the student's missed practice questions, weak topics)\n"
               "  taught (week: what its classes covered: file pages shown, what was stressed)")


# (r3-chat2, the owner's list, items 16 and 18) a Teach me this chat has the app's abilities too: what it does, the
# lookups (find_video among them: asked for a video, it never says it can't), the question card, drawing and the
# student's memory. Its instructions are kept with it (teach.build); these go in each time they are put together
# (teach_system), after its "How to teach" rules and before its material, so every Teach chat shares that beginning and
# an older one gets them too; the memory goes at the very end, as in a course chat.
TEACH_CAN_LINE = ("- You are inside the IEUStudia app, which does things for the student, so never say you can't do "
                  "them or that you have no access: it looks things up (below: YouTube videos, the course's lectures, "
                  "files and exams, the student's practice mistakes) and makes video study plans, study guides, "
                  "cheatsheets, practice quizzes and flashcards. What you can't do is browse other websites: say so "
                  "only for that. When the student asks for one of the things it makes, say in one sentence that the "
                  "app makes it and end with ONE block ```ieustudia {\"action\": \"make\", \"kind\": \"quiz\"}``` (kind: "
                  "\"guide\", \"sheet\", \"quiz\", \"cards\" or \"videos\"): the app shows it as a button that opens Make.")
TEACH_RULES_END = "- Reply in the language the student writes in."      # (teach.SYSTEM's last rule)
# (5.1.0, F7, the owner's finals list: "hint first, don't give the answer" inside Teach me this, no new button) what the
# student tries in a Teach chat is met with a gentle ladder: a hint, a bigger hint, one worked step, and the whole
# answer only when they ask for it. A tutor that hands over answers can lower exam results (Bastani et al. 2025, see
# teach.CHECK_RULE); one that makes the student do the thinking avoided that. Explaining the idea itself, and the app's
# lookups, are answered in full at once: the ladder is for questions the student is trying to solve. Every model gets
# it, the offline one too (it is a few lines), and older Teach chats as well (it goes in each time, teach_system).
TEACH_GUIDE_LINE = (
    "- Guide, don't hand over answers (students learn more when they are helped to find an answer than when they are "
    "given it): when the student tries a question (your check question, an exercise from the course, a problem of "
    "their own) or asks how to solve one, don't solve it for them at once. Go one step up this ladder per message, each "
    "short and ending by handing it back to them: 1) a hint: the idea, rule or formula that unlocks it, or ask what "
    "they tried; 2) a bigger hint: set up the first step for them to finish; 3) a worked step: do one step fully and "
    "leave the rest to them; 4) the whole worked answer, only when they ask for it (\"show me the answer\", \"just tell "
    "me\", \"cevabı söyle\") or are still stuck after the worked step. A right answer: say so and why in a line, then go "
    "on. A wrong one: point to the first thing that went wrong, without fixing the rest for them. When the words they "
    "picked are themselves an exercise, teach the idea with the material's own worked example, then give them the "
    "exercise back with its first hint. Explaining an idea, defining a term and looking something up (what the "
    "lecturer said, a page, a video) are answered in full at once.")


def teach_lines(local: bool) -> str:
    """What a Teach me this chat is told about the app (the offline model gets no lookups: only the hint ladder and
    the question card)."""
    return "\n".join([*([] if local else [TEACH_CAN_LINE, LOOKUP_LINE]), TEACH_GUIDE_LINE,
                      *([DRAW_LINE] if may_draw(local) else []), ASK_LINE.format(course="")])


def teach_system(system: str, local: bool, memo: str = "") -> str:
    """A Teach me this chat's instructions as they go: its kept ones (teach.build) with the app's lines after its rules
    (or at the end, for instructions of another shape) and the student's memory at the very end. A chat kept before
    5.1.0 has its check question's old rule (its answer given right after it) changed to the new one here (F7)."""
    from .teach import CHECK_RULE, OLD_CHECK_RULE

    system = system.replace(OLD_CHECK_RULE, CHECK_RULE)
    lines = teach_lines(local)
    head, end, rest = system.partition(TEACH_RULES_END)
    out = f"{head}{end}\n{lines}{rest}" if end else f"{system}\n\n{lines}"
    return out + (f"\n\n{memo}" if memo else "")


def tool_blocks(text: str) -> list[dict[str, Any]]:
    """The lookups an answer asks for (TOOLS), at most TOOL_PER_ROUND."""
    return [b for b in _blocks(text) if b.get("action") in TOOLS][:TOOL_PER_ROUND]


def without_tools(text: str, actions: tuple[str, ...] = TOOLS) -> str:
    """An answer without its lookup blocks (``actions``; the rest of its blocks stay)."""
    def keep(m: "re.Match[str]") -> str:
        try:
            a = json.loads(m.group(1).strip())
        except ValueError:
            return m.group(0)
        return "" if isinstance(a, dict) and a.get("action") in actions else m.group(0)
    return _BLOCK.sub(keep, text or "").rstrip()


# A model sometimes writes the markup of a tool call of its own as text: a line <invoke name="ieustudia"></invoke> at
# the top of an answer, a whole <function_calls> block with its <parameter name="…"> lines, an <invoke name="x"> cut
# off at the end (with or without a namespace prefix). The app's lookups and buttons are ```ieustudia blocks, so that
# markup does nothing here, and the student saw it as text above the answer. It is taken out of what is shown while
# the answer is written and of what is kept, in the shape such a call has: its tags with a name="…" and nothing else
# (function_calls and function_results: none), at the start of a line (after a quote's ">" or a list's "-" too) or
# at its end, and the closing tags of a call that went; with the namespace prefix, its tags wherever they are. Code
# stays as written (a fenced block, also one in a quote, `inline code`, the app's own blocks, as the page reads them),
# and so does any other HTML or XML: a tag in the middle of a sentence ("each <invoke name="x"> holds…"), one with
# other attributes (BPEL's <invoke name="a" partnerLink="b"/>), an XML <parameter> and its </parameter>.
_CALL_NAMES = r"(?:function_calls|function_results|invoke|parameter)"
_CALL_FULL_NAMES = tuple(p + n for p in ("", "antml:") for n in ("function_calls", "function_results", "invoke",
                                                                   "parameter"))
_CALL_HINT = re.compile(r"</?(?:antml:)?" + _CALL_NAMES + r"\b")
CALL_VALUE_MOST = 500         # a <parameter> longer than this (or with code or a blank line) reads as the answer itself
_CALL_NAMED = r"[ \t]{1,8}name[ \t]{0,8}=[ \t]{0,8}(?:\"[^\"<>\n]{0,200}\"|'[^'<>\n]{0,200}')[ \t]{0,8}"  # name="…" only
_CALL_TAG_MOST = 300          # (so a <parameter name="…"> tag is shorter than this)


def _call_tokens(live: bool) -> "re.Pattern[str]":
    """A call's tags (and a short input with its tags; ``live``: an input still being written at the end too)."""
    param = r"(?:antml:)?parameter" + _CALL_NAMED + ">"
    return re.compile(                          # (its "<" first: only those are looked at)
        rf"<(?:(?P<pair>{param}(?P<v>(?:(?!</(?:antml:)?parameter\b)[^\x00]){{0,{CALL_VALUE_MOST}}})"
        r"</(?:antml:)?parameter[ \t]*>)"
        + (rf"|(?P<live>{param}(?:(?!\n[ \t\r]*\n)[^\x00]){{0,{CALL_VALUE_MOST}}}\Z)" if live else "")
        + r"|(?P<pre>/?antml:" + _CALL_NAMES + r"\b[^<>\n]*>)"                 # with the prefix: any of them
        r"|(?P<block>/?(?:function_calls|function_results)[ \t]*>)"
        r"|(?P<named>(?:invoke|parameter)" + _CALL_NAMED + r"/?>)"
        r"|(?P<close>/(?:invoke|parameter)[ \t]*>))")


_CALL_TOKEN, _CALL_TOKEN_LIVE = _call_tokens(False), _call_tokens(True)
_CALL_TAG_NAME = re.compile(r"</?(?:antml:)?(\w+)")
_CALL_GAP = re.compile(r"[ \t]*")                                                    # between the tags of one call
_CALL_LEAD = re.compile(r"[ \t]*(?:>[ \t]?)*[ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?")  # a line's start (a quote, a list)
_CALL_TRAIL = re.compile(r"[ \t\r]*")                                                # and its end
_CALL_OPEN_PARAM = re.compile(r"<(?:antml:)?parameter\b[^<>\n]*(?<!/)>")
_CALL_CLOSE_PARAM = re.compile(r"</(?:antml:)?parameter\b")
_CALL_LIVE_TAG = re.compile(r"</?([A-Za-z_:]*)((?:[ \t][^<>\n]*)?)\Z")     # a tag at the end, its ">" not written yet
_CALL_EMPTY_LINE = re.compile(r"(?m)^[ \t\r]*(?:>[ \t\r]*)*(?:(?:[-*+]|\d{1,9}[.)])[ \t\r]*)?\x01[ \t\r\x01]*(?:\n|\Z)")
_CALL_GAPS = re.compile(r"\n(\r?\n)(?:\r?\n)+")                            # empty lines: one at most
_APP_BLOCKS = re.compile(r"```[ \t]*ieustudia[\s\S]*?(?:```|\Z)")     # wherever they are, as chatactions.js finds them
_LINE_BREAK = re.compile(r"\r\n?|\n|[\u2028\u2029]")                 # where the page starts a line (app.js mdRender)
_INLINE_CODE = re.compile(r"`[^`\n\r\u2028\u2029]+`")                 # as the page reads it (app.js mdInline)
_FENCE_OPEN = re.compile(r"\s*(```|~~~)")                              # a fenced block's first line (app.js mdRender)
_QUOTE_LINE = re.compile(r"\s*>\s?")                                   # a quote's line: its own Markdown inside
_NO_CALLS = ("", 0, 0)        # what a text's beginning leaves open: a fence, calls (invoke, parameter) not closed yet


def _call_tag_at_end(s: str) -> int:
    """Where a tag at the end of ``s`` starts that may be one of a call's, its ">" not written yet (-1: none)."""
    at = s.rfind("<")                           # (only the last "<" may start it)
    m = _CALL_LIVE_TAG.match(s, at) if at >= 0 else None
    if not m:
        return -1
    name, rest = m.group(1), m.group(2)
    return m.start() if (name in _CALL_FULL_NAMES if rest else any(n.startswith(name) for n in _CALL_FULL_NAMES)) else -1


def _fenced(lines: list[tuple[str, int, int]], fence: str = "") -> tuple[list[tuple[int, int]], str, bool]:
    """The code in ``lines`` ([(the line as the page reads it, where it starts, where it ends)]) as app.js mdRender
    finds it: a fenced block to the line that starts with its fence, or the end; in a quote (its lines are Markdown
    again), to the quote's end. ``fence``: the lines start inside a block with that fence. Back: the code's spans, the
    fence still open at the end ("": none), and whether a quote that ends there has a fence open in it."""
    spans: list[tuple[int, int]] = []
    i, top, n, deep = 0, 0, len(lines), False
    while i < n:
        line = lines[i][0]
        if fence:
            if line.strip().startswith(fence):
                spans.append((lines[top][1], lines[i][2]))
                fence = ""
            i += 1
            continue
        m = _FENCE_OPEN.match(line)
        if m:
            fence, top = m.group(1), i
        elif _QUOTE_LINE.match(line):
            j = i
            while j < n and _QUOTE_LINE.match(lines[j][0]):
                j += 1
            inner = [(lines[k][0][_QUOTE_LINE.match(lines[k][0]).end():], lines[k][1], lines[k][2])
                     for k in range(i, j)]
            got, still, still_deep = _fenced(inner)
            spans += got                        # (a part that ends with a line break: the next part's line is after)
            deep, i = (j == n or j == n - 1 and not lines[j][0]) and bool(still or still_deep), j
            continue
        i += 1
    if fence:
        spans.append((lines[top][1], lines[-1][2]))
    return spans, fence, deep


def _without_calls(s: str, live: bool, counts: dict[str, int]) -> str:
    """``s`` (its code held) with a \\x01 where the calls' tags go (see above). ``counts``: the calls not closed before
    ``s`` (invoke, parameter), and after it once it is gone through."""
    toks = list((_CALL_TOKEN_LIVE if live else _CALL_TOKEN).finditer(s))
    out, at, i = [], 0, 0
    while i < len(toks):
        j = i                                   # one call's tags: one right after another
        while j + 1 < len(toks) and _CALL_GAP.fullmatch(s, toks[j].end(), toks[j + 1].start()):
            j += 1
        run, i = toks[i:j + 1], j + 1
        start, end = run[0].start(), run[-1].end()
        line_end = s.find("\n", end)
        at_start = _CALL_LEAD.fullmatch(s, s.rfind("\n", 0, start) + 1, start) is not None
        at_end = _CALL_TRAIL.fullmatch(s, end, len(s) if line_end < 0 else line_end) is not None
        left, closes, closed = dict(counts), 0, 0
        named = prefixed = block = False
        for tok in run:
            kind, tag = tok.lastgroup, tok.group(0)
            prefixed |= kind == "pre"
            block |= kind == "block"
            named |= kind in ("pair", "live", "named")
            name = _CALL_TAG_NAME.match(tag).group(1)
            if name not in left or kind in ("pair", "block"):
                continue
            if tag.startswith("</"):
                closes += kind == "close"
                if left[name]:
                    left[name] -= 1
                    closed += kind == "close"
            elif not tag.endswith("/>"):
                left[name] += 1
        ended = closes > 0 and closed == closes             # closing tags of calls that went
        if prefixed:
            go = True
        elif at_start:                          # (a bare <function_calls> before words stays: it is one of them)
            go = named or at_end and (block or ended)
        else:                                   # at a line's end, after its words
            go = at_end and (named or ended)
        if not go:
            continue
        counts.update(left)
        out.append(s[at:start])
        for k, tok in enumerate(run):
            if k:
                out.append(s[run[k - 1].end():tok.start()])
            v = tok.group("v") if tok.lastgroup == "pair" else ""
            # an input that reads as the answer itself keeps its words (a long one, or one with code, isn't a pair)
            out.append(f"\x01{v}\x01" if v and re.search(r"\n[ \t\r]*\n", v.strip()) else "\x01")
        at = end
    return "".join(out) + s[at:] if out else s


def _call_markup_out(text: str, live: bool, state: tuple[str, int, int], first: bool = True,
                     last: bool = True) -> tuple[str, bool, tuple[str, int, int], bool]:
    """``text`` without the stray call markup, or a part of a text: ``state`` is what its beginning left open (a fence,
    calls), ``first``/``last`` whether the part starts or ends it. Back: the text, whether anything went, what it
    leaves open, and whether its end may end a part (what follows can't change it: no app block or quote's fence open
    there, and no <parameter> whose closing tag may still come)."""
    keep: list[str] = []

    def hold(code: str) -> str:
        keep.append(code)
        return f"\x00{len(keep) - 1}\x00"
    app_open = [False]

    def app(m: "re.Match[str]") -> str:
        app_open[0] = m.end() == len(m.string) and not m.group(0)[3:].endswith("```")
        return hold(m.group(0))
    s = _APP_BLOCKS.sub(app, text)
    lines, at = [], 0
    for m in _LINE_BREAK.finditer(s):
        lines.append((s[at:m.start()], at, m.start()))
        at = m.end()
    lines.append((s[at:], at, len(s)))
    spans, fence, deep = _fenced(lines, state[0])
    if spans:
        parts, at = [], 0
        for a, b in spans:
            parts += [s[at:a], hold(s[a:b])]
            at = b
        s = "".join(parts) + s[at:]
    s = _INLINE_CODE.sub(lambda m: hold(m.group(0)), s)
    cut = False
    if live and last:
        at = _call_tag_at_end(s)
        if at >= 0:
            s, cut = s[:at], True
    opened = None                               # the last <parameter> near the end, its closing tag not come yet
    for opened in _CALL_OPEN_PARAM.finditer(s, max(0, len(s) - CALL_VALUE_MOST - _CALL_TAG_MOST)):
        pass
    rest = s[opened.end():] if opened else ""
    waits = bool(opened) and len(rest) <= CALL_VALUE_MOST and "\x00" not in rest and not _CALL_CLOSE_PARAM.search(rest)
    counts = {"invoke": state[1], "parameter": state[2]}
    s = _without_calls(s, live and last, counts)
    changed = cut or "\x01" in s
    if "\x01" in s:
        s = _CALL_EMPTY_LINE.sub("", s).replace("\x01", "")
    s = _CALL_GAPS.sub(lambda m: "\n" + m.group(1), s)            # (the first two line breaks stay)
    if first:
        s = s.lstrip("\r\n")
    if last:
        s = s.rstrip("\r\n")
    for _ in range(4):                          # (held code may hold the app's blocks)
        if "\x00" not in s:
            break
        s = re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)
    return s, changed, (fence, counts["invoke"], counts["parameter"]), not (app_open[0] or deep or waits)


def without_call_markup(text: str, live: bool = False) -> str:
    """An answer without the stray markup of the model's own tool calls (see above), as it is shown and kept.

    A <parameter name="…"> is the call's input and goes with its tags, unless it reads as the answer itself (it holds
    code, a blank line or more than CALL_VALUE_MOST characters): then only its tags go. Any other text inside the call
    stays, and lines left empty (or only a list's "-" or a quote's ">") are dropped. ``live``: the answer is still
    being written, so an input not closed yet and a tag whose ">" hasn't come yet are not shown either (the next piece
    shows what they turn out to be). While an answer streams in, LiveWithoutCallMarkup gives the same, faster."""
    text = text or ""
    if "<" not in text or "\x00" in text or "\x01" in text:
        return text
    if not _CALL_HINT.search(text) and not (live and _call_tag_at_end(text[-80:]) >= 0):
        return text
    out, changed, _, _ = _call_markup_out(text, live, _NO_CALLS)
    return out if changed else text


class LiveWithoutCallMarkup:
    """without_call_markup(text, live=True) for an answer as it streams in, each text the one before it and more. Its
    beginning, as far as what comes later can't change it (whole lines), is gone through once and kept, and only the
    rest again with each piece: going through all of it each time grew with the square of the answer's length (about
    a minute in all for 100 KB). A text that doesn't go on from the one before starts afresh."""

    KEEP_FROM = 2000          # the characters not kept yet before their beginning is kept

    def __init__(self) -> None:
        self._begin()

    def _begin(self) -> None:
        self._raw, self._out, self._state = "", "", _NO_CALLS      # the kept beginning: as written, and without markup
        self._changed = False
        self._text, self._lt, self._odd, self._hint = "", False, False, False    # the text so far: what it has
        self._next = self.KEEP_FROM

    def __call__(self, text: str) -> str:
        text = text or ""
        if not text.startswith(self._text):
            self._begin()
        new = text[max(0, len(self._text) - 32):]       # (what without_call_markup looks for first, in the new part)
        self._text, self._lt = text, self._lt or "<" in new
        self._odd = self._odd or "\x00" in new or "\x01" in new
        self._hint = self._hint or bool(_CALL_HINT.search(new))
        if not self._lt or self._odd or not self._hint and _call_tag_at_end(text[-80:]) < 0:
            return text
        tail = text[len(self._raw):]
        out, changed, _, _ = _call_markup_out(tail, True, self._state, not self._out)
        if not (self._changed or changed):
            shown = text
        elif out or self._state[0]:
            shown = self._joined(self._out, out)
        else:                                       # (nothing after it: the kept beginning ends the answer)
            shown = self._out.rstrip("\r\n")
        if len(tail) >= self._next:
            self._keep(tail)
        return shown

    def _joined(self, kept: str, out: str) -> str:
        """The kept beginning and what follows it, with one empty line between them at most (as without_call_markup
        leaves them; inside a fenced block, as they are)."""
        if not kept or self._state[0]:
            return kept + out
        a = re.search(r"(?:\r?\n)*\Z", kept[-8:]).group(0)       # (each has two line breaks there at most; the
                                                                   # first two of them all stay, as in _CALL_GAPS)
        b = re.match(r"(?:\r?\n)*", out[:8]).group(0)
        breaks = re.findall(r"\r?\n", a + b)
        if len(breaks) < 3:
            return kept + out
        return kept[:len(kept) - len(a)] + "".join(breaks[:2]) + out[len(b):]

    def _keep(self, tail: str) -> None:
        """Keeps the beginning of ``tail`` that later text can't change, to its last whole line (else: later)."""
        self._next = len(tail) + self.KEEP_FROM // 2
        cut = tail.rfind("\n") + 1
        if not cut:
            return
        part = tail[:cut]
        out, changed, state, ends = _call_markup_out(part, False, self._state, not self._out, False)
        if not ends:
            return
        self._out = self._joined(self._out, out)
        self._raw += part
        self._state, self._changed = state, self._changed or changed
        self._next = self.KEEP_FROM


def _kept_without_markup(session: Any, said: str) -> None:
    """The answer as a ChatGPT (or Codex) session keeps it in its conversation, which goes with every question:
    without the stray markup too, so the next answer doesn't see it there and write it again (Claude's process keeps
    its own)."""
    turns = getattr(session, "history", None)
    if not said or not isinstance(turns, list) or not turns or not isinstance(turns[-1], tuple):
        return
    if len(turns[-1]) == 2 and turns[-1][1] == said:
        clean = without_call_markup(said)
        if clean != said:
            turns[-1] = (turns[-1][0], clean)


STEER_TAIL = 1500           # the end of the stopped answer, said again with a steering message


def steer_text(partial: str, question: str, again: bool = True) -> str:
    """A steering message as the AI gets it: the answer it was writing was stopped for it, and it goes on from there,
    redirected. ``again``: that answer's end is said again (Claude's process: a stopped turn may not be in its
    conversation); ChatGPT's and the offline model's conversation, and a new process's replay, have it already,
    marked as stopped (said here too, it went twice)."""
    said = without_tools(partial or "").strip()
    tail = said[-STEER_TAIL:]
    return ("(I stopped your answer while you were writing it, to redirect it. "
            + ((f"It ended here:\n\"…{tail}\"\n" if again else "") if tail else "You had not written anything yet. ")
            + "Don't start over and don't repeat what you wrote: take my message below into account and go on from "
              "where it fits.)\n\n" + question)


def _add_usage(a: Any, b: Any) -> dict[str, Any]:
    """Two requests' usage as one answer's (the token counts added)."""
    a, b = dict(a or {}), dict(b or {})
    out = {**a, **b}
    for k in ai.USAGE_KEYS:
        if isinstance(a.get(k), (int, float)) or isinstance(b.get(k), (int, float)):
            out[k] = (a.get(k) or 0) + (b.get(k) or 0)
    return out


def _blocks(text: str) -> list[dict[str, Any]]:
    """An answer's blocks, counted as the page counts its cards: the ones it can read."""
    blocks = []
    for body in _BLOCK.findall(text or ""):
        try:
            a = json.loads(body.strip())
        except ValueError:
            continue
        if isinstance(a, dict):
            blocks.append(a)
    return blocks


def _now_block(text: str, i: int) -> bool:
    """Whether an answer's block ``i`` asks to start a job now."""
    blocks = _blocks(text)
    return 0 <= i < len(blocks) and blocks[i].get("now") is True and blocks[i].get("action") in NOW_ACTIONS


def _ask_block(text: str, i: int) -> bool:
    """Whether an answer's block ``i`` is a question card (``{"action": "ask", "questions": [...]}``)."""
    blocks = _blocks(text)
    return 0 <= i < len(blocks) and blocks[i].get("action") == "ask" and bool(ask_questions(blocks[i]))


def _short_record(record: dict[str, Any], most: int = 4000) -> dict[str, Any]:
    """A started line's record as kept with its answer: long texts (the Make window's topics, what is hard, an error)
    shortened until it fits ``most`` characters, never refused."""
    def cut(x: Any, n: int) -> Any:
        if isinstance(x, str):
            return x[:n]
        if isinstance(x, dict):
            return {k: cut(v, n) for k, v in x.items() if isinstance(k, str)}
        if isinstance(x, (list, tuple)):
            return [cut(v, n) for v in list(x)[:30]]
        return x
    rec = {k: v for k, v in dict(record).items() if isinstance(k, str)}
    for n in (None, 500, 200, 60):
        out = rec if n is None else cut(rec, n)
        if len(json.dumps(out, default=str)) <= most:
            return out
    return {k: out[k] for k in ("state", "id", "need") if k in out}


def replay_text(history: list[dict[str, Any]]) -> str:
    """The earlier conversation, for a new Claude process (after an idle close, a model switch or a crash): the latest
    questions and answers whole, the older answers shortened (chatcompact: a long chat's replay was ~80k tokens)."""
    from .chatcompact import FULL_TURNS, QUESTION_CHARS, OLD_ANSWER_CHARS, lean, short

    said = [m for m in history if (m.get("text") or "").strip()]
    asked = [i for i, m in enumerate(said) if m["role"] == "user"]
    whole_from = asked[-FULL_TURNS] if len(asked) > FULL_TURNS else 0
    lines = ["(We already talked about these lectures. The conversation so far, oldest first"
             + ("; the older answers are shortened" if whole_from else "") + ":)", ""]
    for i, m in enumerate(said):
        text = m["text"].strip()
        old = i < whole_from
        if m["role"] == "user":
            lines.append(f"Student: {short(text, QUESTION_CHARS) if old else text}")
        else:
            lines.append(f"You: {short(lean(text), OLD_ANSWER_CHARS) if old else text}"
                         + (STOPPED_EARLY if m.get("status") == "stopped" else ""))
        lines.append("")
    lines.append("(End of the earlier conversation. My new question:)")
    return "\n".join(lines)


def app_turns_text(turns: list[tuple[str, str]]) -> str:
    """The requests the app answered itself in this chat since the AI's last answer (chat._answer_here: "make a quiz
    on week 6" started with no AI request), for an AI process that keeps its own conversation (Claude)."""
    lines = ["(Meanwhile in this chat the app answered these requests itself, as you would have:)", ""]
    for q, a in turns:
        lines += [f"Student: {q.strip()}", f"You: {a.strip()}", ""]
    lines.append("(My new question:)")
    return "\n".join(lines)


def cut_short(text: str) -> str:
    """A stopped answer as it is kept, on the page and in the conversation its AI gets again: without the lookups it
    asked for (never made), a note it asked to keep (never kept) and the block it was still writing at the end (never
    read; said again later, the AI would take it for one it wrote whole)."""
    text = without_tools(text, (*TOOLS, "remember"))
    i = text.rfind("```ieustudia")
    if i >= 0 and "```" not in text[i + len("```ieustudia"):]:
        text = text[:i]
    return text.rstrip()


def stopped_last(history: list[dict[str, Any]]) -> str:
    """What the chat's last answer wrote before Stop was pressed ("" when it ended otherwise, wrote nothing or was a
    "/quiz", whose half-written questions are no answer to go on from)."""
    last = history[-1] if history else {}
    asked = history[-2] if len(history) > 1 else {}
    if last.get("role") != "assistant" or last.get("status") != "stopped" or _quiz_command(asked.get("text") or ""):
        return ""
    return cut_short(last.get("text") or "").strip()


def after_stop_text(partial: str, question: str) -> str:
    """The question after a stopped answer: that it was stopped, so "go on" goes on from there (in that answer's
    language: Continue's words are in the app's, which may not be the chat's) and it is never taken for a whole answer.
    ``partial``: where it ended, said again for Claude's process (an interrupted turn may not be in its conversation);
    "" when the conversation has it, marked (ChatGPT's, the offline model's, a new process's replay)."""
    return ("(You were stopped before you finished your previous answer."
            + (" It ended here:\n\"…" + partial[-STEER_TAIL:] + "\"\n" if partial else " ")
            + "If I ask you to go on, continue from there in the language it is written in, without repeating it.)\n\n"
            + question)


def _quiz_command(text: str) -> Optional[dict[str, Any]]:
    """"/quiz [n] [topics]": the quiz a message asks for (chatquiz.py), else None."""
    from .chatquiz import command

    return command(text)


def _quiz_readable(text: str, usage: Any) -> str:
    """An answer as an exported chat shows it: a saved quiz's sentence and name, not its JSON (chatquiz.py)."""
    from .chatquiz import readable

    return readable(text, usage)


PIECE_CHARS = 4000            # a lecture read in parts: its transcript in pieces of about this much (the notes of each:
                              # up to chatread.NOTE_CHARS, about a third of it)


def lecture_pieces(course: Course, recs: list[Recording], trans: dict, slides: Any, n: int,
                   key: str, names: Optional[Names] = None) -> list[chatread.Page]:
    """A class day's transcript in pieces, for a whole-course chat whose lectures don't all fit whole: read in parts
    like the slides (chatread), each piece labelled "[L2 P1 00:00–09:40]" (the lecture, its part, the times it covers)
    and its notes kept with the transcript's, by the piece's text. ``names``: the captured slides' pages, as
    compact_day."""
    start = min(r.start for r in recs)
    name = (f"L{n} · " if n else "") + long_date(start.date())
    out: list[chatread.Page] = []
    for p in part_views(recs, trans, slides):
        if not p.transcript:
            continue
        rows: list[list[Row]] = []
        cur: list[Row] = []
        size = 0
        for row in part_rows(p, names=names, lecture=f"L{n}" if n else ""):
            if cur and size + min(len(row.line), PIECE_CHARS) + 1 > PIECE_CHARS:
                rows.append(cur)
                cur, size = [], 0
            cur.append(row)
            size += min(len(row.line), PIECE_CHARS) + 1
        if cur:
            rows.append(cur)
        chunks = [_piece_lines(r) for r in rows]
        for chunk in chunks:
            # (a line by the first time in its brackets: "[12:34] ...", a screen's "[Screen 12:34-15:00, …] ...")
            first, last = (_first_time(x) for x in (chunk[0], chunk[-1]))
            label = f"[{f'L{n} ' if n else ''}P{p.index} {first}–{last}]"
            out.append(chatread.Page(label=label, group="lecture", file=key, name=name, page=len(out) + 1,
                                     text=f"Part {p.index} ({time_range(p.rec)})\n" + "\n".join(chunk),
                                     source=str(store.transcript_path(p.rec.delivery_id))))
    return out


def _piece_lines(rows: list[Row]) -> list[str]:
    """A piece's lines, read on its own: its first paragraph says the slide on screen (with_mark) unless it says it
    itself or a screen line before it in the piece did (marks go only where the slide changes, so a piece that starts
    in the middle of one would not say it)."""
    out: list[str] = []
    said, first = "", True
    for row in rows:
        line = row.line
        if not row.para:
            said = row.said or said
        elif first:
            first = False
            if row.on != said:
                line = with_mark(row)
        out.append(line[:PIECE_CHARS])
    return out


def _first_time(line: str) -> str:
    """The first time in a lecture line's brackets ("[12:34] …", "[Screen 12:34-15:00, Week06.pdf p.3] …"), else
    ""."""
    head = line[1:line.index("]")] if line.startswith("[") and "]" in line else ""
    m = re.search(r"\d{1,2}:\d{2}(?::\d{2})?", head)
    return m.group(0) if m else ""


AS_SAID = {"full": "the full transcript",
           "notes": "notes read for you from its full transcript, piece by piece (with each question, under NOTES ON "
                    "THE PAGES YOU DON'T SEE IN FULL, labelled like [L2 P1 00:00–09:40])",
           "highlights": "only the moments the lecturer emphasised (⭐): the full transcript did not fit, and Read "
                         "everything is off"}


def lectures_manifest(days: list[dict[str, Any]], untranscribed: list[Recording], focus: str) -> str:
    """What the AI got of each lecture (the whole course: full transcripts, notes of the ones read in parts, or
    highlights), so it never says it has less, or more, than it got."""
    if not days:
        return ""
    lines: list[str] = []
    forms = {d["as"] for d in days}
    n = len(days)
    ns = [int(d.get("n") or 0) for d in days]          # their numbers: a day that is gone keeps its own (L1, L3)
    if n > 1 and all(ns):
        span = f"L{ns[0]}–L{ns[-1]}" if ns == list(range(ns[0], ns[0] + n)) else ", ".join(f"L{x}" for x in ns)
    else:
        span = f"L1–L{n}"
    every = f"All {n} lectures ({span})" if n > 1 else "The lecture"
    if forms == {"full"}:
        lines.append(f"- {every}: the full transcript{'s' if n > 1 else ''} of every part that was transcribed.")
    elif forms == {"highlights"} and focus == "highlights":
        lines.append(f"- {every}: only the moments the lecturer emphasised (⭐), as the student chose.")
    else:
        lines += [f"- {d['ref']}: {AS_SAID[d['as']]}" for d in days]
    if untranscribed:
        dates = ", ".join(sorted({r.start.date().isoformat() for r in untranscribed}))
        lines.append(f"- Not transcribed, so you have nothing of them: {len(untranscribed)} recording"
                     f"{'s' if len(untranscribed) != 1 else ''} ({dates}).")
    return ("=== WHAT YOU GOT OF THE LECTURES ===\n" + "\n".join(lines)
            + "\nWhen a question needs more of a lecture than you got, say so plainly (a [!NOTE] block); never say you "
              "have less than this.")


def text_only_note(pages: list[Any], later: bool) -> str:
    """For the AI: the pages whose pictures its first message couldn't carry after all, although its list of what it
    got (WHAT YOU GOT OF THE CHOSEN FILES) says pictures; ``later``: they are read for it as notes instead."""
    by_file: dict[str, list[int]] = {}
    shots: list[str] = []
    for p in pages:
        if p.group == "video" or not p.page:
            shots.append(p.label)
        else:
            by_file.setdefault(p.name, []).append(p.page)
    named = [f"{name} {chatread.ranges(nums)}" for name, nums in by_file.items()] + shots
    return ("Correction to WHAT YOU GOT OF THE CHOSEN FILES: this message could not carry the pictures of "
            + "; ".join(named) + ", so you have only their text"
            + (". They are read for you as notes (they come with each question)." if later else
               ". If a question needs what only their pictures show, say so plainly (a [!NOTE] block)."))


def kept(reading: Optional[dict[str, Any]]) -> dict[str, Any]:
    """How far a reading got, as kept with the answer (not what only the live progress needs)."""
    return {k: v for k, v in (reading or {}).items() if k not in ("parts", "eta", "at", "started")}


def _lecture_of(label: str) -> int:
    """The lecture a slide from the video belongs to, by its label ("[Week06_Student.pdf p.14 (on screen at L2 P1
    05:10)]", "[Screen at L2 P1 05:10]": 2; one class day's: 0). Read from the moment at the end only: a file's name
    may itself start like a lecture ("L3 Pumps.pdf"); an older label too, "[L2 Part 1, slide 3]"."""
    m = (re.search(r"\bat L(\d+) P\d+ \d{1,2}:\d{2}(?::\d{2})?\)?\]$", label or "")
         or re.fullmatch(r"\[L(\d+) Part \d+, slide \d+\]", label or ""))
    return int(m.group(1)) if m else 0


def shot_caption(label: str, info: Optional[dict[str, Any]]) -> str:
    """A slide from the video as "What this chat sees" names it, in the app's language: the course file's page it
    shows and when, "Week06_Student.pdf p.14 · Part 2, 14:05", else "Screen · Part 2, 14:05" ("L2 · " first when
    several class days go together); never its number among the captures."""
    if not info:
        return label.strip("[]")
    lead = f"L{info['lecture']} · " if info.get("lecture") else ""
    if info.get("file"):
        return lead + t("{file} p.{page} · Part {part}, {at}", file=info["file"], page=info["page"],
                        part=info["part"], at=info["at"])
    return lead + t("Screen · Part {part}, {at}", part=info["part"], at=info["at"])


def outgoing(ctx: dict[str, Any]) -> Optional[dict[str, Any]]:
    """What goes to the AI besides the lectures, for the student to see before and after a question (the box's
    "Sending" line, the line under a question): the slides from the video that go as pictures (by class day), the
    course's slide files, and the student's own files that are sent (a photo the offline model can't see is not).
    None when nothing goes, and for a Teach me this chat (its panel says what it reads)."""
    parts = ctx.get("parts") or {}
    if parts.get("focus") == "teach":
        return None
    days = {d["n"]: d for d in parts.get("days") or []}
    video: dict[int, int] = {}
    for label, _ in ctx.get("video") or []:
        n = _lecture_of(label)
        video[n] = video.get(n, 0) + 1
    out = {"video": [{"key": days[n]["key"], "label": days[n]["label"], "lecture": n, "count": k}
                     for n, k in sorted(video.items()) if n in days],
           "slides": [{"id": str(f["id"]), "name": f.get("label") or f.get("title") or ""}
                      for f in (ctx.get("files") or {}).get("files") or []],
           "files": [{"id": it["id"], "name": it["name"], "kind": it["kind"]}
                     for it in (parts.get("uploads") or {}).get("items") or []
                     if it.get("sent") != "none" or it.get("native")]}
    return out if any(out.values()) else None


def lectures_of(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    """The lectures a chat's AI has, by day and how each goes ("full", "notes", "highlights"), as the line under a
    question lists them beside its slides and files (r4-chat)."""
    return [{"key": d["key"], "label": d["label"], "as": d["as"]} for d in (ctx.get("parts") or {}).get("days") or []]


def _without(went: Optional[dict[str, Any]], dropped: list[Any], later: bool) -> Optional[dict[str, Any]]:
    """``went`` less the pictures the first message couldn't carry after all (their real weight): fewer slides from
    the video, and a photo that went nowhere (unless it is read as notes instead, ``later``)."""
    if not went or not dropped:
        return went
    gone: dict[int, int] = {}
    photos: set[str] = set()
    for p in dropped:
        if p.group == "video":
            n = _lecture_of(p.label)
            gone[n] = gone.get(n, 0) + 1
        elif p.group == "upload" and not p.page and not later:
            photos.add(p.file)
    video = [{**v, "count": v["count"] - gone.get(v["lecture"], 0)} for v in went["video"]]
    out = {**went, "video": [v for v in video if v["count"] > 0],
           "files": [f for f in went["files"] if f["id"] not in photos]}
    return out if any(out[k] for k in ("video", "slides", "files")) else None


def _file_stamp(path: Any) -> Optional[tuple[int, int]]:
    """A file's modified time and size, None when it isn't there."""
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return None
    return st.st_mtime_ns, st.st_size


def _folder_stamp(path: str) -> Optional[int]:
    """A folder's modified time (it follows every file made, deleted or renamed in it), None when it isn't there.
    (Its size, on Windows, is not the same from one look to the next.)"""
    try:
        return os.stat(path).st_mtime_ns
    except (OSError, ValueError):
        return None


_picture_dirs: dict[str, tuple[Any, tuple[str, ...]]] = {}     # a slide index -> (its stamp, its pictures' folders)


def _pictures_stamp(index: Path, stamp: Any) -> tuple[Any, ...]:
    """The folders of a lecture's slide pictures as they are now (their index is read again only when it changed): a
    picture deleted while its index stays the same changes its folder's time."""
    if stamp is None:
        return ()
    hit = _picture_dirs.get(str(index))
    if hit is None or hit[0] != stamp:
        from .slides import load_index

        hit = _picture_dirs[str(index)] = (stamp, tuple(sorted({os.path.dirname(s.path) for s in load_index(index)
                                                                 if s.path})))
    return tuple(_folder_stamp(d) for d in hit[1])


_MATERIAL_KEYS = ("resource_id", "unit_id", "position", "title", "file_name", "ext", "local_path", "size", "pages",
                  "text_status", "downloaded_at", "gone")


def _clean_stale_workdirs(max_age_s: float = 12 * 3600) -> None:
    """Remove Claude work folders left behind by a crash (they hold a copy of the transcripts)."""
    now = time.time()
    for p in glob.glob(os.path.join(tempfile.gettempdir(), "studia-chat-*")) + glob.glob(os.path.join(tempfile.gettempdir(), "ls-chat-*")):
        try:
            if now - os.path.getmtime(p) > max_age_s:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


class ChatService:
    def __init__(self, services: Any) -> None:
        self._s = services
        self._lock = threading.Lock()
        self._live: dict[str, ai.ClaudeSession] = {}
        self._running: dict[str, threading.Event] = {}      # chat id -> stop event of the answer being written
        self._reading: dict[str, dict[str, Any]] = {}      # chat id -> how far "Read everything" got for that answer
        self._looking: set[str] = set()                    # chats whose answer waits for a lookup (find_video)
        self._closing: list[threading.Thread] = []
        self._ended = threading.Event()                      # shutdown: the reaper's look every 30 s stops
        # each chat's material as built (context), with what it was built from (_stamp) and the pages it reads first
        self._built: "OrderedDict[str, tuple[tuple[Any, ...], dict[str, Any], list[Any]]]" = OrderedDict()
        self._built_lock = threading.Lock()
        # a new chat's material built for its line (auto_preview), kept apart so typing never pushes open chats out
        self._previews: "OrderedDict[str, tuple[tuple[Any, ...], dict[str, Any], list[Any]]]" = OrderedDict()
        self._gates = [threading.Lock() for _ in range(8)]   # one chat's material asked twice at once: built once
        self._warm_lock = threading.Lock()
        self._warm_next: Optional[tuple[Any, ...]] = None    # the one preview build waiting to run in the background
        self._warm_busy = False
        self._warm_off = False
        try:
            ai.restore_limits(json.loads(self.lib.get_meta("claude_limits") or "{}"))
        except ValueError:
            pass
        threading.Thread(target=_clean_stale_workdirs, daemon=True).start()
        threading.Thread(target=self._clean_files, daemon=True).start()
        threading.Thread(target=self._reaper, name="chat-reaper", daemon=True).start()

    @property
    def lib(self) -> Any:
        return self._s.lib

    # ------------------------------------------------------------------ material
    def _load_days(self, course_id: str, day_keys: list[str]) -> list[Optional[tuple[str, Course, list[Recording], dict]]]:
        out: list[Optional[tuple[str, Course, list[Recording], dict]]] = []
        for key in day_keys:
            try:
                course, recs = self._s.day(key)
            except KeyError:
                out.append(None)
                continue
            trans = store.load_transcripts([r.delivery_id for r in recs]) if course.id == course_id else {}
            out.append((key, course, recs, trans) if trans else None)
        return out

    def all_days(self, course_id: str) -> list[str]:
        """Every transcribed class day of a course (the "whole course" chat)."""
        done = self.lib.transcribed_ids()
        return list(dict.fromkeys(r.day_key for r in self.lib.recordings(course_id) if r.delivery_id in done))

    def ordered_days(self, course_id: str, day_keys: list[str]) -> list[str]:
        """The transcribed days among ``day_keys``, in lecture order (they become L1, L2, …)."""
        days = [d for d in self._load_days(course_id, list(dict.fromkeys(day_keys))) if d]
        days.sort(key=lambda d: min(r.start for r in d[2]))
        return [d[0] for d in days]

    def limit(self, model: str = "") -> int:
        """What a chat's material may take with the chosen AI and Claude's ``model`` (its window, less room for the
        conversation and the answer)."""
        return min(MAX_CONTEXT_TOKENS, chatlimits.of(ai.provider(), model or self._s.settings.ai_model).context)

    def context(self, course_id: str, day_keys: list[str], focus: str = "full", slides: bool = False,
                send: Any = None, uploads: str = "", model: str = "", read_all: Optional[bool] = None,
                keep: str = "chat") -> Any:
        """System prompt and slide images for ``day_keys`` (already in lecture order; a day that is gone keeps
        its L-number so citations in older answers stay valid). ``send``: the course's slide files that go too
        (see chatslides); ``uploads``: the chat (its id, or ``draft-<token>``) whose own files go too (chatfiles);
        ``model``: Claude's model (its window and the pictures it takes: chatlimits); ``read_all``: "Read everything"
        (None: on for the whole course or many files). All the text of the chosen files goes when the window holds it;
        pictures as many as the AI takes, the rest read in batches first when "Read everything" is on (``read``).
        ``parts``: what each piece adds, for "What this chat sees".

        Built once and kept while what it is built from stays the same (_stamp): opening the chat again, "What this
        chat sees" and its next question reuse it (a whole course took seconds to build each time). ``keep``: "chat"
        (kept with the chats' material), "preview" (a new chat's line: kept apart, a few only; the chat made from it
        takes it over) or "peek" (only what is kept: None when it would have to be built).

        A Teach me this chat (focus "teach", ``uploads``: its id) has its own small material, kept with it (teach.py)."""
        if focus == "teach":
            return self._teach_ctx(((self.lib.get_chat(uploads) or {}).get("scope") or {}).get("teach") or {}, model,
                                   course_id)
        send_n = chatslides.normalize(send)
        # the lectures' taught maps (the page each captured slide shows), made now when missing or their screens were
        # read again (not while a lecture is being transcribed)
        slidepages.refresh(self.lib, course_id, self._recording_ids(day_keys), busy=slidepages.busy(self._s))
        key = json.dumps([course_id, list(day_keys), focus, bool(slides), send_n, uploads, model, read_all],
                         sort_keys=True, default=str)
        brief = course_brief(self.lib, self._s.settings, course_id)
        # the student's memory (memory.py): the very end of the instructions, so a new note keeps the cached beginning
        memo = memory.prompt_block(self.lib, course_id) if ai.provider() != "local" else ""
        stamp = self._stamp(course_id, day_keys, send_n, uploads, model, brief + memo)
        with self._gates[hash(key) % len(self._gates)]:
            with self._built_lock:
                hit = self._built.get(key) or self._previews.get(key)
            if hit is not None and hit[0] == stamp:
                ctx, (leftover, dirs, seen) = hit[1], hit[2]
                now = tuple(_folder_stamp(d) for d in dirs)
                if now != seen:      # "Read everything" kept notes of pages since: what is left to read is counted again
                    ctx = {**ctx, "read": {**ctx["read"],
                                           **chatread.estimate(leftover, ctx["lim"], per=ai.chars_per_token())}}
            elif keep == "peek":
                return None
            else:
                ctx, (leftover, dirs, now) = self._build(course_id, day_keys, focus, slides, send, uploads, model,
                                                         read_all, brief, memo)
            with self._built_lock:
                kept = (stamp, ctx, (leftover, dirs, now))
                if keep == "chat" or key in self._built:
                    self._previews.pop(key, None)
                    self._built[key] = kept
                    self._built.move_to_end(key)
                    while len(self._built) > BUILT_KEEP:
                        self._built.popitem(last=False)
                else:
                    self._previews[key] = kept
                    self._previews.move_to_end(key)
                    while len(self._previews) > PREVIEWS_KEEP:
                        self._previews.popitem(last=False)
        return ctx

    def _recording_ids(self, day_keys: list[str]) -> list[str]:
        out: list[str] = []
        for key in day_keys:
            try:
                out += [r.delivery_id for r in self._s.day(key)[1]]
            except KeyError:
                continue
        return out

    def _stamp(self, course_id: str, day_keys: list[str], send: dict[str, Any], uploads: str, model: str,
               brief: str) -> tuple[Any, ...]:
        """What a chat's material is built from, found without reading a transcript or a file: the AI and its limits,
        the language, each class day's recordings with the times of their transcripts, slide pictures and screen
        timelines and taught maps (the pages the captured slides show, with the files' names), the course's slide
        files (when some go), the student's files and the course's info."""
        p = ai.provider()
        st = self._s.settings
        out: list[Any] = [p, repr(chatlimits.of(p, model or st.ai_model)), language(), st.min_duration_s, brief,
                          MAX_CONTEXT_TOKENS]
        for key in day_keys:
            try:
                course, recs = self._s.day(key)
            except KeyError:
                out.append(key)
                continue
            out.append((course.id, course.code, course.name, course.title, course.folder))
            for r in recs:
                files = tuple(_file_stamp(where(r.delivery_id))
                              for where in (store.transcript_path, store.slides_path, store.screens_path))
                out.append((r.delivery_id, r.name, r.start, r.duration_s, r.kind, r.section_tag, r.duplicate_of,
                            r.hidden, r.live, files, _pictures_stamp(store.slides_path(r.delivery_id), files[1]),
                            slidepages.stamp(r.delivery_id)))
                if files[0] is None:          # not transcribed: whether the student is told (no sound, too short)
                    out.append(self._skipped(r))
        out.append(tuple((m.get("resource_id"), m.get("file_name"), m.get("title"), m.get("ext"))
                         for m in self.lib.materials(course_id, include_gone=True)))   # (a captured slide's page)
        if send["mode"] != "none":
            units = self.lib.units(course_id)
            out.append((json.dumps(units, sort_keys=True, default=str), chatslides.first_week_day(self.lib, course_id, units)))
            out += [tuple(m.get(k) for k in _MATERIAL_KEYS) + (_file_stamp(m.get("local_path") or ""),)
                    for m in self.lib.materials(course_id)] + [self.lib.get_meta("students-ok-at")]   # (include anyway)
        if uploads:
            for m in chatfiles.listing(uploads):
                box = chatfiles.folder(uploads) / str(m.get("id"))
                out.append((json.dumps(m, sort_keys=True, default=str),)
                           + tuple(_file_stamp(box / f) for f in ("text.json", "picture.jpg", f"original.{m.get('ext')}")))
        return tuple(out)

    def _build(self, course_id: str, day_keys: list[str], focus: str, slides: bool, send: Any, uploads: str,
               model: str, read_all: Optional[bool], brief: str, memo: str = "") -> tuple[dict[str, Any], tuple[Any, ...]]:
        """The chat's material (context), and the pages that don't go whole (read in batches when "Read everything" is
        on) with the folders their notes are kept in and those folders' times when what is read of them was counted."""
        multi = len(day_keys) > 1
        loaded: list[tuple[int, str, Course, list[Recording], dict, dict, str]] = []   # each day with its text
        images: list[tuple[str, Path]] = []        # every slide image available, whether attached or not
        about: dict[str, dict[str, Any]] = {}      # each one's page or moment, for "What this chat sees"
        names: dict[str, Any] = {}                 # the page each captured slide shows (slidepages)
        gone, untranscribed = 0, []                # for the student's notices (notices.py), never for the AI
        per = ai.chars_per_token()
        for n, d in enumerate(self._load_days(course_id, day_keys), start=1):
            if d is None:
                gone += 1
                continue
            key, course, recs, trans = d
            tags = {r.section_tag for r in recs if r.delivery_id in trans}     # not another section's recording
            untranscribed += [r for r in recs if r.delivery_id not in trans and r.section_tag in tags
                              and not (r.hidden or r.duplicate_of or r.live) and not self._skipped(r)]
            label = f"L{n}" if multi else ""
            sl = {r.delivery_id: store.load_slides(r.delivery_id) for r in recs}
            names.update(slidepages.names(self.lib, course_id, [r.delivery_id for r in recs]))
            # the whole course: every lecture's full transcript (the ones that don't fit are read in parts below);
            # only the moments the lecturer stressed when the student chose "Highlights only"
            text = compact_day(course, recs, trans, sl if slides else None, label=label,
                               only_starred=focus == "highlights", names=names)
            if not text:
                continue
            loaded.append((n, key, course, recs, trans, sl, text))
            # each captured slide once, by the course file's page it shows, else by the moment it came on screen
            for shot, path, info in slide_pictures(part_views(recs, trans, sl), names, label, n if multi else 0):
                images.append((shot, path))
                about[shot] = info
        # what the chat reads: its lectures; a course with none transcribed yet (its information and files only); or no
        # course at all (a general chat)
        material = "plain" if not course_id else "lectures" if loaded or day_keys else "course"
        p = ai.provider()
        lim = chatlimits.of(p, model or self._s.settings.ai_model)
        limit = min(MAX_CONTEXT_TOKENS, lim.context)
        local = p == "local"
        can_pics = lim.pictures > 0
        said = "\n".join(x[6] for x in loaded)    # the lecture's slides are checked against what was taught
        send_n = chatslides.normalize(send)
        cs = chatslides.collect(self.lib, course_id, day_keys, send_n, can_pics, said) if send_n["mode"] != "none" else None
        cf = chatfiles.collect(uploads, can_images=can_pics, local=local) if uploads else None
        if cf is not None and not cf["files"]:
            cf = None
        captured = len(images) if slides else 0
        shots = [chatread.Page(label=label, group="video", file="video", name="video", page=i, picture=path,
                               tokens=ai.IMAGE_TOKENS, bytes=chatslides.VIDEO_IMAGE_BYTES * 4 // 3, priority=1,
                               source=str(path))
                 for i, (label, path) in enumerate(images[:captured], start=1)] if can_pics else []
        n_files = (len(cs["files"]) if cs else 0) + (len(cf["files"]) if cf else 0)
        read_on = chatread.default_on(read_all, focus, n_files, p)
        everything = (cs["pages"] if cs else []) + shots + (cf["pages"] if cf else [])
        # the whole course: every lecture goes whole when it all fits next to the rest at its smallest (the files'
        # pages as notes); else the latest lectures whole and the earlier ones read in parts like the slides (their
        # notes, with every question), or their highlights when the student turned Read everything off
        fixed = (ai.text_tokens(system_prompt(len(day_keys), focus, True, draw=may_draw(local), material=material) + brief, per) + ai.PROMPT_OVERHEAD
                 + INSTRUCTION_TOKENS + 60 * n_files + 40 * len(loaded))
        files_least = chatread.notes_cost([x for x in everything if x.text or x.picture is not None], per) \
            if read_on and not local else 0
        forms = self._lecture_forms(loaded, focus, limit - fixed - files_least, read_on and not local, per,
                                    first=send_n.get("first_days") or ())
        texts: list[str] = []
        lecture_pages: list[Any] = []               # the lectures read in parts (chatread), with the slides' pages
        day_parts: list[dict[str, Any]] = []
        tight = local or any(v != "full" for v in forms.values())    # the screens' titles only (outputs/ai_copy.py)
        for n, key, course, recs, trans, sl, text in loaded:
            how = forms[key]
            pieces: list[Any] = []
            if how == "full" and tight and "\n[Screen " in text:
                text = compact_day(course, recs, trans, sl if slides else None, label=f"L{n}" if multi else "",
                                   only_starred=focus == "highlights", screens="titles", names=names)
            if how == "notes":
                pieces = lecture_pieces(course, recs, trans, sl if slides else None, n if multi else 0, key, names)
                lecture_pages += pieces
            elif how == "highlights":
                text = compact_day(course, recs, trans, sl if slides else None, label=f"L{n}" if multi else "",
                                   only_starred=True, names=names)
            if how != "notes":
                texts.append(text)
            start = min(r.start for r in recs)
            day_parts.append({"key": key, "n": n if multi else 0, "label": date_short(start.date()),
                              "long": date_long(start.date()), "kind": t(kind_label(recs[0].kind)), "as": how,
                              "parts": sum(1 for x in part_views(recs, trans) if x.transcript) if how == "notes"
                              else text.count("\n## Part "), "chars": len(text),
                              "tokens": chatread.notes_cost(pieces, per) if how == "notes" else ai.text_tokens(text, per),
                              "pieces": len(pieces),
                              "ref": (f"L{n} · " if multi else "") + f"{long_date(start.date())} ({kind_label(recs[0].kind).lower()})",
                              "seconds": sum(r.duration_s or 0 for r in recs if r.delivery_id in trans)})
        told = lectures_manifest(day_parts, untranscribed, focus) if multi or focus == "course" else ""
        # what must go whole (the lectures, the course's info, the instructions), then all the files' text that fits
        # (the student's own first), then as many pictures as the AI takes and the room left holds
        base = (ai.text_tokens(system_prompt(len(day_keys), focus, True, draw=may_draw(local), material=material) + brief + "\n\n".join(texts) + told, per)
                + ai.PROMPT_OVERHEAD + INSTRUCTION_TOKENS + 60 * n_files)   # with the notes and the list of files
        room = max(0, limit - base)
        # what one request may weigh (Claude: the whole conversation): the instructions and all the text count, and room
        # is kept for the notes and for the questions and answers that follow; the pictures get the rest
        base_bytes = (chatlimits.text_bytes(system_prompt(len(day_keys), focus, True, draw=may_draw(local), material=material) + brief + "\n\n".join(texts) + told)
                      + 4000 + 300 * n_files + chatlimits.CONVERSATION_BYTES)      # the files' notes and list

        def bytes_room(files: Any, up: Any, notes_tokens: int) -> Optional[int]:
            if not lim.request_bytes:
                return None
            text = (files["text"] if files else "") + (up["text"] if up and not local else "")
            return max(0, lim.request_bytes - base_bytes - chatlimits.text_bytes(text) - notes_bytes(notes_tokens))

        def notes_bytes(notes_tokens: int) -> int:
            return int(notes_tokens * per * 1.3)          # UTF-8 (Turkish, ⭐) and LaTeX: more than a byte a character
        candidates = ([x for x in cs["pages"] if x.picture is not None] if cs and not local else []) + shots \
            + ([x for x in cf["pages"] if x.picture is not None] if cf else [])

        def texts_for(chosen: list[Any], troom: int, native: tuple = (), native_up: tuple = ()) -> tuple[Any, Any]:
            u = chatfiles.assemble(cf, chosen, max_text_tokens=troom, native=native_up) if cf else None
            used = 0 if u is None or local else u["text_tokens"]
            f = (chatslides.assemble(cs, captured, chosen, sum(1 for x in chosen if x.group == "video"),
                                     max_text_tokens=max(0, troom - used), local=local, native=native) if cs else None)
            return f, u

        def unread(files: Any, up: Any, pictured: set[str]) -> tuple[set[str], list[Any]]:
            """The pages whose text was cut, and the pages to read in parts (not seen whole): the lectures that don't
            fit whole first."""
            cut = {x.key for x in (files["cut_pages"] if files else []) + (up["cut_pages"] if up else [])}
            if local:    # the offline model never reads the course's files whole: their pages are read for it
                return cut, [x for x in everything if x.text and (x.group == "course" or x.key in cut)]
            return cut, lecture_pages + [x for x in everything if x.key not in pictured
                                         and ((can_pics and x.picture is not None) or (x.key in cut and x.text))]

        squeeze, shaped = 0, None
        for _ in range(6):        # the files' text, the pictures and the notes of the rest, within what the chat holds
            troom = max(0, room - squeeze)
            files, up = texts_for([], troom)
            text_tokens = (files["summary"]["text_tokens"] if files else 0) + (up["text_tokens"] if up and not local else 0)
            reserve, chosen, native, native_up = 0, [], [], []
            for _ in range(3):                   # the notes of what isn't pictured need room too ("Read everything")
                chosen, native, native_up = self._pictures(lim, cs, cf, candidates,
                                                           max(0, troom - text_tokens - reserve), per,
                                                           bytes_room(files, up, reserve))
                keys = {x.key for x in chosen} | {x.key for x in (cs["pages"] if cs else []) if x.source in native} \
                    | {x.key for x in (cf["pages"] if cf else []) if x.file in native_up}
                need = chatread.notes_cost(unread(files, up, keys)[1], per) if read_on else 0
                if need <= reserve:
                    break
                reserve = need
            files, up = texts_for(chosen, troom, tuple(native), tuple(native_up))
            pictured = {x.key for x in chosen} | {x.key for x in (cs["pages"] if cs else []) if x.source in native} \
                | {x.key for x in (cf["pages"] if cf else []) if x.file in native_up}
            cut, leftover = unread(files, up, pictured)
            video = [(x.label, x.picture) for x in shots if x.key in pictured]
            attached = (files["images"] if files else []) + video
            manifest = self._manifest(files, up, cs, cf, shots, video, leftover if read_on else [], cut, captured,
                                      local, read_on)
            note = "\n\n".join(x for x in (chatslides.prompt_note(files["summary"]) if files else "",
                                           chatfiles.prompt_note(up) if up and not up["local"] else "",
                                           chatread.prompt_note(read_on and bool(leftover),
                                                                lectures=bool(lecture_pages))) if x)
            mine = up["text"] if up and not up["local"] else ""   # the offline model gets them with each question
            # (w-chat, Dec 2026) what changes least goes first, so a new process or a stateless AI reads the long
            # beginning from the prompt cache: the course's slides and the lectures (a new transcript a week), then the
            # student's own files (added any time), then COURSE (what was made, announcements: changes most). Before,
            # COURSE came before the lectures, and a plan made in the app made the next new process write all of a
            # whole-course chat (~620k tokens) to the cache again (the owner's chat of 18 Dec, measured).
            prompt = (system_prompt(len(day_keys), focus, bool(attached), draw=may_draw(local), material=material,
                                    tools=not local) + (f"\n\n{note}" if note else "")
                      + (f"\n\n{manifest}" if manifest and not local else "")
                      + (f"\n\n{told}" if told and not local else "")
                      + (f"\n\n=== COURSE SLIDES ===\n\n{files['text']}" if files and files["text"] else "")
                      + ("\n\n=== LECTURES ===\n\n" + "\n\n".join(texts) if material == "lectures" else "")
                      + (f"\n\n=== STUDENT'S FILES ===\n\n{mine}" if mine else "")
                      + (f"\n\n=== COURSE ===\n\n{brief}" if brief else "")
                      + (f"\n\n{memo}" if memo else ""))
            mine_pics = up["picture_tokens"] if up else 0     # the student's pictures: by their size (pages are tall)
            course_pics = files["summary"]["image_tokens"] - len(video) * ai.IMAGE_TOKENS if files else 0
            notes_tokens = chatread.notes_cost(leftover, per) if read_on else 0
            tokens = (ai.text_tokens(prompt, per) + ai.PROMPT_OVERHEAD + course_pics + len(video) * ai.IMAGE_TOKENS
                      + mine_pics + notes_tokens + (ai.text_tokens(up["text"], per) if up and up["local"] else 0))
            shaped = (files, up, cut, leftover, video, attached, prompt, mine_pics, course_pics, notes_tokens, tokens)
            if tokens <= limit or troom == 0 or not (cs or cf):
                break
            # text cut from a page comes back as its notes (about half of it): cut twice what is over
            squeeze += 2 * (tokens - limit) + 200
        files, up, cut, leftover, video, attached, prompt, mine_pics, course_pics, notes_tokens, tokens = shaped
        squeezed = bool(notes_tokens and tokens > limit)
        if squeezed:          # all the files' text is cut and their notes still don't fit whole: they are shortened
            less = min(notes_tokens, tokens - limit)            # to the room left (fit_notes); what is over without
            notes_tokens, tokens = notes_tokens - less, tokens - less     # them still is (the chat is too big)
        # where the notes of the pages read first are kept, as it is before what was read of them is counted
        dirs = tuple(sorted({str(chatread._base(x)) for x in leftover}))
        seen = tuple(_folder_stamp(d) for d in dirs)
        read = {"on": read_on, "auto": read_all is None, "pages": len(leftover),
                "total": len(everything) + len(lecture_pages), "lectures": len(lecture_pages),
                "lecture_days": sum(1 for d in day_parts if d["as"] == "notes"),
                "local": local, **(chatread.estimate(leftover, lim, per=per) if leftover else {}),
                **({"short": True} if squeezed else {})}
        if files is not None:
            files["summary"]["max_images"] = min(chatslides.MAX_IMAGES, lim.pictures)    # what this AI takes
            for fo in files["summary"]["files"]:
                fo["read"] = sum(1 for x in leftover if x.file == fo["id"]) if read_on else 0
        if up is not None:
            for it in up["items"]:
                it["read"] = sum(1 for x in leftover if x.file == it["id"]) if read_on else 0
        pictures = attached + (up["images"] if up else [])
        by_picture = {id(x.picture): [x] for x in everything if x.picture is not None}

        def covered(pic: Any) -> list[Any]:
            """The pages a picture (or a whole PDF) of the first message carries."""
            if isinstance(pic, chatslides.PdfFile):
                pdf = os.path.normcase(os.path.normpath(pic.pdf))
                return [x for x in everything if x.source and os.path.normcase(os.path.normpath(str(x.source))) == pdf]
            return by_picture.get(id(pic), [])
        known = (sum(d["tokens"] for d in day_parts if d["as"] != "notes")      # (their notes: in notes_tokens)
                 + ai.text_tokens(brief, per) + course_pics + len(video) * ai.IMAGE_TOKENS
                 + mine_pics + notes_tokens + (files["summary"]["text_tokens"] if files else 0)
                 + (up["text_tokens"] if up else 0))
        parts = {"days": day_parts, "focus": focus, "brief_tokens": ai.text_tokens(brief, per),
                 "instructions_tokens": max(0, tokens - known), "video": [label for label, _ in video],
                 "uploads": up, "provider": p, "notes_tokens": notes_tokens}
        return {"system": prompt, "images": pictures, "slides_total": len(images), "n_days": len(day_parts),
                "material": material,
                "full_days": [d["key"] for d in day_parts if d["as"] == "full"],
                "video_images": len(video), "video": video, "files": files["summary"] if files else None,
                "video_about": {label: about[label] for label, _ in video if label in about},
                "said": said, "tokens": tokens, "parts": parts, "limit": limit, "lim": lim, "read": read,
                "read_pages": leftover if read_on else [], "base_tokens": base,
                # each picture's pages: one left out of the first message for its weight is read in batches instead
                "picture_pages": {label: covered(pic) for label, pic in pictures},
                # what a question may add (the notes, the pages that matter most as pictures), and the weight of the
                # first request that keeps room for the notes and the conversation (_answer)
                "room": max(notes_tokens, limit - (tokens - notes_tokens)),
                "first_bytes": max(0, lim.request_bytes - chatlimits.CONVERSATION_BYTES - notes_bytes(notes_tokens)),
                "notices": self._notices(gone, untranscribed, files, send, captured, len(video), lim, read_on,
                                         len([x for x in leftover if x.group not in ("video", "lecture")]), up)
                + ([notices.notice("lectures_highlights", n=sum(1 for d in day_parts if d["as"] == "highlights"))]
                   if focus == "course" and not local and any(d["as"] == "highlights" for d in day_parts) else []),
                "upload_text": chatfiles.local_text(up) if up and up["local"] else "",
                "upload_passages": up["passages"] if up and up["local"] else []}, (leftover, dirs, seen)

    def _teach_ctx(self, teach: dict[str, Any], model: str, course_id: str = "") -> dict[str, Any]:
        """A Teach me this chat's material as context() gives it: its instructions with the pages and passages it
        reads (teach.build, kept with the chat) and what it is told about the app and the student (teach_system), and
        the cited pages as pictures when the AI takes them."""
        p = ai.provider()
        lim = chatlimits.of(p, model or self._s.settings.ai_model)
        per = ai.chars_per_token()
        system = teach_system(str(teach.get("system") or ""), p == "local",
                              memory.prompt_block(self.lib, course_id) if p != "local" else "")
        pics = [(str(label), chatslides.PagePicture(str(pdf), int(page)))
                for label, pdf, page in (teach.get("pictures") or [])[:lim.pictures]] if lim.pictures > 0 else []
        tokens = ai.text_tokens(system, per) + ai.PROMPT_OVERHEAD + len(pics) * ai.IMAGE_TOKENS
        limit = min(MAX_CONTEXT_TOKENS, lim.context)
        return {"system": system, "images": pics, "slides_total": 0, "n_days": 1, "full_days": [], "video_images": 0,
                "video": [], "video_about": {}, "files": None, "said": "", "tokens": tokens,
                "parts": {"days": [], "focus": "teach", "brief_tokens": 0, "instructions_tokens": tokens, "video": [],
                          "uploads": None, "provider": p, "notes_tokens": 0},
                "limit": limit, "lim": lim,
                "read": {"on": False, "auto": False, "pages": 0, "total": 0, "lectures": 0, "lecture_days": 0,
                         "local": p == "local"},
                "read_pages": [], "base_tokens": tokens, "picture_pages": {}, "room": max(0, limit - tokens),
                "first_bytes": max(0, lim.request_bytes - chatlimits.CONVERSATION_BYTES) if lim.request_bytes else 0,
                "notices": [], "upload_text": "", "upload_passages": []}

    def _teach_input(self, spec: Any) -> tuple[str, dict[str, Any]]:
        """Where the words a student picked come from ({"text", "chat_id"} or {"text", "plan_id", "topic"}): the
        course, and what their citations are read against (a chat's class days, a cheatsheet's topic)."""
        spec = spec if isinstance(spec, dict) else {}
        text = str(spec.get("text") or "").strip()
        if not text:
            raise ValueError(t("Select some text first."))
        if spec.get("chat_id"):
            chat = self.lib.get_chat(str(spec["chat_id"]))
            if chat is None:
                raise RuntimeError(t("This chat no longer exists."))
            return chat["course_id"], {"quote": text, "days": self._scope_days(chat)}
        plan = self.lib.plan(str(spec.get("plan_id") or "")) if spec.get("plan_id") else None
        if plan is None:
            raise RuntimeError(t("This no longer exists."))
        data = plan.get("data") or {}
        topic = next((x for x in ((data.get("topics") or {}).get("topics") or []) if x.get("id") == spec.get("topic")),
                     None) if spec.get("topic") else None
        return plan["course_id"], {"quote": text, "topic": topic, "facts": data.get("gather") if topic else None,
                                   "days": []}

    def _teach_build(self, spec: Any, model: str = "") -> tuple[str, dict[str, Any]]:
        from . import teach

        course_id, inp = self._teach_input(spec)
        p = ai.provider()
        lim = chatlimits.of(p, model or self._s.settings.ai_model)
        built = teach.build(self.lib, course_id, inp["quote"], inp.get("days") or [], inp.get("topic"),
                            inp.get("facts"), can_pictures=lim.pictures > 0)
        # (what goes with it each time: the app's lines and the memory, teach_system)
        whole = teach_system(built["system"], p == "local", memory.prompt_block(self.lib, course_id) if p != "local" else "")
        built["tokens"] += ai.text_tokens(whole, ai.chars_per_token()) - ai.text_tokens(built["system"], ai.chars_per_token())
        return course_id, built

    def teach_preview(self, spec: Any, model: str = "") -> dict[str, Any]:
        """What a Teach me this chat would read, before anything is sent: its sources and its size."""
        _, built = self._teach_build(spec, model)
        return {"sources": built["sources"], "how": built["how"], "tokens": built["tokens"], "output": built["output"],
                "pictures": len(built["pictures"]), "days": len(built["days"])}

    def teach_start(self, spec: Any, model: str = "", level: str = "", title: str = "") -> dict[str, Any]:
        """A new chat that teaches the words picked from zero, from only what they point to (teach.py), and its first
        question sent at once. Its estimate is kept with it, next to what the answer really took."""
        model = model if model in MODELS else (self._s.settings.ai_model if self._s.settings.ai_model in MODELS else "sonnet")
        course_id, built = self._teach_build(spec, model)
        chat_id = uuid.uuid4().hex[:12]
        scope = {"days": built["days"], "focus": "teach", "effort": level if level in LEVEL_NAMES else "",
                 "teach": {k: built[k] for k in ("system", "pictures", "sources", "how", "tokens")}}
        self.lib.create_chat(chat_id, course_id, scope, model)
        name = " ".join(str(title or "").split()) or " ".join(str((spec or {}).get("text") or "").split())
        self.lib.update_chat(chat_id, title=name if len(name) <= 80 else name[:77].rstrip() + "…")
        log.info("Teach me this: chat %s, %s, about %d tokens to read (%d pages as pictures)", chat_id,
                 built["how"] or "nothing found", built["tokens"], len(built["pictures"]))
        sent = self.send(chat_id, built["question"])
        return {"chat": self.view(chat_id), **sent}

    @staticmethod
    def _lecture_forms(loaded: list[tuple], focus: str, room: int, reading: bool, per: float,
                       first: Any = ()) -> dict[str, str]:
        """How each class day goes: "full" (its whole transcript); for the whole course, when the full transcripts
        don't all fit ``room`` (what the window leaves next to the instructions, the course's info and the chosen
        files at their smallest), the latest lectures whole and the earlier ones read in parts ("notes", ``reading``)
        or, with Read everything off, only what the lecturer stressed ("highlights"). ``first``: the lectures that go
        whole before the latest ones (the weeks a question asks about: chatauto.py)."""
        forms = {x[1]: "highlights" if focus == "highlights" else "full" for x in loaded}
        if focus != "course" or not loaded:
            return forms
        full = {x[1]: ai.text_tokens(x[6], per) for x in loaded}
        if sum(full.values()) <= room:
            return forms
        small: dict[str, int] = {}
        for n, key, course, recs, trans, _sl, _text in loaded:
            small[key] = (chatread.notes_cost(lecture_pieces(course, recs, trans, None, n, key), per) if reading
                          else ai.text_tokens(compact_day(course, recs, trans, label=f"L{n}", only_starred=True), per))
        used = sum(small.values())
        forms = {key: "notes" if reading else "highlights" for key in forms}
        lead = list(first or ())
        ordered = sorted(loaded, key=lambda x: lead.index(x[1]) if x[1] in lead else len(lead))   # (stable)
        ordered = [x for x in ordered if x[1] in lead] + list(reversed([x for x in ordered if x[1] not in lead]))
        for x in ordered:                      # the ones asked about, then the latest lectures: what is asked about now
            extra = full[x[1]] - small[x[1]]
            if used + extra <= room:
                forms[x[1]] = "full"
                used += extra
        return forms

    @staticmethod
    def _pictures(lim: Any, cs: Optional[dict[str, Any]], cf: Optional[dict[str, Any]], candidates: list[Any],
                  room: int, per: float, size_room: Optional[int] = None) -> tuple[list[Any], list[str], list[str]]:
        """The pages that go as pictures within ``room`` tokens, ``size_room`` bytes (what the request's text and the
        room kept for the rest of the chat leave of it; None: the AI's whole limit) and the AI's limits, and the PDFs
        that go whole as files instead (course files by path, uploads by id). An AI that takes PDFs (Claude) gets a PDF
        as a file when that is better: when its pictures don't all fit in the request's size, and the file weighs less
        than them."""
        most_bytes = lim.request_bytes if size_room is None else size_room
        if lim.request_bytes and not most_bytes:
            return [], [], []                    # the text alone fills the request: no picture fits
        chosen = chatslides.allocate(candidates, lim.pictures, room, most_bytes) if candidates else []
        if not lim.pdf or len(chosen) == len(candidates):
            return chosen, [], []
        groups = [(0, f["file"]["path"], f["pages"]) for f in (cs["files"] if cs else []) if f["file"]["ext"] == "pdf"]
        groups += [(1, m["id"], pages) for m, _, pages in (cf["files"] if cf else []) if m["kind"] == "pdf"]
        whole: tuple[list[str], list[str]] = ([], [])
        count, tokens, size, keys = lim.pictures, room, most_bytes, set()
        for side, ref, pages in sorted(groups, key=lambda g: -sum(x.bytes for x in g[2])):   # the heaviest first
            pics = [x for x in pages if x.picture is not None]
            if not pics or len(pics) != len(pages) or len(pages) > NATIVE_PAGES:
                continue
            try:
                weight = os.path.getsize(pages[0].source) * 4 // 3
            except OSError:
                continue
            cost = sum(x.tokens + ai.text_tokens(x.text, per) for x in pages)   # each page: its picture and its text
            if (weight > NATIVE_BYTES * 4 // 3 or weight >= sum(x.bytes for x in pages) or len(pages) > count
                    or cost > tokens or weight > size or not chatslides.pdf_ok(pages[0].source, len(pages))):
                continue
            whole[side].append(ref)
            keys |= {x.key for x in pages}
            count, tokens, size = count - len(pages), tokens - cost, size - weight
        if not keys:
            return chosen, [], []
        rest = chatslides.allocate([x for x in candidates if x.key not in keys], count, tokens, size)
        if len(rest) + len(keys) <= len(chosen):        # no better than pictures alone
            return chosen, [], []
        return rest, whole[0], whole[1]

    @staticmethod
    def _manifest(files: Optional[dict[str, Any]], up: Optional[dict[str, Any]], cs: Optional[dict[str, Any]],
                  cf: Optional[dict[str, Any]], shots: list[Any], video: list[Any], read: list[Any], cut: set[str],
                  captured: int, local: bool, read_on: bool) -> str:
        """What the AI got of each chosen file, so it can say when something is missing."""
        if local:
            return ""
        notes = {x.key for x in read}
        lines: list[str] = []

        def one(name: str, pages: list[Any], pictured: set[str], whole: bool) -> str:
            n = len(pages)
            bits = []
            gone = [x.page for x in pages if x.key in cut]
            bits.append("the text of every page" + (f" except {chatread.ranges(gone)} (left out: too long)" if gone else ""))
            if whole:
                bits.append("the whole PDF as a file (every page as text and picture)")
            else:
                pics = [x.page for x in pages if x.key in pictured]
                if pics:
                    bits.append(f"pictures of {chatread.ranges(pics)}")
                later = [x.page for x in pages if x.key in notes]
                if later:
                    bits.append(f"{chatread.ranges(later)} read for you as notes (they come with each question)")
                rest = [x.page for x in pages if x.picture is not None and x.key not in pictured and x.key not in notes]
                if rest:
                    bits.append(f"no picture of {chatread.ranges(rest)}")
                blank = [x.page for x in pages if not x.text and x.picture is None
                         and not str(x.source).lower().endswith(".pdf")]
                if blank:
                    bits.append(f"nothing of {chatread.ranges(blank)} (no text, and its figure can't be sent)")
            return f"- {name} ({n} page{'s' if n != 1 else ''}): " + "; ".join(bits)

        images = {id(pic) for _, pic in (files["images"] if files else [])}
        for f in (cs["files"] if cs and files else []):
            pages = f["pages"]
            whole = any(isinstance(pic, chatslides.PdfFile) and pic.pdf == f["file"]["path"]
                        for _, pic in files["images"])
            lines.append(one(f["file"]["label"], pages, {x.key for x in pages if id(x.picture) in images}, whole))
        if files and files["summary"].get("missing"):
            lines.append(f"- {files['summary']['missing']} chosen slide file(s) are not on the student's PC: you did not "
                         f"get them.")
        up_pics = {id(pic) for _, pic in (up["images"] if up else [])}
        for m, item, pages in (cf["files"] if cf and up else []):
            whole = next((it["native"] for it in up["items"] if it["id"] == m["id"]), False)
            if m["kind"] == "image":
                lines.append(f"- {m['name']} (a photo): " + ("as a picture" if pages and id(pages[0].picture) in up_pics
                                                             else "not sent"))
            else:
                lines.append(one(m["name"], pages, {x.key for x in pages if id(x.picture) in up_pics}, whole))
        if captured:
            seen = len(video)
            later = sum(1 for x in shots if x.key in notes)
            lines.append(f"- {captured} slide(s) captured from the lecture videos: {seen} as pictures"
                         + (f", {later} more read for you as notes" if later else "")
                         + (f", {captured - seen - later} not sent" if captured - seen - later > 0 else ""))
        if not lines:
            return ""
        return ("=== WHAT YOU GOT OF THE CHOSEN FILES ===\n" + "\n".join(lines)
                + "\nIf a question needs a page you have only as text or as notes, or a file not listed here, say so "
                  "plainly (a [!NOTE] or [!WARNING] block).")

    def _skipped(self, r: Recording) -> bool:
        """A recording IEUStudia never transcribes on its own (too short, no sound): no notice that it is missing (its
        Transcribe button would queue nothing), as Transcribe for a class day leaves it out too."""
        return 0 < r.duration_s < self._s.settings.min_duration_s or no_sound(r, self.lib.warnings(r.delivery_id))

    @staticmethod
    def _notices(gone: int, untranscribed: list[Recording], built: Optional[dict[str, Any]], send: Any, video_total: int,
                 video_sent: int, lim: Any = None, read_on: bool = False, pages_left: int = 0,
                 up: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
        """What the student should know about a chat's material: class days gone, parts not transcribed, slide files
        not downloaded or cut, slide pictures trimmed or not taken by the AI, pages that went as text only while
        "Read everything" is off (notices.py; never sent to the AI)."""
        out = [notices.notice("days_gone", n=gone)] if gone else []
        if untranscribed:
            out.append(notices.notice("not_transcribed", n=len(untranscribed),
                                      dates=sorted({r.start.date().isoformat() for r in untranscribed})))
        files = built["summary"] if built else {}
        if files.get("missing"):          # their ids: the notice's Download button gets them; their names: said first
            # (what chatslides.collect counted: never a file whose name says grades or a class list, unless the student
            # picked it by hand and included it after its warning)
            chosen = set(files["missing_ids"]) if "missing_ids" in files else \
                set(chatslides.chosen_ids(built["catalog"], chatslides.normalize(send)))
            gone = [f for f in built["catalog"]["files"] if f["id"] in chosen and not f["downloaded"]
                    and ("missing_ids" in files or not f.get("private"))]
            out.append(notices.notice("files_missing", n=files["missing"], ids=[f["id"] for f in gone],
                                      names=[f.get("label") or f.get("title") or "" for f in gone][:MISSING_NAMED]))
        if files.get("cut") and not read_on:
            out.append(notices.notice("files_cut"))
        most = lim.pictures if lim is not None else MAX_SLIDES
        if ai.provider() not in ai.PLAN_AIS:
            if video_total or files.get("images_on") and files.get("files"):
                out.append(notices.notice("no_pictures"))
        elif video_sent < video_total and not read_on:
            course = files.get("page_images", sum(getattr(pic, "pages", 1) for _, pic in (built or {}).get("images") or []))
            out.append(notices.notice("slides_trimmed", "info", sent=video_sent, total=video_total,
                                      **({"files": course, "max": most} if course else {})))
        if pages_left and not read_on and ai.provider() in ai.PLAN_AIS:
            total = files.get("pages", 0) + sum(int(it.get("pages") or 0) for it in (up or {}).get("items") or [])
            out.append(notices.notice("pictures_left", "info", n=pages_left, total=max(total, pages_left)))
        return out

    def uploads_of(self, course_id: str, ref: str) -> str:
        """Whose files go with a chat being sized: a chat of this course (its id) or a new one (``draft-<token>``)."""
        ref = str(ref or "")
        if ref.startswith("draft-"):
            return chatfiles.draft_target(ref[6:])
        chat = self.lib.get_chat(ref) if ref else None
        return ref if chat is not None and chat.get("course_id") == course_id else ""

    @staticmethod
    def _files_part(ctx: dict[str, Any]) -> str:
        """The student's files' share of a chat that is too big, named (empty without files)."""
        items = (ctx["parts"]["uploads"] or {}).get("items") or []
        if not items:
            return ""
        names = ", ".join(i["name"] for i in items[:4]) + (", …" if len(items) > 4 else "")
        return " " + t("Your files take about {u} of it: {names}.", u=chatlimits.pages(sum(i["tokens"] for i in items)),
                       names=names)

    @classmethod
    def _too_much(cls, ctx: dict[str, Any]) -> str:
        """Why a new chat can't be made with this much (a whole course in finals week, often): in pages, the unit
        the page shows sizes in, and with the student's files' share named."""
        return t("That is too much for one chat: about {pages}, and one chat holds about {max}. Pick fewer lectures "
                 "in Change.", pages=chatlimits.pages(ctx["tokens"]), max=chatlimits.pages(ctx["limit"])) \
            + cls._files_part(ctx)

    def slide_options(self, course_id: str, day_keys: list[str], focus: str = "full", captured: bool = False,
                      send: Any = None, uploads: str = "", model: str = "",
                      read_all: Optional[bool] = None) -> dict[str, Any]:
        """For the "send slides" chooser: the course's slide files, the files each choice takes, and what the
        choice (with the video's slides when ``captured``, the student's files of ``uploads``: uploads_of) adds to
        the chat."""
        days = self.ordered_days(course_id, self.all_days(course_id) if focus == "course" else day_keys)
        ctx = self.context(course_id, days, focus, captured, send, self.uploads_of(course_id, uploads), model, read_all)
        opts = chatslides.options(self.lib, course_id, days, send, ctx["slides_total"] if captured else 0, ctx["said"])
        return {**opts, "summary": ctx["files"] or opts["summary"], "read": ctx["read"],
                "video_total": ctx["slides_total"], "tokens": ctx["tokens"], "max_tokens": ctx["limit"]}

    def scope_options(self, course_id: str, model: str = "") -> dict[str, Any]:
        """The transcribed class days of a course with their size, for the "new chat" picker."""
        course = self.lib.get_course(course_id)
        if course is None:
            raise RuntimeError(t("Unknown course."))
        done = self.lib.transcribed_ids()
        keys = list(dict.fromkeys(r.day_key for r in self.lib.recordings(course_id) if r.delivery_id in done))
        days, per = [], ai.chars_per_token()
        for d in self._load_days(course_id, keys):
            if d is None:
                continue
            key, _, recs, trans = d
            full = compact_day(course, recs, trans)
            if not full:
                continue
            hl = compact_day(course, recs, trans, only_starred=True)
            parts = part_views(recs, trans)
            start = min(r.start for r in recs)
            days.append({
                "day_key": key, "date": start.date().isoformat(), "label": date_short(start.date()),
                "kind": recs[0].kind, "kind_label": t(kind_label(recs[0].kind)),
                "parts": sum(1 for p in parts if p.transcript),
                "stars": sum(1 for p in parts for para in p.paragraphs if para.star),
                "slides": sum(len({s.index for s in store.load_slides(r.delivery_id)}) for r in recs
                              if r.delivery_id in trans),
                "tokens": ai.text_tokens(full, per), "hl_tokens": ai.text_tokens(hl, per),
                "start": start.isoformat(),
            })
        days.sort(key=lambda x: x["start"], reverse=True)
        lim = chatlimits.of(ai.provider(), model or self._s.settings.ai_model)
        return {"course": {"id": course.id, "code": course.code, "name": course.name}, "days": days,
                "max_tokens": self.limit(model), "max_slides": min(MAX_SLIDES, lim.pictures),
                "limits": {m: self.limit(m) for m in MODELS} if lim.provider == "claude" else {}}

    # ------------------------------------------------------------------ the chat without a set-up (chatauto.py)
    def course_days(self, course_id: str) -> list[str]:
        """The course's transcribed class days in lecture order (no transcript is read)."""
        done = self.lib.transcribed_ids()
        start: dict[str, Any] = {}
        for r in self.lib.recordings(course_id):
            if r.delivery_id in done and (r.day_key not in start or r.start < start[r.day_key]):
                start[r.day_key] = r.start
        return sorted(start, key=lambda k: start[k])

    def _day_weeks(self, course_id: str, keys: list[str]) -> dict[str, int]:
        """The week of each class day, as the course page counts them (no transcript is read)."""
        from .materials import week_of

        try:
            first = chatslides.first_week_day(self.lib, course_id, self.lib.units(course_id))
        except Exception:  # noqa: BLE001 - the list goes without its weeks
            return {}
        out: dict[str, int] = {}
        for k in keys:
            d = chatauto._key_date(k)
            n = week_of(d, first) if d else None
            if n:
                out[k] = n
        return out

    def auto_course(self, course_id: str) -> "chatauto.Course":
        if self.lib.get_course(course_id) is None:
            raise RuntimeError(t("Unknown course."))
        return chatauto.Course(self.lib, self._s.settings, course_id, self.course_days(course_id))

    def auto_scope(self, course_id: str, question: str = "", came_from: Any = None, change: Any = None,
                   c: Optional["chatauto.Course"] = None) -> dict[str, Any]:
        """A chat's scope as picked for ``question`` (chatauto.pick): the whole course, its lectures and slide files,
        with the ones asked about first. ``change``: what the student changed in the checklist ({"days", "files":
        the ones kept; "highlights", "video", "images", "read_all"})."""
        if not course_id:                       # no course: a general chat (nothing of a course goes)
            return {"days": [], "focus": "course", "slides": False, "send": chatslides.normalize({"mode": "none"}),
                    "auto": {"how": "plain", "weeks": [], "exam": None, "missing": 0, "changed": False, "day": ""}}
        c = c or self.auto_course(course_id)
        p = chatauto.pick(c, question, came_from)
        change = change if isinstance(change, dict) else {}
        days = list(c.done)
        if isinstance(change.get("days"), list):
            keep = {str(k) for k in change["days"]}
            days = [k for k in days if k in keep]
        send: dict[str, Any] = {"mode": "all"}
        if isinstance(change.get("files"), list):
            files = [str(x) for x in change["files"]]
            send = {"mode": "pick" if files else "none", "files": files}
        send["images"] = change.get("images") is not False
        send["first_days"] = [k for k in p["days"] if k in days]
        send["first_files"] = p["files"]
        scope: dict[str, Any] = {"days": days, "focus": "highlights" if change.get("highlights") else "course",
                                 "slides": bool(change.get("video")), "send": chatslides.normalize(send),
                                 "auto": {"how": p["how"], "weeks": p["weeks"], "exam": p["exam"],
                                          "missing": p["missing"], "changed": bool(change), "day": p["day"]}}
        if change.get("read_all") is not None:
            scope["read_all"] = bool(change["read_all"])
        return scope

    def _scope_ctx(self, course_id: str, scope: dict[str, Any], target: str, model: str, keep: str = "chat") -> Any:
        return self.context(course_id, [str(k) for k in scope.get("days") or []], scope.get("focus", "full"),
                            bool(scope.get("slides")), scope.get("send"), target, model, scope.get("read_all"), keep)

    def reading_of(self, course_id: str, scope: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        """What the chat reads, for the line above its box ("Reading weeks 3, 9, 10 · 5 lectures, 3 slide files"):
        counted from its material as built, so the line says what is sent."""
        parts = ctx.get("parts") or {}
        days = parts.get("days") or []
        files = (ctx.get("files") or {}).get("files") or []
        ups = (parts.get("uploads") or {}).get("items") or []
        auto = scope.get("auto") or {}
        send = chatslides.normalize(scope.get("send"))
        read = ctx.get("read") or {}
        every = self.course_days(course_id) if course_id else []
        day = chatauto._key_date(str(auto.get("day") or "")) if auto.get("day") in {d.get("key") for d in days} else None
        first = set(send.get("first_days") or [])
        # the exact list behind the line's counts (the line opens it): each lecture with how it goes, each file
        weeks_of = self._day_weeks(course_id, [str(d.get("key") or "") for d in days]) if days else {}
        listed = {"lectures": [{"key": d.get("key"), "label": d.get("label") or "", "week": weeks_of.get(d.get("key")),
                                "as": d.get("as") or "full", "first": d.get("key") in first} for d in days],
                  # (by name: the order they go in differs while a preview reuses a build, chat.auto_preview)
                  "files": sorted(({"id": str(f.get("id")), "name": f.get("label") or f.get("title") or "",
                                    "first": str(f.get("id")) in set(send.get("first_files") or [])} for f in files),
                                  key=lambda f: f["name"].lower()),
                  "uploads": [{"id": it.get("id"), "name": it.get("name") or "", "kind": it.get("kind") or ""}
                              for it in ups],
                  "brief": bool(parts.get("brief_tokens")),
                  "video": int(ctx.get("video_images") or 0)}          # (slides from the lecture videos)
        return {"auto": bool(auto), "plain": not course_id, "list": listed,
                "how": auto.get("how") or "", "weeks": list(auto.get("weeks") or []),
                "lecture": day.isoformat() if day else "",          # the one lecture it is about (its day)
                "exam": auto.get("exam"), "missing": int(auto.get("missing") or 0),
                "added": list(auto.get("added") or []), "changed": bool(auto.get("changed")),
                "lectures": len(days), "whole": sum(1 for d in days if d.get("as") == "full"),
                "highlights": sum(1 for d in days if d.get("as") == "highlights"),
                "in_parts": sum(1 for d in days if d.get("as") == "notes"),
                "files": len(files), "uploads": len(ups), "pages": int(read.get("pages") or 0) if read.get("on") else 0,
                # of those, the ones not read yet (the rest have their notes kept: the line says "notes of 109 pages",
                # not "109 pages read first" with every question, w-chat)
                "pages_new": max(0, int(read.get("pages") or 0) - int(read.get("cached") or 0)) if read.get("on") else 0,
                # chosen but not on this PC: the same number as the "files_missing" notice (both from the summary), so
                # the line says "5 of 14 slide files" where it said "5 slide files" beside "9 aren't on this PC"
                "files_missing": int((ctx.get("files") or {}).get("missing") or 0),
                "focus": scope.get("focus", "full"), "all_lectures": len(every),
                # everything the course has goes (the rest is not searched for passages: there is no rest)
                "course": scope.get("focus") == "course" and len(days) >= len(every) and send["mode"] == "all"}

    def auto_preview(self, course_id: str, question: str = "", came_from: Any = None, model: str = "",
                     uploads: str = "", change: Any = None) -> dict[str, Any]:
        """A new chat's line before it is made: what its first question would read. At most one build while the
        student waits, kept apart from the chats' (``keep`` "preview"). What goes first (the question's lectures and
        files) changes the line only when the course's lectures don't all go whole (which go whole); else the line is
        drawn from the material built without that order, so a question that picks other weeks reuses one build, and
        the material in its order is built in the background for Send. (The pages left to read can then differ by a
        few from what is sent; the chat's own line, once made, counts what is sent.)"""
        scope = self.auto_scope(course_id, question, came_from, change)
        scope["days"] = self.ordered_days(course_id, scope["days"])
        target = chatfiles.draft_target(uploads)
        lean = {**scope, "send": {k: v for k, v in scope["send"].items() if k not in ("first_days", "first_files")}}

        def cut(ctx: dict[str, Any]) -> bool:           # (whether all go whole doesn't depend on the order)
            return bool(scope["send"].get("first_days")) and scope["focus"] == "course" \
                and len(ctx["full_days"]) < ctx["n_days"]
        if lean["send"] == scope["send"]:
            ctx = self._scope_ctx(course_id, scope, target, model, "preview")
        else:
            ctx = self._scope_ctx(course_id, scope, target, model, "peek")      # built before (or in the background)
            if ctx is None:
                base = self._scope_ctx(course_id, lean, target, model, "peek")
                if base is not None and not cut(base):
                    ctx = base
                    self._warm(course_id, scope, target, model)
                else:
                    ctx = self._scope_ctx(course_id, scope, target, model, "preview")
                    if base is None and not cut(ctx):       # the next question's line: from that one
                        self._warm(course_id, lean, target, model)
        return {"scope": scope, "reading": self.reading_of(course_id, scope, ctx), "tokens": ctx["tokens"],
                "read": ctx["read"], "max_tokens": ctx["limit"], "slides_total": ctx["slides_total"]}

    def _warm(self, course_id: str, scope: dict[str, Any], target: str, model: str) -> None:
        """Build a new chat's material in the background (kept as a preview's): one at a time, the latest asked."""
        with self._warm_lock:
            if self._warm_off:
                return
            self._warm_next = (course_id, scope, target, model)
            if self._warm_busy:
                return
            self._warm_busy = True
        threading.Thread(target=self._warm_loop, name="chat-warm", daemon=True).start()

    def _warm_loop(self) -> None:
        while True:
            with self._warm_lock:
                job, self._warm_next = self._warm_next, None
                if job is None or self._warm_off:
                    self._warm_busy = False
                    return
            try:
                self._scope_ctx(*job, keep="preview")
            except Exception:
                log.debug("preview build failed", exc_info=True)

    def create_auto(self, course_id: str, question: str = "", came_from: Any = None, model: str = "sonnet",
                    level: str = "", uploads: str = "", change: Any = None) -> dict[str, Any]:
        """A new chat that reads what chatauto picks for its first question (no set-up dialog). A course with no
        lecture transcribed yet reads what it has (its information and files: r4-chat), and no course (``course_id``
        "") is a general chat."""
        model, own = self._new_model(model)            # (ChatGPT's or the offline model's own: in its scope)
        scope = {**self.auto_scope(course_id, question, came_from, change), **own}
        scope["days"] = self.ordered_days(course_id, scope["days"])
        ctx = self._scope_ctx(course_id, scope, chatfiles.draft_target(uploads), self._model_of({"model": model, "scope": scope}))
        if ctx["tokens"] > ctx["limit"]:                # (as create: highlights of a whole course can be too much)
            raise RuntimeError(self._too_much(ctx))
        scope["effort"] = level if level in LEVEL_NAMES else ""
        scope["auto"]["made"] = True                    # (its line names what it reads first: label)
        chat_id = uuid.uuid4().hex[:12]
        self.lib.create_chat(chat_id, course_id, scope, model)
        chatfiles.adopt(uploads, chat_id)
        # the same material as saved (built again when the files added before it moved)
        return self.view(chat_id, ctx if not ctx["parts"]["uploads"] else None)

    def sources(self, spec: Any) -> dict[str, Any]:
        """The checklist behind "Change": the course's lectures and slide files, each on or off, the student's files,
        and the options. ``spec``: {"chat_id"}, or a new chat's {"course_id", "question", "came_from", "change"}."""
        spec = spec if isinstance(spec, dict) else {}
        chat = self.lib.get_chat(str(spec.get("chat_id") or "")) if spec.get("chat_id") else None
        course_id = chat["course_id"] if chat else str(spec.get("course_id") or "")
        if not course_id:
            raise RuntimeError(t("This chat has no course, so it reads nothing of one."))
        c = self.auto_course(course_id)
        if chat:
            scope = chat.get("scope") or {}
            target = chat["id"]
        else:
            scope = self.auto_scope(course_id, str(spec.get("question") or ""), spec.get("came_from"),
                                    spec.get("change"), c)
            target = chatfiles.draft_target(str(spec.get("uploads") or ""))
        on_days = {str(k) for k in scope.get("days") or []}
        send = chatslides.normalize(scope.get("send"))
        catalog = chatslides.course_files(self.lib, course_id, [k for k in c.done if k in on_days])
        on_files = set(chatslides.chosen_ids(catalog, send)) if send["mode"] != "none" else set()
        days = []
        for key in c.done:
            d = chatauto._key_date(key)
            try:
                kind = t(kind_label(self._s.day(key)[1][0].kind))
            except (KeyError, IndexError):
                kind = ""
            days.append({"key": key, "label": date_short(d) if d else key, "kind": kind, "week": c.day_week.get(key),
                         "on": key in on_days, "first": key in (send.get("first_days") or [])})
        files = [{"id": f["id"], "label": f["label"], "weeks": f["weeks"], "downloaded": f["downloaded"],
                  "on": f["id"] in on_files, "private": bool(f.get("private"))} for f in catalog["files"]]
        ups = [{"id": m.get("id"), "name": m.get("name"), "kind": m.get("kind")} for m in chatfiles.listing(target)] \
            if target else []
        return {"course_id": course_id, "days": days, "files": files, "uploads": ups,
                "options": {"highlights": scope.get("focus") == "highlights", "video": bool(scope.get("slides")),
                            "images": send["images"], "read_all": scope.get("read_all")}}

    def set_sources(self, chat_id: str, change: Any) -> dict[str, Any]:
        """"Change" on a chat: the lectures and slide files it reads, and its options. What it reads first stays; its
        next question reads everything again once (a new Claude process)."""
        chat = self.lib.get_chat(chat_id)
        if chat is None:
            raise RuntimeError(t("This chat no longer exists."))
        old = chat.get("scope") or {}
        if old.get("focus") == "teach":
            raise RuntimeError(t("A Teach me this chat reads only what you picked."))
        c = self.auto_course(chat["course_id"])
        scope = self.auto_scope(chat["course_id"], "", None, change if isinstance(change, dict) else {}, c)
        scope["days"] = self.ordered_days(chat["course_id"], scope["days"])
        if not scope["days"] and c.done:          # (a course with none transcribed yet reads its files only)
            raise RuntimeError(t("Keep at least one lecture."))
        before = chatslides.normalize(old.get("send"))
        send = dict(scope["send"])
        for k in ("first_days", "first_files"):
            if before.get(k):
                send[k] = [x for x in before[k] if k == "first_files" or x in scope["days"]]
        scope["send"] = chatslides.normalize(send)
        scope["auto"] = {**(old.get("auto") or {"how": "", "weeks": [], "exam": None, "missing": 0}), "changed": True}
        if not scope["auto"].get("made") and scope["focus"] == "course":
            # a chat made the old way keeps reading its lectures whole (or the whole course, if it did)
            scope["focus"] = "course" if old.get("focus") == "course" else "full"
        self._fit_full(chat, scope)
        for k in ("effort", "models"):                 # its reasoning level and its own model stay
            if old.get(k):
                scope[k] = old[k]
        self._save_scope(chat_id, scope)                # (what was made in it stays listed in it)
        return self.view(chat_id)

    def _fit_full(self, chat: dict[str, Any], scope: dict[str, Any]) -> None:
        """A chat that reads its lectures whole (focus "full") and no longer fits: what doesn't fit is read in parts."""
        if scope.get("focus") != "full":
            return
        ctx = self._scope_ctx(chat["course_id"], scope, chat["id"], self._model_of(chat))
        if ctx["tokens"] > ctx["limit"]:
            scope["focus"] = "course"

    def add_weeks(self, chat_id: str, weeks: Any) -> dict[str, Any]:
        """"Add week 7": those weeks' lectures go whole (first) and their slide files first. The first version reads
        everything again once with the next question (a new Claude process), so old citations keep their numbers
        only as far as the lecture order allows."""
        chat = self.lib.get_chat(chat_id)
        if chat is None:
            raise RuntimeError(t("This chat no longer exists."))
        nos = sorted({int(n) for n in (weeks or []) if str(n).isdigit() and 1 <= int(n) <= chatauto.MAX_WEEK})
        c = self.auto_course(chat["course_id"])
        days = c.days_of(nos)
        if not days:
            raise RuntimeError(t("These weeks have no transcribed lecture yet."))
        scope = dict(chat.get("scope") or {})
        send = chatslides.normalize(scope.get("send"))
        send["first_days"] = list(dict.fromkeys(days + list(send.get("first_days") or [])))
        files = c.files_of(nos)
        send["first_files"] = list(dict.fromkeys(files + list(send.get("first_files") or [])))
        if send["mode"] == "pick":
            send["files"] = list(dict.fromkeys(send["files"] + files))
        scope["days"] = self.ordered_days(chat["course_id"], self._scope_days(chat) + days)
        scope["send"] = chatslides.normalize(send)
        scope.setdefault("focus", "full")
        self._fit_full(chat, scope)                     # an older chat: in parts only what no longer fits whole
        auto = dict(scope.get("auto") or {"how": "", "weeks": [], "exam": None, "missing": 0})
        auto["added"] = sorted(set(auto.get("added") or []) | set(nos))
        scope["auto"] = auto
        self._save_scope(chat_id, scope)
        return self.view(chat_id)

    def _catch_up(self, chat: dict[str, Any], question: str = "") -> dict[str, Any]:
        """A chat made before any lecture of its course was transcribed (it read the course's information and files):
        once some are, it reads them too, picked again for ``question`` as a new chat would be (a new process: _key).
        What the student changed in Change (files, options) stays. Other chats come back as they are."""
        scope = chat.get("scope") or {}
        auto = scope.get("auto") or {}
        if (not chat.get("course_id") or scope.get("days") or not auto.get("made")
                or scope.get("focus") == "teach"):
            return chat
        try:
            if not self.course_days(chat["course_id"]):
                return chat
            new = self.auto_scope(chat["course_id"], question)
            new["days"] = self.ordered_days(chat["course_id"], new["days"])
        except Exception:  # noqa: BLE001 - it goes on reading what it had
            log.debug("The chat's lectures were not picked again", exc_info=True)
            return chat
        if not new["days"]:
            return chat
        if auto.get("changed"):                         # their own pick of files and options stays
            old = chatslides.normalize(scope.get("send"))
            new["send"] = chatslides.normalize({**new["send"], "mode": old["mode"], "files": old["files"],
                                                "images": old["images"]})
            new["focus"], new["slides"] = scope.get("focus", new["focus"]), bool(scope.get("slides"))
            new["auto"]["changed"] = True
        for k in ("effort", "made", "read_all", "models"):
            if k in scope:
                new[k] = scope[k]
        new["auto"]["made"] = True
        self._save_scope(chat["id"], new, unless=lambda now: bool(now.get("days")))
        return self.lib.get_chat(chat["id"]) or chat

    def _save_scope(self, chat_id: str, scope: dict[str, Any], unless: Any = None) -> None:
        """Save a chat's scope, with what was made from it as it is now: note_made writes it under the same lock, so
        an entry noted while this scope was worked out is not lost. ``unless(scope now)``: true, nothing is saved."""
        with _ACTS:
            now = (self.lib.get_chat(chat_id) or {}).get("scope") or {}
            if unless is not None and unless(now):
                return
            scope = dict(scope)
            if now.get("made"):
                scope["made"] = now["made"]
            else:
                scope.pop("made", None)
            self.lib.update_chat(chat_id, scope=scope)

    def _offer(self, chat: dict[str, Any], question: str) -> Optional[dict[str, Any]]:
        """A later question naming weeks the chat doesn't have whole: "Add week 7" (chatauto.offer)."""
        scope = chat.get("scope") or {}
        if scope.get("focus") == "teach" or question.lstrip().startswith("/") or not chat.get("course_id"):
            return None
        try:
            ctx = self._scope_ctx(chat["course_id"], scope, chat["id"], self._model_of(chat))
            return chatauto.offer(self.auto_course(chat["course_id"]), question, ctx["full_days"])
        except Exception:  # noqa: BLE001 - the question goes without it
            log.debug("No offer for the question", exc_info=True)
            return None

    def starters(self, course_id: str, came_from: Any = None) -> dict[str, Any]:
        """An empty chat's first questions from the student's data (chatauto.starters; from a lecture: about it). A
        chat with no course has none."""
        if not course_id:
            return {"course": None, "starters": [], "lectures": 0}
        course = self.lib.get_course(course_id)
        if course is None:
            raise RuntimeError(t("Unknown course."))
        c = self.auto_course(course_id)
        return {"course": {"id": course.id, "code": course.code, "name": course.name},
                "starters": chatauto.starters(c, came_from),
                "lectures": len(c.done)}

    def courses(self) -> list[dict[str, Any]]:
        """The courses a chat can be about, each with its transcribed class days: every course of this term (one
        with none transcribed yet reads its information and files: r4-chat), and an earlier term's that has some (a
        retake or make-up exam). A chat needs none of them (a general chat)."""
        done = self.lib.transcribed_ids()
        now = {c.id for c in self.lib.courses()}
        out = []
        for c in self.lib.courses(include_inactive=True):
            days = {r.day_key for r in self.lib.recordings(c.id) if r.delivery_id in done}
            if days or c.id in now:
                out.append({"id": c.id, "code": c.code, "name": c.name, "days": len(days)})
        return out

    # ------------------------------------------------------------------ chats
    def _scope_days(self, chat: dict[str, Any]) -> list[str]:
        return [str(k) for k in (chat.get("scope") or {}).get("days") or []]

    def _day_labels(self, chat: dict[str, Any], shown: bool = True) -> list[dict[str, Any]]:
        """The chat's class days with their labels in the language shown (``shown=False``: in English, as the exported
        chat says them)."""
        out = []
        for n, key in enumerate(self._scope_days(chat), start=1):
            try:
                _, recs = self._s.day(key)
                d = min(r.start for r in recs).date()
                kind = kind_label(recs[0].kind)
                out.append({"key": key, "n": n, "label": date_short(d), "kind": t(kind) if shown else kind,
                            "long": date_long(d) if shown else long_date(d), "gone": False})
            except KeyError:
                _, date_s, kind = (key.split("|") + ["", ""])[:3]
                kind = kind_label(kind)
                out.append({"key": key, "n": n, "label": date_s, "kind": t(kind) if shown else kind, "long": date_s,
                            "gone": True})
        return out

    def _title(self, chat: dict[str, Any], days: list[dict[str, Any]]) -> str:
        if chat.get("title"):
            return chat["title"]
        q = " ".join((chat.get("first_question") or "").split())
        if q:
            return q if len(q) <= 64 else q[:61].rstrip() + "…"
        return ""                           # no title yet: the page says "New chat" in its language

    def _scope_label(self, chat: dict[str, Any], days: list[dict[str, Any]]) -> str:
        if not chat.get("course_id"):              # a general chat (r4-chat)
            return t("General chat")
        if len(days) == 1:
            label = f"{days[0]['label']} · {days[0]['kind']}"
        elif days:
            label = tn(len(days), "{n} class day ({first} – {last})", "{n} class days ({first} – {last})",
                       first=days[0]["label"], last=days[-1]["label"])
        else:
            label = tn(0, "{n} class day", "{n} class days")
        auto = (chat.get("scope") or {}).get("auto")
        if auto and auto.get("made"):              # a chat picked on its own: what it reads first, else the course
            from .examroom import weeks_label

            if auto.get("exam") and auto["exam"].get("name"):
                return auto["exam"]["name"]
            if auto.get("weeks"):
                return weeks_label(auto["weeks"])
            return t("Whole course")
        if (chat.get("scope") or {}).get("focus") == "course":
            return tn(len(days), "Whole course · {n} lecture + course files", "Whole course · {n} lectures + course files")
        if (chat.get("scope") or {}).get("focus") == "teach":            # (teach.py: only what the words point to)
            return t("Teach me this")
        if (chat.get("scope") or {}).get("focus") == "highlights":
            label = t("{label} · highlights only", label=label)
        return label

    def summary(self, chat: dict[str, Any]) -> dict[str, Any]:
        course = self.lib.get_course(chat["course_id"])
        days = self._day_labels(chat)
        return {"id": chat["id"], "course_id": chat["course_id"], "course_code": course.code if course else "",
                "title": self._title(chat, days), "scope_label": self._scope_label(chat, days),
                "model": chat.get("model") or "sonnet", "updated_at": chat.get("updated_at"),
                "pick": self._model_of(chat),          # its own model for the AI chosen now ("" = Settings')
                "n_messages": chat.get("n_messages", 0), "running": chat["id"] in self._running,
                "effort": self._effort(chat),
                # the chat list's filter finds a chat by its first question too (a titled chat doesn't show it)
                "first_question": " ".join((chat.get("first_question") or "").split())[:300]}

    def list(self) -> list[dict[str, Any]]:
        out = []
        cutoff = (dt.datetime.now() - dt.timedelta(hours=1)).isoformat(timespec="seconds")
        for c in self.lib.chats():
            if c.get("n_messages"):
                out.append(self.summary(c))
            elif (c.get("created_at") or "") < cutoff and c["id"] not in self._running:
                self.lib.delete_chat(c["id"])          # started but never used
                chatfiles.forget(c["id"])
        return out

    def view(self, chat_id: str, ctx: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """The chat as the page shows it. ``ctx``: its context, when the caller just built it."""
        chat = next(iter(self.lib.chats(chat_id)), None)
        if chat is None:
            raise RuntimeError(t("This chat no longer exists."))
        scope = chat.get("scope") or {}
        if ctx is None:
            ctx = self.context(chat["course_id"], self._scope_days(chat), scope.get("focus", "full"),
                               bool(scope.get("slides")), scope.get("send"), chat_id, self._model_of(chat),
                               scope.get("read_all"))
        course = self.lib.get_course(chat["course_id"])
        msgs = self.lib.chat_messages(chat_id)
        messages = [{"seq": m["seq"], "role": m["role"], "text": m["text"], "status": m["status"],
                     "usage": m.get("usage") or {}, "created_at": m["created_at"]} for m in msgs]
        return {**self.summary(chat), "days": self._day_labels(chat), "focus": scope.get("focus", "full"),
                "pending": [m["id"] for m in self.unsent_files(chat_id, msgs)],
                "slides": bool(scope.get("slides")), "context_tokens": ctx["tokens"], "images": ctx["video_images"],
                "send": chatslides.normalize(scope.get("send")), "files": ctx["files"],
                "course_name": course_display(course) if course else "", "messages": messages,
                "uploads": (ctx["parts"]["uploads"] or {}).get("items") or [], "limits": ai.usage_limits(),
                "read": ctx["read"], "read_all": scope.get("read_all"), "max_tokens": ctx["limit"],
                "reading": self.reading_of(chat["course_id"], scope, ctx) if scope.get("focus") != "teach" else None,
                # what was made from it in the Make window (r4-chat): listed in it, with the answers' started lines
                "made": [x for x in scope.get("made") or [] if isinstance(x, dict)],
                # the models its box's menu offers (the ChatGPT list may have come after the app started)
                "chat_models": ai.chat_models()}

    def create(self, course_id: str, day_keys: list[str], focus: str = "full", slides: bool = False,
               model: str = "sonnet", level: str = "", send: Any = None, uploads: str = "",
               read_all: Optional[bool] = None) -> dict[str, Any]:
        """A new chat. ``level``: its reasoning level (effort.py; "" = the one in Settings); ``send``: the course's
        slide files that go along (chatslides); ``uploads``: the token of the files added before it (chatfiles);
        ``read_all``: "Read everything" (None: on for the whole course or many files)."""
        focus = focus if focus in FOCUS else "full"
        model, own = self._new_model(model)            # (ChatGPT's or the offline model's own: in its scope)
        days = self.ordered_days(course_id, self.all_days(course_id) if focus == "course" else day_keys)
        if not days:
            raise RuntimeError(t("Pick at least one transcribed class day."))
        send = chatslides.normalize(send)
        read_all = None if read_all is None else bool(read_all)
        ctx = self.context(course_id, days, focus, slides, send, chatfiles.draft_target(uploads),
                           self._model_of({"model": model, "scope": own}), read_all)
        if ctx["tokens"] > ctx["limit"]:
            raise RuntimeError(self._too_much(ctx))
        chat_id = uuid.uuid4().hex[:12]
        scope = {"days": days, "focus": focus, "slides": bool(slides and ctx["slides_total"]),
                 "effort": level if level in LEVEL_NAMES else "", **own}   # "" = Settings' level (never the old model's)
        if send["mode"] != "none":
            scope["send"] = send
        if read_all is not None:
            scope["read_all"] = read_all
        self.lib.create_chat(chat_id, course_id, scope, model)
        chatfiles.adopt(uploads, chat_id)
        # the same material as saved (built again when the files added before it moved, or slides asked for none)
        return self.view(chat_id, ctx if not ctx["parts"]["uploads"] and (not slides or ctx["slides_total"]) else None)

    # ------------------------------------------------------------------ the student's files (chatfiles)
    def _clean_files(self) -> None:
        """The uploads of chats that are gone. Only with the library that sits next to them: another one (a copy, a
        script's or a test's) knows none of these chats and would take every upload with it."""
        from .paths import db_path

        try:
            mine = getattr(self.lib, "path", None)
            if mine is None or os.path.normcase(os.path.abspath(mine)) != os.path.normcase(os.path.abspath(db_path())):
                log.debug("Not tidying the chats' files: the library %s isn't this folder's", mine)
                return
            chatfiles.clean(lambda cid: self.lib.get_chat(cid) is not None)
        except Exception:  # noqa: BLE001 - tidying up only
            log.debug("Could not tidy the chats' files", exc_info=True)

    @staticmethod
    def unsent_files(target: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The student's files added since the chat's last question (all of them before its first): the next question
        carries them, and they are shown on it, as ChatGPT shows them. The chat reads every file with every question
        all the same. A file shown on an earlier question is never shown again; an older chat's questions have no
        record of their files, so a file added before its last question counts as shown."""
        asked = [m for m in messages if m.get("role") == "user"]
        shown = {f.get("id") for m in asked for f in (m.get("usage") or {}).get("files") or []}
        since = 0.0
        if asked:
            try:
                since = dt.datetime.fromisoformat(str(asked[-1].get("created_at") or "")).timestamp()
            except ValueError:
                since = 0.0
        # (the question's time is to the second: a file added in that second is new unless it is on that question)
        return [m for m in chatfiles.listing(target)
                if m.get("id") not in shown and float(m.get("added") or 0) >= since]

    def update(self, chat_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        chat = self.lib.get_chat(chat_id)
        if chat is None:
            raise RuntimeError(t("This chat no longer exists."))
        fields: dict[str, Any] = {}
        if "title" in patch:
            fields["title"] = " ".join(str(patch["title"] or "").split())[:120]
        scope = dict((self.lib.get_chat(chat_id) or {}).get("scope") or {})
        p = ai.provider()
        if patch.get("model") in MODELS:
            if p == "claude" and patch["model"] != chat.get("model"):   # a smaller window (Haiku): it must fit
                self._fits(chat, scope, patch["model"])
            fields["model"] = patch["model"]          # the next question starts a new process with this model
        elif p != "claude" and isinstance(patch.get("model"), str):
            # ChatGPT's or the offline model's own (one the account or this PC offers; "" = Settings'): the next
            # question goes to it, with the conversation so far (_key)
            want = patch["model"]
            if want and want not in [m["id"] for m in ai.chat_models(p)["models"]]:
                raise RuntimeError(t("{ai} doesn't offer this model now. Pick another one.", ai=ai.ai_name()))
            if want != self._model_of(chat):
                self._fits(chat, scope, want)
            picks = {k: v for k, v in (scope.get("models") or {}).items() if k != PICK_AS.get(p, p)}
            if want:
                picks[PICK_AS.get(p, p)] = want
            scope = {k: v for k, v in scope.items() if k != "models"}
            fields["scope"] = scope = {**scope, **({"models": picks} if picks else {})}
        if patch.get("effort") in LEVEL_NAMES:        # the next question's reasoning level (Claude: a new process)
            fields["scope"] = scope = {**scope, "effort": patch["effort"]}
        if "read_all" in patch:                       # "Read everything": on, off, or None (as the chat's size says)
            scope = {k: v for k, v in scope.items() if k != "read_all"}
            if patch["read_all"] is not None:
                scope["read_all"] = bool(patch["read_all"])
            fields["scope"] = scope
        if "send" in patch or "slides" in patch:      # the slides that go along: the next question sends them anew
            if "slides" in patch:
                scope["slides"] = bool(patch["slides"])
            if "send" in patch:
                send = chatslides.normalize(patch["send"])
                if send["mode"] == "none":
                    scope.pop("send", None)
                else:
                    scope["send"] = send
            fields["scope"] = scope
            model = self._model_of({**chat, "scope": scope})
            ctx = self.context(chat["course_id"], self._scope_days({"scope": scope}), scope.get("focus", "full"),
                               bool(scope.get("slides")), scope.get("send"), chat_id, model, scope.get("read_all"))
            old = chat.get("scope") or {}          # the student's files count too: they go with every question
            if ctx["tokens"] > ctx["limit"] and ctx["tokens"] > self.context(   # less than before: always fine
                    chat["course_id"], self._scope_days(chat), old.get("focus", "full"), bool(old.get("slides")),
                    old.get("send"), chat_id, model, old.get("read_all"))["tokens"]:
                raise RuntimeError(t("These slides don't fit in this chat: it would hold about {pages}, and one chat "
                                     "holds about {max}. Choose fewer files or turn off the pictures.",
                                     pages=chatlimits.pages(ctx["tokens"]), max=chatlimits.pages(ctx["limit"]))
                                   + self._files_part(ctx))
        if "scope" in fields:                       # (with what was made from it as it is now)
            self._save_scope(chat_id, fields.pop("scope"))
        if fields:
            self.lib.update_chat(chat_id, **fields)
        return self.view(chat_id)

    def _fits(self, chat: dict[str, Any], scope: dict[str, Any], model: str) -> None:
        """Changing a chat's model (the menu in its box): refused when its material doesn't fit the new model's share,
        as create() refuses it; a move to a model at least as big is always fine."""
        now = self._model_of(chat)
        if self.limit(model) >= self.limit(now):
            return
        ctx = self.context(chat["course_id"], self._scope_days({"scope": scope}), scope.get("focus", "full"),
                           bool(scope.get("slides")), scope.get("send"), chat["id"], model, scope.get("read_all"))
        if ctx["tokens"] > ctx["limit"]:
            raise RuntimeError(t("This chat is too big for {model}: about {pages}, and {model} reads about {max} at "
                                 "once. Keep {current}, or start a new chat with fewer class days or highlights only.",
                                 model=self._model_name(model), pages=chatlimits.pages(ctx["tokens"]),
                                 max=chatlimits.pages(ctx["limit"]), current=self._model_name(now)))

    def _too_big(self, ctx: dict[str, Any], model: str) -> Optional[str]:
        """A chat whose material no longer fits its model's window (the AI or the ChatGPT model changed in Settings
        since it was made): what to do, before a question fails for good with the service's own words. Measured
        against the window itself, not the app's margin, so a chat a little over the margin still works."""
        lim = ctx.get("lim")
        if lim is None or lim.provider == "local" or not lim.window or ctx["tokens"] <= lim.window:
            return None
        size, most = chatlimits.pages(ctx["tokens"]), chatlimits.pages(lim.window)
        # (a chat's own model, or a box whose menu offers others: that menu is the quickest way)
        if lim.provider == "claude" or ai.own_model(lim.provider, model) or self._can_pick(lim.provider):
            return t("This chat no longer fits in {model}: about {pages}, and {model} reads about {max} at once. Pick a "
                     "model that reads more in the chat's model menu, or start a new chat with fewer class days or "
                     "highlights only.", model=self._model_name(model), pages=size, max=most)
        return t("This chat no longer fits in the ChatGPT model chosen in Settings → AI: about {pages}, and that model "
                 "reads about {max} at once. Choose a model there that reads more at once, or start a new chat with "
                 "fewer class days or highlights only.", pages=size, max=most)

    def delete(self, chat_id: str) -> None:
        self.stop(chat_id)
        self._drop(chat_id)
        self.lib.delete_chat(chat_id)
        chatfiles.forget(chat_id)

    def stop(self, chat_id: str) -> None:
        with self._lock:
            ev = self._running.get(chat_id)
        if ev is not None:
            ev.set()

    def act(self, chat_id: str, seq: int, i: int, record: Optional[dict[str, Any]] = None,
            pressed: bool = False) -> dict[str, Any]:
        """A clear request's job, started by the page from an answer's ``"now": true`` block (chatactions.js), kept
        with that answer under usage["started"][i], so it starts once. Without ``record`` it is claimed: only for the
        chat's last answer, done, whose block ``i`` says now, and only once ({"claimed": False} after that, on a
        reload, in an old chat). ``pressed``: the student pressed its line's "Make it" (one never started, or left
        half-started): any done answer's block. With ``record`` the claimed one says what was started (its kind,
        values, job id); so may a now block never claimed (its line's Change made the job). A long record is
        shortened, not refused."""
        key = str(int(i))
        with _ACTS:                                 # (read and written in one go: two claims never both win)
            msgs = self.lib.chat_messages(chat_id)
            m = next((x for x in msgs if x["seq"] == int(seq)), None)
            if m is None or m["role"] != "assistant":
                raise RuntimeError(t("This answer no longer exists."))
            started = dict(m["usage"].get("started") or {})
            if record is None:
                taken = key in started and not (pressed and (started[key] or {}).get("state") == "starting")
                if ((not pressed and msgs[-1]["seq"] != m["seq"]) or m["status"] != "done" or taken
                        or not _now_block(m["text"], int(i))):
                    return {"claimed": False}
                started[key] = {"state": "starting"}
            elif key not in started and not _now_block(m["text"], int(i)):
                return {"claimed": False}
            else:                                   # (also a line never claimed: Change made its job)
                started[key] = _short_record(record)
            self.lib.merge_chat_message_usage(chat_id, m["seq"], {"started": started})
        return {"claimed": True, "started": started}

    def note_made(self, chat_id: str, record: Any) -> list[dict[str, Any]]:
        """Something made from this chat in the Make window (its header's Make, a suggestion pressed, a "/make"): kept
        with the chat so it is listed there, with its state, also when the chat is opened again. ``record``: {"id" (the
        job), "state", "values" (what the line says), "after" (the seq of the message it came after)}; one with the
        same job id replaces the one before. The chat's material is not changed by it (_key)."""
        if not isinstance(record, dict):
            raise ValueError(t("Something went wrong"))
        rec = _short_record({k: v for k, v in record.items() if k in ("id", "state", "values", "after", "error")}, 1500)
        with _ACTS:
            chat = self.lib.get_chat(chat_id)
            if chat is None:
                raise RuntimeError(t("This chat no longer exists."))
            scope = dict(chat.get("scope") or {})
            made = [x for x in scope.get("made") or [] if isinstance(x, dict)]
            if rec.get("id"):
                made = [x for x in made if x.get("id") != rec["id"]]
            made = (made + [rec])[-MADE_KEEP:]
            scope["made"] = made
            self.lib.update_chat(chat_id, scope=scope)
        return made

    @staticmethod
    def _claim_answer(msgs: list[dict[str, Any]], answer: Any) -> Optional[tuple[int, dict[str, Any]]]:
        """The picks on a question card (``answer``: {"seq" of its answer, "i" its block, "picks": [[...], ...]}) as
        that answer keeps them: (its seq, its "answered" with these added), or None when they can't be taken: not
        the chat's last finished answer, not an "ask" block, already answered, or nothing picked."""
        answer = answer if isinstance(answer, dict) else {}
        picks = answer.get("picks")
        rows = [[str(x)[:300] for x in (p if isinstance(p, list) else [p]) if str(x).strip()][:6]
                for p in (picks if isinstance(picks, list) else [])][:3]
        try:
            seq, i = int(answer.get("seq")), int(answer.get("i"))
        except (TypeError, ValueError):
            return None
        m = msgs[-1] if msgs else None
        if m is None or m["seq"] != seq or m["role"] != "assistant" or m["status"] != "done":
            return None
        answered = dict((m.get("usage") or {}).get("answered") or {})
        if str(i) in answered or not _ask_block(m["text"], i) or not any(rows):
            return None
        answered[str(i)] = rows
        return seq, answered

    # ------------------------------------------------------------------ asking
    def _reserve(self, chat_id: str) -> threading.Event:
        """The chat held by an edit or a Try again from the check that nothing is answered in it, through what they
        remove, to their own send (send and _answer_here take it over as theirs): a question sent from the box
        meanwhile is refused, never removed half-answered. An answer that has just ended (stopped, done, failed) is
        waited for a moment: its last event reaches the page just before it lets go of the chat."""
        end = time.monotonic() + 1.0
        while True:
            with self._lock:
                if chat_id not in self._running:
                    held = self._running[chat_id] = threading.Event()
                    return held
            if time.monotonic() >= end:
                raise RuntimeError(t("{ai} is still answering the previous question.", ai=ai.ai_name()))
            time.sleep(0.05)

    def _release(self, chat_id: str, held: threading.Event) -> None:
        with self._lock:
            if self._running.get(chat_id) is held:
                del self._running[chat_id]

    def steer(self, chat_id: str, text: str) -> dict[str, Any]:
        """A message that redirects the answer being written (w-chat; Claude Code's steering): that answer is stopped
        (what it wrote stays, as a stopped answer), then ``text`` goes as the next question, told to the AI as a
        redirection of what it was writing (send's ``steer``). With no answer being written it is an ordinary
        question."""
        text = (text or "").strip()
        if not text:
            raise ValueError(t("Type a question first."))
        with self._lock:
            ev = self._running.get(chat_id)
        if ev is not None:
            ev.set()
            end = time.monotonic() + ai.ClaudeSession.STOP_GRACE_S + 5
            looked = False
            while True:
                with self._lock:
                    if chat_id not in self._running:
                        break
                    if chat_id in self._looking and not looked:   # a YouTube lookup (find_video) stops after the
                        looked, end = True, end + LOOKUP_STOP_S       # request it is in: waited for too
                if time.monotonic() >= end:
                    raise RuntimeError(t("{ai} is still answering the previous question.", ai=ai.ai_name()))
                time.sleep(0.05)
        msgs = self.lib.chat_messages(chat_id)
        last = msgs[-1] if msgs else None
        partial = (last.get("text") or "") if ev is not None and last and last.get("role") == "assistant" \
            and last.get("status") == "stopped" else None
        return self.send(chat_id, text, steer=partial)

    def send(self, chat_id: str, text: str, answer: Any = None, *, held: Optional[threading.Event] = None,
             files: Optional[list[dict[str, Any]]] = None, steer: Optional[str] = None) -> dict[str, Any]:
        """Ask ``text``. ``answer``: the picks on the last answer's question card that ``text`` says in words; they
        are kept with that answer together with the question (only when it goes: a send that fails leaves the card
        to answer again), once. ``held``: the chat as _reserve held it for the caller (edit, retry); ``files``: the
        student's files that go on the question (edit), instead of those added since the last one (unsent_files)."""
        chat = self.lib.get_chat(chat_id)
        if chat is None:
            raise RuntimeError(t("This chat no longer exists."))
        text = self._askable(chat, text)
        made = self._make_request(chat, text, files) if answer is None else None
        if made is not None:                        # "make a quiz on week 6": started here, the course not sent
            return self._answer_here(chat_id, text, made, held)
        if held is not None or chat_id not in self._running:   # (made before any lecture was transcribed: now it reads them)
            chat = self._catch_up(chat, text)
        with self._lock:
            if chat_id in self._running and self._running[chat_id] is not held:
                raise RuntimeError(t("{ai} is still answering the previous question.", ai=ai.ai_name()))
            stop = self._running[chat_id] = held if held is not None else threading.Event()
        try:
            history = self.lib.chat_messages(chat_id)
            # the files added since the last question go on this one (the page shows them on it, not on the box)
            pending = self.unsent_files(chat_id, history) if files is None else files
            files = [{k: m.get(k) for k in ("id", "name", "kind", "ext")} for m in pending]
            # a later question about a week the chat doesn't have whole: "Add week 7" under its answer
            offer = self._offer(chat, text) if any(m.get("role") == "user" for m in history) else None
            usage = {**({"files": files} if files else {}), **({"offer": offer} if offer else {}),
                     **({"steer": True} if steer is not None else {})}    # (it redirected the answer before it)
            claimed = None
            with _ACTS:                         # (a question card's picks: kept with the question that says them)
                if answer is not None:
                    claimed = self._claim_answer(self.lib.chat_messages(chat_id), answer)
                    if claimed is None:
                        raise RuntimeError(t("This question was already answered."))
                user_seq = self.lib.add_chat_message(chat_id, "user", text, usage=usage or None)
                seq = self.lib.add_chat_message(chat_id, "assistant", "", status="streaming")
                if claimed is not None:
                    self.lib.merge_chat_message_usage(chat_id, claimed[0], {"answered": claimed[1]})
        except Exception:
            with self._lock:
                self._running.pop(chat_id, None)
            raise
        # (callpool.spawn: the send returns at once, never waiting for a library being loaded)
        spawn(self._answer, "chat", args=(chat, history, text, seq, stop),
              kwargs={"user_seq": user_seq, **({"steer": steer} if steer is not None else {})})
        return {"user_seq": user_seq, "seq": seq, "files": files, **({"offer": offer} if offer else {}),
                **({"steer": True} if steer is not None else {}),
                **({"answered": {"seq": claimed[0], "answered": claimed[1]}} if claimed else {})}

    @staticmethod
    def _askable(chat: dict[str, Any], text: str) -> str:
        """The question as it goes (trimmed), or why it can't (send, and edit before it removes anything)."""
        text = (text or "").strip()
        if not text:
            raise ValueError(t("Type a question first."))
        if ai.provider() == "local" and _quiz_command(text):          # "/quiz": a quiz needs ChatGPT or Claude
            raise RuntimeError(t("Quizzes need ChatGPT or Claude (the offline model is too small for them)."))
        if not chat.get("course_id") and _quiz_command(text):         # (it is saved to a course's Practice tab)
            raise RuntimeError(t("A quiz is saved to a course: start a chat in one for it."))
        return text

    def _make_request(self, chat: dict[str, Any], text: str,
                      files: Optional[list[dict[str, Any]]] = None) -> Optional[str]:
        """The answer to a plainly worded request to make something ("make a quiz on week 6", chatintent.py): its
        sentence and its "now" block, worked out here with no AI request. None for anything else, and also when it
        names a quiz or exam the course doesn't list (the AI asks which), in a Teach me this chat or a chat of no
        course, or when files were added for it (the AI reads them; ``files``: those that go with it, send's)."""
        scope = chat.get("scope") or {}
        if files if files is not None else self.unsent_files(chat["id"], self.lib.chat_messages(chat["id"])):
            return None
        return self.make_answer(chat.get("course_id") or "", text, scope.get("focus") or "")

    def make_answer(self, course_id: str, text: str, focus: str = "") -> Optional[str]:
        """_make_request's answer for a chat of ``course_id`` (also before a new chat is made: the page asks it
        before its "read N pages first" question, which such a request never needs). None with the offline model:
        what it makes needs ChatGPT or Claude, and the AI then says so in its own words."""
        if not course_id or focus == "teach" or ai.provider() == "local":
            return None
        block = chatintent.make_request(text)
        if block is None:
            return None
        name = ""
        if block.get("exam"):
            try:
                e = self.auto_course(course_id).exam(block["exam"])
            except Exception:  # noqa: BLE001 - then the AI works it out
                log.debug("No exam for the request", exc_info=True)
                e = None
            if e is None or not e.get("name"):
                return None
            name = str(e["name"])
        return chatintent.reply(block, name)

    def _answer_here(self, chat_id: str, text: str, answer: str,
                     held: Optional[threading.Event] = None) -> dict[str, Any]:
        """A question answered by the app itself (_make_request): kept as any answer, its "now" block started by the
        page as one the AI wrote (chatactions.js), with no material built and no AI request. A live AI process of
        the chat is told of it with its next question (app_turns: it keeps its own conversation). ``held``: the chat
        as _reserve held it for an edit or a Try again, let go of here."""
        try:
            with self._lock:
                if chat_id in self._running and self._running[chat_id] is not held:
                    raise RuntimeError(t("{ai} is still answering the previous question.", ai=ai.ai_name()))
            usage = {"by_app": True, "all_weeks": True, "acts": 2}   # (its block's weeks: as the prompt's, chat._answer)
            with _ACTS:
                user_seq = self.lib.add_chat_message(chat_id, "user", text)
                seq = self.lib.add_chat_message(chat_id, "assistant", answer, status="done", usage=usage)
            with self._lock:
                live = self._live.get(chat_id)
                if live is not None:
                    if hasattr(live, "seed") and isinstance(getattr(live, "history", None), list):
                        live.history.append((text, answer))  # (ChatGPT: the conversation goes with each question)
                    else:
                        live.app_turns = [*(getattr(live, "app_turns", None) or []), (text, answer)]
        finally:
            if held is not None:
                self._release(chat_id, held)
        log.info("Chat %s: a request to make something, started without the AI's reading (%d chars)", chat_id,
                 len(text))
        # (after the page has its reply: it draws the question first, then the answer starts its line)
        threading.Timer(0.05, lambda: self._emit(chat_id, seq, "done", answer, usage=usage)).start()
        return {"user_seq": user_seq, "seq": seq, "files": [], "by_app": True}

    def retry(self, chat_id: str, seq: int) -> dict[str, Any]:
        """Ask the question behind a failed last answer (or one stopped before it wrote anything) again, replacing both
        (no duplicate in the history)."""
        def failed() -> dict[str, Any]:
            msgs = self.lib.chat_messages(chat_id)
            last = msgs[-1] if msgs else {}
            empty = last.get("status") == "stopped" and not (last.get("text") or "").strip()
            if last.get("seq") != seq or last.get("role") != "assistant" or not (empty or last["status"] == "error"):
                raise RuntimeError(t("Only a failed last answer can be tried again."))
            question = next((m for m in reversed(msgs) if m["role"] == "user"), None)
            if question is None:
                raise RuntimeError(t("Only a failed last answer can be tried again."))
            return question
        failed()
        held = self._reserve(chat_id)                # (held through the delete and the send: _reserve)
        try:
            question = failed()                      # (again, now that nothing else can ask in it)
            self.lib.delete_chat_messages(chat_id, question["seq"])
            sent = self.send(chat_id, question["text"], held=held)
        except BaseException:
            self._release(chat_id, held)
            raise
        return {**sent, "removed_from": question["seq"], "question": question["text"]}

    @staticmethod
    def can_edit(chat: dict[str, Any], msgs: list[dict[str, Any]], seq: int) -> bool:
        """Whether the student's question ``seq`` can be edited: one of theirs, not the first question of a Teach me
        this chat (the app wrote that one from the words picked)."""
        m = next((x for x in msgs if x["seq"] == seq), None)
        if m is None or m.get("role") != "user":
            return False
        first = next((x for x in msgs if x.get("role") == "user"), None)
        return not ((chat.get("scope") or {}).get("focus") == "teach" and first is m)

    def edit(self, chat_id: str, seq: int, text: str) -> dict[str, Any]:
        """The student's question ``seq`` in other words, asked again (ChatGPT's Edit): it, its answer and everything
        after them are removed (no branches), the chat's AI process is closed (it holds the old conversation: the next
        one gets the shortened one again) and the new words go as a new question. The files that were on the question
        go on it again, with those added since the chat's last question that no question had yet (_edit_files), never
        those of the later questions removed. Refused while an answer is being written in this chat (the page shows no
        pencil then); the chat is held from that check to the new question's send (_reserve). What was made from the
        answers removed (a quiz saved, a video plan started) stays in the course, and stays listed in the chat
        (_keep_made)."""
        chat = self.lib.get_chat(chat_id)
        if chat is None:
            raise RuntimeError(t("This chat no longer exists."))
        text = self._askable(chat, text)               # (nothing is removed for a question that can't go)
        held = self._reserve(chat_id)
        try:
            msgs = self.lib.chat_messages(chat_id)
            if not self.can_edit(chat, msgs, int(seq)):
                raise RuntimeError(t("This question can't be edited."))
            files = self._edit_files(chat_id, msgs, int(seq))
            self._keep_made(chat_id, msgs, int(seq))
            self.lib.delete_chat_messages(chat_id, int(seq))
            self._drop(chat_id)
            log.info("Chat %s: question %d edited, %d messages removed", chat_id, int(seq),
                     sum(1 for m in msgs if m["seq"] >= int(seq)))
            sent = self.send(chat_id, text, held=held, files=files)
        except BaseException:
            self._release(chat_id, held)
            raise
        scope = (self.lib.get_chat(chat_id) or {}).get("scope") or {}
        # (what was made, as the chat lists it now: the page's list moves with it)
        return {**sent, "removed_from": int(seq), "question": text,
                "made": [x for x in scope.get("made") or [] if isinstance(x, dict)]}

    def _edit_files(self, chat_id: str, msgs: list[dict[str, Any]], seq: int) -> list[dict[str, Any]]:
        """The student's files that go on question ``seq`` edited (read before anything is removed): those that were
        on it (still in the chat), then those no question had yet (unsent_files over the whole chat). A later
        question's files stay off it, though that question goes too."""
        have = {m.get("id"): m for m in chatfiles.listing(chat_id)}
        q = next((m for m in msgs if m["seq"] == seq), None) or {}
        own = [have[f.get("id")] for f in (q.get("usage") or {}).get("files") or [] if f.get("id") in have]
        ids = {m.get("id") for m in own}
        return own + [m for m in self.unsent_files(chat_id, msgs) if m.get("id") not in ids]

    def _keep_made(self, chat_id: str, msgs: list[dict[str, Any]], seq: int) -> None:
        """An edit removes the messages from ``seq`` on: what was made from them (a started line's job, a quiz saved
        from an answer, what the Make window made after them) is kept in the chat's list of what it made, under the
        message before (none: only in the strip under its title). The things themselves are not touched."""
        kept = [m for m in msgs if m["seq"] < seq]
        after = kept[-1]["seq"] if kept else 0
        moved: list[dict[str, Any]] = []
        for m in msgs:
            if m["seq"] < seq:
                continue
            u = m.get("usage") or {}
            for r in (u.get("started") or {}).values():
                if isinstance(r, dict) and r.get("state") == "started" and r.get("id"):
                    moved.append({"id": r["id"], "state": "started", "values": r.get("values") or {}, "after": after})
            q = u.get("quiz")
            if isinstance(q, dict) and q.get("id"):
                moved.append({"id": q["id"], "state": "started", "saved": True, "after": after,
                              "values": {"kind": "quiz", "real": "quiz", "title": q.get("title") or ""}})
        with _ACTS:
            chat = self.lib.get_chat(chat_id)
            if chat is None:
                return
            scope = dict(chat.get("scope") or {})
            made = [x for x in scope.get("made") or [] if isinstance(x, dict)]

            def later(x: dict[str, Any]) -> bool:
                try:
                    return int(x.get("after") or 0) >= seq
                except (TypeError, ValueError):
                    return False
            if not moved and not any(later(x) for x in made):
                return
            made = [{**x, "after": after} if later(x) else x for x in made]
            ids = {x.get("id") for x in made if x.get("id")}
            made = (made + [_short_record(x, 1500) for x in moved if x["id"] not in ids])[-MADE_KEEP:]
            self.lib.update_chat(chat_id, scope={**scope, "made": made})

    def _emit(self, chat_id: str, seq: int, state: str, text: str, **extra: Any) -> None:
        self._s.emit({"type": "chat", "chat_id": chat_id, "seq": seq, "state": state, "text": text, **extra})

    def _key(self, chat: dict[str, Any]) -> tuple[Any, ...]:
        """What a chat's process is made for: a question whose key differs starts a new one, with everything again."""
        p, level = ai.provider(), self._effort(chat)
        # (what was made from it is only listed in it: not the AI's material)
        material = {k: v for k, v in (chat.get("scope") or {}).items() if k not in ("effort", "made", "models")}
        material["uploads"] = chatfiles.ids(chat["id"])     # a file added or removed: it all goes again
        # Claude's process is told a new level in place (ClaudeSession.set_effort; _session starts a new one when it
        # can't), except Haiku's, whose thinking budget is set when it starts; the others take a new one with the next
        # question. Another model: a new process (Claude) or session, which gets the conversation so far
        fixed = p == "claude" and "haiku" in (self._model_of(chat) or "sonnet").lower()
        return p, self._model_of(chat), json.dumps(material, sort_keys=True), level if fixed else ""

    def upcoming(self, chat: Optional[dict[str, Any]], ctx: dict[str, Any]) -> Optional[dict[str, Any]]:
        """What the next question of a chat (None: a new chat) has besides the lectures, for the line above the box:
        ``how`` "sent" (it goes with the question: a new chat, a new Claude process, ChatGPT and Codex every time),
        "kept" (Claude's process got it with an earlier question and still has it) or "search" (the offline model
        reads the passages of these that match the question). None when nothing goes."""
        went = outgoing(ctx)
        if went is None:
            return None
        p = (ctx.get("parts") or {}).get("provider") or ai.provider()
        if p == "local":
            return {**went, "how": "search"}
        if p == "claude" and chat is not None:
            with self._lock:
                live = self._live.get(chat["id"])
            if live is not None and live.alive() and live.key == self._key(chat):
                # it has what its first message carried (none: every picture was too heavy, and nothing goes again)
                had = getattr(live, "outgoing", None)
                return {**had, "how": "kept"} if had else None
        return {**went, "how": "sent"}

    @staticmethod
    def _take_level(live: Any, level: str) -> bool:
        """The chat's level for its next question, in its live session: the stateless ones take any; Claude's process
        is told it in place (set_effort). False: it can't, and a new process is started."""
        if hasattr(live, "seed") or ai.provider() != "claude":
            _set_level(live, level)
            return True
        if getattr(live, "effort", level) == level:
            return True
        return bool(getattr(live, "set_effort", None) and live.set_effort(level))

    def _take_files(self, live: Any, chat: dict[str, Any], key: tuple[Any, ...], level: str) -> bool:
        """Files the student added to a chat whose Claude process is live: their text and pictures go with the next
        question instead of a new process that reads the whole chat again (the owner's screenshot in a whole-course
        chat cost a ~637k-token cache write, 18 Dec). Only when nothing else changed, none was removed, and they are
        small (ADDED_TEXT_TOKENS, ADDED_PICTURES, with those still waiting to go) and go whole (none cut short, none a
        scan with nothing to send); else False (a new process, as before)."""
        if hasattr(live, "seed") or not isinstance(getattr(live, "key", None), tuple) or len(live.key) != 4:
            return False
        if live.key[:2] != key[:2] or live.key[3] != key[3] or getattr(live, "effort", level) != level:
            return False
        try:
            old, new = json.loads(live.key[2]), json.loads(key[2])
        except (TypeError, ValueError):
            return False
        had, now = list(old.pop("uploads", []) or []), list(new.pop("uploads", []) or [])
        added = [u for u in now if u not in had]
        if old != new or not added or any(u not in now for u in had) or new.get("focus") == "teach":
            return False
        lim = (getattr(live, "reading", None) or {}).get("lim")
        # files added before and not sent yet (Stop pressed before their question went): the limits are for all of them
        waiting = list(getattr(live, "added_blocks", None) or [])
        room = ADDED_TEXT_TOKENS - sum(ai.text_tokens(b.get("text") or "") for b in waiting if b.get("type") == "text")
        if room <= 0:
            return False
        try:
            col = chatfiles.collect(chat["id"], can_images=bool(lim is not None and lim.pictures > 0))
            files = [f for f in col["files"] if f[0].get("id") in added]
            up = chatfiles.assemble({**col, "files": files, "pages": [p for _, _, ps in files for p in ps]},
                                    max_text_tokens=room)
        except Exception:  # noqa: BLE001 - a new process reads them as before
            log.debug("The added files couldn't go with the question", exc_info=True)
            return False
        # only files that go whole: one cut short (too long, a very long page, a second file left with no room) or a
        # scan with nothing to send is read by a new process, which reads far more and the cut pages in batches
        if up["text_tokens"] >= room or up.get("cut_pages") or any(it.get("cut") or it.get("unread")
                                                                     for it in up["items"]):
            return False
        if len(up["images"]) + sum(b.get("type") == "image" for b in waiting) > ADDED_PICTURES \
                or any(isinstance(pic, chatslides.PdfFile) for _, pic in up["images"]):
            return False
        # the pictures its conversation may hold in all (chatlimits: the API refuses a request with more): over that,
        # a new process (it sends the pictures that fit, and says which went as text)
        pictures = sum(getattr(pic, "pages", 1) for _, pic in up["images"])
        if pictures and (lim is None or getattr(live, "pictures_sent", 0) + pictures > lim.pictures):
            return False
        blocks: list[dict[str, Any]] = [{"type": "text", "text": (
            "(The student just added these files to the chat. Treat them like the ones under STUDENT'S FILES and cite "
            "them by their labels.)" + (f"\n\n=== STUDENT'S FILES (added) ===\n\n{up['text']}" if up["text"] else ""))}]
        for label, pic in up["images"]:
            path = pic.path() if hasattr(pic, "path") and callable(pic.path) else pic
            if path:
                blocks += [{"type": "text", "text": label}, ai.image_block(Path(path))]
        live.added_blocks = waiting + blocks            # (after those still waiting: Stop put them back)
        live.key = key
        went = dict(getattr(live, "outgoing", None) or {"video": [], "slides": [], "files": []})
        went["files"] = list(went.get("files") or []) + [{"id": it["id"], "name": it["name"], "kind": it["kind"]}
                                                         for it in up["items"] if it.get("sent") != "none"]
        live.outgoing = went
        live.extra_tokens = getattr(live, "extra_tokens", 0) + up["text_tokens"] + up["picture_tokens"]
        live.pictures_sent = getattr(live, "pictures_sent", 0) + pictures
        log.info("Chat %s: %d added file(s) go with the next question (no new process)", chat["id"], len(added))
        return True

    def _session(self, chat: dict[str, Any]) -> tuple[ai.ClaudeSession, Optional[list[tuple[str, Path]]]]:
        """The chat's live Claude process, or a new one when there is none for this model and material; for a
        new one the slide images to attach to its first message are returned too (else None)."""
        cid = chat["id"]
        level = self._effort(chat)
        key = self._key(chat)
        with self._lock:
            live = self._live.get(cid)
        if live is not None and live.alive():
            # the same material: kept (Claude told a new level in place); files added to it: they go with this
            # question (Claude keeps them). Either way the conversation and its prompt cache stay (w-chat)
            if (live.key == key and self._take_level(live, level)) or self._take_files(live, chat, key, level):
                return live, None
        with self._lock:
            old = self._live.pop(cid, None)
        if old is not None:
            self._close_later(old)
        scope = chat.get("scope") or {}
        ctx = self.context(chat["course_id"], self._scope_days(chat), scope.get("focus", "full"), bool(scope.get("slides")),
                           scope.get("send"), cid, self._model_of(chat), scope.get("read_all"))
        # (a chat of a course none of whose lectures is transcribed yet, or of no course, reads what it has: r4-chat)
        if not ctx["n_days"] and self._scope_days(chat):
            raise RuntimeError(t("The class days of this chat are no longer available."))
        too_big = self._too_big(ctx, self._model_of(chat))
        if too_big:
            raise RuntimeError(too_big)
        session = ai.new_session(ctx["system"], model=self._model_of(chat) or "sonnet", effort=level)
        if hasattr(session, "use_cache_key"):           # ChatGPT's prompt cache, found by the chat (not its prompt)
            session.use_cache_key(cid)
        session.key = key
        session.notices = ctx["notices"]                # shown with the answer it starts with (not sent to the AI)
        session.upload_passages = ctx["upload_passages"]   # the offline model: the student's files, matched per question
        # "Read everything": the pages read in batches before a question, and what this process has had of them
        session.full_days = ctx["full_days"]           # (the matching passages of other lectures leave them out)
        session.reading = {"pages": ctx["read_pages"], "lim": ctx["lim"], "model": self._model_of(chat) or "sonnet",
                           "room": ctx["room"], "first_bytes": ctx["first_bytes"], "on": ctx["read"]["on"],
                           "picture_pages": ctx["picture_pages"]}
        # what is in its conversation, counted only once a question really went (session.ask): Claude keeps it all,
        # the others get the first message's pictures again with every question
        session.notes_given = False                     # Claude got the notes (it keeps them)
        session.pages_sent = set()                      # the pages it got in full with a question
        session.pictures_sent = sum(getattr(pic, "pages", 1) for _, pic in ctx["images"])
        session.extra_tokens = 0                        # the notes and pictures added with questions (Claude)
        session.weight = chatlimits.text_bytes(ctx["system"])     # what its next request weighs before this question
        session.outgoing = outgoing(ctx)                # the slides and files it gets, said under each question
        session.lectures = lectures_of(ctx)             # (and the lectures beside them, in that line's list)
        session.course_now = self._course_now(chat)     # the assessments and what was made, as its COURSE says them
        session.made_given = set()                      # the plans, sheets and quizzes it got whole (Claude keeps them)
        with self._lock:
            self._live[cid] = session
            idle = sorted((s.last_used, c) for c, s in self._live.items() if c != cid and c not in self._running)
            extra = [self._live.pop(c) for _, c in idle[:max(0, len(self._live) - MAX_LIVE)]]
        for s in extra:
            self._close_later(s)
        return session, ctx["images"]

    def _answer(self, chat: dict[str, Any], history: list[dict[str, Any]], question: str, seq: int,
                stop: threading.Event, user_seq: Optional[int] = None, steer: Optional[str] = None) -> None:
        cid = chat["id"]
        user_seq = seq - 1 if user_seq is None else user_seq
        went: dict[str, Any] = {}          # what went with the question, for the line under it (once it went)
        tools_used: list[dict[str, Any]] = []      # what the app looked up for it (find_video), shown with the answer
        text = ""
        quiz = _quiz_command(question)                 # "/quiz": the AI gets the quiz's instruction (chatquiz.py)
        last_emit, last_save = [0.0], [time.monotonic()]
        shown: list[dict[str, Any]] = []               # the student's notices with this answer (never the AI's input)
        made_by = ai.provider()                        # kept with them: they name this AI, not the one chosen later
        # what the student waits for: getting the material ready, sending, thinking, writing, a retry (aiwait)
        # (its usage: the reading's progress is over once it says something: the page shows the wait then)
        wait = aiwait.Wait(lambda snap: self._emit(cid, seq, "streaming", text, wait=snap,
                                                   usage={"notices": shown} if shown else {}),
                           ai=ai.ai_name(), provider=made_by, model=self._model_of(chat), level=self._effort(chat),
                           kind="chat", where="chat")

        clean = LiveWithoutCallMarkup()                # (a stray tool call's markup is never shown)

        def on_text(so_far: str) -> None:
            nonlocal text
            text = clean(so_far)
            now = time.monotonic()
            if now - last_emit[0] >= EMIT_EVERY_S:
                last_emit[0] = now
                self._emit(cid, seq, "streaming", text, wait=wait.snapshot(),
                           **({"usage": {"notices": shown}} if shown else {}))
            if now - last_save[0] >= SAVE_EVERY_S:     # keep the partial answer if the app is closed meanwhile
                last_save[0] = now
                self.lib.update_chat_message(cid, seq, text, "streaming")

        try:
            self._emit(cid, seq, "streaming", "", wait=wait.snapshot())
            session, images = self._session(chat)
            if images is not None:                          # a new process: everything goes with its first question
                wait.stage(kind="chat.first")
            content: list[dict[str, Any]] = []
            weight = getattr(session, "weight", 0)          # what the request weighs so far (chatlimits)
            if images is not None:                          # a new process: give it what it has not seen
                shown += notices.fresh(getattr(session, "notices", None) or [], history)
                if shown:
                    self._emit(cid, seq, "streaming", "", usage={"notices": shown})
                unread = unread_mine = heavy = 0
                mine = False
                # the pictures' real weight, within what the first request may carry (the room for the notes and the
                # conversation kept): a page that would go over goes as text only, and the student is told
                rd = getattr(session, "reading", None) or {}
                cap = rd.get("first_bytes") or 0
                dropped: list[Any] = []                     # the pages whose pictures were left out (chatread.Page)

                def add(label: str, block: dict[str, Any], pages: int = 1) -> bool:
                    nonlocal weight, heavy
                    w = chatlimits.block_bytes(block) + chatlimits.text_bytes(label) + 40
                    if cap and weight + w > cap:
                        heavy += pages
                        dropped.extend((rd.get("picture_pages") or {}).get(label) or [])
                        return False
                    content.extend([{"type": "text", "text": label}, block])
                    weight += w
                    return True

                def header(text: str) -> None:
                    nonlocal weight
                    content.append({"type": "text", "text": text})
                    weight += chatlimits.text_bytes(text) + 40

                start = len(content)            # where the pictures begin (ChatGPT/Codex resend from here to the last)
                if images:
                    if (chat.get("scope") or {}).get("focus") == "teach":
                        from .teach import PICTURES_HEADER

                        header(PICTURES_HEADER)
                    elif not chatfiles.is_upload(images[0][1]):
                        header("The slide images of these lectures, in order:")
                    for label, path in images:
                        if stop.is_set():
                            break
                        if (chatfiles.is_upload(path) or isinstance(path, chatslides.PdfFile) and chatfiles.pages_folder(
                                Path(path.pdf))) and not mine:
                            mine = True
                            header("Pictures of the files the student added, in order:")
                        if isinstance(path, chatslides.PdfFile):             # a whole PDF, as a file
                            pdf = path.path()
                            if pdf is None:
                                unread += path.pages
                                continue
                            add(label, ai.pdf_block(pdf, path.name), path.pages)
                            continue
                        if isinstance(path, (chatslides.PagePicture, chatfiles.UploadPicture, chatfiles.PptxPicture)):
                            upload = chatfiles.is_upload(path)          # a page: drawn now
                            path = path.path()
                            if path is None:            # the course's slide files, or the student's own files
                                if upload:
                                    unread_mine += 1
                                else:
                                    unread += 1
                                continue
                        add(label, ai.image_block(path))
                if unread:
                    shown += notices.fresh([notices.notice("pages_unreadable", n=unread)], history)
                if unread_mine:
                    shown += notices.fresh([notices.notice("uploads_unreadable", n=unread_mine)], history)
                if heavy:
                    later = self._text_only(session, dropped)
                    session.outgoing = _without(getattr(session, "outgoing", None), dropped, later)
                    if dropped:                     # the AI's list of what it got says pictures: it is told otherwise,
                        note = text_only_note(dropped, later)   # before the pictures, so the AIs that get them again
                        content.insert(start, {"type": "text", "text": note})     # with every question get it too
                        weight += chatlimits.text_bytes(note) + 40
                    shown += notices.fresh([notices.notice("request_full", "info", n=heavy,
                                                           **({"read": True} if later else {}))], history)
                if history and hasattr(session, "seed"):
                    session.seed(history)               # it sends the conversation with every question itself
                elif history:
                    content.append({"type": "text", "text": replay_text(history)})
                    weight += chatlimits.text_bytes(content[-1]["text"])
            elif getattr(session, "app_turns", None):    # requests the app answered itself since its last question
                content.append({"type": "text", "text": app_turns_text(session.app_turns)})
                weight += chatlimits.text_bytes(content[-1]["text"])
                session.app_turns = []
            added = getattr(session, "added_blocks", None) if images is None else None
            if added:                                   # files added since its last question (_take_files)
                session.added_blocks = None
                content.extend(added)
                weight += sum(chatlimits.block_bytes(b) for b in added)
            if hasattr(session, "seed"):                # the conversation goes with every question too
                weight += sum(chatlimits.text_bytes(q) + chatlimits.text_bytes(a)
                              for q, a in (getattr(session, "history", None) or [])[-ai.ChatGPTSession.MAX_TURNS:])
            asked_from = len(content)                       # what follows weighs on top of ``weight``
            blocks, read, commit = self._read(session, cid, seq, question, history, stop, shown, weight, wait)
            content += blocks
            if read and read.get("pages") and not read.get("again"):
                wait.read(int(read["pages"]))             # "Went through all N pages": said with what comes next
                wait.phase("prepare")                     # (the question is put together: the reading is over)
            shown += self._refused(read, history, shown)         # Codex turned the chosen model down while reading
            if read and read.get("full"):
                shown += notices.fresh([notices.notice("pictures_full", "info")], history)
            if read and read.get("unread"):
                shown += notices.fresh([notices.notice("pages_not_read", n=len(read["unread"]),
                                                       labels=read["unread"][:12])], history)
            scope = chat.get("scope") or {}
            found, sources = "", []
            # course files and other lectures that match the question; none for "/quiz" ("/quiz 5 Bayes" too): a quiz
            # is on the chat's own material, and its sources must be ones the app can open (chatquiz.facts)
            try:            # (a Teach me this chat: only what the words picked point to, kept small)
                if not quiz and scope.get("focus") != "teach" and chat.get("course_id"):
                    found, sources = retrieve(self.lib, chat["course_id"], question,
                                              skip_days=self._skip_days(chat, session))
            except Exception:  # noqa: BLE001 - the answer works without it
                log.debug("retrieval failed", exc_info=True)
                found, sources = "", []
            turn, made_from = question, None
            # a stopped answer's end is said again only to Claude's process: the others' conversation (a new process's
            # replay) has it, marked
            again = images is None and not hasattr(session, "seed")
            if quiz:                                        # the quiz's instruction, and what its sources are found in
                turn, made_from = self._quiz_turn(chat, quiz, history)
            elif steer is not None:                         # it redirects the answer the student just stopped
                turn = steer_text(steer, question, again)
            elif made_by != "local" and stopped_last(history):      # (the offline model always writes English)
                turn = after_stop_text(stopped_last(history) if again else "", question)
            # the offline model: the passages of the student's files that match the question (and the one before it),
            # first, so that its small window keeps them before the other passages
            asked = " ".join([question] + [m.get("text") or "" for m in history[-2:] if m.get("role") == "user"])
            mine = "" if quiz else chatfiles.local_pick(getattr(session, "upload_passages", None) or [], asked)
            if mine:
                content.append({"type": "text", "text": mine})
            news, about, given, now = self._course_news(chat, session, "" if quiz else question, history,
                                                        images is not None)
            for extra in (news, about):
                if extra:
                    content.append({"type": "text", "text": extra})
            if found:
                content.append({"type": "text", "text": found})
            content.append({"type": "text", "text": turn})
            kept_from = getattr(session, "turns_kept", 0)     # (ChatGPT, offline: the turns this answer adds after it)
            if stop.is_set():
                res = {"text": "", "usage": {}, "stopped": True}
                if images is not None:              # it never got its first message: afresh next time
                    self._drop(cid)
                elif added:                         # the files added go with the next question instead (its process,
                    session.added_blocks = added    # and what it holds, stay)
            else:
                wait.expect(weight + sum(chatlimits.block_bytes(b) for b in content[asked_from:]),
                            0 if hasattr(session, "seed") else getattr(session, "pictures_sent", 0))
                went = self._went(session, images is not None or bool(added), made_by, read)
                if went:                                    # kept with the question, and said under it now
                    self.lib.merge_chat_message_usage(cid, user_seq, {"sent": went})
                    self._emit(cid, seq, "streaming", text, wait=wait.snapshot(),
                               asked={"seq": user_seq, "sent": went},
                               **({"usage": {"notices": shown}} if shown else {}))
                with aiwait.tracking(stop, wait):
                    res = session.ask(content, on_text, stop)
                _kept_without_markup(session, res.get("text") or "")
                aiuse.note(ai.provider(), res.get("usage"))   # (the tally in Settings → AI → Advanced)
                self._sent(session, content, res["text"])     # it went: what the conversation now holds
                if not hasattr(session, "seed"):             # (Claude keeps it; the others get it again each time)
                    session.made_given, session.course_now = given, now
                commit()
                if res.get("model_refused"):                  # Codex turned the chosen model down: said once
                    shown += notices.fresh([notices.notice("codex_model", "info", model=res["model_refused"])], history)
                if not quiz:              # it asked the app to look something up (find_video): the results, then the rest
                    res, tools_used = self._use_tools(chat, session, res, on_text, stop, wait)
            # no stray tool-call markup; a stopped answer is kept as the page showed it while it streamed (``live``:
            # a call's input or a tag not finished when Stop was pressed goes too, never said again on Continue)
            text = without_call_markup(res["text"], live=bool(res["stopped"])) if res["text"] else text
            state = "stopped" if res["stopped"] else "done"
            if state == "done" and not text.strip() and res["text"].strip():     # only a stray tool call: it failed,
                raise RuntimeError(t("{ai} could not answer.", ai=ai.ai_name()))  # and Try again asks once more
            # a note the AI kept about the student (memory.py): taken out of the answer, said under it (and one the
            # special-category filter refused: said under it too, without its words)
            not_kept: list[dict[str, str]] = []
            remembered = self._remember(chat, text, not_kept) if state == "done" and not quiz else []
            if "\"remember\"" in text:
                text = without_tools(text, ("remember",))
            if state == "stopped":                  # (a stopped answer's words stay, read as stopped: nothing in it
                text = cut_short(text)              # is remembered, started, looked up or saved as a quiz)
                if hasattr(session, "keep_stopped"):        # and so in the conversation ChatGPT and the offline
                    session.keep_stopped(kept_from,         # model get again: what the page keeps (no stray tool-call
                                         lambda a: cut_short(without_call_markup(a, live=True)))   # markup), marked
            usage = {**(res["usage"] or {}), "ai": made_by, **({"sources": sources} if sources else {}),
                     **({"tools": tools_used} if tools_used else {}),
                     **({"remembered": remembered} if remembered else {}),
                     **({"not_kept": not_kept} if not_kept else {}),
                     **({"read": read} if read else {}),
                     **({"notices": shown, "notices_ai": made_by} if shown else {}),
                     # its buttons' weeks are all the weeks the exam covers (the prompt says so since 5.0), so pressing
                     # one may save them; an older answer's are only the ones to make the plan for (chatactions.js)
                     **({"all_weeks": True} if "```ieustudia" in text else {}),
                     # its blocks follow the prompt with "now" and suggestions (5.0): a video_plan with topics is the
                     # full plan unless it says "quick"; an older one's is Quick videos (chatactions.js)
                     **({"acts": 2} if "```ieustudia" in text else {}),
                     # the lectures its "L2" means, as they were numbered for it (Add week may number them anew)
                     **({"days": list(self._scope_days(chat))} if _CITES_LECTURE.search(text) else {})}
            if made_from is not None and state == "done":  # the quiz in the answer: saved, a card under it
                usage.update(self._quiz_saved(chat, quiz, made_from, text, first=not history))
            self.lib.update_chat_message(cid, seq, text, state, usage)
            if not session.alive():
                self._drop(cid)
            self._emit(cid, seq, state, text, usage=usage, limits=ai.usage_limits(),
                       **({"asked": {"seq": user_seq, "sent": went}} if went else {}))
        except Cancelled:                           # stopped while the pages were read: what was read is kept
            reading = kept(self._reading.pop(cid, None))
            shown += self._refused(reading, history, shown)
            usage = {"read": {**reading, "stopped": True}, "ai": made_by,
                     **({"notices": shown, "notices_ai": made_by} if shown else {})}
            self.lib.update_chat_message(cid, seq, text, "stopped", usage)
            self._drop(cid)                         # it may not have got its first message: start afresh next time
            self._emit(cid, seq, "stopped", text, usage=usage, limits=ai.usage_limits(),
                       **({"asked": {"seq": user_seq, "sent": went}} if went else {}))
        except Exception as exc:  # noqa: BLE001 - reported in the chat
            log.warning("Chat %s failed: %s", cid, exc)
            msg = str(exc) or t("{ai} could not answer.", ai=ai.ai_name())
            # failed while the pages were read (Try again goes on from there), or after (none is read again): said
            reading = kept(self._reading.get(cid))
            shown += self._refused(reading, history, shown)
            extra = {"read": {**reading, "failed": True}} if reading and reading.get("pages") else {}
            self.lib.update_chat_message(cid, seq, text, "error", {"error": msg, "notices_ai": made_by, **extra,
                                                                   **({"notices": shown} if shown else {})})
            self._drop(cid)
            self._emit(cid, seq, "error", text, error=msg, limits=ai.usage_limits(),
                       **({"asked": {"seq": user_seq, "sent": went}} if went else {}),
                       usage={"notices_ai": made_by, **extra, **({"notices": shown} if shown else {})})
        finally:
            self._reading.pop(cid, None)
            with self._lock:
                self._running.pop(cid, None)
            if self.lib.get_chat(cid) is None:     # deleted while its process was starting
                self._drop(cid)
            lim = ai.usage_limits()
            if lim:
                self.lib.set_meta("claude_limits", json.dumps(lim))

    def _remember(self, chat: dict[str, Any], text: str,
                  not_kept: Optional[list[dict[str, str]]] = None) -> list[dict[str, Any]]:
        """The note an answer's "remember" block asks to keep (one, memory.add: off, empty or the same as one kept: not
        again), as the answer keeps it: [{"id", "text", "kind"}]. One the special-category filter refuses is not kept
        and goes in ``not_kept`` as {"reason": "sensitive"} (never its words, nor which kind of detail it held: the
        line under the answer needs neither)."""
        out = []
        for b in [b for b in _blocks(text) if b.get("action") == "remember"][:1]:
            try:
                item = memory.add(self.lib, b.get("text"), str(b.get("kind") or ""),      # (for every course unless
                                  course_id=(chat.get("course_id") or "") if b.get("course") else "")   # it says)
            except memory.Refused:
                if not_kept is not None:
                    not_kept.append({"reason": "sensitive"})
                item = None
            except Exception:  # noqa: BLE001 - the answer is kept all the same
                log.debug("A memory note was not kept", exc_info=True)
                item = None
            if item:
                out.append({k: item[k] for k in ("id", "text", "kind")})
        return out

    # ------------------------------------------------------------------ the app's tools (w-chat)
    def _use_tools(self, chat: dict[str, Any], session: Any, res: dict[str, Any], on_text: Any,
                   stop: threading.Event, wait: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """An answer that ends with lookup blocks (TOOLS) gets the app's results as its next turn and goes on from
        there, in the same answer (at most TOOL_ROUNDS rounds, TOOL_PER_ROUND lookups in one and TOOL_MOST in all).
        What was looked up comes back too, for the lines and cards under the answer."""
        used: list[dict[str, Any]] = []
        cid = chat["id"]
        for _ in range(TOOL_ROUNDS):
            calls = tool_blocks(res.get("text") or "")[:max(0, TOOL_MOST - len(used))]
            if res.get("stopped") or not calls:
                break
            said = without_tools(res["text"])
            on_text(said)
            if stop.is_set():                       # stopped as the answer ended: what it said, nothing looked up
                res = {**res, "text": said, "stopped": True}
                break
            if wait is not None:
                wait.stage(label=t("Searching YouTube and checking the videos…")
                           if any(b.get("action") == "find_video" for b in calls) else t("Looking it up in the course…"))
            results = []
            with self._lock:
                self._looking.add(cid)              # (steer waits for the lookup to stop)
            try:
                for b in calls:
                    if stop.is_set():
                        break
                    note, rec = self._run_tool(chat, b, stop)
                    results.append(note)
                    used.append(rec)
            finally:
                with self._lock:
                    self._looking.discard(cid)
            if wait is not None:
                wait.stage()
            if stop.is_set():                       # Stop or Steer during the lookup: the AI is never asked again;
                used = [u for u in used if u.get("videos")]     # what it said stays, as a stopped answer (the videos
                res = {**res, "text": said, "stopped": True}    # found stay under it; the rest it never read)
                break
            follow = [{"type": "text", "text": TOOL_RESULTS_HEAD + "\n\n" + "\n\n".join(results)}]
            lead = said + "\n\n" if said else ""
            with aiwait.tracking(stop, wait):
                more = session.ask(follow, lambda so_far: on_text(lead + so_far), stop)
            _kept_without_markup(session, more.get("text") or "")
            aiuse.note(ai.provider(), more.get("usage"))
            self._sent(session, follow, more.get("text") or "")
            res = {**more, "text": lead + (more.get("text") or ""), "usage": _add_usage(res.get("usage"), more.get("usage"))}
        if used and tool_blocks(res.get("text") or ""):       # (more lookups than rounds: the last block never shows)
            res = {**res, "text": without_tools(res["text"])}
        return res, used

    def _run_tool(self, chat: dict[str, Any], block: dict[str, Any], stop: threading.Event) -> tuple[str, dict[str, Any]]:
        """One lookup: the note for the AI and its record (find_video: YouTube searched and the best videos checked
        through their captions, as Quick videos does: quickvideos._found; the course's: lookups.run)."""
        from . import quickvideos, videos, ytprefs

        if block.get("action") != "find_video":
            return lookups.run(self.lib, self._s.settings, chat, block)
        topic = " ".join(str(block.get("topic") or block.get("query") or "").split())[:120]
        rec: dict[str, Any] = {"action": "find_video", "topic": topic, "videos": []}
        topics = quickvideos.chat_topics([topic], []) if topic else []
        if not topics:
            return "find_video: no topic was given, so nothing was searched.", rec
        try:
            got = quickvideos._found(self.lib, self._s.settings, chat.get("course_id") or "", [], topics,
                                     ytprefs.load().lang, None, stop)
        except videos.VideoError as exc:
            rec["error"] = str(exc)
            return (f"find_video \"{topic}\": YouTube could not be searched now ({exc}). Say so in one sentence and "
                    f"give this search link instead: {quickvideos._search_url(topic)}"), rec
        found = (got.get("topics") or [{}])[0]
        cards = (found.get("cards") or [])[:3]
        rec.update(videos=[{k: c.get(k) for k in ("video", "title", "channel", "duration_s", "view_count", "url",
                                                   "start", "line", "line_at")} for c in cards],
                   inspected=got.get("inspected", 0), search_url=found.get("search_url") or "")
        if not cards:
            return (f"find_video \"{topic}\": {got.get('inspected', 0)} videos were checked and none fits (other "
                    f"languages, or captions that don't talk about it). Say so and give this search link: "
                    f"{found.get('search_url') or quickvideos._search_url(topic)}"), rec
        rows = []
        for i, c in enumerate(cards, start=1):
            mins = int(round((c.get("duration_s") or 0) / 60))
            views = c.get("view_count")
            at = f", starts at {videos.fmt_ts(c['start'])} where it talks about it" if c.get("start") else ""
            said_line = f"; its captions say: \"{c['line'][:160]}\"" if c.get("line") else ""
            rows.append(f"{i}. \"{c.get('title')}\" by {c.get('channel')} ({mins} min"
                        + (f", {views:,} views" if isinstance(views, int) else "") + f"{at}){said_line}. Link: {c.get('url')}")
        return (f"find_video \"{topic}\": the app searched YouTube and checked {got.get('inspected', 0)} videos through "
                f"their captions. The best:\n" + "\n".join(rows)), rec

    def _course_now(self, chat: dict[str, Any]) -> str:
        """The course's assessments and what was made for it, as they are now ("" for a Teach me this chat, which has
        no course information)."""
        if (chat.get("scope") or {}).get("focus") == "teach" or not chat.get("course_id"):
            return ""
        try:
            return course_now(self.lib, self._s.settings, chat["course_id"])
        except Exception:  # noqa: BLE001 - the answer works without it
            log.debug("the course's assessments couldn't be read", exc_info=True)
            return ""

    def _course_news(self, chat: dict[str, Any], session: Any, question: str, history: list[dict[str, Any]],
                     fresh: bool) -> tuple[str, str, set[tuple[str, str]], str]:
        """What goes with this question of the course's information, so that a chat's process isn't started again for
        it: its assessments and what was made when they changed since the process got them, and the text of the plan,
        sheet or quiz the question is about (made.py). Also what the AI then has: the ones it got whole, and the
        course's information."""
        from . import made

        given = set(getattr(session, "made_given", None) or ())
        if (chat.get("scope") or {}).get("focus") == "teach" or not chat.get("course_id"):
            return "", "", given, ""
        had, now = getattr(session, "course_now", None), self._course_now(chat)
        news = ("Changed in the app since (this replaces what COURSE says about it):\n" + now) \
            if now and had is not None and now != had else ""
        about = ""
        try:
            stays = not hasattr(session, "seed")
            skip = given if stays else ()
            chars = LOCAL_MADE_CHARS if ai.provider() == "local" else made.TEXT_CHARS
            about, whole = made.asked(self.lib, chat["course_id"], question, skip, chars) if question else ("", [])
            # a follow-up ("is the second video enough?"): the AI no longer has the text the question before came with
            if question and not about and (fresh or not stays):
                last = next((m.get("text") or "" for m in reversed(history) if m.get("role") == "user"), "")
                about, whole = made.asked(self.lib, chat["course_id"], last, skip, chars) if last else ("", [])
            given |= set(whole)
        except Exception:  # noqa: BLE001 - the answer works without it
            log.debug("what was made couldn't be read", exc_info=True)
            about = ""
        return news, about, given, now

    def _skip_days(self, chat: dict[str, Any], session: Any) -> list[str]:
        """The class days whose whole transcript the AI has: no passages of them are searched for a question (the
        chosen days; for the whole course, the lectures that went whole)."""
        focus = (chat.get("scope") or {}).get("focus", "full")
        if focus == "full":
            return self._scope_days(chat)
        return list(getattr(session, "full_days", None) or []) if focus == "course" else []

    def _quiz_turn(self, chat: dict[str, Any], quiz: dict[str, Any],
                   history: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
        """"/quiz": what the AI gets instead of the student's words, and what the quiz's sources are found in (the
        chat's lectures and the course files it sees: chatquiz.py)."""
        from . import chatquiz

        scope = chat.get("scope") or {}
        days = self._scope_days(chat)
        ctx = self.context(chat["course_id"], days, scope.get("focus", "full"), bool(scope.get("slides")),
                           scope.get("send"), chat["id"], self._model_of(chat), scope.get("read_all"))
        files = (ctx.get("files") or {}).get("files") or []
        ids = [str(x["id"]) for x in files]
        made_from = chatquiz.facts(self.lib, self._s.settings, chat["course_id"], days, ids)
        said = any(m.get("role") == "assistant" and (m.get("text") or "").strip() for m in history)
        # the quizzes the conversation had already, and whether the answer just before was one ("/quiz" twice: a new
        # quiz on the chat's material, not one on the quiz before)
        asks = [m for m in history if m.get("role") == "user" and _quiz_command(m.get("text") or "")]
        again = len(history) >= 2 and history[-1].get("role") == "assistant" and history[-2] in asks
        asked = chatquiz.prompt(made_from, quiz["n"], quiz["topics"], said, days,
                                {str(x["id"]): x.get("label") or x.get("title") or "" for x in files},
                                again=again, quizzed=bool(asks))
        return asked, {**made_from, "chat_files": ids}

    def _quiz_saved(self, chat: dict[str, Any], quiz: dict[str, Any], made_from: dict[str, Any],
                    text: str, first: bool = False) -> dict[str, Any]:
        """The quiz in a "/quiz" answer, saved to the course's Practice tab: {"quiz": its id, title and size} for the
        page's "Play quiz" card, else {"quiz_error"} (the answer stays as it was written). A chat that began with
        "/quiz" is named after its quiz (not "/quiz 5")."""
        from . import chatquiz

        try:
            made = chatquiz.save(self.lib, chat["course_id"], made_from, text, quiz["n"], chat["id"],
                                 made_from.get("chat_files"))
        except Exception:  # noqa: BLE001 - the answer is still there to read
            log.warning("The chat's quiz could not be saved", exc_info=True)
            made = None
        if made is None:
            return {"quiz_error": chatquiz.unread()}
        if first and not chat.get("title"):
            self.lib.update_chat(chat["id"], title=made["title"][:120])
        self._s.emit({"type": "plan", "id": made["id"], "course_id": chat["course_id"], "status": "done",
                      "stage": "done", "progress": 1.0, "message": "", "error": "", "title": made["title"],
                      "kind": "quiz", "source": "chat"})
        return {"quiz": made}

    @staticmethod
    def _text_only(session: Any, dropped: list[Any]) -> bool:
        """The pages whose pictures the first message couldn't carry (their real weight was over what it may carry):
        with "Read everything" on they are read in batches like the rest (their notes take the room their pictures
        were counted in). Whether they are."""
        rd = getattr(session, "reading", None)
        session.pictures_sent = max(0, getattr(session, "pictures_sent", 0) - len(dropped))
        if not dropped or not rd or not rd.get("on") or rd.get("lim") is None or not rd["lim"].pictures:
            return False
        known = {p.key for p in rd.get("pages") or []}
        extra = [p for p in dropped if p.key not in known]
        rd["pages"] = list(rd.get("pages") or []) + extra
        rd["room"] = int(rd.get("room") or 0) + sum(p.tokens for p in extra)
        return True

    @staticmethod
    def _refused(read: Optional[dict[str, Any]], history: list[dict[str, Any]],
                 shown: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The notice that Codex turned the chosen model down in a "Read everything" batch (the batch was read again
        with its default model, so the chat's own question never sees the refusal); taken out of ``read``, and not
        given twice (``shown``: this answer's notices so far)."""
        refused = read.pop("model_refused", "") if read else ""
        if not refused and ai.provider() == "codex":    # turned down in a retry that was then stopped or failed
            chosen = appconfig.load().codex_model
            refused = chosen if chosen and chosen in ai.codex_rejected() else ""
        if not refused:
            return []
        return notices.fresh([notices.notice("codex_model", "info", model=refused)],
                             [*history, {"usage": {"notices": shown}}])

    @staticmethod
    def _went(session: Any, fresh: bool, made_by: str, read: Optional[dict[str, Any]]) -> dict[str, Any]:
        """What the AI had with a question besides the lectures, kept with the question (empty: nothing). ``how``:
        "sent" with this very request (a new process's first message; ChatGPT and Codex get the first message's
        pictures again with every question), "kept" (Claude's process got them with an earlier question and keeps
        them: they are not sent again) or "search" (the offline model takes no pictures or whole files: it gets the
        passages of them that match). ``how`` is about the slides and files only. ``pages``: the pages "Read
        everything" sent in full with this very question, whatever ``how`` says (they are chosen for each question:
        a "kept" record says them apart, as sent now)."""
        went = getattr(session, "outgoing", None)
        pages = int((read or {}).get("relevant") or 0)
        if not went and not pages:
            return {}
        how = "search" if made_by == "local" else "sent" if fresh or hasattr(session, "seed") or not went else "kept"
        lectures = getattr(session, "lectures", None) or []        # (named in its list: r4-chat)
        return {**(went or {"video": [], "slides": [], "files": []}), "how": how, "ai": made_by,
                **({"pages": pages} if pages else {}), **({"lectures": lectures} if lectures else {})}

    @staticmethod
    def _sent(session: Any, content: list[dict[str, Any]], answer: str) -> None:
        """A question went: what the AI's next request weighs before its own question (chatlimits). Claude keeps the
        whole conversation (every block and answer stays in it); the others get the first message's pictures again
        with every question (their conversation is counted per question)."""
        if hasattr(session, "seed"):
            session.weight = chatlimits.text_bytes(getattr(session, "system", "") or "") + sum(
                chatlimits.block_bytes(b) for b in getattr(session, "slides", None) or [])
        else:
            session.weight = (getattr(session, "weight", 0) + sum(chatlimits.block_bytes(b) for b in content)
                              + chatlimits.text_bytes(answer or ""))

    def _read(self, session: Any, cid: str, seq: int, question: str, history: list[dict[str, Any]],
              stop: threading.Event, shown: list[dict[str, Any]],
              weight: int = 0, wait: Any = None) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]], Any]:
        """"Read everything" before a question: the pages that don't go whole are read in batches (chatread; kept, so
        only what isn't read yet), with progress in the chat. Returns the blocks for the question (the notes, the pages
        that matter most for it as pictures; this question's only), what was read, and what to note once the question
        has really gone (``commit``: a Stop before it leaves the session as it was).

        Claude keeps the notes in its conversation: they go once; the others get them every time. What a question adds
        stays within the room the chat kept for it (``reading["room"]`` tokens; Claude: less what earlier questions
        added) and within what one request may weigh (``weight``: the request so far): notes that would not fit are
        shortened, and pictures that would not fit are left out (``full``: said to the student)."""
        rd = getattr(session, "reading", None) or {}
        pages, lim = rd.get("pages") or [], rd.get("lim")
        if not pages or lim is None:
            return [], None, lambda: None
        stateless = hasattr(session, "seed")               # ChatGPT, the Codex CLI, the offline model
        local = lim.provider == "local"
        per = ai.chars_per_token(lim.provider)
        blocks: list[dict[str, Any]] = []
        room = int(rd.get("room") or 0) - (0 if stateless else getattr(session, "extra_tokens", 0))
        size = lim.request_bytes - weight if lim.request_bytes else None
        used = 0                                            # tokens this question adds

        saved = [0.0]

        def progress(st: dict[str, Any]) -> None:
            info = {k: v for k, v in st.items() if k != "notes"}
            self._reading[cid] = info
            if info.get("total"):                          # nothing to read: no progress to show
                self._emit(cid, seq, "streaming", "", usage={"reading": info, **({"notices": shown} if shown else {})},
                           **({"wait": wait.snapshot()} if wait is not None else {}))
                if time.monotonic() - saved[0] >= READING_SAVE_S:   # if the app closes now, the answer says what
                    saved[0] = time.monotonic()                     # was kept (its notes are on disk already)
                    self.lib.update_chat_message(cid, seq, "", "streaming", {"reading_kept": kept(info)})

        if getattr(session, "notes_given", False) and not stateless:
            notes = chatread.cached(pages, lim)             # already in the conversation
            res = {"pages": len(pages), "read": len(notes), "cached": len(notes), "done": 0, "total": 0,
                   "unread": [], "again": True}
        else:
            res = chatread.read(pages, question, lim, chatread.default_request(lim, rd.get("model", "")), stop,
                                progress)
            notes = res.pop("notes")
            if local:                                       # its window holds a few pages: the notes that match
                asked = " ".join([question] + [m.get("text") or "" for m in history[-2:] if m.get("role") == "user"])
                text = chatread.pick(pages, notes, asked)
            else:
                fitted, short = chatread.fit_notes(pages, notes, max(0, room), per)
                if short:
                    log.info("Read everything: the notes were shortened to fit the %d tokens left", room)
                    res["shortened"] = True
                text = chatread.notes_text(pages, fitted)
            if text:
                blocks.append({"type": "text", "text": text, "_turn": True})
                used += ai.text_tokens(text, per)
                if size is not None:
                    size -= chatlimits.block_bytes(blocks[-1])
        # never more pictures than the AI takes: those of the chat's first message go with every request (ChatGPT)
        # or stay in the conversation (Claude, which also keeps the ones sent with earlier questions); nor more than
        # the room left, in tokens and in the request's weight
        most = min(chatread.RELEVANT_PAGES, lim.pictures - getattr(session, "pictures_sent", 0))
        done = set() if stateless else getattr(session, "pages_sent", set())
        fresh = [p for p in pages if p.key not in done]
        best = chatread.relevant(fresh, notes, question, max(0, most)) if lim.pictures else []
        added: list[str] = []
        full = (len(chatread.relevant(fresh, notes, question, chatread.RELEVANT_PAGES)) - len(best)
                if lim.pictures and most < chatread.RELEVANT_PAGES else 0)      # the AI's count of pictures reached
        for p in best:
            if used + p.tokens > room or (size is not None and size < p.bytes):
                full += 1
                continue
            path = p.picture.path() if hasattr(p.picture, "path") else p.picture
            if path is None:
                continue
            label = {"type": "text", "text": f"{p.label} (in full: it matters for this question)", "_turn": True}
            block = {**ai.image_block(Path(path)), "_turn": True}
            w = chatlimits.block_bytes(block) + chatlimits.block_bytes(label)
            if size is not None and w > size:               # heavier than it was counted
                full += 1
                continue
            blocks += [label, block]
            added.append(p.key)
            used += p.tokens
            if size is not None:
                size -= w
        res["relevant"] = len(added)
        if full:
            res["full"] = full

        def commit() -> None:
            """The question went: Claude now holds these notes and pictures (the others get them again each time)."""
            if stateless:
                return
            session.notes_given = True
            session.pages_sent = getattr(session, "pages_sent", set()) | set(added)
            session.pictures_sent = getattr(session, "pictures_sent", 0) + len(added)
            session.extra_tokens = getattr(session, "extra_tokens", 0) + used
        return blocks, res, commit

    def _effort(self, chat: dict[str, Any]) -> str:
        """The chat's reasoning level: its own, else (a ChatGPT chat from before) the one its model level meant, else
        the one in Settings."""
        scope = chat.get("scope") or {}
        return effort.resolve("chat", scope.get("effort", ""), legacy="" if "effort" in scope else chat.get("model") or "",
                              settings=self._s.settings, model=self._model_of(chat))

    def _model_of(self, chat: dict[str, Any]) -> str:
        """The chat's own model for the AI chosen now (ai.own_model): Claude's is its ``model``; a ChatGPT model's slug
        or an offline model's key is kept in its scope ("models", one per AI: ChatGPT's also for the Codex CLI). ""
        for the one in Settings."""
        p = ai.provider()
        if p == "claude":
            return chat.get("model") or ""
        picks = (chat.get("scope") or {}).get("models")
        return ai.own_model(p, str(picks.get(PICK_AS.get(p, p)) or "")) if isinstance(picks, dict) else ""

    @staticmethod
    def _can_pick(p: str) -> bool:
        """The chat box's model menu shows for ``p`` (chatauto.js: it lists two models or more)."""
        try:
            return len(ai.chat_models(p)["models"]) > 1
        except Exception:  # noqa: BLE001 - Settings' words then
            return False

    def _model_name(self, model: str) -> str:
        """A model as the student knows it: "Sonnet", "GPT-6", "Qwen3 1.7B" (the one in Settings for "")."""
        p = ai.provider()
        listed = ai.chat_models(p)
        own = ai.own_model(p, model) or listed["default"]
        if p == "claude":
            return (own or self._s.settings.ai_model or "sonnet").capitalize()
        return next((m["label"] for m in listed["models"] if m["id"] == own and m["label"]), own or ai.ai_name())

    def _new_model(self, model: str) -> tuple[str, dict[str, Any]]:
        """A new chat's model as the page sends it: Claude's (its ``model``; Settings' when it names none) and, for
        ChatGPT and the offline model, the scope that keeps its own ({} = Settings')."""
        p = ai.provider()
        claude = model if model in MODELS else (self._s.settings.ai_model if self._s.settings.ai_model in MODELS
                                                else "sonnet")
        own = ai.own_model(p, model) if p != "claude" else ""
        if own and own not in [m["id"] for m in ai.chat_models(p)["models"]]:
            own = ""                                    # (not one this account or PC offers: Settings')
        return claude, ({"models": {PICK_AS.get(p, p): own}} if own else {})

    # ------------------------------------------------------------------ processes
    def _close_later(self, session: ai.ClaudeSession) -> None:
        th = threading.Thread(target=session.close, name="chat-close", daemon=True)
        th.start()
        with self._lock:
            self._closing = [x for x in self._closing if x.is_alive()] + [th]

    def _drop(self, chat_id: str) -> None:
        with self._lock:
            s = self._live.pop(chat_id, None)
        if s is not None:
            self._close_later(s)

    def _reaper(self) -> None:
        # (an event's wait, not time.sleep: it ends with the service, and a test that stands in for time.sleep
        # never makes the reapers of services earlier tests left spin and starve every other thread)
        while not self._ended.wait(30):
            now = time.monotonic()
            with self._lock:
                idle = [c for c, s in self._live.items()
                        if c not in self._running and (now - s.last_used > IDLE_CLOSE_S or not s.alive())]
            for c in idle:
                self._drop(c)

    def shutdown(self) -> None:
        """App is closing: end every Claude process right away."""
        self._ended.set()
        with self._warm_lock:
            self._warm_off, self._warm_next = True, None
        with self._lock:
            for ev in self._running.values():
                ev.set()
            sessions = list(self._live.values())
            self._live.clear()
            closing = list(self._closing)
        for s in sessions:
            s.terminate()
        for th in closing:
            th.join(timeout=6)

    # ------------------------------------------------------------------ export
    def export(self, chat_id: str) -> Path:
        v = self.view(chat_id)
        course = self.lib.get_course(v["course_id"]) if v["course_id"] else None
        if course is None and v["course_id"]:
            raise RuntimeError(t("Unknown course."))
        en = self._day_labels(self.lib.get_chat(chat_id) or {}, shown=False)      # the exported file stays English
        days = ", ".join(f"{d['long']} ({d['kind']})" for d in en)
        answers = [m for m in v["messages"] if m["role"] != "user"]     # the AI that wrote them, not the one chosen now
        made_by = ai.answered_by(answers[-1]) if answers else ""
        title = v["title"] or "New chat"         # the heading and the file name stay English
        lines = [f"# {title}", "",
                 *([f"**Course:** {v['course_name']}  ", f"**Class days:** {days}  "] if course is not None
                   else ["**Course:** none (a general chat)  "]),
                 f"**Model:** {ai.model_label(v['model'], v.get('effort', ''), made_by)}" + (" · highlights only" if v["focus"] == "highlights" else ""),
                 "", f"*Chat with {' and '.join(ai.chat_ais(answers))} in IEUStudia, exported "
                 f"{dt.datetime.now():%Y-%m-%d %H:%M}.*", "", "---", ""]
        for m in v["messages"]:
            if m["role"] == "user":
                q = m["text"].strip()      # (one that starts with a quote, "Ask about this", or a list: on lines of its own)
                lines += ["**You:**", "", q, ""] if QUESTION_BLOCK.match(q) else [f"**You:** {q}", ""]
                added = [f.get("name") or "" for f in (m["usage"].get("files") or [])]
                if added:                           # the files added with it, as the chat shows them on it
                    lines += [f"*Added: {', '.join(added)}*", ""]
            else:              # the app's notices and an error as alert blocks (GitHub and Obsidian draw them)
                who = ai.PROVIDER_LABELS.get(ai.answered_by(m)) or "AI"
                notes = [notices.markdown(n) for n in (m["usage"].get("notices") or [])]
                if m["status"] == "error":
                    notes.append(notices.alert("CAUTION", f"{who} could not answer: {m['usage'].get('error') or 'error'}"))
                if not m["text"].strip() and not notes:
                    continue
                lines += [f"**{who}:**", ""] + [x for n in notes for x in (n, "")]
                if m["text"].strip():           # (a "/quiz" answer: its sentence and the quiz's name, not its JSON)
                    lines += [_quiz_readable(m["text"], m["usage"]).strip() +
                              (" *(stopped)*" if m["status"] == "stopped" else ""), ""]
                lines += ["---", ""]
        stamp = ((self.lib.get_chat(chat_id) or {}).get("created_at") or "")[:10]
        name = safe_name(f"{stamp} - {title}" if stamp else title, limit=110) + f" [{chat_id[:6]}]"
        where = course_dir(self._s.output_root, course, self.lib.courses(True)) if course is not None \
            else Path(self._s.output_root)          # (a general chat: no course's folder)
        path = where / "AI chats" / f"{name}.md"
        atomic_write(path, dollar_math("\n".join(lines).rstrip()) + "\n")
        return path
