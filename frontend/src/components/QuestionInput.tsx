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
      <div style={inputRowStyle}>
        <input
          type="text"
          value={question}
          onChange={(e) => {
            setQuestion(e.target.value);
            if (validationError) setValidationError("");
          }}
          placeholder="Enter your research question..."
          disabled={disabled}
          style={{
            ...inputStyle,
            ...(disabled ? disabledInputStyle : {}),
          }}
          aria-label="Research question"
          aria-invalid={!!validationError}
          aria-describedby={validationError ? "question-error" : undefined}
        />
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
      {validationError && (
        <p id="question-error" role="alert" style={errorStyle}>
          {validationError}
        </p>
      )}
    </form>
  );
}

const formStyle: React.CSSProperties = {
  width: "100%",
  marginBottom: "1rem",
};

const inputRowStyle: React.CSSProperties = {
  display: "flex",
  gap: "0.5rem",
};

const inputStyle: React.CSSProperties = {
  flex: 1,
  padding: "0.625rem 0.75rem",
  fontSize: "1rem",
  border: "1px solid #ccc",
  borderRadius: "4px",
  outline: "none",
};

const disabledInputStyle: React.CSSProperties = {
  backgroundColor: "#f5f5f5",
  cursor: "not-allowed",
};

const buttonStyle: React.CSSProperties = {
  padding: "0.625rem 1.25rem",
  fontSize: "1rem",
  fontWeight: 600,
  color: "#fff",
  backgroundColor: "#0070f3",
  border: "none",
  borderRadius: "4px",
  cursor: "pointer",
  whiteSpace: "nowrap",
};

const disabledButtonStyle: React.CSSProperties = {
  backgroundColor: "#999",
  cursor: "not-allowed",
};

const errorStyle: React.CSSProperties = {
  color: "#d32f2f",
  fontSize: "0.875rem",
  margin: "0.375rem 0 0",
};
