# Auto-DFA Architecture: Bidirectional Neuro-Symbolic Engine

Auto-DFA implements a bidirectional neuro-symbolic framework for formal language theory and automata computation:
1. **Forward Pipeline (Natural Language to DFA)**: Translates natural language descriptions into validated Deterministic Finite Automata.
2. **Reverse Pipeline (Image to DFA & Grammar, experimental)**: A vision model transcribes a state diagram, code builds the DFA from the transcript, the user confirms it, and code computes its Right-Linear Regular Grammar and example strings.

---

## 1. Forward Pipeline (Natural Language -> DFA)

```
[User Prompt]
      │
      ▼
AnalystAgent ──► LogicSpec (AST) ──► ArchitectAgent ──► DFA Model
                                                          │
                                                          ▼
                                                DeterministicValidator
                                                    (Exact Check)
```

### Components:
- **AnalystAgent** (`core/analyst.py`): Calls the rule-based parser (`core/prompt_parser.py`), which returns a `LogicSpec` or refuses with the reason. No language model is involved and nothing is guessed.
- **ArchitectAgent** (`core/architect.py`): Builds a DFA for each atomic condition (`core/dfa_builders.py`) and combines them by product construction, minimizing the result (`core/product.py`).
- **DeterministicValidator** (`core/validator.py`): Walks the DFA side by side with a reference written straight from the definition of each condition, sharing no code with the builders. A DFA is `valid` only if the two agree on strings of every length.

`core/optimizer.py` is not part of this pipeline: it only trims useless states from a DFA the command-line repair tool gets back from a model. `core/oracle.py` produces example strings for `/oracle/verify` and the QA scripts; it does not decide `valid`.

---

## 2. Reverse Pipeline (Diagram Image -> DFA -> Grammar)

```
[Diagram Image: PNG/JPEG/WEBP]
      │
      ▼ (Perception - AI)
VisionAgent (Ollama / Gemini / OpenRouter)
      │  a list of states, start arrows, double circles and arrows
      ▼ (Construction - code)
diagram_reading.build_dfa: a DFA, or a refusal with reasons
      │
      ▼  POST /reverse-engineer: "needs_confirmation"
The user compares the machine with the picture and corrects it
      │
      ▼  POST /reverse-engineer/confirm (no model)
diagram_reading.check_machine -> GrammarBuilder, example_strings
      │
      ▼  "confirmed_by_user"
```

### Phase 1: Perception (AI)
- `VisionAgent` (`core/vision.py`) asks a model only for what is drawn. The reply must have the shape of `diagram_reading.Reading`; anything else is "unreadable".
- `core/providers.py` reaches all three services with the `openai` library. Model names come from the configuration only. A local Ollama model, once named, is the only one used.
- One time limit covers every attempt. The next model is tried only when one fails or replies with the wrong shape; a well-formed reading is final, even if refused.

### Phase 2: Construction (code)
- `core/diagram_reading.py` refuses two arrows for one symbol, epsilon, no or several start arrows, more than 30 states, unknown states, and, after NFKC normalization, any name or symbol that is not printable ASCII or a symbol longer than one character. It lists missing arrows and leaves them missing.

### Phase 3: Confirmation, then formalization (code)
- Nothing read from a picture is marked `valid`, and there is no model-written description: nothing could check either.
- `GrammarBuilder` (`core/grammar.py`) implements the conversion from DFA to Right-Linear Grammar:
  1. Map start state $q_0 \to S$, remaining states $q_i \to A, B, C, \dots$
  2. For every transition $\delta(q_i, a) = q_j$, generate production rule:
     $$V_i \to aV_j$$
  3. For every accept state $q_k \in F$, generate epsilon production:
     $$V_k \to \varepsilon$$
  4. Formats human-readable output (`format_grammar()`).

### Accuracy
Unknown: no model has been run. `backend/qa/diagram_eval/evaluate.py` measures it against the pictures and answer files in `cases/`.

---

## 3. Product Construction & Composition

Composing DFAs via product construction enables boolean logic:
- **Intersection ($L_1 \cap L_2$)**: Cartesian product with accept states $(q_a, q_b)$ where $q_a \in F_1 \land q_b \in F_2$.
- **Union ($L_1 \cup L_2$)**: Cartesian product with accept states $(q_a, q_b)$ where $q_a \in F_1 \lor q_b \in F_2$.
- **Inversion ($\overline{L}$)**: Swaps accept and non-accept states after completing transition tables.

### Safety Limits
To prevent state-space explosion, the system evaluates product upper bounds against `AUTO_DFA_MAX_PRODUCT_STATES` (default: 2000).

---

## 4. API Endpoints

- `POST /generate`: Forward pipeline endpoint (Prompt -> DFA).
- `POST /reverse-engineer`: Reads a diagram picture into an unconfirmed DFA.
- `POST /reverse-engineer/confirm`: Grammar and example strings for a DFA the user confirmed.
- `POST /export/json`: Exports DFA schema as downloadable JSON.
- `POST /export/dot`: Exports Graphviz DOT representation.
- `POST /oracle/verify`: Says which given strings satisfy a condition, and gives example strings.
- `GET /health`: Health status and subsystem readiness.
- `POST /machines/...`: NFA, regular expression, grammar, pushdown automaton and Turing machine (section 6).

---

## 5. Backend Layout

| Layer | Where | Depends on |
|---|---|---|
| Application | `api.py`: startup, middleware, CORS, error handler, routers | `web`, `main` |
| HTTP | `web/`: `security`, `limits`, `work` (thread pools), `design`, `errors`, `routers/` | `core`, `main` |
| System | `main.py`: `DFAGeneratorSystem` and the command line | `core` |
| Core | `core/`: parser, builders, validator, image reading | nothing above it |
| Machines | `core/machines/`: one module per machine type, and the simulator | only pydantic |

The frontend is `pages/` (screens), `components/` (parts of a screen) and `api/` (calls to the backend).

---

## 6. Machine Types

Besides the DFA there are NFAs (with or without epsilon), pushdown automata (PDA), Turing machines (TM),
regular expressions and context-free grammars. The user writes the machine, expression or grammar:
English input still produces DFAs only. The JSON formats are in [machine_formats.md](machine_formats.md).

| Address under `/machines` | Code in `core/machines/` | Answer |
|---|---|---|
| `nfa/run` | `nfa.py` | accepted or rejected, an accepting run, the active states |
| `nfa/to-dfa` | `subset.py` | a DFA, with every step of the subset construction |
| `regex/to-nfa` | `regex.py` | an NFA by Thompson's construction, with every step |
| `cfg/run` | `cfg.py` | accepted or rejected (always decided), a parse tree |
| `cfg/to-pda` | `pda.py` | the top-down PDA of the grammar |
| `pda/run` | `pda.py` | accepted, rejected or undecided, an accepting run |
| `tm/run` | `turing.py` | accepted, rejected, loops or undecided, every step |

No answer says `valid`: nothing here compares a machine with an English sentence. Each conversion
(`nfa/to-dfa`, `regex/to-nfa`, `cfg/to-pda`) runs input and output on short words and returns an error
instead of a result if they differ (`check_same` in `limits.py`). That is a test on short words, not a proof.

### 6.1 The common interface

A machine is described by the **configurations** it can be in while it reads a word. `core/machines/base.py` defines the three methods every type implements:

```python
class Machine(Protocol[Config]):
    def start(self, word: str) -> Config: ...
    def moves(self, config: Config, word: str) -> Iterable[Config]: ...
    def is_accepting(self, config: Config, word: str) -> bool: ...
```

`find_run(machine, word, max_configurations)` follows every run, breadth first, and returns:

- `(True, run)`: some run accepts; `run` is a shortest one.
- `(False, None)`: every run has been followed and none accepts.
- `(None, None)`: the limit was reached first. The answer is **unknown**.

`simulate` is the same without the run. A `None` must reach the user as "undecided after N steps", never as "rejected". A PDA can grow its stack for ever and a TM need not halt, so this case is real. A PDA run also answers `None` when it had to drop a run because its stack grew past the limit. It first drops the runs that cannot accept, which is not such a loss.

`simulate` answers `False` for a Turing machine that goes round in circles, which does not tell the user why. `TuringMachine.run` is therefore separate: it reports `loops` when a whole configuration comes back.

A configuration must be hashable, and one symbol is one character.

| Type | Adds to states, alphabet, start and accept states | Configuration | Moves from a configuration | Accepting | Limit needed |
|---|---|---|---|---|---|
| DFA | `state -> symbol -> state` | (state, position) | at most one | whole word read, accept state | length + 1 |
| NFA | `state -> symbol or "" -> [states]` | (state, position) | any number; `""` keeps the position | same | states x (length + 1) |
| PDA | stack alphabet, start symbol, `accept_by`; `state -> symbol or "" -> stack top -> [(state, push)]` | (state, position, stack) | any number | word read, and accept state or empty stack as `accept_by` says | yes; may return `None` |
| TM | tape alphabet, blank; `state -> read -> (state, write, L or R)` | (state, head, tape) | at most one; `start` writes the word on the tape | accept state | yes; may return `None` |

`accept_by` is a field because courses differ on whether a PDA accepts by final state or by empty stack. The Turing machine conventions are fixed: tape endless both ways, moves L and R only, stops on entering an accept state, rejects when no move applies. A course that needs another convention should get a field for it, not a silent change.

### 6.2 Adding a type, or English input for one

1. **Model**: `core/machines/<type>.py`, a pydantic model that implements `Machine`, refuses unknown fields and checks its own integrity. Export it from `core/machines/__init__.py`, and put its size limits in `limits.py`.
2. **Construction**: `LogicSpec` describes regular languages only, so an NFA could reuse it, while a PDA or TM from English would need its own specification type (for example for a^n b^n or palindromes) with its own builders and parser rules.
3. **Checking** (not built): what `valid` would mean. This is the part that must not be weakened.
   - DFA: exact, as today.
   - NFA: convert to a DFA (subset construction) and use the same exact check.
   - PDA and TM: equivalence cannot be decided. Compare with a reference predicate on every word up to a length n, and report it as "tested up to length n", with `valid: false`. A word whose run returns `None` is a failed check.
4. **Operations**: minimization and product construction (`core/product.py`) are for DFAs. Do not assume another type has them: PDA languages are not closed under intersection or complement.
5. **API**: an answer for another type carries a `"machine"` field naming it, on the result or on the machine inside it. A DFA has none, so existing clients keep working.
6. **Diagram** (not built): `frontend/src/diagramLayout.js` groups edges by their end states. Each type supplies its edge label: `a`, `a` or `ε`, `a, X / YZ`, `a → b, R`.

Parts that are still written for DFAs only: `ArchitectAgent`, `DeterministicValidator`, `GrammarBuilder`, the image pipeline and `Diagram.jsx`.

---

## 7. Teaching Module

Lessons, exercises and explanations. No language model is involved and nothing about a student is stored.

| Part | Where | What it does |
|---|---|---|
| Comparison | `core/teaching/compare.py` | `find_difference(first, second)`: `None` if two DFAs accept the same strings of every length, else a shortest string they disagree on (it may be `""`). Raises `ValueError` if they cannot be compared. |
| Minimisation | `core/teaching/minimise.py` | Table filling, round by round, with a distinguishing string for each pair. The result is compared with the input before it is returned. |
| Explanations | `core/teaching/explain.py`, `meanings.py` | Only a DFA the validator accepts is explained. A tracker for each condition is walked beside the DFA over every reachable pair, which gives what is true in each state. |
| Course content | `content/` | `topics.json`, one file per university in `syllabi/`, `lessons/`, `exercises/`, and `claims.md`, the statements a teacher has to check. |
| Marking | `core/teaching/content.py` | `correct`, `wrong` (with a counterexample), `not_minimal`, `not_a_machine` or `unchecked`. An NFA answer (at most 8 states, format in `machine_formats.md`) is turned into a DFA by `core/machines` and then compared in the same way. |

Endpoints: `GET /teaching/syllabi`, `/syllabi/{id}`, `/topics`, `/lessons`, `/lessons/{id}?level=beginner|exam`, `/exercises?topic=`; `POST /teaching/mark`, `/explain`, `/minimise`. The `POST` endpoints follow the same API key rule as `/generate`. In production the web server reaches them as `/api/teaching/...`.

To add a university, add one JSON file to `content/syllabi/`. A topic shows as available once a lesson names its id, and as "coming later" until then.
