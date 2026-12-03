def call(client):
    try:
        return client.fetch()
    except LookupError:
        return None
