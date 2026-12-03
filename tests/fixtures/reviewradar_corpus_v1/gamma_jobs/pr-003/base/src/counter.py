from threading import Lock
lock = Lock()
count = 0

def increment():
    global count
    with lock:
        count += 1
