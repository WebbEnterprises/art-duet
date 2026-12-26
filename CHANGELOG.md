# What's new in ART · Duet

Every change to this repository, newest first, in plain words. Each entry says what was added, what changed,
and which files hold the detail.

A new trainer version arrives as its own folder beside the earlier ones (`docs/ADDING-A-TRAINER-VERSION.md`),
so an older version keeps working as it did. Each one gets an entry here.

## December 26, 2026: Duet Trainer version 11

Version 11 is now the newest trainer. Versions 10 and 9 stay beside it, each with its own page and its own
lessons. A version 11 lesson can start from a model that version 10 or 9 taught.

Added in version 11:

- **One shot for a moved answer.** After a kept edit, an old answer that moved gets one small push back the way
  it came, in the block of the edit that moved it, from what that block added then minus what it adds now. The
  push is then halved for as long as the answer holds, down to 8 weights. `docs/METHOD.md`, section 22.
- **Little stories first.** Before its first question, each idea is learned from about 16 little stories in one
  edit of about 12,300 weights over three blocks, so the model knows the idea in a scene it was never taught.
  The stories are never asked in an exam. `docs/METHOD.md`, section 23.
- **After a missed exam question: a new wording, then a little story.** Once the miss is fixed, the model must
  get a new wording of it right by itself, and then the same answer at the end of a little story, before the
  next exam starts.
- **A fuller right answer is right, and a repair changes only the wrong words.** A true reply that says more
  than was asked is never repaired for its length. For a partly right reply the grader writes the model's own
  reply with only the wrong words changed, and the repair aims at that.
- **New words are read before they count.** An old answer that comes back right in other words is read by the
  reviewer and counts as held. The page lists these under "Right in new words".
- **The reviewer says what is wrong and why.** Every reply that goes to repair comes with one plain sentence
  from the grader: what is wrong, and why a second grader's teacher would still have it changed. The grader
  first writes the kindest fair way to take the reply. When that reading answers the question and is true, the
  reply is right, and so is a reply it can give no reason against. The reason is kept in the lesson's record and
  shown beside the repair on the page, under "Why". `docs/PROCESS.md`, section 26.4.
- **Ideas that are easily mixed up learn their stories together.** Up to three ideas share a story edit, and
  ideas that name each other as the wrong answer are put in the same one, so that neither covers the other.
  While they learn, what the lesson's other ideas already get right is held. `docs/METHOD.md`, section 23.
- **Shorter questions for an old answer that stays out.** It is treated like a missed question: shorter
  questions of its idea, then back up to itself.
- **Short or Long, changed while a lesson works.** The page's Answers switch has two choices, and either can be
  picked mid-lesson. The question in progress finishes first.
- **A declined request goes to another helper**, so no question goes unchecked because one helper said no.
- **Two options that start off:** exams sat in memory and proved by the saved file, and proving each idea on
  two or three never-seen wordings in a row.
- **A small push at the first wrong word, in the folder and switched off.** For an old answer that moved:
  `nudge.py` works at the one word where the answer leaves its own right path, 8 weights first. It has a time
  limit and its own test. No lesson uses it yet and the page has no switch for it. `docs/METHOD.md`, section 24.
- **Its own tests.** 39 test files, `tests/test_duet11_*.py`.
- **The 57 chapters**, in version 11's own folder.

Added to version 10, which is now as it runs on thecrow.ai (version 11 has these too):

- **The finish mark.** A lesson finishes when an exam reaches the mark set under Admin: 100, 95, 90, 85 or 80%.
  It starts at 100%, so a lesson goes on until an exam has every question right or its rounds are used up. An
  exam still passes at 90%.
- **The finished file is checked alone.** The file that will be downloaded is loaded in a clean process and
  asked every protected answer once more, and its weights are compared with the original and with what the
  lesson saved.
- **Answer paths are kept.** The path of each answer word through the blocks is saved at every fix.
- **Long exam questions are tried with the facts in front of the model first**, so a question beyond its reach
  is set aside before any repair.
- **A miss read beside other questions is asked once more alone**, and that reply is the one that counts.
- **A lesson saves and pauses before memory runs out.**
- Two options that start off in version 10: little stories, and a targeted check of old answers.
- Seven more test files, 31 in all.

Changed:

- The watch page counts a Short, then Long lesson as one with long questions, always shows its menu, and links
  to this repository.
- The guides describe version 11: `docs/PROCESS.md` section 26, `docs/METHOD.md` sections 22 and 23, the page
  tour, the front page's lesson steps and the settings table.
- The practice lesson that needs no keys runs version 11. Its stand-in helper now answers the story requests,
  and the driver has `--finish` to choose the finish mark and `--set name=value` for any other setting.

Version 9 is unchanged.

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
