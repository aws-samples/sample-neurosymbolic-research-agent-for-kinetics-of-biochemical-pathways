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
itself, and a second kiro-cli session turns the results (both textual outputs
and plots) into a human-readable research report. A large multimodal model
(LMM) that never sees those sessions then checks the report independently, and
kiro-cli fixes whatever the check finds.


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

3. a second kiro-cli session writes a report from the outputs (including the
plots) and reviews it against them. The engine adds the report's Appendices,
and an independent LMM check (Claude Opus) critiques the report. If it finds
problems, a further kiro-cli call fixes them.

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
   [BioModels](https://www.biomodels.org) models. The LLM is shown each model's
   description, which comes from its paper, and also what the model file
   actually contains: its species and its reactions. That matters because a
   paper can describe more than the published model contains. It is told to
   choose a model only if every molecule or gene that the question asks about
   is in that model's species, and otherwise to answer None, even if the
   paper's description mentions it. If no model qualifies, the system stops
   before it simulates anything and does not generate a report. The error says
   why, for example that ZntA is not a species in the zinc model. The chooser is
   an LLM, so this is a strong default and not a guarantee.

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
   - for a time course, run it until the reported species have settled: pick a
     duration that suits the model's timescale (not the example code's), have
     the program print a `Settling check: <species> settled=<yes|no> ...` line
     for each reported species, and double the duration and rerun while any
     species has not settled (at most 5 times). A species counts as settled
     when it changes by less than 0.1% of its largest value over the last 10%
     of the run;
   - critique the working program and its outputs (stdout and every plot)
     against the question: is it using the right model, clamping the right
     species, answering the question with the chosen analysis, and have the
     species settled?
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
   runs, not that it answers the question. The engine also reads the
   `Settling check` lines the simulation printed in this run. If any species is
   marked `settled=no`, the final event of the run names it. The engine only
   reads what the program printed: it cannot tell whether the program computed
   those lines honestly, and it does not complain when there are none, which is
   normal for a steady-state or sensitivity analysis.

5. A second kiro-cli session writes the report. The engine gives it a sandbox
   holding the evidence (`simulation.py`, `stdout.txt`, `stderr.txt` if any, and a
   copy of every plot) and a task (`task-templates/write-report.md`) that
   instructs it to open every plot, write `report.md` from that evidence, and
   then review it as a skeptical reader: does it answer the question, does
   every number match the stdout, every statement about the method match the
   code, every statement about a plot match the plot, and does anything it says
   about steady state match the `Settling check` lines? A report must not call
   values steady-state values when a species is marked `settled=no`. As in step
   3, these are instructions, not something the engine enforces. The engine
   enforces the time limit and that `report.md` exists afterwards. The session writes
   only the report body. The engine then adds the report's Appendices itself:
   the simulation's source code, stdout, stderr (if any) and every plot.

6. An independent check critiques the whole report. It is a separate LMM call
   (Claude Opus on Bedrock) that never sees kiro-cli's session, so unlike the
   reviews inside steps 3 and 5 it is not the author checking its own work. It
   asks whether the report answers the question and accurately reflects the
   simulation code and the stdout, including whether it says accurately if the
   simulation had settled. It is also told what the chosen model contains
   (its species and reactions) and checks that the model can answer the
   question and that no species is given an identity the model does not give it.
   The critic is given the plots as images, so
   it can check each figure and its caption. It has no tools, so the engine first
   checks every inline image link in the report itself and tells the critic
   which links load and which are broken.

7. An LLM inference categorizes the critique as “needs work” or “doesn’t need
   work”.

8. If the report needs work, a second kiro-cli call fixes it. It gets the
   critique and the same evidence, checks each point against the evidence, and
   edits `report.md` in place, so parts the critique did not question are not
   rewritten. If it believes a point is wrong, it leaves the text alone and
   explains why in `RESPONSE.md`. Then steps 6-8 repeat. The engine enforces a
   limit of 2 fix rounds (`MAX_REPORT_FIX_ROUNDS`). If the check still flags
   issues after that, the run fails: no report is delivered, the run ends with
   a `run_error` event of type `ReportCheckFailed` that carries the last
   critique and the path of the last draft, and both are saved in the run
   folder (the draft as the latest `report` artifact, the critique as
   `unresolved-report-critique`). Setting the environment variable
   `DELIVER_UNRESOLVED_REPORT=1` changes this: the report is delivered anyway,
   with a warning at the top of the report, the critique it did not resolve
   first in the Appendices, and a final progress event that says the check
   still flags issues and carries the critique. The critique is still saved as
   an artifact. After every fix the engine
   re-attaches its own Appendices, so a fix cannot drop or alter the source
   code, stdout or plots.

## Detailed architecture

The application has three layers:

- **Engine** (`engine.py`, `utils.py`) — The core research pipeline. Uses
  Strands Agents SDK with Claude (via Amazon Bedrock) for model and analysis
  selection and for the independent report check, and drives kiro-cli in
  headless mode for simulation code generation, execution and refinement, and
  for writing and fixing the report.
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
├── model-contents.yaml       # What each of those models contains (generated)
├── analysis-types.yaml       # Supported analysis types
├── example-code.yaml         # Example COPASI code per analysis type
├── assets/
│   ├── describe_curated_models.py  # Regenerates model-contents.yaml
│   └── draw_top_level_arch.py  # Regenerates top-level-arch.png
├── task-templates/
│   ├── write-copasi-code.md  # Task and workflow handed to kiro-cli for the simulation
│   ├── write-report.md       # Task for the kiro-cli session that writes the report
│   └── fix-report.md         # Task for the kiro-cli call that fixes a flagged report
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
   - Runs a second kiro-cli session that writes the report body and reviews it
     against the evidence, then attaches the Appendices itself
   - Checks the report independently (Claude Opus). If the check flags
     problems, a further kiro-cli call fixes them and the check runs again, at
     most 2 times
4. Each step emits structured events streamed to the frontend via SSE
5. The final HTML report renders in the bottom panel with tables, images, and collapsible sections

Each run's artifacts are written to `runs/<run_id>/`. The kiro-cli sessions work
in numbered sandboxes, `runs/<run_id>/<n>-sandbox/`. The simulation session's
holds `TASK.md`, `simulation.py`, `NOTES.md` and trial plots. The report
session's holds `TASK.md`, copies of the evidence (`simulation.py`, `stdout.txt`,
`stderr.txt` if any, `plots/`) and `report.md`. Each fix call gets its own
sandbox with the current `report.md` and the critique. The plots used in the
report come from the engine's final run and are saved in
`runs/<run_id>/plots/`.

## Configuration

- `curated-models.yaml` — BioModels IDs and descriptions available for selection
- `model-contents.yaml` — What each of those models actually contains (its
  species and reactions), which the model chooser reads alongside the
  descriptions. It is generated: after you add or change a model in
  `curated-models.yaml`, run `uv run python assets/describe_curated_models.py`
  to rebuild it (this downloads the models from BioModels). A test fails if the
  two files list different models.
- `analysis-types.yaml` — Analysis types the agent can perform
- `prompts.yaml` — LLM prompt templates for model/analysis selection and the
  independent report check
- `task-templates/write-copasi-code.md` — The task and workflow given to kiro-cli
  for the simulation
- `task-templates/write-report.md` and `task-templates/fix-report.md` — The
  tasks given to kiro-cli for writing the report and for fixing it after the
  independent check
- `engine.py` constants: `model_id`, `MAX_FIX_ATTEMPTS`,
  `MAX_CODE_CRITIQUE_ITERATIONS` and `MAX_REPORT_SELF_REVIEW_ROUNDS` (these
  three are written into the tasks as limits kiro-cli is asked to respect; the
  engine does not enforce them), and `MAX_REPORT_FIX_ROUNDS` (the number of
  kiro-cli fix calls after the independent check, default 2; the engine
  enforces this one)
- `KIRO_TIMEOUT_SECS` environment variable — Time limit for each kiro-cli
  session or call (default 1800)
- `DELIVER_UNRESOLVED_REPORT` environment variable — What happens when the
  independent check still flags the report after the fix rounds. Unset (the
  default), the run fails. Set to `1` (or `true`, `yes`, `on`), the report is
  delivered anyway with a warning at the top of the report and a final progress
  event that says the check still flags issues. The check is an LLM and can be
  wrong, so this setting trades a possible false alarm for a possibly
  unreliable report.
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
kiro-cli nor AWS access. They check the tasks given to kiro-cli and how its
output is read back, the engine's final run of the simulation, plot upload and
link settings, what the report sessions are given, the engine-enforced limit on
fix rounds, that the report's Appendices survive a fix and render as code blocks
(including code that itself contains backtick fences), the flagging of
unsettled species, the `DELIVER_UNRESOLVED_REPORT` setting, the warning at the
top of a report that goes out with open warnings (and that the critic and
kiro-cli never see it), what the independent critic is given (plots, the
model's contents and link-check results), what the model chooser is shown and what a refusal does
(the real LLM's choices are not tested here), and the progress events the
frontend receives.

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

**`I don't have an applicable model; sorry. ...`** (a `run_error` after the "Model
Selection" step, with no simulation run) — the model chooser found that none of
the curated models contains what your question asks about. The text after the
semicolon is the chooser's reason, usually the missing species, for example that
ZntA is not a species in the zinc model even though that model's paper mentions
it. Ask about something the models contain (their species and reactions are in
`model-contents.yaml`), or add a suitable model: put it in `curated-models.yaml`
and run `uv run python assets/describe_curated_models.py`. If you think the
refusal is wrong, the chooser's full reasoning is in
`runs/<run_id>/*_choose-model-resp.txt`.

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

**`kiro-cli (exit code ...) did not produce report.md`** — a report session or
fix call ended without writing `report.md` (for example kiro-cli failed to
start or was interrupted). Its output is in `runs/<run_id>/*_kiro-cli-stdout.txt`
and `*_kiro-cli-stderr.txt`. A timeout alone does not cause this: the latest
`report.md` is used if there is one.

**`ReportCheckFailed: The independent check still flags issues with the report after
2 fix rounds, so the run failed`** (a `run_error` event) — the report was
written and fixed the maximum number of times (`MAX_REPORT_FIX_ROUNDS`), and the
independent check still found problems, so no report is delivered. The message
holds the last critique and the path of the last draft
(`runs/<run_id>/<n>_report.md`, with its `.html`). The critique is also saved as
`runs/<run_id>/*_unresolved-report-critique.md`. Read the critique against the
draft. The check can be wrong, and kiro-cli may have rejected a point for a good
reason: its reasons are in `*_fix_report-response.md`. If the critique is wrong,
the draft is usable as it stands. To allow more fix rounds, raise
`MAX_REPORT_FIX_ROUNDS` in `engine.py`. To deliver such reports instead of
failing, set `DELIVER_UNRESOLVED_REPORT=1` before starting the backend.

**`Final report ready, but the independent check still flags issues`** (the last
progress event of a run, only with `DELIVER_UNRESOLVED_REPORT` set) — the report
was delivered, but the independent check still found problems after the fix
rounds. The report starts with a warning block that says so, and its Appendices
begin with the critique (as a text block), so the warning travels with the
report if it is copied out of the run folder. The event carries the critique
too, and the same text is in `runs/<run_id>/*_unresolved-report-critique.md`.
Read the critique against the report before relying on the report. The event
and the warning can also name unsettled species, joined by "and". The warning
and the critique appendix are added after the checks, so the latest
`runs/<run_id>/<n>_report.md` is the version that was delivered.

**`Final report ready, but N species had not settled in the final run (...)`**
(the last progress event of a run) — the simulation's own `Settling check` lines
mark those species `settled=no`, so their final values are not steady-state
values. The event lists each species with its change over the last 10% of the
run, and the same list is in `runs/<run_id>/*_unsettled-species.txt`. The report
should say so too, but check that it does: the engine also puts a warning block
at the top of the report that names the species. The usual causes are a very slow
process, an oscillation, or kiro-cli stopping at its limit of 5 duration
doublings. Unlike a failed check, this does not fail the run: the report is
delivered.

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