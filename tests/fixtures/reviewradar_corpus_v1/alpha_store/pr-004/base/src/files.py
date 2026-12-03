from pathlib import Path
ROOT = Path('/srv/uploads').resolve()

def open_name(name):
    candidate = (ROOT / name).resolve()
    if ROOT not in candidate.parents:
        raise ValueError('invalid path')
    return candidate
