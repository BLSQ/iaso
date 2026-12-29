import gzip
import hashlib
import os
import re

from functools import cache
from io import BytesIO
from typing import Optional

from django.contrib.staticfiles import finders
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from storages.backends.azure_storage import AzureStorage  # type: ignore
from storages.backends.s3boto3 import S3Boto3Storage  # type: ignore


@cache
def get_static_file_version(name: str) -> Optional[str]:
    """Short hash of the content of a static file, None if `name` is not a static file."""
    try:
        path = finders.find(name)
    except SuspiciousFileOperation:
        return None
    if not path or not os.path.isfile(path):
        return None
    with open(path, "rb") as static_file:
        return hashlib.sha256(static_file.read()).hexdigest()[:12]


class StaticStorage(S3Boto3Storage):
    """
    Static files only: they are public, so their URL is not signed. A signed URL changes on each page load, which
    prevents the browser from using its cache.

    Never disable the signature with the `AWS_QUERYSTRING_AUTH` setting: it would also apply to the media files
    (submissions, photos...), that must stay private.
    """

    location = "iasostatics"
    default_acl = "public-read"
    querystring_auth = False

    def url(self, name, *args, **kwargs):
        # S3 lets the browser cache the files for a day (see AWS_S3_OBJECT_PARAMETERS): the version makes sure that
        # a file changed by a deployment is downloaded again.
        url = super().url(name, *args, **kwargs)
        version = get_static_file_version(name)
        return f"{url}?v={version}" if version else url


# Azure Blob Storage never compresses responses on the fly (unlike S3 behind CloudFront),
# so without this static assets are served uncompressed and frontend bundles can be several MB.
COMPRESSIBLE_EXTENSIONS = (".js", ".css", ".svg", ".json", ".txt", ".xml", ".map")

# Vite/Rollup prod output uses [name]-[hash].js (hat/vite.config.ts rollupOptions.output);
# so those filenames change whenever the content does and can be cached forever. Anything else
# (e.g. Django admin's static files) keeps a fixed name across deploys and can't be cached that long.
_HASHED_ASSET_RE = re.compile(r"[.-][0-9a-f]{8,}\.[^./]+$")


class AzureStaticStorage(AzureStorage):
    azure_container = "iaso"
    location = "static"
    expiration_secs = None
    default_acl = "public-read"

    def _is_compressible(self, name):
        return name.lower().endswith(COMPRESSIBLE_EXTENSIONS)

    def _save(self, name, content):
        # get_object_parameters() below sets Content-Encoding: gzip based on the same
        # check, so the two can never disagree about whether `content` was compressed.
        if self._is_compressible(name):
            content.seek(0)
            buffer = BytesIO()
            with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as gzip_file:
                gzip_file.write(content.read())
            content = ContentFile(buffer.getvalue())
        return super()._save(name, content)

    def get_object_parameters(self, name):
        params = super().get_object_parameters(name).copy()
        if self._is_compressible(name):
            params["content_encoding"] = "gzip"
        if _HASHED_ASSET_RE.search(name):
            params["cache_control"] = "public, max-age=31536000, immutable"
        else:
            params["cache_control"] = "public, max-age=3600"
        return params


class AzureMediaStorage(AzureStorage):
    azure_container = "iaso"
    location = "media"
    expiration_secs = None
