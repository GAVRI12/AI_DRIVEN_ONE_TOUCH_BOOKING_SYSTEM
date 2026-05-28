from langgraph_supervisor import create_supervisor
from utils.llm import llm
from schemas.trip import JSON_SCHEMA
from agents.trip_extraction_agent import trip_extraction_agent

supervisor = create_supervisor(
    agents=[trip_extraction_agent],
    model=llm,
    prompt=(
        "You are the supervisor. Always delegate to trip_extraction_agent and return STRICT JSON ONLY.\n"
        "If there is an existing JSON state, ensure the child merges into it without losing info.\n"
        f"Schema:\n{JSON_SCHEMA}\n"
        "No prose, no code fences—only a single JSON object."
    ),
)

supervisor_app = supervisor.compile()
