from __future__ import annotations

from dataclasses import dataclass, field

from .grouping import build_groups
from .hashing import dhash_variants
from .model import DuplicateGroup, FileEntry
from .scanner_local import compute_local_digests, scan_local


@dataclass
class ScanOptions:
    roots: list[str] = field(default_factory=list)
    include_categories: frozenset | None = None
    include_hidden: bool = False
    min_size: int = 0
    visual_compare: bool = True


class ScanSession:
    def __init__(self, options: ScanOptions, log=print, progress=None):
        self.options = options
        self.log = log
        self.progress = progress

    def run(self) -> list[DuplicateGroup]:
        options = self.options
        if not options.roots:
            self.log("Keine Suchorte angegeben.")
            return []
        entries = scan_local(
            options.roots,
            log=self.log,
            min_size=options.min_size,
            categories=options.include_categories,
            include_hidden=options.include_hidden,
            progress=self._progress,
        )
        if not entries:
            self.log("Keine Dateien gefunden.")
            return []
        compute_local_digests(entries, log=self.log, progress=self._progress)
        self._compute_phashes(entries)
        if self.progress:
            self.progress("Duplikate vergleichen", 0, None)
        return build_groups(entries, log=self.log)

    def _progress(self, phase: str, current, total) -> None:
        if self.progress:
            self.progress(phase, current, total)

    def _compute_phashes(self, entries: list[FileEntry]) -> None:
        if not self.options.visual_compare:
            return
        images = [e for e in entries if e.is_image and not e.phashes]
        if not images:
            return
        self.log(f"Bild-Hashes für visuellen Vergleich: {len(images)} Bilder ...")
        step = max(1, len(images) // 200)
        done = 0
        for entry in images:
            done += 1
            try:
                from PIL import Image
                with Image.open(entry.ident) as img:
                    entry.phashes = dhash_variants(img)
            except Exception:
                continue
            if (done % step == 0 or done == len(images)) and self.progress:
                self.progress("Bilder analysieren", done, len(images))
        self.log("Bild-Hashes abgeschlossen.")


def dhash_variants_bytes(data: bytes):
    import io

    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        return dhash_variants(img)
