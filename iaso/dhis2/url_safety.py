"""Reject DHIS2 URLs that would make the server call a non-public host.

The check runs on the addresses returned by getaddrinfo and the same records are used
to connect, so a name that looks public cannot be swapped for a loopback, link-local,
or private address between the check and the TCP connection.
"""

from __future__ import annotations

import ipaddress
import logging
import socket

from urllib.parse import urlparse


logger = logging.getLogger(__name__)

# Names that are never a DHIS2 server, even if DNS returns a public address.
_BLOCKED_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata.google.com",
    }
)

# is_private is true for some of these, so the intranet opt-in must not allow them.
_ALWAYS_BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("192.0.0.0/24"),
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("2001:db8::/32"),
)


class Dhis2UrlRejected(Exception):
    def __init__(self):
        super().__init__("DHIS2 URL is not allowed")


def _allow_private_networks() -> bool:
    from django.conf import settings

    return bool(getattr(settings, "DHIS2_ALLOW_PRIVATE_NETWORKS", False))


def _reject(hostname: str | None = None) -> None:
    if hostname:
        logger.warning("Rejected non-public DHIS2 host %s", hostname)
    else:
        logger.warning("Rejected DHIS2 URL")
    raise Dhis2UrlRejected()


def _host_is_blocked(hostname: str) -> bool:
    host = hostname.lower().rstrip(".")
    return host in _BLOCKED_HOSTS or host.endswith((".localhost", ".localdomain"))


def _ip_is_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_private: bool) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    if any(ip in network for network in _ALWAYS_BLOCKED_NETWORKS):
        return True
    # is_global is true for multicast (224.0.0.0/4) on the Python we ship.
    if ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        return True
    if allow_private and ip.is_private:
        return False
    return not ip.is_global


def validate_dhis2_url_shape(url: str) -> None:
    """Reject schemes and URL shapes that must never be fetched. Does not resolve DNS."""
    if not isinstance(url, str) or not url.strip():
        _reject()
    if any(char.isspace() or char == "\\" for char in url) or url.startswith("//"):
        _reject()
    parsed = urlparse(url)
    if parsed.username is not None or parsed.password is not None:
        _reject(parsed.hostname)
    if "://" not in url:
        return
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        _reject(parsed.hostname)
    try:
        port = parsed.port
    except ValueError:
        _reject(parsed.hostname)
    if port is not None and not 1 <= port <= 65535:
        _reject(parsed.hostname)
    if _host_is_blocked(parsed.hostname):
        _reject(parsed.hostname)


def _with_scheme(url: str) -> str:
    """dhis2.Api adds https when the scheme is missing. Check that URL, not the bare host."""
    cleaned = url.strip()
    if "://" not in cleaned:
        cleaned = "https://" + cleaned
    return cleaned


def resolve_public_records(hostname: str, port: int, *, allow_private: bool | None = None):
    """Return getaddrinfo records whose addresses are all allowed. Raise if any is not."""
    if _host_is_blocked(hostname):
        _reject(hostname)
    if allow_private is None:
        allow_private = _allow_private_networks()
    try:
        records = socket.getaddrinfo(hostname, port, socket.AF_UNSPEC, socket.SOCK_STREAM, socket.IPPROTO_TCP)
    except socket.gaierror:
        _reject(hostname)
    if not records:
        _reject(hostname)
    for record in records:
        ip_text = record[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(ip_text)
        except ValueError:
            _reject(hostname)
        if _ip_is_blocked(ip, allow_private=allow_private):
            _reject(hostname)
    return records


def assert_public_dhis2_url(url: str) -> str:
    """Return a http(s) URL whose resolved addresses are all allowed to be called."""
    validate_dhis2_url_shape(url)
    normalized = _with_scheme(url).rstrip("/")
    parsed = urlparse(normalized)
    validate_dhis2_url_shape(normalized)
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    resolve_public_records(parsed.hostname, port)
    return normalized


def checked_create_connection(
    address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, socket_options=None
):
    """Connect using one DNS lookup, and only if every returned address is allowed."""
    host, port = address
    if isinstance(host, bytes):
        host = host.decode("idna")
    host = host.strip("[]")
    records = resolve_public_records(host, port)
    error = None
    for family, socktype, proto, _canonname, sockaddr in records:
        sock = None
        try:
            sock = socket.socket(family, socktype, proto)
            if socket_options:
                for option in socket_options:
                    sock.setsockopt(*option)
            if timeout is not None and timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            error = exc
            if sock is not None:
                sock.close()
    if error is not None:
        raise error
    raise OSError("getaddrinfo returns an empty list")
