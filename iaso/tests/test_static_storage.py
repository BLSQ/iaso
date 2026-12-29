import os
import tempfile

from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.test import SimpleTestCase, override_settings
from storages.backends.s3boto3 import S3Boto3Storage

from iaso.frontend_bundles.loader import FrontendBundleLoader
from iaso.storage import StaticStorage, get_static_file_version


S3_OPTIONS = {
    "bucket_name": "test-bucket",
    "access_key": "key",
    "secret_key": "secret",
    "region_name": "eu-central-1",
    "signature_version": "s3v4",
}


class StaticStorageTestCase(SimpleTestCase):
    def setUp(self):
        static_dir = tempfile.TemporaryDirectory()
        self.addCleanup(static_dir.cleanup)
        self.static_dir = static_dir.name
        settings_override = override_settings(
            STATICFILES_DIRS=[self.static_dir],
            STATICFILES_FINDERS=["django.contrib.staticfiles.finders.FileSystemFinder"],
        )
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self._clear_caches()
        self.addCleanup(self._clear_caches)
        self._write("logo.png", b"first version")
        self.storage = StaticStorage(**S3_OPTIONS)

    @staticmethod
    def _clear_caches():
        get_static_file_version.cache_clear()

    def _write(self, name, content):
        path = os.path.join(self.static_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as static_file:
            static_file.write(content)

    def test_url_is_not_signed(self):
        url = urlsplit(self.storage.url("logo.png"))
        self.assertTrue(url.path.endswith("/iasostatics/logo.png"))
        self.assertEqual(list(parse_qs(url.query)), ["v"])

    def test_url_only_changes_with_the_content(self):
        first_url = self.storage.url("logo.png")

        # Another process, same file
        self._clear_caches()
        self.assertEqual(self.storage.url("logo.png"), first_url)

        # New deployment, file changed
        self._write("logo.png", b"second version")
        self._clear_caches()
        self.assertNotEqual(self.storage.url("logo.png"), first_url)

    def test_no_version_when_not_a_static_file(self):
        self._write("folder/file.js", b"")
        for name in ["unknown.png", "folder", "../outside.png"]:
            with self.subTest(name=name):
                self.assertIsNone(get_static_file_version(name))
        self.assertEqual(urlsplit(self.storage.url("unknown.png")).query, "")

    def test_bundle_url_has_no_version(self):
        """The bundles import each other without a version: the same module would be loaded twice."""
        self._write("iaso-Ab12Cd34.js", b"")
        loader = FrontendBundleLoader("TEST", {"BUNDLE_DIR_NAME": ""})
        with mock.patch("iaso.frontend_bundles.loader.staticfiles_storage", self.storage):
            url = urlsplit(loader.get_chunk_url({"name": "iaso-Ab12Cd34.js"}))
        self.assertTrue(url.path.endswith("/iasostatics/iaso-Ab12Cd34.js"))
        self.assertEqual(url.query, "")

    def test_media_url_stays_signed_and_expires(self):
        """The media files (submissions, photos...) are private."""
        url = urlsplit(S3Boto3Storage(**S3_OPTIONS).url("instances/submission.xml"))
        query = parse_qs(url.query)
        self.assertIn("X-Amz-Signature", query)
        self.assertEqual(query["X-Amz-Expires"], ["3600"])
