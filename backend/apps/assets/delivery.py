import re

from django.http import FileResponse, StreamingHttpResponse
from django.utils.http import content_disposition_header
from rest_framework.exceptions import NotFound

from .storage import MediaStore, StorageUnavailable


def private_file_response(request, *, key, mime, filename, attachment=False):
    store = MediaStore()
    try:
        path = store.path(key)
        source = path.open("rb")
        size = path.stat().st_size
    except FileNotFoundError as error:
        raise NotFound("The requested file is unavailable.") from error
    except OSError as error:
        raise StorageUnavailable() from error
    header = request.headers.get("Range")
    if not header:
        response = FileResponse(
            source, content_type=mime, as_attachment=attachment, filename=filename
        )
    else:
        match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", header)
        start = end = None
        if match and (match[1] or match[2]) and size:
            start = int(match[1]) if match[1] else max(0, size - int(match[2]))
            end = min(int(match[2]), size - 1) if match[1] and match[2] else size - 1
        if start is None or end is None or start > end or start >= size:
            source.close()
            response = StreamingHttpResponse(status=416)
            response["Content-Range"] = f"bytes */{size}"
        else:

            def chunks():
                try:
                    source.seek(start)
                    remaining = end - start + 1
                    while remaining:
                        block = source.read(min(64 * 1024, remaining))
                        if not block:
                            break
                        remaining -= len(block)
                        yield block
                finally:
                    source.close()

            response = StreamingHttpResponse(chunks(), status=206, content_type=mime)
            response["Content-Length"] = end - start + 1
            response["Content-Range"] = f"bytes {start}-{end}/{size}"
            response["Content-Disposition"] = content_disposition_header(attachment, filename)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["Accept-Ranges"] = "bytes"
    return response
