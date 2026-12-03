def fetch(client):
    try:
        return client.get()
    except TimeoutError as exc:
        raise ServiceError('upstream timeout') from exc
