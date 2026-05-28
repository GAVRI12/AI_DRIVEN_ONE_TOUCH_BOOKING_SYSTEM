from langchain_core.language_models.chat_models import BaseChatModel
from config import MODEL_CONFIG
import importlib

def create_llm(provider: str, model_name: str, api_key: str, **kwargs) -> BaseChatModel:
    """
    Factory function to create LLM instances based on provider.
    Returns a model-agnostic LLM interface.
    """
    if provider not in MODEL_CONFIG:
        raise ValueError(f"Unsupported model provider: {provider}")
    
    config = MODEL_CONFIG[provider]
    
    try:
        # Dynamically import the module
        module = importlib.import_module(config["module"])
        llm_class = getattr(module, config["class"])
        
        # Merge default params with provided kwargs
        llm_params = config.get("params", {}).copy()
        llm_params.update(kwargs)
        
        # Create LLM instance
        llm = llm_class(
            model=model_name,
            api_key=api_key,
            **llm_params
        )
        
        return llm
        
    except ImportError as e:
        raise ImportError(f"Could not import {config['module']}: {e}")
    except AttributeError as e:
        raise AttributeError(f"Could not find {config['class']} in {config['module']}: {e}")

def get_available_providers():
    """Return list of available model providers"""
    return list(MODEL_CONFIG.keys())