import base64
import io

import mutagen
import pytest
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3
from mutagen.mp4 import MP4
from PIL import Image

from music import audio, formats, tags
from music.titles import Meta

META = Meta(title="Alors On Danse", artist="Stromae", album="Cheese")


def image_bytes(w: int, h: int, fmt: str = "JPEG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(buf, fmt)
    return buf.getvalue()


def test_prepare_cover_square_crop():
    out = tags.prepare_cover(image_bytes(1280, 720), square=True)
    img = Image.open(io.BytesIO(out))
    assert img.format == "JPEG"
    assert img.size == (720, 720)


def test_prepare_cover_keeps_ratio_when_not_square():
    img = Image.open(io.BytesIO(tags.prepare_cover(image_bytes(1280, 720), square=False)))
    assert img.size == (1200, 675)  # ratio conservé, plafonné à 1200 px


def test_prepare_cover_downscales_large_images():
    img = Image.open(io.BytesIO(tags.prepare_cover(image_bytes(3000, 3000), square=True)))
    assert img.size == (1200, 1200)


def test_prepare_cover_accepts_webp():
    assert tags.prepare_cover(image_bytes(640, 360, "WEBP"), square=True)


def test_prepare_cover_invalid_bytes():
    assert tags.prepare_cover(b"not an image", square=True) is None
    assert tags.prepare_cover(b"", square=True) is None


@pytest.fixture(params=list(formats.FORMATS))
def encoded(request, opus_source, tmp_path):
    fmt = request.param
    dst = tmp_path / f"t.{formats.FORMATS[fmt].ext}"
    audio.export(opus_source, dst, audio.ExportSpec(0, 3, fmt, formats.FORMATS[fmt].default))
    return fmt, dst


def read_back(fmt, path):
    """(titre, artiste, album, pochette présente) relus avec mutagen ; "" si absent."""
    if fmt in ("mp3", "wav"):
        id3 = ID3(path) if fmt == "mp3" else mutagen.File(path).tags
        get = lambda k: str(id3[k]) if k in id3 else ""
        return (get("TIT2"), get("TPE1"), get("TALB"), bool(id3.getall("APIC")))
    if fmt == "m4a":
        t = MP4(path).tags
        get = lambda k: t[k][0] if k in t else ""
        return (get("\xa9nam"), get("\xa9ART"), get("\xa9alb"), bool(t.get("covr")))
    f = mutagen.File(path)
    get = lambda k: f[k][0] if k in f else ""
    if fmt == "flac":
        return (get("title"), get("artist"), get("album"), bool(f.pictures))
    pics = f.get("metadata_block_picture", [])
    has = bool(pics) and Picture(base64.b64decode(pics[0])).mime == "image/jpeg"
    return (get("title"), get("artist"), get("album"), has)


def test_write_tags_roundtrip_every_format(encoded):
    fmt, path = encoded
    cover = tags.prepare_cover(image_bytes(1280, 720), square=True)
    tags.write_tags(path, fmt, META, cover)
    assert read_back(fmt, path) == ("Alors On Danse", "Stromae", "Cheese", True)
    # Le fichier reste lisible après l'écriture des tags.
    assert audio.probe(path).duration == pytest.approx(3.0, abs=0.1)


def test_write_tags_without_cover_or_album(encoded):
    fmt, path = encoded
    tags.write_tags(path, fmt, Meta(title="T", artist="A"), None)
    assert read_back(fmt, path) == ("T", "A", "", False)


def test_write_tags_replaces_previous_tags(encoded):
    fmt, path = encoded
    tags.write_tags(path, fmt, META, None)
    tags.write_tags(path, fmt, Meta(title="New", artist="A"), None)
    assert read_back(fmt, path) == ("New", "A", "", False)
