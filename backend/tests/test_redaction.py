import tempfile
from pathlib import Path

import pytest

from music import audio, events


def test_redact_strips_url_parameters():
    assert events.redact("échec https://youtu.be/x?si=SECRET&t=3#frag fin") == "échec https://youtu.be/x fin"


def test_redact_masks_home_and_temp_paths():
    home = str(Path.home())
    text = events.redact(f"Error opening {home}\\Music\\a.mp3 and {tempfile.gettempdir()}\\music-cache\\x")
    assert home not in text and "~" in text and "<temp>" in text


def test_redact_masks_any_windows_profile_path():
    assert events.redact(r"C:\Users\quelquun\AppData\x") == r"C:\Users\…\AppData\x"


def test_recent_errors_are_stored_redacted():
    log = events.RecentErrors()
    log.record("https://www.youtube.com/watch?v=abc&list=PL1&si=TOKEN", f"boom dans {Path.home()}")
    entry = log.list()[0]
    assert entry["context"] == "https://www.youtube.com/watch" and str(Path.home()) not in entry["message"]


def test_conversion_error_message_has_no_raw_ffmpeg_output(opus_source, tmp_path):
    dst = tmp_path / "dossier-inexistant" / "x.mp3"
    with pytest.raises(audio.AudioError) as info:
        audio.export(opus_source, dst, audio.ExportSpec(0, 5, "mp3", "192"))
    assert str(info.value) == "La conversion a échoué."
    assert info.value.detail and str(Path.home()) not in info.value.detail
