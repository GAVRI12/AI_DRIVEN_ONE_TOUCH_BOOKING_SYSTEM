# storage_tool.py
import os, json, time
from typing import Optional, Dict, Any
from langchain_core.tools import tool

def _ensure_dir(path: str) -> None:
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)

def _safe_filename(prefix: str = "trip") -> str:
    ts = time.strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}.json"

@tool("store_final_json")
def store_final_json(data: Dict[str, Any], db_dir: str = "db", filename: Optional[str] = None) -> Dict[str, str]:
    """
    Store the agent's FINAL OUTPUT FORMAT (strict JSON) to `db/`.

    Args:
      data: the full JSON object exactly as produced in the FINAL OUTPUT FORMAT
      db_dir: directory to save files (default 'db')
      filename: optional custom filename; if None, a timestamped name is used

    Returns:
      {"status": "ok", "path": "<file_path>"}
    """
    _ensure_dir(db_dir)
    name = filename or _safe_filename("trip")
    path = os.path.join(db_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return {"status": "ok", "path": path}
