# Auto-DFA: Deterministic Finite Automaton Generator

Auto-DFA is a tool for formal language theory and automata computation. It turns English descriptions into Deterministic Finite Automata (DFA) with fixed rules, and reads DFA diagram images back into Right-Linear Regular Grammars with help from a vision model.

**Where AI is and is not used:** building a DFA from English uses no language model. The prompt is matched by hand-written patterns and the machine is constructed in ordinary code, so only the phrasings those patterns cover are understood. A vision model (Gemini or OpenRouter) is used only for image upload.

---

## Capabilities

* **English to DFA (Forward Pipeline)**: Parses supported English phrasings (e.g. "strings ending in '01'", "even number of 1s and divisible by 3") by rule and builds the state machine, which is then checked against the parsed specification.
* **Image to Grammar & Language (Reverse Pipeline)**: Ingests uploaded DFA diagram images, parses graph structure into strict schemas, derives formal Right-Linear Regular Grammars ($S \to aA, A \to \varepsilon$), and synthesizes natural language descriptions.
* **Separation of model and mathematics**: In the reverse pipeline the vision model only reads the picture and words the description; structure checks and the grammar are computed in code (DeterministicValidator, GrammarBuilder).
* **Deterministic Minimization & Composition**: Performs Hopcroft/BFS minimization, product construction (AND/OR/NOT), and truth oracle verification.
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
                                                          │
                                                          ▼
                                                     DFAOptimizer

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

"Agent" in these class names means a processing stage. `AnalystAgent` and `ArchitectAgent` do not call a model: `BaseAgent.call_ollama` is a placeholder that returns nothing. `VisionAgent` and `DescriberAgent` call Gemini or OpenRouter when `GEMINI_API_KEY` or `OPENROUTER_API_KEY` is set. The command-line tool (`main.py`) can additionally ask a local Ollama model to repair a DFA that fails validation; the REST API does not.

---

## Project Structure

```
toc_aiagent/
├── README.md                       # Project overview and quick start
├── DESIGN.md                       # Design tokens, palette, and style direction
├── docker-compose.yml              # Docker orchestration (V2 compatible)
├── .github/workflows/qa.yml        # CI test workflow
│
├── docs/                           # Architecture and operational guides
│   ├── architecture.md             # System design & bidirectional pipelines
│   ├── deployment.md               # Production deployment guide
│   ├── testing.md                  # Test suites and QA oracle framework
│   ├── changelog.md                # Version history and milestone logs
│   └── commit_history.md           # Repository commit record
│
├── backend/
│   ├── src/                        # FastAPI service and core engines
│   │   ├── api.py                  # REST API server (/generate, /reverse-engineer, /health)
│   │   ├── main.py                 # DFAGeneratorSystem orchestrator & lifecycle manager
│   │   ├── core/                   # Mathematical and agent modules
│   │   │   ├── models.py           # Pydantic schemas: LogicSpec, DFA
│   │   │   ├── grammar.py          # DFA to Right-Linear Grammar engine
│   │   │   ├── providers.py        # Gemini and OpenRouter vision providers
│   │   │   ├── agents.py           # Analyst, Architect, Vision, and Describer agents
│   │   │   ├── validator.py        # Graph integrity and semantic validation
│   │   │   ├── repair.py           # Optional Ollama repair, command line only
│   │   │   ├── optimizer.py        # State minimization (unreachable/dead state removal)
│   │   │   ├── product.py          # Product construction for AND/OR/NOT
│   │   │   ├── oracle.py           # Ground-truth test oracle
│   │   │   ├── normalizer.py       # Prompt pre-processing and synonym mapping
│   │   │   └── pattern_parser.py   # Atomic logic regex extractor
│   │   └── tests/                  # 421 unit and integration tests
│   └── requirements.txt            # Python dependencies
│
└── frontend/                       # React + Vite client interface
    ├── src/
    │   ├── App.jsx                 # Main application UI
    │   ├── App.css                 # Component layout and styling
    │   ├── index.css               # WCAG 2.1 AA design tokens
    │   └── components/
    │       ├── Canvas.jsx          # SVG visualization with pan and zoom
    │       └── ErrorBoundary.jsx   # Error fallback container
    └── package.json
```

---

## Core Modules

| Module | Location | Description |
| :--- | :--- | :--- |
| `api.py` | `backend/src/` | REST endpoints: `/generate`, `/reverse-engineer`, `/export/*`, `/oracle/verify` |
| `grammar.py` | `backend/src/core/` | Right-Linear Regular Grammar builder ($S \to aA, A \to \varepsilon$) |
| `providers.py` | `backend/src/core/` | Unified multimodal vision providers (Gemini, OpenRouter) |
| `agents.py` | `backend/src/core/` | Analyst, Architect, Vision, and Describer agent implementations |
| `validator.py` | `backend/src/core/` | Graph structural validation and truth simulation |
| `optimizer.py` | `backend/src/core/` | State minimization and reachability analysis |
| `product.py` | `backend/src/core/` | Product automata construction for boolean composition |
| `repair.py` | `backend/src/core/` | Optional Ollama-based repair of DFAs that fail validation (command line only) |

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
  "dfa": {
    "states": ["q0", "q1", "q2"],
    "alphabet": ["0", "1"],
    "transitions": {
      "q0": {"0": "q1", "1": "q0"},
      "q1": {"0": "q1", "1": "q2"},
      "q2": {"0": "q1", "1": "q0"}
    },
    "start_state": "q0",
    "accept_states": ["q2"]
  },
  "metrics": {
    "state_count": 3,
    "transition_count": 6
  }
}
```

### 2. `POST /reverse-engineer`
Upload a DFA state diagram image to extract its model, grammar, and description.

**Request:** `multipart/form-data` with `file=@diagram.png`

**Response (200 OK):**
```json
{
  "success": true,
  "valid": true,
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
  "description": "Accepts binary strings ending with 1."
}
```

---

## Testing

Run the full pytest suite:

```bash
cd backend/src
python -m pytest tests/ -v
```

**Test suite result:** `421 passed in 6.95s`
