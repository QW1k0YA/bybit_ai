import logging
import os
import sys
from datetime import datetime


def setup_logger(name: str, log_file: str = None, level: str = "INFO") -> logging.Logger:
    """Setup and return a logger instance."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper()))

    # Create formatter
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler with UTF-8 encoding support for Windows
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    # Handle Windows console encoding issues
    if sys.platform == 'win32':
        try:
            console_handler.stream = open(sys.stdout.fileno(), 'w', encoding='utf-8', buffering=1)
        except Exception:
            pass
    logger.addHandler(console_handler)

    # File handler
    if log_file:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger
