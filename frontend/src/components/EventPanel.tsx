import { useEffect, useRef } from "react";
import type { PipelineEvent } from "../types/events";
import type { RunStatus } from "../hooks/useRunStream";
import { EventCard } from "./EventCard";

interface EventPanelProps {
  events: PipelineEvent[];
  status: RunStatus;
}

/**
 * Scrollable container that lists EventCard components for each pipeline event.
 * Auto-scrolls to the bottom when new events arrive.
 * Shows placeholder text when idle with no events.
 */
export function EventPanel({ events, status }: EventPanelProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom when events change
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [events]);

  const showPlaceholder = events.length === 0 && status === "idle";

  const runId = events.length > 0 ? events[0]!.run_id : null;

  return (
    <div style={containerStyle}>
      {showPlaceholder ? (
        <div style={placeholderStyle}>
          Start a research run to see events here
        </div>
      ) : (
        <>
          {runId && (
            <div style={runIdStyle}>
              Run ID: <code>{runId}</code>
            </div>
          )}
          {events.map((event) => (
            <EventCard key={event.seq} event={event} />
          ))}
        </>
      )}
      <div ref={bottomRef} />
    </div>
  );
}

const containerStyle: React.CSSProperties = {
  width: "100%",
  flex: 1,
  overflowY: "auto",
  padding: "0.75rem",
  boxSizing: "border-box",
};

const placeholderStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  height: "100%",
  color: "#999",
  fontSize: "1rem",
  fontStyle: "italic",
};

const runIdStyle: React.CSSProperties = {
  padding: "0.375rem 0.75rem",
  marginBottom: "0.5rem",
  fontSize: "0.8rem",
  color: "#666",
  background: "#f5f5f5",
  borderRadius: "4px",
  fontFamily: "'SF Mono', Menlo, Consolas, monospace",
};
