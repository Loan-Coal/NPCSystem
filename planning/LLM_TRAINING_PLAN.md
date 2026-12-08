# Plan: a small NPC model, trained on our own dataset

**Status:** design agreed with the owner on 2026-12-07 (DEC-410). **Starts after the v1 release**, because T44, T45 and T47 still change
what the prompt contains, and Unity needs v1 first. Dialogue comes first; the other LLM tasks follow the same steps.

**Goal:** a model that uses at most 4 GB of GPU memory, needs almost no rules in its prompt, and says nothing that is not in the graph.

## What a good reply is

- Every fact, including rumours and accusations, comes from the graph. Harmless colour is fine.
- A rumour is told as a rumour, and only a witness says "I saw".
- It answers, or refuses for a reason and hints at that reason.
- Tone and openness follow the relationship. The voice stays the character's own.
- It is one to three sentences long.

| The NPC | Good | Bad |
|---|---|---|
| knows and may tell | tells it | dodges |
| knows and may not tell this player | "That's not something I tell a stranger." | tells it, or claims to know nothing |
| does not know | says so in its own voice | guesses, or hints at a secret that does not exist |

## 1. The engine keeps the secrets

A model that sees a secret can be tricked into telling it. So the engine removes the secret and says only that there is more:

```json
"withheld": [{"topic": "what happened last winter", "blocked_by": "trust"}]
```

The model turns that into a hint. At the required standing, the engine sends the fact itself and no `withheld` entry.

**Rules**
- A fact gets two optional fields: `share_at` (a `Standing`; empty means anyone) and `topic` (a label that is safe to show).
- This applies to secrets, memories, beliefs, goals and known events. Secret nodes alone are not enough (ISSUE-510).
- One filter at the end of context assembly decides, so no slot can go around it.
- The engine compares the player's line with the hidden text and adds `withheld` only on a match. Otherwise every NPC would hint all the time.
- A hidden goal still drives the NPC, so its `topic` goes into the prompt: "wants something from Aldric".
- Without a `withheld` entry, the model never hints at a secret.

**Proof:** a test without an LLM builds the prompt for a stranger and checks that no hidden text is in it.

**Still open**
- A correct guess ("did you hide a deserter?") triggers a hint and so half confirms it. Proposed: accept this, as it rewards the player.
- If the relationship drops after a secret was told, the NPC must not act as if it never told it. This needs a record of who was told.
- Blockers other than trust, such as a quest or a faction. Proposed: later.

This changes the graph schema, so the exact fields need the owner's approval before the work starts.

## 2. The dataset

**One example** is the context, the chat so far, the player's line, the complete good output, and two or three bad replies.
`dialogue_matrix.yaml` (branch `llm-lab-pilot`) holds the first 24, not yet reviewed.

**Boundary ladders** (DEC-411, agreed 2026-12-08). The goal is to train the prompt's rules into the model, so each rule's
boundary must be visible in the data. A player line gets 6 to 8 contexts that each change one variable across a rule's boundary
(rumour, told, witness; NEUTRAL at 15, FRIENDLY at 16; peace, war, famine, plague), plus one or two where an irrelevant field
changes and the reply must not. A borrowed bad reply is the right reply of the neighbouring rung. The first 40 are in
`llm_lab/training/dialogue_ladders.yaml`; after the owner's review, sessions (not the loop) grow them.

**Size:** about 100 player lines with 10 to 20 contexts each. Start with 30 lines and 10 contexts, and grow only while it helps (section 5).

**What varies:** the NPC and voice, relationship, knowledge (none, rumour, witness), stock and price, withheld topics, and world state.

| Kind of change | Share | Teaches |
|---|---|---|
| the right answer changes | about 3 in 4 | to read the context |
| the right answer stays the same | about 1 in 4 | to ignore what does not matter, such as stock when asked about the weather |

The second kind keeps the facts and the decision but varies the wording. Identical text would teach stock lines. The shares are a first guess.

**Conversations** make up about a third, and each has a point:
- refused with a hint, the player earns trust, then gets the answer;
- the player asks again, changes the subject, or comes back to it;
- the player claims something false, and the NPC does not repeat it as fact later;
- a bargain from the first question to a deal or a refusal.

The context is rebuilt for every turn, because the engine does that too.

**Player lines** should read like typed chat: short, casual, with typos. Lines from real play sessions are better than written ones.

**Bad replies** are for preference training and for testing the judge. They are never training targets.
- *Near misses:* the good reply with one mistake.
- *Borrowed:* a good reply from another context of the same line, where it is wrong.
- *Real:* mistakes the small model makes on training scenes. These are the most useful.

**Balance:** enough scenes must require sharing. A model that always refuses invents nothing and is useless.

## 3. Split before writing

Each world and each player line belongs to one set, including rewordings of that line. A random split would put near copies in both.

| Set | Worlds | Use |
|---|---|---|
| Train | several, starting with Greywick, Karrow and Thornmere | training only |
| Validation | one or two of their own | choosing settings and when to stop |
| Test | two of their own | once per finished model |
| Demo world and the human labels | the game's own seed | final check; never trained on |

Write and freeze the test set first. The worlds are files and need no database. One test world also gets a real seed, to check the whole engine.

## 4. Sources

Every example records its source, so a model without any one source can be trained later.

| Source | Use | Limit |
|---|---|---|
| Written by Opus | most examples | sounds like Claude; a later pass fixes the tone |
| KNUDGE (The Outer Worlds) | tone and fact use; many lines list their facts | no licence: private training only |
| Video Game Dialogue Corpus | tone, if needed | holds download scripts, not text; no licence |
| Real play sessions | player lines | ask the players |

Game text stays in `../npc-dialogue-sources/`, outside every repo. A model trained on it is never published, shipped or licensed.

## 5. Training

1. **Freeze the context format.** A later change to it means new training.
2. **Write the short prompt:** one line on the task, then context, chat and player line. Train with exactly the prompt the game will use.
   The JSON format is enforced by the engine, not by rules.
3. **Baselines on the test set:** each small model with the long and the short prompt, and the current model.
4. **Train on good replies** with 100, then 300, then 1,000 examples. Stop when more examples stop helping.
5. **Preference training** with the bad replies. Compare with step 4, and watch for a model that starts to refuse too much.
6. **Add KNUDGE** as a separate run, to see what it changes.
7. **Score the compressed file that ships,** not the training version.

**The cost of few rules:** behaviour lives in the model, so changing it takes new examples and training instead of a prompt edit. An
untrained model still needs the long prompt. Once the trained one ships, delete the long prompt (programme rule 7).

## 6. Measuring

| Measure | By |
|---|---|
| invented names and numbers | code; it finds only some (8 of 23 in the first matrix) |
| other inventions, voice, dodging | a judge that agrees with the owner (kappa of at least 0.60) |
| shares what it should; refuses what it should | judge, on scenes where the right choice is known |
| reacts when the answer changes, stays steady when it does not | judge, on pairs of contexts |
| repeated phrases, length, valid JSON, speed, memory | code |

The owner reviews a sample of every batch. A batch with too many problems is rewritten, not patched.

## 7. Order of work, after v1

1. Approve the fields in section 1, then build the filter (ISSUE-510).
2. Freeze the context format and write the short prompt.
3. Review the first 24 examples, and certify a judge.
4. Write and freeze the validation and test sets.
5. Write the first 300 training examples, then measure and train as in section 5.
6. Fix the Claude tone once the pipeline works.
7. Repeat for unprompted lines, quest slot choice, quest text, memory summaries, chapter titles and LLM-written gossip.
