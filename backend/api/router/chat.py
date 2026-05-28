from fastapi import APIRouter, Query, HTTPException, Body
from api.models.chat import ChatRequest, ChatResponse, ChatHistoryResponse, ChatLogItem, AllChatHistoryResponse, SessionTranscriptItem, SessionTranscriptsResponse
from typing import List, Dict
# import your existing graph app
from graph.research_graph import app as trip_app
from memory.temp_memory import get_full_state, memory 
from utils.llm import llm
import sqlite3
import uuid

router = APIRouter(prefix="/chat", tags=["chat"])

MAX_SESSIONS = 3

def _ensure_uuid_session_id_or_migrate(sid: str) -> str:
    """
    If sid is a valid UUID, return it.
    Otherwise, generate a new UUID4 and update both tables so the session
    is repaired permanently.
    """
    try:
        uuid.UUID(str(sid))
        return str(sid)
    except Exception:
        new_sid = str(uuid.uuid4())
        # Migrate rows in place
        try:
            with sqlite3.connect(memory.db_path) as conn:
                cur = conn.cursor()
                # Update the primary key row in session_meta
                cur.execute(
                    "UPDATE session_meta SET session_id = ? WHERE session_id = ?;",
                    (new_sid, sid),
                )
                # Update all rows in memory_log
                cur.execute(
                    "UPDATE memory_log SET session_id = ? WHERE session_id = ?;",
                    (new_sid, sid),
                )
                conn.commit()
        except Exception:
            # If anything goes wrong, fall back to returning the new_sid anyway
            # so the API doesn't 500. (But ideally the UPDATE succeeds.)
            pass
        return new_sid

def _build_transcript_for_summary(rows: List[dict], max_turns: int = 12, max_chars: int = 2000) -> str:
    """
    Build a compact transcript from the most recent turns: 'User: ...\\nAssistant: ...'.
    Prefer the final 'reply' (what you sent) over any intermediate 'ai' output.
    """
    window = rows[-max_turns:]
    lines: List[str] = []
    for r in window:
        human = (r.get("human") or "").strip()
        assistant = (r.get("reply") or r.get("ai") or "").strip()
        if human:
            lines.append(f"User: {human}")
        if assistant:
            lines.append(f"Assistant: {assistant}")
    transcript = "\n".join(lines)
    if len(transcript) > max_chars:
        transcript = transcript[-max_chars:]
    return transcript.strip()

def _summarize_session_heading(rows: List[dict]) -> str:
    """
    Ask the LLM for a single, crisp, 5–12 word headline.
    Deterministic (temperature=0) via utils.llm.llm.
    """
    if not rows:
        return "New Session"

    transcript = _build_transcript_for_summary(rows)

    system = (
        "You are a titler. Given a short chat transcript between a user and an assistant, "
        "produce ONE concise headline (5–12 words) that captures the main topic or intent. "
        "Rules: title case; no quotes; no emojis; avoid colons and trailing punctuation; "
        "be specific (destination, task, or issue); no more than 12 words."
    )
    user = f"""Transcript:\
        {transcript}\
    Now output ONLY the headline."""

    try:
        msg = llm.invoke([{"role": "system", "content": system},
                          {"role": "user", "content": user}])
        text = (getattr(msg, "content", None) or str(msg) or "").strip()
        heading = text.splitlines()[0].strip().strip(" .-–—")
        return heading[:120] or "Session Summary"
    except Exception:
        return "Session Summary"

def _icon_for_heading(heading: str) -> str:
    """
    Ask the LLM for exactly ONE emoji that best represents the heading.
    Deterministic (temperature=0) and strictly one Unicode emoji character.
    No hardcoded icon map; purely LLM-based.
    """
    if not heading:
        return "💬"
    system = (
        "You convert short titles into a single representative emoji.\n"
        "Rules:\n"
        " - Output EXACTLY ONE emoji character (no words, no spaces, no punctuation).\n"
        " - Prefer general, recognizable emojis over niche ones.\n"
        " - If travel/destinations: use a travel or place emoji.\n"
        " - If weather: use a weather emoji.\n"
        " - If planning/itinerary/logistics: use a calendar/map/clipboard emoji.\n"
        " - If budget/money: use a money emoji.\n"
        " - If unsure: use 💬."
    )
    user = f"Title: {heading}\nReturn ONE emoji:"
    try:
        msg = llm.invoke(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ]
        )
        text = (getattr(msg, "content", None) or str(msg) or "").strip()
        # Normalize to the first non-whitespace character; fallback to 💬
        # Many emojis are multi-codepoint; we still return the first glyph as produced.
        return text.split()[0] if text else "💬"
    except Exception:
        return "💬"

@router.post("", response_model=ChatResponse)
def chat(body: ChatRequest):
    session_id = str(body.session_id or uuid.uuid4())

    result = trip_app.invoke({
        "session_id": session_id,
        "user_text": body.input,
        "turn": 1
    })

    return ChatResponse(
        agent_name=str(result.get("agent_name", "")),
        request=body.input,
        response=str(result.get("reply_text", "")),
        destination_result=result.get("destination_result"),
        destination_agent_ran=bool(result.get("destination_agent_ran", False)),
        # NEW: weather agent payloads
        weather_result=result.get("weather_result", ""),
        weather_agent_ran=bool(result.get("weather_agent_ran", False)),
    )

@router.post("/new-session")
def create_new_session():
    """
    Create a brand-new session id BUT enforce a hard 3-session cap.
    If there are already 3, respond 409 with the current list so the UI can prompt delete.
    """
    # Ensure tables exist (no-op if present)
    try:
        memory.get_session_created_at("noop")
    except Exception:
        pass

    # Check cap
    try:
        existing = memory.list_sessions()  # [{"session_id","created_at"}, ...] newest first
        if len(existing) >= MAX_SESSIONS:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": f"Session limit reached ({MAX_SESSIONS}). Delete existing chats to start a new one.",
                    "max_sessions": MAX_SESSIONS,
                    "sessions": existing,
                },
            )
        # room available → mint a new one
        new_sid = str(uuid.uuid4())
        with sqlite3.connect(memory.db_path) as conn:
            cur = conn.cursor()
            cur.execute("INSERT OR IGNORE INTO session_meta (session_id) VALUES (?);", (new_sid,))
            conn.commit()
        return {"session_id": new_sid}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create session: {e}")

@router.get("/history", response_model=ChatHistoryResponse)
def get_session_history(session_id: str = Query(..., description="Target session_id to load")):
    """
    Return the full ordered chat log for a session so the UI can resume seamlessly.
    """
    sid = _ensure_uuid_session_id_or_migrate(session_id)
    rows: List[dict] = []
    try:
        with sqlite3.connect(memory.db_path) as conn:
            cur = conn.cursor()
            # Ensure tables exist
            try:
                memory.get_session_created_at("noop")
            except Exception:
                pass
            cur.execute("""
                SELECT human, ai, reply, COALESCE(message_type,''), COALESCE(ts,'')
                FROM memory_log
                WHERE session_id = ?
                ORDER BY id ASC;
            """, (sid,))
            fetched = cur.fetchall() or []
            for (h, a, r, mt, ts) in fetched:
                rows.append({"human": h or "", "ai": a or "", "reply": r or "", "message_type": mt or "", "ts": ts or ""})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read history: {e}")

    # Build heading + icon for nicer sidebar display
    heading = _summarize_session_heading(rows)
    icon = _icon_for_heading(heading)
    created_at = memory.get_session_created_at(sid)

    items: List[ChatLogItem] = []
    for r in rows:
        items.append(ChatLogItem(
            human=r.get("human",""),
            ai=r.get("ai",""),
            reply=r.get("reply",""),
            message_type=r.get("message_type") or None,
            ts=r.get("ts","")
        ))

    return ChatHistoryResponse(
        session_id=sid,
        total=len(items),
        heading=f"{heading}",
        heading_icon=icon,
        created_at=created_at,
        items=items
    )

@router.get("/transcripts-all", response_model=SessionTranscriptsResponse)
def get_all_session_transcripts():
    """
    Return ALL rows from the session_transcripts table, newest first.
    No request parameters required.
    """
    items: List[SessionTranscriptItem] = []
    total = 0
    try:
        with sqlite3.connect(memory.db_path) as conn:
            cur = conn.cursor()
            # Ensure tables exist (same approach used elsewhere in this module)
            try:
                memory.get_session_created_at("noop")
            except Exception:
                pass

            # Count total rows
            cur.execute("SELECT COUNT(1) FROM session_transcripts;")
            row = cur.fetchone()
            total = int(row[0]) if row and row[0] is not None else 0

            # Fetch all rows (newest first)
            cur.execute(
                """
                SELECT session_id, snapshot_ts, transcript
                FROM session_transcripts
                ORDER BY datetime(snapshot_ts) DESC;
                """
            )
            rows = cur.fetchall() or []
            items = [
                SessionTranscriptItem(
                    session_id=r[0],
                    snapshot_ts=r[1],
                    transcript=r[2]
                )
                for r in rows
            ]
    except Exception:
        items = []
        total = 0
    return SessionTranscriptsResponse(total=total, items=items)

@router.get("/sessions")
def list_sessions():
    """
    Return all sessions (newest first) so the UI can decide to block at 3.
    Shape: {"total": N, "sessions": [{"session_id": str, "created_at": str}, ...]}
    """
    try:
        rows = memory.list_sessions()
        return {"total": len(rows), "sessions": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list sessions: {e}")

@router.delete("/session")
def delete_session(session_id: str = Query(..., description="Session to delete")):
    """
    Delete ONE session across all relevant tables so the UI can free a slot.
    This matches the frontend call in app.py: DELETE /chat/session?session_id=...
    """
    sid = str(session_id)
    try:
        with sqlite3.connect(memory.db_path) as conn:
            cur = conn.cursor()
            # Ensure tables exist
            try:
                memory.get_session_created_at("noop")
            except Exception:
                pass

            # Best-effort deletes; ignore missing tables
            cur.execute('DELETE FROM memory_log WHERE session_id = ?;', (sid,))
            cur.execute('DELETE FROM session_transcripts WHERE session_id = ?;', (sid,))
            cur.execute('DELETE FROM session_meta WHERE session_id = ?;', (sid,))
            # NEW: also clear structured outputs for this session
            cur.execute('DELETE FROM rank_place WHERE session_id = ?;', (sid,))
            cur.execute('DELETE FROM weather_result WHERE session_id = ?;', (sid,))
            conn.commit()
        return {"ok": True, "session_id": sid}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete session {sid}: {e}")

@router.delete("/sessions/all")
def delete_all_sessions():
    """
    Delete ALL sessions across DB and RAM, including any orphaned rows
    that don't have entries in session_meta.
    """
    try:
        # 1) Semantic delete for all sessions we can enumerate
        stats = memory.delete_all_sessions()  # clears DB rows per session + RAM caches

        # 2) Safety net: remove any lingering/orphan rows directly
        import sqlite3
        with sqlite3.connect(memory.db_path) as conn:
            cur = conn.cursor()
            # Ensure tables exist so DELETEs won't fail on cold DB
            try:
                memory.get_session_created_at("noop")
            except Exception:
                pass

            # Count-before metrics (best-effort)
            def _count(tbl):
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {tbl};")
                    return int((cur.fetchone() or [0])[0])
                except Exception:
                    return 0
            before = {
                "memory_log": _count("memory_log"),
                "session_transcripts": _count("session_transcripts"),
                "session_meta": _count("session_meta"),
                # NEW: include structured tables in pre-delete metrics
                "rank_place": _count("rank_place"),
                "weather_result": _count("weather_result"),
            }

            cur.execute("PRAGMA foreign_keys = OFF;")
            cur.execute("BEGIN;")
            cur.execute("DELETE FROM memory_log;")
            cur.execute("DELETE FROM session_transcripts;")
            cur.execute("DELETE FROM session_meta;")
            # NEW: wipe structured tables as part of 'clear all'
            cur.execute("DELETE FROM rank_place;")
            cur.execute("DELETE FROM weather_result;")
            cur.execute("COMMIT;")
            cur.execute("PRAGMA foreign_keys = ON;")
            cur.execute("VACUUM;")

        return {
            "ok": True,
            **stats,
            "orphan_cleanup": {
                "pre_delete_counts": before,
                "vacuum_ran": True
            }
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete all sessions: {e}")

@router.post("/db/truncate-memory")
def truncate_app_memory_db() -> Dict:
    """
    Danger zone ⚠️
    Deletes ALL rows from every non-internal table in the app's configured memory DB.
    Uses memory.db_path from temp_memory.py.
    """
    db_path = memory.db_path

    try:
        with sqlite3.connect(db_path) as conn:
            conn.isolation_level = None
            cur = conn.cursor()

            cur.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type='table' AND name NOT LIKE 'sqlite_%';
            """)
            tables = [r[0] for r in (cur.fetchall() or [])]

            if not tables:
                return {
                    "ok": True,
                    "db_path": db_path,
                    "message": "No user tables found",
                    "tables": [],
                    "rows_deleted_total": 0,
                }

            cur.execute("PRAGMA foreign_keys = OFF;")
            cur.execute("BEGIN;")

            per_table: List[Dict] = []
            total_deleted = 0

            for t in tables:
                try:
                    cur.execute(f'SELECT COUNT(*) FROM "{t}";')
                    before = int((cur.fetchone() or [0])[0])
                except Exception:
                    before = None

                cur.execute(f'DELETE FROM "{t}";')
                deleted = before if before is not None else None
                total_deleted += (deleted or 0)
                per_table.append({"table": t, "rows_deleted": deleted})

            cur.execute("COMMIT;")
            cur.execute("PRAGMA foreign_keys = ON;")
            cur.execute("VACUUM;")

        return {
            "ok": True,
            "db_path": db_path,
            "tables": per_table,
            "rows_deleted_total": total_deleted,
            "vacuum_ran": True,
        }

    except Exception as e:
        try:
            cur.execute("ROLLBACK;")
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Failed to truncate DB: {e}")

@router.get("/blog-data")
def get_session_data(session_id: str = Query(..., description="Target session_id to load rank_place & weather_result data")):
    """
    Fetch structured data for a session from rank_place and weather_result tables.
    Returns {"session_id": ..., "rank_place": [...], "weather_result": [...]}
    """
    try:
        with sqlite3.connect(memory.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            # Ensure tables exist
            try:
                memory.get_session_created_at("noop")
            except Exception:
                pass

            # rank_place rows
            cur.execute(
                "SELECT rank, title, website, url, snippet, images_json, created_at "
                "FROM rank_place WHERE session_id = ? ORDER BY rank ASC;",
                (session_id,),
            )
            rank_rows = [dict(r) for r in (cur.fetchall() or [])]

            # weather_result rows (usually one per session)
            cur.execute(
                "SELECT ok, query, resolved_name, latitude, longitude, raw_json, created_at "
                "FROM weather_result WHERE session_id = ? ORDER BY id DESC;",
                (session_id,),
            )
            weather_rows = [dict(r) for r in (cur.fetchall() or [])]

        return {
            "session_id": session_id,
            "rank_place": rank_rows,
            "weather_result": weather_rows,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch session data: {e}")