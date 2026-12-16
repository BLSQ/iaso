from rest_framework import status

from iaso.test import TestCase


class RobotsTxtTestCase(TestCase):
    def test_allow_and_noindex(self):
        robots = self.client.get("/robots.txt")
        health = self.client.get("/health/")

        self.assertEqual(robots.status_code, status.HTTP_200_OK)
        self.assertEqual(robots.content.decode(), "User-agent: *\nAllow: /")
        self.assertEqual(robots["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(health["X-Robots-Tag"], "noindex, nofollow")
