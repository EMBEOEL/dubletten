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
