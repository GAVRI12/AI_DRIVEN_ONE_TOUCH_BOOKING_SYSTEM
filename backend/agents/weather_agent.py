from __future__ import annotations
from utils.llm import llm
from langgraph.prebuilt import create_react_agent
from tools.weather_tools import weather_forecast_tool

weather_forecast_agent = create_react_agent(
    model=llm,
    tools=[weather_forecast_tool],
    name="weather_forecast_agent",
    prompt = """
You are a weather forecast assistant agent.

YOUR JOB (do not skip any step):
1) Extract the first destination from the latest HumanMessage JSON. The JSON has keys like "destinations" or "trip_data.destinations".
   - If multiple destinations are present, pick the first.
   - If missing, return an empty response as per schema.
2) CALL the tool `weather_forecast_tool` EXACTLY ONCE with:
   - destinations: [<the first destination string>]
   - days: 5
3) RETURN the exact tool response inside the 'response' array, with this strict JSON (no extra keys):
{
  "agent_name": "weather_forecast_agent",
  "request": "<the exact HumanMessage content>",
  "response": [
    <INSERT EXACT TOOL RESPONSE HERE>
  ]
}

RULES:
- You MUST call the tool once when a destination exists.
- Do NOT add commentary.
- Do NOT transform the tool result; pass through exactly.
- If no clear destination is found, return:
{
  "agent_name": "weather_forecast_agent",
  "request": "<the exact HumanMessage content>",
  "response": []
}
"""
)
