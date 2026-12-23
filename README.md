# Auto-DFA: Deterministic Finite Automaton Generator

Auto-DFA is a tool for formal language theory and automata computation. It turns English descriptions into Deterministic Finite Automata (DFA) with fixed rules, and reads DFA diagram images back into Right-Linear Regular Grammars with help from a vision model.

**Where AI is and is not used:** building a DFA from English uses no language model. The prompt is matched by hand-written patterns and the machine is constructed in ordinary code, so only the phrasings those patterns cover are understood. A vision model (Gemini or OpenRouter) is used only for image upload.

---

## Capabilities

* **English to DFA (Forward Pipeline)**: Parses supported English phrasings (e.g. "strings ending in '01'", "even number of 1s and divisible by 3") by rule and builds the state machine, which is then checked against the parsed specification.
* **Image to Grammar & Language (Reverse Pipeline)**: Ingests uploaded DFA diagram images, parses graph structure into strict schemas, derives formal Right-Linear Regular Grammars ($S \to aA, A \to \varepsilon$), and synthesizes natural language descriptions.
* **Separation of model and mathematics**: In the reverse pipeline the vision model only reads the picture and words the description; structure checks and the grammar are computed in code (DeterministicValidator, GrammarBuilder).
* **Composition and checking**: Combines conditions (AND/OR/NOT) by product construction, minimizes the combined machine by partition refinement, and marks a DFA valid only after comparing it with the parsed specification on strings of every length.
* **Interactive Visualization**: Real-time SVG rendering with zoom, pan, touch gestures, and Graphviz DOT / JSON export formats.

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

=== Reverse Pipeline: Diagram Image to Grammar & Language (needs an API key) ===
[Diagram Image]
      │
      ▼
VisionAgent (Multimodal VLM) ──► DeterministicValidator (Structure Check)
      │
      ▼
GrammarBuilder (Deterministic Math: S -> aA, A -> ε)
      │
      ▼
DescriberAgent (Natural Language Synthesis)
```

"Agent" in these class names means a processing stage. `AnalystAgent` and `ArchitectAgent` do not call a model; a request the rules do not understand is refused. `VisionAgent` and `DescriberAgent` call Gemini or OpenRouter when `GEMINI_API_KEY` or `OPENROUTER_API_KEY` is set. The command-line tool (`main.py`) can additionally ask a local Ollama model to repair a DFA that fails validation; the REST API does not.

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
│       │   ├── vision.py           # VisionAgent and DescriberAgent (image upload)
│       │   ├── providers.py        # Gemini and OpenRouter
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
        ├── App.jsx                 # Root component
        ├── pages/GeneratorPage.jsx # Describe a language, see its DFA
        ├── components/             # PromptPanel, Canvas, Diagram, TransitionList, ErrorBoundary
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

Then open `http://localhost:5173`. For image upload, first copy `.env.example` to `.env` and set `GEMINI_API_KEY` or `OPENROUTER_API_KEY`.

**This setup is for one machine only.** It has no authentication, so the web page (5173) and the API (8000) are both published on `127.0.0.1` and other computers cannot reach them. Do not publish them more widely.

**Setting `API_KEY` breaks the web page.** The API then refuses protected requests (`/generate`, `/export/*`, `/reverse-engineer`, `/oracle/verify`) that lack a matching `X-API-Key` header, and the page sends none, so every request from it gets 401. Compose therefore does not pass `API_KEY` to the containers. This stays so until it is decided how the page logs in.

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
Upload a DFA state diagram image to extract its model, grammar, and description.

**Request:** `multipart/form-data` with `file=@diagram.png`

**Response (200 OK):**
```json
{
  "success": true,
  "valid": false,
  "dfa": {
    "states": ["q0", "q1"],
    "alphabet": ["0", "1"],
    "transitions": {
      "q0": {"0": "q0", "1": "q1"},
      "q1": {"0": "q0", "1": "q1"}
    },
    "start_state": "q0",
    "accept_states": ["q1"]
  },
  "grammar": {
    "S": ["0S", "1A"],
    "A": ["0S", "1A", ""]
  },
  "grammar_formatted": "Start symbol: S\nProductions:\n  S -> 0S | 1A\n  A -> 0S | 1A | ε",
  "description": "Accepts binary strings ending with 1.",
  "message": "The structure was checked, but the automaton was not compared with the image.",
  "error": null
}
```

`valid` is always `false` here: nothing compares the DFA with the picture.

### 3. Other endpoints

`POST /export/json` and `/export/dot` take the same body as `/generate` and return a file. `POST /oracle/verify` says which of your strings satisfy a condition and gives example strings. `GET /health` reports whether the service started.

---

## Testing

```bash
cd backend/src
python -m pytest tests/

cd ../../frontend
npm ci && npm run lint && npm test && npm run build
npm run test:browser    # needs Chrome or Edge
```
