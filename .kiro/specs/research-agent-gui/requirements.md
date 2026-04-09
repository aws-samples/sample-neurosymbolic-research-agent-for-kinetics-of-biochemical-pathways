# Requirements Document

## Introduction

This feature wraps the existing `ReportGenerator` research agent engine (engine.py) in a web-based GUI. The frontend is a React.js single-page application. The backend is a Python API server that invokes `ReportGenerator.generate()` and streams structured progress events to the frontend via Server-Sent Events (SSE). The completed report (HTML with tables and images) is displayed below the event stream. The application is deployed using AWS Amplify.

## Glossary

- **Frontend**: The React.js single-page application that provides the user interface
- **Backend**: The Python API server (FastAPI) that wraps the existing `ReportGenerator` engine
- **Event_Stream**: A Server-Sent Events (SSE) connection from the Backend to the Frontend that delivers structured JSON progress events in real time
- **Event**: A single structured JSON object representing a discrete step in the research pipeline (e.g., an LLM call, a Python code execution, a code-fix attempt)
- **Event_Panel**: The vertically-centered, full-width scrollable area in the Frontend that displays Events
- **Report_Panel**: The full-width area below the Event_Panel that renders the final HTML report
- **Run**: A single end-to-end execution of `ReportGenerator.generate()` initiated by a user question
- **Collapsible_Event**: An Event rendered with a summary header that can be expanded to reveal full detail (LLM input/output)
- **ReportGenerator**: The existing Python class in engine.py that orchestrates the research pipeline
- **Amplify_Deployment**: The AWS Amplify hosted deployment comprising the Frontend and Backend

## Requirements

### Requirement 1: Research Question Submission

**User Story:** As a researcher, I want to type a question into a textbox and click a button to start a research run, so that I can initiate the analysis pipeline from the GUI.

#### Acceptance Criteria

1. THE Frontend SHALL display a text input field at the top of the window for entering a research question
2. THE Frontend SHALL display a "Start Research" button adjacent to the text input field
3. WHEN the user clicks the "Start Research" button, THE Frontend SHALL send the question text to the Backend API
4. WHILE a Run is in progress, THE Frontend SHALL disable the "Start Research" button and the text input field to prevent concurrent runs
5. IF the text input field is empty when the user clicks "Start Research", THEN THE Frontend SHALL display a validation message and remain on the current screen

### Requirement 2: Backend Run Orchestration

**User Story:** As a researcher, I want the backend to execute the full ReportGenerator pipeline when I submit a question, so that I receive a complete research report.

#### Acceptance Criteria

1. WHEN the Backend receives a research question via the API, THE Backend SHALL instantiate a ReportGenerator with the provided question and invoke its generate() method
2. THE Backend SHALL return the final report in both markdown and HTML formats upon completion of generate()
3. IF ReportGenerator.generate() raises an unhandled exception, THEN THE Backend SHALL return a structured error response containing the error type and message
4. IF ReportGenerator.generate() returns a failure string (e.g., "I don't have an applicable model"), THEN THE Backend SHALL relay that message to the Frontend as a terminal event

### Requirement 3: Structured Event Emission from Engine

**User Story:** As a developer, I want the engine to emit structured JSON events for each pipeline step, so that the GUI can display real-time progress.

#### Acceptance Criteria

1. THE Backend SHALL emit an Event when each pipeline stage begins (model selection, analysis type selection, code generation, code execution, code fixing, code critique, summary generation, summary critique)
2. THE Backend SHALL emit an Event when each LLM call completes, containing the prompt sent and the response received
3. THE Backend SHALL emit an Event when each Python code execution completes, containing stdout, stderr, and error message fields
4. THE Backend SHALL emit an Event when a code-fix attempt occurs, containing the attempt number and the maximum allowed attempts
5. WHEN ReportGenerator.generate() completes, THE Backend SHALL emit a terminal Event containing the final report in HTML and markdown formats
6. THE Backend SHALL assign each Event a monotonically increasing sequence number and a UTC timestamp

### Requirement 4: Server-Sent Events Streaming

**User Story:** As a researcher, I want to see progress events in real time as the engine works, so that I understand what the system is doing.

#### Acceptance Criteria

1. WHEN a Run begins, THE Backend SHALL open a Server-Sent Events connection to the Frontend
2. THE Backend SHALL serialize each Event as a JSON string and send it over the SSE connection
3. THE Frontend SHALL receive each SSE message and append the corresponding Event to the Event_Panel
4. WHEN the Run completes or fails, THE Backend SHALL send a terminal SSE message and close the connection
5. IF the SSE connection drops unexpectedly, THEN THE Frontend SHALL display a connection-lost notification to the user


### Requirement 5: Event Panel Display

**User Story:** As a researcher, I want to see a scrolling list of events in the middle of the window, so that I can monitor the research pipeline as it runs.

#### Acceptance Criteria

1. THE Frontend SHALL render the Event_Panel as a full-width, vertically-centered area in the window
2. THE Frontend SHALL append each new Event to the bottom of the Event_Panel
3. WHEN a new Event is appended, THE Frontend SHALL auto-scroll the Event_Panel to the bottom so the latest event is visible
4. THE Frontend SHALL display each Event with its sequence number, timestamp, stage name, and a summary line
5. WHILE no Run has been started, THE Frontend SHALL display an empty Event_Panel with placeholder text

### Requirement 6: Collapsible Event Details

**User Story:** As a researcher, I want to expand and collapse individual events, so that I can inspect verbose LLM inputs and outputs without cluttering the view.

#### Acceptance Criteria

1. THE Frontend SHALL render each Event as a Collapsible_Event with a clickable summary header
2. WHEN the user clicks a Collapsible_Event header, THE Frontend SHALL toggle the visibility of the Event detail body
3. THE Frontend SHALL render LLM call Events in collapsed state by default, showing only the stage name and a truncated summary
4. THE Frontend SHALL render the expanded detail body with the full LLM prompt and full LLM response in scrollable, syntax-highlighted text areas
5. THE Frontend SHALL render Python execution Events with stdout, stderr, and error message fields in the expanded detail body

### Requirement 7: Report Display

**User Story:** As a researcher, I want to see the final HTML report rendered below the events area when the run completes, so that I can read the research results.

#### Acceptance Criteria

1. WHEN the Run completes successfully, THE Frontend SHALL render the HTML report in the Report_Panel below the Event_Panel
2. THE Report_Panel SHALL be full-width and occupy the remaining vertical space below the Event_Panel
3. THE Report_Panel SHALL correctly render HTML tables with visible borders and proper alignment
4. THE Report_Panel SHALL correctly render images referenced by URL (CloudFront-served plot images) inline in the report
5. WHILE no report is available, THE Frontend SHALL hide the Report_Panel
6. IF the Run fails, THEN THE Frontend SHALL display the error message in the Report_Panel area instead of a report

### Requirement 8: Backend API Design

**User Story:** As a developer, I want a clean REST + SSE API surface, so that the frontend and backend communicate reliably.

#### Acceptance Criteria

1. THE Backend SHALL expose a POST endpoint that accepts a JSON body containing the research question and returns an SSE stream
2. THE Backend SHALL set appropriate CORS headers to allow requests from the Frontend origin
3. THE Backend SHALL return HTTP 400 with a descriptive error body when the request payload is missing or malformed
4. THE Backend SHALL return HTTP 500 with a structured error body when an internal server error occurs

### Requirement 9: Engine Event Adapter

**User Story:** As a developer, I want to convert the engine's existing print() calls into structured events, so that the GUI receives machine-readable progress data without rewriting the core engine logic.

#### Acceptance Criteria

1. THE Backend SHALL provide a callback mechanism that the ReportGenerator can invoke to emit Events instead of using print()
2. THE Backend SHALL capture each pipeline stage transition (model selection, analysis type, code generation, code execution, code fixing, code critique, summary generation, summary critique) as a distinct Event type
3. THE Backend SHALL include the full LLM prompt and response text in LLM call Events
4. THE Backend SHALL include stdout, stderr, error message, and duration in Python execution Events
5. THE Backend SHALL include the attempt number in code-fix Events

### Requirement 10: AWS Amplify Deployment

**User Story:** As a developer, I want to deploy the frontend and backend using AWS Amplify, so that the application is hosted and accessible.

#### Acceptance Criteria

1. THE Amplify_Deployment SHALL serve the Frontend as a static web application
2. THE Amplify_Deployment SHALL host the Backend as a compute resource accessible to the Frontend
3. THE Amplify_Deployment SHALL configure the Frontend build to produce optimized static assets
4. THE Amplify_Deployment SHALL route API requests from the Frontend to the Backend compute resource
5. THE Amplify_Deployment SHALL include an amplify.yml build specification file at the repository root
