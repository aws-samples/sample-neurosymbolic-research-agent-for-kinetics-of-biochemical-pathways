import { useState, useCallback, useRef } from "react";
import type { PipelineEvent, RunCompleteEvent, RunErrorEvent } from "../types/events";
import { startRun as apiStartRun } from "../api/client";

export type RunStatus = "idle" | "running" | "complete" | "error";

export interface Report {
  html: string;
  markdown: string;
}

export interface UseRunStreamReturn {
  events: PipelineEvent[];
  status: RunStatus;
  report: Report | null;
  error: string | null;
  startRun: (question: string) => Promise<void>;
}

/**
 * Hook that manages the SSE lifecycle for a research pipeline run.
 *
 * Calls POST /api/run via the API client, reads the response body as a
 * text/event-stream, parses each `data:` line into a PipelineEvent, and
 * updates React state accordingly.
 */
export function useRunStream(): UseRunStreamReturn {
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [status, setStatus] = useState<RunStatus>("idle");
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Guard against concurrent runs
  const runningRef = useRef(false);

  const startRun = useCallback(async (question: string) => {
    if (runningRef.current) return;
    runningRef.current = true;

    // Reset state for a new run
    setEvents([]);
    setStatus("running");
    setReport(null);
    setError(null);

    try {
      const response = await apiStartRun(question);
      const body = response.body;

      if (!body) {
        throw new Error("Response body is empty");
      }

      const reader = body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      // eslint-disable-next-line no-constant-condition
      while (true) {
        let result: ReadableStreamReadResult<Uint8Array>;
        try {
          result = await reader.read();
        } catch {
          // Stream read failure → connection lost
          setStatus("error");
          setError("Connection lost");
          break;
        }

        const { done, value } = result;

        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // Process complete lines from the buffer
        const lines = buffer.split("\n");
        // Keep the last (possibly incomplete) line in the buffer
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          const trimmed = line.trim();

          // SSE lines starting with "data: " carry the JSON payload
          if (!trimmed.startsWith("data:")) continue;

          const jsonStr = trimmed.slice("data:".length).trim();
          if (!jsonStr) continue;

          let event: PipelineEvent;
          try {
            event = JSON.parse(jsonStr) as PipelineEvent;
          } catch {
            // Malformed SSE message — skip and continue
            console.warn("Skipping malformed SSE message:", jsonStr);
            continue;
          }

          // Append event to the list
          setEvents((prev) => [...prev, event]);

          // Handle terminal events
          if (event.event_type === "run_complete") {
            const completeEvent = event as RunCompleteEvent;
            setReport({
              html: completeEvent.report_html,
              markdown: completeEvent.report_markdown,
            });
            setStatus("complete");
          } else if (event.event_type === "run_error") {
            const errorEvent = event as RunErrorEvent;
            setError(errorEvent.error_message);
            setStatus("error");
          }
        }
      }

      // If we exited the loop without a terminal event, mark complete
      // (only if still in running state — terminal events already set status)
      setStatus((prev) => (prev === "running" ? "complete" : prev));
    } catch (err: unknown) {
      // Network error or API error from the client
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      setStatus("error");
    } finally {
      runningRef.current = false;
    }
  }, []);

  return { events, status, report, error, startRun };
}
