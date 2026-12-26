"""Duet Trainer: Duet's own ART trainer for The Crow. Stands alone in this folder and plugs into the site's uploaded models,
training data, agents and shared run queue. The method is Duet's ART skill, version 6.3. See README.md."""
VERSION = 11
ENGINE = "duet_trainer_v11"
TAUGHT_BY = (ENGINE, "duet_trainer_v10", "duet_trainer_v9", "duet_trainer_v8", "duet_trainer_v7")   # a lesson here can go on from a model that version 10, 9, 8 or 7 taught. Their own lessons stay with them
TITLE = "Duet Trainer v11"
PATH = "/duet-trainer-v11/"
