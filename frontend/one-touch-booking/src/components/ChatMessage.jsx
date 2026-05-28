// src/components/ChatMessage.jsx
// ChatGPT-style row with "U" / "AI" avatar squares and a clean bubble
export default function ChatMessage({ role, content }) {
  const isUser = role === "user";
  const label = isUser ? "U" : "AI";

  return (
    <div className={`msg ${isUser ? "user" : "assistant"}`} role="listitem">
      <div className="avatar" aria-hidden>{label}</div>
      <div className="bubble">
        <div style={{ whiteSpace: "pre-wrap" }}>
          {Array.isArray(content)
            ? content.join("\n")
            : content}
        </div>

        {/* message tools (copy / delete) — keep minimal for now
        <div className="msg-tools">
          <button className="btn-ghost" title="Copy" onClick={() => navigator.clipboard.writeText(
              Array.isArray(content) ? content.join("\n") : String(content)
          )}>⧉</button>
        </div>
        */}
      </div>
    </div>
  );
}
