"""DHIS2 HTTP client that refuses non-public targets and bounds connect time."""

from __future__ import annotations

import socket

import requests

from dhis2 import Api
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import ConnectTimeoutError, NewConnectionError

from iaso.dhis2.url_safety import (
    Dhis2UrlRejected,
    assert_public_dhis2_url,
    checked_create_connection,
    validate_dhis2_url_shape,
)


# A filtered or unresponsive port must not hold a gunicorn worker. Read time stays
# unbounded for imports; the credential check passes its own short read timeout.
DHIS2_CONNECT_TIMEOUT_SECONDS = 15
DHIS2_CHECK_READ_TIMEOUT_SECONDS = 10
DHIS2_CHECK_TIMEOUT = (DHIS2_CONNECT_TIMEOUT_SECONDS, DHIS2_CHECK_READ_TIMEOUT_SECONDS)


class _PinnedConnectionMixin:
    def _new_conn(self):
        extra_kw = {}
        if self.source_address:
            extra_kw["source_address"] = self.source_address
        if self.socket_options:
            extra_kw["socket_options"] = self.socket_options
        try:
            return checked_create_connection((self._dns_host, self.port), self.timeout, **extra_kw)
        except Dhis2UrlRejected as exc:
            raise NewConnectionError(self, "DHIS2 URL is not allowed") from exc
        except socket.timeout as exc:
            raise ConnectTimeoutError(
                self,
                f"Connection to {self.host} timed out. (connect timeout={self.timeout})",
            ) from exc
        except OSError as exc:
            raise NewConnectionError(self, f"Failed to establish a new connection: {exc}") from exc


class _SafeHTTPConnection(_PinnedConnectionMixin, HTTPConnection):
    pass


class _SafeHTTPSConnection(_PinnedConnectionMixin, HTTPSConnection):
    pass


class _SafeHTTPConnectionPool(HTTPConnectionPool):
    ConnectionCls = _SafeHTTPConnection


class _SafeHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _SafeHTTPSConnection


class SafeDHIS2Adapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)
        self.poolmanager.pool_classes_by_scheme = {
            "http": _SafeHTTPConnectionPool,
            "https": _SafeHTTPSConnectionPool,
        }


def configure_dhis2_session(session: requests.Session, *, follow_redirects: bool) -> None:
    """Check the peer on every connection. Redirects stay off for the credential check."""
    adapter = SafeDHIS2Adapter()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    if not follow_redirects:
        session.max_redirects = 0
    original_request = session.request
    original_send = session.send

    def request(method, url, **kwargs):
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = (DHIS2_CONNECT_TIMEOUT_SECONDS, None)
        if not follow_redirects:
            kwargs["allow_redirects"] = False
        return original_request(method, url, **kwargs)

    def send(request, **kwargs):
        # Redirects call send() with the next URL, including when a proxy is configured.
        try:
            assert_public_dhis2_url(request.url)
        except Dhis2UrlRejected as exc:
            raise requests.ConnectionError("DHIS2 URL is not allowed") from exc
        return original_send(request, **kwargs)

    session.request = request
    session.send = send


def make_dhis2_api(url, username, password, follow_redirects=True) -> Api:
    validate_dhis2_url_shape(url)
    api = Api(url, username, password)
    configure_dhis2_session(api.session, follow_redirects=follow_redirects)
    return api


def public_http_get(url, *, auth, timeout, follow_redirects=False):
    normalized = assert_public_dhis2_url(url)
    session = requests.Session()
    configure_dhis2_session(session, follow_redirects=follow_redirects)
    return session.get(normalized, auth=auth, timeout=timeout, allow_redirects=follow_redirects)
