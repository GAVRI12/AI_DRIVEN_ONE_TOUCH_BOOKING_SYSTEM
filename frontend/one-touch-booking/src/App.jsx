// src/App.jsx
import ChatMessage from "./components/ChatMessage.jsx";
import ChatInput from "./components/ChatInput.jsx";
import ChatHistory from "./components/ChatHistory.jsx"; // ✅ new import
import { useChatbot } from "./hooks/useChatbot.js";
import AIItinerariesButton from "./components/AIItinerariesButton.jsx";
import "./styles.css";

export default function App() {
  const { messages, isTyping, input, setInput, send, listEndRef, itineraryReady } = useChatbot();

  const examplePrompts = [
    "Can you set up trip to New York",
    "I want to go Japan",
    "Planning trip to Mumbai",
  ];

  const handlePromptClick = (text) => {
    setInput(text);
    send(text);
  };

  return (
    <div className="app">
      <main className="chat-shell" role="main" aria-label="Chat area">
        {/* ✅ replaced inline JSX with ChatHistory */}
        <ChatHistory />

        <div className="chat" role="list" aria-label="Chat messages">
          {messages.length === 0 && !isTyping && (
            <div className="welcome">
              <div className="welcome-title">Welcome 👋</div>
              <p className="welcome-sub">
                Ask me anything. I'm an AI assistant.
              </p>
              <div className="welcome-prompts">
                {examplePrompts.map((s) => (
                  <button
                    key={s}
                    className="prompt-btn"
                    onClick={() => handlePromptClick(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => (
            <ChatMessage
              key={m.id}
              role={m.role}
              avatar={m.avatar}
              content={m.content}
              agentName={m.agentName}
              destinations={m.destinations}
            />
          ))}
          {/* ✅ Only show after supervisor + destination + weather completed */}
          {itineraryReady && <AIItinerariesButton />}

          <div ref={listEndRef} />
        </div>
      </main>

      <footer className="footer">
        <ChatInput
          value={input}
          onChange={setInput}
          onSend={() => send()}
          disabled={isTyping}
        />
      </footer>
    </div>
  );
}
