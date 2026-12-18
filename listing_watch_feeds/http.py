"""
Fetches one URL over HTTP, for the Spiders in this Plugin.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "listing-watch-feeds (+https://github.com/jprevc/listing-watch-feeds)"
TRANSIENT_STATUSES = frozenset({502, 503, 504})
DEFAULT_ATTEMPTS = 3
DEFAULT_TIMEOUT_SECONDS = 30
RETRY_DELAY_SECONDS = 2.0
MAX_BODY_BYTES = 5_000_000
ALLOWED_SCHEMES = ("http", "https")


def fetch_url(url: str) -> bytes:
    """
    Returns the body of ``url`` fetched with a GET request that names this Plugin in its User-Agent.

    A 502, 503 or 504 response, a connection failure or a timeout is retried, waiting a little longer each time,
    up to ``DEFAULT_ATTEMPTS`` tries in total. Any other HTTP error is raised at once. Only http and https URLs are
    fetched, and bodies over ``MAX_BODY_BYTES`` are refused.

    :param url: The URL to fetch.
    :raises ValueError: If the URL isn't http or https or the body is too large.
    :raises urllib.error.URLError: If the connection keeps failing.
    :raises TimeoutError: If the server keeps timing out.
    :raises urllib.error.HTTPError: For an HTTP error that isn't transient, or that persists past ``DEFAULT_ATTEMPTS``.
    """
    if urllib.parse.urlsplit(url).scheme not in ALLOWED_SCHEMES:
        raise ValueError(f"Only http and https URLs can be fetched, not {url!r}.")
    attempt = 0
    while True:
        attempt += 1
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=DEFAULT_TIMEOUT_SECONDS) as response:
                body: bytes = response.read(MAX_BODY_BYTES + 1)
            if len(body) > MAX_BODY_BYTES:
                raise ValueError(f"The response is larger than {MAX_BODY_BYTES} bytes.")
            return body
        except urllib.error.HTTPError as error:
            if error.code not in TRANSIENT_STATUSES or attempt == DEFAULT_ATTEMPTS:
                raise
            time.sleep(RETRY_DELAY_SECONDS * attempt)
        except (urllib.error.URLError, TimeoutError):
            if attempt == DEFAULT_ATTEMPTS:
                raise
            time.sleep(RETRY_DELAY_SECONDS * attempt)
