# Helper prompts

What each helper of the original loop and of "From files" is told. `art_server/roles.py` reads them from this
folder. The trainer in `art_server/duet_trainer_v11/` carries its own prompts in `agents.py`, `stories.py` and `echo.py`.

| File | Used by |
|---|---|
| `common.md` | Every helper of the original loop: the rules of the method and what a chapter holds. |
| `builder.md` | Builds a chapter from a topic. |
| `lesson_writer.md` | Writes the wordings a round is taught with. |
| `sealed_writer.md` | Writes sealed questions the model has never seen. |
| `grader.md` | Grades by meaning: a reply that means the right answer is right. |
| `overseer.md` | Reviews each round and decides what the next one needs. |
| `sources_common.md` | Every helper of "From files": how your own material becomes chapters. |
| `source_proposer.md` | Reads one piece of your material and proposes ideas, each with an exact quote. |
| `source_accuracy.md` | Checks each proposed statement against the material. |
| `source_improvement.md` | Judges a statement as teaching material: short, one fact, the right level. |
| `source_decider.md` | Picks or merges competing versions, or keeps none. |

You can change the wording of any of them; they are read when a run starts.
