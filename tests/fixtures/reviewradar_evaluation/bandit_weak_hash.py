import hashlib


def digest(value: bytes) -> str:
    return hashlib.md5(value).hexdigest()

