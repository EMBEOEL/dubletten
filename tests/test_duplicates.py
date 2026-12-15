import os
from datetime import datetime, timezone

from dubletten.app import dhash_variants_bytes
from dubletten.grouping import build_groups
from dubletten.hashing import min_hamming, sha256_bytes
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


def entry(path="/p", size=100, modified=None, category="image",
          digest=None, algo="sha256", phashes=None, **kwargs):
    return FileEntry(
        path=path,
        ident=path,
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


def test_exact_duplicates_grouped(tmp_path):
    data = b"same content" * 1000
    other = b"different content" * 1000
    (tmp_path / "a.txt").write_bytes(data)
    (tmp_path / "b.txt").write_bytes(data)
    (tmp_path / "c.txt").write_bytes(other)

    from dubletten.scanner_local import compute_local_digests, scan_local
    entries = scan_local([str(tmp_path)], log=lambda *a: None)
    compute_local_digests(entries, log=lambda *a: None)
    groups = build_groups(entries, log=lambda *a: None)
    assert len(groups) == 1
    assert len(groups[0].entries) == 2
    assert all(e.digest for e in groups[0].entries)


def test_rotated_copy_found_as_duplicate(tmp_path):
    from dubletten.scanner_local import compute_local_digests, scan_local
    data = make_image((90, 200, 60))
    (tmp_path / "original.png").write_bytes(data)
    (tmp_path / "rotated.png").write_bytes(make_image((90, 200, 60), rotate=270))
    (tmp_path / "thumb.png").write_bytes(scaled_copy(data, (40, 30)))
    (tmp_path / "anders.png").write_bytes(make_image((5, 5, 5)))

    entries = scan_local([str(tmp_path)], log=lambda *a: None)
    compute_local_digests(entries, log=lambda *a: None)
    for e in entries:
        e.phashes = dhash_variants_bytes(open(e.ident, "rb").read())

    groups = build_groups(entries, log=lambda *a: None)
    assert len(groups) == 1
    paths = {os.path.basename(e.path) for e in groups[0].entries}
    assert paths == {"original.png", "rotated.png", "thumb.png"}


def test_mismatched_content_not_grouped(tmp_path):
    a = entry(path="/a.jpg", digest="aa" * 32)
    b = entry(path="/b.jpg", digest="bb" * 32)
    groups = build_groups([a, b], log=lambda *a: None)
    assert groups == []


def test_video_category_and_filter(tmp_path):
    (tmp_path / "film.mp4").write_bytes(b"v" * 500)
    (tmp_path / "lied.mp3").write_bytes(b"a" * 500)
    (tmp_path / "brief.pdf").write_bytes(b"d" * 500)

    from dubletten.scanner_local import scan_local
    entries = scan_local([str(tmp_path)], log=lambda *a: None,
                         categories=frozenset({"video"}))
    assert [e.category for e in entries] == ["video"]
    assert entries[0].path.endswith("film.mp4")

    all_media = scan_local([str(tmp_path)], log=lambda *a: None,
                           categories=frozenset({"video", "audio", "doc"}))
    assert {e.category for e in all_media} == {"video", "audio", "doc"}


def test_quick_search_skips_visual_compare(tmp_path):
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "kopie.png").write_bytes(data)
    (tmp_path / "gedreht.png").write_bytes(make_image((90, 200, 60), rotate=90))

    from dubletten.app import ScanOptions, ScanSession
    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=False),
        log=lambda *a: None,
    )
    groups = session.run()
    assert len(groups) == 1
    paths = {os.path.basename(e.path) for e in groups[0].entries}
    assert paths == {"a.png", "kopie.png"}
    assert all(e.phashes is None for e in groups[0].entries)
    assert all(e.digest for e in groups[0].entries)


def test_visual_mode_filters_exact_only_groups(tmp_path):
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "kopie.png").write_bytes(data)

    from dubletten.app import ScanOptions, ScanSession
    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=True,
                    mode="visual"),
        log=lambda *a: None,
    )
    assert session.run() == []

    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=True,
                    mode="both"),
        log=lambda *a: None,
    )
    groups = session.run()
    assert len(groups) == 1
    assert {os.path.basename(e.path) for e in groups[0].entries} == \
        {"a.png", "kopie.png"}


def test_visual_mode_keeps_groups_with_visual_matches(tmp_path):
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "kopie.png").write_bytes(data)
    (tmp_path / "gedreht.png").write_bytes(make_image((90, 200, 60), rotate=90))

    from dubletten.app import ScanOptions, ScanSession
    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=True,
                    mode="visual"),
        log=lambda *a: None,
    )
    groups = session.run()
    assert len(groups) == 1
    paths = {os.path.basename(e.path) for e in groups[0].entries}
    assert "gedreht.png" in paths


def test_both_mode_keeps_exact_and_visual_groups(tmp_path):
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "kopie.png").write_bytes(data)
    (tmp_path / "gedreht.png").write_bytes(make_image((90, 200, 60), rotate=90))

    from dubletten.app import ScanOptions, ScanSession
    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=True,
                    mode="both"),
        log=lambda *a: None,
    )
    groups = session.run()
    assert len(groups) == 1
    paths = {os.path.basename(e.path) for e in groups[0].entries}
    assert paths == {"a.png", "kopie.png", "gedreht.png"}


def test_exact_mode_skips_phashes(tmp_path):
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "gedreht.png").write_bytes(make_image((90, 200, 60), rotate=90))

    from dubletten.app import ScanOptions, ScanSession
    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=True,
                    mode="exact"),
        log=lambda *a: None,
    )
    groups = session.run()
    assert groups == []
    from dubletten.scanner_local import scan_local
    entries = scan_local([str(tmp_path)], log=lambda *a: None)
    assert all(e.phashes is None for e in entries)


def test_exact_mode_ignores_cached_phashes(tmp_path):
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "gedreht.png").write_bytes(make_image((90, 200, 60), rotate=90))

    from dubletten.app import ScanOptions, ScanSession
    ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=True,
                    mode="both"),
        log=lambda *a: None,
    ).run()

    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)],
                    include_categories=frozenset({"image"}),
                    visual_compare=False,
                    mode="exact"),
        log=lambda *a: None,
    )
    assert session.run() == []


def test_session_stop_returns_partial_groups(tmp_path, monkeypatch):
    from dubletten import app as app_module
    monkeypatch.setattr(app_module, "HASH_WORKERS", 1)
    data = make_image((90, 200, 60))
    (tmp_path / "a.png").write_bytes(data)
    (tmp_path / "kopie.png").write_bytes(data)
    (tmp_path / "z.png").write_bytes(make_image((10, 10, 10)))

    from dubletten.app import ScanOptions, ScanSession
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        return calls["n"] > 5

    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)], include_categories=frozenset({"image"})),
        log=lambda *a: None,
        should_stop=stop,
    )
    groups = session.run()
    assert session.cancelled
    assert len(groups) == 1
    paths = {os.path.basename(e.path) for e in groups[0].entries}
    assert paths == {"a.png", "kopie.png"}


def test_session_stop_during_listing_returns_empty(tmp_path):
    (tmp_path / "a.png").write_bytes(make_image((90, 200, 60)))
    (tmp_path / "b.png").write_bytes(make_image((90, 200, 60)))

    from dubletten.app import ScanOptions, ScanSession
    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)], include_categories=frozenset({"image"})),
        log=lambda *a: None,
        should_stop=lambda: True,
    )
    groups = session.run()
    assert session.cancelled
    assert groups == []


def test_visual_match_requires_thumbnail_agreement():
    phashes = (0b1011001110,) * 4
    same_thumb = bytes(576)
    other_thumb = bytes([180]) * 576
    a = entry(path="/a.jpg", digest=None, algo=None, phashes=phashes,
              extra={"thumb": same_thumb})
    b = entry(path="/b.jpg", digest=None, algo=None, phashes=phashes,
              extra={"thumb": other_thumb})

    from dubletten.grouping import build_groups
    assert build_groups([a, b], log=lambda *arg: None) == []

    b.extra["thumb"] = same_thumb
    groups = build_groups([a, b], log=lambda *arg: None)
    assert len(groups) == 1


def test_visual_match_requires_color_agreement():
    import io
    from PIL import Image
    from dubletten.hashing import color_hist
    phashes = (0b1011001110,) * 4
    same_thumb = bytes(576)

    red = Image.new("RGB", (100, 100), (200, 30, 30))
    blue = Image.new("RGB", (100, 100), (30, 30, 200))
    hist_red = color_hist(red)
    hist_blue = color_hist(blue)
    assert hist_red != hist_blue

    a = entry(path="/a.jpg", digest=None, algo=None, phashes=phashes,
              extra={"thumb": same_thumb, "chist": hist_red})
    b = entry(path="/b.jpg", digest=None, algo=None, phashes=phashes,
              extra={"thumb": same_thumb, "chist": hist_blue})

    from dubletten.grouping import build_groups
    assert build_groups([a, b], log=lambda *arg: None) == []

    b.extra["chist"] = hist_red
    groups = build_groups([a, b], log=lambda *arg: None)
    assert len(groups) == 1


def test_color_hist_rotation_invariant():
    import io
    from PIL import Image
    from dubletten.hashing import color_hist, hist_similarity
    original = Image.open(io.BytesIO(make_image((90, 200, 60))))
    rotated = original.rotate(90, expand=True)
    similarity = hist_similarity(color_hist(original), color_hist(rotated))
    assert similarity > 0.95


def test_thumbnail_rotation_invariance():
    import io
    from PIL import Image
    from dubletten.hashing import small_thumb, thumb_distance, thumb_variants
    original = Image.open(io.BytesIO(make_image((90, 200, 60))))
    rotated = original.rotate(90, expand=True)
    t1 = small_thumb(original)
    t2 = small_thumb(rotated)
    best = min(thumb_distance(v, t1) for v in thumb_variants(t2))
    assert best < 5

    unrelated = Image.open(io.BytesIO(make_image((5, 5, 5))))
    t3 = small_thumb(unrelated)
    worst = min(thumb_distance(v, t1) for v in thumb_variants(t3))
    assert worst > 20


def test_reframed_shot_is_not_a_duplicate_but_copies_are():
    import io
    from PIL import Image, ImageFilter
    from dubletten.grouping import build_groups
    from dubletten.hashing import color_hist, dhash_variants, small_thumb

    W, H = 400, 300
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        for x in range(W):
            px[x, y] = (180 + x // 4, 170 + y // 5, 160)
    for cx, cy, r in [(130, 150, 15), (260, 100, 10)]:
        for y in range(max(0, cy - r), min(H, cy + r)):
            for x in range(max(0, cx - r), min(W, cx + r)):
                if (x - cx) ** 2 + (y - cy) ** 2 < r * r:
                    px[x, y] = (40, 35, 30)
    img = img.filter(ImageFilter.GaussianBlur(1))

    def mk(path, im):
        return entry(path=path, digest=None, algo=None,
                     phashes=dhash_variants(im),
                     extra={"thumb": small_thumb(im), "chist": color_hist(im)})

    resized_copy = img.resize((W // 2, H // 2)).resize((W, H))
    reframed = img.crop((40, 30, W - 40, H - 30)).resize((W, H))

    a = mk("/a.jpg", img)
    copy = mk("/copy.jpg", resized_copy)
    other = mk("/other.jpg", reframed)

    groups = build_groups([a, copy, other], log=lambda *arg: None)
    assert len(groups) == 1
    assert {e.path for e in groups[0].entries} == {"/a.jpg", "/copy.jpg"}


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
