import os
from datetime import datetime, timezone

from dubletten.app import dhash_variants_bytes
from dubletten.grouping import build_groups
from dubletten.hashing import min_hamming, dhash_variants, sha256_bytes
from dubletten.model import DuplicateGroup, FileEntry
from dubletten.rules import KEEP_NEWEST, KEEP_OLDEST, KeepRule, apply_rule


def make_image(color, size=(400, 300), rotate=0):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    seed = sum(color)
    step = max(6, min(size) // (6 + seed % 7))
    for i in range(0, size[0], step):
        for j in range(0, size[1], step):
            tint = ((i * 13 + j * 7) % 160) - 80
            shade = tuple(min(255, max(0, c + tint)) for c in color)
            draw.rectangle([i, j, i + step - 1, j + step - 1], fill=shade)
    cx = (color[0] * 7) % size[0]
    cy = (color[1] * 11) % size[1]
    r = max(10, min(size) // 6)
    marker = (250, 250, 250) if seed % 2 else (10, 10, 10)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=marker)
    if rotate:
        img = img.rotate(rotate, expand=True)
    from io import BytesIO
    buffer = BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


def scaled_copy(data, size):
    from io import BytesIO
    from PIL import Image
    img = Image.open(BytesIO(data))
    img.thumbnail(size)
    buffer = BytesIO()
    img.save(buffer, "PNG")
    return buffer.getvalue()


def entry(source="local", path="/p", ident=None, size=100, modified=None,
          category="image", digest=None, algo="sha256", phashes=None, **kwargs):
    return FileEntry(
        source=source,
        path=path,
        ident=ident or path,
        size=size,
        modified=modified or datetime(2024, 1, 1, tzinfo=timezone.utc),
        category=category,
        digest=digest,
        digest_algo=algo if digest else None,
        phashes=phashes,
        **kwargs,
    )


def test_sha256_bytes_deterministic():
    assert sha256_bytes(b"abc") == sha256_bytes(b"abc")
    assert sha256_bytes(b"abc") != sha256_bytes(b"abd")


def test_dhash_rotation_invariance():
    original = make_image((200, 30, 90))
    rotated = make_image((200, 30, 90), rotate=90)
    h_orig = dhash_variants_bytes(original)
    h_rot = dhash_variants_bytes(rotated)
    assert min_hamming(h_orig, h_rot) <= 6


def test_dhash_thumbnail_similarity():
    original = make_image((10, 120, 200))
    thumb = scaled_copy(original, (48, 36))
    h_orig = dhash_variants_bytes(original)
    h_thumb = dhash_variants_bytes(thumb)
    assert min_hamming(h_orig, h_thumb) <= 6


def test_dhash_different_images_far_apart():
    a = dhash_variants_bytes(make_image((200, 30, 90)))
    b = dhash_variants_bytes(make_image((20, 180, 40)))
    assert min_hamming(a, b) > 6


def test_exact_duplicates_across_sources(tmp_path):
    data = b"same content" * 1000
    other = b"different content" * 1000
    p1 = tmp_path / "a.txt"
    p2 = tmp_path / "b.txt"
    p3 = tmp_path / "c.txt"
    p1.write_bytes(data)
    p2.write_bytes(data)
    p3.write_bytes(other)

    from dubletten.scanner_local import compute_local_digests, scan_local
    entries = scan_local([str(tmp_path)], log=lambda *a: None)
    compute_local_digests(entries, log=lambda *a: None)
    groups = build_groups(entries, log=lambda *a: None)
    assert len(groups) == 1
    assert len(groups[0].entries) == 2


def test_rotated_copy_found_as_duplicate(tmp_path):
    from dubletten.scanner_local import scan_local
    data = make_image((90, 200, 60))
    (tmp_path / "original.png").write_bytes(data)
    (tmp_path / "rotated.png").write_bytes(make_image((90, 200, 60), rotate=270))
    (tmp_path / "thumb.png").write_bytes(scaled_copy(data, (40, 30)))
    (tmp_path / "anders.png").write_bytes(make_image((5, 5, 5)))

    from dubletten.scanner_local import compute_local_digests
    entries = scan_local([str(tmp_path)], log=lambda *a: None)
    compute_local_digests(entries, log=lambda *a: None)

    from dubletten.app import dhash_variants_bytes
    for e in entries:
        e.phashes = dhash_variants_bytes(open(e.ident, "rb").read())

    groups = build_groups(entries, log=lambda *a: None)
    assert len(groups) == 1
    group = groups[0]
    paths = {os.path.basename(e.path) for e in group.entries}
    assert paths == {"original.png", "rotated.png", "thumb.png"}


def test_cross_source_verification_via_download(tmp_path):
    data = b"identical cloud file" * 500
    local_entry = entry(path=str(tmp_path / "lokal.jpg"), digest=sha256_bytes(data),
                        algo="sha256", category="doc", size=len(data))
    cloud_entry = entry(source="gdrive", path="Drive:/lokal.jpg", size=len(data),
                        digest="unbekannt-md5", algo="md5", category="doc")
    groups = build_groups(
        [local_entry, cloud_entry],
        content_hash=lambda e: sha256_bytes(data) if e.source == "gdrive" else e.digest,
        log=lambda *a: None,
    )
    assert len(groups) == 1
    assert groups[0].verified


def test_cross_source_mismatch_not_grouped(tmp_path):
    local_entry = entry(path=str(tmp_path / "a.jpg"), digest="aa" * 32, algo="sha256")
    cloud_entry = entry(source="pcloud", path="pCloud:/a.jpg", digest="bb" * 20,
                        algo="pcloud-contenthash")
    groups = build_groups(
        [local_entry, cloud_entry],
        content_hash=lambda e: e.digest if e.source == "local" else "cc" * 32,
        log=lambda *a: None,
    )
    assert groups == []


def test_keep_rule_newest_oldest_prefer_folder():
    old = entry(path="/alt.jpg", modified=datetime(2020, 1, 1, tzinfo=timezone.utc))
    new = entry(path="/neu.jpg", modified=datetime(2024, 1, 1, tzinfo=timezone.utc))
    in_preferred = entry(path="/wichtig/neu.jpg",
                         modified=datetime(2022, 5, 5, tzinfo=timezone.utc))
    entries = [old, new, in_preferred]

    rule = KeepRule(mode=KEEP_NEWEST)
    assert rule.keeper(entries) is new

    rule = KeepRule(mode=KEEP_OLDEST)
    assert rule.keeper(entries) is old

    rule = KeepRule(mode=KEEP_NEWEST, prefer_folder="wichtig")
    assert rule.keeper(entries) is in_preferred


def test_apply_rule_marks_all_but_keeper():
    a = entry(path="/a.jpg", modified=datetime(2020, 1, 1, tzinfo=timezone.utc))
    b = entry(path="/b.jpg", modified=datetime(2024, 1, 1, tzinfo=timezone.utc))
    group = DuplicateGroup(entries=[a, b])
    marks = apply_rule([group], KeepRule(mode=KEEP_NEWEST))
    assert list(marks.values()) == [a]
