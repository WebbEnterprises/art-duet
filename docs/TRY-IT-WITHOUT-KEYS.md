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

It teaches two ideas of the Water chapter and then sits a sealed exam of new questions. A missed exam question
is repaired and a new exam follows, so a lesson can sit several exams before it ends. On 4 CPU cores the whole
lesson took about 9 minutes. The summary's line that starts "passed:" is the result. A note beside it that a
later exam had too few questions only means the stand-in ran out of ways to word new ones; a real helper
doesn't. While it runs, open
http://127.0.0.1:8000/watch/ to see the same lesson on the public page, and
http://127.0.0.1:8000/duet-trainer-v10/ (after signing in) to see it in the trainer.

Options of the driver: `--site`, `--password` (or `ART_PASSWORD`), `--trainer duet-trainer-v10`, `--model NAME`,
`--chapter 03-water-full-quinn.json`, `--ideas 2`, `--minutes 90`, `--poll 5`, `--must-pass`.

Exit codes: 0 the lesson ended normally, 1 it could not start, 2 it failed, 3 it was paused or stopped,
4 time ran out, 5 it ended without a pass (only with `--must-pass`).

## The self-tests

```bash
python tools/selftest_standin.py          # the stand-in's answers against the trainer's own filters, for all 57 chapters
python tools/selftest_quick_lesson.py     # the driver against a pretend site
```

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
