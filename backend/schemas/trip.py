import json
from typing import List, Dict

REQUIRED_KEYS: List[str] = [
    "destinations",
    "departure_city",
    "start_date",
    "end_date",
    "duration_days",
    "budget",
    "travelers",
    "accommodation",
    "transport",
    "interests",
]

JSON_SCHEMA = '''{
  "destinations": ["string array"],
  "departure_city": ["string array"],
  "start_date": ["string array in DD-MM-YYYY format"],
  "end_date": ["string array in DD-MM-YYYY format"],
  "duration_days": ["number array"],
  "budget": ["string array"],
  "travelers": ["number array"],
  "accommodation": ["string array"],
  "transport": ["string array"],
  "interests": ["string array"]
}'''

def make_empty_state(keys: List[str] = REQUIRED_KEYS) -> Dict:
    """Create a JSON object with all keys set to [None]."""
    return {k: [None] for k in keys}

def find_missing_fields(data: Dict, keys: List[str] = REQUIRED_KEYS) -> List[str]:
    """Return the list of keys that are missing or null-only."""
    missing = []
    for k in keys:
        v = data.get(k, None)
        if not isinstance(v, list) or len(v) == 0 or all(x is None for x in v):
            missing.append(k)
    return missing

def summarize_present(data: Dict, keys: List[str] = REQUIRED_KEYS) -> str:
    """Summarize non-empty fields in human-readable form."""
    bits = []
    for k in keys:
        arr = data.get(k, [])
        if isinstance(arr, list) and any(x is not None for x in arr):
            vals = ", ".join(str(x) for x in arr if x is not None)
            bits.append(f"{k}: {vals}")
    return "; ".join(bits) if bits else "no details yet"

def pretty(obj) -> str:
    """Pretty-print JSON for debugging."""
    try:
        data = json.dumps(obj, ensure_ascii=False, indent=2)
        return data
    except Exception:
        return str(obj)
    
def _as_list(x):
    return x if isinstance(x, list) else [x] if x is not None else [None]

def _dedupe_preserve_order(seq, key=lambda s: s):
    seen = set()
    out = []
    for item in seq:
        k = key(item) if item is not None else None
        if k not in seen:
            seen.add(k)
            out.append(item)
    return out

CI = lambda s: s.lower() if isinstance(s, str) else s  # case-insensitive key

def merge_states(prior: Dict, new: Dict) -> Dict:
    merged = make_empty_state()

    for k in REQUIRED_KEYS:
        p = prior.get(k, [None]) if isinstance(prior, dict) else [None]
        n = new.get(k,   [None]) if isinstance(new, dict)   else [None]
        p_list = p if isinstance(p, list) else [p]
        n_list = n if isinstance(n, list) else [n]

        combined = [x for x in p_list if x is not None] + [x for x in n_list if x is not None]
        combined = _dedupe_preserve_order(combined, key=CI)
        merged[k] = combined if combined else [None]

    # Prevent departure_city from leaking into destinations
    dep = set(CI(x) for x in merged.get("departure_city", []) if x is not None)
    if dep:
        merged["destinations"] = [d for d in merged.get("destinations", []) if CI(d) not in dep] or [None]

    return merged
