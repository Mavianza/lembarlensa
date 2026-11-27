"""Validasi dan normalisasi foto lokal."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
import unicodedata

from PIL import Image, ImageOps

MAX_PHOTOS = 36
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_SIDE = 1100


class InputError(ValueError):
    """Pesan validasi yang aman ditampilkan."""


def clean_text(value, label, limit, *, allow_empty=False):
    if not isinstance(value, str):
        raise InputError(f"{label} harus berupa teks.")
    text = unicodedata.normalize("NFC", value.strip())
    if (not text and not allow_empty) or len(text) > limit:
        raise InputError(f"{label} harus berisi {'0' if allow_empty else '1'}–{limit} karakter.")
    try:
        text.encode("cp1252")
    except UnicodeEncodeError as exc:
        raise InputError(f"{label} memakai huruf Latin dan tanda baca yang tersedia di font PDF.") from exc
    if any(unicodedata.category(char).startswith("C") for char in text):
        raise InputError(f"{label} harus satu baris.")
    return text


@dataclass(frozen=True)
class Photo:
    caption: str
    width: int
    height: int
    jpeg: bytes


def decode_photo(name, payload, *, caption=None):
    basename = PurePosixPath(name.replace("\\", "/")).name
    if not payload or len(payload) > MAX_FILE_BYTES:
        raise InputError(f"{basename[:100]} kosong atau melebihi 8 MiB.")
    try:
        with Image.open(BytesIO(payload), formats=("JPEG", "PNG")) as source:
            if source.width * source.height > MAX_PIXELS:
                raise InputError("Resolusi melampaui 16 megapiksel.")
            if getattr(source, "n_frames", 1) != 1:
                raise InputError("Pilih gambar JPEG atau PNG statis.")
            image = ImageOps.exif_transpose(source)
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS, reducing_gap=2.0)
            if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
                alpha = image.convert("RGBA")
                flattened = Image.new("RGB", image.size, "white")
                flattened.paste(alpha, mask=alpha.getchannel("A"))
                image = flattened
            else:
                image = image.convert("RGB")
            output = BytesIO()
            image.save(output, format="JPEG", quality=86, optimize=True)
    except InputError as exc:
        raise InputError(f"{basename[:100]} · {exc}") from exc
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise InputError(f"{basename[:100]} tidak dapat dibaca sebagai JPEG atau PNG statis.") from exc

    if caption is None:
        stem = unicodedata.normalize("NFC", PurePosixPath(basename).stem)
        safe_stem = "".join(char for char in stem if not unicodedata.category(char).startswith("C"))
        caption = safe_stem.encode("cp1252", "replace").decode("cp1252")[:64] or "Foto"
    shared_caption = clean_text(caption, "Keterangan", 64)
    return Photo(shared_caption, image.width, image.height, output.getvalue())
