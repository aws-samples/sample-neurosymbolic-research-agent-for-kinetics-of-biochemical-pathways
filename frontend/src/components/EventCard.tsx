import { useState } from "react";
import { marked } from "marked";
import type { PipelineEvent, PipelineStage } from "../types/events";
import { SafeHtml } from "./SafeHtml";

interface EventCardProps {
  event: PipelineEvent;
}

const STAGE_LABELS: Record<PipelineStage, string> = {
  choose_model: "Model Selection",
  choose_analysis_type: "Analysis Type",
  write_copasi_code: "Code Generation",
  run_code: "Run Code",
  fix_code: "Code Fix",
  code_critique: "Code Critique",
  evaluate_code_critique: "Evaluate Critique",
  implement_code_critique: "Implement Critique",
  generate_final_code: "Final Code",
  summarize_result: "Summarize Result",
  summary_critique: "Summary Critique",
  evaluate_summary_critique: "Evaluate Summary Critique",
  implement_summary_critique: "Implement Summary Critique",
  generate_final_summary: "Final Summary",
};

function stageName(stage: PipelineStage): string {
  return STAGE_LABELS[stage] ?? stage;
}

function formatTimestamp(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch {
    return iso;
  }
}

function summaryFor(event: PipelineEvent): string {
  switch (event.event_type) {
    case "stage_start":
      return event.message || "Starting...";
    case "stage_complete":
      return event.message || "Done";
    case "llm_call":
      return `LLM call (${event.model_id}) — ${event.response.slice(0, 80)}${event.response.length > 80 ? "…" : ""}`;
    case "code_execution":
      return event.error_message
        ? `Error: ${event.error_message.slice(0, 80)}`
        : `Completed in ${event.duration_secs.toFixed(1)}s`;
    case "code_fix":
      return `Attempt ${event.attempt_number}/${event.max_attempts} — ${event.message}`;
    case "run_complete":
      return "Run finished successfully";
    case "run_error":
      return `Error: ${event.error_message}`;
  }
}

function hasBody(event: PipelineEvent): boolean {
  if (event.event_type === "stage_start") return false;
  if (event.event_type === "stage_complete") {
    const text = event.result_summary || "";
    return text !== "" && text !== event.message;
  }
  return true;
}

function defaultExpanded(event: PipelineEvent): boolean {
  // LLM calls collapsed by default; others expanded
  if (event.event_type === "llm_call") return false;
  if (event.event_type === "stage_start") return false;
  return true;
}

export function EventCard({ event }: EventCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded(event));
  const expandable = hasBody(event);
  const isStageStart = event.event_type === "stage_start";
  const isError = event.event_type === "run_error";
  const stageLabel = "stage" in event ? stageName(event.stage) : event.event_type;

  return (
    <div style={{ ...cardStyle, ...(isError ? errorCardStyle : {}) }}>
      <div
        role="button"
        tabIndex={0}
        aria-expanded={expandable ? expanded : undefined}
        onClick={() => expandable && setExpanded((v) => !v)}
        onKeyDown={(e) => {
          if (expandable && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            setExpanded((v) => !v);
          }
        }}
        style={{
          ...headerStyle,
          cursor: expandable ? "pointer" : "default",
        }}
      >
        <span style={seqStyle}>[{event.seq}]</span>
        <span style={timeStyle}>{formatTimestamp(event.timestamp)}</span>
        <span style={stageStyle}>{stageLabel}</span>
        {isStageStart && <span style={spinnerStyle} aria-label="In progress">⟳</span>}
        {expandable && <span style={chevronStyle}>{expanded ? "▾" : "▸"}</span>}
        <span style={summaryStyle}>{summaryFor(event)}</span>
      </div>

      {expandable && expanded && (
        <div style={bodyStyle}>{renderBody(event)}</div>
      )}
    </div>
  );
}

function renderBody(event: PipelineEvent) {
  switch (event.event_type) {
    case "llm_call":
      return (
        <>
          <details style={detailsStyle}>
            <summary style={detailsSummaryStyle}>Prompt</summary>
            <pre style={preStyle}>{event.prompt}</pre>
          </details>
          <div style={labelStyle}>Response</div>
          <SafeHtml
            className="report-content"
            style={resizableMdStyle}
            html={marked.parse(event.response, { async: false }) as string}
          />
        </>
      );
    case "code_execution":
      return (
        <>
          <details style={detailsStyle}>
            <summary style={detailsSummaryStyle}>Code</summary>
            <pre style={preStyle}>{event.code}</pre>
          </details>
          <details style={detailsStyle}>
            <summary style={detailsSummaryStyle}>stdout</summary>
            <pre style={preStyle}>{event.stdout || "(empty)"}</pre>
          </details>
          {event.stderr ? (
            <details style={detailsStyle}>
              <summary style={{ ...detailsSummaryStyle, color: "#e65100" }}>stderr</summary>
              <pre style={{ ...preStyle, borderColor: "#e65100" }}>{event.stderr}</pre>
            </details>
          ) : (
            <div style={{ ...detailsSummaryStyle, marginTop: "0.5rem", marginBottom: "0.25rem" }}>
              stderr — No stderr
            </div>
          )}
          {event.error_message && (
            <>
              <div style={{ ...labelStyle, color: "#d32f2f" }}>Error</div>
              <pre style={{ ...preStyle, borderColor: "#d32f2f" }}>{event.error_message}</pre>
            </>
          )}
          <div style={metaStyle}>Duration: {event.duration_secs.toFixed(2)}s</div>
        </>
      );
    case "code_fix":
      return (
        <div style={metaStyle}>
          Attempt {event.attempt_number} of {event.max_attempts} — {event.message}
        </div>
      );
    case "stage_complete": {
      const text = event.result_summary || "";
      // No body if result_summary is empty or same as the header message
      if (!text || text === event.message) {
        return null;
      }
      // Check for code first — Python code often has # comments that look like markdown headings
      const looksLikeCode = /^(import |from |def |class |#!|if __name__|print\()/m.test(text)
        || (/\bimport\b/.test(text) && /\bdef\b|\bclass\b|\bprint\(/.test(text));
      if (looksLikeCode) {
        return <pre style={preStyle}>{text}</pre>;
      }
      // Only treat as markdown if it has markdown headings (## or ###)
      const looksLikeMarkdown = /^#{1,4}\s/m.test(text) && text.length > 100;
      if (looksLikeMarkdown) {
        return (
          <SafeHtml
            className="report-content"
            style={resizableMdStyle}
            html={marked.parse(text, { async: false }) as string}
          />
        );
      }
      return <div style={metaStyle}>{text}</div>;
    }
    case "run_complete":
      return <div style={metaStyle}>Report generated successfully.</div>;
    case "run_error":
      return (
        <>
          <div style={{ ...labelStyle, color: "#d32f2f" }}>{event.error_type}</div>
          <pre style={{ ...preStyle, borderColor: "#d32f2f" }}>{event.error_message}</pre>
        </>
      );
    default:
      return null;
  }
}

/* ---- Styles ---- */

const cardStyle: React.CSSProperties = {
  border: "1px solid #e0e0e0",
  borderRadius: "6px",
  marginBottom: "0.5rem",
  background: "#fff",
  overflow: "hidden",
};

const errorCardStyle: React.CSSProperties = {
  borderColor: "#d32f2f",
  background: "#fff5f5",
};

const headerStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: "0.5rem",
  padding: "0.5rem 0.75rem",
  fontSize: "0.875rem",
  fontFamily: "'SF Mono', Menlo, Consolas, monospace",
  userSelect: "none",
  flexWrap: "wrap",
};

const seqStyle: React.CSSProperties = {
  color: "#888",
  fontWeight: 600,
  flexShrink: 0,
};

const timeStyle: React.CSSProperties = {
  color: "#666",
  flexShrink: 0,
};

const stageStyle: React.CSSProperties = {
  fontWeight: 600,
  color: "#0070f3",
  flexShrink: 0,
};

const spinnerStyle: React.CSSProperties = {
  display: "inline-block",
  animation: "spin 1s linear infinite",
  fontSize: "1rem",
  flexShrink: 0,
};

const chevronStyle: React.CSSProperties = {
  color: "#999",
  flexShrink: 0,
};

const summaryStyle: React.CSSProperties = {
  color: "#444",
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
  flex: 1,
  minWidth: 0,
};

const bodyStyle: React.CSSProperties = {
  padding: "0.5rem 0.75rem",
  borderTop: "1px solid #eee",
  fontSize: "0.8125rem",
};

const labelStyle: React.CSSProperties = {
  fontWeight: 600,
  fontSize: "0.75rem",
  textTransform: "uppercase",
  letterSpacing: "0.05em",
  color: "#555",
  marginBottom: "0.25rem",
  marginTop: "0.5rem",
};

const preStyle: React.CSSProperties = {
  background: "#f8f9fa",
  border: "1px solid #e0e0e0",
  borderRadius: "4px",
  padding: "0.5rem",
  maxHeight: "300px",
  overflow: "auto",
  whiteSpace: "pre-wrap",
  wordBreak: "break-word",
  fontSize: "0.8125rem",
  fontFamily: "'SF Mono', Menlo, Consolas, monospace",
  margin: "0 0 0.25rem",
};

const metaStyle: React.CSSProperties = {
  color: "#666",
  fontSize: "0.8125rem",
  padding: "0.25rem 0",
};

const detailsStyle: React.CSSProperties = {
  marginTop: "0.5rem",
  marginBottom: "0.25rem",
};

const detailsSummaryStyle: React.CSSProperties = {
  fontWeight: 600,
  fontSize: "0.75rem",
  textTransform: "uppercase",
  letterSpacing: "0.05em",
  color: "#555",
  cursor: "pointer",
  userSelect: "none",
  marginBottom: "0.25rem",
};

const resizableMdStyle: React.CSSProperties = {
  overflow: "auto",
  resize: "vertical",
  minHeight: "80px",
  maxHeight: "600px",
  height: "200px",
  fontSize: "0.8125rem",
  lineHeight: 1.6,
  border: "1px solid #e0e0e0",
  borderRadius: "4px",
  padding: "0.5rem 0.75rem",
  background: "#fafafa",
};
