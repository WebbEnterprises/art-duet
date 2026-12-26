# The two views

## The admin view: the trainer

Address: `/duet-trainer-v11/`. Versions 10 and 9 stay at `/duet-trainer-v10/` and `/duet-trainer-v9/`; a link on each page opens the one before it. It is behind the sign-in, and so is the app page at `/app`.

**Start a lesson.** Two boxes at the top are all a first lesson needs: the model and the chapter. Beside them:

- **Answers: Short or Long.** Short teaches the name of an idea. Long teaches it to explain the idea in a
  sentence or two. The choice can be changed while a lesson works, either way: the question in progress finishes
  first, and the next one follows the new choice. (Version 10's page also has Short, then Long, which teaches the
  name first and then the explanation built on it.)
- **Repairs: Strategic or Grouped.** Strategic fixes one question at a time. Grouped may fix several wordings of
  one idea with one edit.
- **Check general knowledge first.** Asks everyday questions before the lesson, so the trainer can see that they
  still hold afterwards.

**Choose agents, chapters and limits** opens the rest: more than one chapter and their order, which agent does
which helper job, **Short lesson** (three ideas the model misses, then a sealed exam), **Pre-run test
questions**, **Deep training**, **Little stories first** (on: each idea is learned from about 16 little stories
before its first question), **Answer paths** (on: keeps each answer word's path through the blocks at every fix),
**Exams in memory** and **Prove each idea twice** (both off), **Caching**, a name for the lesson and the finer
settings. Under More settings are the two steps that follow a missed exam question once it is fixed: how many new
wordings it must get right by itself (1 to 3), and the little story it is asked at the end of (one scene, or
three or four sentences).

**While a lesson runs** the page shows each question with the model's reply, the first wrong word, the block
being tried and the size of the edit, how many earlier answers are held, the exams and their scores, and a clock
on every step. It also shows what each missed exam question was given after its repair, and under "Right in new
words" the old answers that came back right in other words, with what each said before and now. Stop keeps what was learned so far. Carry on and Resume go on from the last save.

**When it ends** you can download the taught model and the report. A passed lesson's model is listed under the
models, so the next lesson can start from it.

**Admin: finish mark and helper calls.** The finish mark is what an exam must reach for a lesson to finish:
100, 95, 90, 85 or 80%. It starts at 100%, so a lesson goes on until an exam has every question right or its
rounds are used up. Below it, the box counts every call to a helper by kind and lets you set a limit for one lesson.

**The app page (`/app`)** holds what the trainer builds on: Models (upload, or download from Hugging Face),
Keys, Agents, Training data (the bundled chapters and your own), From files (turn your own documents into
chapters with the helpers), and the original run pages.

## The front end view: Watch it learn

Address: `/watch/`. No sign-in. It is made to be shown to anyone.

- While a lesson of the public kind is running, the page shows it live. Otherwise it replays the newest finished
  lesson, and a list offers the last finished ones. Before the first lesson it replays a bundled sample.
- **The map.** The learner is the light in the middle with its helpers circling it. Every dot is a question:
  red is wrong, yellow is being fixed, green is right. A line joins two right answers on the same idea. You can
  turn the map and tap a dot to see that question's history.
- **Inside the learner.** The 24 blocks, which one is being tried, and how many weights have changed. The block
  numbers and counts are real; where the sparks sit is a drawing.
- **Exams.** Each exam's score on questions the model has never seen.
- **The "i" button** explains what the viewer is watching, in plain words.

What it can't do: every address of the page answers GET only and reads files a lesson has already written.
Nothing a visitor sends is used except which finished lesson to replay, and that is only compared with the list
the page itself gave out. There is no way to start, pause, stop or change a lesson from it. The code and the
full list of its addresses are in `art_server/watch/routes.py`.

`ART_WATCH=off` shows only the sample. `ART_WATCH=library` shows only lessons taught from the chapters that
come with the trainer, which keeps lessons on your own material off the public page.
