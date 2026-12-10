from django.test import SimpleTestCase, override_settings

from iaso.utils.server_url import get_server_url


class GetServerUrlTest(SimpleTestCase):
    @override_settings(DNS_DOMAIN="iaso.bluesquare.org")
    def test_https(self):
        self.assertEqual(get_server_url(), "https://iaso.bluesquare.org")

    @override_settings(DNS_DOMAIN="localhost:8081")
    def test_http_on_localhost(self):
        self.assertEqual(get_server_url(), "http://localhost:8081")
