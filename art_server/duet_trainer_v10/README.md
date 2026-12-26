# Duet Trainer v10
The page at `/duet-trainer-v10/`. It teaches a model on The Crow with Duet's ART skill, using the site's own models, training data, saved agents and queue. One folder, its own code.

Version 9 stays as it was, at `/duet-trainer-v9/`, with its own lessons. A lesson here can start from a model it taught. Version 11 is the newest, at `/duet-trainer-v11/`.

What is new in version 10:

- **Short, then Long.** A lesson can go from short answers to long ones. It learns every idea by name first and then asks for an explanation built on it, with both kinds in the same exam (`kinds.py`).
- **The Answers switch works while a lesson runs.** It takes effect at the next question, and every question keeps the kind it was asked in.
- **An old answer that moved comes back along its own way.** Every edit remembers what it moved and the weights from just before, and the first try at bringing an answer back uses that path. A small adjustment that moves a few others is kept, and those come next (`adjust`, `pull_back`, `moved_by` in method.py; `Chapter.mend` in chapter.py).
- **Harder exams for long answers.** The exam writer gives a small everyday case and asks what it shows or why, without naming the idea's meaning.

Added to version 10 since it was first published:

- **A finish mark.** Under Admin: what an exam must reach for a lesson to finish (100, 95, 90, 85 or 80%). An exam at 90% still passes; with a higher mark the lesson keeps fixing what was missed and sits new exams until one reaches it or the rounds are used up.
- **The finished file is checked alone.** The model file that will be downloaded is opened by itself, asked every protected answer once more, and its weights are compared with what the lesson saved (`filecheck.py`).
- **Answer paths are kept.** The path of every answer word at every fix goes into the run's own folder, as a record of how each answer was reached (`path_store.py`).
- **Long exam questions are tried with the facts first.** Before a long question is sealed, the untaught model answers it with the idea's facts in front of it; one it can't answer that way asks for too much and is not used (`fair.py: try_open`).
- **A miss read beside other questions is asked once more alone** before it counts.
- **A lesson saves and pauses before the machine runs out of memory** (`cpu.py`).
- **Two options, both off:** little stories before an idea's first question (`stories.py`), and a targeted check of old answers after an edit (`recheck.py`).

From version 9: when the first try at a repair can't fix a missed question, the model is told the answer, and the way it then thinks is used as the right path for a second try, before other blocks are searched (`Tiny.told_path` in method.py).

| File | What |
|---|---|
| forks.py | The two tabs, ART Trainer and Tideline: name, blocks, starting settings. Tideline is a fork still being tested; it needs a private file that is not part of this release, so its tab stays off |
| kinds.py | Short and long answers in one lesson: the two halves of an idea, the kind each question keeps, and the switch during a lesson |
| board.py | What the page shows live: each question, the reply, the first wrong word, fixed or saved, old answers held |
| method.py | The maths: block trial, one edit at a size that works, then cut down and refitted while it still holds, live nudge, quick check between tries and the full check before anything is kept |
| one.py | One question at a time: ask, grade, repair a miss at once, adjust any old answer that moved, save, next. After two tries at a question that didn't hold: a shorter question, repaired and proved on a short wording it hasn't seen, then back to the full one with the smallest edit. What is still wrong is named on a review list |
| chapter.py | One chapter: questions, group lesson, bringing back old answers, save, reload, sealed exam and what must be right before the next one |
| reasoning.json | Eight small everyday puzzles, never taught, asked before and after |
| agents.py | Teacher, examiner, grader and reviewer on the site's saved agents. A call limit for the whole run, a time limit per call; an agent that doesn't answer twice in a row is named and left out |
| cold.py | The reload check in a clean process, with no help |
| worker.py | One run in one process, started by the shared queue |
| routes.py, ui/ | The API and the page |

**Never over the original.** A run works on a copy in memory and saves to its own folder; the finished model is a new version there.
**Can't hang quietly.** Every step shows its clock and has a limit. An edit that runs over is undone and the lesson goes on. If nothing moves at all, the run ends itself and says so. Resume starts from the last save.
**What the page lets you choose.** Repairs: *Strategic* (the default) fixes one question at a time and never teaches a group; *Grouped* may fix several wordings of an idea in one edit. Old answers held: questions asked in a lesson, an exam or a repair plus three fixed ones ("What is rain?", "What are the days of the week?", "What are the first five numbers when you count?"), or everyday questions too. *Deep training* (off) goes back over the whole lesson after a missed exam; without it only the missed questions join the end of the list, and a new exam follows.
**An old answer that moves is adjusted, not a reason for a bigger edit.** The smallest edit that gives the right answer stays, the moved answer gets its own tweak from 8 weights up, and the first answer is checked again.
**Tests:** every `tests/test_duet10_*.py`, each run on its own with `python` (some need a model).

The math and the order of a lesson are written out in `docs/METHOD.md` and `docs/PROCESS.md`; what version 10 adds is in section 25 of `docs/PROCESS.md`.
