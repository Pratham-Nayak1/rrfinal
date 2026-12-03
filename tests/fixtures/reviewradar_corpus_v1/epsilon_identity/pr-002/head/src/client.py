def fetch(client):
    try:
        return client.get()
    except Exception:
        return None
