"""Pydantic models for the Research Agent GUI backend API."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel

PipelineStage = Literal[
    "choose_model",
    "choose_analysis_type",
    "write_copasi_code",
    "run_code",
    "fix_code",
    "code_critique",
    "evaluate_code_critique",
    "implement_code_critique",
    "generate_final_code",
    "summarize_result",
    "summary_critique",
    "evaluate_summary_critique",
    "implement_summary_critique",
    "generate_final_summary",
]


class RunRequest(BaseModel):
    """Request body for POST /api/run."""

    question: str


class RunErrorResponse(BaseModel):
    """Structured error response for HTTP 400/500."""

    error_type: str
    error_message: str


class Event(BaseModel):
    """Union event model sent over the SSE stream.

    All events share seq, timestamp, run_id, and event_type.
    Optional fields are populated depending on event_type.
    """

    seq: int
    timestamp: datetime
    run_id: str
    event_type: Literal[
        "stage_start",
        "stage_complete",
        "llm_call",
        "code_execution",
        "code_fix",
        "run_complete",
        "run_error",
    ]

    # stage_start / stage_complete fields
    stage: Optional[PipelineStage] = None
    message: Optional[str] = None
    result_summary: Optional[str] = None

    # llm_call fields
    prompt: Optional[str] = None
    response: Optional[str] = None
    model_id: Optional[str] = None

    # code_execution fields
    code: Optional[str] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    error_message: Optional[str] = None
    duration_secs: Optional[float] = None

    # code_fix fields
    attempt_number: Optional[int] = None
    max_attempts: Optional[int] = None

    # run_complete fields
    report_html: Optional[str] = None
    report_markdown: Optional[str] = None

    # run_error fields
    error_type: Optional[str] = None
