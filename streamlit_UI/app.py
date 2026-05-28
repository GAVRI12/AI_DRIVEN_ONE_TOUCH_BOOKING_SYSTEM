# app.py
import time
import datetime
import streamlit as st
import streamlit.components.v1 as components
import requests
import json
import uuid
from typing import Dict, Any, List
import os
from urllib.parse import urlparse  # + added



# ---------- Page & Styling ----------
st.set_page_config(
    page_title="AI Driven Itineraries",
    page_icon="💬",
    layout="centered",
    initial_sidebar_state="expanded",
)

# Custom CSS for responsive, bubble-style chat + sidebar styling
st.markdown(
    """
    <style>
    /* Page padding for a chat-like feel */
    .main > div {
        padding: 0 1rem 2.5rem 1rem;
        max-width: 860px;
        margin: 0 auto;
    }
    /* Subtle rounded bubbles */
    .stChatMessage[data-testid="stChatMessage"] {
        border-radius: 14px;
        padding: .6rem .8rem;
        border: 1px solid rgba(0,0,0,.06);
        background: rgba(0,0,0,.02);
        margin-bottom: .5rem;
    }
    .stChatMessage[data-testid="stChatMessage"]:has(div[data-testid="stChatMessageAvatarUser"]) {
        background: rgba(0, 122, 255, .06);
    }
    .stChatMessage[data-testid="stChatMessage"]:has(div[data-testid="stChatMessageAvatarAssistant"]) {
        background: rgba(0, 0, 0, .03);
    }
    /* Make code blocks inside bubbles look nice */
    pre, code, .markdown-text pre {
        white-space: pre-wrap !important;
        word-wrap: break-word !important;
    }

    /* Sidebar spacing */
    [data-testid="stSidebar"] .section {
        margin-bottom: 1.5rem;
    }

    /* Mobile tweaks */
    @media (max-width: 640px) {
        .main > div { padding: 0 .5rem 2.25rem .5rem; }
    }

    .mini-blog-card {
        border: 1px solid rgba(0,0,0,.06);
        border-radius: 12px;
        padding: 0.75rem;
        background: #fff;
        box-shadow: 0 1px 2px rgba(0,0,0,.04);
        margin-bottom: 0.75rem;
    }
    .mini-blog-card h4 {
        margin: 0 0 .25rem 0;
        font-size: 1.05rem;
        line-height: 1.2;
    }
    .mini-blog-card p {
        margin: .5rem 0 0 0;
        color: #444;
        font-size: .92rem;
    }
    .mini-blog-img {
        width: 100%;
        height: 180px;
        object-fit: cover;
        border-radius: 10px;
        border: 1px solid rgba(0,0,0,.06);
        background: #f7f7f7;
    }
    .mini-blog-meta {
        font-size: .85rem;
        color: #666;
        margin-top: .35rem;
    }
    .mini-weather {
        border: 1px solid rgba(0,0,0,.06);
        border-radius: 12px;
        padding: .75rem;
        background: #fff;
        box-shadow: 0 1px 2px rgba(0,0,0,.04);
    }
    .mini-weather h4 {
        margin: 0 0 .5rem 0;
    }
    .wx-row {
        display: grid;
        grid-template-columns: 1fr auto auto;
        gap: .5rem;
        padding: .4rem .35rem;
        border-radius: 8px;
    }
    .wx-row:nth-child(odd) {
        background: rgba(0,0,0,.02);
    
        }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("💬 AI Driven Itineraries")

# ---------- Configuration ----------
# FastAPI backend URL - you can make this configurable
FASTAPI_BASE_URL = "http://localhost:8000"

# ---------- Session State ----------
if "messages" not in st.session_state:
    st.session_state.messages = [
        {
            "role": "assistant",
            "content": "👋 Hey! Where are you thinking of traveling next? "
                       "Tell me a destination and I’ll craft a plan that fits your vibes ✈️🌍"
        }
    ]

    
if "typing_speed" not in st.session_state:
    st.session_state.typing_speed = 25  # words per second

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

if "chat_sessions" not in st.session_state:
    st.session_state.chat_sessions = []
if "active_chat_id" not in st.session_state:
    st.session_state.active_chat_id = st.session_state.session_id
if not st.session_state.chat_sessions:
    st.session_state.chat_sessions = [
        {
            "id": "demo-1",
            "title": "Trip ideas to Kyoto",
            "created_at": "2025-07-12T09:15:00",
            "messages": [
                {"role": "assistant", "content": "Sure! When are you planning to go?"},
                {"role": "user", "content": "Looking for a 3-day itinerary in spring."},
                {"role": "assistant", "content": "Day 1: Fushimi Inari & Gion • Day 2: Arashiyama • Day 3: Kiyomizu-dera + Nishiki Market."}
            ],
            "session_id": "demo-session-1"
        },
        {
            "id": "demo-2",
            "title": "Pandas: CSV read error",
            "created_at": "2025-08-03T14:02:00",
            "messages": [
                {"role": "user", "content": "Why do I get 'ParserError: Error tokenizing data' in pandas?"},
                {"role": "assistant", "content": "Often a mismatched delimiter or unescaped quotes. Try: pd.read_csv('file.csv', on_bad_lines='skip') or specify sep=',' and quoting."},
                {"role": "user", "content": "That worked, thanks!"}
            ],
            "session_id": "demo-session-2"
        },
        {
            "id": "demo-3",
            "title": "Summarize an article",
            "created_at": "2025-09-01T18:30:00",
            "messages": [
                {"role": "assistant", "content": "Drop the text and I’ll summarize it in 5 bullets."},
                {"role": "user", "content": "Make it concise and include 2 action items."},
                {"role": "assistant", "content": "Got it — I’ll keep it tight and end with actionables."}
            ],
            "session_id": "demo-session-3"
        }
    ]

# ---------- Backend helpers ----------
@st.cache_data(ttl=30, show_spinner=False)
def fetch_all_transcripts() -> Dict[str, Any]:
    """
    Hit FastAPI /chat/transcripts-all and return the JSON.
    Shape: { "total": int, "items": [ {session_id, snapshot_ts, transcript}, ... ] }
    """
    try:
        r = requests.get(f"{FASTAPI_BASE_URL}/chat/transcripts-all", timeout=10)
        if r.status_code == 200:
            return r.json()  # { total, items }
        return {"total": 0, "items": []}
    except Exception:
        return {"total": 0, "items": []}


# ---------- Utility: Generate AI text from FastAPI backend ----------
def generate_ai_reply(user_text: str) -> str:
    """
    Send request to FastAPI backend and return the response.
    """
    # Prepare the request payload
    payload = {
        "input": user_text,
        "session_id": st.session_state.session_id
    }

    # Show spinner and allow agents to finish (destination/weather may take time)
    with st.spinner("⏳ thinking..."):
        try:
            # Make request to FastAPI backend (extended timeout)
            response = requests.post(
                f"{FASTAPI_BASE_URL}/chat",
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=180  # ↑ was 30; give agents time to complete
            )

            if response.status_code == 200:
                data = response.json()
                # Only return the conversational reply; structured agent outputs
                # are shown in the Mini Blog & Forecast panel below.
                return data.get("response", "")
            else:
                return f"❌ Error: Backend returned status {response.status_code}. Please check if the FastAPI server is running."

        except requests.exceptions.ConnectionError:
            return "❌ Connection Error: Could not connect to FastAPI backend. Please make sure the server is running."
        except requests.exceptions.Timeout:
            return "❌ Timeout Error: The request took too long. Please try again."
        except Exception as e:
            return f"❌ Error: {str(e)}"

def check_backend_health() -> bool:
    """Check if the FastAPI backend is running and accessible."""
    try:
        response = requests.get(f"{FASTAPI_BASE_URL}/ping", timeout=5)
        return response.status_code == 200
    except:
        return False


# ++++++++++++++++++++++++++++++++
# + Blog data fetcher (cached)
# ++++++++++++++++++++++++++++++++
@st.cache_data(ttl=20, show_spinner=False)
def fetch_blog_data(session_id: str):
    try:
        r = requests.get(
            f"{FASTAPI_BASE_URL}/chat/blog-data",
            params={"session_id": session_id},
            timeout=10,
        )
        if r.status_code == 200:
            return r.json()
        return {"session_id": session_id, "rank_place": [], "weather_result": []}
    except Exception:
        return {"session_id": session_id, "rank_place": [], "weather_result": []}

# ++++++++++++++++++++++++++++++++
# + Mini Blog render utilities
# ++++++++++++++++++++++++++++++++
def _domain_from_url(url: str) -> str:
    try:
        net = urlparse(url if url.startswith("http") else f"https://{url}")
        return net.netloc.replace("www.", "")
    except Exception:
        return url

def render_destination_blog(rank_place_rows):
    import json as _json
    if not rank_place_rows:
        st.info("No destination results yet — ask about a place or interests to populate this.")
        return
    for item in rank_place_rows:
        title = item.get("title") or "Untitled"
        url = item.get("url") or item.get("website") or ""
        website = item.get("website") or _domain_from_url(url) if url else ""
        snippet = item.get("snippet") or ""
        images_json = item.get("images_json") or "[]"
        try:
            imgs = _json.loads(images_json) if isinstance(images_json, str) else (images_json or [])
        except Exception:
            imgs = []
        img = imgs[0] if imgs else None

        st.markdown('<div class="mini-blog-card">', unsafe_allow_html=True)
        c1, c2 = st.columns([1,2])
        with c1:
            if img:
                st.image(img, use_container_width=True)
            else:
                st.markdown('<div class="mini-blog-img"></div>', unsafe_allow_html=True)
        with c2:
            st.markdown(f"<h4>{title}</h4>", unsafe_allow_html=True)
            if url:
                st.markdown(f"[{_domain_from_url(url)}]({url})")
            elif website:
                st.markdown(f"{website}")
            if snippet:
                st.markdown(f"<p>{snippet}</p>", unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

def render_weather_card(weather_rows):
    import json as _json
    if not weather_rows:
        st.info("No weather forecast yet.")
        return
    w = weather_rows[0]  # use latest
    loc = w.get("resolved_name") or (w.get("query") or "Destination")
    raw = w.get("raw_json") or "{}"
    try:
        raw_obj = _json.loads(raw) if isinstance(raw, str) else (raw or {})
        daily = raw_obj.get("daily_forecast") or []
    except Exception:
        daily = []

    st.markdown('<div class="mini-weather">', unsafe_allow_html=True)
    st.markdown(f"<h4>Weather — {loc}</h4>", unsafe_allow_html=True)
    if not daily:
        st.write("No daily forecast available.")
    else:
        for d in daily:
            date = d.get("date", "")
            tmin = d.get("temperature_2m_min", "")
            tmax = d.get("temperature_2m_max", "")
            desc = d.get("weather_description", "") or ""
            st.markdown(
                f"""
                <div class="wx-row">
                    <div><strong>{date}</strong><br/><span class="mini-blog-meta">{desc}</span></div>
                    <div>↓ {tmin}°C</div>
                    <div>↑ {tmax}°C</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
    st.markdown("</div>", unsafe_allow_html=True)


# ---------- History helpers ----------
@st.cache_data(ttl=15, show_spinner=False)
def fetch_history(session_id: str) -> Dict[str, Any]:
    try:
        r = requests.get(f"{FASTAPI_BASE_URL}/chat/history", params={"session_id": session_id}, timeout=10)
        if r.status_code == 200:
            return r.json()
        return {"session_id": session_id, "total": 0, "items": []}
    except Exception:
        return {"session_id": session_id, "total": 0, "items": []}

def _load_session_into_ui(session_id: str):
    """
    Pull chat history from backend and hydrate st.session_state so the user can continue.
    """
    data = fetch_history(session_id)
    msgs = []
    # Only render items explicitly marked as message_type "human" or "reply"
    for it in data.get("items", []):
        mtype = (it.get("message_type") or "").strip().lower()
        if mtype == "human":
            h = (it.get("human") or "").strip()
            if h:
                msgs.append({"role": "user", "content": h})
        elif mtype == "reply":
            a = (it.get("reply") or it.get("ai") or "").strip()
            if a:
                msgs.append({"role": "assistant", "content": a})
        # ignore all other message types
    if not msgs:
        msgs = [{"role": "assistant", "content": "Resumed this chat. What would you like to do next?"}]
    st.session_state.messages = msgs
    st.session_state.session_id = data.get("session_id", session_id)
    st.session_state.active_chat_id = data.get("session_id", session_id)
    st.toast("↩️ Resumed previous chat", icon="✅")
    st.rerun()

# --- NEW: backend delete helper ---
def _delete_session_on_server(session_id: str) -> bool:
    try:
        r = requests.delete(f"{FASTAPI_BASE_URL}/chat/session", params={"session_id": session_id}, timeout=10)
        return r.status_code == 200 and (r.json().get("ok") is True)
    except Exception:
        return False

# NEW: helpers to save + title a chat
def _first_user_text(messages):
    for m in messages:
        if m.get("role") == "user" and m.get("content"):
            return m["content"].strip()
    return ""

def _render_session_limit_body(detail: Dict[str, Any]):
    # Minimal dialog: just show the message and a Close button.
    st.write(detail.get("message", "You've reached the maximum number of chats."))

    if st.button("Close", use_container_width=True, key="close_limit_dialog"):
        st.rerun()


def show_session_limit_dialog(detail: Dict[str, Any]):
    """
    Compatibility wrapper: use st.modal if available; else fallback to a sidebar expander.
    """
    modal_ctx = getattr(st, "modal", None)
    if callable(modal_ctx):
        with modal_ctx("Chat limit reached (max 3)"):
            _render_session_limit_body(detail)
    else:
        # Fallback UI if this Streamlit build has no st.modal
        with st.sidebar.expander("Chat limit reached (max 3)", expanded=True):
            _render_session_limit_body(detail)

def save_current_chat():
    """Persist current chat to sidebar history (if it has any user message)."""
    msgs = [m.copy() for m in st.session_state.messages]
    if not any(m.get("role") == "user" for m in msgs):
        return  # don't save empty chats
    title_src = _first_user_text(msgs) or f"Chat {datetime.datetime.now().strftime('%b %d, %H:%M')}"
    title = (title_src[:36] + "…") if len(title_src) > 36 else title_src
    st.session_state.chat_sessions.append({
        "id": str(uuid.uuid4()),
        "title": title,
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "messages": msgs,
        "session_id": st.session_state.session_id,
    })


# ---------- Backend Status Check ----------
backend_healthy = check_backend_health()
if not backend_healthy:
    st.error("⚠️ **Backend Connection Issue**: Cannot connect to the FastAPI server. Please make sure the backend is running with `python main.py`")
    st.info("💡 **To start the backend**: Navigate to the `backend` folder and run `python main.py`")



# ---------- Display Messages with FAQ ----------
clicked_faq = None
for idx, msg in enumerate(st.session_state.messages):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

        # Show FAQ buttons directly below the very first assistant message
        if idx == 0 and msg.get("role") == "assistant":
            faq_options = ["I want to go Mumbai", "Want to visit Delhi"]
            cols = st.columns(2)
            for i, q in enumerate(faq_options):
                with cols[i % 2]:
                    if st.button(q, key=f"faq_{i}", use_container_width=True):
                        clicked_faq = q

# ---------- Chat Input (Always Show) ----------
prompt = st.chat_input("Type your message and press Enter...")

# Handle FAQ click or regular input
if clicked_faq:
    prompt = clicked_faq

if prompt:
    # Check if we're at session limit before processing the message
    try:
        # First check if current session exists on backend
        resp = requests.get(f"{FASTAPI_BASE_URL}/chat/sessions", timeout=10)
        if resp.status_code == 200:
            sessions_data = resp.json()
            total_sessions = sessions_data.get("total", 0)
            
            # If we have 3+ sessions and current session_id is not in the list,
            # this would be a new session, so block it
            existing_session_ids = [s["session_id"] for s in sessions_data.get("sessions", [])]
            current_session_exists = st.session_state.session_id in existing_session_ids
            
            if total_sessions >= 3 and not current_session_exists:
                # Show limit dialog instead of processing message
                detail = {
                    "message": f"Session limit reached ({3}). Delete existing chats to start a new one.",
                    "max_sessions": 3,
                    "sessions": sessions_data.get("sessions", [])
                }
                show_session_limit_dialog(detail)
                st.stop()  # Prevent further processing
                
    except Exception as e:
        # If we can't check, let it proceed (backend might be down)
        pass
    
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # Get AI response from FastAPI backend
    full_text = generate_ai_reply(prompt)
    delay = 1.0 / max(1, st.session_state.typing_speed)
    import re
    with st.chat_message("assistant"):
        placeholder = st.empty()
        streamed = ""
        tokens = re.split(r'(\s+)', full_text)
        for tok in tokens:
            if tok:
                tok = tok.replace("\r\n", "\n").replace("\r", "\n")
                tok = tok.replace("\n", "\n\n")
                streamed += tok
                placeholder.markdown(streamed)
                if not tok.isspace():
                    time.sleep(delay)
    st.session_state.messages.append({"role": "assistant", "content": full_text})

    # --- Mini Blog + Weather (70/30 split) ---
    with st.container():
        blog_data = fetch_blog_data(st.session_state.session_id)
        if blog_data.get("rank_place") or blog_data.get("weather_result"):
            st.markdown("### 📰 Mini Blog & Forecast")
            left, right = st.columns([7, 3], vertical_alignment="top")
            with left:
                render_destination_blog(blog_data.get("rank_place", []))
            with right:
                render_weather_card(blog_data.get("weather_result", []))



# ---------- Sidebar ----------
with st.sidebar:
    # ---- Section 1: Icons ----
    st.markdown('<div class="section">', unsafe_allow_html=True)
    if st.button("🆕 New Chat", use_container_width=True):
        save_current_chat()
        try:
            resp = requests.post(f"{FASTAPI_BASE_URL}/chat/new-session", timeout=10)
            if resp.status_code == 200:
                new_sid = resp.json()["session_id"]
                st.session_state.messages = [
                    {"role": "assistant", "content": "Started a new chat. What's up?"}
                ]
                st.session_state.session_id = new_sid
                st.session_state.active_chat_id = new_sid
                st.rerun()
            elif resp.status_code == 409:
                detail = resp.json().get("detail", {})
                show_session_limit_dialog(detail)
            else:
                st.error(f"Create session failed: {resp.status_code}")
        except Exception as e:
            st.error(f"Unable to reach backend: {e}")

    
            
    # ---- Section 1.6: Clear Chat (delete ALL sessions via backend) ----
    if st.button("🧹 Clear Chat", use_container_width=True, key="clear_chat_button"):
        try:
            resp = requests.delete(f"{FASTAPI_BASE_URL}/chat/sessions/all", timeout=15)
            if resp.status_code == 200 and (resp.json().get("ok") is True):
                # wipe local UI state
                st.session_state.messages = [
                    {"role": "assistant", "content": "All chats cleared. Starting fresh!"}
                ]
                
                # start a fresh local session id
                st.session_state.session_id = str(uuid.uuid4())
                st.session_state.active_chat_id = st.session_state.session_id
                # refresh cached server transcripts in the sidebar
                fetch_all_transcripts.clear()
                st.toast("🧹 Cleared all server chats", icon="✅")
                st.rerun()
            else:
                # include more detail to help debug non-200s
                try:
                    err = resp.json()
                except Exception:
                    err = resp.text
                st.toast(f"Failed to clear chats on server ({resp.status_code}): {err}", icon="⚠️")
        except Exception as e:
            st.error(f"Clear Chat error: {e}")

    st.markdown('</div>', unsafe_allow_html=True)

    # ---- Section 2: Backend Status ----
    st.markdown('<div class="section">', unsafe_allow_html=True)
    st.markdown("### Backend Status")
    if backend_healthy:
        st.success("🟢 Connected")
        st.caption(f"Session: {st.session_state.session_id[:8]}...")
    else:
        st.error("🔴 Disconnected")
    st.markdown('</div>', unsafe_allow_html=True)

    # ---- Section 3: Chats ----
    st.markdown('<div class="section">', unsafe_allow_html=True)
    st.markdown("### Chats")

    col1, col2 = st.columns([1,1])
    with col1:
        st.caption("Chat history from backend (newest first).")
    with col2:
        if st.button("↻ Refresh", use_container_width=True):
            fetch_all_transcripts.clear()
            st.rerun()

    data = fetch_all_transcripts()
    total = int(data.get("total") or 0)
    items: List[Dict[str, Any]] = data.get("items") or []

    if total == 0 or not items:
        st.info("No chat history found on the server.")
    else:
        st.caption(f"Total transcripts: **{total}**")
        # Show 25 most recent for brevity
        shown = items[:25]
        from datetime import datetime
        for idx, it in enumerate(shown):
            sid = it.get("session_id", "")
            ts_raw = it.get("snapshot_ts", "")
            ts_fmt = ts_raw
            try:
                # parse ISO timestamp, format as "Sep 22"
                dt = datetime.fromisoformat(ts_raw.replace("Z", ""))
                ts_fmt = dt.strftime("%b %d")
            except Exception:
                pass
            header = f"📝 {ts_fmt}"
            with st.expander(header, expanded=(idx == 0)):
                st.code(it.get("transcript", ""), language="text")
                # Add View + Delete buttons
                b1, b2 = st.columns([1,1])
                with b1:
                    if st.button("View", key=f"view_{sid}"):
                        _load_session_into_ui(sid)
                with b2:
                    if st.button("🗑 Delete", key=f"delete_{sid}"):
                        ok = _delete_session_on_server(sid)
                        if ok:
                            # If we deleted the active one, reset the working chat
                            if st.session_state.get("session_id") == sid:
                                st.session_state.messages = [
                                    {"role": "assistant", "content": "Chat deleted. Start a new one?"}
                                ]
                                st.session_state.session_id = str(uuid.uuid4())
                                st.session_state.active_chat_id = st.session_state.session_id
                            # Refresh sidebar data
                            fetch_all_transcripts.clear()
                            st.toast("🗑️ Chat deleted", icon="✅")
                            st.rerun()
                        else:
                            st.toast("Failed to delete chat", icon="⚠️")
        if len(items) > len(shown):
            st.caption(f"…and {len(items) - len(shown)} more (use **Refresh** to update).")
    st.markdown('</div>', unsafe_allow_html=True)