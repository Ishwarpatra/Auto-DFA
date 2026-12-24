# Machine formats

The JSON that the `/machines` endpoints take and return, for the interface to draw.

## Common rules

- All addresses are `POST /machines/...`. In production the frontend calls them as `/api/machines/...`.
- The API key rule is that of `/generate`. All `/machines` addresses share one limit of 120 requests a minute per client address.
- `""` means epsilon. One input symbol is one character. `"ε"` is refused as a symbol.
- No positions or layout are sent. The interface places the states.
- A DFA has no `"machine"` field. Every other machine has one (`"nfa"`, ...).
- **No answer has a `valid` field.** The user supplies the machine; nothing compares it with an English sentence.
- A conversion also compares its output with its input on short words and reports how many in `checked`.
  If they differ it returns an error and no result.
- Input over a limit is refused, never cut short. An answer too long to send keeps its result and
  replaces the long part by `null` with a note; it is never sent in part.
- Unknown fields are refused, in the request and in the machine, so that a misspelt option is not ignored.
- `checked` is `{"max_length": 6, "words": 127}`: `words` counts the words compared. `undecided`, when
  present, counts further words that could not be compared.

| Status | Meaning |
|---|---|
| 200 | Answer below |
| 400 | Well formed, but cannot be used: the message says why (`detail.error`) |
| 401, 429, 503, 504 | API key, rate limit, server busy, took too long |
| 413 | Request body over 64 KiB |
| 422 | The request or the machine does not match the format: `detail` is a list, each with a `msg` saying why |
| 500 | A conversion failed its own check (a server bug) |

## Limits

| What | Limit |
|---|---|
| States in an NFA (sent, or built from an expression) | 120 |
| States in a PDA or Turing machine | 30 |
| Symbols in an alphabet | 36 |
| Length of a state name | 20 printable characters |
| Word | 200 symbols |
| DFA states from subset construction | 256 |
| Grammar | 30 variables, 100 rules, 10 symbols in a rule body |
| Grammar parsing | about a second of work, else 400 |
| Parse tree | 2000 nodes and under a second more of work, else it is left out with `tree_note` |
| Steps of a subset construction | 50,000 state names listed, else `steps` is left out with `steps_note` |
| PDA run shown | 50,000 stack symbols over all of `path`, else it is left out with `path_note` |
| PDA | 30 states, 70 stack symbols, 200 transitions, 10 symbols pushed at once |
| PDA search | 10,000 configurations, a stack of 250 and 4,000,000 stack cells built, else `undecided` |
| Grammar-to-PDA check | one budget of the same size for all its words; the rest count as `undecided` |
| Turing machine | 30 states, 50 tape symbols, 10,000 steps, else `undecided` |

## NFA and epsilon-NFA

```json
{"machine": "nfa", "states": ["q0", "q1"], "alphabet": ["a", "b"], "start_state": "q0",
 "accept_states": ["q1"], "transitions": {"q0": {"a": ["q0", "q1"], "": ["q1"]}}}
```

`transitions` is `state -> symbol or "" -> list of states`. A missing entry means no move. Unknown fields are refused.
Draw one arrow per pair of states, labelled with its symbols (`ε` for `""`).

### `nfa/run`

Request: `{"nfa": <NFA>, "word": "ab"}`. A symbol outside the alphabet is a 400, not a rejection.

```json
{"machine": "nfa", "word": "a", "outcome": "accepted",
 "path": [{"state": "q0", "position": 0}, {"state": "q1", "position": 1}],
 "active": [["q0", "q1"], ["q0", "q1"]]}
```

- `outcome`: `"accepted"` or `"rejected"`.
- `path`: one shortest accepting run, or `null` when rejected. `position` counts the symbols read;
  two steps with the same position are joined by an epsilon arrow.
- `active`: the set of states before reading and after each symbol (`word.length + 1` sets).
- A target listed twice in `transitions` is read once.

### `nfa/to-dfa`

Request: `{"nfa": <NFA>}`.

```json
{"dfa": {"states": ["A", "B"], "alphabet": ["a"], "start_state": "A", "accept_states": ["A"],
         "transitions": {"A": {"a": "B"}, "B": {"a": "B"}}, "reasoning": ""},
 "subsets": {"A": ["q0", "q1"], "B": []},
 "steps": [{"from": "A", "symbol": "a", "move": [], "closure": [], "to": "B", "new": true},
           {"from": "B", "symbol": "a", "move": [], "closure": [], "to": "B", "new": false}],
 "checked": {"max_length": 6, "words": 7}}
```

- `dfa` is the DFA format `/generate` uses. It is total and **not minimized**; `[]` in `subsets` is its dead state.
- `subsets`: the NFA states behind each DFA state. The start state's set is the epsilon closure of the NFA's start state.
- `steps`, in order: from DFA state `from` on `symbol`, `move` is the set of states one arrow away,
  `closure` adds the epsilon moves, and `to` is the DFA state for that set (`new` if seen for the first time).
- For a large NFA `steps` is `null` and `steps_note` says so. `dfa` and `subsets` are still complete.

### `nfa/minimise`

Request: `{"nfa": <NFA>}`. The answer is an NFA with the fewest possible states for the same language,
counting NFAs with one start state and no epsilon moves. It is often smaller than the smallest DFA.

```json
{"nfa": <NFA>, "states": 4, "dfa_states": 8, "checked": {"every_word": true},
 "note": "No NFA with fewer states, one start state and no epsilon moves accepts this language. Other NFAs of this size may exist."}
```

- `dfa_states`: the size of the smallest DFA, dead state included.
- `checked`: the two machines were walked together, so they agree on words of every length.
- The search grows exponentially, so it is for small languages: more than 12 states in the smallest DFA
  (not counting the dead one) is refused, and so is a search that would take too long. In trials every
  language with up to 6 such states was answered at once; from 7 upwards a few were refused.

## Regular expressions

### `regex/to-nfa`

Request: `{"regex": "(a+b)*abb"}`, at most 100 characters.

| Write | Meaning |
|---|---|
| `a+b` or `a\|b` | a or b. `+` is **never** "one or more"; write `aa*` |
| `ab` | a, then b |
| `a*` | zero or more a |
| `ε` or `λ` | the empty string |
| `∅` | the empty language |
| `( )` | grouping |

Symbols are letters and digits. Spaces are ignored. Anything else is a 400.

```json
{"read_as": "a|b",
 "nfa": {"machine": "nfa", "states": ["q0", "q1", "q2", "q3", "q4", "q5"], "...": "..."},
 "steps": [{"part": "a", "rule": "symbol", "start": "q0", "accept": "q1", "added": [["q0", "a", "q1"]]},
           {"part": "b", "rule": "symbol", "start": "q2", "accept": "q3", "added": [["q2", "b", "q3"]]},
           {"part": "a|b", "rule": "union", "start": "q4", "accept": "q5",
            "added": [["q4", "", "q0"], ["q4", "", "q2"], ["q1", "", "q5"], ["q3", "", "q5"]]}],
 "checked": {"max_length": 6, "words": 127}}
```

- `read_as`: how the expression was understood, with `|` for "or". Show it to the student.
- `steps`: one per part, inner parts first. `rule` is `symbol`, `epsilon`, `empty set`, `concatenation`,
  `union` or `star`. `added` lists the new arrows as `[from, symbol, to]`; drawing them in order builds the NFA.
- Expressions whose NFA needs more than 120 states (about 60 symbols, fewer with many `|` and `*`), or that use
  more than 36 different symbols, are refused.
- `nfa` can be sent to `nfa/run` and `nfa/to-dfa` as it is.

## Context-free grammars

```json
{"machine": "cfg", "variables": ["S"], "terminals": ["a", "b"], "start_variable": "S",
 "rules": {"S": [["a", "S", "b"], []]}}
```

A rule body is a list of variables and terminals; `[]` is epsilon. Terminals are single characters,
variable names may be longer. A variable may have no rules.

### `cfg/run`

Request: `{"cfg": <CFG>, "word": "ab"}`. A symbol that is not a terminal is a 400.

```json
{"machine": "cfg", "word": "ab", "outcome": "accepted",
 "tree": [{"symbol": "S", "children": [1, 2, 3]}, {"symbol": "a"},
          {"symbol": "S", "children": []}, {"symbol": "b"}]}
```

- `outcome`: `"accepted"` or `"rejected"`. It is always decided.
- `tree`: a list of nodes, the root at index 0; `children` are indexes into the list, left to right.
  A node without `children` is a terminal. A variable with `[]` used an epsilon rule: draw an `ε` leaf under it.
  It is one parse tree; an ambiguous grammar has others.
- `tree` is `null` when rejected, and when it is too large to work out or draw (then `tree_note` says so;
  `outcome` is still right).

## Pushdown automata

```json
{"machine": "pda", "states": ["q0", "q1"], "alphabet": ["a"], "stack_alphabet": ["Z", "A"],
 "start_state": "q0", "start_symbol": "Z", "accept_states": ["q1"], "accept_by": "final_state",
 "transitions": {"q0": {"a": {"Z": [["q0", ["A", "Z"]]]}}}}
```

- `transitions` is `state -> symbol or "" -> stack top -> list of [next state, push]`.
  The top symbol is popped and `push` takes its place, **the new top first**; `[]` only pops.
- `accept_by`: `"final_state"` (the default) or `"empty_stack"`. Both need the whole word to be read.
  With `"empty_stack"`, `accept_states` is ignored.
- Label an arrow `a, Z / AZ` (`ε` for `""`, and `ε` for an empty push).

### `pda/run`

Request: `{"pda": <PDA>, "word": "a"}`.

```json
{"machine": "pda", "word": "a", "outcome": "rejected", "limit": 10000, "stack_limit": 250, "path": null}
```

- `outcome`: `"accepted"`, `"rejected"` or `"undecided"`. **Never show `undecided` as rejected.** It means a
  limit stopped the search before every run had been followed.
- `path`: when accepted, one run as a list of `{"state": "q0", "position": 0, "stack": ["A", "Z"]}`
  (stack top first), starting before anything is read. Otherwise `null`; an accepted run that is too long to
  show is also `null`, with `path_note`.
- A transition listed twice is read once.
- `undecided` can also mean the search built too many stack cells before it reached `limit` configurations.
- The search skips runs that cannot accept (the next symbol cannot be read, or more is on a stack that has
  to be emptied than there is input left). This changes no answer; it turns some `undecided` into `rejected`.

### `cfg/to-pda`

Request: `{"cfg": <CFG>, "accept_by": "final_state"}` (`accept_by` is optional).

```json
{"pda": {"machine": "pda", "...": "..."}, "checked": {"max_length": 6, "words": 127}}
```

The textbook top-down PDA with states `q0`, `q1`, `q2`. `pda` can be sent to `pda/run` as it is.

`checked.undecided`, when present, is how many words the PDA search could not finish, so they were
**not** compared and are not counted in `checked.words`. A grammar that is costly to check runs out of the
budget, and the longest words are then not compared. This also happens for grammars such as `S -> S S | ε`,
whose top-down PDA can grow its stack for ever without reading: `pda/run` may then answer `undecided` for a
word the grammar does not generate. To ask whether a grammar generates a word, use `cfg/run`.

## Turing machines

```json
{"machine": "tm", "states": ["q0", "yes"], "alphabet": ["a"], "tape_alphabet": ["a", "X", "_"], "blank": "_",
 "start_state": "q0", "accept_states": ["yes"],
 "transitions": {"q0": {"a": ["q0", "X", "R"], "_": ["yes", "_", "L"]}}}
```

- `transitions` is `state -> symbol read -> [next state, symbol to write, "L" or "R"]`. Deterministic.
- The tape is endless both ways. The head starts on the first symbol of the word, and must move on every step.
- The machine stops as soon as it enters an accept state (so an accept state has no transitions), and
  **rejects** when no transition applies. A reject state is just a state without transitions.
- `alphabet` is the input alphabet; it is part of `tape_alphabet`, and `blank` is not part of it.
- Label an arrow `a → X, R`.

### `tm/run`

Request: `{"tm": <TM>, "word": "a"}`.

```json
{"machine": "tm", "word": "a", "outcome": "accepted", "limit": 10000, "tape": ["a"],
 "path": [{"state": "q0", "head": 1, "wrote": "X", "move": "R"},
          {"state": "yes", "head": 0, "wrote": "_", "move": "L"}],
 "final_tape": {"first": 0, "cells": ["X"]}}
```

| `outcome` | Meaning |
|---|---|
| `accepted` | It entered an accept state |
| `rejected` | It stopped: no transition applied |
| `loops` | A whole configuration (state, head, tape) came back, so it never halts |
| `undecided` | Still running after `limit` steps. **Never show this as rejected** |

To animate:

1. `tape` is the word, in cells 0, 1, ... Every other cell is blank. The head starts at cell 0.
2. For each step of `path`: write `wrote` in the cell under the head, then put the head on `head`
   (which may be negative) and change to `state`.

`final_tape` is the tape at the end, from the first non-blank cell (`first`) to the last; `cells` is empty
for a blank tape. With `loops`, `repeats_step` is the earlier step whose configuration came back
(0 is the start), so the circle runs from there to the end of `path`.
