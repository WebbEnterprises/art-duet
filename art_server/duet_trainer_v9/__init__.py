"""Duet Trainer: Duet's own ART trainer for The Crow. Stands alone in this folder and plugs into the site's uploaded models,
training data, agents and shared run queue. The method is Duet's ART skill, version 6.3. See README.md."""
VERSION = 9
ENGINE = "duet_trainer_v9"
TAUGHT_BY = (ENGINE, "duet_trainer_v8", "duet_trainer_v7")   # a lesson here can go on from a model that version 8 or 7 taught. Their own lessons stay with them
TITLE = "Duet Trainer v9"
PATH = "/duet-trainer-v9/"
