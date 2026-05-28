import { useNavigate } from "react-router-dom";
import { API_BASE, SESSION_ID } from "../hooks/useChatbot.js";

export default function AIItinerariesButton() {
  const navigate = useNavigate();

  const handleClick = async () => {
    try {
      // ✅ Execute the state API when the button is clicked
      const res = await fetch(
        `${API_BASE}/chat/state?session_id=${encodeURIComponent(SESSION_ID)}`
      );
      const stateData = await res.json().catch(() => ({}));

      // ✅ Navigate and pass fetched state along to the page (fallback to just navigate)
      navigate("/ai-itineraries", { state: { stateData } });
    } catch (err) {
      // On error, still navigate — the page will fetch again as a fallback
      navigate("/ai-itineraries");
    }
  };

  return (
    <div className="ai-start-container">
      <button
        className="ai-start-btn"
        aria-label="AI Itineraries Completed"
        type="button"
        onClick={handleClick}
      >
        <span className="ai-stars" aria-hidden="true">
          <span className="star big">✦</span>
          <span className="star small left">✦</span>
          <span className="star small right">✦</span>
        </span>

        <span className="ai-text">
          <span className="ai-text-line">AI Itineraries</span>
          <span className="ai-text-line sub"> Completed</span>
        </span>
      </button>
    </div>
  );
}
