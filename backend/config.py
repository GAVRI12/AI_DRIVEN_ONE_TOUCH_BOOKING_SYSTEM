import os
from dotenv import load_dotenv

load_dotenv()

# Configuration settings
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
MODEL_NAME = os.getenv("MODEL_NAME", "llama-3.1-8b-instant")
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "groq")

# Model configuration
MODEL_CONFIG = {
    "groq": {
        "class": "ChatGroq",
        "module": "langchain_groq",
        "params": {
            "temperature": 0,
            "max_tokens": None,
            "max_retries": 2
        }
    }
    # Add other providers here:
    # "openai": {
    #     "class": "ChatOpenAI",
    #     "module": "langchain_openai",
    #     "params": {
    #         "temperature": 0,
    #         "max_tokens": None
    #     }
    # }
}