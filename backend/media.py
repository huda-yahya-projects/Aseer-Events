"""Cloudinary credentials remain server-side. Local assets keep their URLs."""
import io
import os

from flask import url_for


def credentials():
    values = {key: os.getenv("CLOUDINARY_" + key.upper())
              for key in ("cloud_name", "api_key", "api_secret")}
    if not all(values.values()):
        raise RuntimeError("Missing Cloudinary environment variables")
    return values


def is_cloud(value):
    return value.startswith("https://res.cloudinary.com/")


def image_url(value):
    if is_cloud(value):
        return value
    return url_for("static", filename="images/" + value)


def upload(content, public_id, resource_type="image"):
    from cloudinary import uploader
    try:
        result = uploader.upload(content, public_id=public_id, resource_type=resource_type,
                                 overwrite=False, timeout=25, **credentials())
        url = result["secure_url"]
        if not is_cloud(url) or result["public_id"] != public_id:
            raise ValueError
        return url
    except Exception:
        raise OSError("Cloudinary upload failed") from None


def discard(public_id, resource_type="image"):
    from cloudinary import uploader
    from flask import current_app
    try:
        uploader.destroy(public_id, resource_type=resource_type, timeout=10, **credentials())
    except Exception:
        current_app.logger.warning("Check unused Cloudinary asset %s", public_id)


def save_cloud(image, filename, rollback):
    stream = io.BytesIO()
    image.save(stream, format="JPEG", quality=90)
    public_id = "aseer-events/events/" + filename
    url = upload(stream.getvalue(), public_id)
    rollback.callback(discard, public_id)
    return url
