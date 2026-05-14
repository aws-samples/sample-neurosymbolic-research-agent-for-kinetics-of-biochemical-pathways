import type { RunStatus } from "../hooks/useRunStream";
import { SafeHtml } from "./SafeHtml";

interface ReportPanelProps {
  report: { html: string; markdown: string } | null;
  error: string | null;
  status: RunStatus;
}

/**
 * Renders the final HTML report or an error message.
 *
 * - Hidden when no report is available and status is not 'error'.
 * - Shows a styled error box when the run fails.
 * - Renders the engine-generated HTML (tables, images, code blocks,
 *   details/summary collapsibles) using dangerouslySetInnerHTML.
 */
export function ReportPanel({ report, error, status }: ReportPanelProps) {
  // Show error box when run failed
  if (status === "error" && error) {
    return (
      <div style={containerStyle}>
        <div style={errorBoxStyle}>
          <strong>Run failed</strong>
          <p style={{ margin: "0.5rem 0 0" }}>{error}</p>
        </div>
      </div>
    );
  }

  // Placeholder when no report yet
  if (!report) {
    return (
      <div style={containerStyle}>
        <div style={placeholderStyle}>
          Report will appear here when the run completes
        </div>
      </div>
    );
  }

  return (
    <div style={containerStyle}>
      <style>{reportCss}</style>
      <SafeHtml
        className="report-content"
        html={report.html}
      />
    </div>
  );
}

/* ── Inline styles ── */

const containerStyle: React.CSSProperties = {
  width: "100%",
  flex: 1,
  overflowY: "auto",
  padding: "1rem",
  boxSizing: "border-box",
};

const errorBoxStyle: React.CSSProperties = {
  background: "#fef2f2",
  border: "1px solid #fca5a5",
  borderRadius: "0.5rem",
  color: "#991b1b",
  padding: "1rem 1.25rem",
  fontSize: "0.95rem",
  lineHeight: 1.5,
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

/* ── CSS injected into the page for report HTML content ── */

const reportCss = `
.report-content {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  line-height: 1.7;
  color: #1a1a1a;
  word-wrap: break-word;
}

/* ── Typography ── */
.report-content h1,
.report-content h2,
.report-content h3,
.report-content h4 {
  margin-top: 1.5em;
  margin-bottom: 0.5em;
  line-height: 1.3;
}

.report-content p {
  margin: 0.75em 0;
}

/* ── Tables ── */
.report-content table {
  border-collapse: collapse;
  width: 100%;
  margin: 1rem 0;
  font-size: 0.9rem;
}

.report-content th,
.report-content td {
  border: 1px solid #d1d5db;
  padding: 0.5rem 0.75rem;
  text-align: left;
  vertical-align: top;
}

.report-content th {
  background: #f3f4f6;
  font-weight: 600;
}

.report-content tr:nth-child(even) {
  background: #f9fafb;
}

/* ── Images ── */
.report-content img {
  max-width: 100%;
  height: auto;
  display: block;
  margin: 1rem auto;
  border-radius: 4px;
}

/* ── Code blocks (Pygments) ── */
.report-content pre {
  background: #f5f5f5;
  border: 1px solid #e5e7eb;
  border-radius: 0.375rem;
  padding: 1rem;
  overflow-x: auto;
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.85rem;
  line-height: 1.5;
  margin: 1rem 0;
}

.report-content code {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.85em;
}

.report-content :not(pre) > code {
  background: #f0f0f0;
  padding: 0.15em 0.35em;
  border-radius: 3px;
}

/* ── Details / Summary (collapsible sections) ── */
.report-content details {
  border: 1px solid #e5e7eb;
  border-radius: 0.375rem;
  margin: 1rem 0;
  padding: 0;
}

.report-content details > summary {
  cursor: pointer;
  padding: 0.75rem 1rem;
  font-weight: 600;
  background: #f9fafb;
  border-radius: 0.375rem;
  user-select: none;
  list-style: revert;
}

.report-content details[open] > summary {
  border-bottom: 1px solid #e5e7eb;
  border-radius: 0.375rem 0.375rem 0 0;
}

.report-content details > :not(summary) {
  padding: 0 1rem;
}

/* ── Links ── */
.report-content a {
  color: #2563eb;
  text-decoration: underline;
}

/* ── Lists ── */
.report-content ul,
.report-content ol {
  padding-left: 1.5em;
  margin: 0.75em 0;
}

.report-content li {
  margin: 0.25em 0;
}
`;
