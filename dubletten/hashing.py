from __future__ import annotations

import hashlib
from io import BytesIO

CHUNK = 1024 * 1024

_ROTATIONS = (0, 90, 180, 270)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dhash_pixels(pixels, hash_size: int = 8) -> int:
    width = hash_size + 1
    bits = 0
    for y in range(hash_size):
        row = y * width
        for x in range(hash_size):
            bits <<= 1
            if pixels[row + x] < pixels[row + x + 1]:
                bits |= 1
    return bits


def dhash(image, hash_size: int = 8) -> int:
    from PIL import Image
    img = image.convert("L").resize((hash_size + 1, hash_size), Image.LANCZOS)
    return _dhash_pixels(img.tobytes(), hash_size)


def dhash_bytes(data: bytes, hash_size: int = 8) -> int:
    from PIL import Image
    img = Image.open(BytesIO(data))
    return dhash(img, hash_size)


def dhash_variants(image, hash_size: int = 8) -> tuple[int, ...]:
    from PIL import Image
    img = image.convert("L")
    hashes = []
    for mirrored in (False, True):
        current = img.transpose(Image.FLIP_LEFT_RIGHT) if mirrored else img
        for angle in _ROTATIONS:
            rotated = current.rotate(angle, expand=True) if angle else current
            small = rotated.resize((hash_size + 1, hash_size), Image.LANCZOS)
            hashes.append(_dhash_pixels(small.tobytes(), hash_size))
    return tuple(hashes)


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def min_hamming(variants_a: tuple[int, ...], variants_b: tuple[int, ...]) -> int:
    return min(hamming(x, y) for x in variants_a for y in variants_b)


PHASH_BANDS = 4
PHASH_BITS = 64
PHASH_BAND_BITS = PHASH_BITS // PHASH_BANDS

THUMB_SIZE = 24


def small_thumb(image) -> bytes:
    from PIL import Image
    img = image.convert("L").resize((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
    return bytes(img.tobytes())


def _thumb_maps(size: int = THUMB_SIZE) -> list[list[int]]:
    rot90 = [c * size + (size - 1 - r) for r in range(size) for c in range(size)]
    rot180 = [(size - 1 - r) * size + (size - 1 - c) for r in range(size) for c in range(size)]
    rot270 = [(size - 1 - c) * size + r for r in range(size) for c in range(size)]
    flip = [r * size + (size - 1 - c) for r in range(size) for c in range(size)]
    maps = [list(range(size * size)), rot90, rot180, rot270]
    maps += [[flip[i] for i in m] for m in (list(range(size * size)), rot90, rot180, rot270)]
    return maps


_THUMB_MAPS = None


def thumb_variants(thumb: bytes) -> list[bytes]:
    global _THUMB_MAPS
    if _THUMB_MAPS is None:
        _THUMB_MAPS = _thumb_maps()
    return [bytes(thumb[i] for i in m) for m in _THUMB_MAPS]


def thumb_distance(a: bytes, b: bytes) -> float:
    total = sum(abs(x - y) for x, y in zip(a, b))
    return total / max(len(a), 1)


def color_hist(image) -> bytes:
    from PIL import Image
    img = image.convert("RGB").resize((32, 32), Image.LANCZOS)
    hist = [0] * 64
    for r, g, b in img.getdata():
        hist[(r >> 6) * 16 + (g >> 6) * 4 + (b >> 6)] += 1
    total = 32 * 32
    return bytes(round(v * 255 / total) for v in hist)


def hist_similarity(a: bytes, b: bytes) -> float:
    intersection = sum(min(x, y) for x, y in zip(a, b))
    return min(intersection / 255.0, 1.0)
