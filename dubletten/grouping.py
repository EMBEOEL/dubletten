from __future__ import annotations

from collections import defaultdict

from .hashing import (PHASH_BANDS, PHASH_BAND_BITS, hamming, hist_similarity,
                      min_hamming, thumb_distance, thumb_variants)
from .model import DuplicateGroup, FileEntry

PHASH_THRESHOLD = 3
THUMB_MAX_MAE = 8.0
HIST_MIN_SIM = 0.9


def _visual_match(a: FileEntry, b: FileEntry) -> bool:
    thumb_a = a.extra.get("thumb")
    thumb_b = b.extra.get("thumb")
    hist_a = a.extra.get("chist")
    hist_b = b.extra.get("chist")
    if thumb_a is not None and thumb_b is not None:
        if not any(thumb_distance(variant, thumb_b) <= THUMB_MAX_MAE
                   for variant in thumb_variants(thumb_a)):
            return False
    if hist_a is not None and hist_b is not None:
        return hist_similarity(hist_a, hist_b) >= HIST_MIN_SIM
    return True


def _band_keys(hashes: tuple[int, ...]) -> set[int]:
    keys = set()
    for h in hashes:
        for band in range(PHASH_BANDS):
            shift = band * PHASH_BAND_BITS
            keys.add((h >> shift) & ((1 << PHASH_BAND_BITS) - 1))
    return keys


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _exact_pass(entries: list[FileEntry], uf: _UnionFind, content_hash, log) -> None:
    by_size: dict[int, list[int]] = defaultdict(list)
    for idx, entry in enumerate(entries):
        by_size[entry.size].append(idx)

    for size, idxs in by_size.items():
        clusters: dict[tuple[str, str], list[int]] = defaultdict(list)
        for idx in idxs:
            entry = entries[idx]
            if entry.digest and entry.digest_algo:
                clusters[(entry.digest_algo, entry.digest)].append(idx)

        if len(clusters) <= 1:
            if clusters:
                members = next(iter(clusters.values()))
                for other in members[1:]:
                    uf.union(members[0], other)
            continue

        reps = list(clusters.values())
        hashes: dict[int, str | None] = {}
        for members in reps:
            hashes[members[0]] = content_hash(entries[members[0]])
        for i in range(len(reps)):
            for j in range(i + 1, len(reps)):
                hi, hj = hashes[reps[i][0]], hashes[reps[j][0]]
                if hi is not None and hi == hj:
                    uf.union(reps[i][0], reps[j][0])
        for members in reps:
            for other in members[1:]:
                uf.union(members[0], other)


def _perceptual_pass(entries: list[FileEntry], uf: _UnionFind, threshold: int, log) -> None:
    image_idx = [i for i, e in enumerate(entries) if e.is_image and e.phashes]
    if not image_idx:
        return
    log(f"Vergleiche {len(image_idx)} Bilder visuell (Rotation/Thumbnail) ...")
    band_index: dict[int, list[int]] = defaultdict(list)
    for idx in image_idx:
        for key in _band_keys(entries[idx].phashes):
            band_index[key].append(idx)

    candidate_pairs: set[tuple[int, int]] = set()
    for members in band_index.values():
        if len(members) < 2:
            continue
        for a in range(len(members)):
            for b in range(a + 1, len(members)):
                lo, hi = min(members[a], members[b]), max(members[a], members[b])
                candidate_pairs.add((lo, hi))

    matched = 0
    for lo, hi in sorted(candidate_pairs):
        if uf.find(lo) == uf.find(hi):
            continue
        if min_hamming(entries[lo].phashes, entries[hi].phashes) <= threshold \
                and _visual_match(entries[lo], entries[hi]):
            uf.union(lo, hi)
            matched += 1
    log(f"{matched} visuelle Paare als Duplikate erkannt.")


def build_groups(
    entries: list[FileEntry],
    content_hash=lambda entry: entry.digest,
    threshold: int = PHASH_THRESHOLD,
    log=print,
    visual: bool = True,
) -> list[DuplicateGroup]:
    uf = _UnionFind(len(entries))
    _exact_pass(entries, uf, content_hash, log)
    if visual:
        _perceptual_pass(entries, uf, threshold, log)

    components: dict[int, list[int]] = defaultdict(list)
    for idx in range(len(entries)):
        components[uf.find(idx)].append(idx)

    groups = []
    for members in components.values():
        if len(members) < 2:
            continue
        group_entries = [entries[i] for i in sorted(members, key=lambda i: -entries[i].size)]
        verified = not any(
            e.digest is None and not e.phashes and e.size > 0 for e in group_entries
        )
        groups.append(DuplicateGroup(entries=group_entries, verified=verified))
    groups.sort(key=lambda g: -g.wasted_size)
    log(f"{len(groups)} Duplikat-Gruppen gefunden.")
    return groups
