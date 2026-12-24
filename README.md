# Auto-DFA: Deterministic Finite Automaton Generator

Auto-DFA is a tool for formal language theory and automata computation. It turns English descriptions into Deterministic Finite Automata (DFA) with fixed rules, and (experimentally) reads DFA diagram images with help from a vision model, for the user to check and confirm.

**Where AI is and is not used:** building a DFA from English uses no language model. The prompt is matched by hand-written patterns and the machine is constructed in ordinary code, so only the phrasings those patterns cover are understood. A vision model (Ollama, Gemini or OpenRouter) is used only to read an uploaded picture. **How often it reads one correctly has not been measured** (see [Image upload](#image-upload)).

---

## Capabilities

* **English to DFA (Forward Pipeline)**: Parses supported English phrasings (e.g. "strings ending in '01'", "even number of 1s and the binary value is divisible by 3") by rule and builds the state machine, which is then checked against the parsed specification.
* **Image to DFA and Grammar (Reverse Pipeline, experimental)**: A model lists what is drawn in an uploaded diagram, code builds the DFA from that list, and once the user confirms it, code derives the Right-Linear Regular Grammar ($S \to aA, A \to \varepsilon$) and example strings.
* **Separation of model and mathematics**: In the reverse pipeline the vision model only transcribes the picture. It builds no machine and writes no text that is shown.
* **Composition and checking**: Combines conditions (AND/OR/NOT) by product construction, minimizes the combined machine by partition refinement, and marks a DFA valid only after comparing it with the parsed specification on strings of every length.
* **Interactive Visualization**: Real-time SVG rendering with zoom, pan, touch gestures, and Graphviz DOT / JSON export formats.
* **Running a string**: Step a string through the machine on the diagram, guess the verdict first, and read what each state remembers.
* **Drawing by hand**: Draw a DFA, NFA, PDA or Turing machine and run a word through it.

## The web page

| Screen | Address | What it does |
|---|---|---|
| Front page | `#/` | A demo machine and the two ways in: type a sentence, or draw |
| Type it | `#/app` | Builds the DFA for a sentence, shows how the sentence was read ("Read as"), and runs strings on it step by step |
| Draw it | `#/draw` | Draws a DFA, NFA, PDA or Turing machine (up to 30 states and 8 symbols), runs a word, turns an NFA into a DFA and shrinks a DFA. It works in the browser only: nothing is sent to the server |
| Language map | `#/map` | Layers of language classes. **Not yet checked by a teacher** |

---

## Bidirectional Pipeline Architecture

```
=== Forward Pipeline: English to DFA (rule-based, no language model) ===
[User Prompt] 
      │
      ▼
AnalystAgent ──► LogicSpec (AST) ──► ArchitectAgent ──► DFA Model
                                                          │
                                                          ▼
                                                DeterministicValidator

=== Reverse Pipeline: Diagram Image to DFA and Grammar (needs a model) ===
[Diagram Image]
      │
      ▼
VisionAgent (a model lists states and arrows)
      │
      ▼
diagram_reading (code builds the DFA, or refuses with a reason)
      │
      ▼
The user checks the machine, corrects it and confirms
      │
      ▼
GrammarBuilder and example strings (code: S -> aA, A -> ε)
```

"Agent" in these class names means a processing stage. `AnalystAgent` and `ArchitectAgent` do not call a model; a request the rules do not understand is refused. `VisionAgent` calls a model only when the configuration names one. The command-line tool (`main.py`) can additionally ask a local Ollama model to repair a DFA that fails validation; the REST API does not.

---

## Project Structure

```
Auto-DFA/
├── README.md                       # Project overview and quick start
├── DESIGN.md                       # Design tokens, palette, and style direction
├── docker-compose.yml              # Docker orchestration (V2 compatible)
├── .github/workflows/qa.yml        # CI workflow
│
├── docs/                           # Architecture and operational guides
│
├── backend/
│   ├── config/                     # Pattern definitions read at run time
│   ├── qa/                         # Batch verification and test generation scripts
│   │   └── diagram_eval/           # Test pictures and the image accuracy script
│   └── src/
│       ├── api.py                  # The application (`api:app`): startup, middleware, CORS
│       ├── web/                    # HTTP layer
│       │   ├── routers/            # health, generate, export, reverse, oracle
│       │   ├── security.py         # API key and rate limits
│       │   ├── limits.py           # Request size limits
│       │   ├── work.py             # Thread pools with time limits
│       │   ├── design.py           # Request model and the prompt-to-DFA steps
│       │   └── errors.py           # How errors are reported
│       ├── main.py                 # DFAGeneratorSystem and the command line
│       ├── core/
│       │   ├── machines/           # One module per machine type, and the shared simulator
│       │   ├── models.py           # LogicSpec (and DFA, from machines/)
│       │   ├── prompt_parser.py    # English to LogicSpec, by rule
│       │   ├── analyst.py          # AnalystAgent: calls the parser
│       │   ├── architect.py        # ArchitectAgent: builds and combines DFAs
│       │   ├── dfa_builders.py     # One builder per kind of condition
│       │   ├── product.py          # Product construction and minimization
│       │   ├── validator.py        # Exact check of a DFA against its LogicSpec
│       │   ├── limits.py           # Size limits on a request
│       │   ├── oracle.py           # Example strings for /oracle/verify and QA
│       │   ├── vision.py           # VisionAgent: asks a model what a picture shows
│       │   ├── diagram_reading.py  # From that answer to a DFA, by rule
│       │   ├── providers.py        # Ollama, Gemini and OpenRouter
│       │   ├── grammar.py          # DFA to right-linear grammar
│       │   ├── repair.py           # Optional Ollama repair, command line only
│       │   ├── optimizer.py        # Trims useless states, used by repair.py
│       │   ├── pattern_parser.py   # Pattern helpers used by the QA scripts
│       │   ├── normalizer.py       # Synonym mapping (not used by the service)
│       │   └── schemas.py          # Test-case schemas for the QA scripts
│       ├── tests/                  # Unit and integration tests
│       └── requirements.txt        # Python dependencies
│
└── frontend/                       # React + Vite client
    ├── e2e/                        # Browser tests
    └── src/
        ├── App.jsx                 # Picks the screen from the address
        ├── pages/                  # Landing, Generator, Draw and Map screens
        ├── components/             # Diagram, Simulator, drawing board and other parts
        ├── machines/               # The drawing screen's machines, run in the browser
        ├── layers/                 # The language map
        ├── api/                    # Calls to the backend and their error messages
        ├── diagramLayout.js        # Where states, arrows and labels go
        ├── App.css                 # Component layout and styling
        └── index.css               # Design tokens
```

The design of the backend, and how another machine type would be added, is in [docs/architecture.md](docs/architecture.md).

---

## Quick Start

### 1. Backend Setup

Needs **Python 3.12 or later**: the pinned packages do not install on 3.11 or older. 3.12 and 3.13 are tested; CI and the Docker image use 3.12.

```bash
cd backend/src
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Run the backend development server:

```bash
uvicorn api:app --reload --port 8000
```

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

The frontend will be available at `http://localhost:5173`.

### Docker

```bash
docker compose up -d --build --wait
```

Then open `http://localhost:5173`. For image upload, first copy `.env.example` to `.env` and name a model (see [Image upload](#image-upload)).

**This setup is for one machine only.** It has no authentication, so the web page (5173) and the API (8000) are both published on `127.0.0.1` and other computers cannot reach them. Do not publish them more widely.

**Setting `API_KEY` breaks the web page.** The API then refuses protected requests (`/generate`, `/export/*`, `/reverse-engineer`, `/oracle/verify`, `/machines/*`, and `/teaching/mark`, `/teaching/explain` and `/teaching/minimise`) that lack a matching `X-API-Key` header, and the page sends none, so every request from it gets 401. Compose therefore does not pass `API_KEY` to the containers. This stays so until it is decided how the page logs in.

### Image upload

Experimental, and available through the API only: the web page has no upload screen yet. **Accuracy is unknown: no real model has been run on the test pictures.** Do not rely on a reading without comparing it with the picture.

Nothing is used until it is named. Set one of:

| Reader | Settings | Where the picture goes |
|---|---|---|
| Ollama | `OLLAMA_VISION_MODEL` (and `OLLAMA_URL` if it is not on this machine) | to your Ollama server; the two below are then not used |
| Gemini | `GEMINI_API_KEY` and `GEMINI_VISION_MODEL` | Google |
| OpenRouter | `OPENROUTER_API_KEY` and `OPENROUTER_VISION_MODEL` | OpenRouter |

With Ollama, name a model that you have downloaded and that runs on your own server. Ollama also offers cloud models, which it runs on its own computers: with one of those, the picture leaves your server even though the request goes to it first. The app does not check which kind you named.

Model names may be a comma-separated list, tried in order within one 50-second limit. A local model on a computer without a graphics card may well be too slow for that limit. Cloud models may cost money, and may keep and review what is sent: do not send students' uploads to one unless every user is 18 or over and the account is on a paid tier.

To measure a reader on the pictures in `backend/qa/diagram_eval/cases` (this calls the model, 48 times by default):

```bash
python backend/qa/diagram_eval/evaluate.py
```

---

## API Reference

### 1. `POST /generate`
Generate a DFA from a natural language prompt.

**Request:**
```json
{
  "prompt": "strings over {0,1} ending in 01"
}
```

**Response (200 OK):**
```json
{
  "valid": true,
  "message": "DFA generated successfully",
  "dfa": {
    "states": ["q0", "q1", "q2"],
    "alphabet": ["0", "1"],
    "transitions": {
      "q0": {"0": "q1", "1": "q0"},
      "q1": {"0": "q1", "1": "q2"},
      "q2": {"0": "q1", "1": "q0"}
    },
    "start_state": "q0",
    "accept_states": ["q2"],
    "reasoning": ""
  },
  "spec": {
    "logic_type": "ENDS_WITH",
    "target": "01",
    "alphabet": ["0", "1"],
    "children": [],
    "reasoning": null,
    "unverified": false
  },
  "performance": {"total_ms": 1.2, "analysis_ms": 0.8, "architecture_ms": 0.1, "validation_ms": 0.0}
}
```

A request that is not understood gets status 400 with the reason in `detail.error`.

### 2. `POST /reverse-engineer`
Upload a picture of a DFA state diagram (PNG, JPEG or WEBP, up to 10 MB) to read its machine.

**Request:** `multipart/form-data` with `file=@diagram.png`

**Response (200 OK):**
```json
{
  "success": true,
  "valid": false,
  "status": "needs_confirmation",
  "dfa": {
    "states": ["q0", "q1"],
    "alphabet": ["0", "1"],
    "transitions": {"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0"}},
    "start_state": "q0",
    "accept_states": ["q1"],
    "reasoning": ""
  },
  "problems": [
    {"code": "missing_arrow", "message": "No arrow for this symbol leaves this state, so such a string is rejected.",
     "state": "q1", "symbol": "1"}
  ],
  "grammar": null,
  "grammar_formatted": null,
  "examples": null,
  "message": "Read by AI and not compared with the image. Check every state and arrow against your picture, correct what is wrong, then confirm."
}
```

Missing arrows are listed, never filled in. A picture that does not give one DFA (two arrows for one symbol, an epsilon arrow, no start arrow, more than 30 states, not a diagram) gets status 422 with the reasons in `detail.problems`. A file that is not a picture gets 400, and 503 means no reader is configured or none answered.

### `POST /reverse-engineer/confirm`
Send the machine back after checking it. No model is used.

**Request:** `{"dfa": {"states": [...], "alphabet": [...], "start_state": "q0", "accept_states": [...], "transitions": {...}}}`

**Response (200 OK):** the same shape, with `"status": "confirmed_by_user"` and:

```json
{
  "grammar": {"S": ["0S", "1A"], "A": ["0S", ""]},
  "grammar_formatted": "Start symbol: S\nProductions:\n  S -> 0S | 1A\n  A -> 0S | ε",
  "examples": {"accepted": ["1", "01", "001", "101", "0001"], "rejected": ["", "0", "00", "10", "11"]}
}
```

`valid` stays `false`: the program never compares a machine with a picture.

### 3. Other endpoints

`POST /teaching/explain` takes the body of `/generate` (and an optional `level`) and returns the DFA with an explanation in words; the web page uses it. `POST /export/json` and `/export/dot` take the same body as `/generate` and return a file. `POST /oracle/verify` says which of your strings satisfy a condition and gives example strings. `GET /health` reports whether the service started.

---

## Testing

```bash
cd backend/src
python -m pytest tests/

cd ../../frontend
npm ci && npm run lint && npm test && npm run build
npm run test:browser    # needs Chrome or Edge
```

---

## Licences

The two fonts the web page uses are under the SIL Open Font License 1.1: see [frontend/public/fonts-licence.txt](frontend/public/fonts-licence.txt).

The project itself has no licence file yet, so no right to copy, change or reuse the code is granted by this repository.
