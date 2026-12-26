# METHOD: the math of ART

ART (activation rehabilitation training) teaches a small language model by changing a few of its weights directly, on CPU, and then checking that the answers it already gave still hold. This file describes the math as the code does it. The trainer is the module `art_server/duet_trainer_v11/` (page title "Duet Trainer v11"); versions 10 and 9 are beside it. The companion file `PROCESS.md` describes the order of work around the math.

Every constant below is given with the place it lives, written as `file: name`. Paths without a folder are inside `art_server/duet_trainer_v11/`, the newest trainer. Versions 10 and 9 are beside it in `art_server/duet_trainer_v10/` and `art_server/duet_trainer_v9/`; where a later version works differently from the one before, the text says so. The two steps that version 11 adds to the math, one shot for a moved answer and little stories first, are in the last two sections. Formulas are plain text.

Contents

1. What is edited
2. Asking and grading
3. The lead
4. Answer rows and the bank of stored states
5. Fast and exact arithmetic
6. The protected set, the map and the two checks
7. The tiny edit at one block (`Tiny`)
8. Cutting an edit down and refitting it
9. The told path and the right path
10. Choosing the block from evidence
11. The search that keeps an edit (`tiny_edit`)
12. The live nudge
13. Adjusting an old answer that moved
14. Pulling one old answer back
15. The group lesson (Grouped)
16. Strategic and Grouped
17. Long answers
18. Writing into the weights, storage dtype, saving
19. Caching
20. Table of constants
21. Glossary
22. One shot for a moved answer (version 11)
23. Little stories first (version 11)

---

## 1. What is edited

The trainer loads any Hugging Face causal language model in full precision on CPU (`art_server/engine/learner.py: Learner`). The weights are held in 32-bit floats for the math.

- A **block** is one layer of the model's decoder. The list of blocks is found by `Learner._find_layers`. `L.nb` is the number of blocks.
- In each block exactly one matrix may be edited: the output matrix of the block's MLP. It is found by name in `Learner._find_down`, from `learner.py: DOWN_NAMES = ("down_proj", "fc2", "dense_4h_to_h", "w2", "c_proj")`. It must be a plain linear layer. This document calls it the **down matrix** `W` of block `b`. In code it is `L.dp(b).weight`.
- `W` has shape `d_out x d_in` (`L.d_out`, `L.d_in`). In the example model, Qwen3.5-0.8B (nicknamed "Little Quinn"), the size the code takes as its reference is 1,024 by 3,584 (`method.py: Desk.__init__`, the `scale` line).
- At one token position the matrix reads an input vector `x` (length `d_in`) and writes `y = W x` (length `d_out`).

An **edit** is a change to chosen single entries `W[i, j]`. Code stores an entry as one flat index `ix = i * d_in + j`, so `row = ix // d_in` (the output row) and `col = ix % d_in` (the input column).

No other weight of the model is ever changed. The output head, embeddings, attention and all other matrices are read only.

## 2. Asking and grading

### 2.1 The prompt

`learner.py: Learner.encode` builds the prompt:

- The user message is the question plus a suffix. For short answers the suffix is `" Answer in a few words."` (`Learner.__init__`, `suffix`). For long answers see section 17.
- The model's own chat template is used, with the generation prompt added. Thinking is switched off where the template takes `enable_thinking=False`.
- With no chat template the prompt is `"Question: {q}{suffix}\nAnswer:"`.

### 2.2 The reply

Decoding is greedy: at each step the token with the highest score is taken (`learner.py: Learner._gen`, and `voice.py: Voice._gen`, which the trainer puts in its place so the page can show words as they come).

- A reply ends when a stop token is produced. Stop tokens are collected in `Learner._stop_ids` from the tokenizer, the generation config and `learner.py: STOP_TOKENS`.
- A reply that never stops is cut after `maxnew` tokens. For lesson questions that is `method.py: LONGEST = 64` (`Desk.ask`).
- A reply that goes round in circles is cut sooner (`voice.py: looping`): the same group of 1 to 12 tokens repeated `max(3, ceil(6 / group length))` times in a row. One token six times, or any group of two or more tokens three times.
- A reply has three parts in code: `text`, `tokens`, and `stop` (true when it ended by itself).

### 2.3 The answer key

`learner.py: clean` lowercases the text, keeps letters and digits, and drops a leading "the", "a" or "an".

`learner.py: grade(reply, forms, rivals)` gives two marks:

```
has   = an accepted form (or the form plus "s") stands in the reply as whole words
rival = a look-alike answer stands in the reply as whole words
        (a look-alike that is itself part of an accepted form does not count)
neg   = the reply holds one of: not, neither, never, no, except      (learner.py: NEG)
hit   = stop and has and not rival and not neg
exact = stop and the cleaned reply is exactly an accepted form (or the form plus "s")
```

`method.py: score` is stricter and adds a third mark:

```
sure = exact, or (hit and plain(reply))
```

`method.py: plain` asks that the accepted answer stands by itself in the reply. Right after it only a small everyday word may come (`method.py: SMALL`). Right before it only one of those words, or a word of the question. "GDP per capita" is not a plain "GDP".

The answer key can approve a reply. It never turns one down by itself. What it does not approve is read by a helper agent (the grader), by meaning. That process is in `PROCESS.md` and in `reading.py`.

For a long answer the key approves only the very words that were read and approved before (`score`, the `long` branch).

## 3. The lead

The **lead** is the one number every step of the method measures.

Take a question and the reply it should give. Feed the model the prompt followed by the reply's tokens (teacher forcing). At the position where reply token `t` should be produced, every possible next token has a score (a logit). Then

```
lead(t) = logit(right token at t) - logit(strongest other token at t)
```

`method.py: Bank.lead` computes it. Details:

- The stop at the end of the reply is one of the "tokens" and has a lead of its own.
- When the right token is a stop token, any other stop token is not counted as "other". A different way of stopping is not a mistake.
- Asked for `rivals = 2`, it returns the lead over the strongest and over the second strongest other token.
- Logits come from `learner.py: Learner.logits_of`: the head matrix applied to the last state. If the model's config has `final_logit_softcapping`, logits are passed through `tanh(v / cap) * cap`.

The lead of a whole answer is the lead of its weakest token:

```
lead(answer) = min over its tokens t of lead(t)
```

`method.py: Bank.leads` returns this for every answer in a bank. **Above zero in every token means greedy decoding gives exactly this reply.** At or below zero, some other token wins somewhere and the reply changes.

## 4. Answer rows and the bank of stored states

An **answer row** is a dict (`method.py`, module docstring and `row_of`):

- `ids`: the prompt tokens
- `tg`: the reply's tokens followed by one stop token (`L.stop_tok`)
- for grading: `q`, `forms`, `rivals`, `term`, `cid`
- `quiet`: false for a protected answer, true for quiet text (section 6)

The teacher-forced sequence of a row is `ids + tg[:-1]`. Reply token number `c` is read at position `len(ids) - 1 + c`.

A **bank** (`method.py: Bank`) is a set of rows carried through the model in batches:

- Batches hold `bs = 32` rows of about the same length (`Bank._share`). Shorter rows are padded on the right with their last token. Nothing in the model looks ahead, so the padding never reaches a real position.
- The state entering each block listed in `keep` is stored (`Bank._enter`). `Bank.run(n, b)` then starts batch `n` at the nearest stored block at or before `b` and runs only from there to the end, then applies the model's final norm.
- So an edit at block `b` costs a pass through blocks `b` to the last one, not through the whole model.
- `Bank.part(ix)` cuts a smaller bank out of the stored states without running anything.
- `Bank.accept` and `Bank.follow` make the states of an edit that was just checked the stored ones, without a second pass.

## 5. Fast and exact arithmetic

`method.py: Fast` runs the big matrix multiplies in 16-bit floats (`bfloat16`) where this processor does that faster. It is switched on only if a timed trial shows the 16-bit multiply takes less than 0.8 of the 32-bit time (`Fast.__init__`, `s.better`). For models with fewer than 2.5 billion parameters, matrices that are never edited keep a ready 16-bit copy.

The 16-bit pass is a screen. A decision near zero is never taken from it:

- `method.py: Desk._now`: every protected answer whose quick lead is at or below 0.5 is run again in full 32-bit precision, from the edited block on.
- `Tiny.solve` returns `leads(exact=True)`.
- Every test that keeps or rejects an edit asks for `exact=True` at the deciding step (for example `Tiny.cut`, `works`).

`method.py: _no_waste` is a speed fix for models with gated-delta layers, which otherwise pad every short prompt to 64 positions. The math is the same.

## 6. The protected set, the map and the two checks

`method.py: Desk` is the state of one lesson: the model's weights in memory, the protected answers and the quiet text.

### 6.1 Protected answers and quiet text

- A **protected answer** (also "held answer", "old answer", "answer it must keep") is a question together with the reply the model gave when it was right. It is graded at every full check.
- **Quiet text** is other replies that should stay as they are. It steers an edit through the map below, but it is never graded.
- Which questions are in the protected set is decided by the lesson's settings. See `PROCESS.md`.
- `Desk.now[i]` is the current lead of row `i`. `Desk.out` is the set of protected answers known to be wrong now and waiting to be adjusted.
- `Desk.protect(items)` adds answers that were just taught and are right, with the tokens the model gave. `Desk.watch(items)` adds quiet text.

### 6.2 The map of how old answers use a block

For block `b`, `method.py: Desk.map(b)` returns the matrix

```
C_b = sum over all positions p of all old rows of  w(p) * x(p) x(p)^T        (d_in x d_in)
w(p) = 4 at answer positions (from the last prompt token to the end of the reply)
w(p) = 1 at the other prompt positions
```

`x(p)` is the input to block `b`'s down matrix at position `p`. Old rows are the protected answers and the quiet text together.

`C_b[j, j]` says how strongly the old answers use input column `j`. A change `d` to row `i` of `W` moves the old answers' outputs by about `d^T C_b d`. Every solve below minimises that.

Each map is about 50 MB, so only `method.py: MAPS = 8` blocks keep theirs. After an edit at block `b` is kept, maps of later blocks are dropped, because what enters them has changed (`Desk.settle_in`). After 12 new protected answers all maps are rebuilt on next use (`Desk.protect`).

### 6.3 The quick check (between tries)

`method.py: Desk.risky` takes the `k = 40` protected answers with the lowest current lead that are not already in `out`. `Desk.slips(b)` runs only those from block `b` on. Any whose lead is now at or below zero is asked again in full and graded (`Desk._really`, 6.5).

This check is cheap. It is used between tries while an edit is still being shaped. An edit that passes it still gets the full check.

### 6.4 The full check (before anything is kept)

`method.py: Desk.broken(b)`:

1. The lead of every protected answer is computed, from block `b` on.
2. Every lead at or below 0.5 is recomputed exactly (`Desk._now`).
3. Every answer with an exact lead at or below zero is asked again for a whole new reply and graded (6.5).

It returns the answers that are really wrong now. **No edit is kept without the full check** (`method.py: tiny_edit`, comment "nothing is kept without the full check").

### 6.5 When a changed reply still counts

A lead at or below zero only means the reply is no longer word for word the same. `method.py: Desk._really` generates the new reply (up to `max(24, 2 * len(tg))` tokens) and `Desk.held(i, reply)` decides, in this order:

1. If a helper agent has already read these very words for this question, its verdict stands (unless the key calls the reply exact).
2. The very same cleaned text as the stored answer: held.
3. A long answer: held when it stopped and says the same words in the same order with little words aside (`method.py: same_said`, `GLUE`).
4. Otherwise: held when `score` says `sure`; or when it says `hit` and the stored answer itself was not `plain`. A looser answer counts only if it was already that loose when it was first approved.

When an old answer now says something else that is plainly right, its row is updated to the new words so it is not asked again at every check (`Desk.reseat`).

### 6.6 The limit on moved answers

`method.py: TOO_MANY = 15`. An edit whose full check finds more than 15 protected answers newly wrong is too broad. It is never kept. Another size or another block is tried.

## 7. The tiny edit at one block (`Tiny`)

`method.py: Tiny` is one small edit at one block `b`, for a list of rows that must all come out right. Optional `hold` rows are old answers that must keep a floor.

### 7.1 Setup

```
C     = Desk.map(b) / max(1, total number of tokens in all old rows)
ridge = 0.02 * mean of the diagonal of C
snap  = a copy of W before the edit
```

### 7.2 Which weights

One backward pass gives a score to every entry of `W` (`Tiny.__init__`):

```
for each answer token t, with leads m1(t), m2(t) over its two strongest rivals:
    weight(t) = max(0, 1 - m1(t)) + 0.1
S = d/dW of  sum over t of  weight(t) * (m1(t) + m2(t))
score[i, j] = |S[i, j]| / sqrt(C[j, j] + ridge)
order = the entries of W sorted by score, highest first, the first `top` of them
```

`top` is `method.py: SIZES[-1] = 4096` by default. The top of the fraction is how much the entry helps the reply. The bottom is how strongly old answers use the same input column.

An edit of **size** `n` uses the first `n` entries of `order`.

### 7.3 Lines

A **line** describes how the chosen weights move one lead (`Tiny._lines`). For one answer token and one rival it holds:

- `g`: the gradient of that lead with respect to the block's output, at every position of the sequence
- `x`: the block's input at every position
- `m`: the lead now

The first-order effect of a change `d` on that lead is

```
delta lead = sum over positions p and chosen entries (i, j) of  g[p, i] * x[p, j] * d[i, j]  =  a . d
a[(i, j)] = sum over p of g[p, i] * x[p, j]
```

`g` and `x` are kept as two factors, so `a` can be read off for any choice of entries without another pass.

A line is made only for tokens that need attention: lead below `want + slack`. For rows being taught `want = 1`, `slack = 2`. For held rows `want = 0.3`, `slack = 0.7`.

### 7.4 The solve

`Tiny.solve(size, hold, relin=4, cap=WEIGHT_CAP, rivals=2)` finds the change `d` to the chosen entries:

```
minimise    (1/2) d^T Q d
subject to  a_k . d >= c_k     for every line k

taught rows:  c_k = 1   - m_k      (every answer token leads by at least 1)
held rows:    c_k = 0.3 - m_k      (every held token keeps a lead of at least 0.3)
```

`Q` is the map restricted to the chosen entries (`method.py: _Rows`). Two entries in the same output row `i` share `C[j, j']`. Entries in different rows share nothing, so `Q` is solved row by row with Cholesky. `ridge` is added on the diagonal.

Minimising `d^T Q d` means moving the old answers as little as possible. Each constraint says one token must win, or stay winning.

The constrained problem is solved through its dual (`method.py: _least_change`):

```
X = Q^-1 A^T,   H = A X
repeat up to 400 sweeps, one constraint i at a time:
    lambda_i = max(0, lambda_i - r_i / H_ii)        (r is the running residual)
stop when the biggest change in a sweep is under 1e-4
d = X lambda
```

Leads bend as weights move, so the model is read again and the solve repeated, up to `relin = 4` times (3 in block trials). From the second pass on it stops early when the weakest taught lead is at least 0.5 and the weakest held lead is at least 0.15.

### 7.5 The cap

```
|d[i, j]| <= WEIGHT_CAP = 0.08          (method.py: WEIGHT_CAP)
```

No single weight is moved by more than 0.08 from where the edit found it. Inside `Tiny.solve`, up to 8 times: if any entry would go over the cap, that entry is made dearer in `Q` by `ridge * 20 * (|d| / cap)^2` and the problem is solved again. At the end `d` is clamped to `[-cap, cap]`.

The cap spreads the work over more weights, so no old answer that leans on one weight gets a shock.

### 7.6 Putting it in

`Tiny.set(ix, d)` writes `W[ix] = round_w(snap[ix] + d)`. `round_w` rounds to the dtype the model's file stores (section 18). `Tiny.undo` restores `snap`. Every size starts again from `snap`, never from the last try.

### 7.7 Reach

`Tiny.reaches(sizes)` says how far each size could bring the weakest token at the very most, on a straight line:

```
reach(n) = min over lines of  m + cap * sum over the first n entries of |a|
```

A size whose reach is not above zero need not be tried.

### 7.8 Sizes

`method.py: SIZES = (8, 32, 128, 512, 1024, 2048, 4096)`. The per-edit limits are therefore:

| Kind of edit | Smallest | Largest | Where |
|---|---|---|---|
| Tiny edit for a missed question | 8 | 4,096 | `method.py: SIZES` |
| Tiny edit for a long answer | 128 | 4,096 | `method.py: LONG_FROM` |
| Adjusting a moved old answer | 8 | 512 | `method.py: ADJUST` |
| Group lesson, three blocks together | about 10,000 after trimming | set by `family_weights` | section 15 |

## 8. Cutting an edit down and refitting it

An edit that works is usually bigger than it needs to be. `Tiny.cut(hold, least=8)` goes from an edit that works to the smallest one that does:

1. Read the lines once at the working edit (`read`).
2. Keep the half of the entries that matter most. An entry's weight is `|d| * sqrt(C[j, j] + ridge)`.
3. **Refit**: solve the least-change problem again on the entries that are left (`fitted`), with the same cap. The targets come from two points that are known exactly, the lead with no edit `m0` and the lead with the working edit `m`, because a lead bends on the way:

```
push = a . e                                   (what the lines say the working edit did)
gain = m - m0                                  (what it really did)
if m0 < 1 and gain > 0.05 and push > 1e-6:   target = min(1.2, (1 - m0) / gain) * push
otherwise:                                    target = 1 - m + push
held rows:                                    target = 0.3 - m + push
```

4. **Test for real** (`works`): put the cut edit in and measure. It works when the taught rows' quick leads are at least 0.3 and their exact leads are above zero, and the held rows' weakest lead is at least 0.1 (and either at least 0.5 or exactly above zero).
5. If it works, it becomes the new working edit and the halving goes on.
6. If it fails and the lines were not freshly read, read them again from the last good edit and try the same cut again.
7. If it fails on fresh lines, try keeping three quarters instead of half. If that fails too, stop.

It stops at `least = 8` entries. Whatever stops it, the last edit that worked is the one left in the weights (`finally:` in `Tiny.cut`).

So the size of a kept edit is found in two moves: first a size that works, then a cut down to the weights that carry it.

## 9. The told path and the right path

The ordinary choice of weights (7.2) asks only "which entries raise the lead?". Two other choices use a known good state of the block as a target.

### 9.1 `Tiny.told_path`: a brand-new fact

A new fact has no right path of its own yet. So the model is told the answer and asked again, and what the block writes then is used as the path to aim for.

1. Find the answer tokens that lose now: lead at or below 0.1.
2. Build a second prompt (`method.py: TOLD = "The answer to this question is {}. {}"`), filled with the answer text and the question, followed by the reply tokens. Run it once and record the output of block `b`'s down matrix at the reply positions: `y_told`.
3. At each losing token, at position `p`:

```
way  = y_told - y_own               (where the block's output would have to go)
lift = d lead / d (block output)    (which outputs raise this token)
score[i, j] = |lift[i]| * [lift[i] * way[i] > 0] * |x[j]| / sqrt(C[j, j] + ridge)
```

   Only outputs whose way toward the told state also lifts the token count. Among those, the inputs that are driven hardest and used least by old answers come first.
4. The lists of all losing tokens are interleaved, one entry from each in turn. The ordinary order fills up the rest.

It returns false when no output leads that way; then the choice of weights is unchanged.

**When it is used** (`method.py: tiny_edit`, `TOLD_FIRST = True`): on the first try at a repair of one short-answer question. The handy block (10.1) gets one solve with up to 128 weights in the ordinary order. If that does not get the answer, the weights are put back, `told_path` picks a new order, and the same block gets a second solve with up to 128 weights. This happens before any other block is mapped. If more tries follow at that block, they keep the order that worked.

### 9.2 `Tiny.right_path`: an old answer that moved

An old answer that an edit moved has a known right path: what this block wrote before that edit. With `W0` the weights before the edit and `W1` the weights now:

```
back = (W0 - W1) x                  (what the block's output lost at this position)
score[i, j] = |lift[i]| * [lift[i] * back[i] > 0] * |x[j]| / sqrt(C[j, j] + ridge)
```

Used by `method.py: adjust` when one moved answer is adjusted in the block of the edit that moved it.

## 10. Choosing the block from evidence

The block is never fixed in advance. With the default setup every block of the model may be picked (`method.py: Desk.__init__`, `pick="map"` sets `Desk.trial = range(L.nb)`).

### 10.1 The handy block first

For one short-answer question, `tiny_edit` first tries one block (`easy_first`):

- `method.py: Desk.handy`: the block in the last third of the model that most of this lesson's last 8 small repairs (128 weights or fewer) ended in. Before there are any, the likeliest block by `method.py: FIRST`.
- This shortcut is taken only for a single short-answer question with nothing held in the same solve, no block ruled out and no unused wordings choosing the size.
- It gets one solve with `EASY_FROM = 128` weights, then the told path (9.1) if that fails.
- If it works, the edit is cut down (section 8).
- If the cut edit needs `EASY = 128` weights or fewer and the quick check finds no newly moved answer, no other block is looked at.

The reason given in code: a try in a late block is quickest, because every check starts at the edited block.

### 10.2 The map of every block

Otherwise `allblocks.py: everywhere` looks at many blocks at once. It first looks at blocks from `int(LATER * nb)` to the end (`method.py: LATER = 2/3`). The earlier blocks are mapped only if none of the later ones can do it.

**What the old answers feed in** (`allblocks.py: Seen`). A sample of `SEEN = 1200` token positions of the old answers is taken. For each, the input to every block's down matrix is stored. Answer positions count four times. This gives, for every block, `diag_b[j]` (mean square of input `j`) and `ridge_b = 0.02 * mean(diag_b)`. It is read again after `FRESH = 10` kept edits, or when the old rows have grown by 30%.

**One pass back through the model** (`All.read`). For every token of the taught reply with a lead under 3, and each rival, one backward pass gives the line `(g, x, m)` at every block at once.

**Each block's own order of weights:**

```
order_b = top entries of  | sum over lines of (max(0, 1 - m) + 0.1) * g^T x |  /  sqrt(diag_b + ridge_b)
```

**How many weights to start with.** Sizes are `(8, 16, 32, 128)`, starting at 32 (128 if the handy block came close but missed). The start is raised until at least `ENOUGH = 3` blocks could reach a lead of 0.5 on a straight line under the cap. If the weakest token trails by more than `WIDE = 3.5`, it starts at the largest size.

**Lining the blocks up** (`moves`). On the map alone, each block's least-change edit is solved. Blocks whose weights cannot close the gap (more than 0.5 left open) come last. The rest are ordered by how much their edit would stir the old answers: `sqrt(sum of d^T C d)`.

**Trying for real** (`go`). The first `FEW = 4` blocks in line, and up to `MORE = 4` more from the last third (`LATE = 2/3`), are tried together. `All._run` answers the question once with each block's edit in place: each copy of the batch joins at its own block. A block **wins** when the weakest token's lead is at least 0.3 (on a second try, above 0.1). A block that falls short gets its targets corrected by how far each token really came (the same two-point rule as in section 8, with the factor kept between 0.5 and 3) and one more try. Trying stops once `ENOUGH = 3` blocks have won. This is done at the start size first. If no block wins there, it is done once more at the largest size.

**If none wins at the largest size** (`further`). The model is read again from where the closest blocks' own edits got to, for 6 blocks and then 4. A block wins there with a lead above 0.1.

**Down to fewer weights.** Each winner is tried at the next smaller sizes, one try each, as long as it keeps winning.

The result is `won = {block: (weights, lead, which entries, by how much)}`.

### 10.3 What else each block moves

Winning the question is half of it. `tiny_edit: look(b)` puts a winner's small edit in for a moment and counts, among the 40 answers most at risk:

```
moved = answers whose lead went from above zero to zero or below
close = answers whose lead went from above 0.1 to between 0 and 0.1
```

and gives the block a cost in weights:

```
cost(b) = weights + MOVED * moved + (MOVED / 6) * close + far(b)
far(b)  = min(EARLY * number of protected answers, FARTHEST) * (nb - b) / nb
MOVED = 24, EARLY = 4, FARTHEST = 480                                   (method.py)
```

`far(b)` charges an early block for the time its checks take: every check of the old answers runs through all blocks after the edit.

Winners are looked at cheapest first, at most `LOOK = 4` of them. Looking stops when no block left could cost less even if it moved nothing. It also stops when a block already moves `FINE = 2` answers or fewer and the next one could not beat it by enough.

**The block with the lowest cost gets the repair**, starting from the edit that already worked there. At most `TOP = 8` blocks stay in line as fallbacks.

### 10.4 When there is no map

With 8 blocks or fewer in line, with no old answers yet, or when the map is off, blocks are tested one by one (`tiny_edit: trial`):

- Order: `method.py: FIRST = (20/24, 22/24, 17/24, 14/24, 10/24, 6/24)` of the model's depth. The candidates are the six places of `TRIAL_AT = (6/24, 10/24, 14/24, 17/24, 20/24, 22/24)`.
- Each gets one solve with 128 weights (1,024 for a long answer, `LONG_TRIAL`).
- The first block whose trial gets every row right goes on to its sizes at once.
- When none of the three likeliest can do it with a trial's weights, the likeliest gets more weights before the unlikely ones are tested.
- Blocks are ranked by (`rank_of`): rows right, old answers moved, live nudge score (section 12), lead.

## 11. The search that keeps an edit (`tiny_edit`)

`method.py: tiny_edit(D, rows, choose, hold, sizes, rounds=4, ...)` is the whole repair of one question (or a few). In order:

1. **Handy block** (10.1), with the told path as its second try (9.1).
2. **Map** (10.2) and **cost** (10.3), or block trials (10.4).
3. **Sizes at the chosen block** (`grow`). Sizes are taken from the smallest up. A size at or below one that already failed there is skipped. Where a trial or map edit already worked, that edit is the starting point and is cut down (section 8).
4. **Checks at each size.** Up to `rounds + 1 = 5` tries:
   - An edit that gets only part of the rows right is passed over without a full check during the first `PATIENT = 120` seconds, as long as bigger sizes are still to come.
   - Otherwise the quick check (6.3) runs first, then the full check (6.4).
5. **What is kept.**
   - Every row right and no old answer moved: kept. This is the clean edit.
   - Every row right and 1 to 15 old answers moved, in a repair of a missed question where no unused wordings choose the size (every repair of a one-at-a-time lesson): **kept at once at this size.** The moved answers are returned in `broke` and adjusted next (section 13). In code: "The smallest edit that carries the new answer is the one that stays. What it moved is the next place to adjust."
   - More than 15 moved: not kept. The next size, then the next block.
6. **Other blocks.** If no size works at the chosen block, the next block in line is tried (`climb`), then the two best-ranked. If the later third of the model gave nothing, the earlier blocks are mapped too and the search runs again.
7. **Nothing found:** `ok = False`. The weights are as they were.

Cases that apply only when the rows are old answers themselves (`old=True`) or unused wordings choose the size (`choose`), or as a fallback:

- **Held rows in the same solve.** When the rows being repaired are old answers themselves (`old=True`), or unused wordings choose the size, an answer that the edit moved is added to `hold` and the size is solved again from `snap`, so the solve finds a way round it. If the new answer and the held ones do not fit, the same block gets up to `ROOM = 2` bigger sizes at once and the result is cut down again (`roomy`).
- **Wordings that choose the size** (`choose`). In a lesson that teaches ideas together, each clean size is scored on wordings that were not taught. The size with the best score stays. It stops when all are right, or after two sizes with nothing better.
- **Patience** (`enough`, `SOON = 3`, `PATIENCE = 1.0`). The search for a clean edit does not go on for longer than the answer itself took (at least 45 seconds). After that, a right edit that moved at most 3 old answers is kept. After twice that, one that moved up to 15.
- **Old answers as the rows** (`old=True`, version 10). When the rows are old answers being brought back, the smallest edit that does it is kept too if it moves at most `SOON = 3` others and none of `firm` (section 13). Those few are returned in `broke` and come next.
- **Repairing old answers.** With `old=True` an edit is kept only if it leaves fewer answers wrong than before, so the work always gets shorter.

When an edit is kept (`keep`): the block's weights are set, `Desk.last = (block, the weights before this edit)` is remembered for section 13, and the stored states are carried forward (`Desk.settle_in`).

## 12. The live nudge

`method.py: nudge(D, rows, b, tries=12)` pushes the model live, at the output of block `b`'s down matrix, without changing any weight:

```
z = one vector of length d_out for each answer token position, all zero at first
repeat up to 12 times:
    add z to the block's output at those positions and read every lead
    for each reply take its FIRST wrong token (lead <= 0); the tokens before it are left alone
    g = d lead / d z at that token
    z += max(0, 1.5 - lead) * g / |g|^2
```

When the first wrong token wins, the next wrong one is taken, until the whole reply is right. It returns how many replies come out whole. **Nothing is saved.**

What it is for: it shows whether block `b` can carry the answer at all, and it keeps the words that were already right. In `tiny_edit: trial` it is run when a block's trial edit did not get every token, and its count is one of the things blocks are ranked by. It is not run for long answers, and not when the trial edit already gets every token.

The group lesson uses the same idea as its first step, with one shared push per idea (15.1).

## 13. Adjusting an old answer that moved

Rule: **an old answer that moves is adjusted. It is never a reason for a bigger edit.** The smallest edit that gives the new answer stays. The moved answer gets its own small edit. Then the new answer is checked again.

Every edit remembers what it moved (`method.py: moved_by`): for each moved answer, the block of that edit and that block's weights from just before it. That is the answer's own right path. `right_before` gives it back later, also when other edits were made in between.

`method.py: adjust(D, ids, hold, sizes=ADJUST, firm=None)`:

- **Where:** the block of the edit that moved these answers (the one most of them share). It may not be the last edit made.
- **Sizes:** `method.py: ADJUST = (8, 32, 128, 512)`. **It starts at 8 weights.**
- **Aim:** the moved answer's own stored reply. Its row is the taught row of this solve.
- **Which weights:** for one moved answer, the first try is along its own way back: `Tiny.right_path` (9.2) with the weights from before the edit that moved it. For several together, the ordinary order.
- **Held in the same solve:** the new answers the last edit taught (`chapter.py: Chapter.beside`, up to 12 rows), with a floor of 0.3. So bringing the old answer back cannot take the new one away.
- A size that cannot reach on a straight line (7.7) is passed over.
- At each size, up to 4 tries: solve; quick check; if another answer would move, hold it too and solve again (unless more than 15 would have to be held).
- From the first size above 8 that works, weights are cut away again (section 8).
- The full check decides. An adjustment that moves nothing else is kept at once.
- **A small adjustment that moves a few others is kept too.** What the smallest working adjustment would move is held once in the same solve. When that does not fit, the small one is kept as it is if it moves at most `SOON = 3` others and none of `firm`. Those few are returned in `broke`, remembered with their own right path, and adjusted next.
- **`firm`** is what an adjustment may not move: the answer that was just taught, and every old answer that already came back since the last new answer was taught (`chapter.py: Chapter.mend`, `stay`). So each answer comes back once and the work always ends.
- With a `clock` it gives up after that many seconds, and keeps the small adjustment if it has one. `chapter.py: GO = 40` seconds for several answers together.

`chapter.py: Chapter.mend` runs the order of repairs for moved answers, in rounds:

1. `adjust` on up to 6 moved answers together (for at most `GO = 40` seconds), then on each one alone.
2. `pull_back` (section 14) for each one still wrong, up to 6.
3. One joint `tiny_edit` with `old=True` for up to 6 that are left, at any size, with the new answers held. If they do not come back together, each gets its own edit in the next round.
4. After every kept step the answers that came back join `firm`, and what the step moved comes next. An answer that its own edit did not bring back is not tried the same way a second time (`gave_up`); it waits for the next taught answer or the next lesson step.
5. At most 12 rounds. It ends sooner after three rounds in a row with nothing gained (two in the quick form used right after a single repair).

Before any of this, the moved answers are asked again in full (`Chapter.recheck`). A long old answer that now says the same in other words is read by a helper agent first (`Chapter.meant`) and is not repaired if it is still right.

What is still wrong after that is carried over, named on the page, and tried again later. It is not hidden and the edit that caused it is not undone.

After each kept adjustment the question that was just taught is asked again (`one.py: One.settle`).

Version 9 differs in three places: it always works in the block of the last edit, it keeps an adjustment only when nothing new moves, and it tries the joint adjustment in the first round only, for at most 6 rounds.

## 14. Pulling one old answer back

`method.py: pull_back(D, i, widths=(64, 256, 1024))` is the quickest repair of one moved answer, at its first wrong token:

```
x    = the block's input at the first wrong token
d    = (W0 - W) x                      what the block's output lost there   (W0 = before the edit)
R    = the output rows where d is not negligible
J    = the `per` input columns with the largest  |x[j]| / sqrt(C[j, j] + ridge)
u    = (C[J, J] + ridge I)^-1 x[J],   scaled so that  u . x[J] = 1
dW[R, J] = part * d[R]  (outer product)  u
```

So `dW x = part * d` on the rows `R`: the output at that token goes `part` of the way back to its last right state, with the change spread over inputs the old answers use least.

- `part` is tried at 0.25, then 0.5, then 1.
- `per` comes from the widths: `width // len(R)` columns per row.
- A pull that would move any single weight by more than `WEIGHT_CAP = 0.08` is skipped.
- `W0` is the weights from just before the edit that moved this answer (`right_before`), in that edit's block.
- It is kept when the answer comes back (exact lead above zero) and the checks find nothing new moved, or at most `SOON = 3` others and none of `firm` (section 13). Those are returned in `broke` and adjusted next. Version 9 keeps a pull only when nothing new moves.

## 15. The group lesson (Grouped)

`method.py: family_lesson` teaches 2 to 4 related ideas in one edit over three blocks. It is used when ideas are taught together (section 16). The code calls it the family lesson.

Blocks: `method.py: FAMILY_AT = (18/24, 20/24, 21/24)` of the model's depth, rounded (`method.py: at`). These are the group lesson's fixed places; the tiny edit has no fixed block.

Sizes scale with the model: `scale = min(8, max(0.25, d_in * d_out / (3584 * 1024)))` (`Desk.__init__`). With the default setting `family_weights = 10000`:

```
first_k = 60,000 * scale      weights left after the first write
full    = 20,000 * scale      target of the solve      (2 * family_weights)
small   = 10,000 * scale      target of the refit      (family_weights)
```

### 15.1 One shared push per idea (`find_push`)

For each idea `q` and each of the three blocks `b` there is one vector `z[b][q]` of length `d_out`. It is added to the block's down-matrix output at the last token of the question, where the answer begins, in every wording of that idea.

```
loss = sum over all answer tokens of all wordings of  max(0, WIN - lead)          WIN = 2.5
step: z[b][q] -= 0.6 * 0.3 * (mean norm of the block's output state there) / sqrt(3) * grad / |grad|
```

Up to `iters = 30` steps. For each idea the best push so far is kept. It ends when every token of every wording, the stop included, leads by `WIN = 2.5`.

A broken old answer can be given as an extra target with a push of its own. One that no push can bring back is left out and repaired by itself afterwards. If a taught idea cannot be made right live, the lesson is not written (`"no shared push makes every wording right"`).

### 15.2 Writing the pushes into the weights (`write_push`)

Block by block, lowest first, a weighted least-squares problem is solved for a change `dW`:

```
minimise  sum over positions p of  w(p) * | dW x(p) - target(p) |^2  +  l * |dW|^2

taught rows:  target = z at the last question token, 0 elsewhere;   w = 8 there, 4 at answer tokens, 1 elsewhere
held rows:    target = (output before this lesson) - (output now);   w = 4 at answer tokens, 1 elsewhere
```

The held rows are the 400 old rows with the lowest leads, plus any passed in. For them the block is asked to put its output back to what it was before the lower blocks' writes moved it.

- `l` is searched (14 bisection steps) so that the change is no larger than `0.2 / sqrt(3) * |W|` (`cap=.2`).
- Then the change is cut: keep the entries with the largest `|dW[i, j]| * rms[j]^0.38`, solve again on what is left, halve, and repeat, down to `first_k / 3` entries per block.

### 15.3 Solving it down (`solve_outcome`)

Now the weights themselves are changed by gradient steps until every answer token wins, while the count of changed entries is cut to `full`:

```
loss = sum over taught tokens of max(0, WIN - lead)
     + sum over watched old tokens of max(0, floor - lead)
floor = (min(0.5, lead before) if it was above zero, else lead before) + 0.15
```

- Watched: up to 96 old answers nearest to losing (lead under 0.4), found again at each screen.
- Each row's step is turned away from directions the old answers use: `step = (C[J, J] + lam I)^-1 grad`, with `lam = 0.02 * mean diag C`.
- New entries may come in where the gradient is largest. After each step only the strongest `k` entries are kept, ranked by `|E| * (C[j, j] / mean)^0.19`.
- `k` goes down by a factor of 0.6 at a time until it reaches `full`.
- Up to `iters = 40` passes. The best pass is kept, because a later step can overshoot.

### 15.4 Refit to half (`refit`)

The strongest `small` entries are kept (ranked by `|E| * rms of the input`) and solved again, row by row, to stand in for the full change. The half-size edit is used if it gets at most 2 fewer questions right in total (taught wordings plus unused wordings).

### 15.5 Kept or put back

The full check runs. The lesson is **put back** (weights restored) when it newly moved more than `TOO_MANY = 15` old answers, or when it got no more taught wordings right than before. Otherwise it stays, and what it moved is a list to repair next.

### 15.6 The gradual cut (`gradual`)

After a lesson is kept, a smaller one is looked for, for up to `budget = 240` seconds:

- Take out the tenth of the entries whose loss costs the fit least (`step = .10`).
- Let the best 5% from anywhere in the same rows come in (`swap = .05`), and drop as many again.
- Fit every row again by Cholesky.
- Score each size on the taught wordings and the unused wordings.
- It stops at 15% of the starting size, after three sizes in a row that lose an answer, or when more than 3 taught wordings are lost.
- The smallest size that matches the kept lesson on taught wordings and unused wordings is then asked every old answer. It replaces the lesson only if it moves no more old answers.

### 15.7 Time limit

`chapter.py: TOGETHER = 600` seconds for one group lesson. When time runs out while it is being trimmed, the version that already worked is kept (`Desk.spare`).

## 16. Strategic and Grouped

Two settings decide how repairs are made (`settings.py`): `way` ("one" or "together") and `fixing` ("strategic" or "grouped").

| | Strategic (default) | Grouped |
|---|---|---|
| Rows in one solve | One question. | The question plus up to 7 other missed wordings of the same idea, all aimed at the same answer (`one.py: MATES = 7`, `One.mates`). |
| Look-alike named in the reply | The look-alike's own question is held in the same solve if it is right now (`One.twin`). | The same, and if the look-alike's question is wrong too, both names are taught in one solve. |
| Group lesson | Never. | For an idea whose wordings still miss after single repairs, or that has used its time (`one.py: IDEA_TIME = 480` s), at the end of the pass (`One.together`). |
| Size chosen by | The first size that works, cut down. | The same for single repairs. |
| A moved old answer | Adjusted from 8 weights (section 13). | The same. |

With `way = "together"` the lesson is built the other way round (`chapter.py: Chapter.teach`):

1. Every wording is asked first.
2. Ideas under 75% right are taught in group lessons, 2 to 4 ideas each, look-alikes together (`chapter.py: groups`).
3. What is still missed gets tiny edits, six wordings at a time (`Chapter.fix`), with unused wordings choosing the size (`choose`).
4. A group that will not go is split in two once.

In both ways the same checks apply: quick check between tries, full check before anything is kept, at most 15 moved answers.

## 17. Long answers

With `answers = "long"` the model explains in a sentence or two instead of naming the idea.

- **Prompt** (`longer.py`): a long question is asked with the suffix `" Answer in one or two short sentences."` in place of `" Answer in a few words."`. A question marked long keeps that way for good: in the lesson, the exam, the reload check and later as an old answer. A question already held as a short answer stays short.
- **Length limit**: the setting `longest` (default 120 tokens) is only the safety cut (`longer.py: most`).
- **Sizes**: a whole sentence never fits in 8 or 32 weights. Sizes start at `LONG_FROM = 128`. A block trial uses `LONG_TRIAL = 1024` weights. The map uses sizes `(64, 256, 1024)` and starts at 1,024.
- **Rivals**: one rival per token in the solve, not two.
- **No handy-block shortcut and no told path**: both are for a single short answer.
- **Grading**: an explanation is never right by the answer key. Only the very words a helper agent read and approved count (`method.py: score`). An old long answer that changes still counts when it says the same words in the same order, little words aside (`same_said`).
- **What is taught**: the grader's corrected reply once it has been read again and approved, or one of the lesson's own true sentences (`one.py: One.facts`).
- **Group lesson**: every row gets a push of its own (`own=True`), because explanations of one idea share the idea but not the words. No unused wordings are scored at each size.
- **Reading a long reply during a solve** (`Desk.said`): one teacher-forced pass finds where it leaves the right answer; only 6 tokens are generated from there.
- **Short, then Long** (`answers = "both"`, version 10, `kinds.py`): every idea is held as two halves, its name and its explanation, each with its own questions. A question, its protected answer and its repair keep the kind they were asked in. The steps are in `PROCESS.md`, section 25.

## 18. Writing into the weights, storage dtype, saving

### 18.1 Storage dtype

`learner.py: Learner._stored_dtype` reads the dtype of block 0's down matrix from the model's own safetensors file (`bfloat16` if it cannot be read). `Learner.round_w(w)` casts to that dtype and back to 32-bit.

**Every edit is rounded to the stored dtype when it is put into the weights** (`Tiny.set`, `write_push`, `pull_back`, `allblocks.py: real`). So the value in memory during the lesson is exactly the value that will be saved. What was tested is what is written.

### 18.2 Folding

To **fold** is to turn a live correction into a change of the weights.

- For the tiny edit there is no separate live stage to fold: the solve works on weight entries directly, and `Tiny.set` writes them into `W` in memory.
- For the group lesson, `write_push` is the fold: the live pushes `z` become a change `dW` that reproduces them.
- The nudge (section 12) is never folded. It only measures.

### 18.3 In memory, then saved

All edits are made in memory. `chapter.py: Chapter.checkpoint` saves:

- for every block whose down matrix differs from the starting model, the whole matrix in the stored dtype, as `state/<time>/down{block:03d}.safetensors` with one tensor named `w`
- `protected.json`: the protected rows, the ones still to adjust (`out`), and every exam question sat so far

The record of the chapter names the new state folder last, so a stop in the middle leaves the previous state whole. The model the lesson started from is never written to.

### 18.4 The taught model

`art_server/export.py: full_model` copies the starting model's folder and writes each edited matrix back into its own file, cast to the dtype that file already uses. Only the listed blocks' down matrices differ from the original; `art_edits.json` lists them.

### 18.5 The reload check

Before an exam the saved state is loaded into the starting model in a new process with nothing else in memory (`cold.py`), and the model answers from the saved weights alone. See `PROCESS.md`.

## 19. Caching

Nothing here changes a result; it only saves time. The setting `cache` (default on) covers the first item.

| What is kept | Where | Dropped or refreshed when |
|---|---|---|
| States of the old answers entering some blocks, so a check starts at the edited block | `method.py: Bank`, `Desk.old`. Stored at blocks 0, 3, 7, 11, ... and at the `FAMILY_AT` and `TRIAL_AT` places | Carried forward after each kept edit (`settle_in`) |
| With `cache` off | Only the state entering block 0 is kept; every check reads the old answers from the first block. `Bank._entering` keeps the two modes' results the same | n/a |
| Exact leads of answers near zero | `Desk.fine` (a second bank, `exact=True`) | Follows the first |
| The map `C_b` | `Desk.C`, at most `MAPS = 8` blocks | Later blocks after a kept edit; all after 12 new answers |
| Inputs of old answers at every block, sampled | `allblocks.py: Seen` | After `FRESH = 10` edits or 30% more rows |
| The lines before any change at a block | `Tiny.first` (`Tiny._start`) | Per `Tiny` |
| Replies these very weights already gave | `Desk.just` | When the weights change |
| The last full check's leads | `Desk.checked` | When the weights change |
| A helper agent's verdict on a reply | the record's `reads` and `verdicts`, filed under question plus cleaned reply (`method.py: vkey`) | Never; saved with the record |
| Answers an unchanged model already gave at the start | a file under the data folder, keyed by the model file's size and time (`worker.py: known`) | When the model file changes |

## 20. Table of constants

### `method.py`

| Name | Value | Meaning |
|---|---|---|
| `FAMILY_AT` | 18/24, 20/24, 21/24 | Depth of the three blocks of a group lesson |
| `TRIAL_AT` | 6/24, 10/24, 14/24, 17/24, 20/24, 22/24 | Candidate depths when blocks are tested one by one |
| `FIRST` | 20/24, 22/24, 17/24, 14/24, 10/24, 6/24 | Order those are tried in |
| `SIZES` | 8, 32, 128, 512, 1024, 2048, 4096 | Sizes of a tiny edit |
| `LONG_FROM` | 128 | Smallest size for a long answer |
| `LONG_TRIAL` | 1024 | Block trial size for a long answer |
| `PATIENT` | 120 s | Part-right edits skip the full check this long |
| `WIN` | 2.5 | Lead aimed for in a group lesson |
| `STOP_AT` | 0.0 | Defined; not used elsewhere in `method.py` |
| `WEIGHT_CAP` | 0.08 | Most any one weight may move in one edit |
| `TOO_MANY` | 15 | More newly moved old answers than this: edit never kept |
| `MAPS` | 8 | Blocks that keep their map |
| `FINE` | 2 | A block that moves this few is taken without asking the next |
| `EASY_FROM`, `EASY` | 128, 128 | Handy block: weights tried, and most weights for the shortcut |
| `LOOK` | 4 | Winning blocks asked what they move |
| `TOP` | 8 | Blocks that stay in line |
| `MOVED` | 24 | Weights one moved old answer counts for |
| `EARLY`, `FARTHEST` | 4, 480 | Cost of an early block per protected answer, and its ceiling |
| `LONGEST` | 64 | Tokens of a reply before it is cut |
| `TOLD` | "The answer to this question is {}. {}" | Prompt of the told path |
| `TOLD_FIRST` | True | Told path is tried before every block is mapped |
| `ROOM` | 2 | Bigger sizes the same block may try at once |
| `SOON`, `PATIENCE` | 3, 1.0 | Patience rule in section 11 |
| `ADJUST` | 8, 32, 128, 512 | Sizes for adjusting a moved answer |
| `LATER` | 2/3 | Blocks from here on are mapped first |
| `Desk.risky(k)` | 40 | Answers in the quick check |
| `Desk._now` | 0.5 | Quick leads at or below this are recomputed exactly |
| `Tiny.solve(relin)` | 4 | Times the model is read again in one solve |
| `Tiny.cut(least)` | 8 | Smallest edit a cut goes down to |
| `nudge(tries)` | 12 | Steps of the live nudge |
| `find_push(iters)` | 30 | Steps to find the shared push |
| `solve_outcome(iters)` | 40 | Passes of the group solve |
| `gradual(step, swap, budget)` | 0.10, 0.05, 240 s | The gradual cut |
| `pull_back(widths)` | 64, 256, 1024 | Widths of a pull; parts are 0.25, 0.5, 1 |

### `allblocks.py`

| Name | Value | Meaning |
|---|---|---|
| `SEEN` | 1200 | Token positions of old answers sampled for the map |
| `FRESH` | 10 | Kept edits before they are read again |
| `WIDE` | 3.5 | A token this far behind starts at the largest size |
| `ENOUGH` | 3 | Blocks that must be able to reach; winners that end the trying |
| `FEW` | 4 | Blocks tried for real first |
| `LATE`, `MORE` | 2/3, 4 | Up to 4 more from the last third |
| `everywhere(sizes, start)` | (8, 16, 32, 128), 32 | Map sizes for a short answer |

### `chapter.py`, `one.py`

| Name | Value | Meaning |
|---|---|---|
| `chapter.py: ONE_TRY` | 300 s | Time limit of one repair |
| `chapter.py: TOGETHER` | 600 s | Time limit of one group lesson |
| `chapter.py: GO` | 40 s | Adjusting several moved answers in one go |
| `one.py: TRIES` | 2 | Different edit tries at one question |
| `one.py: MATES` | 7 | Other wordings in one fix (Grouped) |

The remaining process constants are listed in `PROCESS.md`.

## 21. Glossary

| Word | Meaning |
|---|---|
| Token | A piece of text the model reads or writes, often one word. |
| Block | One layer of the model. |
| Down matrix | The output matrix of a block's MLP. The only thing an edit changes. |
| Lead | Logit of the right token minus logit of the strongest other token. For a whole answer, the lead of its weakest token. Above zero in every token: the model gives exactly this reply. |
| Stop | The token that ends a reply. It is part of the answer and has a lead. |
| Answer row | A prompt (`ids`) plus the reply's tokens and stop (`tg`), with what is needed to grade it. |
| Protected answer | A question the model answered right, with that reply. Also called held answer or old answer. Checked after every edit. |
| Quiet text | Replies that should stay as they are. They steer an edit but are not graded. |
| Moved answer | A protected answer whose reply an edit changed to a wrong one. In code: `broke`, `Desk.out`. |
| Bank | A batched set of answer rows with the states entering some blocks stored. |
| Map | `C_b`, how the old answers use the inputs of block `b`'s down matrix. |
| Line | Gradient at the block's output, the block's input and the current lead, for one answer token against one rival. |
| Tiny edit | A change to 8 to 4,096 entries of one block's down matrix, none by more than 0.08. |
| Cap | The 0.08 limit on any one weight's change in one edit. |
| Size | How many weight entries an edit may use. |
| Cut | Going from an edit that works to the fewest weights that still do. |
| Refit | Solving again on the weights that are left after a cut. |
| Nudge | A live push at a block's output at the first wrong token. Measures, saves nothing. |
| Push | The vector added to a block's output at one position. In a group lesson, one per idea and block. |
| Told path | What a block writes when the model is told the answer. The target for a new fact's second try. |
| Right path | What a block wrote before the edit that moved an old answer. The target when that answer is adjusted. |
| Handy block | The late block that most of this lesson's recent small repairs ended in. Tried first. |
| Quick check | Only the 40 protected answers nearest to losing. Between tries. |
| Full check | Every protected answer, whole reply and stop. Before anything is kept. |
| Adjust | Bring a moved old answer back with its own small edit, from 8 weights. |
| Pull back | Move one block output a quarter, half or all the way back to its last right state. |
| Group lesson | 2 to 4 related ideas taught in one edit over three blocks. Also family lesson. |
| Strategic | One question per edit, never a group. The default. |
| Grouped | Several wordings of an idea may share one edit, and a group lesson may follow. |
| Fold | Turn a live correction into a change of the weights. |
| Stored dtype | The number type the model's file uses for the down matrix. Every edit is rounded to it. |
| Checkpoint | The edited matrices and the protected list written to the run folder. |
| Idea | One thing to learn: a term, its accepted forms, its look-alikes and its true statements. Also concept. |
| Wording | One question about an idea. |
| Helper agents | The outside models that write questions, write exams, grade by meaning, review questions and check that a question is fair. |

---

## 22. One shot for a moved answer (version 11)

`one_shot.py`. Sections 13 and 14 bring a moved old answer back with a search. Version 11 tries one direct push first. It uses two things the trainer already holds: the edit that moved the answer (its block `b`, and the weights `W0` of that block's down matrix from just before the edit), and the answer's rows.

**Is it out?** The answer is read in full. Each answer word has a lead (section 3). It is back when every lead is above `HOLD = 0.1`.

**The way back.** With `x` the input to the down matrix at the answer's words and `W` the weights now:

```
way = x @ (W0 - W)^T
```

This is what the block added then minus what it adds now, at those words.

**Which weights.** With `g` the gradient of the low words' leads with respect to the block's output, the score of entry `(i, j)` is

```
S[i, j] = sum over the low words of  g[i] * x[j],   counting only the parts of g that point the same way as `way`
rank    = |S[i, j]| / sqrt(C[j, j] + ridge)
```

`C` is the covariance of the block's inputs over the protected answers (section 6), so a column that many old answers use ranks lower. The top `MOST = 512` entries are the candidates.

**The solve.** `Tiny.solve` (section 7) finds the least change at the first `START = 256` entries that gives every word of the answer a lead of `GOAL = 1.0`, while up to 4 of the newest answers and the last 3 brought back keep a lead of `KEEP = 0.6`, with no entry moved by more than `WEIGHT_CAP = 0.08`. If 256 entries cannot reach the goal comfortably, all 512 are used.

**One read.** The change is put in and the answer is read once. If it is not held, the weights are restored.

**The cut.** While more than `LEAST = 8` entries are in use: keep the half that moved most, solve again at those, read once. Keep it if the answer still holds; otherwise restore the last one that did, and stop.

**A round** (`_round`). Each moved answer gets its push, block by block. Then every old answer is checked once for all of them. The round is put back if none came back, if more than `SOON = 3` other answers moved, or if it moved an answer that had to stay put. When several together fail, each goes by itself. An answer with no edit on record is pushed in the block where its saved path turned (`path_store.py`). One still out gets one more push by its path, and then the search of sections 13 and 14.

| Constant | Value | Meaning |
|---|---|---|
| `START` | 256 | entries in the first solve |
| `MOST` | 512 | most entries a push may use |
| `LEAST` | 8 | the cut stops here |
| `GOAL` | 1.0 | lead each answer word is given |
| `HOLD` | 0.1 | lead at which the answer counts as back |
| `KEEP` | 0.6 | lead the newest answers must keep in the same solve |

## 23. Little stories first (version 11)

`stories.py`. Before an idea's first question it is taught from little stories, so that the idea is tied to scenes and not to one wording. This is the same kind of step as the group lesson of section 15: a short run of gradient steps on a small, fixed set of entries, on the CPU, held against other answers.

**Rows.** `STORIES = 16` stories and up to `PLAIN = 16` plain lesson questions for each idea, for up to three ideas together. Which three is chosen by `kin`: with `alike(a, b)` the count of the two ideas that name the other among their look-alikes (0, 1 or 2), a group starts from the idea most alike to another one still waiting, and takes in the waiting idea most alike to the group for as long as one is alike at all. Groups smaller than three are then filled up with each other. Each row is a story ending in a question, with the idea's name as the answer. At least `FEWEST = 8` stories are needed for an idea.

**Where.** Three blocks, at `WHERE = (16/24, 18/24, 20/24)` of the model's depth: blocks 16, 18 and 20 of 24.

**Which neurons** (`pick`). Firing is the square of a neuron's value at the input of the down matrix. For each block, with `S[n]` the firing of neuron `n` at the last word of the stories, and `G[n]` its firing on the held questions (at their last word, plus the average over all their words):

```
score[n] = S[n] / (G[n] + 0.05 * mean(G))
```

The top neurons are taken: `NEURONS = 48` over the three blocks at this model's width, 16 in each. Only the entries of the down matrix in those columns may change.

**The steps** (`teach`). Each step takes one batch of story rows and `HOLD_BATCHES = 3` batches of held rows. The held rows are the model's own replies, before the step, to questions about other things: up to `HOLD = 60` from other chapters and a list of plain everyday ones (`spread.json`), none about a taught idea. To these are added the lesson's own right answers (`lesson_right`): for ideas that had their stories earlier, every story and plain question whose answer has a positive lead at block 16, and for ideas still waiting, the model's own first 12 reply tokens to their plain questions when the reply names the idea (`own_words`). The loss asks each story's answer for a lead of 1.0 and each held reply for a lead of 0.5:

```
loss = sum over story rows of max(0, 1.0 - lead)  +  sum over held rows of max(0, 0.5 - lead)
```

Steps use running averages of the gradient and of its square (0.9 and 0.99) at `RATE = 2e-3`, batches of `BATCH = 12`, and every entry is clamped to within `CAP = 0.08` of where it began.

1. `FIRST = 20` steps over all entries of the chosen columns, to see which entries matter.
2. Everything is put back. The `WEIGHTS = 12,288` entries that moved most are kept as the only ones allowed to change.
3. `STEPS = 60` steps on those entries alone.

**Kept or not.** The rows are read again. The edit is kept only if more of them have a winning answer than before; otherwise every weight is put back. The step has `TIME = 1500` seconds at most.

**What it did when it was built** (from the module's own record): 16 stories for each of three ideas, about 12,300 entries in blocks 16, 18 and 20, about 10 minutes. Of 30 new stories it then got 27 right in economics (3 before) and 24 in ethics (4 before); of 100 everyday answers, 71 and 74 stayed right (74 before).

| Constant | Value | Meaning |
|---|---|---|
| `WHERE` | 16/24, 18/24, 20/24 | blocks, as a share of depth |
| `NEURONS` | 48 | columns in all, at this model's width |
| `WEIGHTS` | 12,288 | entries kept for the second pass |
| `FIRST`, `STEPS` | 20, 60 | steps in the first and second pass |
| `RATE`, `BATCH` | 2e-3, 12 | step size and batch |
| `CAP` | 0.08 | most any entry may move |
| `STORIES`, `PLAIN`, `FEWEST` | 16, 16, 8 | rows for each idea |

## 24. A small push at the first wrong word (version 11, switched off)

`nudge.py`. It is in the folder with its own test (`tests/test_duet11_small_push.py`). No lesson uses it: the trainer runs it only when the setting `nudge` is on, that setting is off unless it is set by hand, and the page has no switch for it. Switched on, it comes after the one shot of section 22 and before any bigger edit, for up to six moved answers at a time. This section says what the code does.

**Where.** An old answer's saved words are the way it was right. With the question and those words fed in, the lead of every word is its logit minus the best other logit. The first word with a lead of 0 or less is the place to work, and nothing before it is touched.

**One way back through the model.** A zero offset `Z[b]` is added to the output of every block's down matrix, and the gradient of that word's lead is taken with respect to every `Z[b]`. With `x[b]` the input of the down matrix, the effect of a weight `(r, c)` of block `b` on the lead is

```
effect[r, c] = sum over positions of  dlead/dZ[b][position, r] * x[b][position, c]
```

**Each block's smallest edit** (`_plan`). In block `b` the entries are ranked by `|effect| / bend`, where `bend` is how strongly the old answers feed into that column (the sampled inputs of section 10, `allblocks.py: Seen`). The top `size` entries are taken, `SIZES = (8, 32, 128)`. The change `d` is the least one, weighed by that map, that gives the word a lead of `LEAD = 0.25`. A block is left out when its entries, each within the weight cap, cannot reach the lead. The blocks are lined up by how little their edit would stir the old answers, and the best `TRY = 2` are tried for real at each size.

**Trying it.** The change is rounded to the storage dtype and the answer is read again. The word must really hold a lead of `HOLD = 0.05`; what the rounding took is asked for again. When a later word is off as well, it is solved together with the first, in the same block, up to `WORDS = 3` words. The edit is kept only if every word of the answer comes by itself again, the new answers beside it still hold, and no more than `SOON = 3` of the answers nearest to moving moved. Otherwise the weights are put back and the next block in line is asked.

**Time.** `CLOCK = 45` seconds for one answer and `WHOLE = 180` for a group. After a group, all old answers are checked once; a round that brought none back, moved too many others or moved one that had to stay is put back.

| Constant | Value | What |
|---|---|---|
| `SIZES` | 8, 32, 128 | entries tried, smallest first |
| `LEAD`, `HOLD` | 0.25, 0.05 | lead asked for, and the least it must really have |
| `TRY`, `WORDS` | 2, 3 | blocks tried at one size, and words set right in one go |
| `CLOCK`, `WHOLE` | 45, 180 | seconds for one answer, and for a group |
