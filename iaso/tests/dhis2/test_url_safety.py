import socket

from unittest.mock import Mock, patch

import requests

from django.test import SimpleTestCase, override_settings

from iaso.dhis2.client import DHIS2_CONNECT_TIMEOUT_SECONDS, configure_dhis2_session
from iaso.dhis2.url_safety import (
    Dhis2UrlRejected,
    assert_public_dhis2_url,
    checked_create_connection,
    validate_dhis2_url_shape,
)


def _record(ip, port=443):
    return (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port))


class Dhis2UrlSafetyTests(SimpleTestCase):
    def test_public_literal_is_allowed(self):
        self.assertEqual(assert_public_dhis2_url("https://8.8.8.8/demo"), "https://8.8.8.8/demo")

    def test_loopback_link_local_and_metadata_names_are_rejected(self):
        for url in (
            "http://127.0.0.1",
            "http://127.0.0.1:8000",
            "http://[::1]",
            "http://[::ffff:127.0.0.1]",
            "http://169.254.169.254",
            "http://0.0.0.0",
            "http://224.0.0.1",
            "http://10.1.2.3",
            "http://192.168.1.1",
            "http://100.64.0.1",
            "http://localhost",
            "http://metadata.google.internal",
            "file:///etc/passwd",
            "gopher://127.0.0.1",
            "https://user:pass@8.8.8.8",
        ):
            with self.subTest(url=url), self.assertRaises(Dhis2UrlRejected):
                assert_public_dhis2_url(url)

    def test_obfuscated_loopback_is_rejected_when_dns_returns_it(self):
        for host in ("2130706433", "0x7f000001", "127.1"):
            mocked_dns = patch("iaso.dhis2.url_safety.socket.getaddrinfo", return_value=[_record("127.0.0.1", 80)])
            with self.subTest(host=host), mocked_dns, self.assertRaises(Dhis2UrlRejected):
                assert_public_dhis2_url(f"http://{host}")

    def test_mixed_public_and_private_records_are_rejected_without_connecting(self):
        records = [_record("8.8.8.8", 80), _record("10.0.0.1", 80)]
        dns = patch("iaso.dhis2.url_safety.socket.getaddrinfo", return_value=records)
        sock = patch("iaso.dhis2.url_safety.socket.socket")
        with dns, sock as socket_cls, self.assertRaises(Dhis2UrlRejected):
            checked_create_connection(("dhis.example", 80), timeout=1)
        socket_cls.assert_not_called()

    def test_unresolvable_host_is_rejected(self):
        dns_error = patch("iaso.dhis2.url_safety.socket.getaddrinfo", side_effect=socket.gaierror)
        with dns_error, self.assertRaises(Dhis2UrlRejected):
            assert_public_dhis2_url("https://dhis.example")

    @override_settings(DHIS2_ALLOW_PRIVATE_NETWORKS=True)
    def test_private_networks_can_be_opted_in_without_allowing_metadata(self):
        self.assertEqual(assert_public_dhis2_url("http://10.1.2.3"), "http://10.1.2.3")
        for url in ("http://127.0.0.1", "http://169.254.169.254", "http://[::1]", "http://100.64.0.1"):
            with self.subTest(url=url), self.assertRaises(Dhis2UrlRejected):
                assert_public_dhis2_url(url)

    def test_shape_rejects_non_http_without_dns(self):
        with patch("iaso.dhis2.url_safety.socket.getaddrinfo") as getaddrinfo, self.assertRaises(Dhis2UrlRejected):
            validate_dhis2_url_shape("file:///etc/passwd")
        getaddrinfo.assert_not_called()

    def test_connect_to_loopback_is_refused_before_the_timeout(self):
        with self.assertRaises(Dhis2UrlRejected):
            checked_create_connection(("127.0.0.1", 9), timeout=1)

    def test_check_session_sets_connect_timeout_and_does_not_follow_redirects(self):
        session = requests.Session()
        configure_dhis2_session(session, follow_redirects=False)
        self.assertEqual(session.max_redirects, 0)
        adapter = session.get_adapter("https://8.8.8.8/")
        self.assertEqual(adapter.poolmanager.pool_classes_by_scheme["https"].__name__, "_SafeHTTPSConnectionPool")
        seen = {}

        def capture(self, method, url, **kwargs):
            seen["call"] = (self, method, url, kwargs.get("timeout"), kwargs.get("allow_redirects"))
            return Mock()

        with patch.object(requests.Session, "request", capture):
            fresh = requests.Session()
            configure_dhis2_session(fresh, follow_redirects=False)
            fresh.get("https://8.8.8.8/api/system/info")

        _session, method, url, timeout, allow_redirects = seen["call"]
        self.assertIsInstance(_session, requests.Session)
        self.assertEqual(method, "GET")
        self.assertIn("8.8.8.8", url)
        self.assertEqual(timeout, (DHIS2_CONNECT_TIMEOUT_SECONDS, None))
        self.assertIs(allow_redirects, False)
