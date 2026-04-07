"""Run manager that orchestrates engine execution and SSE streaming.

Creates an EngineEventAdapter, kicks off generate() in a background thread,
and yields SSE-formatted strings from the resulting event stream.
"""

import asyncio
from typing import AsyncGenerator

from backend.event_adapter import EngineEventAdapter


class RunManager:
    """Manages the lifecycle of a single research run.

    Bridges the sync ReportGenerator engine to an async SSE stream by
    delegating to EngineEventAdapter for event production and formatting
    each event as an SSE `data:` line.
    """

    def __init__(self, question: str):
        self._adapter = EngineEventAdapter(question)

    @property
    def run_id(self) -> str:
        """The unique run identifier for this execution."""
        return self._adapter.run_id

    async def stream(self) -> AsyncGenerator[str, None]:
        """Start the engine run and yield SSE-formatted event strings.

        Launches generate() in a background thread via the adapter,
        then reads events from the async queue and serializes each
        as ``data: {json}\\n\\n``.
        """
        # Start the engine in a background task so events begin flowing
        run_task = asyncio.create_task(self._adapter.run())

        async for event in self._adapter.event_stream():
            payload = event.model_dump_json()
            yield f"data: {payload}\n\n"

        # Ensure the background task completes cleanly
        await run_task
