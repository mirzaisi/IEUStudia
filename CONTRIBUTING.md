# Contributing to IEUStudia

Thanks for wanting to help. A few things keep the project healthy.

## Before you start

- For anything bigger than a small fix, open an issue first so we can agree on the approach before you spend time
  on it.
- Never include real personal data in code, tests, issues or screenshots: no names, student numbers, passwords,
  cookies, lecture recordings or transcripts. The tests and the browser preview use made-up data.

## Setting up

You need [uv](https://docs.astral.sh/uv/). Windows is the main platform; macOS and Linux run from source too.

```powershell
uv sync --group dev        # Python 3.12 environment in .venv
uv run studia --debug      # the app, with developer tools
uv run pytest -q           # all tests must pass
```

- Put tests in `tests/`. Its `conftest.py` points `STUDIA_HOME` at a temporary folder, so tests never touch your real
  data, IEULearn or the internet. A test file outside `tests/` would use your real data.
- The interface is plain HTML, CSS and JavaScript in `src/studia/web`. Open `index.html` in a browser to work on it
  with made-up data (`#dark`, `#signin`, `#setup`).
- Each screen has a word target (`scripts/wordcount.py`, checked by the tests). A change that adds words to a screen
  takes as many away somewhere on it.
- If your change alters a screen shown in the README, run `scripts/readme_shots.py` (see its first lines) and look at
  the new pictures.
- Files use LF line endings (`.gitattributes` takes care of it). Match the style around your change: type hints in
  Python, small functions, comments only where they help.
- AI features must stay optional, run only when the user asks, and show what they will cost before they run.
- `.github/workflows/usage.yml` runs every day and writes only the `counts` release and the `usage` branch (the
  public usage page; never give the two the same name). It reads which files to count from `src/studia/usage.py` on
  `main`, so a new counted part needs no change there, and it adds a new file at its next run. Before the release that
  counts a new file is published: merge the change into `main`, run the workflow by hand (*Actions → Usage → Run
  workflow*) and check that the file is in the `counts` release. Otherwise the copies that ask for it first get
  nothing and wait a whole period. Don't upload the files yourself with `--clobber`: a file uploaded again starts its
  download count from 0.

## Pull requests

- One topic per pull request, with a short description of what changes for the user.
- Add or update tests for behaviour you change.
- Make sure `uv run pytest -q` passes. CI runs the tests on Windows, macOS and Linux; only a failure on
  Windows fails the run.

## Security

Please report security problems privately (see [SECURITY.md](SECURITY.md)), not in public issues.
