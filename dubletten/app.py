from __future__ import annotations

from dataclasses import dataclass, field

from .grouping import build_groups
from .hashing import dhash_variants
from .model import DuplicateGroup, FileEntry
from .scanner_local import compute_local_digests, scan_local


@dataclass
class ScanOptions:
    roots: list[str] = field(default_factory=list)
    only_media: bool = True
    include_hidden: bool = False
    min_size: int = 0
    visual_compare: bool = True


class ScanSession:
    def __init__(self, options: ScanOptions, log=print):
        self.options = options
        self.log = log

    def run(self) -> list[DuplicateGroup]:
        options = self.options
        if not options.roots:
            self.log("Keine Suchorte angegeben.")
            return []
        entries = scan_local(
            options.roots,
            log=self.log,
            min_size=options.min_size,
            only_media=options.only_media,
            include_hidden=options.include_hidden,
        )
        if not entries:
            self.log("Keine Dateien gefunden.")
            return []
        compute_local_digests(entries, log=self.log)
        self._compute_phashes(entries)
        return build_groups(entries, log=self.log)

    def _compute_phashes(self, entries: list[FileEntry]) -> None:
        if not self.options.visual_compare:
            return
        images = [e for e in entries if e.is_image and not e.phashes]
        if not images:
            return
        self.log(f"Bild-Hashes für visuellen Vergleich: {len(images)} Bilder ...")
        done = 0
        for entry in images:
            done += 1
            if done % 100 == 0:
                self.log(f"Bild-Hashes: {done}/{len(images)}")
            try:
                from PIL import Image
                with Image.open(entry.ident) as img:
                    entry.phashes = dhash_variants(img)
            except Exception:
                continue
        self.log("Bild-Hashes abgeschlossen.")


def dhash_variants_bytes(data: bytes):
    import io

    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        return dhash_variants(img)
