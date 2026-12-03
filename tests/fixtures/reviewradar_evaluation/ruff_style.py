import os, sys


def run() -> int:
    return os.getpid() + len(sys.argv)

