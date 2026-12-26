# ART · Duet

**By The Crow AI. A WEBB Enterprises offering to open source AI. December 25, 2026, Christmas Day.**

ART · Duet teaches a small language model new things on an ordinary CPU. There is no GPU and no fine-tuning run.
When the model gets a question wrong, ART changes a handful of its weights so that its own answer comes out right,
checks that everything it already knew still holds, and then proves the lesson on questions the model has never seen.

**Watch it learn.** A live lesson, or a replay of a finished one, is public at https://thecrow.ai/watch/

## What ART is

ART stands for activation rehabilitation training.

There are two usual ways to give a language model something new. You can put it in the prompt, where it has to be
read again in every conversation and is gone when the conversation ends. Or you can retrain the model, which moves
millions of weights at once and needs a GPU.

ART is a third way. Its unit of learning is one question the model gets wrong:

1. **Ask.** The model answers in its own words, with no hints.
2. **Find the first wrong word.** A helper AI reads the answer for its meaning, marks where it turns away from
   the right one and says in one plain sentence what is wrong.
3. **Measure.** At that word, ART reads the lead: how far the right word is ahead of, or behind, the strongest
   other word.
4. **Edit.** ART finds the few weights that raise that lead, in the block of the model the evidence points to, and
   changes only those. An edit for a short answer starts at 8 weights and widens only when a smaller one can't
   give the whole right answer. For a brand-new fact the model is told the answer once, and the path its own activations take then
   becomes the target of the edit.
5. **Hold.** Every earlier right answer is asked again. One that moved gets a tiny edit of its own, and the new
   answer is checked once more.

What comes out is an ordinary model folder. Nothing is attached to it: no adapter, no hidden prompt, no lookup
table. The new knowledge is in the weights, so it is there in every answer.

## Why it matters

- **It runs where people are.** A CPU, 16 GB of memory and a model under a billion weights are enough. A lesson
  takes minutes.
- **The changes are tiny and you can see every one.** The trainer shows each question, each repair, the block it
  chose and how many weights it changed.
- **Old knowledge is kept by checking it, not by freezing it.** The rule of the method is to protect the meaning,
  not the individual weights. An old answer that moves after new learning is not damage. It shows a place that
  needs a small adjustment, and it gets one. An edit is never undone or made bigger because an old answer moved.
- **A lesson is proved, not assumed.** It ends on a sealed exam of new questions, sat from the saved weights alone,
  with the untouched model sitting the same exam first.

## What it has shown

These numbers are from the project's published paper (linked below). They were measured on Qwen3.5-0.8B, which has
873 million weights (752 million of them in the language part, the part this trainer loads and edits), on CPU only, with version 8 of this trainer:

| Lesson | Result |
|---|---|
| Economics, three ideas | 23 minutes. 84 of 84 lesson questions right, 202 of 202 earlier answers held, 6,924 weights changed. That is about 8 weights in every million. |
| The same lesson, 44 questions the model had never seen | The taught model got 41 right. The untouched model got 8. |
| Geography, 35 questions the model had never seen | The taught model got 29 right. The untouched model got 1. |

## How a lesson works

1. **Choose a model and a chapter.** A chapter is a small text file with a few ideas, each with true statements
   and questions. 57 chapters come with the package, and you can write your own.
2. **Write the wordings.** Helper AIs write more ways to ask about each idea. Every question is checked as fair
   for a model of this size, and some are kept back so the model can be asked in words it was never taught.
3. **Little stories first.** Before its first question, each idea is learned from about 16 little stories in one
   edit, so the model knows the idea in a scene it was never taught. The stories are never asked in an exam.
4. **Ask every question, one at a time.** A right answer joins the protected answers. A miss is repaired at once,
   before the next question is asked.
5. **Repair.** The smallest edit that gives the right answer is found and kept. If two tries don't get it, the
   same idea is asked in shorter questions, each repaired in turn, and then the first question is asked again.
6. **Adjust what moved.** After each kept edit the earlier answers are checked. One that moved gets one small push
   back the way it came, in the block of the edit that moved it.
7. **Sit a sealed exam.** New questions are written that match nothing taught or asked before. The saved model is
   loaded in a clean process and sits them, and every protected answer is checked again.
8. **Pass, then finish.** The exam is passed with at least 9 in 10 right on 10 or more questions and no
   earlier answer lost on the reload. Every missed question is repaired, and must then come right by itself in a new
   wording and at the end of a little story. A new exam follows, until one reaches the finish mark: every
   question right, unless you set it lower.

Every step is written out with its math and its place in the code in `docs/PROCESS.md` and `docs/METHOD.md`.

## Recreating the dream state

A sleeping brain replays the day and settles it into long-term memory, a little at a time, so that new learning
does not disturb what was already there.

A language model has both kinds of memory and lacks the step between them. What it meets during the day lives in
its context. What it knows lives in its weights. Nothing carries the first into the second, so tomorrow it has to
be told again.

ART was made to be that step. By day, what the model should keep is written down as lessons, and a wrong answer
can be corrected at once with a temporary push that lives only in memory. At rest, ART takes each approved lesson
and works it into the weights, one question at a time, until every question is right and every earlier answer
holds. In the morning the saved model is loaded fresh and asked in new words.

The Crow's line for the aim is: "Yesterday's experience becomes part of the geometry that generates tomorrow's
thought."

This is a claim about what the model can do, not about what it feels. Nobody needs the machine to say it dreamed.
What matters is that it wakes up knowing what it was taught, with no prompt to remind it.

This package is the engine of the dream step: the trainer that turns a lesson into weights and proves that it
held. The day journal and the automatic nightly run that the paper describes are not part of this release.

The whole idea, with the math and the measurements, is in the paper *The dream step: consolidating a day's
experience into model weights with ART*: https://thecrow.ai/art/dream-step/

## What is in the package

The whole program is here, ready to run on your own machine or on a host:

| Part | What it is | Where |
|---|---|---|
| The trainer (admin view) | Behind a sign-in. Pick a model and a chapter, start a lesson, follow every question and repair, download the taught model. | `/duet-trainer-v11/`, code in `art_server/duet_trainer_v11/`. Versions 10 and 9 stay beside it at `/duet-trainer-v10/` and `/duet-trainer-v9/` |
| Watch it learn (front end view) | Public and view only. Shows the lesson that is running as a live map, or replays a finished one. | `/watch/`, code in `art_server/watch/` |
| The site core | Sign-in, models, helper keys and agents, training data, and the queue that runs each lesson as its own process. | `art_server/` |
| The method, written out | The math of every edit and the order of every step, with the place in the code for each. | `docs/METHOD.md`, `docs/PROCESS.md` |
| 57 ready chapters | Small school-subject lessons with sealed exam questions, so a first lesson needs no writing. | `art_server/duet_trainer_v11/chapters/` |

The model is not in the package. The lessons were built and tested on **Qwen/Qwen3.5-0.8B**, which you download
from Hugging Face in one step (`docs/MODEL.md`).

## Quick start on your own computer

You need Python 3.11 or newer (3.13 is what it was built on), about 16 GB of memory, 20 GB of free disk and a
few CPU cores. No GPU is used. Linux and macOS work as written; on Windows use WSL.

```bash
git clone https://github.com/WebbEnterprises/art-duet.git && cd art-duet      # or: unzip art-duet-*.zip && cd art-duet
python3 -m venv .venv && . .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu      # the CPU build of PyTorch
# if that address can't be reached, plain "pip install torch" works too (larger: about 6 GB installed on Linux)
pip install -r requirements.txt

cp env.example .env            # then open .env and put in your own password and secret
set -a; . ./.env; set +a
python tools/fetch_model.py    # Qwen/Qwen3.5-0.8B from Hugging Face, about 2 GB
bash start.sh                  # for your own computer only, start it with: HOST=127.0.0.1 bash start.sh
```

This release was tested on Python 3.13 with torch 2.16.0, transformers 5.27.1, huggingface_hub 2.8.0 and
fastapi 0.168.4. Newer versions should work; if one doesn't, install these.

Open http://127.0.0.1:8000. The home page has two doors:

1. **Watch it learn** opens the public page. Before your first lesson it replays a sample.
2. **Trainer** asks for the password you set, then opens the trainer.

Before a real lesson, give the helpers a key: sign in, open `/app`, choose **Keys**, and paste a key from
Anthropic, OpenAI or xAI. One key is enough. `docs/HELPERS-AND-KEYS.md` has the details.

Then on the trainer page choose the model and a chapter (Water is a good first one), leave **Short lesson** on,
and press the **Teach** button under them. Open `/watch/` in a second window to see the same lesson from the public side.

## Try the whole path with no key

`tools/` holds a stand-in for the helpers that answers by fixed rules, and a driver that starts one short lesson
and prints the result. It is for proving that an install works end to end; a real lesson should use real
helpers. See `docs/TRY-IT-WITHOUT-KEYS.md`.

## Put it on a host

`Dockerfile` and `render.yaml` are ready. `docs/DEPLOY.md` walks through Docker on any machine and a Render
blueprint, with the disk, the password, the secret and the helper keys.

## What to read

| File | For |
|---|---|
| `docs/DEPLOY.md` | Running it: your computer, Docker, Render. Every setting. |
| `docs/MODEL.md` | Getting the model from Hugging Face, and using another model. |
| `docs/HELPERS-AND-KEYS.md` | The five helper jobs, where keys go, how they are kept. |
| `docs/TWO-VIEWS.md` | A tour of the trainer page and the watch page. |
| `docs/METHOD.md` | The math: the edit, the cap, choosing the block, adjusting moved answers, the group lesson. |
| `docs/PROCESS.md` | A lesson from start to end: chapters, repairs, exams, the pass rule, saving, the files a run writes. |
| `docs/TRY-IT-WITHOUT-KEYS.md` | The stand-in helper and the one-command short lesson. |
| `docs/ADDING-A-TRAINER-VERSION.md` | How a later trainer (V12 and on) drops in as one folder. |
| `docs/WHATS-INSIDE.md` | Every folder, what was left out of this release, and how the package was checked. |
| `CHANGELOG.md` | What's new: each version and what it added, newest first. |

## Tests

Each test file runs on its own: `python tests/test_watch.py`, `python tests/test_duet11_trainer.py`, and so on.
A few run the real model (`tests/test_duet11_way_back.py` is one) and read its folder from `ART_TEST_MODEL` (by
default the downloaded base model in your data folder); without a model there they skip. The others need no model; the trainer tests (`tests/test_duet11_trainer.py` and the same file for versions 10 and 9) want 4 GB of free disk. The self-tests of the tools need nothing but Python:
`python tools/selftest_standin.py` and `python tools/selftest_quick_lesson.py`.

## Safety notes for whoever runs it

- Choose your own `ART_PASSWORD` and `ART_SECRET`. Nothing in this package holds a password, a key or a token.
- Helper keys you save on the Keys page are stored encrypted on your server's disk and are never shown again.
- The watch page is public by design. It can't start, stop or change a lesson, and it shows only lessons of the
  public kind. Set `ART_WATCH=off` to show only the bundled sample.
- A lesson never writes over the model you picked. The taught model is saved as a new copy in the lesson's folder.

## License

Apache License 2.0. You may use, change, share and sell this software, as long as you keep the license and
the `NOTICE` file with it and say what you changed. The full terms are in `LICENSE`. The model you download is
under its own license (Apache-2.0 at the time of this release, shown on its Hugging Face page).

## Contributing

Changes are welcome. `CONTRIBUTING.md` says how to propose one and which tests to run first.
