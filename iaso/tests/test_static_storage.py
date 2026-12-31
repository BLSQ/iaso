from urllib.parse import parse_qs, urlsplit

from django.test import SimpleTestCase
from storages.backends.s3boto3 import S3Boto3Storage

from iaso.storage import StaticStorage


S3_OPTIONS = {
    "bucket_name": "test-bucket",
    "access_key": "key",
    "secret_key": "secret",
    "region_name": "eu-central-1",
    "signature_version": "s3v4",
}


class StaticStorageTestCase(SimpleTestCase):
    def test_static_files_are_not_signed(self):
        storage = StaticStorage(**S3_OPTIONS)
        url = urlsplit(storage.url("logo.png"))
        self.assertTrue(url.path.endswith("/iasostatics/logo.png"))
        self.assertEqual(url.query, "")
        self.assertEqual(storage.get_object_parameters("logo.png"), {"CacheControl": "max-age=300"})

    def test_media_files_stay_signed_and_expire(self):
        """The media files (submissions, photos...) are private."""
        query = parse_qs(urlsplit(S3Boto3Storage(**S3_OPTIONS).url("instances/submission.xml")).query)
        self.assertIn("X-Amz-Signature", query)
        self.assertEqual(query["X-Amz-Expires"], ["3600"])
