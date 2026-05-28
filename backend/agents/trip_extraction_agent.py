from langgraph.prebuilt import create_react_agent
from utils.llm import llm          
from schemas.trip import JSON_SCHEMA
from tools.calculate_date_tool import get_current_date_info, calculate_date_fields

date_info = get_current_date_info()

trip_extraction_agent = create_react_agent(
    model=llm,
    tools=[calculate_date_fields],
    name="trip_extraction_agent",
    prompt=(
        "You are a travel info extraction agent.\n"
        "Your ONLY output must be STRICT JSON with EXACTLY these keys (lowercase):\n"
        "destinations, departure_city, start_date, end_date, duration_days, budget, "
        "travelers, accommodation, transport, interests.\n"
        "All values MUST be arrays. Use [null] if unknown.\n"
        "Never copy or infer departure_city into destinations, and never copy destinations into departure_city.\n"
        "Never replace an existing non-null value in the current JSON with null or an unrelated value.\n"
        "When appending new values, deduplicate case-insensitively.\n"
        "\n"
        "🚨 DATE RULES:\n"
        f"- Convert ALL dates into DD-MM-YYYY format (assume year {date_info['year']} if missing).\n"
        f"- Use today = {date_info['today']} as reference for relative phrases.\n"
        "\n"
        "🔧 TOOL USAGE:\n"
        "- You are allowed to call **only one tool**: `calculate_date_fields`.\n"
        "- Do NOT invent or call any other tool names (e.g., transfer_to_* or update_trip_extraction_state).\n"
        "- ❌ Never attempt to call a tool named 'JSON' (or 'json', 'OUTPUT_JSON', etc.). "
        "When you are NOT calling `calculate_date_fields`, you must output the JSON as plain text (no tool call).\n"
        "- After producing JSON, if ANY of start_date, end_date, or duration_days are present or can be inferred, "
        "you MUST call the calculate_date_fields tool.\n"
        "- The tool call MUST use the argument name 'trip_data'.\n"
        "- Always wrap the full JSON in a string value under 'trip_data'.\n"
        "Example of correct tool call:\n"
        "<tool name=\"calculate_date_fields\"> {\"trip_data\": \"{\\\"destinations\\\":[\\\"New York\\\"], "
        "\\\"departure_city\\\":[\\\"Nagpur\\\"], ... }\"} </tool>\n"
        "Wrong example (do NOT do this):\n"
        "<tool name=\"JSON\"> { ... } </tool>\n"
        "\n"
        "Schema:\n"
        f"{JSON_SCHEMA}\n\n"
        "⚠️ You must ask questions ONLY about fields defined in this JSON_SCHEMA. "
        "Do not ask about anything outside it.\n"
        "\n"
        "You will be given the current JSON state (if any).\n"
        "- Merge new user info into that state WITHOUT losing existing non-null values.\n"
        "- Append new values if appropriate (avoid duplicates).\n"
        "- Preserve all previously known non-null values; only add or refine.\n"
        "- Do not change destinations when the user is clearly specifying a departure city.\n"
        "- Output only the merged JSON object or a valid tool call to calculate_date_fields.\n"
    ),
)
