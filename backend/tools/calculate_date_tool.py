from datetime import datetime, timedelta
from typing import Dict, Any
from langchain.tools import tool
import json
from schemas.trip import make_empty_state

def get_current_date_info():
    """
    Returns today's date and the current year.
    Output:
      {
        "today": "DD-MM-YYYY",
        "year": YYYY (int)
      }
    """
    today = datetime.today()
    return {
        "today": today.strftime("%d-%m-%Y"),
        "year": today.year
    }

@tool
def update_trip_extraction_state(state: str) -> str:
    """
    No-op sink. The model sometimes hallucinates this tool.
    We accept a JSON string and return it unchanged so the call succeeds.
    """
    try:
        # Validate it's JSON; if not, return an empty valid state
        json.loads(state)
        return state
    except Exception:
        # fall back to empty state with required keys
        return json.dumps(make_empty_state(), ensure_ascii=False)
    
@tool
def calculate_date_fields(trip_data: str) -> str:
    """
    Calculate missing date fields based on standardized DD-MM-YYYY format.
    Input can be a JSON string or a dict-like; returns updated JSON string.
    """
    try:
        # Accept dict or string
        if isinstance(trip_data, dict):
            data = trip_data
        elif isinstance(trip_data, str):
            if not trip_data.strip():
                # nothing to do
                return json.dumps({})
            data = json.loads(trip_data)
        else:
            return json.dumps({})

        # Ensure arrays exist
        for field in ['start_date', 'end_date', 'duration_days']:
            v = data.get(field)
            if not isinstance(v, list) or len(v) == 0:
                data[field] = [None]

        start_date_str = data['start_date'][0]
        end_date_str   = data['end_date'][0]
        duration_days  = data['duration_days'][0]

        from datetime import datetime, timedelta

        def parse_dd_mm_yyyy(date_str):
            if not date_str or date_str == 'null':
                return None
            try:
                return datetime.strptime(date_str, "%d-%m-%Y")
            except ValueError:
                return None

        start_date = parse_dd_mm_yyyy(start_date_str)
        end_date   = parse_dd_mm_yyyy(end_date_str)

        # Recompute duration or infer missing date(s)
        if start_date and end_date and end_date >= start_date:
            duration = (end_date - start_date).days + 1  # inclusive
            data['duration_days'] = [duration]
        elif start_date and isinstance(duration_days, int) and duration_days > 0:
            end_date_calculated = start_date + timedelta(days=duration_days - 1)
            data['end_date'] = [end_date_calculated.strftime("%d-%m-%Y")]
        elif end_date and isinstance(duration_days, int) and duration_days > 0:
            start_date_calculated = end_date - timedelta(days=duration_days - 1)
            data['start_date'] = [start_date_calculated.strftime("%d-%m-%Y")]

        return json.dumps(data, ensure_ascii=False)
    except Exception:
        # Never raise/print—just return pass-through JSON if possible
        try:
            return trip_data if isinstance(trip_data, str) else json.dumps(trip_data)
        except Exception:
            return json.dumps({})
