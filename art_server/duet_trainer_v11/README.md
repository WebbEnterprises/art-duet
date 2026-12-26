# Duet Trainer v11
The page at `/duet-trainer-v11/`. It teaches a model on The Crow with Duet's ART skill, using the site's own models, training data, saved agents and queue. One folder, its own code.

Versions 10 and 9 stay as they were, at `/duet-trainer-v10/` and `/duet-trainer-v9/`, with their own lessons. A lesson here can start from a model either of them taught.

What is new in version 11:

- **One shot for an old answer that moved.** The edit that moved it is known, so the way back is too: one small push goes into the block of that edit, a quick cut brings it down to the fewest weights that still hold, it is saved, and the lesson goes on. One check covers all of them together. An answer with no edit on record is pushed where its saved path turned. What one shot does not bring back is done the longer way, as in version 10 (`one_shot.py`).
- **Little stories first, on by default.** Before its first question, each idea is learned from about 16 little stories and 16 plain lesson questions in one edit, so that it knows the idea in a scene it was never taught. The stories are never asked in an exam (`stories.py`).
- **A missed exam question is not done when it is fixed.** It must then get a new wording with the same answer right by itself (one to three, `echo_words`), and is asked the same answer once more at the end of a little story, before the next exam (`echo.py`).
- **A fuller right answer passes.** An answer that says more than was asked, and is right, is never repaired for its length. A repair keeps the learner's own sentence and changes only the wrong words (`agents.py`, `reading.py`).
- **New words are read before they count as wrong.** When an old answer comes back in other words, a reviewer reads it for its meaning first. The page lists these under "Right in new words", with what it said before and now (`chapter.py`, `filecheck.py`).
- **The reviewer says what is wrong and why, at a small model's standard.** The grader judges as a kind teacher of a second or third grader would. For every reply it does not call right it writes the kindest fair way to take it (`kindest`) and one plain sentence that says what is wrong (`why`). A reply whose kindest reading answers the question and is true is right, and so is one it can give no reason against. The reason is kept in the record and shown beside the repair on the page (`agents.py`, `reading.py`, `board.py`).
- **Ideas that are easily mixed up learn their stories in the same edit**, up to three, so that neither covers the other. What the lesson's other ideas already get right is held while they learn (`stories.py: kin`, `lesson_right`, `own_words`).
- **An old answer that stays out goes to shorter questions of its idea**, like a missed question, and then back up to itself (`one.py: step_down`).
- **One Answers switch with two choices, Short and Long**, in the box that starts a lesson. It also works while a lesson runs, either way: the question in progress finishes first, and every question keeps the kind it was asked in (`kinds.py`).
- **A request one helper declines goes to another helper** (`fair.py: ask_any`).
- **Two options that are off by default:** sit each exam in memory first, with the saved file sitting it again before it counts (`exam_in_ram`), and prove each idea on two or three unseen wordings in a row (`prove`).

From version 10: every edit remembers what it moved, the finished model file is opened alone and asked every protected answer again (`filecheck.py`), the path of every answer word is kept at every fix (`path_store.py`), and a lesson saves and pauses before the machine runs out of memory (`cpu.py`).

**The finish mark, also from version 10, is 100% unless you choose otherwise.** An exam at 90% still passes, and the lesson then keeps fixing what was missed and sitting new exams until one reaches the finish mark (100, 95, 90, 85 or 80%, under Admin on the page) or its rounds are used up.

From version 9: when the first try at a repair can't fix a missed question, the model is told the answer, and the way it then thinks is used as the right path for a second try, before other blocks are searched (`Tiny.told_path` in method.py).

| File | What |
|---|---|
| forks.py | The two tabs, ART Trainer and Tideline: name, blocks, starting settings. Tideline is a fork still being tested; it needs a private file that is not part of this release, so its tab stays off |
| one_shot.py | One push and a quick cut for each old answer that moved, then one check for all of them |
| nudge.py | A small push at the one word where a moved answer leaves its own right path, 8 weights first. In the folder and off: no lesson uses it yet, and the page has no switch for it |
| stories.py | Little stories first: the neurons that fire for an idea's stories are found, and one edit teaches the idea from all of them |
| echo.py | After an exam: a new wording and a little story for every missed question that was fixed |
| kinds.py | Short and long answers in one lesson: the kind each question keeps, and the switch during a lesson |
| board.py | What the page shows live: each question, the reply, the first wrong word, fixed or saved, old answers held |
| method.py | The maths: block trial, one edit at a size that works, then cut down and refitted while it still holds, live nudge, quick check between tries and the full check before anything is kept |
| one.py | One question at a time: ask, grade, repair a miss at once, adjust any old answer that moved, save, next. After two tries at a question that didn't hold: a shorter question, repaired and proved on a short wording it hasn't seen, then back to the full one with the smallest edit. What is still wrong is named on a review list |
| chapter.py | One chapter: stories, questions, bringing back old answers, save, reload, sealed exam and what must be right before the next one |
| fair.py | Is a question fit for the model being taught? Read by rule and by a helper who sees only the question |
| reasoning.json | Eight small everyday puzzles, never taught, asked before and after |
| spread.json | Plain questions about other things, held while the little stories are learned |
| agents.py | Teacher, examiner, grader and reviewer on the site's saved agents. A call limit for the whole run, a time limit per call; an agent that doesn't answer twice in a row is named and left out |
| cold.py | The reload check in a clean process, with no help |
| filecheck.py | The finished file, opened alone: every protected answer asked again and the weights compared with what was saved |
| path_store.py | Keeps the path of every answer word at every fix, in the run's own folder |
| worker.py | One run in one process, started by the shared queue |
| routes.py, ui/ | The API and the page |

**Never over the original.** A run works on a copy in memory and saves to its own folder; the finished model is a new version there.
**Can't hang quietly.** Every step shows its clock and has a limit. An edit that runs over is undone and the lesson goes on. If nothing moves at all, the run ends itself and says so. Resume starts from the last save.
**What the page lets you choose.** Repairs: *Strategic* (the default) fixes one question at a time and never teaches a group; *Grouped* may fix several wordings of an idea in one edit. Old answers held: questions asked in a lesson, an exam or a repair plus three fixed ones ("What is rain?", "What are the days of the week?", "What are the first five numbers when you count?"), or everyday questions too. *Deep training* (off) goes back over the whole lesson after a missed exam; without it only the missed questions join the end of the list, and a new exam follows.
**An old answer that moves is adjusted, not a reason for a bigger edit.** The smallest edit that gives the right answer stays, the moved answer gets its own small push, and the first answer is checked again.
**Tests:** every `tests/test_duet11_*.py`, each run on its own with `python` (eight of them need a model).

The math and the order of a lesson are written out in `docs/METHOD.md` and `docs/PROCESS.md`; what version 11 adds is in section 26 of `docs/PROCESS.md`.
