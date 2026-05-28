// src/components/ChatInput.jsx
import { useEffect, useRef } from "react";

export default function ChatInput({ value, onChange, onSend, disabled }) {
  const ref = useRef(null);

  // Auto-resize up to ~7 lines
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "24px";
    const max = 180; // px ~ matches 7-8 lines
    el.style.height = Math.min(el.scrollHeight, max) + "px";
  }, [value]);

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      onSend();
    }
  };

  return (
    <div className="composer-wrap">
      <div className="composer">
        <div className="input-wrap">
          <textarea
            ref={ref}
            placeholder="Message the AI…"
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            disabled={disabled}
            aria-label="Message input"
          />
          {/* right-side small buttons row (attachment demo removed) */}
          <button
            className="send-btn"
            onClick={onSend}
            title="Send"
            disabled={disabled || !value.trim()}
          >
            Send
          </button>
        </div>
        {/* Stop button is optional in your flow; keep hidden for now */}
        {/* <button className="btn-outline" disabled>Stop</button> */}
      </div>
    </div>
  );
}
