# PROCESS: how a lesson runs

This file describes every process of the trainer in the order it happens. The trainer is the module `art_server/duet_trainer_v11/` (page title "Duet Trainer v11"). Versions 10 and 9 are beside it in `art_server/duet_trainer_v10/` and `art_server/duet_trainer_v9/`; what version 10 added is in section 25, and what version 11 adds is in section 26. The math of each edit is in `METHOD.md`. Names such as `chapter.py: Chapter.run_all` point to a file in that module and a function in it.

The newest trainer folder is `art_server/duet_trainer_v11/`. Versions 10 and 9 stay beside it, each with its own page and its own lessons. A later version is added as its own folder the same way (`ADDING-A-TRAINER-VERSION.md`).

Words used here: a **lesson** (in code a "run") is one start of the trainer on one model with one or more chapter files. An **idea** (in code a "concept") is one thing to learn. A **wording** is one question about an idea. The **helper agents** are the outside models that write and grade.

Contents

1. What a lesson needs
2. Starting a lesson, the queue and the worker
3. What the worker does before the first question
4. Protected answers
5. A chapter, stage by stage
6. Writing the wordings
7. The lesson loop, one question at a time
8. Repairs
9. Shorter questions
10. Grading by meaning
11. The fair-question check
12. Teaching together and Grouped fixing
13. Before an exam
14. Exams and the pass rule
15. Rounds and Resume
16. Deep training
17. Saving and resume
18. The clean reload check
19. Export of the taught model
20. Settings
21. Files in a run folder
22. Timeouts
23. The public watch page
24. Where to look in the code
25. Version 10: short first, then long, and the Answers switch
26. Version 11: one shot, little stories, and what follows a missed exam question

---

## 1. What a lesson needs

### 1.1 A model folder

A Hugging Face folder with full-precision weights (`art_server/engine/learner.py: check_model_folder`):

- `config.json`
- tokenizer files
- one or more `.safetensors` weight files

A GGUF file alone is refused. The model must be a causal language model whose MLP output matrix in each block is a plain linear layer with one of the names in `learner.py: DOWN_NAMES`. Mixture-of-experts and Conv1D models are refused (`Learner._find_down`).

Models are kept under `<data>/models/<name>/`, where `<data>` is the environment variable `ART_DATA_DIR` (default `./art-data`, `art_server/runs.py: DATA`). A model taught by an earlier lesson can be chosen too: its folder is `<data>/runs/<id>/export/taught-model/`.

The model folder is only read. Every change is saved in the lesson's own run folder.

The example model in the public notes is Qwen3.5-0.8B, nicknamed "Little Quinn". The code is not tied to it.

### 1.2 Chapter files

One file per chapter, JSON or a Markdown shorthand, under `<data>/training-data/` (`art_server/data.py`). The 57 chapter files that ship in `art_server/duet_trainer_v11/chapters/` are copied there once at start (`library.py: put_in`).

JSON format:

```json
{
  "title": "Food chains",
  "level": "second grade",
  "concepts": [
    {
      "id": "producer",
      "term": "producer",
      "forms": ["producer", "autotroph"],
      "rivals": ["consumer", "decomposer"],
      "meaning": "a living thing that makes its own food",
      "statements": [
        "A producer makes its own food from sunlight.",
        "Plants and algae are producers."
      ],
      "teach": [["What do we call a living thing that makes its own food?",
                 "A plant makes its own food from sunlight. What is it called?"]],
      "lessons": [],
      "practice": ["Grass makes food from sunlight. What kind of living thing is it?"],
      "sealed": [["What is the name for a living thing that makes food from light?"]]
    }
  ]
}
```

| Field | Needed | Meaning |
|---|---|---|
| `title` | no | Shown on the page. Default: the file name. |
| `level` | no | Reading level for new questions. Default "second grade". |
| `id` | no | Short unique id. Default: made from the term. |
| `term` | yes | The answer the model should give. |
| `forms` | no | Other accepted answers. The term is always accepted. |
| `rivals` | no | Look-alike answers that make a reply wrong. Default: the other terms of the chapter. |
| `meaning` | no | One line. It is all the exam writer sees of the idea. Default: the first statement. |
| `statements` | yes | True sentences about the idea. |
| `teach`, `lessons` | no | Lists of question wordings (one list per statement or scene). |
| `practice` | no | More question wordings. |
| `sealed` | no | Exam sets: one list of questions per exam. |

The same in Markdown shorthand (`data.py: parse_markdown`):

```
# Food chains
level: second grade
## producer
forms: producer, autotroph
rivals: consumer, decomposer
meaning: a living thing that makes its own food
- A producer makes its own food from sunlight.
- Plants and algae are producers.
```

`data.py: check` refuses a chapter when two ideas share an id, an idea lacks a term or statements, an answer stands inside its own question, a question is repeated, or ideas have different numbers of sealed sets. Either-or wording and a sealed question very close to a taught one are warnings only.

A chapter that holds only terms and statements is enough when a teacher and an exam writer are chosen: they write the questions.

### 1.3 Helper agents

Five jobs (`agents.py: JOBS`). Each is an outside model called with a fixed system prompt and a JSON schema. Text inside a task is marked as material, never an instruction.

| Job | What it sees | What it returns |
|---|---|---|
| Teacher | For each idea: term, accepted answers, look-alikes, statements, up to 16 questions already there, and a note on the learner (level, model size, word limit). | New questions: "ordinary", "matching", "checking". In long-answer lessons also three true "facts". On request, shorter and easier questions. |
| Exam writer | For each idea: term, accepted answers, meaning. Up to 120 exam questions already used. Never the lesson's questions. | New exam questions. |
| Grader | For each reply: the question, the idea, accepted answers, look-alikes, meaning, and the reply. Up to 60 replies in one call (`reading.py: MOST`). | A verdict (`right`, `fair`, `part`, `wrong`), why, the first false words, the corrected reply, and for `fair` a clearer question. |
| Reviewer | Numbered questions with their expected answer. On first sight of an idea also its term, accepted answers, look-alikes and statements. | Questions to drop, each with a reason and a reworded version. A "sheet" per idea: other right names, names that are not right, four easier questions, and questions about separate details. Stands in for the grader when no grader answers. |
| Question checker | Which model is being taught (size, type, level) and the questions. Nothing else: no answers, no lesson. 20 at a time (`fair.py: PART`). | For each question: the answer it takes it to ask for, whether only one answer can be meant, whether this learner can take it in, and why not. The grader or the reviewer stands in when no question checker answers. |

How a job gets its model: an agent saved on the site, or environment variables `ART_ROLE_<ROLE>_PROVIDER`, `_MODEL`, `_API_KEY`, `_BASE_URL`, where `<ROLE>` is `LESSON` (teacher), `SEALED` (exam writer), `GRADER`, or `OVERSEER` (reviewer and question checker). The provider is `anthropic` or `openai` (any OpenAI-compatible chat endpoint). See `art_server/roles.py: role_config` and `agents.py: Agent`.

Rules for every call (`agents.py: Agent.call`, `Counter`):

- Every try is counted against the lesson's call limit (`max_calls`), by job and by kind, in `calls.json` and `calls-kinds.json`. A call that would go past the limit is refused.
- One call may take `WAIT = 240` seconds. A failed call gets one second try.
- After `STRIKES = 2` calls in a row without an answer, the agent is marked silent and the lesson goes on without it.
- `SPARE = 7` calls are kept back for the exam and for new wordings (`reading.py: Reading.spare` lowers this when the limit is small).

What a lesson can do without helpers:

- Without a teacher, the chapter must hold its own questions. An idea that ends up with fewer than 4 usable wordings (3 for long answers) stops the lesson with an error (`chapter.py: Chapter.write`).
- Without an exam writer, the chapter must hold `sealed` questions.
- Without a grader or reviewer, only replies the answer key approves count as right.
- Long answers need a grader or a reviewer; the start is refused otherwise (`routes.py: create`).

## 2. Starting a lesson, the queue and the worker

### 2.1 Creating the run

The page posts to `/api/duet-trainer-v11/runs` (`routes.py: create`) with: `model`, `chapters` (file names, 1 to 100), `settings`, and optionally `name`, `agents`, `agent_models`, `prompts`.

1. The model and every chapter are checked.
2. Settings are merged with the defaults and validated (`settings.py: merge`). An unknown name or a value out of range is refused.
3. `runs.py: new_run` makes the run folder `<data>/runs/<id>/` with `run.json`, `settings.json`, `chapters/01.json` ..., and `status.json` with `state = "queued"`. The id is the start time plus four hex digits.
4. `guard.json` is written: one or two plain questions for every idea in the chapter files that are not in this lesson (`routes.py: other_questions`).
5. `run.json` gets the chosen agents, `chapter_files`, `model_name`, and `set` (true when a short lesson has more than one chapter).

The Tideline tab stays switched off without a private file that is not part of the release.

### 2.2 The queue

`art_server/jobs.py` runs one loop for the whole site (`jobs.py: loop`, every 3 seconds):

- At most `ART_WORKERS` lessons run at once (default 1).
- The oldest queued lesson is started as its own process: `python -m art_server.duet_trainer_v11.worker <run folder>`. Its output goes to `worker.out`. Its process id and start time go to `worker-identity.json`.
- A lesson whose process ended while its status still said "running" is marked `stopped` (if a stop was asked for) or `failed`, with the note that what it learned is saved.
- After a server restart, a lesson marked running whose process is gone is put back in the queue (`jobs.py: recover`). It carries on from its last save.

### 2.3 Stop, pause, force, resume

`routes.py: act`:

| Action | What happens |
|---|---|
| stop, pause | A file named `stop` or `pause` is written in the run folder. The worker sees it at its next tick and ends at a safe point with state `stopped` or `paused`. A queued lesson is held before it starts. |
| force | The worker's own process and its children are killed at once. The last save stays. |
| resume | Allowed for a paused, stopped or failed lesson, or a finished one that has not fully passed. `resumed.json` is written and the lesson is queued again. For a finished lesson, or one whose calls are used up, `more.json` goes up by one: another helping of rounds and helper calls. |

## 3. What the worker does before the first question

`worker.py: main`, in order:

1. Reads `run.json` and `settings.json`. Reads `late.json` and `more.json`. The step time limit is multiplied by `1 + late`.
2. Starts the watchdog thread (section 22).
3. Checks the model folder. Builds the call counter and the five agents. Writes `roles.json`.
4. Loads the model in 32-bit floats on CPU (`learner.py: Learner`). Thread count: the `threads` setting, or this machine's own share (`cpu.py: threads`: the container's limit, else 4, never more than the processors that exist).
5. Sets up fast arithmetic (`method.py: Fast`), the board (`board.py: Board`, `live.json`, `events.jsonl`) and the voice (`voice.py: Voice`, `stream.json`).
6. **Short lesson** (setting `short_lesson`, on by default): only the few ideas the model misses are taught (`worker.py: shorten`). This applies when the chapter has more ideas than `short_ideas`. One question of each idea is asked in chapter order until `short_ideas` ideas have a miss. If it misses fewer, the first ideas of the chapter fill the lesson up. With `prerun` on, up to four questions of every idea are asked and the ideas it misses most are taken. The choice is saved in `short.json` (`chNN-short.json` for later subjects) so a restart keeps it.
7. Copies every block's down matrix in the stored dtype (`base`). This is what "changed" is measured against.
8. Builds the start list of protected answers and quiet text, `start.json` (section 4).
9. If `latest.json` exists, loads the saved state (section 17) and takes the protected list from that state's `protected.json`.
10. Builds the desk (`method.py: Desk`): reads every protected answer and quiet reply once and stores their states.
11. Runs the chapters (section 5).
12. Writes the taught model (section 19) and sets the final status.

**Several chapters.** With `short_lesson` off, chapters are taught in order and a later chapter waits until the one before it has passed. With `short_lesson` on and more than one chapter, the lesson is a **set**: each chapter is a "subject", each a short lesson on the same growing model. The taught model is written after every subject. A subject that has not passed does not hold up the next. If a helper agent has gone silent, the set pauses before the next subject.

## 4. Protected answers

A protected answer (also "held answer" or "old answer") is a question with the reply the model gave when it was right. Every one is checked after every kept edit (`METHOD.md`, section 6).

### 4.1 Which questions are in the set at the start

Decided by the settings `protect` and `general`.

| Settings | Start list | Code |
|---|---|---|
| `protect = "asked"` (default), `general` off | Three fixed questions, always the same: "What is rain?", "What are the days of the week?", "What are the first five numbers when you count?" Each is held only if the model answers it right now. Plus, for a model taught by an earlier lesson, every question it was asked in a quiz, exam or repair and had right. | `worker.py: FIXED`, `three`, `asked_before` |
| `protect = "wide"`, `general` off | The list this same model had right when it was last looked at, if one is saved. If none is saved, nothing is checked at first, and the survey below runs once just before the first repair. | `worker.py: before`, `first` |
| `general` on | The survey runs at the start (or its saved result is used when the model file has not changed). | `worker.py: survey`, `known` |

**The survey** (`worker.py: survey`) asks:

- up to `protect_everyday` everyday questions from `art_server/assets/everyday.json` (100 in the file)
- an even sample of the questions in `guard.json`, at most `protect_chapters`, and never more than 40 in a short lesson or 600 otherwise

An answer is protected when it stopped, the answer key is sure of it and it has at most 8 words. The answers a taught model carries from earlier lessons are added.

**Quiet text** from the survey: up to 80 of the surveyed replies that were not right, and the model's replies to up to 80 other prompts (16 general prompts in `art_server/worker.py: GENERAL` and the first statement of each idea in later chapters). Quiet text steers edits but is never graded.

### 4.2 What joins during the lesson

- Every lesson question, once it is right (`reading.py: Reading.hold`, `one.py: One.keep` in batches of six).
- Every short question that came right.
- Every exam question answered right, after the exam.
- A "fair" everyday answer to a loosely worded question: held as the everyday answer it is, at most `FAIR_HELD = 3` per idea.
- With `protect = "wide"`: plain questions whose answer is a common word near the idea (for example "Rain"), written by the reviewer, when the model answers them now (`Reading.everyday`).

### 4.3 What travels with a taught model

`protected.json` in the taught model's folder holds the protected rows, the ones still to adjust (`out`) and every exam question sat (`sat`). The next lesson on that model reads it (`worker.py: carried`, `asked_before`, `sat_before`). An exam question sat once is never exam evidence again.

## 5. A chapter, stage by stage

`chapter.py: Chapter.run_all` keeps a record `chNN/record.json` with a `stage` (`write`, `teach`, `exam`) and a `status` (`running`, `passed`, `open`). After a stop it carries on at the saved stage.

```
write    give every idea its wordings (section 6)
loop:
  teach  one pass over the questions, with repairs (sections 7 to 12)
  gate   what must be right before an exam (section 13); if not, back to teach
  exam   a new sealed exam in a clean process (sections 14, 18)
         passed with no miss: done
         otherwise: the misses go back to teach
```

The page shows seven stage names (`board.py: STAGES`): Choose the ideas, Ask what it knows, Write new wordings, Ask every question, Teach, Fix misses and repair, Sealed exam.

## 6. Writing the wordings

`chapter.py: Chapter.write`. For each idea the record keeps four lists:

| List | Use |
|---|---|
| `fit` | Asked in the lesson and repaired when missed. |
| `choose` | Kept back: asked later as wordings it was never taught. |
| `spare` | Up to 3 more, never asked in the lesson. Used to prove an idea and before a new exam. |
| `old` | Wordings that were used up, replaced or left out. |

How many (`one.py: PER_IDEA`, `chapter.py: WORDINGS`, `CHECKING`, `LONG_IDEA`):

| Lesson | `fit` | `choose` |
|---|---|---|
| One at a time, short answers | 8 | 4 |
| Together | 16 | 6 |
| Long answers | 4 | 2 |

Steps:

1. The chapter's own wordings come first (`teach`, `lessons`, `practice`), except in long-answer lessons. Every fourth is kept back for `choose`. A wording that gives its answer away, or was already used in an exam, is skipped.
2. For ideas that are still short, the teacher writes more, four ideas to a call.
3. The reviewer reads the new questions and the chapter's own in the same call (`Chapter.review`). A question it drops is replaced by its reworded version, or left out. In the same call it writes each idea's sheet (`Chapter.sheeted`): other right names, wrong names, easier questions, and up to `DETAILS = 4` questions about separate details, which take the place of as many plain definitions.
4. A question is refused by rule alone (`fair.py: awkward`) when it is too long for the model, asks to pick one of two, or asks two things at once. The word limit depends on model size (`fair.py: SIZES`): 22 words under 1 billion parameters, 28 under 4 billion, 36 above.
5. In long-answer lessons the teacher also writes three true sentences per idea. The model is taught from these (`Chapter.told`).

Then `fair.py: Fair.look_ahead` starts the fair-question check of all these questions in a background thread, so nobody waits for it (section 11).

## 7. The lesson loop, one question at a time

This is the default (`way = "one"`). `one.py: One.one_by_one`.

The questions of a pass are lined up idea by idea: the `fit` wordings, then the `choose` wordings (`One.order`). With `prerun` on, every question is asked once first and the right ones are protected at once (`One.prerun`).

For each question:

1. **Skip** it if it was left out before being asked, or if it is already right and held.
2. **Ask** it (`One.ask1`). The reply is graded (section 10).
3. **Right:** it joins the protected answers. Next question.
4. **Not graded yet** (no helper could read it): nothing is changed for it. Next question.
5. **A fair answer to a loose question** (the grader's verdict `fair`, or by rule only a wider word): the question is asked once more in clearer words, which take the loose wording's place (`One.clearer`). Without a clearer wording from the grader, " Give its exact name." is added.
6. **Missed:** it is repaired now, before the next question is asked (section 8).

After the last question of an idea:

- If a miss was repaired and no wording since then came right by itself, spare wordings it has never seen are asked until one does (`One.proven`). A missed one is repaired like any other. This runs before the first exam, and after an exam only in deep training.
- What is still wrong is asked once more, since a later fix of the same idea may have put it right.
- Replies the answer key let through with extra words around the right name are read by the grader in one call. A false one is asked again and repaired if still false (`One.reread`, `One.false`).

After the last idea: group lessons if Grouped fixing left any (section 12), then moved old answers are adjusted (`Chapter.mend`), the state is saved, and every question is asked once more (section 13).

## 8. Repairs

### 8.1 What the question is taught

`one.py: One.aims`, `One.answers`. The answer an edit aims at is, in this order:

1. The grader's corrected reply, when one was read and approved (section 10.3). For a question that asks for a name, only if it contains the name.
2. Otherwise the best of these candidates, by how many of the reply's first tokens it keeps:
   - the start of the reply, when the right name stood there and a wrong explanation followed (`method.py: right_start`)
   - the model's own correct words when asked with a true statement in front: `"Fact: <statement>\nQuestion: <question>"`, for the first three statements (`method.py: own_words`)
   - answers that worked for this idea before (the last 6)
   - the plain term
3. For a long answer: its own approved explanation, else the lesson's true sentences, the one that keeps most of the reply first (`One.facts`).

The reason: the edit is smallest when it keeps what the model already says right.

### 8.2 Up to two edit tries

`one.py: One.tries`, `TRIES = 2`:

- **First try.** One tiny edit (`chapter.py: Chapter.tiny`, `method.py: tiny_edit`). If the reply named a look-alike idea, that idea's own question is asked. If it is right, it is held in the same solve (`One.twin`).
- **Second try**, if the first found no edit or the answer is still wrong: another right answer is taught, or, when there is no other, the same answer at another block than the ones already tried.
- A search that failed is never run again on the same weights (`One.failed`).

One repair has `chapter.py: ONE_TRY = 300` seconds (section 22).

### 8.3 After an edit is kept

`one.py: One.settle`:

1. The question is asked again with no help, from the edited weights.
2. What is right is protected.
3. The state is saved (checkpoint).
4. If the edit moved old answers, they are adjusted now (`Chapter.mend(quick=True)`: from 8 weights, then a pull back, then a joint edit; `METHOD.md`, sections 13 and 14). The state is saved again.
5. If anything moved, the question is asked once more.

An old answer that moved is never a reason to undo the edit or to make it bigger.

### 8.4 When two tries do not get it

- If fewer than `STUCK = 2` questions of this idea have stayed wrong so far in this round: shorter questions (section 9).
- Otherwise, and when the shorter questions do not help either: the question goes on the review list by name, and is asked again before the exam (`Chapter.unsettled`, record field `review`).

Nothing leaves the lesson while it is wrong and unseen.

## 9. Shorter questions

After two missed edit tries, the same idea is asked in short questions, one at a time (`one.py: One.shorter`).

Where the short questions come from (`One.more_short`), in this order:

1. The chapter's own shortest wordings, at most 10 words, up to 3.
2. The four easier questions the reviewer wrote on the idea's sheet.
3. Five from the teacher (at most 10 words each, the last three at most 8), when fewer than 2 are at hand. The teacher is asked at most `ASKS = 6` times per idea. In a long-answer lesson each short question has its own answer of one to four words taken from the true sentences.
4. The question checker reads the new ones. One that is unclear, or taken for something else, is dropped while a better one is left.
5. If none of these gave any: the chapter's own plainest wordings, whatever their length, up to 2.

The ladder:

1. Ask the next short question. It has never been seen.
2. **Right by itself:** it is protected, its words become the next answer to teach for this idea, and the ladder ends. Back to the first question.
3. **Missed:** it is repaired (two tries, as in section 8.2) and the next short one is asked.
4. It stops after `RUNGS = 6` short questions or `LADDER_TIME = 420` seconds.

Back at the first question: it is asked again. If it is still wrong and a short one did come right by itself, it gets two more edit tries. If it is still wrong after that, it goes on the review list.

## 10. Grading by meaning

`reading.py`. The answer key can approve a reply. It never turns one down by itself.

### 10.1 The order

`reading.py: Reading.judge`, for each reply:

1. **Exact:** the cleaned reply is an accepted form. Right.
2. **A verdict is on file** for this very question and reply: it stands. `right` and `fair` count as right.
3. **A bare name that the reviewer's sheet lists**, or that was read before for the same idea: right or wrong by the sheet, with no call (`Reading.by_sheet`). Not in an exam.
4. **Sure by the key** (the right name stands by itself, with other words around it): in a one-question turn it is right for now and goes on the unread list, to be read later with others. When several replies are graded together it is read in that same call.
5. **Anything else that stopped:** read by the grader, together with every other reply that waits, in one call. In a one-question lesson the questions still to come are asked quietly and read in the same call (`Reading.ahead`, up to 40).
6. **Nobody could read it:** "not graded yet". It is never counted as a miss, and nothing is changed for it. Exception: when the calls for reading are used up (not merely a silent helper), a short lesson answer that is not on the key counts as wrong.
7. **A reply that never stopped** is wrong.

In a long-answer lesson, saying exactly what was taught is not proof. An explanation counts only once those very words were read against this very question.

### 10.2 Verdicts

| Verdict | Meaning | Counts as |
|---|---|---|
| `right` | Answers the question with the idea, in any wording, and nothing else in it is false. | right |
| `fair` | A true and sensible answer to the question as asked, but not the idea, because the question leaves room for it. | right; the question is asked again in clearer words |
| `part` | Starts right, then something false or unfinished follows. | wrong |
| `wrong` | Does not fit, is untrue, or names another idea. | wrong |

A verdict is filed under the question plus the cleaned reply (`method.py: vkey`) and kept with the record. The same words are never read twice. A verdict that comes back under the wrong reply's number is thrown away (the grader must copy the reply's first three words).

### 10.3 The corrected reply

For `part` and `wrong` the grader also says where the reply first goes wrong and how the whole reply should read (`Reading.prepare`):

- Everything before the first false words is kept exactly as the model said it (`method.py: mended`).
- The corrected whole is read again before it is taught, unless the key calls it exact. A corrected reply that is itself wrong is corrected again, up to `ROUNDS = 3` times.
- For a question that wants only a name, a right name followed by a false explanation is cut back to the name.
- When nothing can be kept, the plain right answer is taught.

## 11. The fair-question check

`fair.py`. A question must be fit for the model being taught.

**Before a question is used:**

- By rule (`fair.py: awkward`): too many words for this model, either-or, two questions at once.
- Read blind (`Fair.reads_blind`): the question checker sees the questions and nothing else, and says what each asks for. A question it finds unclear, or answers with something that is not the idea (`Fair.astray`), leaves the lesson if it has not been asked yet and enough others remain (`Fair.looked`).
- Exam questions get the same check before a set is sealed (`chapter.py: Chapter.sift`). Of the rest, a question whose only clue is what the answer is not comes last.

**A missed exam question, before any repair** (`Fair.too_hard`). The model itself is the evidence:

1. In the clean reload process, the untouched starting model is asked each exam question with the true sentences in front of it ("open book", `Fair.open_book`): this idea's own sentences among one sentence from each other idea.
2. A missed question is **too hard** when the question checker took it for something else; or when the untouched model could not answer it even with the facts in front of it and there is also something wrong with the question itself (awkward by rule, its clue is only a negation, or the checker found it unclear).
3. A too-hard question still counts as missed in the score. It is not repaired. It is set aside with the reason (`Fair.set_aside`), and a simpler question on the same small thing is written and taught instead.

Open book is not used in long-answer lessons.

## 12. Teaching together and Grouped fixing

Two settings (`settings.py`):

- `way`: `one` (default) or `together`.
- `fixing`: `strategic` (default) or `grouped`.

**Strategic** fixes one question at a time and never a group.

**Grouped** (with `way = "one"`):

- Up to `MATES = 7` other wordings of the same idea that the model would also miss go into the same fix, all aimed at one answer (`one.py: One.mates`). If together they are too much for one small fix, the question gets its own.
- When a reply names a look-alike idea whose own question is wrong too, both names go into the same fix.
- An idea that has used `IDEA_TIME = 480` seconds of repairs in a pass, or has two or more wordings still wrong after its repairs, waits for a **group lesson** at the end of the pass (`One.weak`, `One.together`): the idea gets its full set of wordings, ideas are grouped 2 to 4 to a lesson with look-alikes together (`chapter.py: groups`), and one edit over three blocks teaches them (`Chapter.lesson`, `method.py: family_lesson`). Whatever is still missed after it is repaired one at a time, up to `MORE = 12` per idea.

**Together** (`way = "together"`, `chapter.py: Chapter.teach`):

1. Every `fit` wording is asked first. Right answers are protected.
2. Ideas under 75% right are taught in group lessons.
3. For each idea, what is still missed gets tiny edits, six wordings at a time, each saved as soon as it is found (`Chapter.fix`). A group of six that will not go is split in two once.
4. An idea that is still stuck gets four easier questions from the teacher first, once (`Chapter.easier`).
5. The `choose` wordings are asked. A missed one joins the repair.
6. Moved old answers are adjusted and the state is saved.
7. At the end the very first questions are asked once more, for a before-and-after on the same questions (`Chapter.again`).

After each group lesson every question is asked again, right ones are protected, the state is saved, and the old answers it moved are adjusted.

## 13. Before an exam

**Every question once more** (`one.py: One.listed`). All questions of the pass, the short ones that were asked, and everything on the review list are asked again with no help. Longer right answers are read. Up to `MORE = 12` that are still wrong get one more repair each. What is still wrong is named on the page and stays on the review list.

**The gate** (`chapter.py: Chapter.gate`, `not_yet`). Before a new exam these must be right:

- every missed question of earlier exams (except the ones set aside as too hard)
- every protected answer (except ones an earlier subject already could not bring back)
- every question on the review list
- in deep training, one wording of each missed idea that was never used before

Before the first exam only the review list applies; the other three need an exam to have been sat.

If something is still wrong, the lesson goes back to the teach stage for those ideas. This is allowed while the count of open answers keeps falling, plus `HOLD_LIMIT = 2` passes when it does not, and never beyond `3 x rounds` rounds.

If it is still open after that and at least one exam has been sat, the chapter ends as `open` with the note that Resume works on them again. If no exam has been sat yet, the first exam is given.

## 14. Exams and the pass rule

### 14.1 The questions

`chapter.py: Chapter.sealed`, `Chapter.exam`.

- Per idea: `per = max(ceil(exam_questions / k), ceil(10 / n))` questions. `k` is the number of answer kinds being asked (2 with Short, then Long, otherwise 1) and `n` the number of ideas, or of halves when both kinds are asked (section 25). Version 9 has one kind, so `per = max(exam_questions, ceil(10 / n))`.
- Sources, in order: the chapter's own `sealed` set for this exam number, questions left over from the last time (`work/sealed-NN.json`), and new ones from the exam writer.
- A question is refused when it matches anything taught, asked or used before (by fingerprint: a hash of the cleaned text), when more than 80% of its words overlap a taught question, when it gives its answer away, or when an earlier lesson on this model already sat it.
- The set is checked for fairness (section 11).
- If the helper calls left would not cover reading the exam, no exam is given (`Chapter.too_few_calls`). An exam nobody can grade would only use its questions up.

### 14.2 Sitting it

The exam is sat in a clean process from the saved weights alone (section 18). In order: the untouched starting model sits the same questions first (the "before" score), then the open-book pass, then the saved state is loaded, the exam is asked one question at a time, and every protected answer is checked.

If that process breaks off, nobody has seen an answer. The questions go back and Resume gives the very same exam (`Chapter.sitting`).

### 14.3 Grading it

Every exam answer is read against its own question (`Reading.judge(exam=True)`). Answers nobody could read are asked for once more. If any is still unread, **the exam gets no score**: nothing counts as missed, the chapter ends as `open`, and Resume gives a new exam.

### 14.4 The pass rule

`chapter.py: Chapter.run_all`. An exam is passed when all of these hold:

```
right answers >= 0.9 * number of questions
number of questions >= 10                     (chapter.py: EXAM_LEAST)
no protected answer was lost in the reload    (ones already out before this subject aside)
no lesson answer held as right turned out false when read
```

What follows:

| Exam result | What happens |
|---|---|
| Passed, every question right, nothing on the review list | Status `passed`. The chapter is done. |
| Passed, every question right, but lesson questions still on the review list | Status `open`; Resume goes on with them. The pass is kept. |
| Passed with a miss | The pass is recorded with its score and its saved state, and stands whatever comes after. The missed questions are repaired, then a brand new exam is given. |
| At least 90% right but fewer than 10 questions | Status `open`: too few to call it passed. |
| Not passed | The missed questions go to repair, then a new exam. |

After an exam with misses (one at a time): the missed exam questions become the idea's `fit` list, and the used wordings move to `old`. Questions set aside as too hard are replaced by simpler ones. Exam questions answered right join the protected answers.

**The finish mark.** `settings.py: MARKS = (100, 95, 90, 85, 80)`, setting `finish`, default 100. The pass rule above is unchanged: 90% passes. A lesson ends at a passed exam only when the exam also reaches the finish mark. Below it, the pass is recorded, the missed questions are repaired (section 26.3), and a new exam follows, until an exam reaches the mark or the rounds (section 15) are used up. An exam that reaches a mark below 100% with misses still has those misses fixed before the lesson closes. With the default of 100 a lesson goes on until an exam has every question right.

**A pass is never taken back.** If the chapter later ends open, its status is still `passed`, with `more_to_do = true` and a note that says what came after (for example a later exam that came out lower). The exact state that passed stays saved and is exported beside the newest one (section 19).

## 15. Rounds and Resume

- A **round** is one teach pass. `rounds_used` counts them.
- The setting `rounds` (default 8, 1 to 20) limits exams: a new exam is given while `exams sat + 1 < rounds`. After the last allowed exam its misses are still repaired; the chapter then ends `open` with the note that Resume gives a new exam.
- Each press of Resume that adds a helping multiplies both the rounds and the call limit: `rounds x (1 + more)`, `max_calls x (1 + more)` (`worker.py: main`).
- A chapter record ends with one of these reasons in `end`: `stuck` (answers would not hold), `rounds` (rounds used), `unread` (answers could not be graded), `calls` (helper calls used up).

## 16. Deep training

Setting `deep`, off by default. It is always on when `way = "together"` (`one.py: One.deep`).

| After an exam with a miss | `deep` off | `deep` on |
|---|---|---|
| What is worked on | Only the missed exam questions. | The missed exam questions, and new wordings written for the missed ideas. |
| Wordings never seen | Not asked: the next exam is the new wording. | Asked until one comes right by itself (`One.proven`). |
| "Every question once more" | The questions of this pass. | Every question of the whole lesson, for every idea. |
| The gate | Missed exam questions, protected answers, review list. | The same, plus one unused wording of each missed idea. |

## 17. Saving and resume

### 17.1 A checkpoint

`chapter.py: Chapter.checkpoint` writes a new folder `state/<milliseconds>/`:

- `downNNN.safetensors` for every block whose down matrix differs from the starting model: the whole matrix in the stored dtype, under the name `w`
- `protected.json`: `rows` (the protected answers), `out` (those still to adjust), `sat` (every exam question sat)

Then the record is saved with the new state's name, and `latest.json` is set to `{state, chapter}`. The record names the finished state folder last, so a stop in the middle leaves the earlier state whole. Older state folders are deleted, except the one that passed.

A checkpoint is written after every kept repair, after every adjustment, after every group lesson, at the end of every pass and before every exam.

The record also notes how many weights differ from the starting model (`changed_weights`) and the mean, median and largest distance of a changed weight from where the lesson found it (`moved`).

### 17.2 Carrying on

On start, if `latest.json` exists (`worker.py: main`):

1. The saved matrices are loaded into the model (`art_server/engine/artcore.py: load_state`).
2. The protected list and the `out` set are read from that state's `protected.json`.
3. Each chapter's record says where it was: stage, round, wordings, verdicts, exams sat, review list.

So everything needed to carry on is in `chNN/record.json`, `protected.json` and the state folder it names.

A lesson that was running when the site restarted starts again by itself from its last save, and says so on the page.

## 18. The clean reload check

`chapter.py: Chapter.reload`, `cold.py`. Before every exam, the saved state is proven from scratch:

```
python -m art_server.duet_trainer_v11.cold <starting model> <state folder or -> <in.json> <out.json> <threads> <words.json>
```

A new process, with nothing of the lesson in memory:

1. Loads the starting model.
2. If `general` is on: asks 8 small everyday puzzles that are never taught (`reasoning.json`).
3. The untouched model sits the exam (the "before" score).
4. Open book: the untouched model answers the exam with the true sentences in front (short answers only).
5. Loads the saved matrices into the model.
6. Sits the exam itself, one question at a time.
7. Checks every protected answer. One teacher-forced pass shows which ones it would still give word for word (`learner.py: Learner.same_reply`). Only the others are asked again in full.
8. If `general` is on: asks the puzzles again.

It writes the replies to `reload-out.json`. The worker shows its words on the page while it runs and grades the replies afterwards. If the process ends with an error, the lesson fails with "The saved weights could not be reloaded for the check."

## 19. Export of the taught model

`worker.py: deliver`, `art_server/export.py: full_model`. At the end of a lesson, at a stop or pause, and after each subject of a set:

- `export/taught-model/`: a copy of the starting model's folder, with each edited matrix written back into its own safetensors file in the dtype that file already uses. Everything else is copied unchanged.
- `export/taught-model/art_edits.json`: the list of edited blocks.
- `export/taught-model/protected.json`: the protected list, so the next lesson on this model holds it (section 4.3).
- `version.json`: time, SHA-256 and size of the model file.
- `export/passed-model/` and `export/passed-model.json`: only when repairs went on after a passed exam and the newest state is not the one that passed. It holds the exact version that passed, with the exam number and score.

The taught model is an ordinary Hugging Face folder. It can be chosen as the starting model of the next lesson.

`export.py: gguf` can convert a folder to GGUF with llama.cpp's converter when `ART_LLAMACPP_DIR` is set. The worker does not call it.

## 20. Settings

All from `settings.py`: `DEFAULTS`, `CHOICES`, `LIMITS`, `merge`.

| Setting | Default | Allowed | Meaning |
|---|---|---|---|
| `way` | `one` | `one`, `together` | One question at a time, each miss repaired when met; or related ideas taught together. |
| `fixing` | `strategic` | `strategic`, `grouped` | One question per fix, never a group; or missed wordings of one idea fixed together. |
| `answers` | `short` | `short`, `long`, `both` | Name the idea, or explain in a sentence or two. Long answers are all read by the grader. `both` is Short, then Long (section 25); version 11's page offers Short and Long, and still opens an older lesson that used `both`. It can be changed while a lesson works. |
| `longest` | 120 | 40 to 200 | Tokens after which a long answer is cut if it never ends. |
| `protect` | `asked` | `asked`, `wide` | Which old answers are held (section 4). |
| `protect_everyday` | 100 | 20 to 100 | Everyday questions asked in the survey. |
| `protect_chapters` | 150 | 0 to 600 | Questions from other chapters asked in the survey. |
| `general` | off | on, off | Run the survey and the puzzles before the lesson. |
| `prerun` | off | on, off | Ask every question once before the first repair. |
| `short_lesson` | on | on, off | Teach only the few ideas it misses in each chapter. |
| `short_ideas` | 3 | 1 to 4 | How many ideas a short lesson teaches. |
| `rounds` | 8 | 1 to 20 | Most exams for one chapter (section 15). |
| `exam_questions` | 4 | 3 to 6 | New exam questions for each idea. |
| `deep` | off | on, off | Deep training (section 16). |
| `family_weights` | 10000 | 500 to 40000 | Weights one group lesson may change, before repairs. |
| `reading_level` | `as the chapter says` | that, `second grade`, `fifth grade`, `eighth grade`, `high school`, `college` | How plain the helpers keep new questions. |
| `max_calls` | 1,000,000 | 0 to 1,000,000 | Most helper calls for one lesson. 1,000,000 or more means no limit: calls are counted, never held back (`NO_LIMIT`). |
| `threads` | 0 | 0 to 64 | Processor threads. 0 uses this machine's own share. |
| `step_minutes` | 30 | 5 to 240 | Longest any one step may take (section 22). |
| `cache` | on | on, off | Keep the old answers' stored states in memory. Off is slower and uses less memory; the results are the same. |
| `paths` | on | on, off | Keep the path of every answer word at every fix in the run's folder (section 26.7). |
| `finish` | 100 | 100, 95, 90, 85, 80 | The finish mark: what an exam must reach for the lesson to end (section 14.4). Set under Admin on the page. |
| `stories` | on | on, off | Little stories before an idea's first question (section 26.2). Off in version 10. |
| `echo` | on | on, off | After a missed exam question is fixed: a new wording and a little story before the next exam (section 26.3). |
| `echo_words` | 1 | 1 to 3 | How many new wordings a fixed exam question must get right by itself. |
| `echo_story` | `short` | `short`, `long` | One scene and a question, or a story of three or four sentences that ties the idea to one beside it. |
| `exam_in_ram` | off | on, off | Sit each exam on the weights in memory first; the saved file sits it again in a clean process before it counts. |
| `prove` | 1 | 1 to 3 | Unseen wordings an idea must get right in a row, by itself, after a repair. |

An unknown setting, a wrong type or a value out of range is refused with a plain message.

## 21. Files in a run folder

`<data>/runs/<id>/`. NN is the chapter number, two digits.

| File | Written by | Holds |
|---|---|---|
| `run.json` | `runs.py: new_run`, `routes.py: create` | Id, name, model path, engine, chosen agents, chapter file names, model name, whether it is a set. |
| `settings.json` | `new_run` | The merged settings. |
| `chapters/NN.json` | `new_run` | The chapters as given. |
| `guard.json` | `routes.py: create` | Plain questions from the other chapter files, for the survey. |
| `status.json` | `runs.py: set_status` | `state` (queued, running, paused, stopped, failed, done), `phase`, why, step start and limit, chapter, round, results. |
| `stop`, `pause` | `runs.py: flag` | Empty flag files. Read at each tick, removed at the next start. |
| `more.json` | `routes.py: act` | Number of extra helpings given by Resume. |
| `resumed.json` | `routes.py: act` | Marks that Resume was pressed. Removed at start. |
| `late.json` | `worker.py: main` | How many times a step ran over its limit and ended the lesson. |
| `worker.out` | `jobs.py: tick` | The worker's standard output and errors. |
| `worker-identity.json` | `jobs.py: tick` | The worker's process id and start time. |
| `log.txt` | `worker.py: main` | One timed line per event of the lesson. |
| `metrics.json` | `worker.py: metrics` | Model size, CPU hours, wall hours, seconds by kind of work (`timing.py`), calls. |
| `calls.json`, `calls-kinds.json` | `agents.py: Counter` | Helper calls by job, and by what they were for. |
| `api_usage.json` | `art_server/roles.py: Usage` | Token use per helper call. |
| `roles.json` | `worker.py: main` | For each job: agent name, model, ready or silent. No keys. |
| `live.json` | `board.py: Board` | What the page shows: `rows` (each question, its state and story), `now`, `old` (held, of), `stage`, `repairs`, `events` (the last 120), `began`. Never a question of an exam not yet sat. |
| `events.jsonl` | `board.py: Board.event`, `Board.told` | Every event: seconds since start, kind, text, question, reply, who graded. Also the full record of each repair. |
| `stream.json` | `voice.py: Voice` | The words being said now: `mode`, `lines`, `recent`, `done`, `of`, `work` (which block or size a repair is on), `beat`. |
| `start.json` | `worker.py: main` | The start list: `protected`, `quiet`, and `asked` or `wait`. |
| `short.json`, `chNN-short.json` | `worker.py: main` | The ideas chosen for a short lesson. |
| `chNN-calls.json` | `worker.py: main` | In a set: where this subject's share of calls starts. |
| `latest.json` | `Chapter.checkpoint` | `{state, chapter}`: the newest saved state. |
| `state/<ms>/downNNN.safetensors` | `Chapter.checkpoint` | One edited down matrix (block NNN, three digits), tensor name `w`, stored dtype. |
| `state/<ms>/protected.json` | `Chapter.checkpoint` | `rows`, `out`, `sat`. |
| `chNN/record.json` | `chapter.py: Chapter.save` | Everything about the chapter: status, stage, round, wordings, verdicts and reads, exams (questions, replies, hits, scores), steps (last 200), review list, state name, pass, note. |
| `chNN/reload-in.json`, `reload-out.json`, `reload-words.json`, `reload.err` | `Chapter.reload`, `cold.py` | Input, output, live words and errors of the clean reload check. |
| `work/sealed-NN.json` | `Chapter.exam` | Exam questions written but not yet sat. Never shown or downloaded. |
| `results.json` | `worker.py: main` | One line per chapter: status, scores, rounds, held answers. |
| `export/taught-model/` | `export.py: full_model` | The taught model, with `art_edits.json` and `protected.json`. |
| `export/passed-model/`, `export/passed-model.json` | `worker.py: passed_too` | The exact version that passed, when later repairs changed the newest. |
| `version.json` | `worker.py: deliver` | Time, SHA-256 and size of the taught model file. |

Outside the run folder: `<data>/duet-trainer-v11/known/<hash>.json` keeps the survey answers of an unchanged model, keyed by the model file's path, size and time, so the next lesson on it starts sooner (`worker.py: known`).

## 22. Timeouts

| Limit | Value | Where | What happens when it runs over |
|---|---|---|---|
| One step | `step_minutes` (30), times `1 + late` | `worker.py: tick`, `Chapter.say`, `One.turn_say` | The clock starts over at every new step and every new question. Inside a repair, see the next two rows. Anywhere else the lesson ends as `failed` with "One step took longer than its limit ... press Resume and it gets more time." `late.json` goes up by one, so the next start has a longer limit. Everything saved stays. |
| One repair | 300 s (`chapter.py: ONE_TRY`) | `Chapter.limited` | The weights go back to how they were before the step. If a right edit was already found, that one is kept and what it moved is adjusted next. If not, the step is dropped, logged as late, and the lesson goes on another way (a second try, a shorter question, the review list). |
| One group lesson | 600 s (`chapter.py: TOGETHER`) | `Chapter.limited` | The same. A lesson that already worked is kept while it was being trimmed. |
| Adjusting several moved answers together | 40 s (`chapter.py: GO`) | `method.py: adjust` | It gives up and each one is adjusted by itself. |
| Part-right edits | 120 s (`method.py: PATIENT`) | `method.py: tiny_edit` | After this, a part-right edit gets the full check too, so the best one so far can be kept. |
| Repairs of one idea in a pass | 480 s (`one.py: IDEA_TIME`) | `One.one_by_one`, `One.proven` | Grouped: its remaining misses wait for the group lesson. It also ends the search for a never-seen wording that comes right. |
| Shorter questions for one question | 420 s, 6 questions (`one.py: LADDER_TIME`, `RUNGS`) | `One.shorter` | The ladder ends; the question goes on the review list. |
| Trimming a group lesson | 240 s (`method.py: gradual`) | `gradual` | The lesson as kept stays. |
| One helper call | 240 s, 2 tries (`agents.py: WAIT`) | `Agent.call` | The call fails. After 2 failed calls in a row the agent is silent; answers it should read wait as "not graded yet". |
| The reload check | the step limit | `Chapter.reload` | The process is killed; the lesson ends as failed with a note to press Resume. The exam questions go back unsat. |
| Nothing moves at all | max(2400 s, 120 x `step_minutes` s) | `worker.py: watch` | The watchdog sets the status to `failed` ("Nothing moved for N minutes ...") and ends the process, so the page never waits on a dead lesson. Resume carries on from the last save. |
| A worker that died | checked every 3 s | `jobs.py: tick` | Status `failed` or `stopped`, with the note that what it learned is saved. |

A stop or pause request is seen at the same ticks as the step limit (`worker.py: tick`). Ticks come from inside every long pass, so it takes effect at the next one.

## 23. The public watch page

`art_server/watch/routes.py` and `art_server/watch/feed.py` serve a view-only page, "Watch it learn".

### 23.1 Read-only

- Eight addresses, all GET: `/watch`, `/watch/`, `/watch/style.css`, `/watch/map.js`, `/watch/app.js`, `/watch/feed`, `/watch/now`, `/watch/list`.
- No route there can start, pause, stop or change a lesson.
- Nothing from the visitor is used except `Accept-Encoding` and one optional word `r` on the feed: a 12-digit hex key of a replay. It is only compared with the keys the page itself gave out. It is never used as a name, a path or an id.
- The feed is built field by field from files a lesson has already written (`live.json`, `events.jsonl`, `status.json`, `run.json`, `metrics.json`, `chNN/record.json`, `stream.json`). Nothing reaches a visitor unless a line in `feed.py` names it.
- Never sent: which run it is, who the helpers are, keys, settings, prompts, the log, why a lesson stopped, file names, or the name typed for a run. Helper names and the run's name are taken out of every line (`feed.py: clean`), and a line that looks like a path, an address or a key is dropped whole.

### 23.2 Which lessons it shows

`watch/routes.py: _pick`, `_replays`; `feed.py: pick`, `finished`.

- Only lessons of this trainer family (`duet_trainer_v8`, `duet_trainer_v9` and later numbers) on the public ART tab.
- **Live:** the lesson running now, if one of its files changed in the last 20 minutes (`STALE`).
- **Replay**, when none is running or a replay is asked for: finished lessons that passed. The list offers the newest 12 (`LISTED`); the newest one that used long answers is shown first.
- When no passed lesson is there to replay, the newest finished lesson is shown. With no lesson at all, or when a lesson has nothing to draw, a sample that ships with the page is shown.
- Site switch `ART_WATCH`: `off` shows only the sample; `library` shows only lessons taught from the built-in chapter files; anything else shows any lesson of the kind above.

Look-ups are cached: the lesson is read at most once a second, the choice of lesson every 4 seconds, the replay list every 15 seconds, however many people watch.

### 23.3 The feed

`/watch/feed` returns one JSON object (`feed.py: snapshot`):

| Field | Meaning |
|---|---|
| `v` | Format version (1). |
| `mode` | `live` or `replay`. |
| `title`, `model` | Chapter title and model name. |
| `state` | `working`, `passed` or `finished`. |
| `at`, `clock` | Seconds of the last event; seconds on the lesson's clock. |
| `day` | Date of a finished lesson. |
| `long` | Whether it asked for long answers. |
| `stage` | Index of the current stage. |
| `blocks`, `params` | Blocks in the model; billions of parameters. |
| `trial` | Block numbers at the `TRIAL_AT` depths, for the drawing. |
| `ideas` | Names of the ideas (up to 40). |
| `jobs` | The five helper jobs, by job name only. |
| `old` | Old answers held, and of how many. |
| `weights` | Weights that differ from the starting model. |
| `passed` | For a replay: exam number, score, of how many. |
| `nodes` | Up to 700 questions: `q`, `kind` (lesson, new, exam, old), `idea`, `first` (first reply), `want` (the right reply), `slip` (words kept, first wrong word, wanted word), `story` (up to 16 moments: time, kind, text, reply, who graded, colour state). |
| `links` | Which fix moved which old answer, and when it was adjusted. |
| `fixes` | Each fix: end time, question, seconds, weights, block, fixed or not. |
| `wseries`, `oseries` | Weights changed and old answers held, over time. |
| `calls` | Helper calls over time, by job index. |
| `exams` | Each exam: time, score before, of how many, score now. |
| `events` | Up to 900 event lines: time, kind, text, question index. |

`/watch/now` is small and asked for often: a tag `v` that changes only when the feed does, `mode`, `clock`, and for a live lesson `words`: the last 4 lines being said (`q`, `text`, `done`), how many of how many are done, and what a repair is trying (`step`, `block`, `size`, `tried`).

`/watch/list` returns whether a lesson is live, and a card for each replay: title, day, minutes, long or not, score, and its key `k`.

## 24. Where to look in the code

Files are in `art_server/duet_trainer_v11/` unless a folder is given.

| Process | File | Function |
|---|---|---|
| Chapter file format and check | `art_server/data.py` | `load_chapter`, `parse_markdown`, `normalize`, `check` |
| Model folder check and loading | `art_server/engine/learner.py` | `check_model_folder`, `Learner.__init__` |
| Prompt, greedy reply, answer key | `art_server/engine/learner.py` | `Learner.encode`, `Learner._gen`, `grade`, `clean` |
| Settings and their limits | `settings.py` | `DEFAULTS`, `CHOICES`, `LIMITS`, `merge` |
| Creating a lesson | `routes.py`, `art_server/runs.py` | `create`, `new_run` |
| Queue, worker start, restart recovery | `art_server/jobs.py` | `loop`, `tick`, `recover` |
| Stop, pause, force, resume | `routes.py` | `act`, `force` |
| One lesson in one process | `worker.py` | `main` |
| Choosing the ideas of a short lesson | `worker.py` | `shorten` |
| Start list of protected answers | `worker.py` | `three`, `survey`, `before`, `asked_before`, `carried` |
| Helper agents, call counting | `agents.py` | `JOBS`, `Agent.call`, `Agent.read`, `Agent.check`, `Counter` |
| Chapter stages, pass rule | `chapter.py` | `Chapter.run_all` |
| Writing and reviewing wordings | `chapter.py` | `Chapter.write`, `Chapter.review`, `Chapter.sheeted` |
| One question at a time | `one.py` | `One.one_by_one`, `One.ask1`, `One.checked`, `One.clearer` |
| What a question is taught | `one.py` | `One.aims`, `One.answers`, `One.facts` |
| Edit tries at one question | `one.py` | `One.single`, `One.tries`, `One.twin`, `One.mates` |
| After a kept edit | `one.py` | `One.settle` |
| One tiny edit, with its time limit | `chapter.py`, `method.py` | `Chapter.tiny`, `Chapter.limited`, `tiny_edit` |
| Block choice from all blocks | `allblocks.py` | `everywhere` |
| Told path | `method.py` | `Tiny.told_path` |
| Adjusting moved old answers | `chapter.py`, `method.py` | `Chapter.mend`, `Chapter.adjust`, `Chapter.pull`, `adjust`, `pull_back` |
| Shorter questions | `one.py` | `One.shorter`, `One.more_short` |
| Proving an idea on unseen wordings | `one.py` | `One.proven` |
| Grading by meaning | `reading.py` | `Reading.judge`, `Reading.read`, `Reading.consult`, `Reading.prepare`, `Reading.readall` |
| What is held | `reading.py`, `method.py` | `Reading.hold`, `Desk.protect`, `Desk.held` |
| Fair-question check | `fair.py` | `awkward`, `Fair.reads_blind`, `Fair.look_ahead`, `Fair.looked`, `Fair.too_hard`, `Fair.set_aside` |
| Group lesson | `chapter.py`, `method.py` | `groups`, `Chapter.lesson`, `family_lesson` |
| Grouped fixing at the end of a pass | `one.py` | `One.weak`, `One.together` |
| Teaching together | `chapter.py` | `Chapter.teach`, `Chapter.fix`, `Chapter.easier` |
| Every question once more | `one.py` | `One.listed` |
| Gate before an exam | `chapter.py` | `Chapter.gate`, `Chapter.not_yet`, `Chapter.retired` |
| Exam questions | `chapter.py` | `Chapter.sealed`, `Chapter.exam`, `Chapter.sift` |
| Sitting an exam, reload check | `chapter.py`, `cold.py` | `Chapter.sitting`, `Chapter.reload`, `cold.py` main block |
| Quick check and full check | `method.py` | `Desk.slips`, `Desk.broken` |
| Checkpoint | `chapter.py` | `Chapter.checkpoint` |
| Loading a saved state | `art_server/engine/artcore.py` | `load_state` |
| Taught model export | `worker.py`, `art_server/export.py` | `deliver`, `passed_too`, `full_model` |
| Long answers | `longer.py`, `method.py` | `mark`, `most`, `score`, `same_said` |
| Words as they come | `voice.py` | `Voice.reply_many`, `Voice._gen`, `looping` |
| What the page shows | `board.py` | `Board`, `Board.event`, `STAGES` |
| Step limit, stop and pause flags | `worker.py` | `tick` |
| Watchdog | `worker.py` | `watch` |
| Where the time went | `timing.py` | `timed`, `report` |
| Threads | `cpu.py` | `threads`, `share` |
| Public watch feed | `art_server/watch/feed.py` | `snapshot`, `words`, `pick`, `finished`, `card`, `clean` |
| Public watch routes | `art_server/watch/routes.py` | `lesson`, `now`, `listing`, `_pick`, `_replays` |

## 25. Version 10: short first, then long, and the Answers switch

`kinds.py`, `chapter.py`, `routes.py`, `settings.py: CHOICES["answers"] = ("short", "long", "both")`.

### 25.1 Short, then Long

With `answers = "both"` a lesson teaches every idea twice over: its name first, then an explanation built on it.

- Each idea becomes two halves (`Kinds.ideas`). The half of the kind the lesson began with keeps the idea's plain id. The other is `<id>#short` or `<id>#long`. A long half carries the length limit `longest`; a short half carries 0.
- The kind belongs to the half. A question, its protected answer and its repair keep the kind they were asked in, whatever the page is set to later (`Kinds.kind`, and the wrappers `per_kind` and `of_idea`).
- A step on several ideas runs once for each kind, the short halves first (`per_kind`, `Kinds.split`). A group lesson is always of one kind.
- Every helper gets the instructions of the kind being worked on, and they are turned back afterwards (`Kinds.tell`, `Kinds.as_kind`, `agents.py: kind_of`).
- For a long half the teacher is shown up to 8 short questions the learner already answered for the same idea (`Chapter.simple`) and is asked to build on them: the same small things, now asked so that the model has to explain them.
- A lesson of one kind has no halves, and nothing in `kinds.py` touches it.

### 25.2 The exam with both kinds

- Questions for each half: section 14.1 with `k = 2`.
- The chapter's own sealed questions are used for short halves only. Long questions come from the exam writer, who is shown the short exam questions and the learned short questions of the same idea, so that a long one goes a step deeper than one of them.
- The exam writer for long answers gives a small everyday case and asks what it shows, what happens next, why, or what is different. It does not ask what the idea is and does not put its meaning in the question, so a model that reads well but has not learned the idea cannot answer from the question's own words (`agents.py: LONG_PROMPTS["examiner"]`).
- The result is kept for each kind (`by_kind` in the exam's record), and the page says both: how many it got by name and how many it explained.
- The pass rule (14.4) is unchanged and counts all questions together.

### 25.3 Changing Answers while a lesson works

- The page sends the new choice (`routes.py`, action `answers`). It is taken while a lesson works, waits or is paused. Long, or Short, then Long, needs a grader or a reviewer that is ready: one with a saved key, or one set through the environment, which is how the stand-in helper counts. The choice is written to the run's `settings.json`, and a file named `switch` is put in the run folder (`kinds.py: FLAG`).
- The worker looks for that file only at safe points, where no edit is half done (`Kinds.switch_here`). Everything is saved, a checkpoint is written, and the lesson starts again from there with the new choice.
- `Kinds.changed` then sets what is asked from now on. **What was learned stays learned and held in the kind it was asked in.** Questions of a kind that is no longer asked, and that were not asked yet, wait in `later` and come back if the switch is turned again. Ideas that need questions of the new kind get them written. If an exam was next and there is new work, the lesson teaches first.
- Each switch is recorded in the run (`switches`: the new choice, the round, how many questions were set aside). The page shows a line such as "Answers are now Long, from the next question."
- A lesson that passes its exam while a switch is waiting goes on as the same lesson with the new choice.

### 25.4 Old answers come back along their own way

`METHOD.md`, sections 13 and 14. Every edit remembers what it moved and the weights from just before. The first try for one moved answer is along that path, in the block of the edit that moved it. A small adjustment that moves at most 3 others, and none that already came back, is kept, and those come next. No try is made twice.

---

## 26. Version 11: one shot, little stories, and what follows a missed exam question

Version 11 is version 10 with the steps below added. Files are in `art_server/duet_trainer_v11/`. Everything in sections 1 to 25 holds for it unless this section says otherwise. The math of 26.1 and 26.2 is in `METHOD.md`, sections 22 and 23.

### 26.1 One shot for a moved answer

`one_shot.py`. After a kept edit, an old answer that moved is brought back with one small push, not a search. The trainer knows which edit moved it, in which block, and the weights from just before. In that block it takes what the block added to the answer's words then, minus what it adds now. That difference is the way back. It picks the few weights that carry that way, solves once for the smallest change that gives every word of the answer its lead again, puts it in, and reads the answer once. Then it halves the count of weights for as long as the answer still holds, down to 8.

When several answers moved, each gets its one push, block by block, and all old answers are checked once for all of them. A round of pushes is put back if it brought none back, moved more than 3 other answers, or moved one that had to stay put (the new answer, for one). An answer with no edit on record is pushed where its saved path turned. One that the first push did not bring back gets one more push by its path. What is still out after that goes the longer way of section 25.4.

`nudge.py` holds a second kind of push, at only the first word where the answer leaves its own right path (`docs/METHOD.md`, section 24). It is in the folder and off: no lesson uses it yet, and the page has no switch for it.

### 26.2 Little stories first

`stories.py`, setting `stories` (on). Before an idea's first question, the teacher is asked for 20 little stories about it, each a short everyday scene that ends in a question whose answer is the idea. Up to three ideas are done at a time. Stories that give the answer away are dropped, and the question checker reads the rest and may change or drop one. About 16 for each idea are taught together with the lesson's plain questions for those ideas, in one edit over three blocks two thirds to five sixths of the way up the model (blocks 16, 18 and 20 of 24). The edit is kept only when the model gets more of the stories right than before. Otherwise every weight is put back and the lesson goes on as in version 10.

**Which ideas go together** (`kin`). Each idea names its look-alikes, the wrong answers it is most easily taken for. Two ideas that name each other, or one that names the other, are put in the same edit, up to three, so that neither answer covers the other. An idea like no other fills a place that is left.

**What is held while they learn.** Besides answers about other things, the lesson's own right answers are held: for ideas that already had their stories, the stories and plain questions they get right; for ideas still waiting, what the model already says right about them in its own words, read once a lesson. So a new idea does not answer for an older one.

The stories are taught and never asked in an exam. The page shows "Learned N of M little stories" with the weights and blocks. On the model this was built for, the step takes about ten minutes for three ideas.

### 26.3 After a missed exam question

`echo.py`, settings `echo` (on), `echo_words` (1), `echo_story` (`short`). A missed exam question is repaired as before. Once it is right, three things happen before the next exam:

1. The teacher writes new wordings of the same question. The model must get `echo_words` of them right by itself, with no edit in between. A missed one is repaired and another follows, until enough have passed, or 8 wordings or 8 minutes are used.
2. The same answer is asked once more at the end of a little story written for it. A miss there is repaired, and a second story is asked.
3. Only then does the next exam start, on questions the model has never seen.

The page lists, for each missed exam question, what it was given after its repair and how it answered.

### 26.4 Grading

`agents.py`, `reading.py`, `chapter.py`.

- **The standard is a second or third grader.** The learner has under a billion parameters, so the grader judges like a kind teacher of a small child: loose, simple or slightly clumsy words that such a teacher would accept are right. It is never held to a textbook.
- **The kindest reading comes first.** For a reply it would not call right, the grader writes `kindest`: in under twelve words, the kindest fair way to take what the reply says. If, taken that way, the reply answers the question and is true (`kindest_passes`), it is right. Naming a different thing, or saying something untrue, never passes.
- **Every repair has a reason.** For anything but a plain "right", `why` is one plain sentence of under twenty words: what is wrong, and why a second grader's teacher would still have it changed. A reply the grader can give no reason against is right. The reason and the kindest reading are kept in the record (`whys`, `kindest`) and shown beside the repair on the page, under "Why". A reply that does not give what the question asks for stays wrong whatever its reading.
- **A fuller right answer is right.** A reply that says more than was asked, and is true, is never repaired for its length. A whole list is as right as a range.
- **A false detail beside a right answer.** The reply is graded right, and the grader names the detail in `side`. Only that detail gets a small repair of its own (at most 512 weights and 120 seconds), or none.
- **A repair changes only the wrong words.** For a reply that is partly right, the grader copies the model's own reply with only the wrong words changed. The repair aims at that version, often one word in the middle of a sentence.
- **New words are read before they count.** When an old answer comes back in words that differ from the ones first graded, the reviewer reads it. A right one counts as held and is listed on the page under "Right in new words", with what it said before and now. One that nobody could read is "not graded yet", never wrong. The same holds in exams, in the check of old answers and in the check of the finished file (26.8).

### 26.5 Shorter questions for an old answer that stays out

`one.py: step_down`. An old answer that moved and is still out after its tries is treated like a missed question, once in a round: it is asked again, goes to shorter questions of its idea (section 9), and works back up to itself. If it is still not right it is asked again before the exam.

### 26.6 The Answers switch has two choices

The page offers Short and Long. Either can be chosen while a lesson works: the question in progress finishes first, and the next one follows the new choice. `both` (Short, then Long, section 25) is still accepted, so a lesson started with it in version 10's way still opens and resumes.

### 26.7 Answer paths, and a second helper

- **Answer paths** (`path_store.py`, setting `paths`, on). At every fix the path of each answer word through the blocks is saved, before and after, in the run's folder. 26.1 reads them. `ART_PATHS=0` turns it off for the whole site; `ART_PATHS_MAX_MB` and `ART_PATHS_FREE_GB` bound the disk it may use.
- **A declined request goes to another helper** (`fair.py: ask_any`). If the helper asked to check a question declines or fails, the next available helper is asked, so no question goes unchecked because one helper said no.

### 26.8 The finished file, read by the reviewer

`filecheck.py`, `worker.py`. When a lesson ends, the file that will be downloaded is loaded alone in a clean process and asked every protected answer once more. It also compares weights: what the file answers with must be exactly what the lesson saved, and everything the lesson did not teach must be exactly the original. Answers it gives in new words go to the reviewer before they count (26.4).

### 26.9 Two options that start off

- **Exams in memory** (`exam_in_ram`). Each exam is sat on the weights in memory right after they are saved. An exam that reaches the pass mark, and the end of the lesson, are sat once more by the saved file in a clean process, and only that counts.
- **Prove each idea twice** (`prove`, 1 to 3). After a repair an idea must get that many never-seen wordings right in a row, by itself, before the lesson moves on.

### 26.10 What a version 11 lesson looks like, in order

1. Load, fixed questions, wordings written and reviewed (sections 3 to 6).
2. Little stories for the first ideas, one edit (26.2).
3. Every question, one at a time; a miss is repaired when met; a moved old answer gets its one shot (26.1).
4. Sealed exam on never-seen questions, in a clean process (section 14).
5. Each missed exam question: repair, a new wording right by itself, a little story (26.3).
6. A new exam. The lesson finishes when an exam reaches the finish mark (section 14.4), 100% unless set lower.
7. The finished file is checked alone (26.8).
