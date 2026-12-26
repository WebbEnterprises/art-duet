# What's inside, and what was left out

## Folders

```
art-duet/
  README.md, LICENSE, NOTICE, VERSION, SHA256SUMS
  CONTRIBUTING.md, .gitignore how to propose a change; the files a git copy should never hold
  requirements.txt            the Python packages (PyTorch's CPU build is installed first, see README)
  start.sh, env.example       start the site; the settings with placeholders
  Dockerfile, render.yaml     for a container host
  crow.py                     command line for the original loop
  art_server/
    web.py                    the site: sign-in, pages, models, keys, agents, training data, runs
    jobs.py, queue_guard.py   the one queue that starts each lesson as its own process
    runs.py, data.py, settings.py, roles.py, vault.py, keys.py, sources.py, prep.py, export.py, worker.py
    engine/                   loading a model on CPU, asking it, reading its blocks
    duet_trainer_v11/         the trainer: the math (method.py, allblocks.py, one_shot.py; nudge.py is off), a lesson (one.py,
                              chapter.py), little stories (stories.py, echo.py), short and long answers
                              (kinds.py), the helpers (agents.py, reading.py, fair.py), the check of the
                              finished file (filecheck.py), its page (ui/) and 57 chapters
    duet_trainer_v10/         the version before it, with its own page and lessons
    duet_trainer_v9/          the version before that, with its own page and lessons
    watch/                    the public Watch it learn page and its read-only feed
    assets/                   home page, sign-in page, app page, icons
  prompts/                    what each helper is told
  docs/                       the guides and the method
  tools/                      model download, the stand-in helper, the one-command short lesson
  tests/                      the trainer's and the watch page's tests
```

## How this copy differs from the site it came from

The trainer, the watch page and the engine are the same code that runs on thecrow.ai. The site core was
trimmed so the package stands alone:

- `web.py`: only the routes this package needs. Trainers are found by folder name instead of being listed.
- `jobs.py`: the same queue, for the trainers in this package.
- `runs.py`: accepts any `duet_trainer_v<number>` engine.
- The home page is new: two doors, the watch page and the trainer.
- The app page's menu links to the trainers in this copy.

## What was left out, on purpose

- **Any model or taught weights.** You download the base model from Hugging Face.
- **Passwords, keys, tokens and sign-in data.** None were in the code; the settings file has placeholders.
- **Lesson records from the original site**, apart from the one sample replay the watch page ships with.
- **Tideline's private changes.** The trainer page has a second tab, Tideline, for a fork that is still being
  tested. It needs a private file that is not part of this release, so the tab says so and stays off.
- **Other trainers and pages of the original site**: earlier trainer versions, other agents' trainers, the
  desktop app, backups, and site pages that are not part of the program.

## How the package was checked

- Every file was searched for API keys, private keys, tokens, email addresses, set passwords and private names.
- Every Python file compiles, and the self-tests in `tools/` pass from the unpacked zip.
- `SHA256SUMS` lists the SHA-256 of every file, so a copy can be checked: `sha256sum -c SHA256SUMS`.
