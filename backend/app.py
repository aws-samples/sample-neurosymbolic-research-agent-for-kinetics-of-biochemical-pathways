"""FastAPI application for the Research Agent GUI backend.

Exposes a POST /api/run endpoint that accepts a research question
and returns an SSE stream of structured pipeline events.
"""

import logging
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from backend.models import RunErrorResponse, RunRequest
from backend.run_manager import RunManager

logger = logging.getLogger(__name__)

app = FastAPI(title="Research Agent GUI")

# Serve plot images from the runs directory
# URL pattern: /plots/{run_id}/plots/{filename}.png
_runs_dir = Path(__file__).resolve().parent.parent / "runs"
_runs_dir.mkdir(parents=True, exist_ok=True)
app.mount("/runs", StaticFiles(directory=str(_runs_dir)), name="runs")

# CORS — allow all origins during development (tighten for production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/api/run")
async def start_run(request: Request) -> StreamingResponse:
    """Accept a research question and return an SSE event stream.

    Returns:
        StreamingResponse with text/event-stream content type.

    Raises:
        HTTP 400 for missing/malformed request body.
        HTTP 500 for unexpected internal errors.
    """
    # --- Parse and validate request body ---
    try:
        body = await request.json()
    except Exception:
        error = RunErrorResponse(
            error_type="validation_error",
            error_message="Request body must be valid JSON",
        )
        return JSONResponse(status_code=400, content=error.model_dump())

    try:
        run_request = RunRequest(**body)
    except ValidationError as exc:
        error = RunErrorResponse(
            error_type="validation_error",
            error_message=str(exc),
        )
        return JSONResponse(status_code=400, content=error.model_dump())

    if not run_request.question.strip():
        error = RunErrorResponse(
            error_type="validation_error",
            error_message="question field must not be empty",
        )
        return JSONResponse(status_code=400, content=error.model_dump())

    # --- Create the SSE stream ---
    try:
        manager = RunManager(run_request.question)

        async def event_generator() -> AsyncGenerator[str, None]:
            try:
                async for chunk in manager.stream():
                    yield chunk
            except Exception as exc:
                logger.exception("Error during SSE stream")
                error_payload = RunErrorResponse(
                    error_type="internal_error",
                    error_message=str(exc),
                )
                yield f"data: {error_payload.model_dump_json()}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    except Exception as exc:
        logger.exception("Failed to start run")
        error = RunErrorResponse(
            error_type="internal_error",
            error_message=str(exc),
        )
        return JSONResponse(status_code=500, content=error.model_dump())
