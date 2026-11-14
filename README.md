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
appropriate [BioModels](https://www.biomodels.org) models, and a single
[kiro-cli](https://kiro.dev/cli/) session to write, run, fix, critique, and
refine COPASI simulation code. The system then executes the final simulation
itself and uses a large multimodal model (LMM) to convert the results of the
simulation (both textual outputs and plots) into a human-readable research
report.


## Background 
According to Accenture[^1], companies with AI-led processes achieve 2.5x higher
revenue growth, 2.4x greater productivity, and 3.3x greater success at scaling
generative AI use cases. Also, McKinsey research[^2] indicates that generative
AI has the potential to automate work activities that absorb 60 to 70 percent
of employees' time today. ChatGPT Enterprise users report 40-60 minutes of saved
time per day thanks to AI use[^3]. Data science, engineering and communications
workers save more than average at 60-80 minutes per day. 

## The problem 
In domains like healthcare and life sciences, accuracy is critical. For example, if a clinical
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

1. kiro-cli is instructed to write Python code that builds a simulation to
answer the question, run it, fix it, critique its outputs (including the
plots), and refine it until it answers the question. This runs as one kiro-cli
session.

2. the engine executes the final Python code itself and gathers up its outputs
(stdout, stderr, generated plots).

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

The following diagram shows the high-level architecture of this solution (the
step numbers match the list below): 

![high level architecture](top-level-arch.png)

This framework has the following main components: 

1. An LLM inference determines which model is most appropriate for the given
   question. The available models are chosen from a set of curated
   [BioModels](https://www.biomodels.org) models. If no model is appropriate,
   then the system exits and doesn’t generate a summary report.

2. An LLM inference determines which analysis type is most appropriate for
   this question. The system has a database of analysis types and a short
   description of each. Examples of analysis types are a knock-out analysis and
   a sensitivity analysis. If no analysis type is appropriate, then the system
   exits.

3. A single kiro-cli session builds the simulation. The engine fills in a task
   (`task-templates/write-copasi-code.md`) with the question, the chosen model
   and analysis type, example code, and the exact command to run the
   simulation, then starts kiro-cli once in headless mode with all tools
   trusted. The task instructs kiro-cli to:
   - write a Python program that uses the COPASI Python bindings
     (`copasi-basico`) to build and run a simulation, with informative stdout
     and useful plots (e.g. of a species concentration against time);
   - run the program and fix low-level problems such as stack traces or a
     non-zero exit code (at most 10 fix attempts);
   - critique the working program and its outputs (stdout and every plot)
     against the question: is it using the right model, clamping the right
     species, and answering the question with the chosen analysis?
   - update the program to address its critique and repeat (at most 5 critique
     rounds);
   - write its final critique, including remaining limitations, to `NOTES.md`.

   These steps are instructions to kiro-cli, not something the engine
   enforces: the engine does not count fix attempts or critique rounds, and
   cannot see inside the session. What it does enforce is a time limit
   (`KIRO_TIMEOUT_SECS`, 30 minutes by default; if the session times out, the
   latest `simulation.py` is used anyway) and that `simulation.py` exists when
   the session ends. A missing `NOTES.md` is tolerated. The critique here is
   kiro-cli reviewing its own work, not an independent reviewer. The
   independent check on the simulation is step 4.

4. The engine runs the final program itself, so the report rests on a run the
   engine observed directly rather than on kiro-cli's account of it. The outputs
   (stdout, stderr, generated plot files) are kept for the later steps. If this
   run fails, the system stops without writing a report. This is the only
   check of the simulation that the engine enforces. It confirms that the code
   runs, not that it answers the question.

5. An LMM generates a summary report from the stdout of the final run along
   with its plots (such as plots of species concentration vs. time). The system
   uses an LMM, rather than an LLM, so it can analyze the plots. The engine then
   adds the report's Appendices itself: the simulation's source code, stdout,
   stderr (if any) and every plot.

6. An LMM critiques the (markdown) report relative to the original question,
   the simulation code and the simulation outputs: does the summary accurately
   summarize the simulation that was actually run? The critic is given the
   plots as images, so it can check each figure and its caption. It has no
   tools, so the engine first checks every inline image link in the report
   itself and tells the critic which links load and which are broken.

7. An LLM inference categorizes the critique as “needs work” or “doesn’t need
   work”.

8. If the report needs work, an LLM implements the improvements detailed in the
   critique, and steps 6-8 repeat (up to 5 rounds). After each rewrite the
   engine re-attaches its own Appendices, so a rewrite cannot drop or alter the
   source code, stdout or plots.

## Detailed architecture

The application has three layers:

- **Engine** (`engine.py`, `utils.py`) — The core research pipeline. Uses
  Strands Agents SDK with Claude (via Amazon Bedrock) for model and analysis
  selection and report writing, and drives kiro-cli in headless mode for
  simulation code generation, execution, and refinement.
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
├── assets/
│   └── draw_top_level_arch.py  # Regenerates top-level-arch.png
├── task-templates/
│   └── write-copasi-code.md  # Task and workflow handed to kiro-cli
├── tests/                    # pytest suite (kiro-cli and Bedrock stubbed)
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
- [uv](https://docs.astral.sh/uv/) 0.7 (Python package manager). If `uv` is not
  installed yet, step 1 below installs it.
- [kiro-cli](https://kiro.dev/cli/) (AI coding agent, used for code generation)
- AWS credentials configured with access to Amazon Bedrock (Claude), plus S3
  write access if you set `PLOTS_BUCKET`. Check them with
  `aws sts get-caller-identity`.
- `KIRO_API_KEY` environment variable set (for kiro-cli headless mode)

## Getting Started

### 1. Install uv

Skip this step if `uv --version` already prints a version.

```bash
# macOS and Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# or, on macOS with Homebrew
brew install uv
```

On Windows, run this in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

The installer may add uv to your shell profile, and that only takes effect in a
new terminal. Open a new terminal window and check:

```bash
uv --version
```

If that prints `command not found`, see [Troubleshooting](#troubleshooting).
Other install methods (pip, pipx, WinGet, Scoop) are in the
[uv installation guide](https://docs.astral.sh/uv/getting-started/installation/).

### 2. Install kiro-cli

```bash
curl -fsSL https://cli.kiro.dev/install | bash
```

Set your API key (get one from [app.kiro.dev](https://app.kiro.dev)):

```bash
export KIRO_API_KEY="your-api-key-here"
```

### 3. Install Python dependencies

```bash
uv sync
uv add watchfiles  # enables --reload-exclude for uvicorn
```

### 4. Install frontend dependencies

```bash
cd frontend
npm install
```

### 5. Configure AWS credentials for the backend

The backend needs AWS credentials. It calls Amazon Bedrock from the machine it
runs on (for example to choose the model and the analysis), so the terminal that
starts it must have working credentials, with access to the Claude model named
by `model_id` in `engine.py`. Streaming is required, so the identity
needs `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream`. If you
set `PLOTS_BUCKET`, it also needs write access to that S3 bucket. The kiro-cli
API key from step 2 is separate and does not cover this.

Check which identity AWS sees from that terminal:

```bash
aws sts get-caller-identity   # add --profile <name> if you use a named profile
```

If you use a named profile, select it with `export AWS_PROFILE=<name>`. A run
without working credentials fails at its first step, "Model Selection". See
[Troubleshooting](#troubleshooting) if you get "The security token included in
the request is invalid".

### 6. Start the backend

Start it from the same terminal, so that it picks up those credentials.

```bash
uv run uvicorn backend.app:app --reload --port 8000 --reload-exclude 'runs/'
```

### 7. Start the frontend (separate terminal)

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
   - Runs one kiro-cli session, instructed to write, run, fix, critique and
     refine the COPASI/Python simulation code
   - Runs the final simulation itself
   - Generates a markdown summary report and attaches its Appendices
   - Iteratively critiques and improves the report, re-attaching the
     Appendices after each rewrite
4. Each step emits structured events streamed to the frontend via SSE
5. The final HTML report renders in the bottom panel with tables, images, and collapsible sections

Each run's artifacts are written to `runs/<run_id>/`. The kiro-cli session works
in `runs/<run_id>/<n>-sandbox/` (its `TASK.md`, `simulation.py`, `NOTES.md` and
trial plots); the plots used in the report come from the engine's final run and
are saved in `runs/<run_id>/plots/`.

## Configuration

- `curated-models.yaml` — BioModels IDs and descriptions available for selection
- `analysis-types.yaml` — Analysis types the agent can perform
- `prompts.yaml` — LLM prompt templates for model/analysis selection and the report
- `task-templates/write-copasi-code.md` — The task and workflow given to kiro-cli
- `engine.py` constants: `model_id`, `MAX_FIX_ATTEMPTS`,
  `MAX_CODE_CRITIQUE_ITERATIONS` (the last two are written into the task as
  limits kiro-cli is asked to respect; the engine does not enforce them)
- `KIRO_TIMEOUT_SECS` environment variable — Time limit for the kiro-cli session
  (default 1800)
- `PLOTS_BUCKET` environment variable — Optional S3 bucket. When set, report
  plots are uploaded to `s3://$PLOTS_BUCKET/plots/<file>.png`. When unset
  (the default), nothing is uploaded.
- `PLOTS_BASE_URL` environment variable — Base URL for plot links in the report;
  `{run_id}` is replaced with the run's ID. The default,
  `http://localhost:8000/runs/{run_id}/plots/`, serves plots from the backend.
  To serve them from a CloudFront distribution in front of `PLOTS_BUCKET`, set
  it to `https://<distribution>.cloudfront.net/plots/`.

Generated simulations save their plots to the directory in the `PLOTS_DIR`
environment variable, which the engine sets for every run.

## Testing

```bash
uv run --with pytest pytest tests
```

The tests replace kiro-cli and Bedrock with stubs, so they need neither
kiro-cli nor AWS access. They check the task given to kiro-cli, how its output
is read back, the engine's final run of the simulation, plot upload and link
settings, that the report's Appendices survive the critique loop, and what the
report critic is given (plots and link-check results).

To regenerate `top-level-arch.png` after changing the pipeline, edit and run:

```bash
uv run python assets/draw_top_level_arch.py top-level-arch.png
```

## Troubleshooting

**`UnrecognizedClientException ... The security token included in the request is invalid`**
(the run fails at the "Model Selection" step, because that is the first call to
Amazon Bedrock) — AWS rejected your credentials. The usual causes are credentials
that have expired, or an old `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` or
`AWS_SESSION_TOKEN` still set in the terminal that started the backend. boto3
checks those environment variables before it looks at profiles, IAM Identity
Center (SSO) and the shared credentials file, so stale values there win over a
profile you have just refreshed. In the terminal that runs the backend, check
which identity AWS sees:

```bash
aws sts get-caller-identity   # add --profile <name> if you use a named profile
```

If that fails too, refresh your credentials (for an SSO profile,
`aws sso login --profile <name>`), or clear the stale variables:

```bash
unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
```

To use a named profile, run `export AWS_PROFILE=<name>` first. Then restart the
backend from the same terminal, so that it reads the corrected credentials.

**`zsh: command not found: uv`** (or `bash: uv: command not found`) — uv is not
installed, or it is installed but your current terminal has not picked it up.
Install it with step 1 of [Getting Started](#getting-started). The installer may
add uv to your shell profile, and a profile change only applies to new terminal
windows, so open a new one and run `uv --version`. If it is still not found, the
folder the installer put uv in is not on your `PATH`: add that folder to your
`PATH`, or install with Homebrew (`brew install uv`) instead.

**`AccessDeniedException ... not authorized to perform: bedrock:InvokeModelWithResponseStream`**
— the Strands agents stream their responses, so your AWS identity needs
`bedrock:InvokeModelWithResponseStream` as well as `bedrock:InvokeModel` on the
model in `engine.py` (`model_id`). For a `global.` inference profile, allow both
the inference profile and the underlying foundation model.

**`kiro-cli (exit code ...) did not produce simulation.py`** — kiro-cli could not
run or exited early. Check that `kiro-cli` is on `PATH` and that `KIRO_API_KEY`
is set (or that you are logged in with `kiro-cli login`). Its full output is in
`runs/<run_id>/*_kiro-cli-stdout.txt` and `*_kiro-cli-stderr.txt`.

**`[kiro-cli timed out after 1800s]` in the kiro-cli stderr artifact** — the
session ran out of time. The engine still uses the latest `simulation.py`. For
slow models, raise `KIRO_TIMEOUT_SECS`.

**`Final simulation from kiro-cli failed: ...`** — kiro-cli finished, but the
engine's own run of `simulation.py` exited non-zero, so no report was written.
Read `runs/<run_id>/<n>-sandbox/NOTES.md` and the `*_run-python-code.yaml`
artifact for the error.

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