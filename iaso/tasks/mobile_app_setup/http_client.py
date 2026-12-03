"""HTTP client of the mobile app setup export. Private to this package."""

import logging
import time

import requests


logger = logging.getLogger(__name__)

RETRIES = 4
BACKOFF_FACTOR = 15
# Default connect and read timeouts, in seconds.
TIMEOUT = (10, 600)


class IncompleteResponse(requests.exceptions.RequestException):
    """The connection closed before the whole body announced by `Content-Length` was received."""


RETRIED_ERRORS = (
    requests.exceptions.ConnectionError,  # connection failed, or read timeout while reading the body
    requests.exceptions.Timeout,  # connect or read timeout
    requests.exceptions.ChunkedEncodingError,  # the connection dropped mid-response
    IncompleteResponse,  # the connection dropped mid-response, and requests didn't notice
)
RETRIED_STATUSES = (429, 500, 502, 503, 504)


class HttpClient:
    """
    Http client for the export: retries with backoff, and extra error handling (connection drops and truncated
    responses).

    Used to call the Iaso API (with `base_url` and a token), and to download the files the API responses point to.
    """

    def __init__(self, base_url="", retries=RETRIES, backoff_factor=BACKOFF_FACTOR, timeout=TIMEOUT):
        self.base_url = base_url
        self.headers = {}
        self.retries = retries
        self.backoff_factor = backoff_factor
        self.timeout = timeout
        self.session = requests.Session()

    def request(self, method, url, **kwargs) -> requests.Response:
        response = self.session.request(
            method, self.base_url + url, headers=self.headers, timeout=self.timeout, **kwargs
        )
        if not response.ok:
            logger.warning(f"{method} {url} failed: {response.status_code} {response.text[:1000]}")
        response.raise_for_status()
        return response

    def authenticate_with_token(self, token):
        self.headers["Authorization"] = f"Bearer {token}"

    def get(self, url, params=None) -> requests.Response:
        """GET `url`, retried on server and connection errors. The body is read entirely and checked."""
        for attempt in range(self.retries + 1):  # noqa: RET503
            try:
                response = self.request("GET", url, params=params)
                check_complete(response)
                return response
            except requests.exceptions.RequestException as error:
                self.retry_or_raise(url, attempt, error)

    def retry_or_raise(self, url, attempt, error):
        """Raises `error` when it can't be retried or retries are exhausted, else waits before the next attempt."""
        if isinstance(error, requests.exceptions.HTTPError):
            retried = error.response is not None and error.response.status_code in RETRIED_STATUSES
        else:
            retried = isinstance(error, RETRIED_ERRORS)
        if not retried or attempt == self.retries:
            raise error

        delay = self.backoff_factor * 2**attempt if attempt else 0
        logger.warning(f"GET {url} failed ({error!r}), retrying in {delay}s")
        time.sleep(delay)


def check_complete(response: requests.Response):
    """Check for truncated responses.

    Raises `IncompleteResponse` when the body is shorter than its `Content-Length`.

    Note: can be removed once we upgrade to urllib3 >= 2.0: it checks the `Content-Length` by default
    and requests raises a `ChunkedEncodingError`, which is already retried by the client.
    """
    expected = response.headers.get("Content-Length")
    if expected is not None and response.raw.tell() != int(expected):
        raise IncompleteResponse(
            f"Received {response.raw.tell()} of {expected} bytes", request=response.request, response=response
        )
