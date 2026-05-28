import sqlite3
import json

db_path = "db/memory.db"

with sqlite3.connect(db_path) as conn:
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # View memory_log table
    cur.execute("SELECT * FROM memory_log;")
    memory_rows = [dict(row) for row in cur.fetchall()]

    # View session_transcripts table
    cur.execute("SELECT * FROM session_transcripts;")
    transcript_rows = [dict(row) for row in cur.fetchall()]

    # View rank_place table
    cur.execute("SELECT * FROM rank_place;")
    rank_rows = [dict(row) for row in cur.fetchall()]

    # View weather_result table
    cur.execute("SELECT * FROM weather_result;")
    weather_rows = [dict(row) for row in cur.fetchall()]

# Dump results to JSON
output = {
    "memory_log": memory_rows,
    "session_transcripts": transcript_rows,
    "rank_place": rank_rows,
    "weather_result": weather_rows,
}

print(json.dumps(output, indent=4, ensure_ascii=False))
