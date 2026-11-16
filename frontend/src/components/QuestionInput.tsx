import { useState, useRef, useEffect, type FormEvent } from "react";

// The stock questions: the example questions from the README, so they are
// always in the History list. Keep them in step with the README.
const PRESET_QUESTIONS = [
  "What happens if I knock out MK in the MAPK cascade?",
  "What is the effect of knocking out MK, and ONLY MK, in the MAPK cascade?",
  "I'm interested in the MAPK cascade. Is it true that the steady-state " +
    "concentration of the activated signal, phosphorylated MAPK (MAPK-PP), is " +
    "most sensitive to the concentration of the initial trigger, MAPKKK " +
    "activator, rather than internal phosphatase levels?",
  "In the zinc homeostasis system in E. coli, what is the temporal response of " +
    "ZntA expression to a sudden pulse of extracellular zinc?",
  "In the zinc homeostasis system in E. coli, what is the temporal response of " +
    "ZntA expression to a sudden pulse of intracellular zinc?",
];

interface QuestionInputProps {
  onSubmit: (question: string) => void;
  disabled: boolean;
}

export function QuestionInput({ onSubmit, disabled }: QuestionInputProps) {
  const [question, setQuestion] = useState("");
  const [validationError, setValidationError] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [history, setHistory] = useState<string[]>([...PRESET_QUESTIONS]);
  const historyRef = useRef<HTMLDivElement>(null);
  const historyButtonRef = useRef<HTMLButtonElement>(null);
  // Where the menu opens. It is fixed to the window, because the panel around
  // it clips anything that sticks out, and it opens downward from the button.
  const [menuPos, setMenuPos] = useState({ top: 0, right: 0, maxHeight: 300 });

  const toggleHistory = () => {
    if (!showHistory && historyButtonRef.current) {
      const rect = historyButtonRef.current.getBoundingClientRect();
      const top = rect.bottom + 4;
      setMenuPos({
        top,
        right: window.innerWidth - rect.right,
        maxHeight: Math.max(120, Math.min(360, window.innerHeight - top - 12)),
      });
    }
    setShowHistory((v) => !v);
  };

  // Close dropdown when clicking outside, or when the window is resized
  useEffect(() => {
    if (!showHistory) return;
    const handler = (e: MouseEvent) => {
      if (historyRef.current && !historyRef.current.contains(e.target as Node)) {
        setShowHistory(false);
      }
    };
    const close = () => setShowHistory(false);
    document.addEventListener("mousedown", handler);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("mousedown", handler);
      window.removeEventListener("resize", close);
    };
  }, [showHistory]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) {
      setValidationError("Please enter a research question.");
      return;
    }
    setValidationError("");
    // Add to history if not a duplicate
    if (!history.includes(trimmed)) {
      setHistory((prev) => [trimmed, ...prev]);
    }
    onSubmit(trimmed);
  };

  const selectQuestion = (q: string) => {
    setQuestion(q);
    setShowHistory(false);
    setValidationError("");
  };

  return (
    <form onSubmit={handleSubmit} style={formStyle}>
      <textarea
        autoFocus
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
        <div style={buttonGroupStyle}>
          <div style={historyWrapperStyle} ref={historyRef}>
            <button
              type="button"
              ref={historyButtonRef}
              onClick={toggleHistory}
              style={historyButtonStyle}
            >
              History ▾
            </button>
            {showHistory && (
              <div
                style={{
                  ...dropdownStyle,
                  top: menuPos.top,
                  right: menuPos.right,
                  maxHeight: menuPos.maxHeight,
                }}
              >
                {history.map((q, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => selectQuestion(q)}
                    style={dropdownItemStyle}
                  >
                    {q}
                  </button>
                ))}
              </div>
            )}
          </div>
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

const buttonGroupStyle: React.CSSProperties = {
  display: "flex",
  gap: "0.5rem",
  marginLeft: "auto",
  alignItems: "center",
};

const historyWrapperStyle: React.CSSProperties = {
  position: "relative",
};

const historyButtonStyle: React.CSSProperties = {
  padding: "0.5rem 1rem",
  fontSize: "0.9rem",
  fontWeight: 600,
  color: "#333",
  backgroundColor: "#f0f0f0",
  border: "1px solid #ccc",
  borderRadius: "4px",
  cursor: "pointer",
  whiteSpace: "nowrap",
};

const dropdownStyle: React.CSSProperties = {
  position: "fixed",
  minWidth: "300px",
  maxWidth: "min(560px, calc(100vw - 24px))",
  background: "#fff",
  border: "1px solid #ddd",
  borderRadius: "6px",
  boxShadow: "0 4px 12px rgba(0,0,0,0.15)",
  zIndex: 100,
  overflowY: "auto",
};

const dropdownItemStyle: React.CSSProperties = {
  display: "block",
  width: "100%",
  padding: "0.625rem 0.75rem",
  fontSize: "0.875rem",
  textAlign: "left",
  background: "none",
  border: "none",
  borderBottom: "1px solid #f0f0f0",
  cursor: "pointer",
  color: "#333",
  lineHeight: 1.4,
};

const buttonStyle: React.CSSProperties = {
  padding: "0.5rem 1.25rem",
  fontSize: "0.9rem",
  fontWeight: 600,
  color: "#fff",
  backgroundColor: "var(--brand-blue)",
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
  margin: 0,
};
