from __future__ import annotations

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from . import filecache
from .grouping import build_groups
from .hashing import color_hist, dhash_variants, sha256_file, small_thumb
from .model import DuplicateGroup, FileEntry
from .scanner_local import ScanCancelled, scan_local

__all__ = ["ScanOptions", "ScanSession", "ScanCancelled", "dhash_variants_bytes"]

HASH_WORKERS = min(8, os.cpu_count() or 4)


@dataclass
class ScanOptions:
    roots: list[str] = field(default_factory=list)
    include_categories: frozenset | None = None
    include_hidden: bool = False
    min_size: int = 0
    visual_compare: bool = True
    mode: str = "both"


class ScanSession:
    def __init__(self, options: ScanOptions, log=print, progress=None, should_stop=None):
        self.options = options
        self.log = log
        self.progress = progress
        self.should_stop = should_stop
        self.cancelled = False

    def run(self) -> list[DuplicateGroup]:
        options = self.options
        if not options.roots:
            self.log("Keine Suchorte angegeben.")
            return []
        try:
            entries = scan_local(
                options.roots,
                log=self.log,
                min_size=options.min_size,
                categories=options.include_categories,
                include_hidden=options.include_hidden,
                progress=self._progress,
                should_stop=self.should_stop,
            )
        except ScanCancelled:
            self.cancelled = True
            self.log("Abgebrochen: Die Dateisuche wurde gestoppt, es gibt keine Duplikate.")
            return []
        if not entries:
            self.log("Keine Dateien gefunden.")
            return []
        cache = filecache.load()
        reused = filecache.apply(entries, cache)
        if reused:
            self.log(f"Prüfsummen aus dem Cache übernommen: {reused} Dateien.")
        sizes = Counter(e.size for e in entries)
        to_hash = [e for e in entries if e.digest is None and sizes[e.size] > 1]
        unique = len(entries) - len(to_hash) - reused
        if unique > 0:
            self.log(f"{unique} Dateien übersprungen (eindeutige Dateigröße, "
                     "können keine Duplikate sein).")
        try:
            self._hash_parallel(to_hash)
            self._compute_phashes(entries)
        except ScanCancelled:
            self.cancelled = True
            self.log("Abgebrochen: Werte die bisher geprüften Dateien aus ...")
        self.log("Speichere den Prüfsummen-Cache ...")
        filecache.update(cache, entries)
        filecache.save(cache)
        visual = self.options.mode != "exact"
        groups = build_groups(entries, log=self.log, visual=visual)
        if self.options.mode == "visual":
            groups = [g for g in groups if not _exact_only(g)]
        return groups

    def _hash_parallel(self, entries: list[FileEntry]) -> None:
        if not entries:
            return
        total = len(entries)
        self.log(f"Berechne Prüfsummen: {total} Dateien ({HASH_WORKERS} parallel) ...")
        step = max(1, total // 200)
        done = 0

        def work(entry: FileEntry):
            entry.digest = sha256_file(entry.ident)
            entry.digest_algo = "sha256"

        with ThreadPoolExecutor(max_workers=HASH_WORKERS) as pool:
            futures = {pool.submit(work, entry): entry for entry in entries}
            try:
                for future in as_completed(futures):
                    entry = futures[future]
                    try:
                        future.result()
                    except OSError as exc:
                        self.log(f"Nicht lesbar: {entry.path} ({exc})")
                    done += 1
                    if self.should_stop and self.should_stop():
                        raise ScanCancelled
                    if done % step == 0 or done == total:
                        self._progress("Prüfsummen berechnen", done, total)
            except ScanCancelled:
                for future in futures:
                    future.cancel()
                raise
        self.log("Prüfsummen abgeschlossen.")

    def _progress(self, phase: str, current, total) -> None:
        if self.progress:
            self.progress(phase, current, total)

    def _compute_phashes(self, entries: list[FileEntry]) -> None:
        if not self.options.visual_compare or self.options.mode == "exact":
            return
        targets = [e for e in entries
                   if e.is_image and (not e.phashes
                                      or "thumb" not in e.extra
                                      or "chist" not in e.extra)]
        if not targets:
            return
        self.log(f"Bild-Hashes für visuellen Vergleich: {len(targets)} Bilder "
                 f"({HASH_WORKERS} parallel) ...")
        step = max(1, len(targets) // 200)
        done = 0

        def work(entry: FileEntry):
            from PIL import Image, ImageOps
            with Image.open(entry.ident) as img:
                img.draft("RGB", (128, 128))
                img = ImageOps.exif_transpose(img)
                phashes = dhash_variants(img) if not entry.phashes else None
                thumb = small_thumb(img)
                chist = color_hist(img)
            return phashes, thumb, chist

        with ThreadPoolExecutor(max_workers=HASH_WORKERS) as pool:
            futures = {pool.submit(work, entry): entry for entry in targets}
            try:
                for future in as_completed(futures):
                    entry = futures[future]
                    try:
                        phashes, thumb, chist = future.result()
                        if phashes:
                            entry.phashes = phashes
                        entry.extra["thumb"] = thumb
                        entry.extra["chist"] = chist
                    except Exception as exc:
                        self.log(f"Bild nicht lesbar: {entry.path} ({exc})")
                    done += 1
                    if self.should_stop and self.should_stop():
                        raise ScanCancelled
                    if done % step == 0 or done == len(targets):
                        self._progress("Bilder analysieren", done, len(targets))
            except ScanCancelled:
                for future in futures:
                    future.cancel()
                raise
        self.log("Bild-Hashes abgeschlossen.")


def _exact_only(group) -> bool:
    digests = [e.digest for e in group.entries]
    return all(digests) and len(set(digests)) == 1


def dhash_variants_bytes(data: bytes):
    import io

    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        return dhash_variants(img)
