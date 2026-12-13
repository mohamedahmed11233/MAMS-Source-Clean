import json
import subprocess
import tempfile
import warnings
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

from .models import validate_filename


def file_kind(filename):
    validate_filename(filename)
    extension = Path(filename).suffix.lower()
    for kind, extensions in settings.MEDIA_FORMATS.items():
        if extension in extensions:
            return kind
    raise ValidationError({"file": "This file extension is not enabled."})


def bounded_probe(*args, **kwargs):
    try:
        return subprocess.run(*args, **kwargs)
    except subprocess.TimeoutExpired as error:
        raise ValidationError({"file": "Media validation exceeded its time limit."}) from error


def probe(path):
    with tempfile.TemporaryFile() as output:
        result = bounded_probe(
            [
                settings.FFPROBE_BINARY,
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_entries",
                "format=format_name,duration:format_tags=creation_time:stream=codec_type,codec_name,width,height:stream_tags=creation_time",
                "-of",
                "json",
                str(path),
            ],
            stdout=output,
            stderr=subprocess.DEVNULL,
            timeout=settings.MEDIA_PROBE_TIMEOUT,
            check=False,
        )
        if result.returncode or output.tell() > 1024 * 1024:
            raise ValidationError({"file": "The media content cannot be read."})
        output.seek(0)
        return json.load(output)


def validate_media(path, filename):
    kind = file_kind(filename)
    with path.open("rb") as stream:
        header = stream.read(64)
    if not header:
        raise ValidationError({"file": "Empty files are not accepted."})
    if kind == "image":
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as image:
                    formats = {
                        "JPEG": {".jpg", ".jpeg"},
                        "PNG": {".png"},
                        "WEBP": {".webp"},
                        "TIFF": {".tif", ".tiff"},
                        "BMP": {".bmp"},
                        "GIF": {".gif"},
                    }
                    if Path(filename).suffix.lower() not in formats.get(image.format, set()):
                        raise ValidationError(
                            {"file": "The image content and extension do not match."}
                        )
                    image.verify()
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as error:
            raise ValidationError(
                {"file": "The image is invalid or exceeds safe pixel limits."}
            ) from error
    elif kind in ("video", "audio"):
        # Reject textual playlists before invoking a demuxer. No network protocols are enabled.
        signatures = (
            header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide"),
            header.startswith(
                (b"\x1aE\xdf\xa3", b"RIFF", b"\x06\x0e\x2b\x34", b"ID3", b"fLaC", b"OggS")
            ),
            len(header) > 1 and header[0] == 255 and (header[1] & 0xE0) == 0xE0,
        )
        if not any(signatures):
            raise ValidationError({"file": "The file content is not a supported media container."})
        info = probe(path)
        stream_type = "video" if kind == "video" else "audio"
        if not any(stream.get("codec_type") == stream_type for stream in info.get("streams", [])):
            raise ValidationError({"file": "The file content does not match its media type."})
    else:
        extension = Path(filename).suffix.lower()
        valid = (
            extension in (".psd", ".psb")
            and header.startswith(b"8BPS")
            and header[4:6] in (b"\x00\x01", b"\x00\x02")
            or extension == ".prproj"
            and (header.startswith(b"\x1f\x8b") or header.lstrip().startswith(b"<"))
            or extension == ".aep"
            and header[:4] in (b"RIFF", b"RIFX")
            and header[8:12] == b"Egg!"
            or extension == ".drp"
            and header.startswith(b"PK\x03\x04")
        )
        if not valid:
            raise ValidationError(
                {"file": "The editing-project header does not match its extension."}
            )
    return kind


def capture_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(str(value), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            return None
    return (
        timezone.make_aware(parsed, ZoneInfo(settings.TIME_ZONE))
        if timezone.is_naive(parsed)
        else parsed
    )


def metadata(path, kind):
    values = {
        "width": None,
        "height": None,
        "duration_seconds": None,
        "capture_date": None,
        "preview_mime": "",
        "media_metadata": {},
    }
    if kind == "image":
        with Image.open(path) as image:
            values.update(width=image.width, height=image.height, preview_mime="image/jpeg")
            exif = image.getexif()
            details = exif.get_ifd(34665) if 34665 in exif else exif
            original = details.get(36867) or exif.get(306)
            offset = details.get(36881)
            if original and offset:
                try:
                    original = datetime.strptime(
                        str(original), "%Y:%m:%d %H:%M:%S"
                    ).isoformat() + str(offset)
                except ValueError:
                    pass
            values["capture_date"] = capture_time(original)
            values["media_metadata"] = {"image_format": image.format}
    elif kind in ("video", "audio"):
        info = probe(path)
        streams = info.get("streams", [])
        visual = next((stream for stream in streams if stream.get("codec_type") == "video"), {})
        audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), {})
        values.update(width=visual.get("width"), height=visual.get("height"))
        duration = info.get("format", {}).get("duration")
        if duration is not None:
            try:
                from decimal import Decimal

                number = Decimal(duration)
                if number.is_finite() and 0 <= number < 10**12:
                    values["duration_seconds"] = number.quantize(Decimal("0.001"))
            except (ValueError, ArithmeticError):
                pass
        tags = info.get("format", {}).get("tags", {})
        created = tags.get("creation_time") or next(
            (
                stream.get("tags", {}).get("creation_time")
                for stream in streams
                if stream.get("tags", {}).get("creation_time")
            ),
            None,
        )
        values["capture_date"] = capture_time(created)
        codec, sound = visual.get("codec_name"), audio.get("codec_name")
        container = info.get("format", {}).get("format_name", "")
        if (
            kind == "video"
            and "mp4" in container
            and codec == "h264"
            and sound in (None, "aac", "mp3")
        ):
            values["preview_mime"] = "video/mp4"
        elif (
            kind == "video"
            and "webm" in container
            and codec in ("vp8", "vp9", "av1")
            and sound in (None, "opus", "vorbis")
        ):
            values["preview_mime"] = "video/webm"
        values["media_metadata"] = {"video_codec": codec, "audio_codec": sound}
    return values


def make_jpeg(source, target, bound):
    subprocess.run(
        [
            settings.FFMPEG_BINARY,
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-vf",
            f"scale={bound}:{bound}:force_original_aspect_ratio=decrease",
            "-frames:v",
            "1",
            "-map_metadata",
            "-1",
            "-threads",
            "1",
            "-q:v",
            "3",
            "-f",
            "image2",
            "-y",
            str(target),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=settings.MEDIA_PROCESS_TIMEOUT,
        check=True,
    )
