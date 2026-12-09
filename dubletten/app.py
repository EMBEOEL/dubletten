from __future__ import annotations

from dataclasses import dataclass, field

from .cloud_drive import GoogleDriveCloud
from .cloud_pcloud import PCloudCloud
from .grouping import build_groups
from .hashing import dhash_variants
from .model import DuplicateGroup, FileEntry
from .scanner_local import compute_local_digests, scan_local


@dataclass
class ScanOptions:
    local_roots: list[str] = field(default_factory=list)
    use_drive: bool = False
    use_pcloud: bool = False
    only_media: bool = True
    include_hidden: bool = False
    min_size: int = 0
    visual_compare: bool = True


class ScanSession:
    def __init__(self, options: ScanOptions, log=print):
        self.options = options
        self.log = log
        self.drive: GoogleDriveCloud | None = None
        self.pcloud: PCloudCloud | None = None
        self._content_cache: dict[str, str | None] = {}

    def clouds(self) -> list:
        result = []
        if self.drive:
            result.append(self.drive)
        if self.pcloud:
            result.append(self.pcloud)
        return result

    def ensure_clouds(self) -> None:
        if self.options.use_drive:
            self.drive = GoogleDriveCloud()
            if not self.drive.connected:
                self.log("Google Drive: Anmeldung im Browser erforderlich ...")
                self.drive.login()
        if self.options.use_pcloud:
            self.pcloud = PCloudCloud()
            if not self.pcloud.connected:
                self.log("pCloud: Anmeldung im Browser erforderlich ...")
                self.pcloud.login()

    def run(self) -> list[DuplicateGroup]:
        options = self.options
        self.ensure_clouds()

        entries: list[FileEntry] = []
        if options.local_roots:
            local = scan_local(
                options.local_roots,
                log=self.log,
                min_size=options.min_size,
                only_media=options.only_media,
                include_hidden=options.include_hidden,
            )
            compute_local_digests(local, log=self.log)
            entries.extend(local)
        if self.drive:
            entries.extend(self.drive.list_files(log=self.log))
        if self.pcloud:
            entries.extend(self.pcloud.list_files(log=self.log))

        if not entries:
            self.log("Keine Dateien gefunden.")
            return []

        self._compute_phashes(entries)
        return build_groups(entries, content_hash=self._content_hash, log=self.log)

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
                if entry.source == "local":
                    from PIL import Image
                    with Image.open(entry.ident) as img:
                        entry.phashes = dhash_variants(img)
                else:
                    cloud = entry.cloud
                    thumb = cloud.fetch_thumbnail(entry) if cloud else None
                    if not thumb:
                        continue
                    entry.phashes = dhash_variants_bytes(thumb)
            except Exception:
                continue
        self.log("Bild-Hashes abgeschlossen.")

    def _content_hash(self, entry: FileEntry) -> str | None:
        if entry.source == "local":
            return entry.digest
        if entry.ident in self._content_cache:
            return self._content_cache[entry.ident]
        value = None
        try:
            if entry.cloud is not None:
                value = entry.cloud.content_sha256(entry)
        except Exception:
            value = None
        self._content_cache[entry.ident] = value
        return value


def dhash_variants_bytes(data: bytes):
    from PIL import Image
    from .hashing import dhash_variants
    import io
    with Image.open(io.BytesIO(data)) as img:
        return dhash_variants(img)
