from django.conf import settings
from django.core.files.uploadhandler import TemporaryFileUploadHandler

from .storage import UploadLimitExceeded


class BoundedTemporaryUploadHandler(TemporaryFileUploadHandler):
    """Always stream multipart data to disk, with limits applied during parsing."""

    def __init__(self, request=None):
        super().__init__(request)
        self.total = self.file_count = 0

    def new_file(self, *args, **kwargs):
        self.file_count += 1
        if self.file_count > settings.MEDIA_MAX_BULK_FILES:
            raise UploadLimitExceeded()
        super().new_file(*args, **kwargs)

    def receive_data_chunk(self, raw_data, start):
        self.total += len(raw_data)
        if (
            start + len(raw_data) > settings.MEDIA_MAX_DIRECT_BYTES
            or self.total > settings.MEDIA_MAX_BULK_BYTES
        ):
            self.file.close()
            raise UploadLimitExceeded()
        return super().receive_data_chunk(raw_data, start)
