/**
 * TypeScript event types matching the backend Event schema (backend/models.py).
 */

/** All possible pipeline stages emitted by the InstrumentedReportGenerator. */
export type PipelineStage =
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

/** Common fields shared by every event in the SSE stream. */
export interface BaseEvent {
  seq: number;
  timestamp: string;
  run_id: string;
  event_type: string;
}

export interface StageStartEvent extends BaseEvent {
  event_type: "stage_start";
  stage: PipelineStage;
  message: string;
}

export interface StageCompleteEvent extends BaseEvent {
  event_type: "stage_complete";
  stage: PipelineStage;
  message: string;
  result_summary: string;
}

export interface LlmCallEvent extends BaseEvent {
  event_type: "llm_call";
  stage: PipelineStage;
  prompt: string;
  response: string;
  model_id: string;
}

export interface CodeExecutionEvent extends BaseEvent {
  event_type: "code_execution";
  stage: PipelineStage;
  code: string;
  stdout: string;
  stderr: string;
  error_message: string;
  duration_secs: number;
}

export interface CodeFixEvent extends BaseEvent {
  event_type: "code_fix";
  stage: PipelineStage;
  attempt_number: number;
  max_attempts: number;
  message: string;
}

export interface RunCompleteEvent extends BaseEvent {
  event_type: "run_complete";
  report_html: string;
  report_markdown: string;
}

export interface RunErrorEvent extends BaseEvent {
  event_type: "run_error";
  error_type: string;
  error_message: string;
}

/** Discriminated union of all pipeline event types. */
export type PipelineEvent =
  | StageStartEvent
  | StageCompleteEvent
  | LlmCallEvent
  | CodeExecutionEvent
  | CodeFixEvent
  | RunCompleteEvent
  | RunErrorEvent;
