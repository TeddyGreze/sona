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


from music.lyrics import Lyrics

FULL = Meta(title="Thriller", artist="Michael Jackson", album="Thriller", year="1982", track=4, track_total=9,
            disc=1, genre="Pop", isrc="USSM19902989")
SYNCED = "[00:01.00] It's close to midnight\n[00:02.50] Something evil"
PLAIN = "It's close to midnight\nSomething evil"


def test_full_meta_and_lyrics_every_format(encoded):
    fmt, path = encoded
    tags.write_tags(path, fmt, FULL, None, Lyrics(plain=PLAIN, synced=SYNCED))
    f = mutagen.File(path)
    if fmt in ("mp3", "wav"):
        t = ID3(path) if fmt == "mp3" else f.tags
        assert (str(t["TDRC"]), str(t["TRCK"]), str(t["TPOS"]), str(t["TCON"]), str(t["TSRC"])) == ("1982", "4/9", "1", "Pop", "USSM19902989")
        uslt = t.getall("USLT")[0].text
        assert uslt == PLAIN and "[" not in uslt
        sylt = t.getall("SYLT")[0]
        assert sylt.format == 2 and sylt.text == [("It's close to midnight", 1000), ("Something evil", 2500)]
    elif fmt == "m4a":
        t = MP4(path).tags
        assert t["\xa9day"] == ["1982"] and t["trkn"] == [(4, 9)] and t["disk"] == [(1, 0)] and t["\xa9gen"] == ["Pop"]
        assert t["\xa9lyr"] == [PLAIN]
        assert "[" not in t["\xa9lyr"][0]  # Apple Music afficherait les horodatages en texte brut
    else:
        assert (f["date"][0], f["tracknumber"][0], f["tracktotal"][0], f["discnumber"][0], f["genre"][0], f["isrc"][0]) == (
            "1982", "4", "9", "1", "Pop", "USSM19902989")
        assert f["lyrics"][0].startswith("[00:01.00]")
        assert f["unsyncedlyrics"][0] == PLAIN


def test_plain_lyrics_only(encoded):
    fmt, path = encoded
    tags.write_tags(path, fmt, FULL, None, Lyrics(plain=PLAIN, synced=None))
    f = mutagen.File(path)
    if fmt in ("mp3", "wav"):
        t = ID3(path) if fmt == "mp3" else f.tags
        assert t.getall("USLT")[0].text == PLAIN and not t.getall("SYLT")
    elif fmt == "m4a":
        assert MP4(path).tags["\xa9lyr"] == [PLAIN]
    else:
        assert f["lyrics"][0] == PLAIN


def test_prepare_cover_ignores_decompression_bomb():
    buf = io.BytesIO()
    Image.new("1", (20000, 20000)).save(buf, "PNG", optimize=True)  # 47 ko, 400 Mpx
    assert len(buf.getvalue()) < 100_000
    assert tags.prepare_cover(buf.getvalue(), square=True) is None


def test_prepare_cover_ignores_oversized_but_valid_images():
    buf = io.BytesIO()
    Image.new("RGB", (8000, 6000)).save(buf, "JPEG", quality=10)  # 48 Mpx, au-delà du plafond de 40 Mpx
    assert tags.prepare_cover(buf.getvalue(), square=False) is None
