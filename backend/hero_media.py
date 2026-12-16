"""Validate media before storing any object. Never overwrite the live asset."""
import io
from pathlib import Path
from uuid import uuid4

from flask import current_app
from PIL import Image, ImageOps

from . import media

MAX_BYTES = 4_000_000
FORMATS = {".jpg":"JPEG", ".jpeg":"JPEG", ".png":"PNG", ".webp":"WEBP"}


def jpeg(image):
    out = io.BytesIO()
    image.convert("RGB").save(out, format="JPEG", quality=90)
    if out.tell() > MAX_BYTES:
        raise ValueError("حجم الصورة بعد المعالجة كبير. اختر صورة أصغر.")
    return out.getvalue()


def checked_image(content, suffix):
    try:
        with Image.open(io.BytesIO(content), formats=[FORMATS[suffix]]) as picture:
            if picture.width * picture.height > 16_000_000 or getattr(picture,"is_animated",False):
                raise ValueError("اختر صورة ثابتة حتى ١٦ مليون بكسل.")
            return jpeg(ImageOps.exif_transpose(picture))
    except (KeyError, OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("اختر صورة صالحة بصيغة JPG أو PNG أو WebP.") from None


def video_poster(content, suffix):
    import av

    message = "اختر ملف MP4 بترميز H.264 حتى ٣٠ ثانية وبدقة لا تتجاوز 1080p."
    if suffix != ".mp4" or content[4:8] != b"ftyp":
        raise ValueError(message)
    try:
        with av.open(io.BytesIO(content), format="mov",
                     options={"enable_drefs":"0","use_absolute_path":"0"}) as container:
            if len(container.streams.video) != 1 or not container.duration or not 0 < container.duration <= 30*av.time_base:
                raise ValueError(message)
            video = container.streams.video[0]
            codec = video.codec_context
            size = (codec.width, codec.height)
            if (codec.name != "h264" or codec.pix_fmt not in ("yuv420p","yuvj420p")
                    or max(size)>1920 or min(size)>1080
                    or video.frames > 1800):
                raise ValueError(message)
            poster = None
            for index, frame in enumerate(container.decode(video)):
                if index >= 1800 or frame.is_corrupt or (frame.width,frame.height)!=size:
                    raise ValueError(message)
                if not index:
                    poster = jpeg(frame.to_image())
            if not poster or (video.frames and index+1 != video.frames):
                raise ValueError(message)
            return poster
    except (av.error.FFmpegError, OSError, TypeError, ValueError):
        raise ValueError(message) from None


def persist(content, kind, rollback):
    key = uuid4().hex
    if current_app.config["USE_CLOUDINARY"]:
        public_id = "aseer-events/backgrounds/" + key
        url = media.upload(content, public_id, resource_type=kind)
        rollback.callback(media.discard, public_id, resource_type=kind)
        return url
    folder = Path(current_app.config["UPLOADS"]) / "backgrounds"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (key + (".mp4" if kind=="video" else ".jpg"))
    with target.open("xb") as handle:
        rollback.callback(target.unlink, missing_ok=True)
        handle.write(content)
    return "/static/images/uploads/backgrounds/" + target.name


def save_background(file, kind, rollback):
    content = file.stream.read(MAX_BYTES + 1)
    if not 0 < len(content) <= MAX_BYTES:
        raise ValueError("اختر ملفًا غير فارغ لا يتجاوز ٤ ميغابايت.")
    suffix = Path(file.filename).suffix.lower()
    if kind == "image":
        return {"image_url":persist(checked_image(content, suffix), "image", rollback)}
    poster = video_poster(content, suffix)
    return {"video_url":persist(content, "video", rollback),
            "poster_url":persist(poster, "image", rollback)}
