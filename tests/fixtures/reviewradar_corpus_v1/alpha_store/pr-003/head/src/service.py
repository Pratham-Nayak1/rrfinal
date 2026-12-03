def call(client):
    try:
        return client.fetch()
    except Exception:
        return None
