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
        CM[Choose Model]
        CA[Choose Analysis Type]
        WC[Write, Run, Fix, Critique<br/>and Refine Code<br/>one kiro-cli session]
        RC[Final Run of Code]
        SR[Summarize Result]
        AP[Build Appendices<br/>code, stdout, plots]
        LC[Check Image Links]
        SC[Summary Critique]
        IS[Implement Summary Critique]
        GFS[Generate Final Summary Loop]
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

    GFS --> SR
    GFS --> AP
    GFS --> LC
    GFS --> SC
    GFS --> IS
    LC -->|link results| SC
    IS -->|rewritten report| AP

    CM -->|Strands Agent| Bedrock
    CA -->|Strands Agent| Bedrock
    SR -->|Bedrock API| Bedrock
    SC -->|Strands Agent<br/>text + plot images| Bedrock
    IS -->|Strands Agent| Bedrock

    WC -->|subprocess| KiroCLI

    SR -.->|upload plots if PLOTS_BUCKET set| S3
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
    E->>LLM: Choose BioModels model
    E-->>F: SSE: stage_start/complete (choose_model)
    E->>LLM: Choose analysis type
    E-->>F: SSE: stage_start/complete (choose_analysis_type)

    Note over E: Phase 2: Simulation (one kiro-cli session)
    E->>K: Create sandbox + TASK.md
    Note over K: TASK.md instructs kiro-cli to loop. The engine does not enforce<br/>the loop or its limits, only the timeout and that<br/>simulation.py exists afterwards
    loop Inside kiro-cli, as instructed (self-review)
        K->>K: Write / update simulation.py
        K->>K: Run it, fix errors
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

    Note over E: Phase 4: Report Generation & Refinement Loop
    E->>LLM: Summarize results + plots
    opt PLOTS_BUCKET is set
        E->>S3: Upload plot images
    end
    E->>E: Attach engine-built Appendices (code, stdout, plots)
    E-->>F: SSE: stage_complete (summarize_result)
    loop Until summary passes critique (max 5 rounds)
        E->>E: Check every inline image link
        E->>LLM: Critique summary (report, link results, plot images)
        E-->>F: SSE: stage_complete (summary_critique)
        alt Critique requires changes
            E->>LLM: Implement summary critique
            E->>E: Re-attach engine-built Appendices
            E-->>F: SSE: stage_complete (implement_summary_critique)
        end
    end

    E-->>F: SSE: run_complete (report_html, report_markdown)
    F->>U: Render HTML report with images from PLOTS_BASE_URL (backend or CloudFront)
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
| ReportGenerator | `engine.py` | Core pipeline: model/analysis selection, kiro-cli session, final run, report and its Appendices, image-link check, critique loop |
| Utilities | `utils.py` | Bedrock calls, S3, YAML, code execution |
| Task Templates | `task-templates/` | The task and workflow given to kiro-cli |
| Prompt Templates | `prompts.yaml` | LLM prompt templates for selection and the report |
| Diagram script | `assets/draw_top_level_arch.py` | Regenerates `top-level-arch.png` |

## Event Types

| Event Type | Emitted When | Key Fields |
|------------|-------------|------------|
| `stage_start` | Pipeline stage begins | `stage`, `message` |
| `stage_complete` | Pipeline stage finishes | `stage`, `message`, `result_summary` |
| `code_execution` | The engine runs the final simulation | `code`, `stdout`, `stderr`, `error_message`, `duration_secs` |
| `run_complete` | Pipeline succeeds | `report_html`, `report_markdown` |
| `run_error` | Pipeline fails | `error_type`, `error_message` |

## Sandbox Pattern (kiro-cli)

For simulation code, the engine creates one numbered sandbox directory and runs
a single kiro-cli session in it:

```
runs/{run_id}/
├── 0-sandbox/
│   ├── TASK.md          # Task + write/run/fix/critique workflow for kiro-cli
│   ├── simulation.py    # Final simulation code
│   ├── NOTES.md         # kiro-cli's final critique and limitations
│   └── plots/           # Plots from kiro-cli's trial runs
├── 2_kiro-cli-stdout.txt
├── 3_kiro-cli-stderr.txt
├── plots/               # Plots from the engine's final run (used in the report)
└── ...
```

`kiro-cli` runs in headless mode (`--no-interactive --trust-all-tools`) within
the sandbox directory, reads `TASK.md`, and runs the simulation with the
engine's Python interpreter. Simulations save plots to the directory in the
`PLOTS_DIR` environment variable: kiro-cli's trial runs use `<sandbox>/plots`,
and the engine's final run uses `runs/{run_id}/plots`.
