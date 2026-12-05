"""Loading and preparing bill images for a vision model."""
from __future__ import annotations

import base64
import hashlib
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_SIDE = 1568          # long side sent to the model; larger images are downscaled anyway
MIN_SIDE = 300           # anything smaller cannot be read reliably
SUPPORTED = {".png", ".jpg", ".jpeg", ".webp"}


class ImageError(ValueError):
    """The file is not a readable bill image."""


@dataclass
class ImagePart:
    label: str            # e.g. "full bill", "top half (zoomed)"
    media_type: str
    data_b64: str

    @property
    def sha(self) -> str:
        return hashlib.sha256(self.data_b64.encode()).hexdigest()[:12]


def load_image(source: str | Path | bytes) -> Image.Image:
    """Open an image from a path or raw bytes; fix EXIF rotation; convert to RGB."""
    try:
        if isinstance(source, (bytes, bytearray)):
            img = Image.open(io.BytesIO(source))
        else:
            path = Path(source)
            if not path.exists():
                raise ImageError(f"File not found: {path}")
            if path.suffix.lower() not in SUPPORTED:
                raise ImageError(f"Unsupported file type {path.suffix!r}. Use PNG or JPG.")
            img = Image.open(path)
        img.load()
    except UnidentifiedImageError as exc:
        raise ImageError("This file is not a readable image. Upload a PNG or JPG photo or scan of the bill.") from exc
    except OSError as exc:
        raise ImageError(f"The image could not be read (it may be corrupt): {exc}") from exc
    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    if min(img.size) < MIN_SIDE:
        raise ImageError(
            f"The image is too small to read ({img.size[0]}x{img.size[1]} px). "
            "Upload a clearer photo or scan, at least ~800 px wide."
        )
    return img


def _encode(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def _fit(img: Image.Image, max_side: int = MAX_SIDE) -> Image.Image:
    """Scale so the long side is max_side (up or down); upscaling helps small photos."""
    w, h = img.size
    scale = max_side / max(w, h)
    if abs(scale - 1) < 0.02:
        return img
    return img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)


def prepare_parts(img: Image.Image, tiles: bool = True) -> list[ImagePart]:
    """The full bill plus, optionally, two overlapping zoomed halves.

    Bills are dense, and small digits (decimals, history tables) are the most
    common misreads. Two zoomed halves roughly double the effective resolution.
    """
    parts = [ImagePart("full bill", "image/jpeg", _encode(_fit(img)))]
    if tiles:
        w, h = img.size
        top = img.crop((0, 0, w, int(h * 0.55)))
        bottom = img.crop((0, int(h * 0.45), w, h))
        parts.append(ImagePart("top half of the same bill, zoomed", "image/jpeg", _encode(_fit(top))))
        parts.append(ImagePart("bottom half of the same bill, zoomed", "image/jpeg", _encode(_fit(bottom))))
    return parts
