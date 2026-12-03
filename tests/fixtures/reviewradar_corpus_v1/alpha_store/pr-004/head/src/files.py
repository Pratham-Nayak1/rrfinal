from pathlib import Path
ROOT = Path('/srv/uploads')

def open_name(name):
    return Path(ROOT) / name
