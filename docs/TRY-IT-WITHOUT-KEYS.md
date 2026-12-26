# Try the whole path with no key

Two small tools prove that an install works from sign-in to a taught model, without an API key:

| File | What it is |
|---|---|
| `tools/standin_helper.py` | A stand-in for the five helpers. A small service on 127.0.0.1 that answers every helper job by fixed rules. |
| `tools/quick_lesson.py` | Signs in to a running site, starts one short lesson the way the trainer's page does, follows it and prints a summary. |
| `tools/selftest_standin.py`, `tools/selftest_quick_lesson.py` | Checks of the two tools themselves. They need no server and no model. |

The stand-in matches words; it does not understand answers. It is for trying the program out and for tests.
A lesson that should really teach something needs real helpers (`docs/HELPERS-AND-KEYS.md`).

## Steps

Three terminals, all in the package's top folder, with the packages installed and the virtual environment on.
The install is the only part of the README's quick start you need first.
Use a new, empty data folder: a saved key or a saved Agents page would take the helper jobs away from the
stand-in. The settings below stand in place of your `.env`, so don't load that file here. If you already
downloaded the model into another data folder, copy its folder into `art-data-tryout/models/` and skip the
download.

**Terminal 1: the stand-in**

```bash
python tools/standin_helper.py 8499
```

**Terminal 2: the site**

```bash
unset ANTHROPIC_API_KEY OPENAI_API_KEY XAI_API_KEY
export ART_PASSWORD=choose-one
export ART_SECRET=$(python3 -c "import secrets;print(secrets.token_hex(32))")
export ART_DATA_DIR=./art-data-tryout
export ART_INSECURE_COOKIE=1
export ART_RESIDENT_ORIGIN=http://127.0.0.1:8000
for R in LESSON SEALED GRADER OVERSEER BUILDER; do
  export ART_ROLE_${R}_PROVIDER=openai
  export ART_ROLE_${R}_BASE_URL=http://127.0.0.1:8499/v1
  export ART_ROLE_${R}_MODEL=standin
done
python tools/fetch_model.py          # once; about 2 GB
HOST=127.0.0.1 bash start.sh     # HOST keeps it to this computer; without it start.sh listens on every address
```

**Terminal 3: one short lesson**

```bash
ART_PASSWORD=choose-one python tools/quick_lesson.py --site http://127.0.0.1:8000
```

It teaches two ideas of the Water chapter on version 11 and then sits a sealed exam of new questions. First
come the little stories, which take most of the lesson: six to nine minutes in which the two ideas are learned in
one edit, each from up to 16 stories (the teacher is asked for 20). Then every question is asked, then the exam.
On 4 CPU cores the whole lesson took 8 to 11 minutes and got 10 of 10 on its exam. The summary's line that starts
"passed:" is the result. Its line "first questions, again" gives two counts from the lesson's record: how many of
the questions asked before any teaching the untouched model got right, and how many it got right when the
lesson's questions were asked again at the end. The two can be out of different totals.

If this machine reaches the internet through a proxy, set `NO_PROXY=127.0.0.1` in each terminal first, so that
the requests to the site and the stand-in on this machine don't go through it.

Version 11 works toward its finish mark, which starts at 100%: a missed exam question is repaired, asked again
in a new wording and at the end of a little story, and a new exam follows. So a lesson that misses a question
sits more than one exam. `--finish 90` ends it at the first exam that passes. A note that a later exam had too
few questions only means the stand-in ran out of ways to word new ones; a real helper doesn't.

The stand-in's little stories are the chapter's own statements told about a named person. They show that the
step runs from end to end. They say nothing about how well a real teacher's stories carry over.

While it runs, open http://127.0.0.1:8000/watch/ to see the same lesson on the public page, and
http://127.0.0.1:8000/duet-trainer-v11/ (after signing in) to see it in the trainer.

Options of the driver: `--site`, `--password` (or `ART_PASSWORD`), `--trainer duet-trainer-v11` (`duet-trainer-v10`
and `duet-trainer-v9` run the versions before it), `--model NAME`, `--chapter 03-water-full-quinn.json`, `--ideas 2`,
`--finish` (100, 95, 90, 85 or 80; left out, the site's own setting; versions 10 and 11), `--set name=value` (any other setting of the trainer, as in `--set prove=2`; may be given more than once),
`--minutes 90`, `--poll 5`, `--must-pass`.

Exit codes: 0 the lesson ended normally, 1 it could not start, 2 it failed, 3 it was paused or stopped,
4 time ran out, 5 it ended without a pass (only with `--must-pass`).

## The self-tests

```bash
python tools/selftest_standin.py          # the stand-in's answers against the trainer's own filters, for all 57 chapters
python tools/selftest_quick_lesson.py     # the driver against a pretend site
```

Each prints "all passed" when it is. The second prints that in its first two lines and then a sample summary of a
pretend lesson, so its last lines are not a real lesson's result.

## How the stand-in decides

- **Teacher.** Turns each statement into a plain question for the name and puts it into different sentence
  frames. Every question is checked with the trainer's own filters before it is sent.
- **Exam writer.** The same, from the idea's meaning line, with frames that share no words with the teacher's.
- **Grader, short answers.** Right when an accepted name stands in the reply as whole words and no look-alike
  and no "not" does; part when the reply begins with the name and then goes wrong; otherwise wrong.
- **Grader, long answers.** Sentence by sentence: a sentence passes when at least 60% of its content words
  stand in the true sentences.
- **Reviewer.** Drops only a question that holds its own answer.
- **Question checker.** Calls every question clear and fair. It can't know better.

## What can make a stand-in lesson stall

- A saved key, an AI key in the environment or a saved Agents page: the jobs then don't go to the stand-in.
- `ART_RESIDENT_ORIGIN` not equal to the site's address: starting a lesson answers 403, and the driver prints
  the line to set.
- Another lesson already running: the new one waits in line.
- The stand-in not running when the lesson starts: a helper that fails twice in a row is left out for the rest
  of that lesson.
- A reply that is right in other words is marked wrong by word matching, and the repair then teaches the plain
  name. That costs time, not correctness.
