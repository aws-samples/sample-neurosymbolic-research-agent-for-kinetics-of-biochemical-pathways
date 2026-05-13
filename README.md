# Neurosymbolic research agent that is expert in biological pathways

One roadblock to the broad adoption of Generative AI agentic systems (such as
research agents) is the fact that they hallucinate (make up "facts") and reason
incorrectly. This is particularly acute in regulated domains like healthcare,
life sciences, or finance where inaccurate responses are costly. We show here
how to build agentic research agents whose responses are _provably correct_.

In particular, we show how to build a
[neurosymbolic](https://en.wikipedia.org/wiki/Neuro-symbolic_AI) research
agent that answers natural language questions about biological pathways by
designing, building, and executing [COPASI](https://copasi.org) simulations.
The research agent uses a large language model (LLM) to select appropriate
[BioModels](https://www.biomodels.org) models, and to generate, critique,
and refine COPASI simulation code. They system then executes
this simulation and then uses a large multimodal model (LMM) to convert
the results of the simulation (both stdout and generated plots) into a
human-readable research report.

To be concrete, this work shows how to build a neurosymbolic research agent
that can provide *provably correct* answers to questions like 

**Question:** What are the parts of the heart?

**Answer:** The human heart is a four-chambered muscular organ comprising the
          right/left atria (upper chambers) and right/left ventricles (lower
          chambers). It includes four valves (tricuspid, pulmonary, mitral, 
          aortic) to control flow, the septum dividing the sides, and major
          vessels like the vena cava and aorta to pump blood.

**Question:** Does TP53 interact with DNA?

**Answer:** Yes, it has DNA-binding transcription factor activity.

**Question:** What are all the specific sub-types and variations of Pneumonia?

**Answer:** Pneumonia is classified by its cause, where it was acquired, and which
          part of the lung it affects. The main types are bacterial, viral,
          fungal, and aspiration pneumonia.

The framework described herein builds agentic systems that answers questions
like these _accurately_. It does so by switching out the LLM reasoner (which 
makes mistakes) with an ontological reasoner (which is provably correct).

## Background 
According to Accenture[^1], companies with AI-led processes achieve 2.5x higher
revenue growth, 2.4x greater productivity, and 3.3x greater success at scaling
generative AI use cases. Also, McKinsey research[^2] indicates that generative
AI has the potential to automate work activities that absorb 60 to 70 percent
of employees' time today. ChatGPT Enterprise users report 40-60 minutes of saved
time per day thanks to AI use[^3]. Data science, engineering and communications
workers save more than average at 60-80 minutes per day. 

## The problem 
In domains like healthcare, accuracy is critical. For example, if a clinical
application says that “Patient X’s most recent blood pressure was 300/80” and
this is not true, then providers and patients will rightly not trust it and,
equally rightly, will not use it. Worse, patients could be harmed. 

Unfortunately, state-of-the-art large language models (LLMs) and large
multimodal models (LMMs), while showing a masterful display of the syntax
of natural (and formal) languages, still hallucinate and reason incorrectly. Despite
the industry’s reliance on the now-discredited scaling laws[^4], and even
though today’s models are more powerful and capable than models of even 6
months ago, the latest models still consistently hallucinate (and, on some
metrics, they hallucinate worse[^5] than older models).

For us to trust Generative AI chatbots, we must trust that these applications
are accurate. The industry’s current reliance on scaling laws (i.e., using the
same technology but using more parameters, training for longer, and on more data)
has not yet provided us a reliable path towards trustworthy systems with fewer
hallucinations and reasoning errors. 

We can see this problem across industries. An MIT study[^6], for example, found
that “95% of generative AI pilots fail”. According to Cap Gemini[^7], “trust in
fully autonomous AI agents has dropped sharply, from 43% to 27% in [the year
ending mid-2025]”. 

These concerns are heightened in regulated industries such as healthcare, 
life sciences, or finance because the cost of an error is higher than in
many other domains.

## Introduction

This project describes a framework for building neurosymbolic research agents
(asynchronous chatbots) that can accurately answer questions based on the
kinetics of biochemical pathways. Rather than relying solely on an LLM to
generate answers (which risks hallucinations), the system uses a hybrid
approach:

1. a set of LLM inferences (including kiro-cli) generates Python code that
builds a simulation to answer the question.

2. the generated Python code is executed and we gather up its outputs (stdout,
stderr, generated plots).

3. an LMM inference analyzes the outputs (including the plots) to produce a
summary report.

We here demonstrate this system with working code



## Architecture

The application has three layers:

- **Engine** (`engine.py`, `utils.py`) — The core research pipeline. Uses Strands Agents SDK with Claude (via Amazon Bedrock) to orchestrate multi-step LLM reasoning, code generation, execution, and report writing.
- **Backend** (`backend/`) — A FastAPI server that wraps the engine, emitting structured JSON events over Server-Sent Events (SSE) so the frontend can show real-time progress.
- **Frontend** (`frontend/`) — A React + TypeScript (Vite) single-page app with three resizable panels: question input, event log, and rendered report.

## Project Structure

```
├── engine.py                 # ReportGenerator class — the core pipeline
├── utils.py                  # Helpers: Bedrock calls, S3, YAML, code execution
├── prompts.yaml              # LLM prompt templates
├── curated-models.yaml       # Available BioModels models
├── analysis-types.yaml       # Supported analysis types
├── example-code.yaml         # Example COPASI code per analysis type
├── requirements.txt          # Python dependencies
├── pyproject.toml            # uv project config
├── amplify.yml               # AWS Amplify build spec
├── backend/
│   ├── __init__.py
│   ├── app.py                # FastAPI app with POST /api/run SSE endpoint
│   ├── models.py             # Pydantic models (Event, RunRequest, etc.)
│   ├── event_adapter.py      # InstrumentedReportGenerator subclass + async bridge
│   └── run_manager.py        # Orchestrates engine run → SSE stream
├── frontend/
│   ├── package.json
│   ├── vite.config.ts        # Vite config with /api proxy to backend
│   ├── index.html
│   └── src/
│       ├── App.tsx           # Three-panel layout with drag dividers
│       ├── App.css
│       ├── components/
│       │   ├── QuestionInput.tsx   # Textarea + Start Research + History
│       │   ├── EventPanel.tsx      # Scrollable event list
│       │   ├── EventCard.tsx       # Collapsible event card
│       │   ├── ReportPanel.tsx     # HTML report renderer
│       │   └── DragDivider.tsx     # Resizable panel divider
│       ├── hooks/
│       │   └── useRunStream.ts     # SSE connection + state management
│       ├── types/
│       │   └── events.ts          # TypeScript event interfaces
│       └── api/
│           └── client.ts          # POST /api/run fetch wrapper
└── runs/                     # Generated at runtime — run artifacts
```

## Prerequisites

- Python 3.11+
- Node.js 18+
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- AWS credentials configured with access to Amazon Bedrock (Claude) and S3

## Getting Started

### 1. Install Python dependencies

```bash
uv sync
```

### 2. Install frontend dependencies

```bash
cd frontend
npm install
```

### 3. Start the backend

```bash
uv run uvicorn backend.app:app --reload --port 8000
```

### 4. Start the frontend (separate terminal)

```bash
cd frontend
npm run dev
```

The frontend runs on `http://localhost:5173` and proxies `/api` requests to the backend on port 8000.

## How It Works

1. You type a research question (e.g., "What happens if I knock out MK in the MAPK cascade?")
2. The backend instantiates `ReportGenerator` and calls `generate()`
3. The pipeline:
   - Selects a BioModels model via LLM
   - Chooses an analysis type via LLM
   - Generates COPASI/Python simulation code via LLM
   - Executes the code, auto-fixing errors (up to 10 attempts)
   - Iteratively critiques and improves the code
   - Generates a markdown summary report
   - Iteratively critiques and improves the report
4. Each step emits structured events streamed to the frontend via SSE
5. The final HTML report renders in the bottom panel with tables, images, and collapsible sections

## Configuration

- `curated-models.yaml` — BioModels IDs and descriptions available for selection
- `analysis-types.yaml` — Analysis types the agent can perform
- `prompts.yaml` — All LLM prompt templates
- `engine.py` constants: `model_id`, `BUCKET`, `CLOUDFRONT_BASE`
