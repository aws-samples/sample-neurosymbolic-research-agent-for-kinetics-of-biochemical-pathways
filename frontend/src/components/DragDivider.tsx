import { useCallback, useRef } from "react";

interface DragDividerProps {
  onDrag: (deltaY: number) => void;
}

/**
 * A horizontal drag handle between two panels.
 * Reports vertical pixel deltas via onDrag while the user drags.
 */
export function DragDivider({ onDrag }: DragDividerProps) {
  const dragging = useRef(false);
  const lastY = useRef(0);

  const onMouseDown = useCallback(
    (e: React.MouseEvent) => {
      e.preventDefault();
      dragging.current = true;
      lastY.current = e.clientY;

      const onMouseMove = (ev: MouseEvent) => {
        if (!dragging.current) return;
        const delta = ev.clientY - lastY.current;
        lastY.current = ev.clientY;
        onDrag(delta);
      };

      const onMouseUp = () => {
        dragging.current = false;
        document.removeEventListener("mousemove", onMouseMove);
        document.removeEventListener("mouseup", onMouseUp);
        document.body.style.cursor = "";
        document.body.style.userSelect = "";
      };

      document.addEventListener("mousemove", onMouseMove);
      document.addEventListener("mouseup", onMouseUp);
      document.body.style.cursor = "row-resize";
      document.body.style.userSelect = "none";
    },
    [onDrag],
  );

  return (
    <div
      onMouseDown={onMouseDown}
      role="separator"
      aria-orientation="horizontal"
      tabIndex={0}
      style={dividerStyle}
    >
      <div style={handleStyle} />
    </div>
  );
}

const dividerStyle: React.CSSProperties = {
  height: "8px",
  cursor: "row-resize",
  display: "flex",
  alignItems: "center",
  justifyContent: "center",
  flexShrink: 0,
  background: "#f0f0f0",
  borderTop: "1px solid #ddd",
  borderBottom: "1px solid #ddd",
};

const handleStyle: React.CSSProperties = {
  width: "40px",
  height: "3px",
  borderRadius: "2px",
  background: "#bbb",
};
