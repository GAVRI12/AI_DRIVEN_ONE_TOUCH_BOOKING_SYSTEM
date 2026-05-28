import os
from langchain_groq import ChatGroq
from dotenv import load_dotenv

load_dotenv()


# Prefer explicit env config, but fall back to a sensible default.
MODEL_NAME = (
    os.getenv("MODEL_NAME")
    or os.getenv("GROQ_MODEL")# default; adjust to any Groq model you prefer
)

if not isinstance(MODEL_NAME, str) or not MODEL_NAME.strip():
    raise RuntimeError(
        "No Groq model configured. Set MODEL_NAME or GROQ_MODEL "
        "to a valid Groq chat model string (e.g., 'llama-3.1-70b-versatile')."
    )

_common = dict(max_tokens=None, max_retries=2)

# Deterministic extraction model
llm = ChatGroq(model=MODEL_NAME, temperature=0, **_common)

# Conversational reply model
llm_reply = ChatGroq(model=MODEL_NAME, temperature=0.1, **_common)

# Reply style palette
REPLY_STYLES = [
    "warm and enthusiastic; 1 short paragraph; use exactly one emoji",
    "concise and professional; one short paragraph; no emojis",
    "friendly and curious; bullet list of 2-3 questions; end with a short encouragement",
    "helpful travel-expert; ask 2 direct questions with examples in parentheses",
    "informal and upbeat; 2-3 short lines; one emoji at the end"
]
