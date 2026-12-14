import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from app.core.config import settings

# Firmas binarias: no confiamos en la extensión ni en el content-type del cliente.
_MAGIC = {
    b"\xff\xd8\xff": ".jpg",
    b"\x89PNG\r\n\x1a\n": ".png",
    b"RIFF": ".webp",  # se valida además "WEBP" en offset 8
}


def _detect(head: bytes) -> str | None:
    for sig, ext in _MAGIC.items():
        if head.startswith(sig):
            if ext == ".webp" and head[8:12] != b"WEBP":
                return None
            return ext
    return None


def image_extension(data: bytes, max_mb: int) -> str:
    if len(data) > max_mb * 1024 * 1024:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                            f"La imagen supera {max_mb} MB")  # fmt: skip
    ext = _detect(data[:16])
    if ext is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Solo se aceptan imágenes JPG, PNG o WEBP"
        )
    return ext


def save_image(file: UploadFile, folder: str) -> str:
    """Guarda una imagen validada y devuelve la ruta relativa."""
    data = file.file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    ext = image_extension(data, settings.MAX_UPLOAD_MB)
    target_dir = Path(settings.UPLOAD_DIR) / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    (target_dir / name).write_bytes(data)
    return f"{folder}/{name}"
