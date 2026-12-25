# Contributing to ART · Duet

Thank you for wanting to make this better. This page says how to propose a change and how to check it first.

## How to propose a change

1. Make your own copy (a fork) of the project and a branch for your change.
2. Keep one change to one subject. A small change with a clear reason is the easiest to take in.
3. Run the checks below.
4. Open a pull request. Say what the change does, why, and what you ran to check it. If it changes a
   lesson's result, give the numbers before and after on the same lesson: questions right out of the total,
   old answers held, weights changed and seconds.

Nothing goes into the main branch until a maintainer has read it and the checks pass.

## Checks to run first

```bash
python tools/selftest_standin.py
python tools/selftest_quick_lesson.py
python tests/test_watch.py
python tests/test_duet10_page.py
python tests/test_duet10_trainer.py
python tests/test_duet10_library.py
```

Those need no model. The other files in `tests/` teach a real model, so download it first
(`python tools/fetch_model.py`) and then run each one on its own, for example
`python tests/test_duet10_told.py`. Each file takes from a few seconds to about two minutes on a 4-core CPU.

A change to the method should come with a test that fails without it and passes with it.

## What never goes in

- A password, a key, a token or a filled-in `.env`. Settings in examples stay as placeholders.
- Model weights, in any format. The docs say where to download them.
- Lesson records or data folders from your own runs (`art-data/`).
- Personal details of anyone.

The `.gitignore` here already keeps the usual ones out.

## Adding a trainer version

A later trainer is one new folder beside the others. `docs/ADDING-A-TRAINER-VERSION.md` has the steps. Leave
the earlier versions as they are, so anyone can compare them on the same lesson.

## The method's ground rules

A change to how lessons run should keep to the rules in `docs/METHOD.md` and `docs/PROCESS.md`. The main ones:
an edit is kept as small as it can be; an old answer that moves is adjusted next, and the edit is not thrown
away for it; a miss is repaired when it is met; and a question has to be fair for the size of the model
being taught.

## License of what you send

This project is under the Apache License 2.0. As section 5 of that license says, a contribution you submit
for inclusion is under the same license unless you clearly say otherwise.
