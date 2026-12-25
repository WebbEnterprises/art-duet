# ART · Duet

**By The Crow AI. A WEBB Enterprises offering to open source AI. December 25, 2026, Christmas Day.**

ART (activation rehabilitation training) teaches a small language model on an ordinary CPU by changing a few of its
weights at a time. A lesson asks the model short questions, repairs each miss with the smallest edit that gives the
right answer, adjusts any earlier answer that moved, and then proves the result on exam questions the model has
never seen. Helper AIs write the questions, grade the answers by meaning and check each other's work.

This package is the whole program, ready to run on your own machine or on a host:

| Part | What it is | Where |
|---|---|---|
| The trainer (admin view) | Behind a sign-in. Pick a model and a chapter, start a lesson, follow every question and repair, download the taught model. | `/duet-trainer-v9/`, code in `art_server/duet_trainer_v9/` |
| Watch it learn (front end view) | Public and view only. Shows the lesson that is running as a live map, or replays a finished one. | `/watch/`, code in `art_server/watch/` |
| The site core | Sign-in, models, helper keys and agents, training data, and the queue that runs each lesson as its own process. | `art_server/` |
| The method, written out | The math of every edit and the order of every step, with the place in the code for each. | `docs/METHOD.md`, `docs/PROCESS.md` |
| 57 ready chapters | Small school-subject lessons with sealed exam questions, so a first lesson needs no writing. | `art_server/duet_trainer_v9/chapters/` |

The model is not in the package. The lessons were built and tested on **Qwen/Qwen3.5-0.8B**, which you download
from Hugging Face in one step (`docs/MODEL.md`).

## Quick start on your own computer

You need Python 3.11 or newer (3.13 is what it was built on), about 16 GB of memory, 20 GB of free disk and a
few CPU cores. No GPU is used. Linux and macOS work as written; on Windows use WSL.

```bash
unzip art-duet-2026-12-25.zip && cd art-duet
python3 -m venv .venv && . .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu      # the CPU build of PyTorch
# if that address can't be reached, plain "pip install torch" works too (a larger download)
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
| `docs/ADDING-A-TRAINER-VERSION.md` | How a later trainer (V10 and on) drops in as one folder. |
| `docs/WHATS-INSIDE.md` | Every folder, what was left out of this release, and how the package was checked. |

## Tests

Each test file runs on its own: `python tests/test_watch.py`, `python tests/test_duet9_trainer.py`, and so on.
Those that teach a real model read its folder from `ART_TEST_MODEL` (by default the downloaded base model in
your data folder); the others need no model. The self-tests of the tools need nothing but Python:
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
