# main.py
import os
import json
import argparse
from dotenv import load_dotenv

from graph.research_graph import app
from memory.temp_memory import memory
from utils.logger import get_logger

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.router.chat import router as chat_router
import uvicorn

logger = get_logger("trip_extraction", "INFO")

def pretty(obj) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception:
        return str(obj)

def ask_once(session_id: str, question: str, turn: int = 1):
    """Send one question to the app and print reply + JSON state."""
    result = app.invoke({"session_id": session_id, "user_text": question, "turn": turn})

    print("\n🤖 Assistant:")
    print(result.get("reply_text", ""))

    print("\n📦 Current JSON state:")
    print(pretty(result.get("json", {})))

    if result.get("complete") and result.get("agent_name") == "supervisor_agent":
        print("\n✅ Final structured JSON:")
        print(pretty(result.get("json", {})))

# FastAPI app that mounts your chat router
fastapi_app = FastAPI(title="Trip Chat API")

# --- CORS for UI (adjust origins as needed) ---
# If your UI runs on Vite default port:
DEV_UI = "http://localhost:5173"
DEV_UI_ALT = "http://127.0.0.1:5173"
fastapi_app.add_middleware(
    CORSMiddleware,
    allow_origins=[DEV_UI, DEV_UI_ALT],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Health & ping endpoints (handy for UI checks)
@fastapi_app.get("/")
def health():
    return {"status": "ok", "service": "Trip Chat API"}

@fastapi_app.get("/ping")
def ping():
    return {"pong": True}

# Mount chat routes
fastapi_app.include_router(chat_router)

def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description="Trip extraction")
    # choose between API or CLI; default to API so `python main.py` starts server
    parser.add_argument("--mode", choices=["api", "cli"], default="api", help="Run as web API or terminal CLI")
    parser.add_argument("--session", default="trip-thread-1", help="Session id (CLI only)")
    parser.add_argument("--log", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"], help="Log level")
    parser.add_argument("--host", default="0.0.0.0", help="API host")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")), help="API port")
    parser.add_argument("--reload", action="store_true", help="Auto-reload (dev)")
    args = parser.parse_args()

    # set logger with chosen level
    global logger
    logger = get_logger("trip_extraction", args.log)

    if args.mode == "cli":
        session_id = args.session
        memory.clear(session_id)
        turn = 0

        print("✈️ Trip Planner — type your questions. Type 'exit' to quit.\n")

        while True:
            try:
                question = input("You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nConversation ended.")
                break

            if question.lower() in {"exit", "quit"}:
                print("Conversation ended.")
                break
            if not question:
                continue

            turn += 1
            ask_once(session_id, question, turn)
    else:
        # start FastAPI server
        uvicorn.run(
            "main:fastapi_app",
            host=args.host,
            port=args.port,
            reload=args.reload,
        )

if __name__ == "__main__":
    main()
