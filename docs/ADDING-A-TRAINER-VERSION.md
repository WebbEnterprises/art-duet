# Adding a trainer version

The site finds its trainers by folder name. Every folder `art_server/duet_trainer_v<number>/` is loaded at
start: its page and API go behind the sign-in, its link appears on the app page and on the home page (the
newest one), the queue runs its lessons, and the watch page shows them.

So a later trainer drops in as one folder. Versions 10 and 11 came in this way, beside version 9. For version 11:

1. Copy the folder to `art_server/duet_trainer_v11/`.
2. Copy its tests (`tests/test_duet11_*.py`) if it has any.
3. Restart the site.

Nothing else is edited. Earlier versions stay beside it with their own pages and their own lessons.

## What a trainer folder must hold

| File | What the site uses |
|---|---|
| `__init__.py` | `VERSION` (a number), `ENGINE` (the folder's own name, like `"duet_trainer_v11"`), `TITLE` (shown on links), `PATH` (like `"/duet-trainer-v11/"`), `TAUGHT_BY` (the engines whose taught models a lesson here may start from). |
| `routes.py` | `register(router, load_data)`: adds the page at `PATH` and the API under `/api/duet-trainer-v11`. |
| `worker.py` | Runs one lesson: `python -m art_server.duet_trainer_v11.worker <run folder>`. The queue starts it. |
| `ui/` | The page's own `index.html`, `app.js`, `style.css`. |
| `chapters/` | Optional: chapter files the trainer brings along. |

A lesson's record (`runs/<id>/run.json`) names its engine, and the queue uses that name to find the worker.
The places in the core that do this are short: the loader near the end of `art_server/web.py`, the engine check
in `art_server/runs.py: new_run`, and `art_server/jobs.py: tick`.

## Making a new version from the newest one

Copy `art_server/duet_trainer_v11/` to the new name, then change `VERSION`, `ENGINE`, `TITLE` and `PATH` in
`__init__.py`, add the old engine to `TAUGHT_BY`, and change the settings file names at the top of `routes.py`
and the API address in `ui/app.js`. `tests/test_duet11_page.py` shows the checks a version's page should pass.

## What the watch page shows

Lessons of trainer version 8 or later, of the public kind, as `art_server/watch/routes.py` lists them. A new
version needs no change there as long as it writes the same files into its run folder (`docs/PROCESS.md`,
section 21).
