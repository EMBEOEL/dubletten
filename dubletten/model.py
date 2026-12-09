from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
    ".jfif", ".heic", ".heif", ".avif",
}
AUDIO_EXTS = {
    ".mp3", ".flac", ".wav", ".ogg", ".oga", ".m4a", ".aac", ".wma",
    ".opus", ".aiff", ".aif",
}
VIDEO_EXTS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v",
    ".mpg", ".mpeg", ".ts", ".3gp", ".vob",
}
DOC_EXTS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt",
    ".ods", ".odp", ".txt", ".rtf", ".md", ".csv", ".epub",
}
MEDIA_EXTS = IMAGE_EXTS | AUDIO_EXTS | VIDEO_EXTS | DOC_EXTS

CATEGORY_LABELS = {
    "image": "Bild",
    "audio": "Musik",
    "video": "Video",
    "doc": "Dokument",
    "other": "Sonstige",
}


def category_for(filename: str) -> str:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in IMAGE_EXTS:
        return "image"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in DOC_EXTS:
        return "doc"
    return "other"


@dataclass
class FileEntry:
    path: str
    ident: str
    size: int
    modified: datetime
    category: str = "other"
    digest: str | None = None
    digest_algo: str | None = None
    phashes: tuple[int, ...] | None = None
    extra: dict = field(default_factory=dict)

    @property
    def is_image(self) -> bool:
        return self.category == "image"

    def delete(self, permanent: bool = False) -> None:
        from .actions import delete_local
        delete_local(self.ident, permanent=permanent)


@dataclass
class DuplicateGroup:
    entries: list[FileEntry]
    verified: bool = True

    @property
    def total_size(self) -> int:
        return sum(e.size for e in self.entries)

    @property
    def wasted_size(self) -> int:
        return self.total_size - (max(e.size for e in self.entries) if self.entries else 0)


def format_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"
