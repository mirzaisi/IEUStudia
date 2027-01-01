# IEUStudia usage

Updated 2027-01-01, from GitHub's download counters (kept every day since 2026-12-15). How the counting works, and what it misses: [below](#how-to-read-this).

| Active copies | |
|---|---:|
| on 2027-01-01 | 7 |
| on 2027-01-01, every version (`active.txt`) | 9 |
| this week so far (2026-W53) | 11 |
| last week (2026-W52) | 11 |
| this month so far (2027-01) | 8 |
| last month (2026-12) | - |

![Active copies a day and a week](usage.svg)

## Week by week

| Week | Active copies | New installs | Installer downloads |
|---|---:|---:|---:|
| 2026-W53 (so far) | 11 | 1 | 3 |
| 2026-W52 | 11 | 1 | 23 |

## Parts used, week by week

How many copies used each part at least once that week.

| Part | 2026-W52 (so far) | 2026-W51 | 2026-W50 | 2026-W49 | 2026-W48 | 2026-W47 |
|---|---:|---:|---:|---:|---:|---:|
| Asked a question in a chat | 2 | 3 | - | - | - | - |
| Used the mic | 0 | 0 | - | - | - | - |
| Transcribed a lecture | 5 | 3 | - | - | - | - |
| Made a video plan | 0 | 2 | - | - | - | - |
| Made a study guide | 0 | 0 | - | - | - | - |
| Made a cheatsheet | 1 | 1 | - | - | - | - |
| Made a review sheet | 1 | 1 | - | - | - | - |
| Made a quiz | 0 | 1 | - | - | - | - |
| Made flashcards | 0 | 1 | - | - | - | - |
| Took a quiz | 0 | 0 | - | - | - | - |
| Studied flashcards | 0 | 1 | - | - | - | - |
| Opened an exam's page | 3 | 2 | - | - | - | - |
| Opened the Calendar | 1 | 1 | - | - | - | - |
| Exported something | 3 | 1 | - | - | - | - |

## Kind of graphics, month by month

Its maker, and whether it can transcribe the lectures: each copy says it once a month (from 5.3).

| Kind of graphics | 2026-12 | 2027-01 (so far) |
|---|---:|---:|
| An NVIDIA card that can transcribe | - | 4 (80%) |
| Processor: an NVIDIA card it can't use | - | 0 (0%) |
| Processor: AMD graphics | - | 0 (0%) |
| Processor: Intel graphics | - | 1 (20%) |
| Processor: other or unknown graphics | - | 0 (0%) |
| A Mac (Apple's graphics) | - | 0 (0%) |

## Copies per version on 2027-01-01

| Version | Copies |
|---|---:|
| v5.3.1 | 4 |
| v5.1.0 | 1 |
| v5.0.2 | 1 |
| v5.0.0 | 1 |
| v4.0.1 | 1 |
| v4.0.0 | 1 |

## How to read this

- **Copies, not people.** Each number counts copies of IEUStudia, not students: one student with IEUStudia on two
  PCs is 2.
- **Only copies that count in.** A copy run from source, the portable zip, a copy with *Count me in, anonymously*
  turned off, and a PC that was offline that day are not here, so the real use is higher.
- **How a copy is counted.** An installed copy downloads a tiny file from the
  [counts release](https://github.com/mirzaisi/IEUStudia/releases/tag/counts): `day.txt` at most once a calendar day,
  `week.txt` once a week, `month.txt` once a month, `install.txt` once after its setup (an update is not an install),
  once a week one `f-<part>.txt` for each part used the week before, and once a month one `dev-<kind>.txt` for its
  kind of graphics (5.3 and later). GitHub counts the downloads of each file;
  this page is the difference between two days' totals. No ID and nothing about the student is sent; GitHub sees the
  address of any download, as with any file on GitHub. Details: the README's
  [Privacy](https://github.com/mirzaisi/IEUStudia#privacy) section, the code: `src/studia/usage.py`.
- **A few downloads can be bots** or someone opening a file's link by hand. The maker's own copy counts too.
- **Parts used** are counted in the week after their use (that is when a copy sends them), so the latest week fills
  in over the following week. "Copies" there means copies that used that part at least once that week.
- **Kind of graphics** is its maker (NVIDIA, AMD, Intel, Apple, or other; graphics built into the processor count
  too) and whether it can transcribe the lectures (an NVIDIA card, a Mac's own graphics, or only the processor),
  nothing more: no model, no memory size, no processor name. "An NVIDIA card that can transcribe" counts a card the
  speech model can run on, also when Settings has the processor transcribe or the NVIDIA libraries aren't downloaded
  yet. "An NVIDIA card it can't use" is one too old, with too little memory or too old a driver, or one that failed
  to run the speech model (no NVIDIA driver at all counts here too). A copy says it once a calendar month, so a
  month's column is its copies (only those on 5.3 or later); the share is of that column.
- **Installer downloads** include updates the app downloads itself, so they are more than new installs.
- **Copies per version** come from each version's own `active.txt` (once a day): what the copies that counted in
  ran that day.
- **Copies older than 5.0** download only `active.txt`, so they are only in the "every version" row and the
  version table. Until most copies run 5.0, that row is the better daily number.
- The snapshot is taken every day at 00:17 in Türkiye; GitHub sometimes runs it late, which moves a few counts into
  the next day. A day without a snapshot shows "-" in every figure that needs it. The raw numbers are in
  [data/usage.csv](data/usage.csv).
