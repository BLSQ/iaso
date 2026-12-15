from django.db import IntegrityError

from iaso.models import BlacklistedAccessToken
from iaso.test import TestCase


class BlacklistedAccessTokenModelTestCase(TestCase):
    def test_jti_is_unique(self):
        BlacklistedAccessToken.objects.create(jti="abc", user_id=1)
        with self.assertRaises(IntegrityError):
            BlacklistedAccessToken.objects.create(jti="abc", user_id=2)

    def test_str(self):
        token = BlacklistedAccessToken.objects.create(jti="abc", user_id=1)
        expected = "abc (user 1)"
        result = str(token)
        self.assertEqual(expected, result)

    def test_timestamps_are_set(self):
        token = BlacklistedAccessToken.objects.create(jti="abc", user_id=1)
        self.assertIsNotNone(token.created_at)
        self.assertIsNotNone(token.updated_at)
