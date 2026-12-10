import pytest

from music.validation import InvalidInput, normalize_url, sanitize_filename, validate_range


class TestNormalizeUrl:
    def test_adds_https_scheme_and_strips_spaces(self):
        assert normalize_url(" youtu.be/abc ") == "https://youtu.be/abc"

    def test_keeps_valid_https_url(self):
        url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123"
        assert normalize_url(url) == url

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "file:///c:/x",
            "ftp://example.com/a.mp3",
            "javascript:alert(1)",
            "http://127.0.0.1/",
            "http://localhost:8765/api",
            "http://192.168.1.2/",
            "http://10.0.0.1/a",
            "http://[::1]/",
            "https://169.254.169.254/latest",
            "not a url at all",
        ],
    )
    def test_rejects_unsafe_or_invalid(self, raw):
        with pytest.raises(InvalidInput):
            normalize_url(raw)

    def test_rejects_overlong_url(self):
        with pytest.raises(InvalidInput):
            normalize_url("https://example.com/" + "a" * 5000)


class TestSanitizeFilename:
    def test_removes_windows_forbidden_characters(self):
        name = sanitize_filename('AC/DC: "Back"?')
        assert not any(c in name for c in '<>:"/\\|?*')
        assert "AC" in name and "Back" in name

    def test_never_empty(self):
        assert sanitize_filename("???") == "audio"
        assert sanitize_filename("   ") == "audio"

    def test_reserved_device_names(self):
        assert sanitize_filename("CON").upper() != "CON"
        assert sanitize_filename("nul").upper() != "NUL"

    def test_length_capped(self):
        assert len(sanitize_filename("x" * 400)) <= 150

    def test_keeps_unicode(self):
        assert sanitize_filename("Stromae – Papaoutai") == "Stromae – Papaoutai"

    def test_strips_trailing_dots_and_controls(self):
        assert sanitize_filename("song...\x00\n") == "song"


class TestValidateRange:
    def test_valid(self):
        assert validate_range(1.5, 99.0, 100) == (1.5, 99.0)

    def test_end_before_start(self):
        with pytest.raises(InvalidInput):
            validate_range(10, 5, 100)

    def test_end_beyond_duration(self):
        with pytest.raises(InvalidInput):
            validate_range(0, 999, 100)

    def test_tiny_overshoot_is_clamped(self):
        # Les lecteurs arrondissent : 100.04 sur une durée de 100 est toléré.
        assert validate_range(0, 100.04, 100) == (0, 100)

    def test_negative_start(self):
        with pytest.raises(InvalidInput):
            validate_range(-1, 5, 100)

    def test_too_short_selection(self):
        with pytest.raises(InvalidInput):
            validate_range(5, 5.05, 100)

    def test_nan(self):
        with pytest.raises(InvalidInput):
            validate_range(float("nan"), 5, 100)


class TestInvisibleCharacters:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("Hit‮gpj.exe", "Hitgpj.exe"),        # inversion droite-à-gauche (usurpation d'extension)
            ("A⁦B⁩C", "ABC"),                   # isolats bidirectionnels
            ("Ti​tre‍", "Titre"),               # espaces et liants de largeur nulle
            ("﻿Song", "Song"),                       # BOM
            ("Stromae – Papaoutai", "Stromae – Papaoutai"),  # lettres et ponctuation normales intactes
            ("Beyoncé · 日本語", "Beyoncé · 日本語"),
        ],
    )
    def test_strips_format_and_control_characters(self, raw, expected):
        assert sanitize_filename(raw) == expected
