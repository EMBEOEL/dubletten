from __future__ import annotations

from dataclasses import dataclass

from .model import FileEntry

KEEP_NEWEST = "newest"
KEEP_OLDEST = "oldest"
KEEP_LARGEST = "largest"

KEEP_LABELS = {
    KEEP_NEWEST: "Neueste Datei behalten",
    KEEP_OLDEST: "Älteste Datei behalten",
    KEEP_LARGEST: "Größte Datei behalten",
}


@dataclass
class KeepRule:
    mode: str = KEEP_NEWEST
    prefer_folder: str = ""

    def keeper(self, entries: list[FileEntry]) -> FileEntry:
        candidates = entries
        token = self.prefer_folder.strip().strip("/").lower()
        if token:
            preferred = [e for e in entries if token in e.path.lower()]
            if preferred:
                candidates = preferred
        if self.mode == KEEP_OLDEST:
            return min(candidates, key=lambda e: (e.modified, -e.size))
        if self.mode == KEEP_LARGEST:
            return max(candidates, key=lambda e: (e.size, e.modified))
        return max(candidates, key=lambda e: (e.modified, e.size))


def apply_rule(groups, rule: KeepRule) -> dict[int, FileEntry]:
    marks: dict[int, FileEntry] = {}
    for group in groups:
        keeper = rule.keeper(group.entries)
        for entry in group.entries:
            if entry is not keeper:
                marks[id(entry)] = entry
    return marks
