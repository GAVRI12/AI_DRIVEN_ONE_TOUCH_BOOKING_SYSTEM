# backend/utils/logger.py
import logging

def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """Return a configured logger with console handler only."""
    logger = logging.getLogger(name)

    if logger.hasHandlers():
        return logger  # avoid duplicate handlers

    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)

    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger
