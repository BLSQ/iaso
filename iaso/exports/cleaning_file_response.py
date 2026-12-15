import contextlib
import os

from django.http import FileResponse


# Since we are on a hold python and django version
# cleaning the tmp file once served, seem to be the only way
class CleaningFileResponse(FileResponse):
    def __init__(self, path, *args, **kwargs):
        self._path = path
        self._file = open(path, "rb")  # noqa: SIM115
        super().__init__(self._file, *args, **kwargs)

    def close(self):
        try:
            super().close()
        finally:
            with contextlib.suppress(Exception):
                self._file.close()
            with contextlib.suppress(FileNotFoundError):
                os.remove(self._path)
