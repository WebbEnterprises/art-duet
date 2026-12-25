# Running it

Three ways, from simplest to hosted. All three run the same thing: one web process that serves the pages, and a
queue inside it that starts each lesson as its own process.

What the machine needs: 4 CPU cores and 16 GB of memory for the 0.8B model (a lesson peaks near 10 GB), and
20 GB of disk or more: the packages take 1 to 6 GB (the plain "pip install torch" is the large one), the model
is about 2 GB, and every lesson keeps its saves and its taught model, about 3.5 GB each. No GPU.

## 1. Your own computer

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
# if that address can't be reached, plain "pip install torch" works too (a larger download)
pip install -r requirements.txt
cp env.example .env        # put in your own ART_PASSWORD and ART_SECRET
set -a; . ./.env; set +a
python tools/fetch_model.py
HOST=127.0.0.1 bash start.sh   # http://127.0.0.1:8000, this computer only. On a server, leave HOST out.
```

`start.sh` refuses to start without a password and a secret, so a copy can't come up open by accident.
On plain http (your own computer) keep `ART_INSECURE_COOKIE=1`, or the browser won't keep the sign-in.

## 2. Docker, on any machine

```bash
docker build -t art-duet .
docker run -d --name crow -p 8000:8000 \
  -e PORT=8000 \
  -e ART_PASSWORD='PUT-YOUR-OWN-PASSWORD-HERE' \
  -e ART_SECRET='PUT-A-LONG-RANDOM-VALUE-HERE' \
  -e ART_RESIDENT_ORIGIN='https://your-address.example' \
  -v crow-data:/var/data \
  art-duet
```

The volume holds everything that must outlive the container: models, saved keys, chapters and lessons.
Put the site behind https (a reverse proxy or your host's own) before you give anyone the address, and leave
`ART_INSECURE_COOKIE` unset there.

## 3. Render

`render.yaml` is a blueprint for one web service with a disk.

1. Put this folder in a Git repository of your own (private is fine) and push it.
2. In Render choose **New**, then **Blueprint**, and pick the repository.
3. When it asks for `ART_RESIDENT_ORIGIN`, give the address the service will have, for example
   `https://art-duet.onrender.com` (or your own domain), with no slash at the end.
4. Render makes `ART_PASSWORD` and `ART_SECRET` for you. Read the password under **Environment**, or replace
   it with your own.
5. After the first deploy, open the site, sign in, download the model on the Models page and add a helper key
   on the Keys page.

The plan in the file has 4 CPUs and 16 GB. A smaller one will run out of memory during a lesson. Each deploy
restarts the service; a lesson that was running goes back in line and carries on from its last save, so the
best time to deploy is when no lesson is running. Any other host that runs a Dockerfile with a disk works the
same way: set the same variables and mount the disk at `/var/data`.

## Every setting

| Variable | Needed | What it does |
|---|---|---|
| `ART_PASSWORD` | yes | The password for the sign-in. Without it the site stays closed: every page only says that the server is installed. |
| `ART_SECRET` | yes | A long random value. Signs the sign-in cookie and locks the helper keys saved on the Keys page. If you change it, saved keys have to be entered again. |
| `ART_RESIDENT_ORIGIN` | recommended | The site's own address, like `https://your-address.example`. The trainer only starts, stops or changes a lesson for a request that comes from its own pages. Current browsers prove that by themselves; this setting covers older browsers and the command-line driver in `tools/`. |
| `ART_DATA_DIR` | no | Where models, chapters, keys and lessons live. `./art-data` unless set; `/var/data` in the Dockerfile. |
| `ART_INSECURE_COOKIE` | only on http | `1` lets the browser keep the sign-in over plain http. Never set it on a public address. |
| `ART_WORKERS` | no | Lessons at once. 1 unless set; each lesson needs its own 10 GB or so. |
| `ART_RUN_WORKERS` | no | `0` switches the queue off in this process (pages only). |
| `ART_BASE_PATH` | no | Serve the whole site under a path, like `/art`. |
| `ART_WATCH` | no | `off`: the watch page shows only its bundled sample. `library`: only lessons taught from the chapters that come with the trainer. Unset: any lesson of the public kind. |
| `ART_DUET_CHAPTERS` | no | `0` keeps the 57 bundled chapters off the Training data page. |
| `HF_TOKEN` | no | Only for models that ask for a token on Hugging Face. |
| `ART_LLAMACPP_DIR` | no | Folder of a llama.cpp checkout, for the optional GGUF of a taught model. |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `XAI_API_KEY` | no | A helper key from the environment, used when none is saved on the Keys page. |
| `ART_ROLE_<ROLE>_PROVIDER`, `_BASE_URL`, `_MODEL`, `_API_KEY` | no | Point one helper job at any service that speaks the OpenAI chat API. See `docs/HELPERS-AND-KEYS.md`. |
| `PORT`, `HOST` | no | Where `start.sh` listens: port 8000 and every address unless set. |

## The data folder

```
art-data/
  models/<name>/            a model's Hugging Face folder
  training-data/            chapter files, the bundled ones and your own
  runs/<lesson id>/         one lesson: its record, saves, log, report and the taught model
  keys.enc, keys_meta.json  helper keys (encrypted) and when each was saved
  agents.json               the agents made from them
```

Back this folder up if the lessons matter to you. Nothing else on the machine holds state.

## If something doesn't work

- **The sign-in page comes back after the right password.** On http, set `ART_INSECURE_COOKIE=1`.
- **"Open Duet Trainer on this site to do that."** The request didn't come from the site's own page. Set
  `ART_RESIDENT_ORIGIN` to the exact address in the browser's bar, with no slash at the end.
- **A lesson stays at "waiting for a worker".** Another lesson is running (`ART_WORKERS` is 1), or the queue is
  off (`ART_RUN_WORKERS=0`).
- **"The lesson ended unexpectedly."** Press Carry on. The reason is in `runs/<id>/worker.out` and `log.txt`;
  the usual one is not enough memory.
- **No helper is ready.** Add a key on the Keys page, then look at the Agents page.
- **Warnings in `runs/<id>/worker.out`.** Lines that say a part "is falling back to its reference PyTorch
  implementation", or that `past_key_values` is deprecated, are expected on CPU and harm nothing. So is a `UserWarning` from
  `method.py` about converting a tensor with `requires_grad=True` to a scalar.
- **A newer package breaks something.** The tested versions are in README.md, under the quick start.
