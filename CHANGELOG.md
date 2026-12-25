# What's new in ART · Duet

Every change to this repository, newest first, in plain words. Each entry says what was added, what changed,
and which files hold the detail.

A new trainer version arrives as its own folder beside the earlier ones (`docs/ADDING-A-TRAINER-VERSION.md`),
so an older version keeps working as it did. Each one gets an entry here.

## December 25, 2026: Duet Trainer version 10

Version 10 is now the newest trainer. Version 9 stays beside it, unchanged, with its own page and its own
lessons. A version 10 lesson can start from a model that version 9 taught.

Added:

- **Short, then Long.** A lesson can teach every idea by name first, then ask for an explanation built on it.
  Both kinds are in the same exam, and the page reports both: how many it got by name and how many it explained.
- **The Answers switch works while a lesson runs.** A change takes effect at the next question, and every
  question keeps the kind it was asked in.
- **An old answer that moved comes back along its own way.** Every edit remembers what it moved and the weights
  from just before. The first try at bringing an answer back uses that path. A small adjustment that moves a
  few other answers is kept, and those come next.
- **Harder exams for long answers.** The exam writer gives a small everyday case and asks what it shows or why,
  without putting the idea's meaning in the question.
- **Its own tests.** 24 test files, `tests/test_duet10_*.py`, beside version 9's 22.
- **The 57 chapters**, in version 10's own folder.

Changed:

- The guides, the tools and the practice lesson that needs no keys now describe and run version 10.
- The front page gives the model's size more exactly: 873 million weights, 752 million of them in the language
  part, which is the part the trainer loads and edits.

Where to read: `art_server/duet_trainer_v10/README.md`, section 25 of `docs/PROCESS.md`, and `docs/METHOD.md`.

## December 25, 2026: the front page explains the project

- `README.md` now says what ART is, why it matters, what it has shown, how a lesson works step by step, and
  how it recreates the dream state, with a link to the paper and to the page where a lesson can be watched.
- The quick start has a `git clone` line.

## December 25, 2026: first release, with Duet Trainer version 9

A WEBB Enterprises offering to open source AI. December 25, 2026, Christmas Day.

The whole program in one place, under the Apache License 2.0:

- **The trainer (admin view).** Behind a sign-in. Pick a model and a chapter, start a lesson, follow every
  question and repair, download the taught model. Code in `art_server/duet_trainer_v9/`.
- **How version 9 teaches.** One question at a time. A miss is repaired when it is met, with the smallest edit
  that gives the right answer. The block to edit is chosen from a map of every block, never fixed in advance.
  When the first try can't fix a miss, the model is told the answer, and the way it then thinks is used as the
  right path for a second try. An old answer that moves gets its own small adjustment.
- **The public Watch it learn page (front end view).** No sign-in and no controls. Code in `art_server/watch/`.
- **57 ready chapters.** Small school-subject lessons with sealed exam questions, so a first lesson needs no
  writing.
- **The method and the process, written out.** `docs/METHOD.md` has the math. `docs/PROCESS.md` has the order
  of a lesson.
- **Setup and hosting guides.** `docs/DEPLOY.md`, `docs/MODEL.md`, `docs/HELPERS-AND-KEYS.md`,
  `docs/TWO-VIEWS.md`, `docs/WHATS-INSIDE.md`, with a `Dockerfile` and `render.yaml` for a container host.
- **A practice lesson that needs no keys.** `docs/TRY-IT-WITHOUT-KEYS.md` and the tools in `tools/`. A stand-in
  plays the helpers, so the whole path can be tried before any key is saved.
- **Tests** for the trainer and the watch page, and `CONTRIBUTING.md` on how to propose a change.

Not in the release: a model (`docs/MODEL.md` says where to download Qwen/Qwen3.5-0.8B), any key, and any
lesson record. `docs/WHATS-INSIDE.md` lists what was left out and how the package was checked.

## Also available as one zip

The package as it stood at the version 10 entry can be downloaded as one zip, with its checksum, at
https://thecrow.ai/art/duet/
