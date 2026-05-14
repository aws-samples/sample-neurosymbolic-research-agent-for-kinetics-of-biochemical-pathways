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
    end

    subgraph Engine["Research Pipeline"]
        CM[Choose Model]
        CA[Choose Analysis Type]
        WC[Write Code<br/>via kiro-cli]
        RC[Run Code]
        FC[Fix Code]
        CC[Code Critique]
        IC[Implement Critique<br/>via kiro-cli]
        GFC[Generate Final Code Loop]
        SR[Summarize Result]
        SC[Summary Critique]
        IS[Implement Summary Critique]
        GFS[Generate Final Summary Loop]
    end

    subgraph External["External Services"]
        Bedrock[Amazon Bedrock<br/>Claude Opus 4.6]
        S3[Amazon S3<br/>sgh-copasi bucket]
        CF[CloudFront CDN<br/>Plot images]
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
    IRG --> GFC
    IRG --> GFS

    GFC --> RC
    GFC --> FC
    GFC --> CC
    GFC --> IC

    GFS --> SR
    GFS --> SC
    GFS --> IS

    CM -->|Strands Agent| Bedrock
    CA -->|Strands Agent| Bedrock
    CC -->|Bedrock API| Bedrock
    SC -->|Strands Agent| Bedrock
    FC -->|Strands Agent| Bedrock
    IS -->|Strands Agent| Bedrock

    WC -->|subprocess| KiroCLI
    IC -->|subprocess| KiroCLI

    SR -->|upload plots| S3
    S3 --> CF
    CF -->|serve images| UI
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

    Note over E: Phase 2: Code Generation (kiro-cli)
    E->>K: Create sandbox + TASK.md
    K->>K: Generate simulation.py
    E-->>F: SSE: stage_start/complete (write_copasi_code)

    Note over E: Phase 3: Code Execution & Refinement Loop
    loop Until code passes critique
        E->>E: Run simulation.py
        E-->>F: SSE: code_execution (stdout/stderr)
        alt Code has errors
            E->>LLM: Fix code
            E-->>F: SSE: code_fix
        end
        E->>LLM: Critique code
        E-->>F: SSE: stage_complete (code_critique)
        alt Critique requires changes
            E->>K: Create sandbox + TASK.md with critique
            K->>K: Update simulation.py
            E-->>F: SSE: stage_complete (implement_code_critique)
        end
    end

    Note over E: Phase 4: Report Generation & Refinement Loop
    E->>LLM: Summarize results + plots
    E->>S3: Upload plot images
    E-->>F: SSE: stage_complete (summarize_result)
    loop Until summary passes critique
        E->>LLM: Critique summary
        E-->>F: SSE: stage_complete (summary_critique)
        alt Critique requires changes
            E->>LLM: Implement summary critique
            E-->>F: SSE: stage_complete (implement_summary_critique)
        end
    end

    E-->>F: SSE: run_complete (report_html, report_markdown)
    F->>U: Render HTML report with images from CloudFront
```

## Component Responsibilities

| Component | File(s) | Responsibility |
|-----------|---------|----------------|
| React Frontend | `frontend/src/` | Three-panel UI: question input, event log, report display |
| Vite Proxy | `frontend/vite.config.ts` | Proxies `/api` to backend during development |
| FastAPI App | `backend/app.py` | HTTP endpoint, CORS, SSE streaming |
| RunManager | `backend/run_manager.py` | Lifecycle management, SSE formatting |
| EngineEventAdapter | `backend/event_adapter.py` | Thread-to-async bridge, event queue |
| InstrumentedReportGenerator | `backend/event_adapter.py` | Subclass that emits structured events |
| ReportGenerator | `engine.py` | Core pipeline logic (unchanged by GUI) |
| Utilities | `utils.py` | Bedrock calls, S3, YAML, code execution |
| Task Templates | `task-templates/` | Markdown templates for kiro-cli sandboxes |
| Prompt Templates | `prompts.yaml` | LLM prompt templates for all stages |

## Event Types

| Event Type | Emitted When | Key Fields |
|------------|-------------|------------|
| `stage_start` | Pipeline stage begins | `stage`, `message` |
| `stage_complete` | Pipeline stage finishes | `stage`, `message`, `result_summary` |
| `code_execution` | Python code runs | `code`, `stdout`, `stderr`, `error_message`, `duration_secs` |
| `code_fix` | Fix attempt starts | `attempt_number`, `max_attempts` |
| `run_complete` | Pipeline succeeds | `report_html`, `report_markdown` |
| `run_error` | Pipeline fails | `error_type`, `error_message` |

## Sandbox Pattern (kiro-cli)

For code generation and critique implementation, the engine creates numbered sandbox directories:

```
runs/{run_id}/
├── 3-sandbox/
│   ├── TASK.md          # Instructions for kiro-cli
│   └── simulation.py    # Generated/updated code
├── 4_kiro-cli-stdout.txt
├── 5_kiro-cli-stderr.txt
├── 15-sandbox/
│   ├── TASK.md          # Includes critique to address
│   └── simulation.py    # Updated code
└── ...
```

`kiro-cli` runs in headless mode (`--no-interactive --trust-all-tools`) within the sandbox directory, reads `TASK.md`, and writes/updates `simulation.py`.
