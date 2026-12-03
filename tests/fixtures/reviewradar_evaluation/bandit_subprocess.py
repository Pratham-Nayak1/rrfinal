import subprocess


def run() -> None:
    subprocess.Popen(["echo", "safe"], shell=True)

