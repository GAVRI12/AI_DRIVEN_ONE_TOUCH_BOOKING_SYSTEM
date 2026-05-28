import json
import random
import logging
from typing import Any, Sequence
from langgraph.graph import StateGraph, END
from memory.temp_memory import (
    memory,
    set_trip_state,
    set_destination_agent,
    set_weather_agent
)
from utils.llm import llm_reply, REPLY_STYLES
from agents.supervisor import supervisor_app
from agents.destination_agent import destination_agent
from schemas.trip import (
    REQUIRED_KEYS,
    make_empty_state,
    find_missing_fields,
    summarize_present,
)
from schemas.trip import merge_states
from tools.calculate_date_tool import calculate_date_fields
from utils.logger import get_logger
from typing_extensions import TypedDict, Annotated
from langchain_core.messages import AnyMessage, HumanMessage, AIMessage
from langgraph.graph.message import add_messages
from tools.weather_tools import WeatherForecasterDaily

logger = get_logger("trip_extraction", "INFO")
_message_content_log = get_logger("message_content","INFO")
_extraction_node_log = get_logger("extraction_node", "INFO")


# -------------------------------------------------------------------
# NEW: DB-backed conversation context
# Pull the most recent K rows (human, ai, reply, ts) from SQLite.
# This replaces any reliance on ephemeral / temp session memory.
# -------------------------------------------------------------------
def _recent_db_messages(session_id: str, k: int = 10) -> list[dict]:
    """
    Returns the last k chat rows for this session from the DB.
    Shape: [{human, ai, reply, ts}, ...] oldest->newest within the window.
    """
    try:
        rows = memory.get_session_history(session_id) or []
        window = rows[-k:]  # oldest->newest
        # Normalize to just the visible conversation: user (human) and assistant (final reply)
        conv_window = []
        for r in window:
            mtype = (r.get("message_type") or "").strip().lower()
            if mtype == "human":
                conv_window.append({
                    "role": "user",
                    "text": (r.get("human") or "").strip(),
                    "ts": r.get("ts")
                })
            elif mtype == "reply":
                conv_window.append({
                    "role": "assistant",
                    "text": (r.get("reply") or "").strip(),
                    "ts": r.get("ts")
                })
        return conv_window
    except Exception:
        return []

# -------------------------------------------------------------------
# Helper: normalize various return shapes (AIMessage / dict / list) to plain text
# -------------------------------------------------------------------
def _message_content(x: Any) -> str:
    """
    STRICT: return only visible assistant text.
    Never fall back to str(x) (which can dump additional_kwargs / reasoning).
    """
    # 1) LangChain Message-like with .content
    if hasattr(x, "content"):
        c = getattr(x, "content")
        if isinstance(c, list):
            parts = []
            for p in c:
                if isinstance(p, dict):
                    if "text" in p and isinstance(p["text"], str):
                        parts.append(p["text"])
                    elif "content" in p and isinstance(p["content"], str):
                        parts.append(p["content"])
                elif isinstance(p, str):
                    parts.append(p)
            return "\n".join([t for t in parts if t]).strip()
        if isinstance(c, str):
            return c.strip()
        # if .content exists but is not string/list → treat as empty
        return ""
    # 2) dict-like payloads some wrappers return
    if isinstance(x, dict):
        # Prefer explicit assistant message in a list
        msgs = x.get("messages")
        if isinstance(msgs, list) and msgs:
            return _message_content(msgs[-1])
        if isinstance(x.get("content"), str):
            return x["content"].strip()
        if isinstance(x.get("content"), list):
            return _message_content({"content": x["content"]})
        return ""
    # 3) anything else → empty (do NOT stringify)
    return ""

def build_reply_prompt(user_text: str, have_str: str, missing: list[str], style: str) -> str:
    # if dates are missing, force them both to be asked together
    must_ask = []
    if "start_date" in missing or "end_date" in missing:
        must_ask.extend(["start_date", "end_date"])

    # then fill remaining missing up to 3
    others = [m for m in missing if m not in {"start_date", "end_date"}]
    top_missing = ", ".join(must_ask + others[: max(0, 3 - len(must_ask))]) if (must_ask or others) else "(none)"

    return (
        "You are a conversational travel planning assistant.\n"
        f"STYLE: {style}\n\n"
        "GOAL:\n"
        "- Respond naturally to the user.\n"
        "- Acknowledge any details we already have.\n"
        "- Always ask for BOTH start date and end date together if either is missing.\n"
        "- Also ask for at most one other important missing field if space allows.\n"
        "- Keep it brief and human.\n"
        "- When giving examples (e.g., city names like Mumbai), ensure they match the user's "
        "background/environment (e.g., locale, prior context) instead of random examples.\n\n"
        f"USER MESSAGE:\n{user_text}\n\n"
        f"ALREADY CAPTURED (brief): {have_str}\n"
        f"TOP MISSING FIELDS: {top_missing}\n\n"
        "If there are no missing fields, confirm we have everything and say you're ready to proceed.\n"
    )

def _safe_text_from_llm_msg(msg) -> str:
    """
    Extract plain, user-safe text. Ignore additional_kwargs / reasoning content.
    Never stringify the whole object.
    """
    txt = _message_content(msg)
    if isinstance(txt, str) and txt.strip():
        # sanity clamp to avoid pathological verbosity
        return txt.strip()[:2000]
    return "Got it. Noted the details — anything else you'd like to add?"


# --- Nodes ---
def extract_node(state: dict) -> dict:
    session_id = state["session_id"]
    user_text  = state["user_text"]

    # Keep using structured trip JSON from persistent store (DB-backed),
    # but build conversational context strictly from DB chat logs (last 10 turns).
    prior = memory.get(session_id)  # may be None after a backend restart
    prior_turns = _recent_db_messages(session_id, k=10)  # always from CURRENT session id
    _extraction_node_log.info(f"Prior message {prior}")
    system_note = (
        "CURRENT_JSON_STATE:\n"
        f"{json.dumps(prior, ensure_ascii=False) if prior else 'null'}\n\n"
        "PREVIOUS_TURNS_JSON (last 10 rows from DB; normalized to {'role','text','ts'} for this session only):\n"
        f"{json.dumps(prior_turns, ensure_ascii=False)}\n\n"
        "Instructions:\n"
        "- Use the PREVIOUS_TURNS_JSON only to understand context and prior answers.\n"
        "- Merge new user info into CURRENT_JSON_STATE without losing existing non-null values.\n"
        "- All schema values must be arrays; use [null] when unknown.\n"
        "- Output ONLY the merged JSON object (no commentary)."
    )

    result = supervisor_app.invoke({
        "messages": [
            {"role": "system", "content": system_note},
            {"role": "user", "content": user_text},
        ]
    })

    # _extraction_node_log.info(f"result message {result}")


    msgs = result['messages']

    human_msgs = [m for m in msgs if isinstance(m, HumanMessage)]
    ai_msgs    = [m for m in msgs if isinstance(m, AIMessage)]


    human_texts = [m.content for m in human_msgs]
    ai_texts    = [m.content for m in ai_msgs]


    _extraction_node_log.info(f"Human message {human_texts} and AI message {ai_texts}")


    raw = _message_content(result)
    logger.info(f"****** AI MESSAGE ******  =======================>\n{raw}")
    try:
        extracted = json.loads(raw)
        if not isinstance(extracted, dict):
            extracted = make_empty_state()
    except Exception:
        extracted = make_empty_state()

    # Deterministic merge with memory
    merged = merge_states(prior or make_empty_state(), extracted)

    # Recompute dates/duration deterministically
    try:
        updated_str = calculate_date_fields.run(json.dumps(merged, ensure_ascii=False))
        merged = json.loads(updated_str) if updated_str else merged
    except Exception:
        pass

    # Save memory
    # Save trip JSON (used by /chat/state)
    set_trip_state(session_id, merged)

    missing = find_missing_fields(merged)
    have_str = summarize_present(merged)
    style = random.choice(REPLY_STYLES)

    reply_msg = llm_reply.invoke(build_reply_prompt(user_text, have_str, missing, style))
    reply_text = _safe_text_from_llm_msg(reply_msg)

    ##### Store 
    # Persist this turn to the DB-backed memory log.
   # (This remains the single source of truth for conversation memory.)
    memory.buffer_memory(
        session_id=session_id,
        human_messages=human_msgs,
        ai_messages=ai_msgs,
        reply_messages=reply_text
    )


    # Optional debug: verify DB roundtrip
    # logs = memory.get_session_history(session_id=session_id)
    # for row in logs[-3:]:
    #     _extraction_node_log.info(f"DB Message (tail) => {row}")
    
    _extraction_node_log.info(f"Reply message {reply_msg}")

    return {
        "agent_name": "trip_extraction_agent",
        "session_id": session_id,
        "complete": len(missing) == 0,
        "reply_text": reply_text,
        "json": merged,
    }

def summarize_node(state: dict) -> dict:
    session_id = state["session_id"]
    final_json = state.get("json") or memory.get(session_id) or make_empty_state()

    prompt = (
        "You are a helpful travel concierge.\n"
        "Summarize the following JSON in a descriptive, human-friendly manner.\n\n"
        f"{json.dumps(final_json, ensure_ascii=False, indent=2)}"
    )

    summary_msg = llm_reply.invoke(prompt)
    summary_text = getattr(summary_msg, "content", str(summary_msg))

    return {
        "agent_name": "supervisor_agent",
        "session_id": session_id,
        "complete": True,
        "reply_text": summary_text,
        "json": final_json,
        "request": ""
    }

def weather_node(state: dict) -> dict:
    """
    Runs AFTER destination_node.
    Uses the SAME merged JSON that the supervisor/children operate on:
    - pull the first destination,
    - call WeatherForecasterDaily(days=5),
    - stash a strict agent-style payload in state['weather_result'].
    """
    session_id = state.get("session_id", "")
    
    merged = state.get("json") or {}
    original_request = json.dumps(merged, ensure_ascii=False)
    dest = None
    try:
        # first non-null destination
        for d in merged.get("destinations", []) or []:
            if isinstance(d, str) and d.strip():
                dest = d.strip()
                break
    except Exception:
        dest = None

    wf = WeatherForecasterDaily()
    if dest:
        try:
            result = wf.get_forecast_for_location(dest, days=5)
            payload = {
                "agent_name": "weather_forecast_agent",
                "request": original_request,
                "response": [result],
            }
            state["weather_result"] = json.dumps(payload, ensure_ascii=False)
            state["weather_agent_ran"] = True
            # persist for /chat/state (typed when possible)
            set_weather_agent(session_id, payload)
            # --- NEW: also persist into sqlite weather_result table
            try:
                # payload["response"] is a list with exactly one dict per our code path
                if isinstance(payload.get("response"), list) and payload["response"]:
                    weather_row = payload["response"][0]
                else:
                    weather_row = {}
                memory.save_weather_result(session_id, weather_row)
            except Exception:
                pass
        except Exception as e:
            state["weather_result"] = f"weather_forecast_agent error: {e}"
            state["weather_agent_ran"] = False
    else:
        payload = {
            "agent_name": "weather_forecast_agent",
            "request": original_request,
            "response": [],
        }
        state["weather_result"] = json.dumps(payload, ensure_ascii=False)
        # persist the empty run so /state shows it
        set_weather_agent(session_id, payload)

    # Preserve UI behavior
    state["agent_name"] = "supervisor_agent"
    return state

def destination_node(state: dict) -> dict:
    """
    Auto-run after supervisor:
    - Use the SAME JSON that the supervisor/children operate on as the input to destination_agent.
    - Stash the destination_agent JSON into state['destination_result'].
    - DO NOT change agent_name or reply_text so the UI & logic remain unchanged.
    """
    merged = state.get("json") or {}
    if not merged:
        return state  # nothing to do, keep state as-is

    # Extract destination and interests from the trip JSON to create natural language query
    destinations = merged.get("destinations", [])
    interests = merged.get("interests", [])
    
    # Create a natural language query for the destination agent
    if destinations and interests:
        # Filter out None values
        valid_destinations = [d for d in destinations if d]
        valid_interests = [i for i in interests if i]
        
        if valid_destinations and valid_interests:
            user_query = f"I want to visit {', '.join(valid_destinations)} for {', '.join(valid_interests)}"
        elif valid_destinations:
            user_query = f"I want to visit {', '.join(valid_destinations)}"
        else:
            user_query = "I need travel information"
    else:
        user_query = "I need travel information"

    try:
        result = destination_agent.invoke({
            "messages": [
                {"role": "user", "content": user_query}
            ]
        })
        
        # Extract the agent's response
        dest_output = result["messages"][-1].content if "messages" in result else str(result)
        
        # Keep existing fields untouched; just attach the payload
        state["destination_result"] = dest_output
        state["destination_agent_ran"] = True

        # Persist for /chat/state
        try:
            parsed = json.loads(dest_output) if isinstance(dest_output, str) else dest_output
            if not isinstance(parsed, dict):
                parsed = {}
            payload = {
                "agent_name": parsed.get("agent_name", "destination_agent"),
                "request": parsed.get("request", user_query),
                "response": parsed.get("response", []),
            }
        except Exception:
            payload = {
                "agent_name": "destination_agent",
                "request": user_query,
                "response": [],
            }
        set_destination_agent(state.get("session_id", ""), payload)
    except Exception as e:
        state["destination_result"] = f"destination_agent error: {e}"
        state["destination_agent_ran"] = False
    else:
        # --- NEW: also persist destinations into sqlite rank_place table
        try:
            session_id = state.get("session_id", "")
            # 'payload' is guaranteed above; coerce list of items
            items = []
            if isinstance(payload, dict):
                maybe_items = payload.get("response") or []
                if isinstance(maybe_items, list):
                    items = maybe_items
            memory.save_rank_places(session_id, items)
        except Exception:
            pass

    # Preserve these so Chat/UI behavior stays the same
    state["agent_name"] = "supervisor_agent"

    return state

# --- Graph ---
graph = StateGraph(dict)
graph.add_node("extract", extract_node)
graph.add_node("summarize", summarize_node)
graph.set_entry_point("extract")
graph.add_node("destination", destination_node)
graph.add_node("weather", weather_node)

def route_after_extract(state: dict):
    return "summarize" if state.get("complete") else END

# ✅ restore the conditional routing from extract:
graph.add_conditional_edges("extract", route_after_extract, {"summarize": "summarize", END: END})

# After a successful summarize, always run destination, then weather, then END
graph.add_edge("summarize", "destination")
graph.add_edge("destination", "weather")
graph.add_edge("weather", END)

app = graph.compile()

