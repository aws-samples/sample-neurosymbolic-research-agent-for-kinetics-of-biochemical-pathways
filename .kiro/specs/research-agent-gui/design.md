# Design Document: Research Agent GUI

## Overview

This design wraps the existing `ReportGenerator` pipeline (engine.py) in a web GUI consisting of a React frontend and a FastAPI backend connected via Server-Sent Events (SSE). The core challenge is converting the engine's synchronous, print()-based progress output into structured, streamable events without rewriting the engine's internal logic.

The system has three layers:

1. **React Frontend** — question input, event panel with collapsible details, HTML report panel
2. **FastAPI Backend** — REST endpoint that spawns a run, engine event adapter, SSE streaming
3. **Engine Adapter** — callback-based bridge that intercepts pipeline stage transitions and LLM calls, emitting structured JSON events

The application is deployed via AWS Amplify (static frontend + compute backend).

## Architecture

```mermaid
graph TB
    subgraph Frontend ["React Frontend (Amplify Static)"]
        QI[Question Input] --> API[API Client]
        API -->|POST /api/run| BE
        API -->|SSE stream| EP[Event Panel]
        EP --> CE[Collapsible Events]
        EP --> RP[Report Panel]
    end

    subgraph Backend ["FastAPI Backend (Amplify Compute)"]
        BE[POST /api/run] --> RM[Run Manager]
        RM --> EA[Engine Adapter]
        EA --> RG[ReportGenerator]
        EA -->|structured events| SSE[SSE Stream]
    end

    subgraph Engine ["Existing Engine"]
        RG --> CM[Choose Model]
        RG --> CA[Choose Analysis]
        RG --> WC[Write Code]
        RG --> RF[Run & Fix Code]
        RG --> GFC[Generate Final Code]
        RG --> GFS[Generate Final Summary]
    end

    SSE -->|EventSource| API
```

### Data Flow

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant B as FastAPI
    participant A as EngineAdapter
    participant E as ReportGenerator

    U->>F: Enter question, click Start
    F->>B: POST /api/run {question}
    B->>A: Create adapter with SSE queue
    A->>E: ReportGenerator(question, callback=adapter.emit)
    
    loop Each pipeline stage
        E->>A: callback(stage_start, ...)
        A->>B: Put event on queue
        B-->>F: SSE event
        E->>A: callback(llm_complete, prompt, response)
        A->>B: Put event on queue
        B-->>F: SSE event
    end

    E->>A: callback(run_complete, report_md, report_html)
    A->>B: Put terminal event on queue
    B-->>F: SSE terminal event
    F->>U: Render report in Report Panel
```

## Components and Interfaces

### Backend Components

#### 1. FastAPI Application (`backend/app.py`)

Single endpoint that accepts a question and returns an SSE stream.

```python
@app.post("/api/run")
async def start_run(request: RunRequest) -> StreamingResponse:
    """Accept question, return SSE stream of events."""
```

#### 2. Engine Event Adapter (`backend/event_adapter.py`)

Wraps `ReportGenerator` to intercept pipeline stages and emit structured events. The adapter subclasses or monkey-patches the engine methods to inject callbacks at each stage boundary.

```python
class EngineEventAdapter:
    def __init__(self, question: str):
        self._queue: asyncio.Queue[Event] = asyncio.Queue()
        self._seq: int = 0
        self._generator = ReportGenerator(question)
    
    def emit(self, event_type: str, stage: str, **data) -> None:
        """Create and enqueue a structured event."""
    
    async def run(self) -> None:
        """Execute generate() in a thread, emitting events."""
    
    async def event_stream(self) -> AsyncGenerator[str, None]:
        """Yield SSE-formatted strings from the queue."""
```

The adapter strategy: override each `_choose_model`, `_choose_analysis_type`, `_write_copasi_code`, `_run_python_code`, `_fix_code`, `_generate_code_critique`, `_generate_summary_critique`, and `_summarize_result` method in a subclass (`InstrumentedReportGenerator`) that calls `self._emit(...)` before and after the parent method. This avoids modifying engine.py directly.

```python
class InstrumentedReportGenerator(ReportGenerator):
    def __init__(self, question: str, emit_callback):
        super().__init__(question)
        self._emit = emit_callback
    
    def _choose_model(self, description: str) -> str:
        self._emit("stage_start", stage="choose_model")
        result = super()._choose_model(description)
        self._emit("stage_complete", stage="choose_model", result=result)
        return result
    
    # ... same pattern for each pipeline method
```

#### 3. Run Manager (`backend/run_manager.py`)

Manages the lifecycle of a single run. Runs the engine in a background thread (since the engine is synchronous/blocking with LLM calls), while the async SSE stream reads from the event queue.

```python
class RunManager:
    async def execute(self, question: str) -> AsyncGenerator[str, None]:
        adapter = EngineEventAdapter(question)
        thread = threading.Thread(target=adapter.run_sync)
        thread.start()
        async for event_str in adapter.event_stream():
            yield event_str
```

### Frontend Components

#### 4. React App Structure

```
frontend/
├── src/
│   ├── App.tsx                  # Root layout
│   ├── components/
│   │   ├── QuestionInput.tsx    # Text input + Start button
│   │   ├── EventPanel.tsx       # Scrollable event list
│   │   ├── EventCard.tsx        # Single collapsible event
│   │   └── ReportPanel.tsx      # HTML report renderer
│   ├── hooks/
│   │   └── useRunStream.ts      # SSE connection + event state
│   ├── types/
│   │   └── events.ts            # TypeScript event type definitions
│   └── api/
│       └── client.ts            # POST /api/run, SSE setup
```

#### 5. `useRunStream` Hook

Core hook that manages the SSE lifecycle:

```typescript
function useRunStream() {
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [status, setStatus] = useState<'idle' | 'running' | 'complete' | 'error'>('idle');
  const [report, setReport] = useState<{html: string, markdown: string} | null>(null);

  const startRun = async (question: string) => { /* POST then read SSE */ };
  
  return { events, status, report, startRun };
}
```

SSE connection approach: The frontend POSTs to `/api/run` and receives the response as a streaming body (`Content-Type: text/event-stream`). Each SSE message is a JSON-encoded `PipelineEvent`. The hook parses each message and appends to the events array. On receiving a `run_complete` or `run_error` event, it updates status and extracts the report.

#### 6. `EventCard` Component

Renders a single event as a collapsible card:
- Header: sequence number, timestamp, stage name, summary line
- Body (collapsed by default for LLM events): full prompt, full response in scrollable `<pre>` blocks
- Python execution events show stdout/stderr/error in the body
- Stage start events show just the header with a spinner

#### 7. `ReportPanel` Component

Renders the final HTML report using `dangerouslySetInnerHTML` with sanitization. Applies CSS for table borders, image sizing, and code block styling. Hidden until a report is available.

## Data Models

### Event Schema

All events share a common envelope:

```typescript
interface BaseEvent {
  seq: number;           // Monotonically increasing sequence number
  timestamp: string;     // ISO 8601 UTC timestamp
  run_id: string;        // UUID for this run
  event_type: string;    // Discriminator
}

interface StageStartEvent extends BaseEvent {
  event_type: "stage_start";
  stage: PipelineStage;
  message: string;       // Human-readable summary
}

interface StageCompleteEvent extends BaseEvent {
  event_type: "stage_complete";
  stage: PipelineStage;
  message: string;
  result_summary: string; // Truncated result for display
}

interface LlmCallEvent extends BaseEvent {
  event_type: "llm_call";
  stage: PipelineStage;
  prompt: string;
  response: string;
  model_id: string;
}

interface CodeExecutionEvent extends BaseEvent {
  event_type: "code_execution";
  stage: PipelineStage;
  stdout: string;
  stderr: string;
  error_message: string;
  duration_secs: number;
}

interface CodeFixEvent extends BaseEvent {
  event_type: "code_fix";
  stage: PipelineStage;
  attempt_number: number;
  max_attempts: number;
  message: string;
}

interface RunCompleteEvent extends BaseEvent {
  event_type: "run_complete";
  report_html: string;
  report_markdown: string;
}

interface RunErrorEvent extends BaseEvent {
  event_type: "run_error";
  error_type: string;
  error_message: string;
}

type PipelineEvent = 
  | StageStartEvent
  | StageCompleteEvent
  | LlmCallEvent
  | CodeExecutionEvent
  | CodeFixEvent
  | RunCompleteEvent
  | RunErrorEvent;

type PipelineStage =
  | "choose_model"
  | "choose_analysis_type"
  | "write_copasi_code"
  | "run_code"
  | "fix_code"
  | "code_critique"
  | "evaluate_code_critique"
  | "implement_code_critique"
  | "generate_final_code"
  | "summarize_result"
  | "summary_critique"
  | "evaluate_summary_critique"
  | "implement_summary_critique"
  | "generate_final_summary";
```

### Backend Python Models

```python
from pydantic import BaseModel
from datetime import datetime
from typing import Optional

class RunRequest(BaseModel):
    question: str

class RunErrorResponse(BaseModel):
    error_type: str
    error_message: str

class Event(BaseModel):
    seq: int
    timestamp: datetime
    run_id: str
    event_type: str
    stage: Optional[str] = None
    message: Optional[str] = None
    result_summary: Optional[str] = None
    prompt: Optional[str] = None
    response: Optional[str] = None
    model_id: Optional[str] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    error_message: Optional[str] = None
    duration_secs: Optional[float] = None
    attempt_number: Optional[int] = None
    max_attempts: Optional[int] = None
    report_html: Optional[str] = None
    report_markdown: Optional[str] = None
    error_type: Optional[str] = None
```

### API Contract

#### `POST /api/run`

Request:
```json
{ "question": "How does EGF concentration affect EGFR ubiquitination?" }
```

Response: `Content-Type: text/event-stream`

Each SSE message:
```
data: {"seq": 0, "timestamp": "2025-01-15T10:30:00Z", "run_id": "abc-123", "event_type": "stage_start", "stage": "choose_model", "message": "Selecting biological model..."}

data: {"seq": 1, "timestamp": "2025-01-15T10:30:05Z", "run_id": "abc-123", "event_type": "llm_call", "stage": "choose_model", "prompt": "Given the following...", "response": "BIOMD0000000595", "model_id": "global.anthropic.claude-opus-4-6-v1"}

data: {"seq": 2, "timestamp": "2025-01-15T10:30:05Z", "run_id": "abc-123", "event_type": "stage_complete", "stage": "choose_model", "message": "Model selected", "result_summary": "BIOMD0000000595"}
```

Terminal event:
```
data: {"seq": 42, "event_type": "run_complete", "report_html": "<html>...", "report_markdown": "# Report..."}
```

Error responses:
- `400 Bad Request`: `{"error_type": "validation_error", "error_message": "question field is required"}`
- `500 Internal Server Error`: `{"error_type": "internal_error", "error_message": "..."}`


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Event sequence numbers are monotonically increasing

*For any* sequence of events emitted during a single run, each event's `seq` field must be strictly greater than the previous event's `seq` field, and each event must have a valid ISO 8601 UTC `timestamp`.

**Validates: Requirements 3.6**

### Property 2: Event JSON serialization round-trip

*For any* valid `Event` object, serializing it to JSON and deserializing the resulting string must produce an object with identical field values.

**Validates: Requirements 4.2**

### Property 3: Pipeline stage events are emitted for every stage

*For any* pipeline stage executed by the `InstrumentedReportGenerator`, a `stage_start` event with the matching stage name must appear in the event stream before any other events from that stage.

**Validates: Requirements 3.1, 9.2**

### Property 4: LLM call events contain prompt and response

*For any* LLM call event emitted during a run, the `prompt` field must be a non-empty string and the `response` field must be a non-empty string.

**Validates: Requirements 3.2, 9.3**

### Property 5: Code execution events contain all required fields

*For any* `code_execution` event emitted during a run, the event must contain `stdout`, `stderr`, `error_message` (as strings, possibly empty), and `duration_secs` (as a non-negative number).

**Validates: Requirements 3.3, 9.4**

### Property 6: Malformed requests produce HTTP 400

*For any* request body that is missing the `question` field, has a non-string `question` value, or is not valid JSON, the backend must return HTTP 400 with a response body containing `error_type` and `error_message` string fields.

**Validates: Requirements 8.3**

### Property 7: Unhandled engine exceptions produce structured error events

*For any* exception type raised by `ReportGenerator.generate()`, the backend must emit a `run_error` event containing the exception class name in `error_type` and the exception message in `error_message`.

**Validates: Requirements 2.3**

## Error Handling

### Backend Error Handling

| Error Scenario | Handling Strategy |
|---|---|
| Empty/missing question in request | Return HTTP 400 with validation error before opening SSE stream |
| Invalid JSON request body | Return HTTP 400 with parse error |
| `ReportGenerator` raises exception | Emit `run_error` SSE event with error type and message, then close stream |
| `ReportGenerator` returns failure string | Emit `run_error` SSE event with the failure message, then close stream |
| LLM call timeout or Bedrock error | Caught by adapter, emitted as `run_error` event |
| S3 upload failure during report generation | Caught by adapter, emitted as `run_error` event |

The adapter wraps the entire `generate()` call in a try/except:

```python
async def run(self):
    try:
        result = await asyncio.to_thread(self._generator.generate)
        if isinstance(result, tuple) and result[1] is None:
            # Engine returned failure string
            self.emit("run_error", error_type="engine_failure",
                      error_message=result[0])
        else:
            (md_path, report_md), (html_path, report_html) = result
            self.emit("run_complete", report_html=str(report_html),
                      report_markdown=report_md)
    except Exception as e:
        self.emit("run_error", error_type=type(e).__name__,
                  error_message=str(e))
    finally:
        await self._queue.put(None)  # Sentinel to close SSE stream
```

### Frontend Error Handling

| Error Scenario | Handling Strategy |
|---|---|
| SSE connection drops | Display "Connection lost" notification, disable further interaction |
| Received `run_error` event | Display error message in Report Panel area, re-enable input |
| Network error on POST | Display error notification, re-enable input |
| Malformed SSE message | Log to console, skip the message, continue listening |

## Testing Strategy

### Unit Tests (Example-Based)

Unit tests cover specific UI interactions, rendering checks, and integration points:

- **Frontend components**: Render tests for QuestionInput, EventPanel, EventCard, ReportPanel
  - Input validation (empty question)
  - Button disabled state during run
  - Collapsible event toggle behavior
  - Report panel visibility states
  - HTML table and image rendering in ReportPanel
- **Backend API**: HTTP status codes for valid/invalid requests, CORS headers
- **Engine adapter**: Verify InstrumentedReportGenerator calls emit at each stage (with mocked engine)
- **SSE stream**: Terminal event closes connection

### Property-Based Tests (Hypothesis)

Property-based tests use the **Hypothesis** library for Python (backend) and **fast-check** for TypeScript (frontend).

Configuration:
- Minimum 100 iterations per property test
- Each test tagged with: `Feature: research-agent-gui, Property {N}: {title}`

Backend property tests:
1. **Event ordering invariant** (Property 1): Generate random sequences of events via the adapter, verify seq is strictly increasing and timestamps are valid UTC.
2. **Event serialization round-trip** (Property 2): Generate random Event objects with Hypothesis, serialize to JSON, deserialize, assert equality.
3. **Stage event emission** (Property 3): For randomly selected subsets of pipeline stages (mocked), verify stage_start events appear.
4. **LLM event completeness** (Property 4): Generate random prompt/response strings, emit through adapter, verify fields are non-empty.
5. **Code execution event completeness** (Property 5): Generate random stdout/stderr/error/duration values, emit through adapter, verify all fields present.
6. **Malformed request rejection** (Property 6): Generate random malformed JSON bodies with Hypothesis, POST to endpoint, verify 400 response with required fields.
7. **Exception-to-error mapping** (Property 7): Generate random exception types and messages, mock engine to raise them, verify run_error event structure.

### Integration Tests

- End-to-end run with mocked LLM responses: verify full event stream from POST to run_complete
- SSE connection lifecycle: open, receive events, close on terminal event
- Amplify deployment: verify static assets served, API routing works

### Smoke Tests

- CORS headers present on API responses
- Amplify build produces expected output structure
- amplify.yml exists and has valid structure

## Deployment Configuration

### AWS Amplify Setup

```yaml
# amplify.yml (repository root)
version: 1
applications:
  - frontend:
      phases:
        preBuild:
          commands:
            - cd frontend
            - npm ci
        build:
          commands:
            - npm run build
      artifacts:
        baseDirectory: frontend/build
        files:
          - '**/*'
      cache:
        paths:
          - frontend/node_modules/**/*
    backend:
      phases:
        build:
          commands:
            - pip install -r requirements.txt
            - pip install fastapi uvicorn sse-starlette
      artifacts:
        baseDirectory: .
        files:
          - '**/*'
    appRoot: .
```

### Project Structure

```
/
├── amplify.yml
├── engine.py                    # Existing (unchanged)
├── utils.py                     # Existing (unchanged)
├── prompts.yaml                 # Existing
├── requirements.txt             # Updated with fastapi, uvicorn, sse-starlette
├── backend/
│   ├── app.py                   # FastAPI application
│   ├── event_adapter.py         # InstrumentedReportGenerator + event queue
│   ├── run_manager.py           # Run lifecycle management
│   └── models.py                # Pydantic models (Event, RunRequest, etc.)
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── public/
│   │   └── index.html
│   └── src/
│       ├── App.tsx
│       ├── components/
│       │   ├── QuestionInput.tsx
│       │   ├── EventPanel.tsx
│       │   ├── EventCard.tsx
│       │   └── ReportPanel.tsx
│       ├── hooks/
│       │   └── useRunStream.ts
│       ├── types/
│       │   └── events.ts
│       └── api/
│           └── client.ts
└── .kiro/
    └── specs/
        └── research-agent-gui/
```

### Key Design Decisions

1. **Subclass over monkey-patch**: `InstrumentedReportGenerator` extends `ReportGenerator` rather than patching methods at runtime. This is more maintainable and type-safe.

2. **Thread + async queue bridge**: The engine is synchronous (blocking LLM calls via boto3). We run it in a thread and bridge to async FastAPI via `asyncio.Queue`. The adapter's `emit()` is thread-safe via `queue.put_nowait()` from the sync thread, and the SSE generator reads with `await queue.get()`.

3. **Single POST endpoint returning SSE**: Rather than separate POST (start) + GET (stream) endpoints, we use a single POST that returns `StreamingResponse` with `text/event-stream` content type. This simplifies the API and avoids needing to correlate run IDs between two requests.

4. **Engine unchanged**: The existing engine.py is not modified. All instrumentation happens in the subclass. This minimizes risk and keeps the existing Jupyter notebook workflow working.

5. **Amplify Gen 2 compute**: The backend runs as an Amplify compute resource (essentially a managed container), which handles the long-running SSE connections that the research pipeline requires (runs can take several minutes).
