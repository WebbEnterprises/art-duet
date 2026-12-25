# The two views

## The admin view: the trainer

Address: `/duet-trainer-v10/`. Version 9 stays at `/duet-trainer-v9/`, and a link on the page opens it. It is behind the sign-in, and so is the app page at `/app`.

**Start a lesson.** Two boxes at the top are all a first lesson needs: the model and the chapter. Beside them:

- **Answers: Short, Long, or Short, then Long.** Short teaches the name of an idea. Long teaches it to explain
  the idea in a sentence or two. Short, then Long teaches the name first and then the explanation built on it,
  with both in the same exam. The choice can be changed while a lesson works, from the next question on.
- **Repairs: Strategic or Grouped.** Strategic fixes one question at a time. Grouped may fix several wordings of
  one idea with one edit.
- **Check general knowledge first.** Asks everyday questions before the lesson, so the trainer can see that they
  still hold afterwards.

**Choose agents, chapters and limits** opens the rest: more than one chapter and their order, which agent does
which helper job, **Short lesson** (three ideas the model misses, then a sealed exam), **Pre-run test
questions**, **Deep training**, **Caching**, a name for the lesson and the finer settings.

**While a lesson runs** the page shows each question with the model's reply, the first wrong word, the block
being tried and the size of the edit, how many earlier answers are held, the exams and their scores, and a clock
on every step. Stop keeps what was learned so far. Carry on and Resume go on from the last save.

**When it ends** you can download the taught model and the report. A passed lesson's model is listed under the
models, so the next lesson can start from it.

**Admin: helper calls** counts every call to a helper by kind and lets you set a limit for one lesson.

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
