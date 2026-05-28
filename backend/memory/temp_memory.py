from typing import Dict, Optional, List, Any, Union
from pydantic import BaseModel, Field
from utils.logger import get_logger
import json
import sqlite3
from datetime import datetime
from itertools import zip_longest
import os

logger = get_logger('MEMORY', 'INFO')

_trip_store: Dict[str, Dict[str, Any]] = {}
_agent_store: Dict[str, Dict[str, Any]] = {}

class JsonMemoryStore:
    """
    Minimal in-RAM memory:
    - Stores the last merged JSON per session_id.
    - No Python-side merging. The LLM merges using the prior JSON we inject.
    """
    def __init__(self, db_path: str = "db/memory.db"):
        # Backwards-compat: previously we only stored the last merged trip JSON.
        # Keep it, and add dedicated buckets for destination & weather agents.
        # NOTE: We also persist selected agent outputs into two new tables:
        #       rank_place (destination results) and weather_result (weather payload).
        self._last: Dict[str, Dict] = {}
        self._destination: Dict[str, "DestinationAgentPayload"] = {}
        self._weather: Dict[str, "WeatherForecastAgentPayload"] = {}
        self.store: Dict[str, List[Dict]] = {}
        self.db_path = db_path
        # Ensure parent directory exists to avoid sqlite errors on first write
        db_dir = os.path.dirname(self.db_path) or "."
        os.makedirs(db_dir, exist_ok=True)
        
    def _ensure_tables(self, cur):
        # 1) Ensure the *final* schema (no transcript column on memory_log)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS memory_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                human TEXT,
                ai TEXT,
                reply TEXT,
                message_type TEXT,
                ts TEXT NOT NULL
            );
        """)

        # 2) Dedicated transcript table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS session_transcripts (
                session_id   TEXT NOT NULL,
                snapshot_ts  TEXT NOT NULL,
                transcript   TEXT NOT NULL,
                PRIMARY KEY (session_id, snapshot_ts)
            );
        """)

        # --- New tables for structured outputs ---
        # A) Destination search results (one row per ranked item)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS rank_place (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                rank INTEGER,
                title TEXT,
                website TEXT,
                url TEXT,
                snippet TEXT,
                images_json TEXT,
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
            );
        """)
        # B) Weather result (one row per weather run; overwrite-per-session in code)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS weather_result (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                ok INTEGER,
                query TEXT,
                resolved_name TEXT,
                latitude REAL,
                longitude REAL,
                raw_json TEXT,
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
            );
        """)

        # 3) If legacy 'transcript' column exists on memory_log, migrate & rebuild
        cur.execute("SELECT COUNT(*) FROM pragma_table_info('memory_log') WHERE name='transcript';")
        has_transcript_col = (cur.fetchone() or [0])[0] == 1
        if has_transcript_col:
            # 3a) Move any legacy transcript rows into session_transcripts
            cur.execute("""
                INSERT OR IGNORE INTO session_transcripts (session_id, snapshot_ts, transcript)
                SELECT
                    ml.session_id,
                    COALESCE(ml.ts, CURRENT_TIMESTAMP) AS snapshot_ts,
                    ml.transcript
                FROM memory_log ml
                WHERE ml.transcript IS NOT NULL
                  AND TRIM(ml.transcript) <> '';
            """)
            # 3b) Rebuild memory_log without the transcript column
            cur.execute("""
                CREATE TABLE IF NOT EXISTS memory_log_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    human TEXT,
                    ai TEXT,
                    reply TEXT,
                    message_type TEXT,
                    ts TEXT NOT NULL
                );
            """)
            cur.execute("""
                INSERT INTO memory_log_new (id, session_id, human, ai, reply, message_type, ts)
                SELECT id, session_id, human, ai, reply, message_type, ts
                FROM memory_log;
            """)
            cur.execute("DROP TABLE memory_log;")
            cur.execute("ALTER TABLE memory_log_new RENAME TO memory_log;")

        # 4) Session metadata table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS session_meta (
                session_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
            );
        """)

    def get(self, session_id: str) -> Optional[Dict]:
        return self._last.get(session_id)

    def set(session_id: str, state: dict):
        _trip_store[session_id] = state

    def set_agent_payload(session_id: str, key: str, value: Any) -> None:
        """
        Persist arbitrary agent payloads (e.g., 'destination_agent', 'weather_forecast_agent')
        so /chat/state can return them.
        """
        bucket = _agent_store.setdefault(session_id, {})
        bucket[key] = value

    def clear(self, session_id: Optional[str] = None) -> None:
        if session_id is None:
            self._last.clear()
            self._destination.clear()
            self._weather.clear()
        else:
            self._last.pop(session_id, None)
            self._destination.pop(session_id, None)
            self._weather.pop(session_id, None)

    def _msg_to_text(self, m: Any) -> str:
        """Best-effort: extract .content (handling list parts) or str(...)"""
        try:
            c = getattr(m, "content", None)
            if c is None:
                return str(m)
            if isinstance(c, list):
                parts = []
                for p in c:
                    if isinstance(p, dict):
                        if "text" in p:
                            parts.append(str(p["text"]))
                        elif "content" in p:
                            parts.append(str(p["content"]))
                        else:
                            parts.append(str(p))
                    else:
                        parts.append(str(p))
                return "\n".join(parts)
            return str(c)
        except Exception:
            return str(m)

    def _ensure_text_list(self, x: Any) -> List[str]:
        """Allow list/tuple/singleton; coerce each item to plain text."""
        if isinstance(x, (list, tuple)):
            return [self._msg_to_text(e) for e in x]
        return [self._msg_to_text(x)]
    

    def buffer_memory(
        self,
        session_id: Optional[str],
        human_messages: Any,
        ai_messages: Any,
        reply_messages: Any
    ):
        if session_id not in self.store:
            self.store[session_id] = []

        # Normalize inputs -> lists[str]
        h_list = self._ensure_text_list(human_messages)
        a_list = self._ensure_text_list(ai_messages)
        r_list = self._ensure_text_list(reply_messages)

        # Open/create DB & table
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            conn.commit()

            # RFC 3339-ish, consistent key for downstream ORDER BY datetime(ts)
            now = datetime.utcnow().isoformat()

            cur.execute("INSERT OR IGNORE INTO session_meta (session_id) VALUES (?);", (session_id,))

            # Store human messages with message_type = "human"
            for h in h_list:
                if h.strip():  # Only store non-empty messages
                    record = {"human": h, "ai": "", "reply": "", "message_type": "human"}
                    self.store[session_id].append(record)
                    cur.execute(
                        "INSERT INTO memory_log (session_id, human, ai, reply, message_type, ts) VALUES (?, ?, ?, ?, ?, ?);",
                        (session_id, h, "", "", "human", now)
                    )

            # Store AI messages with message_type = "ai"
            for a in a_list:
                if a.strip():  # Only store non-empty messages
                    record = {"human": "", "ai": a, "reply": "", "message_type": "ai"}
                    self.store[session_id].append(record)
                    cur.execute(
                        "INSERT INTO memory_log (session_id, human, ai, reply, message_type, ts) VALUES (?, ?, ?, ?, ?, ?);",
                        (session_id, "", a, "", "ai", now)
                    )

            # Store reply messages with message_type = "reply"
            for r in r_list:
                if r.strip():  # Only store non-empty messages
                    record = {"human": "", "ai": "", "reply": r, "message_type": "reply"}
                    self.store[session_id].append(record)
                    cur.execute(
                        "INSERT INTO memory_log (session_id, human, ai, reply, message_type, ts) VALUES (?, ?, ?, ?, ?, ?);",
                        (session_id, "", "", r, "reply", now)
                    )

            conn.commit()
        
        # --- NEW: ensure session_transcripts has ONLY the FIRST human message ---
        try:
            with sqlite3.connect(self.db_path) as conn:
                cur = conn.cursor()
                self._ensure_tables(cur)
                # If any transcript already exists for this session, do nothing
                cur.execute(
                    "SELECT 1 FROM session_transcripts WHERE session_id = ? LIMIT 1;",
                    (session_id,),
                )
                already = cur.fetchone() is not None
                if not already:
                    # Fetch the very first non-empty human message for this session
                    cur.execute(
                        """
                        SELECT human
                        FROM memory_log
                        WHERE session_id = ?
                          AND TRIM(COALESCE(human,'')) <> ''
                        ORDER BY id ASC
                        LIMIT 1;
                        """,
                        (session_id,),
                    )
                    row = cur.fetchone()
                    first_human = (row[0] if row and row[0] else "").strip()
                    if first_human:
                        now = datetime.utcnow().isoformat()
                        cur.execute("INSERT OR IGNORE INTO session_meta (session_id) VALUES (?);", (session_id,))
                        cur.execute(
                            """
                            INSERT INTO session_transcripts (session_id, snapshot_ts, transcript)
                            VALUES (?, ?, ?);
                            """,
                            (session_id, now, first_human),
                        )
                        conn.commit()
        except Exception:
            # Swallow errors to avoid impacting chat flow
            pass

        logger.info(f"STORE {self.store}")
        return list(self.store[session_id])
    
    def save_session_transcript(self, session_id: str, transcript: str) -> None:
        """
        Persist a compact transcript snapshot for the session into the dedicated
        session_transcripts table.
        """
         # Modified behavior: only save if there is NO transcript yet for this session.
        if not transcript:
            return
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            # If any transcript already exists for this session, do nothing
            cur.execute(
                "SELECT 1 FROM session_transcripts WHERE session_id = ? LIMIT 1;",
                (session_id,),
            )
            exists = cur.fetchone() is not None
            if exists:
                return
            now = datetime.utcnow().isoformat()
            # Ensure session exists in meta
            cur.execute("INSERT OR IGNORE INTO session_meta (session_id) VALUES (?);", (session_id,))
            # Write the transcript row
            cur.execute(
                """
                INSERT INTO session_transcripts (session_id, snapshot_ts, transcript)
                VALUES (?, ?, ?);
                """,
                (session_id, now, transcript),
            )
            conn.commit()
    
    def get_session_history(self, session_id: str) -> List[Dict]:
        """
        Fetch all memory rows for a given session_id.
        Returns a list of dicts: [{human, ai, reply, message_type, ts}, ...]
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            # Ensure tables exist even if no writes have happened yet
            self._ensure_tables(cur)
            cur.execute("""
                SELECT human, ai, reply, message_type, ts
                FROM memory_log
                WHERE session_id = ?
                  AND (message_type IS NULL OR message_type <> 'transcript')
                ORDER BY id ASC
            """, (session_id,))
            
            rows = cur.fetchall()

        history = [
            {"human": h, "ai": a, "reply": r, "message_type": mt, "ts": ts}
            for h, a, r, mt, ts in rows
        ]
        return history
    
    # NEW: get the most recent transcript snapshot (if any)
    def get_latest_transcript(self, session_id: str) -> Optional[Dict[str, str]]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            cur.execute("""
                SELECT snapshot_ts, transcript
                FROM session_transcripts
                WHERE session_id = ?
                ORDER BY datetime(snapshot_ts) DESC
                LIMIT 1;
            """, (session_id,))
            row = cur.fetchone()
        if not row:
            return None
        return {"snapshot_ts": row[0], "transcript": row[1]}

    # NEW: list all transcript snapshots for a session (newest first)
    def list_transcripts(self, session_id: str) -> List[Dict[str, str]]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            cur.execute("""
                SELECT snapshot_ts, transcript
                FROM session_transcripts
                WHERE session_id = ?
                ORDER BY datetime(snapshot_ts) DESC;
            """, (session_id,))
            rows = cur.fetchall()
        return [{"snapshot_ts": ts, "transcript": t} for (ts, t) in rows]
    
    # NEW: expose session creation timestamp
    def get_session_created_at(self, session_id: str) -> Optional[str]:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            # Ensure table exists so SELECT doesn't fail on cold DB
            self._ensure_tables(cur)
            cur.execute("SELECT created_at FROM session_meta WHERE session_id = ?;", (session_id,))
            row = cur.fetchone()
        return row[0] if row else None
    
    # NEW: list all sessions (id + created_at), newest first
    def list_sessions(self) -> List[Dict[str, str]]:
        """
        Returns: [{"session_id": str, "created_at": str}, ...] ordered by created_at DESC.
        Ensures tables exist so this works on a cold database.
        """
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            cur.execute("""
                SELECT session_id, created_at
                FROM session_meta
                ORDER BY datetime(created_at) DESC, session_id ASC
            """)
            rows = cur.fetchall()
        return [{"session_id": sid, "created_at": ts} for (sid, ts) in rows]

    # --- NEW: delete a session everywhere (DB + in-RAM) ---
    def delete_session(self, session_id: str) -> Dict[str, int]:
        """
        Remove all traces of a session:
          - memory_log rows
          - session_transcripts rows
          - session_meta row
          rank_place rows
          - weather_result rows
          - in-RAM caches (_last, _destination, _weather)
        Returns counts of deleted rows.
        """
        deleted = {
            "memory_log": 0,
            "session_transcripts": 0,
            "session_meta": 0,
            "rank_place": 0,
            "weather_result": 0,
        }
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            cur.execute("DELETE FROM memory_log WHERE session_id = ?;", (session_id,))
            deleted["memory_log"] = cur.rowcount if cur.rowcount is not None else 0
            cur.execute("DELETE FROM session_transcripts WHERE session_id = ?;", (session_id,))
            deleted["session_transcripts"] = cur.rowcount if cur.rowcount is not None else 0
            cur.execute("DELETE FROM session_meta WHERE session_id = ?;", (session_id,))
             # NEW: clear structured tables for this session
            cur.execute("DELETE FROM rank_place WHERE session_id = ?;", (session_id,))
            deleted["rank_place"] = cur.rowcount if cur.rowcount is not None else 0
            cur.execute("DELETE FROM weather_result WHERE session_id = ?;", (session_id,))
            deleted["weather_result"] = cur.rowcount if cur.rowcount is not None else 0
            conn.commit()
        # clear in-RAM caches
        self._last.pop(session_id, None)
        self._destination.pop(session_id, None)
        self._weather.pop(session_id, None)
        # also clear ephemeral store used by buffer_memory
        self.store.pop(session_id, None)
        logger.info(f"Deleted session {session_id}: {deleted}")
        return deleted
    
    # ---------------- NEW PERSIST HELPERS ----------------
    def save_rank_places(self, session_id: str, items: List[Dict[str, Any]]) -> None:
        """
        Persist destination 'response' items into rank_place, keyed by session_id.
        Strategy: delete existing rows for this session_id, then bulk-insert fresh.
        Expected item shape (lenient):
          {
            "rank": int, "title": str, "website": str,
            "url": str, "images": [str,...], "snippet": str
          }
        """
        if not session_id:
            return
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            # wipe previous for idempotency
            cur.execute("DELETE FROM rank_place WHERE session_id = ?;", (session_id,))
            # insert rows
            for it in items or []:
                try:
                    rank = it.get("rank")
                    title = it.get("title")
                    website = it.get("website")
                    url = it.get("url")
                    snippet = it.get("snippet")
                    images_json = json.dumps(it.get("images") or [], ensure_ascii=False)
                    cur.execute(
                        """
                        INSERT INTO rank_place (session_id, rank, title, website, url, snippet, images_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?);
                        """,
                        (session_id, rank, title, website, url, snippet, images_json),
                    )
                except Exception:
                    # continue on best-effort basis
                    continue
            conn.commit()

    def save_weather_result(self, session_id: str, payload: Dict[str, Any]) -> None:
        """
        Persist weather payload into weather_result, keyed by session_id.
        Strategy: delete existing rows for this session_id, then insert one row.
        Expected payload shape (from WeatherForecasterDaily):
          {
            "ok": bool,
            "location": {"query": str, "resolved_name": str, "latitude": float, "longitude": float},
            ... (other keys)
          }
        We store core fields + full JSON for later inspection.
        """
        if not session_id:
            return
        try:
            ok = payload.get("ok", None)
            loc = payload.get("location") or {}
            query = loc.get("query")
            resolved_name = loc.get("resolved_name")
            lat = loc.get("latitude")
            lon = loc.get("longitude")
            raw_json = json.dumps(payload, ensure_ascii=False)
        except Exception:
            # If anything odd, still write raw JSON with null core fields
            ok = None
            query = resolved_name = None
            lat = lon = None
            raw_json = json.dumps(payload, ensure_ascii=False)

        with sqlite3.connect(self.db_path) as conn:
            cur = conn.cursor()
            self._ensure_tables(cur)
            cur.execute("DELETE FROM weather_result WHERE session_id = ?;", (session_id,))
            cur.execute("""
                INSERT INTO weather_result (session_id, ok, query, resolved_name, latitude, longitude, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?);
            """, (session_id, int(ok) if isinstance(ok, bool) else ok, query, resolved_name, lat, lon, raw_json))
            conn.commit()
    
    def delete_all_sessions(self) -> dict:
        """
        Delete ALL sessions across DB and RAM.
        Returns a summary {"deleted_sessions": N, "details": {<sid>: {counts...}}}
        """
        details = {}
        sessions = self.list_sessions()
        for row in sessions:
            sid = row["session_id"]
            details[sid] = self.delete_session(sid)
        return {"deleted_sessions": len(sessions), "details": details}


 # ---------------------- NEW TYPED MODELS & HELPERS ----------------------

class TripState(BaseModel):
    destinations: List[Optional[str]] = Field(default_factory=lambda: [None])
    departure_city: List[Optional[str]] = Field(default_factory=lambda: [None])
    start_date: List[Optional[str]] = Field(default_factory=lambda: [None])
    end_date: List[Optional[str]] = Field(default_factory=lambda: [None])
    duration_days: List[Optional[int]] = Field(default_factory=lambda: [None])
    budget: List[Optional[str]] = Field(default_factory=lambda: [None])
    travelers: List[Optional[int]] = Field(default_factory=lambda: [None])
    accommodation: List[Optional[str]] = Field(default_factory=lambda: [None])
    transport: List[Optional[str]] = Field(default_factory=lambda: [None])
    pace: List[Optional[str]] = Field(default_factory=lambda: [None])
    interests: List[Optional[str]] = Field(default_factory=lambda: [None])

class DestinationItem(BaseModel):
    # Make all fields optional to tolerate tools returning nulls
    rank: Optional[int] = None
    title: Optional[str] = None
    website: Optional[str] = None
    url: Optional[str] = None
    images: Optional[List[str]] = None
    snippet: Optional[str] = None

class DestinationAgentPayload(BaseModel):
    agent_name: str = "destination_agent"
    request: Any
    response: List[DestinationItem] = Field(default_factory=list)

class WeatherForecastAgentPayload(BaseModel):
    # We intentionally keep tool payloads passthrough (shape can vary per tool).
    agent_name: str = "weather_forecast_agent"
    request: Any
    response: List[dict] = Field(default_factory=list)

def _coerce_trip_dict_to_tripstate(trip: Optional[Dict[str, Any]]) -> Optional[TripState]:
    if trip is None:
        return None
    try:
        return TripState(**trip)
    except Exception:
        # If it doesn't exactly match, still store raw dict in GET response later
        return None

# ---------------------- Extended API on memory ----------------------
def set_trip_state(session_id: str, trip_json: Dict[str, Any]) -> None:
    """
    Store the merged trip JSON (as dict) and, when possible, a typed TripState.
    """
    memory._last[session_id] = trip_json or {}

def set_destination_agent(session_id: str, payload: Union[DestinationAgentPayload, Dict[str, Any]]) -> None:
    # Coerce dicts into the model when possible; otherwise store raw dict
    if isinstance(payload, DestinationAgentPayload):
        memory._destination[session_id] = payload
        return
    try:
        memory._destination[session_id] = DestinationAgentPayload(**payload)
    except Exception:
        memory._destination[session_id] = payload  # store as-is

def set_weather_agent(session_id: str, payload: Union[WeatherForecastAgentPayload, Dict[str, Any]]) -> None:
    if isinstance(payload, WeatherForecastAgentPayload):
        memory._weather[session_id] = payload
        return
    try:
        memory._weather[session_id] = WeatherForecastAgentPayload(**payload)
    except Exception:
        memory._weather[session_id] = payload  # store as-is

# ---------------------- New helper: full memory dump ----------------------
def all_memory_content()-> None:
    """
    Logs and returns the entire memory content.
    """
    dump = {
        "trip_store": memory._last,
        "destination_store": {k: (v.dict() if isinstance(v, BaseModel) else v) for k, v in memory._destination.items()},
        "weather_store": {k: (v.dict() if isinstance(v, BaseModel) else v) for k, v in memory._weather.items()},
    }

    return dump


def get_full_state(session_id: str) -> Dict[str, Any]:
    """
    Returns a single combined snapshot for the session:
      {
        "session_id": "...",
        "trip": <dict or None>,
        "destination_agent": <DestinationAgentPayload or None>,
        "weather_forecast_agent": <WeatherForecastAgentPayload or None>
      }
    """
    trip_dict = memory._last.get(session_id)
    dest = memory._destination.get(session_id)
    weather = memory._weather.get(session_id)
    all_memory = all_memory_content()
    print(all_memory)

    return {
        "session_id": session_id,
        "trip": trip_dict,
        # Support both pydantic models and raw dicts
        "destination_agent": (dest.dict() if isinstance(dest, BaseModel) else dest) if dest else None,
        "weather_forecast_agent": (weather.dict() if isinstance(weather, BaseModel) else weather) if weather else None,
        "all_memory": (all_memory)
    }

# Global store instance
memory = JsonMemoryStore()
