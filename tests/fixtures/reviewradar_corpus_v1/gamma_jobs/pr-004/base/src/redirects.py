from urllib.parse import urlparse

def redirect(next_url):
    parsed = urlparse(next_url)
    if parsed.scheme == '' and parsed.netloc == '':
        return RedirectResponse(next_url)
    raise ValueError('external redirect')
