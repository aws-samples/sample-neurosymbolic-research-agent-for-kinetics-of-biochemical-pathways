# Implementation Plan: Research Agent GUI

## Overview

Wrap the existing `ReportGenerator` engine in a web GUI with a FastAPI backend (SSE streaming) and React frontend. The backend uses an `InstrumentedReportGenerator` subclass to emit structured events without modifying engine.py. The frontend displays a question input, scrollable event panel with collapsible details, and an HTML report panel. Deployed via AWS Amplify.

## Tasks

- [x] 1. Backend data models and project structure
  - [x] 1.1 Create `backend/models.py` with Pydantic models
    - Define `RunRequest`, `RunErrorResponse`, and `Event` models per the design schema
    - Include all optional fields for the union event type (stage, message, prompt, response, stdout, stderr, etc.)
    - Add `event_type` discriminator and `PipelineStage` literal type
    - _Requirements: 3.6, 4.2, 8.1, 8.3_

  - [ ]* 1.2 Write property test for Event serialization round-trip
    - **Property 2: Event JSON serialization round-trip**
    - Use Hypothesis to generate arbitrary `Event` objects, serialize to JSON, deserialize, assert field equality
    - **Validates: Requirements 4.2**

  - [ ]* 1.3 Write property test for event sequence number ordering
    - **Property 1: Event sequence numbers are monotonically increasing**
    - Generate random sequences of events via the adapter helper, verify `seq` is strictly increasing and timestamps are valid ISO 8601 UTC
    - **Validates: Requirements 3.6**

- [x] 2. Engine event adapter
  - [x] 2.1 Create `backend/event_adapter.py` with `InstrumentedReportGenerator`
    - Subclass `ReportGenerator` to override `_choose_model`, `_choose_analysis_type`, `_write_copasi_code`, `_run_python_code`, `_fix_code`, `_generate_code_critique`, `_evaluate_code_critique`, `_implement_code_critique`, `_generate_final_code`, `_summarize_result`, `_generate_summary_critique`, `_evaluate_summary_critique`, `_implement_summary_critique`, `_generate_final_summary`
    - Each override calls `self._emit("stage_start", stage=...)` before and `self._emit("stage_complete", stage=...)` after `super()` call
    - Emit `llm_call` events with prompt/response for LLM stages, `code_execution` events with stdout/stderr/error/duration for code stages, `code_fix` events with attempt number
    - Use `asyncio.Queue` for thread-safe event passing; `emit()` uses `put_nowait()` from sync thread
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 9.1, 9.2, 9.3, 9.4, 9.5_

  - [ ]* 2.2 Write property test for pipeline stage event emission
    - **Property 3: Pipeline stage events are emitted for every stage**
    - Mock engine methods, run adapter for random subsets of stages, verify `stage_start` events appear for each executed stage
    - **Validates: Requirements 3.1, 9.2**

  - [ ]* 2.3 Write property test for LLM call event completeness
    - **Property 4: LLM call events contain prompt and response**
    - Generate random non-empty prompt/response strings with Hypothesis, emit through adapter, verify both fields are non-empty strings
    - **Validates: Requirements 3.2, 9.3**

  - [ ]* 2.4 Write property test for code execution event completeness
    - **Property 5: Code execution events contain all required fields**
    - Generate random stdout/stderr/error_message strings and non-negative duration floats, emit through adapter, verify all fields present and duration >= 0
    - **Validates: Requirements 3.3, 9.4**

- [x] 3. Run manager and FastAPI application
  - [x] 3.1 Create `backend/run_manager.py`
    - Implement `RunManager` class that creates `InstrumentedReportGenerator`, runs `generate()` in a background `threading.Thread`, bridges events to async via `asyncio.Queue`
    - Wrap entire `generate()` in try/except: emit `run_complete` on success, `run_error` on exception or engine failure string
    - Use `None` sentinel on queue to signal stream end
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

  - [x] 3.2 Create `backend/app.py` with FastAPI application
    - Implement `POST /api/run` endpoint accepting `RunRequest` JSON body, returning `StreamingResponse` with `text/event-stream` content type
    - Add CORS middleware allowing frontend origin
    - Return HTTP 400 for missing/malformed request body, HTTP 500 for internal errors
    - Wire `RunManager` to produce the SSE async generator
    - _Requirements: 4.1, 4.2, 4.4, 8.1, 8.2, 8.3, 8.4_

  - [ ]* 3.3 Write property test for malformed request rejection
    - **Property 6: Malformed requests produce HTTP 400**
    - Use Hypothesis to generate random malformed JSON bodies (missing `question`, non-string values, invalid JSON), POST to endpoint via FastAPI TestClient, verify HTTP 400 with `error_type` and `error_message` fields
    - **Validates: Requirements 8.3**

  - [ ]* 3.4 Write property test for unhandled engine exceptions
    - **Property 7: Unhandled engine exceptions produce structured error events**
    - Generate random exception types and messages with Hypothesis, mock engine to raise them, verify `run_error` event contains exception class name in `error_type` and message in `error_message`
    - **Validates: Requirements 2.3**

- [x] 4. Checkpoint - Backend complete
  - Ensure all backend tests pass, ask the user if questions arise.

- [x] 5. Frontend project scaffolding
  - [x] 5.1 Initialize React + TypeScript project in `frontend/`
    - Set up with Create React App or Vite (TypeScript template)
    - Configure `package.json` with project name and scripts
    - Set up `tsconfig.json` for strict TypeScript
    - _Requirements: 1.1, 1.2_

  - [x] 5.2 Create `frontend/src/types/events.ts` with TypeScript event types
    - Define `BaseEvent`, `StageStartEvent`, `StageCompleteEvent`, `LlmCallEvent`, `CodeExecutionEvent`, `CodeFixEvent`, `RunCompleteEvent`, `RunErrorEvent` interfaces
    - Define `PipelineEvent` union type and `PipelineStage` string literal type
    - Match the backend `Event` schema exactly
    - _Requirements: 3.6, 4.2_

- [x] 6. API client and SSE hook
  - [x] 6.1 Create `frontend/src/api/client.ts`
    - Implement `startRun(question: string)` function that POSTs to `/api/run` and returns a `ReadableStream` or `Response` for SSE parsing
    - Handle network errors and non-200 responses
    - _Requirements: 1.3, 4.1, 4.3_

  - [x] 6.2 Create `frontend/src/hooks/useRunStream.ts`
    - Implement `useRunStream` hook managing `events`, `status` ('idle' | 'running' | 'complete' | 'error'), and `report` state
    - Parse SSE `data:` lines into `PipelineEvent` objects, append to events array
    - On `run_complete` event, extract report HTML/markdown and set status to 'complete'
    - On `run_error` event, set error state
    - Handle SSE connection drops with connection-lost notification state
    - _Requirements: 4.3, 4.4, 4.5, 5.2, 5.3_

- [x] 7. Frontend components
  - [x] 7.1 Create `frontend/src/components/QuestionInput.tsx`
    - Render text input field and "Start Research" button
    - Disable both while status is 'running'
    - Validate non-empty input before calling `startRun`
    - Show validation message if input is empty on submit
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

  - [x] 7.2 Create `frontend/src/components/EventCard.tsx`
    - Render a single event as a collapsible card with clickable summary header
    - Header shows: sequence number, timestamp, stage name, summary line
    - Body collapsed by default for LLM events; expanded shows full prompt/response in scrollable `<pre>` blocks
    - Code execution events show stdout/stderr/error in body
    - Stage start events show header with a spinner indicator
    - _Requirements: 5.4, 6.1, 6.2, 6.3, 6.4, 6.5_

  - [x] 7.3 Create `frontend/src/components/EventPanel.tsx`
    - Render full-width scrollable container listing `EventCard` components
    - Auto-scroll to bottom when new events arrive
    - Show placeholder text when no run has started
    - _Requirements: 5.1, 5.2, 5.3, 5.5_

  - [x] 7.4 Create `frontend/src/components/ReportPanel.tsx`
    - Render final HTML report using `dangerouslySetInnerHTML` (with sanitization)
    - Apply CSS for table borders, image sizing, code block styling
    - Hidden until report is available; show error message if run failed
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

- [x] 8. Wire up App.tsx
  - [x] 8.1 Integrate all components in `frontend/src/App.tsx`
    - Layout: QuestionInput at top, EventPanel in middle, ReportPanel at bottom
    - Connect `useRunStream` hook to QuestionInput's onSubmit and pass events/report/status to child components
    - Handle connection-lost and error states in the UI
    - _Requirements: 1.1, 1.3, 4.3, 5.1, 7.1_

- [x] 9. Checkpoint - Frontend complete
  - Ensure all frontend components render correctly, ask the user if questions arise.

- [x] 10. AWS Amplify deployment configuration
  - [x] 10.1 Create `amplify.yml` at repository root
    - Configure frontend build: `cd frontend && npm ci && npm run build`, artifacts from `frontend/build`
    - Configure backend build: `pip install -r requirements.txt && pip install fastapi uvicorn sse-starlette`
    - Set `appRoot: .`
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5_

  - [x] 10.2 Update `requirements.txt` with backend dependencies
    - Add `fastapi`, `uvicorn`, `sse-starlette` to existing requirements.txt
    - _Requirements: 10.2_

- [x] 11. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties from the design (Hypothesis for Python, fast-check for TypeScript)
- engine.py is NOT modified — all instrumentation happens via `InstrumentedReportGenerator` subclass
