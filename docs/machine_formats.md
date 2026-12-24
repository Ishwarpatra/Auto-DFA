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
- Input over a limit is refused, never cut short.

| Status | Meaning |
|---|---|
| 200 | Answer below |
| 400 | Well formed, but cannot be used: the message says why (`detail.error`) |
| 401, 429, 503, 504 | API key, rate limit, server busy, took too long |
| 413 | Request body over 64 KiB |
| 422 | The request or the machine does not match the format |
| 500 | A conversion failed its own check (a server bug) |

## Limits

| What | Limit |
|---|---|
| States in a machine you send | 30 |
| Symbols in an alphabet | 36 |
| Length of a state name | 20 printable characters |
| Word | 200 symbols |
| DFA states from subset construction | 256 |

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
