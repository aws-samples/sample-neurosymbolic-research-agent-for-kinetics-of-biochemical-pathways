# Functional Architecture

## System Overview

```mermaid
graph TB
    subgraph User["User (Browser)"]
        UI[React Frontend<br/>localhost:5173]
    end

    subgraph Backend["FastAPI Backend (localhost:8000)"]
        API[POST /api/run]
        RM[RunManager]
        EA[EngineEventAdapter]
        IRG[InstrumentedReportGenerator]
        PL[GET /runs/...<br/>plot images]
    end

    subgraph Engine["Research Pipeline"]
        CM[Choose Model<br/>sees species and reactions]
        CA[Choose Analysis Type]
        WC[Write, Run, Fix, Critique<br/>and Refine Code<br/>one kiro-cli session]
        RC[Final Run of Code]
        WR[Write and Review Report<br/>one kiro-cli session]
        AP[Build Appendices<br/>code, stdout, plots]
        LC[Check Image Links]
        SC[Independent Report Critique]
        EV[Evaluate Critique]
        FR[Fix Report<br/>one kiro-cli call]
        GFS[Final Report Loop<br/>max 2 fix rounds]
    end

    subgraph External["External Services"]
        Bedrock[Amazon Bedrock<br/>Claude Opus 4.6]
        S3[Amazon S3<br/>optional PLOTS_BUCKET]
        CF[CloudFront CDN<br/>optional, plot images]
        KiroCLI[kiro-cli<br/>Headless agent]
    end

    UI -->|POST question| API
    API -->|SSE stream| UI
    API --> RM
    RM --> EA
    EA --> IRG

    IRG --> CM
    IRG --> CA
    IRG --> WC
    IRG --> RC
    IRG --> GFS

    GFS --> WR
    WR -->|report body| AP
    AP -->|full report| SC
    GFS --> LC
    LC -->|link results| SC
    SC --> EV
    EV -->|needs changes| FR
    FR -->|fixed body| AP

    CM -->|Strands Agent| Bedrock
    CA -->|Strands Agent| Bedrock
    SC -->|Strands Agent<br/>text + plot images| Bedrock
    EV -->|Strands Agent| Bedrock

    WC -->|subprocess| KiroCLI
    WR -->|subprocess| KiroCLI
    FR -->|subprocess| KiroCLI

    GFS -.->|upload plots if PLOTS_BUCKET set| S3
    S3 -.-> CF
    CF -.->|serve images| UI
    PL -->|serve images by default| UI
```

## Data Flow

```mermaid
sequenceDiagram
    participant U as Browser
    participant F as React Frontend
    participant B as FastAPI Backend
    participant E as InstrumentedReportGenerator
    participant K as kiro-cli
    participant LLM as Amazon Bedrock
    participant S3 as S3 / CloudFront

    U->>F: Enter question, press Enter
    F->>B: POST /api/run {question}
    B->>E: Create adapter, start thread

    Note over E: Phase 1: Model & Analysis Selection
    E->>LLM: Choose BioModels model, shown each model's description and its species and reactions
    E-->>F: SSE: stage_start/complete (choose_model)
    opt No model contains what the question asks about
        E-->>F: SSE: run_error (engine_failure) with the chooser's reason
        Note over E,F: The run ends here. Nothing is simulated
    end
    E->>LLM: Choose analysis type
    E-->>F: SSE: stage_start/complete (choose_analysis_type)

    Note over E: Phase 2: Simulation (one kiro-cli session)
    E->>K: Create sandbox + TASK.md
    Note over K: TASK.md instructs kiro-cli to loop. The engine does not enforce<br/>the loop or its limits, only the timeout and that<br/>simulation.py exists afterwards
    loop Inside kiro-cli, as instructed (self-review)
        K->>K: Write / update simulation.py
        K->>K: Run it, fix errors, run longer until the species settle
        K->>K: Critique stdout + plots
    end
    K->>K: Write NOTES.md (final critique)
    E-->>F: SSE: stage_start/complete (write_copasi_code)

    Note over E: Phase 3: Engine's final run
    E->>E: Run simulation.py
    E-->>F: SSE: code_execution (stdout/stderr)
    opt Final run fails
        E-->>F: SSE: run_error (no report is written)
    end

    Note over E: Phase 4: Report (one kiro-cli session) and independent check
    opt PLOTS_BUCKET is set
        E->>S3: Upload plot images
    end
    E->>K: Create report sandbox (evidence + TASK.md)
    Note over K: TASK.md instructs kiro-cli to write report.md and review it.<br/>The engine enforces only the timeout and that report.md exists
    K->>K: Write report.md, review it against the evidence
    E-->>F: SSE: stage_start/complete (write_report)
    E->>E: Attach engine-built Appendices (code, stdout, plots)
    loop Until the check passes, at most 2 fix rounds (enforced by the engine)
        E->>E: Check every inline image link
        E->>LLM: Independent critique (report, link results, plot images)
        E-->>F: SSE: stage_complete (summary_critique)
        E->>LLM: Does the critique call for changes?
        E-->>F: SSE: stage_complete (evaluate_summary_critique)
        alt Critique requires changes
            E->>K: New sandbox with report.md, the critique and the evidence
            K->>K: Check each point, edit report.md in place
            E->>E: Re-attach engine-built Appendices
            E-->>F: SSE: stage_complete (fix_report)
        end
    end
    alt The check still flags issues after the last fix
        alt DELIVER_UNRESOLVED_REPORT is not set (the default)
            E-->>F: SSE: run_error (ReportCheckFailed) with the last critique and the path of the last draft
            Note over E,F: No report is delivered. The draft and the critique stay in the run folder
        else DELIVER_UNRESOLVED_REPORT is set
            E->>E: Add a warning block to the top of the report and the critique to the Appendices
            E-->>F: SSE: stage_complete (generate_final_summary) saying the check still flags issues, with the critique
            E-->>F: SSE: run_complete (report_html, report_markdown)
        end
    else The check passed
        opt Species did not settle
            E->>E: Add a warning block naming them to the top of the report
            E-->>F: SSE: stage_complete (generate_final_summary) naming the unsettled species
        end
        E-->>F: SSE: run_complete (report_html, report_markdown)
        F->>U: Render HTML report with images from PLOTS_BASE_URL (backend or CloudFront)
    end
```

## Component Responsibilities

| Component | File(s) | Responsibility |
|-----------|---------|----------------|
| React Frontend | `frontend/src/` | Three-panel UI: question input, event log, report display |
| Vite Proxy | `frontend/vite.config.ts` | Proxies `/api` to backend during development |
| FastAPI App | `backend/app.py` | HTTP endpoint, CORS, SSE streaming, serves plot images from `runs/` |
| RunManager | `backend/run_manager.py` | Lifecycle management, SSE formatting |
| EngineEventAdapter | `backend/event_adapter.py` | Thread-to-async bridge, event queue |
| InstrumentedReportGenerator | `backend/event_adapter.py` | Subclass that emits structured events |
| ReportGenerator | `engine.py` | Core pipeline: model/analysis selection, the kiro-cli simulation session, final run, the kiro-cli report session and fix calls, the Appendices, image-link check and the independent check loop |
| Utilities | `utils.py` | Bedrock calls, S3, YAML, code execution |
| Task Templates | `task-templates/` | The tasks given to kiro-cli: write the simulation, write the report, fix the report |
| Prompt Templates | `prompts.yaml` | LLM prompt templates for selection and the independent report check |
| Model contents | `model-contents.yaml`, `assets/describe_curated_models.py` | What each curated model actually contains (its species and reactions), generated from BioModels and read by the model chooser so it can refuse a question about something no model contains |
| Diagram script | `assets/draw_top_level_arch.py` | Regenerates `top-level-arch.png` |

## Event Types

| Event Type | Emitted When | Key Fields |
|------------|-------------|------------|
| `stage_start` | Pipeline stage begins | `stage`, `message` |
| `stage_complete` | Pipeline stage finishes | `stage`, `message`, `result_summary` |
| `code_execution` | The engine runs the final simulation | `code`, `stdout`, `stderr`, `error_message`, `duration_secs` |
| `run_complete` | Pipeline succeeds | `report_html`, `report_markdown` |
| `run_error` | Pipeline fails, for example the final run fails or the independent check still flags the report after the fix rounds (`ReportCheckFailed`, with the last critique and the draft's path in the message, unless `DELIVER_UNRESOLVED_REPORT` is set) | `error_type`, `error_message` |

## Sandbox Pattern (kiro-cli)

The engine creates a numbered sandbox directory for each kiro-cli session or
call and runs kiro-cli in it: one for the simulation, one for the report, and
one for each fix call after the independent check flags the report:

```
runs/{run_id}/
├── 0-sandbox/           # simulation session
│   ├── TASK.md          # Task + write/run/fix/critique workflow for kiro-cli
│   ├── simulation.py    # Final simulation code
│   ├── NOTES.md         # kiro-cli's final critique and limitations
│   └── plots/           # Plots from kiro-cli's trial runs
├── 2_kiro-cli-stdout.txt
├── 3_kiro-cli-stderr.txt
├── <n>-sandbox/         # report session
│   ├── TASK.md          # Task: write report.md, review it against the evidence
│   ├── simulation.py    # Copies of the evidence: the code, its stdout and
│   ├── stdout.txt       # stderr (if any), the model's species and
│   ├── model-contents.txt  # reactions, and every plot
│   ├── stderr.txt
│   ├── plots/
│   └── report.md        # The report body, without Appendices
├── <m>-sandbox/         # a fix call, only if the independent check flagged issues
│   ├── TASK.md          # Includes the critique
│   ├── (the same evidence)
│   ├── report.md        # The report being fixed, edited in place
│   └── RESPONSE.md      # Only if kiro-cli rejected a point of the critique
├── *_report.md / *_report.html      # Every draft of the report, the last one is final
├── *_unresolved-report-critique.md  # Only if the independent check still flagged the report
│                                    # after the last fix (the run failed, or was delivered
│                                    # anyway because DELIVER_UNRESOLVED_REPORT is set)
├── *_unsettled-species.txt          # Only if the final run marked species settled=no
├── plots/               # Plots from the engine's final run (used in the report)
└── ...
```

`kiro-cli` runs in headless mode (`--no-interactive --trust-all-tools`) within
the sandbox directory and reads `TASK.md`. In the simulation session it runs
the simulation with the engine's Python interpreter. Simulations save plots to
the directory in the `PLOTS_DIR` environment variable: kiro-cli's trial runs use
`<sandbox>/plots`, and the engine's final run uses `runs/{run_id}/plots`. The
report sessions never run code: they read the evidence and write `report.md`.
