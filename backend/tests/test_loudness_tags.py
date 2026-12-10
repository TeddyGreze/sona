import re

import mutagen
from mutagen.id3 import ID3
from mutagen.mp4 import MP4

from music import tags
from music.loudness import Measure

from .test_tags import encoded  # noqa: F401 (fixture paramétrée sur les 6 formats)

ITUNNORM = re.compile(r"^( [0-9A-F]{8}){10}$")
M = Measure(integrated=-14.0, true_peak=-1.0, lra=5.0, threshold=-24.0, offset=0.0)


def test_loudness_tags_every_format(encoded):
    fmt, path = encoded
    written = tags.write_loudness(path, fmt, M)
    if fmt == "wav":
        assert written is False
        return
    assert written is True
    if fmt == "mp3":
        t = ID3(path)
        assert str(t["TXXX:REPLAYGAIN_TRACK_GAIN"]) == "-4.00 dB"
        assert str(t["TXXX:REPLAYGAIN_TRACK_PEAK"]) == "0.891251"
        comm = t.getall("COMM:iTunNORM:eng")[0]
        assert comm.desc == "iTunNORM" and comm.lang == "eng" and ITUNNORM.match(comm.text[0])
    elif fmt == "m4a":
        t = MP4(path).tags
        norm = bytes(t["----:com.apple.iTunes:iTunNORM"][0]).decode()
        assert ITUNNORM.match(norm)
        assert bytes(t["----:com.apple.iTunes:replaygain_track_gain"][0]).decode() == "-4.00 dB"
    elif fmt == "opus":
        f = mutagen.File(path)
        assert f["R128_TRACK_GAIN"] == ["-2304"]  # (-23 - -14) × 256
        assert "REPLAYGAIN_TRACK_GAIN" not in f
    else:
        f = mutagen.File(path)
        assert f["REPLAYGAIN_TRACK_GAIN"] == ["-4.00 dB"] and f["REPLAYGAIN_TRACK_PEAK"] == ["0.891251"]


def test_loudness_tags_survive_and_replace(encoded):
    fmt, path = encoded
    if fmt == "wav":
        return
    tags.write_loudness(path, fmt, M)
    tags.write_tags(path, fmt, tags.Meta(title="T", artist="A"), None)  # réécriture des tags classiques
    tags.write_loudness(path, fmt, Measure(-20.0, -3.0, 5.0, -30.0, 0.0))
    if fmt == "mp3":
        t = ID3(path)
        assert str(t["TXXX:REPLAYGAIN_TRACK_GAIN"]) == "+2.00 dB" and len(t.getall("COMM:iTunNORM:eng")) == 1
    elif fmt == "opus":
        assert mutagen.File(path)["R128_TRACK_GAIN"] == ["-768"]  # (-23 - -20) × 256
