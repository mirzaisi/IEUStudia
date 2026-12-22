<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="src/studia/assets/logo.svg" width="92" height="92" alt="IEUStudia logo">
  </picture>
</p>

<h1 align="center">IEUStudia</h1>

<p align="center">
  An unofficial study app for İzmir University of Economics students.<br>
  Your IEULearn courses in one place, your lectures as text, and help getting ready for every quiz and exam.
</p>

<p align="center">
  <a href="https://github.com/mirzaisi/IEUStudia/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/mirzaisi/IEUStudia?label=download&color=111111"></a>
  <a href="https://github.com/mirzaisi/IEUStudia/actions/workflows/ci.yml"><img alt="Tests" src="https://github.com/mirzaisi/IEUStudia/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-111111"></a>
</p>

<p align="center">
  <a href="https://github.com/mirzaisi/IEUStudia/releases/latest/download/IEUStudia-Setup.exe"><b>Download for Windows</b></a>
  &nbsp;·&nbsp; <a href="#on-a-mac">Mac</a>
  &nbsp;·&nbsp; <a href="#run-it-from-source-macos-and-linux">Linux</a>
  &nbsp;·&nbsp; <a href="#details">Details</a>
</p>

<p align="center">
  <img src="docs/demo.gif" width="880" alt="A short tour with made-up data: Home, the page of Quiz 3, the Make window for videos, then Ask is asked to make a video plan for Quiz 3 and starts it">
</p>

> [!NOTE]
> IEUStudia is a student project. It is not from İzmir University of Economics, and İEÜ, IEULearn and Panopto have
> nothing to do with it.

## Install

1. Download [IEUStudia-Setup.exe](https://github.com/mirzaisi/IEUStudia/releases/latest/download/IEUStudia-Setup.exe)
   and run it. You don't need admin rights.
2. The installer isn't code-signed yet, so your browser and Windows may warn you. In Edge open the download list,
   click *⋯*, then *Keep*, *Show more*, *Keep anyway*. In the SmartScreen window choose *More info*, then *Run anyway*.
3. Open IEUStudia. A short setup checks your PC, picks a speech model, connects AI if you want it and signs you in
   to IEULearn.

It updates itself when you click *Update*. You need Windows 10 or 11 (64-bit) and 4 GB of memory. On Linux you can
[run it from source](#run-it-from-source-macos-and-linux). An Intel Mac can't run IEUStudia yet.

### On a Mac

You need a Mac with Apple silicon (M1 or newer) and macOS 14 Sonoma or newer.

1. Download [IEUStudia-mac.dmg](https://github.com/mirzaisi/IEUStudia/releases/latest/download/IEUStudia-mac.dmg)
   from the latest release and open it.
2. Drag IEUStudia onto the Applications folder next to it.
3. Open IEUStudia from Applications. The app isn't signed by Apple yet, so the first time macOS stops it and says it
   can't check it. Click *Done* (or *OK*), open System Settings, go to *Privacy & Security*, scroll down to the line
   about IEUStudia and click *Open Anyway*. Confirm with *Open Anyway* again and your password. You only do this
   once.

To update, click *Update* in the app: it downloads the new version and opens it in a Finder window, and you drag
IEUStudia onto Applications again and choose *Replace*. A version updated this way should open without the step
above.

A Mac transcribes on its own graphics processor with the *Fast & accurate* speech model (large-v3-turbo, a 1.6 GB
download the first time), through Apple's [MLX](https://github.com/ml-explore/mlx). How fast IEUStudia itself
transcribes a lecture hasn't been measured on a student's Mac yet. The one number so far is not the app's: on
GitHub's virtual M1 Mac, mlx-whisper 0.4.3 (the project IEUStudia's MLX code comes from) with MLX 0.33 ran this model
at about 9 times real time on a 10-minute lecture in one language, with correct text. IEUStudia listens to each
passage in English and in Turkish, so expect less. While a lecture is transcribed, the queue shows what it runs on and
how fast it goes, in seconds of lecture per second. If it goes slower than the lecture itself, the queue says so
while the lecture runs, with what helps.

If the graphics processor can't load the model, IEUStudia frees memory and loads it once more. *Maximum accuracy*
that doesn't fit in the graphics processor's memory, or doesn't load there, runs as *Fast & accurate* instead, and a
message says so; it never runs as *Small*. If the model still can't load, or the graphics processor stops in the
middle twice, the lecture stops with a message saying what to do, and its row offers *Transcribe on the processor
(slow)*: that lecture alone, with the same model, on the processor (it downloads the processor's copy of the model
first, another 1.6 GB for *Fast & accurate*). On an M3 MacBook Pro's processor a 65-minute lecture took 3 hours 22
minutes with *Fast & accurate*, so that is the slow way out, not the usual one. Apart from *Maximum accuracy* running
as *Fast & accurate*, IEUStudia never switches to another model or to the processor on its own. *Processor only* in
*Settings → Lectures* sends every lecture to the processor.

On a MacBook Air, expect it to take longer. An Air has no fan, so under a long full load the chip slows down as it
warms up, and a long transcription uses a lot of battery: keep it plugged in. The microphone in the chat isn't there
yet.

## What it does

- **Home**: your next quiz or exam with the days left, what's new this week, and where you left off.
- **Courses**: each week's topics, slides and recordings, and what your lecturer said about quizzes and exams.
- **Exam pages**: what a quiz or exam covers, what's still missing and how ready you are.
- **Lectures as text**: recordings are transcribed on your own PC. Search them and jump to the moment something was said.
- **Ask**: a chat that reads your whole course. Ask it to make something and it starts. Or speak your question: the mic writes it as you talk, on your PC.
- **Make**: *Videos*, *Study guide*, *Cheatsheet*, *Quiz* or *Cards*, set to your next exam.
- **My study**: everything you made, your cards for today and the questions you got wrong.
- **Calendar**: quizzes, exams, deadlines and class days, with reminders.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/ask.png" alt="Ask: asked for a video plan for Quiz 3, it starts it, with Change and Stop"><br><sub>Ask for something and it starts right away.</sub></td>
    <td width="50%"><img src="docs/screenshots/make.png" alt="The Make window, set to Quiz 3 and its weeks"><br><sub>Make opens set to your next exam.</sub></td>
  </tr>
</table>

AI is optional. It uses your own ChatGPT or Claude plan, or a small offline model. Without AI, the course and
exam pages, your lectures, search and the Calendar still work.

## Your data

IEUStudia runs on your PC. There is no IEUStudia server and no account. Your EkoID password goes only to
learn.ieu.edu.tr. Course text goes to ChatGPT or Claude only when you ask, under your own account. Installed copies
are counted anonymously, with no ID and nothing about you, and the counts are
[public](https://github.com/mirzaisi/IEUStudia/blob/usage/USAGE.md). [All the details](#privacy).

## Contact

Questions, ideas, or something not working? Message me, I'd like to hear about it.

<p>
  <a href="https://www.instagram.com/mirzaisi"><img src="docs/contact/instagram.svg" width="16" height="16" alt=""> Instagram</a>
  &nbsp;·&nbsp;
  <a href="https://www.linkedin.com/in/mirzaisi/"><img src="docs/contact/linkedin.svg" width="16" height="16" alt=""> LinkedIn</a>
</p>

The same two links are in the app, at the bottom of the sidebar and in *Settings → About*. Something others may run
into too is best as an [issue](https://github.com/mirzaisi/IEUStudia/issues), so the answer helps everyone.

---

# Details

The rest of this page is for when you want the full story.

- [Features in detail](#features-in-detail)
- [AI: the choices and what they cost](#ai-the-choices-and-what-they-cost)
- [Transcription and speech models](#transcription-and-speech-models)
- [Settings](#settings)
- [Questions and fixes](#questions-and-fixes)
- [Privacy](#privacy)
- [Run it from source (macOS and Linux)](#run-it-from-source-macos-and-linux)
- [Building, tests and contributing](#building-tests-and-contributing)
- [Disclaimer and license](#disclaimer-and-license)

## Features in detail

The sidebar has *Home*, *Ask*, *My study* and *Calendar*, then your courses. Ctrl+K finds any page, feature or
setting, also by the name it had before 5.0. IEUStudia is in English or Turkish: it follows your system's language,
and you can switch in *Settings → Appearance* or on the first screen of the setup. Transcripts and study material
stay in the language of the course unless you choose otherwise. In a chat the AI answers in the language you ask in.

<details>
<summary><b>Home</b></summary>

Your next quiz or exam sits on top with the days left and where you are with its lectures, videos, study guide and
quiz. *Carry on* takes you back to what you were doing. *Coming up* lists quizzes, exams and deadlines. *New this
week* has new recordings, files and announcements, and *Sum up* writes the week in a few lines. *Check for new* looks
at IEULearn, and *Get lectures ready* transcribes what's left and downloads the files, after asking.

From two weeks before your first final, *Finals* lists each midterm and final with the days left and how ready you
are, with *Today's plan*: a short list of what to do today, made from your own data without AI. Each exam shows
there once, so *Coming up* leaves them out. A small counter beside the date shows how many days in a row you studied.
*What do I need on the final?*, on a course page and a final's page, works out the final score each letter grade
needs. The grades you type stay on your PC.

<img src="docs/screenshots/home.png" width="880" alt="Home with made-up data: the next quiz with the days left, Carry on, Coming up and New this week">
</details>

<details>
<summary><b>Course pages</b></summary>

<img src="docs/screenshots/course.png" width="760" alt="A course page with made-up data: the cover, the next quiz and the Weeks tab">

A course page has four tabs:

- *Weeks*: each week's topics from the syllabus (in English and Turkish), the slides and PDFs, and the recordings of
  your own section. *Transcribe week* transcribes one week; *Transcribe missing lectures* does all that are left.
- *From your lecturer*: one list by date of what your lecturer said in class and in announcements about quizzes,
  exams, homework and changes to the schedule.
- *Study*: what you made for the course.
- *About*: the learning outcomes, the assessment plan and the course details.

The next quiz sits at the top with a button that opens its page.
</details>

<details>
<summary><b>Quiz and exam pages</b></summary>

<img src="docs/screenshots/exam.png" width="760" alt="The page of Quiz 3 with made-up data: the weeks it covers, what is missing and how far each part is">

Every quiz and exam has a page, even a final that's only in the syllabus. It shows the weeks it covers (the ones
your lecturer announced, or a guess you can change), the day and the days left, what was taught before it, what
your lecturer said about it, what's still missing, how well you know it and what you made for it. A day or a set of
weeks that is only a guess says so. *Transcribe missing lectures* queues what's left, and a question typed at the
bottom opens a chat about that exam. Set the exact day once and the Calendar and your reminder follow it.
</details>

<details>
<summary><b>Lectures as text</b></summary>

<img src="docs/screenshots/transcript.png" width="760" alt="A transcribed lecture with made-up data: a slide from the screen recording above the text, with timestamps">

Pick a lecture and it's transcribed on your PC with Whisper. Lectures are mostly in English; Turkish parts are kept
the way they were said and marked `[TR]`. Each paragraph links to its moment in the recording, and the slides from the
screen recording show up next to the text. When those slides match pages of your course files, the lecture says which
pages it was taught from. You can play a lecture inside IEUStudia with the slide and the text following along.

One search box covers all your lectures, the words on their slides and your course files, in English or Turkish.
Mark a paragraph to come back to it, with a note if you like.
</details>

<details>
<summary><b>Ask</b></summary>

*Ask* opens a chat right away. Pick a course, or use a *General chat* that isn't about one course. It works without
any transcribed lecture: it reads the course's files too.

- It reads the whole course, the weeks you ask about first. What doesn't fit is read in parts. One line says what
  it reads, with *Change*.
- Answers point to the exact lecture moment or page they come from, and can draw a diagram or a small demo in the
  chat.
- Ask it to make something ("make a video plan for Quiz 3") and it starts at once. A line says what it took (the
  quiz, the weeks, the minutes), with *Change* and *Stop*. What a chat made is listed at its top.
- When it isn't sure what you mean, it asks you, with options to pick from.
- After an answer it may suggest up to three next steps. Nothing starts until you press one.
- The mic button writes what you say into the box while you talk, on your PC, with your speech model. Nothing leaves
  your PC, and you read the text and change it before *Send* (or press *Send* while talking: it stops and sends). It
  needs an NVIDIA graphics card the app can use and fast enough for it; on other PCs there is no mic button (Windows'
  own *Win+H* types by voice anywhere).
- Select anything you don't get in an answer, a cheatsheet or a study guide, and *Teach me this* explains it from
  zero. Its check question waits for your try, with a hint, a bigger hint or one worked step when you're stuck.
- Files with grades, attendance or a class list are never picked for the AI on their own. You can still add one
  yourself.
</details>

<details>
<summary><b>Make</b></summary>

*Make*, on a course page, an exam page or in a chat, opens one window for five kinds. It starts set to your next
exam and its weeks; change them in one line. Files that aren't on your PC yet are downloaded first, and lectures not
transcribed yet can be transcribed first.

- *Videos*: the best lesson for each topic of your weeks. That's the part of your own lecture that teaches it, or a
  YouTube video checked against what your course covers (by its captions, or its sound transcribed on your PC). No
  repeats, only the part you need, and the minutes you pick are the most it takes. Without AI you get *Quick videos*: two YouTube videos per topic in a few seconds.
- *Study guide*: *Short* has the key ideas, the formulas and practice with solutions. *Full* teaches everything in
  the weeks, with worked examples and figures from your slides.
- *Cheatsheet*: every formula, definition and method, compact and ready to print. A few weeks fit on one or two A4
  pages. Each topic says where it was taught, with a star where your lecturer stressed it.
- *Quiz*: questions like your lecturer's, each pointing to the slide or lecture moment it comes from. A wrong answer
  shows why and can play the minute of the lecture where it was taught. Worked problems check your final answer.
- *Cards*: flashcards that come back when you're about to forget them. They can go to Anki too.

<img src="docs/screenshots/videos.png" width="760" alt="A video plan: a part of your own lecture and YouTube videos, with a checklist">
</details>

<details>
<summary><b>My study, Calendar, saving and notifications</b></summary>

- **My study** lists everything you made, newest first, with search and a filter by kind. It also shows each course's
  cards for today and the questions you got wrong, with *Go over them*.
- **Calendar** shows quizzes, exams, IEULearn deadlines with their time, class days, make-up and cancelled classes,
  and entries of your own. IEUStudia reminds you before them (you choose how early), and all of it can go into Google
  Calendar or Outlook.
- **Saving**: a lecture, a week, a whole course or a chat can be saved as PDF, Word, Markdown, text or subtitles.
  *Export for AI chat* makes a zip for ChatGPT or Claude on the web; pick an exam and it adds a one-page brief and
  ready prompts for a quiz, cards and a cheatsheet. Paste what they write back on the course's *Study* tab: quizzes
  play with scores and cards join your deck. Copied formulas paste as LaTeX.
- **Notifications**: if you want, IEUStudia keeps checking IEULearn every 30 minutes after you close its window (its
  icon stays next to the clock) and tells you about new recordings, announcements and files. It can start with
  Windows. It never transcribes or downloads anything on its own.
</details>

**Renamed in 5.0:** the Exam room is now each exam's page, the review sheet and the study pack are now *Study guide*
(Short and Full), Study plans and Practice are now *My study*, and full sync is now *Get lectures ready*. What you
made before still opens.

## AI: the choices and what they cost

AI is optional and runs only when you ask for something. IEUStudia has no paid plan of its own: AI uses a plan you
already have, and counts against its normal limits. The chat can show how much of them you have used.

| Choice | What you need | What you get |
|---|---|---|
| ChatGPT | A ChatGPT plan that apps may use: Plus and Pro can; for Free and Go, OpenAI decides | The chat and all of Make |
| Claude | Claude Pro or Max | The same |
| ChatGPT through the Codex CLI | A ChatGPT plan with Codex | The same, for people who already use the Codex CLI |
| Offline model | Free, but at least 8 GB of memory | Short notes and simple questions on your PC (Qwen3 1.7B or 4B). Make offers only Quick videos |
| No AI | Nothing | The AI buttons are hidden. Course and exam pages, lectures, search, the Calendar, Quick videos and Export for AI chat still work |

Change your choice any time in *Settings → AI*. Claude thinks at *Medium* by default; you can pick another level
there or per question. Higher levels use more of your plan, and the app tells you once.

<details>
<summary><b>How ChatGPT and Claude are connected</b></summary>

You don't need the ChatGPT or Claude desktop apps, and IEUStudia never sees your ChatGPT or Claude password. The
setup shows a short checklist and goes through it with you, without a terminal.

<img src="docs/screenshots/setup-ai.png" width="640" alt="The checklist that connects ChatGPT: Continue with ChatGPT, then your plan and a test message">

- **ChatGPT** uses *Continue with ChatGPT*, OpenAI's sign-in for open-source apps. You sign in on OpenAI's page and
  allow IEUStudia to use your plan; nothing is installed. In [ChatGPT's settings](https://chatgpt.com/settings/usage)
  you can see the use, set a limit or disconnect.
- **Claude** works through [Claude Code](https://code.claude.com/docs), Anthropic's official command-line tool,
  because Anthropic only allows signing in with a Claude subscription through its own apps. The checklist installs it
  from claude.ai, opens Anthropic's sign-in, checks your plan and sends a short test message.
- **The Codex CLI** checklist, under *Other ways to connect*, works the same way: it installs OpenAI's
  [Codex CLI](https://github.com/openai/codex) if it's missing (on Windows, without Node.js), opens its sign-in and
  sends a test message.

If a step fails, it says why, and *Settings → AI* has the same checklist for later.
</details>

AI can be wrong. Answers point to the lecture moments and pages they're based on so you can check them, and video
plans show the caption quotes behind every video.

## Transcription and speech models

Lectures are transcribed on your PC with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). The setup picks
a model that fits your PC; change it in *Settings → Lectures*. The mic in the chat uses the same model.

| Model | Download | Best for |
|---|---|---|
| Fast & accurate (large-v3-turbo) | 1.6 GB | PCs with an NVIDIA graphics card, and every Mac with Apple silicon |
| Maximum accuracy (large-v3) | 3.1 GB | hard audio and long Turkish parts; the slowest |
| Medium | 1.5 GB | rarely the best pick: very slow without an NVIDIA card |
| Small | 0.5 GB | Windows and Linux PCs without an NVIDIA card |

With a recent NVIDIA card, an hour of lecture takes a few minutes. On the processor with the small model it takes
roughly 20 minutes to an hour. It runs in the background, so you can keep using your PC.

<details>
<summary><b>What your PC needs</b></summary>

|  | Minimum | Better |
|---|---|---|
| Windows | 10 (version 1809) or 11, 64-bit | 11 |
| Processor | x64 with AVX | 8 or more threads, with AVX2 |
| Memory | 4 GB | 8 GB or more |
| Free disk space | about 3 GB | about 10 GB with the offline AI model |
| Graphics card | not needed | NVIDIA with 4 GB or more |

The Microsoft Edge WebView2 Runtime is needed too. Windows 11 and up-to-date Windows 10 already have it, and the
installer checks. If your PC can't run IEUStudia, the setup says why and stops. Download sizes are shown before
anything starts.
</details>

## Settings

Settings has nine sections, one at a time: *General*, *Appearance*, *Lectures* (the speech model), *AI* (which AI and
how long it thinks), *Study*, *Reminders*, *Files and storage* (where transcripts go, what takes space), *Account* and
*About*. Rarer settings are under *Advanced* in most, such as how often IEUStudia checks for new things and *Look for
new versions by itself*.

## Questions and fixes

<details>
<summary><b>Is this allowed?</b></summary>

IEUStudia uses your own IEULearn account and only gets what you could already open in your browser. Recordings and
slides belong to your lecturers and the university, so keep what you download for your own studying and don't share
it. Follow your university's rules.
</details>

<details>
<summary><b>Does the free ChatGPT or Claude plan work? Do I need their apps?</b></summary>

You need the plan, not the app. For ChatGPT, maybe: OpenAI decides which plans apps may use. Plus and Pro can; Free
and Go come with smaller limits, if OpenAI allows them at all. The setup's test message shows whether yours works.
Claude needs Pro or Max (Claude Code isn't part of Claude's free plan). The offline model is free.
</details>

<details>
<summary><b>The browser or Windows says the file isn't safe</b></summary>

The installer isn't code-signed yet and few people have downloaded it, so Edge may say it "isn't commonly
downloaded": open the download list, click *⋯* next to the file, then *Keep*, *Show more* and *Keep anyway*. In
Chrome, click *Keep*. SmartScreen: *More info*, then *Run anyway*. Each release lists SHA-256 checksums if you want to
check the file. Updates from inside the app don't warn again.
</details>

<details>
<summary><b>Can I use it without installing?</b></summary>

Each release has a portable zip. It doesn't update itself. Windows blocks some files extracted from a downloaded zip;
IEUStudia unblocks its own files when it starts. If it says it can't, right-click the zip, choose *Properties*, tick
*Unblock* and extract it again.
</details>

<details>
<summary><b>Something stopped working after IEULearn changed</b></summary>

That can happen. Please [open an issue](https://github.com/mirzaisi/IEUStudia/issues) and say what you were doing.
Leave out your name, student number and course content, also in screenshots.
</details>

<details>
<summary><b>How do I uninstall it?</b></summary>

Use *Windows Settings → Apps*. The uninstaller asks whether to delete IEUStudia's data too. Your transcripts and
notes in Documents are never deleted.
</details>

## Privacy

- Your EkoID password is sent only to learn.ieu.edu.tr. On your PC it's stored encrypted with Windows DPAPI, so only
  your Windows account can read it (on a Mac, with a key in your Keychain; on Linux, in your desktop's keyring).
- There's no IEUStudia server and no account, and nothing follows you. An installed copy takes part in anonymous
  counts: how many copies are in use, which parts of the app get used and the kind of graphics, with no ID (see
  below). The numbers are public on the [usage page](https://github.com/mirzaisi/IEUStudia/blob/usage/USAGE.md).
- Course text goes to Anthropic or OpenAI only when you use an AI feature, under your own account. Files with grades,
  attendance or a class list are never picked for the AI on their own, and class lists stay out of export zips. The
  mic's sound is turned into text on your PC, in memory only, and never saved.
- App data (settings, the encrypted login, your library, models, logs) is in `%LOCALAPPDATA%\IEUStudia`.
  Transcripts, notes and downloaded files go to `Documents\IEUStudia`.

<details>
<summary><b>Every service it connects to, and the anonymous counts</b></summary>

- IEUStudia connects to IEULearn and Panopto (your courses and recordings), the public İEÜ syllabus pages, Hugging
  Face (the speech model and the offline AI model, once), PyPI (NVIDIA's GPU libraries, once, only with an NVIDIA
  card), YouTube (search, captions and channel pictures, and the sound of a video without usable captions, which is
  transcribed on your PC and then deleted; only for Videos, Quick videos and the channel lists in Settings), Anthropic
  or OpenAI (only when you use AI), and GitHub (see below). Setting up Claude downloads Claude Code from claude.ai;
  signing in with ChatGPT happens on auth.openai.com.
- An installed copy looks at IEUStudia's newest release on GitHub about once a day, so it can tell you about a new
  version (*Settings → About → Advanced*, *Look for new versions by itself*). An update is downloaded from GitHub and
  checked against the release's SHA-256 checksums before it runs.
- **The anonymous counts.** An installed copy downloads tiny files from the project's own
  [counts release](https://github.com/mirzaisi/IEUStudia/releases/tag/counts): `day.txt` at most once a day,
  `week.txt` once a week, `month.txt` once a month, `install.txt` once after its first setup (an update is not a
  new install), and its own version's `active.txt` once a day. Which parts you used in a week (a chat question, the
  mic, transcribing, making videos, a study guide, a cheatsheet, a review sheet, a quiz or flashcards, taking a quiz,
  studying flashcards, opening an exam's page or the Calendar, exporting) is kept on your PC as a short list of names,
  with no counts and no content. The next week it downloads one `f-<part>.txt` for each, then deletes the list.
  Once a month it downloads one `dev-<kind>.txt` for the kind of graphics: `dev-nvidia.txt` (an NVIDIA card that can
  transcribe, also when Settings has the processor do it), `dev-mac.txt` (a Mac), or, when only the processor can,
  `dev-cpu-nvidia.txt` (an NVIDIA card the speech model can't use), `dev-cpu-amd.txt`, `dev-cpu-intel.txt` or
  `dev-cpu-other.txt` (who made the graphics). Nothing more about the PC: no model, no memory size, no processor name.
  GitHub counts the downloads of each file, and those counters are all there is: a daily snapshot of them is the
  public [usage page](https://github.com/mirzaisi/IEUStudia/blob/usage/USAGE.md). Nothing about you or your courses
  is sent: no ID, no cookie, no login, no content, only IEUStudia's name and version. GitHub sees the IP address of
  any download, as it does for the update check and for any file on GitHub. A copy run from source or from the
  portable zip doesn't count. Turn it off in *Settings → About → Advanced* (*Count me in, anonymously*): then nothing
  is counted, `active.txt` included, and the list of parts is deleted.
- The ChatGPT sign-in is kept on your PC encrypted with DPAPI, like your EkoID password. It only allows requests on
  your plan, not access to your ChatGPT conversations.
- The services IEUStudia uses have their own privacy policies:
  [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement),
  [Hugging Face](https://huggingface.co/privacy), [PyPI](https://policies.python.org/pypi.org/Privacy-Notice/),
  [YouTube (Google)](https://policies.google.com/privacy), [OpenAI](https://openai.com/policies/privacy-policy/) and
  [Anthropic](https://www.anthropic.com/legal/privacy). IEULearn and Panopto are run for your university and fall
  under its rules.

</details>

## Run it from source (macOS and Linux)

There is no installer for Linux yet. On a Mac with Apple silicon the [Mac app](#on-a-mac) is easier; running from
source there is for working on IEUStudia itself. You need [uv](https://docs.astral.sh/uv/) (on a Mac:
`brew install uv`), then:

```bash
git clone https://github.com/mirzaisi/IEUStudia.git
cd IEUStudia
uv sync                        # on Linux with an NVIDIA card: uv sync --extra gpu (about 1.3 GB more)
uv run studia-gui              # the app; `uv run studia --help` lists the command-line version
```

To update: `git pull` and `uv sync`. The app's own updater only updates the Windows version and the Mac app. Mac and
Linux are looked after by the community: their tests run in CI but don't block a change. If something doesn't work,
please [open an issue](https://github.com/mirzaisi/IEUStudia/issues).

<details>
<summary><b>On a Mac</b></summary>

- Needs Apple silicon (M1 or later) and macOS 14 Sonoma or later, also for the Mac app: some libraries (onnxruntime)
  come built only for those, so `uv sync` doesn't install on an Intel Mac or an older macOS.
- The window is the Mac's own WebKit (pywebview's Cocoa backend).
- Your EkoID password is encrypted with a key kept in your login Keychain (as "IEUStudia" in Keychain Access).
- Transcribing runs on the Mac's graphics processor with Apple's MLX (`src/studia/engine/mlx_decoder.py`, with
  Whisper's network copied from [mlx-whisper](https://github.com/ml-explore/mlx-examples), MIT License, in
  `engine/mlx_model.py`) and mlx-community's weights; the processor still uses CTranslate2. See
  [On a Mac](#on-a-mac) for what happens when the graphics processor can't.
- Saving notes as PDF needs Chrome or Edge to be found; that comes in a later step.
- Background checks run without a menu bar icon, their notifications come from macOS, and *Start at login* isn't
  there yet.
- Claude gets a Claude Code profile of its own (`~/Library/Application Support/IEUStudia/tools/claude-config`), so
  your own Claude Code settings, CLAUDE.md and hooks never come along.
- The Codex CLI isn't installed for you: `npm install -g @openai/codex`.
- Data is in `~/Library/Application Support/IEUStudia`, transcripts and notes in `~/Documents/IEUStudia`.
</details>

<details>
<summary><b>On Linux</b></summary>

Tested on Ubuntu 26.04 with GNOME.

- Your EkoID password is encrypted with a key kept in your desktop's keyring (GNOME Keyring or KWallet). Without a
  keyring, IEUStudia doesn't store it and asks again.
- The window is Qt WebEngine (installed by `uv sync`).
- Background checks run without a tray icon; notifications come from your desktop, and *Start at login* adds an entry
  to `~/.config/autostart`.
- Claude gets a Claude Code profile of its own (`~/.local/share/IEUStudia/tools/claude-config`), so you sign in once
  in the setup and your own Claude Code settings, CLAUDE.md and hooks never come along.
- The Codex CLI isn't installed for you: `npm install -g @openai/codex`.
- Data is in `~/.local/share/IEUStudia`, transcripts and notes in `~/Documents/IEUStudia`.
</details>

## Building, tests and contributing

You need [uv](https://docs.astral.sh/uv/); building the installer needs Windows.

```powershell
uv sync --group dev            # a Python 3.12 environment in .venv
uv run studia --debug          # run the app with developer tools
uv run pytest -q               # run the tests
.\scripts\build_release.ps1    # the installer and the portable zip, in build\installer
```

<details>
<summary><b>More for developers</b></summary>

- The interface is plain HTML, CSS and JavaScript in `src/studia/web`. Open `index.html` in a browser to work on it
  with made-up data; `#dark`, `#signin` and `#setup` show other states.
- `STUDIA_HOME` set to a folder runs the app with separate data (the tests do this), `STUDIA_FAKE_ENGINE=1` replaces
  Whisper with a stub, and `STUDIA_UPDATE_FEED` points the update check at another release feed.
- `install.cmd` installs a development build for your Windows account.
- `scripts/readme_shots.py` makes this page's pictures from the made-up data:
  `uv run --no-project --with playwright --with pillow python scripts/readme_shots.py` (add `--gif` for the tour).
- Releases are built by GitHub Actions: pushing a version tag such as `v5.0.0` builds the installer and the zip and
  attaches them to a draft release, with `active.txt` for the count of copies in use. The same tag starts
  `.github/workflows/mac.yml` on GitHub's Mac machines, which builds the Mac app (`packaging/IEUStudia-mac.spec`),
  tests it and adds `IEUStudia-<version>-mac.dmg` and `IEUStudia-mac.dmg` to that draft. `python scripts/usage.py`
  prints each release's downloads. `.github/workflows/usage.yml` keeps the public usage page: every day it reads
  GitHub's counters and writes `USAGE.md` on the `usage` branch (`scripts/usage_snapshot.py`);
  `python scripts/usage.py --history` prints the same figures.

| Part | Files |
|---|---|
| IEULearn and Panopto | `ieulearn.py`, `panopto.py`, `coursesite.py`, `syllabus.py`, `sync.py` |
| Transcription | `engine/`, `jobs.py`, `quality.py`, `slides.py`, `dictate.py`, `outputs/` |
| Study features | `alerts.py`, `exams.py`, `examroom.py`, `catchup.py`, `plans.py`, `planpicks.py`, `videos.py`, `studypack.py`, `cheatsheet.py`, `quizzes.py`, `practice.py`, `cards.py`, `finals.py`, `made.py`, `digest.py`, `agenda.py`, `calendar_export.py` |
| AI | `ai.py`, `ai_setup.py`, `effort.py`, `local_llm.py`, `chat.py`, `chatauto.py`, `chatread.py`, `knowledge.py` |
| Desktop | `app.py`, `api.py`, `splash.py`, `agent.py`, `tray.py`, `hardware.py`, `components.py`, `osutil.py`, `report.py` |
| Interface | `web/` |

</details>

Issues and pull requests are welcome; [CONTRIBUTING.md](CONTRIBUTING.md) explains how to start. Never put real
student data, passwords or lecture content in issues, tests or screenshots. Report security problems privately, as
[SECURITY.md](SECURITY.md) describes.

## Disclaimer and license

IEUStudia is an independent project. It isn't affiliated with, endorsed by or supported by İzmir University of
Economics, IEULearn or Panopto; their names are only used to say what the app works with. It's provided as is,
without any warranty, and its authors aren't responsible for how it's used or for any data you lose. AI can make
mistakes, so check AI answers against your lectures and materials.

IEUStudia is released under the [MIT License](LICENSE).

<details>
<summary><b>The licenses of the parts it builds on</b></summary>

faster-whisper and the Whisper models (MIT), CTranslate2 (MIT), the Qwen3 models (Apache-2.0), pywebview
(BSD-3-Clause), PyAV (BSD-3-Clause), yt-dlp (Unlicense) and pypdfium2 (Apache-2.0 or BSD-3-Clause). NVIDIA's CUDA
libraries are downloaded from NVIDIA's own packages on PyPI and are covered by NVIDIA's license.

On a Mac: Apple's MLX (MIT), and Whisper's network copied from mlx-whisper (MIT, itself a port of OpenAI's Whisper,
MIT). Their notices are in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt), which both apps carry; the Mac app also
carries MLX's own package licence.

The Windows build also contains Python (PSF License); FFmpeg through PyAV, in a build that includes x264 and x265 and
is therefore under the GPL; CTranslate2's Intel oneMKL and OpenMP runtime and NVIDIA's cuDNN loader (their makers'
licenses); Microsoft's WebView2 files and the Visual C++ runtime (Microsoft's licenses); and PyInstaller's
bootloader (GPL-2.0 with an exception that allows bundling any program). The installer is made with Inno Setup.
Claude Code and the Codex CLI are installed from their official sources and come under Anthropic's and OpenAI's own
terms. IEUStudia isn't made or endorsed by Anthropic or OpenAI.

</details>
