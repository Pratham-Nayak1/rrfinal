from .config import load_config


def handle(value):
    config = load_config()
    return value if config else None
