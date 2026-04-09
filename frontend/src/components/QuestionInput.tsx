import { useState, type FormEvent } from "react";

interface QuestionInputProps {
  onSubmit: (question: string) => void;
  disabled: boolean;
}

export function QuestionInput({ onSubmit, disabled }: QuestionInputProps) {
  const [question, setQuestion] = useState("");
  const [validationError, setValidationError] = useState("");

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) {
      setValidationError("Please enter a research question.");
      return;
    }
    setValidationError("");
    onSubmit(trimmed);
  };

  return (
    <form onSubmit={handleSubmit} style={formStyle}>
      <textarea
        value={question}
        onChange={(e) => {
          setQuestion(e.target.value);
          if (validationError) setValidationError("");
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSubmit(e);
          }
        }}
        placeholder="Enter your research question... (Enter to submit, Shift+Enter for newline)"
        disabled={disabled}
        rows={3}
        style={{
          ...textareaStyle,
          ...(disabled ? disabledStyle : {}),
        }}
        aria-label="Research question"
        aria-invalid={!!validationError}
        aria-describedby={validationError ? "question-error" : undefined}
      />
      <div style={buttonRowStyle}>
        {validationError && (
          <p id="question-error" role="alert" style={errorStyle}>
            {validationError}
          </p>
        )}
        <button
          type="submit"
          disabled={disabled}
          style={{
            ...buttonStyle,
            ...(disabled ? disabledButtonStyle : {}),
          }}
        >
          Start Research
        </button>
      </div>
    </form>
  );
}

const formStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  height: "100%",
  padding: "0.75rem 0.75rem 0.5rem",
  boxSizing: "border-box",
};

const textareaStyle: React.CSSProperties = {
  flex: 1,
  resize: "none",
  padding: "0.5rem 0.75rem",
  fontSize: "1rem",
  border: "1px solid #ccc",
  borderRadius: "4px",
  outline: "none",
  fontFamily: "inherit",
  lineHeight: 1.5,
  minHeight: 0,
};

const disabledStyle: React.CSSProperties = {
  backgroundColor: "#f5f5f5",
  cursor: "not-allowed",
};

const buttonRowStyle: React.CSSProperties = {
  display: "flex",
  justifyContent: "space-between",
  alignItems: "center",
  marginTop: "0.5rem",
  gap: "0.5rem",
};

const buttonStyle: React.CSSProperties = {
  padding: "0.5rem 1.25rem",
  fontSize: "0.9rem",
  fontWeight: 600,
  color: "#fff",
  backgroundColor: "#0070f3",
  border: "none",
  borderRadius: "4px",
  cursor: "pointer",
  whiteSpace: "nowrap",
  marginLeft: "auto",
};

const disabledButtonStyle: React.CSSProperties = {
  backgroundColor: "#999",
  cursor: "not-allowed",
};

const errorStyle: React.CSSProperties = {
  color: "#d32f2f",
  fontSize: "0.875rem",
  margin: 0,
};
