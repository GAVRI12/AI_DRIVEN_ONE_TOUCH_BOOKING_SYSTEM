import json
import re
from typing import Optional
from langchain_core.messages import AnyMessage, HumanMessage, AIMessage

def extract_first_destination(messages) -> Optional[str]:
    """
    Try (in order):
      1) The latest HumanMessage JSON: .destinations[0]
      2) The destination_agent JSON: .request.destinations[0]
      3) A naive fallback: regex for "destinations": ["<name>"]
    """
    # 1) From the original HumanMessage JSON
    human_text = None
    for m in messages:
        if isinstance(m, HumanMessage):
            human_text = m.content
            break
    if human_text:
        try:
            data = json.loads(human_text)
            dsts = data.get("destinations") or data.get("trip_data", {}).get("destinations")
            if isinstance(dsts, list) and dsts:
                if isinstance(dsts[0], str) and dsts[0].strip():
                    return dsts[0].strip()
        except Exception:
            pass

    # 2) From the destination_agent JSON (if present)
    for m in reversed(messages):
        if isinstance(m, AIMessage) and (getattr(m, "name", "") == "destination_agent") and (m.content or "").strip():
            try:
                obj = json.loads(m.content)
                req = obj.get("request")
                if isinstance(req, dict):
                    dsts = req.get("destinations") or req.get("trip_data", {}).get("destinations")
                    if isinstance(dsts, list) and dsts:
                        if isinstance(dsts[0], str) and dsts[0].strip():
                            return dsts[0].strip()
            except Exception:
                pass

    # 3) Regex fallback
    if human_text:
        m = re.search(r'"destinations"\s*:\s*\[\s*"([^"]+)"', human_text, flags=re.I)
        if m:
            return m.group(1).strip()

    return None
