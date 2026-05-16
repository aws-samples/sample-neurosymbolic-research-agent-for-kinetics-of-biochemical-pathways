# A neurosymbolic research agent that is expert in the kinetics of biological pathways

One roadblock to the broad adoption of Generative AI agentic systems (such as
research agents) is the fact that they hallucinate (make up "facts") and reason
incorrectly. This is particularly acute in regulated domains like healthcare,
life sciences, or finance where inaccurate responses are costly. We show here
how to build agentic research agents whose responses are _provably correct_.

This work shows how to build a neurosymbolic research agent that can provide
*provably correct* answers to questions like 

1. What is the effect of knocking out MK, and ONLY MK, in the MAPK cascade?  

2. I'm interested in the MAPK cascade. Is it true that the steady-state
   concentration of the activated signal, phosphorylated MAPK (MAPK-PP), is most
   sensitive to the concentration of the initial trigger, MAPKKK activator,
   rather than internal phosphatase levels ?

3. In the zinc homeostasis system in E. coli, what is the temporal
   response of ZntA expression to a sudden pulse of extracellular zinc? 

4. In the zinc homeostasis system in E. coli, what is the temporal
   response of ZntA expression to a sudden pulse of intracellular zinc? 

For example, consider question \#1: the system will first determine that this is
a knock-out analysis. It will then build a [COPASI](https://copasi.org)
simulation that knocks out an appropriate species and then generates time-course
plots for the other species. By analyzing these plots (the output of the
simulation) the system can generate a summary report.

In particular, we show how to build a
[neurosymbolic](https://en.wikipedia.org/wiki/Neuro-symbolic_AI) research agent
that answers natural language questions about the kinetics of biological
pathways by designing, building, and executing [COPASI](https://copasi.org)
simulations. The research agent uses a large language model (LLM) to select
appropriate [BioModels](https://www.biomodels.org) models, and both an LLM and
[kiro-cli](https://kiro.dev/cli/) to generate, critique, and refine COPASI
simulation code. They system then executes this simulation and then uses a large
multimodal model (LMM) to convert the results of the simulation (both textual
outputs and plots) into a human-readable research report.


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
(asynchronous non-conversational chatbots) that can accurately answer questions
based on the kinetics of biochemical pathways. Rather than relying solely on an
LLM to generate answers (which risks hallucinations), the system uses a hybrid
approach:

1. kiro-cli generates, critiques and fixes Python code that
builds a simulation that answers the question.

2. the generated Python code is executed and we gather up its outputs (stdout,
stderr, generated plots).

3. an LMM inference analyzes the outputs (including the plots) to produce a
summary report.

Our goal is to build a reliable system (an accurate GenAI application) from a
hybrid collection of unreliable components (LLMs that hallucinate and reason
incorrectly, simulations that are difficult to create). 

We here demonstrate this system with working code.

## Architecture

We will hereafter discuss the framework in detail; it creates neurosymbolic
research agents that use a simulator to generate more accurate answers to
questions. We focus here on one particular simulator,
[COPASI](https://copasi.org), that simulates the kinetics of biochemical
pathways. The work described here can easily be extended to other simulators.  

The following diagram shows the high-level architecture of this solution: 

![high level architecture](top-level-arch.png)

This framework has the following main components: 

1. An LLM inference determines which model is most appropriate for the given
   question. The available models are chosen from a set of curated
   [BioModels](https://www.biomodels.org) models. If no model is appropriate,
   then the system exits and doesn’t generate a summary report.

2. An LLM inference determines which model is most appropriate for this
   question. The system has a database of analysis types and a short description
   of each. Examples of analysis types are a knock-out analysis and a
   sensitivity analysis. If no analysis type is appropriate, then the system
   exits.

3. Kiro-cli generates the first draft of a Python program that builds and runs a
simulation to answer the given question. The LLM is instructed to generate a
program whose output (stdout) is informative and to also generate useful plots
(e.g. of a species concentration against time).

4. A Python virtual machine (along with Python bindings for the COPASI [42]
biochemical kinetics simulation) to execute the given Python code. The outputs
of the execution (stdout, stderr, generated plot files) are retrieved for use by
later steps.

5. If necessary (based on the outputs from step 4), an LLM inference
fixes the Python code (given stdout, stderr). This step focusses on low level
issues where the program either generates a stack backtrace or a non-zero exit
code. In later steps, we will see a critique that is also generated: the
critique is different in that focuses on what the program does, higher-level
issues, rather than whether it executes without errors.

6. An LMM (Opus 4.6) inference critiques the Python code and its outputs
   (stdout, stderr, plots) with respect to the given question. (It uses an LMM,
   rather than an LLM, to analyze any plots that are generated.) The critique is
   different from the above code fixing: code fixing is for fixing lower-level
   errors in the code (e.g., stack traces); the critique assumes that the code
   works and focusses more on whether it usefully answers the original question.

7. An LLM inference categorizes a critique as either “needs more work” or
   “doesn’t need more work”. This indicates whether the system is finished
   (“doesn’t need more work”) or if it needs to keep iterating and improving
   this code (“needs more work”).

8. Kiro-cli takes the critique and updates the Python code based on the
   suggested improvements in the critique.

9. Finally, when the system has produced code that doesn’t need fixing and whose
   critique suggests no more work, it uses an LMM to generate a summary HTML
   report. This report is based on the stdout of the running code along with any
   generated plots (such as plots of species concentration vs. Time). The system
   uses an LMM, rather than an LLM, to analyze plots that are generated by the
   simulation.

10. The (markdown) report produced from the previous step is critiqued relative
    to the original question, the simulation code and the simulation outputs
    (stdout, plots): does the summary accurately summarize the actual simulation
    that was run?

11. Next an LLM inference categorizes the critique as “needs work”/”doesn’t need
    work” (this is similar to step 7).

12. If the previous step indicates that the current summary report needs work,
    then we implement the improvements detailed in the critique. 

## Detailed architecture

The application has three layers:

- **Engine** (`engine.py`, `utils.py`) — The core research pipeline. Uses
  Strands Agents SDK with Claude (via Amazon Bedrock) to orchestrate multi-step
  LLM reasoning, code generation, execution, and report writing.
- **Backend** (`backend/`) — A FastAPI server that wraps the engine, emitting
  structured JSON events over Server-Sent Events (SSE) so the frontend can show
  real-time progress.
- **Frontend** (`frontend/`) — A React + TypeScript (Vite) single-page app with
  three resizable panels: question input, event log, and rendered report.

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
- [uv](https://docs.astral.sh/uv/) 0.7 (Python package manager)
- [kiro-cli](https://kiro.dev/cli/) (AI coding agent, used for code generation)
- AWS credentials configured with access to Amazon Bedrock (Claude) and S3
- `KIRO_API_KEY` environment variable set (for kiro-cli headless mode)

## Getting Started

### 1. Install kiro-cli

```bash
curl -fsSL https://cli.kiro.dev/install | bash
```

Set your API key (get one from [app.kiro.dev](https://app.kiro.dev)):

```bash
export KIRO_API_KEY="your-api-key-here"
```

### 2. Install Python dependencies

```bash
uv sync
uv add watchfiles  # enables --reload-exclude for uvicorn
```

### 3. Install frontend dependencies

```bash
cd frontend
npm install
```

### 4. Start the backend

```bash
uv run uvicorn backend.app:app --reload --port 8000 --reload-exclude 'runs/'
```

### 5. Start the frontend (separate terminal)

```bash
cd frontend
npm run dev
```

The frontend runs on `http://localhost:5173` and proxies `/api` requests to the backend on port 8000.

## How It Works

For detailed architecture diagrams and component descriptions, see [architecture.md](architecture.md).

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

## Screenshots

The following screenshots show a sample run, the final summary report is [here](assets/sample-run-final-summary-report.md).

This is the initial screen:

![first screenshot](assets/sample-run-initial-screenshot.png)

After entering a question in the text box, the middle panel showing the
ongoing progress:

![second screenshot](assets/sample-run-mid-screenshot.png)

Finally, when the answer is ready the summary report is shown in the bottom panel. The full report is [here](assets/sample-run-final-summary-report.md):

![third screenshot](assets/sample-run-final-screenshot.png)


## Security

See [CONTRIBUTING](CONTRIBUTING.md#security-issue-notifications) for more information.

## License

This library is licensed under the MIT-0 License. See the [LICENSE](LICENSE) file.


[^1]: https://www.accenture.com/us-en/insights/strategic-managed-services/reinvent-operations-with-genai?c=acn_glb_aipoweredoperatmediarelations_14200178&n=mrl_0924
[^2]: https://www.mckinsey.com/capabilities/tech-and-ai/our-insights/the-economic-potential-of-generative-ai-the-next-productivity-frontier
[^3]: https://www.exponentialview.co/p/2025-in-25-stats
[^4]: https://arxiv.org/pdf/2001.08361
[^5]: https://www.nytimes.com/2025/05/05/technology/ai-hallucinations-chatgpt-google.html
[^6]: https://www.ciodive.com/news/why-enterprise-ai-pilots-fail/808751/
[^7]: https://www.capgemini.com/us-en/news/press-releases/trust-and-human-ai-collaboration-set-to-define-the-next-era-of-agentic-ai-unlocking-450-billion-opportunity-by-2028/