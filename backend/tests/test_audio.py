import pytest

from music import audio, formats
from music.validation import InvalidInput

from .conftest import decode_pcm, rms


def test_probe_reads_duration_and_codec(opus_source):
    p = audio.probe(opus_source)
    assert p.codec == "opus"
    assert p.duration == pytest.approx(12.0, abs=0.1)
    assert p.sample_rate == 48000


def test_peaks_have_requested_length_and_show_silence(opus_source):
    peaks = audio.compute_peaks(opus_source, buckets=1200)
    assert len(peaks) == 1200
    assert all(0.0 <= v <= 1.0 for v in peaks)
    # 2 s de silence sur 12 s → les 1/6 premiers buckets sont quasi nuls
    assert max(peaks[:150]) < 0.02
    # sinus lavfi = amplitude 1/8 : on vérifie un niveau stable, pas une valeur absolue
    assert min(peaks[300:1100]) > 0.5 * max(peaks)


def test_detect_silence_at_start(opus_source):
    silences = audio.detect_silences(opus_source)
    assert silences, "le silence initial doit être détecté"
    start, end = silences[0]
    assert start == pytest.approx(0.0, abs=0.05)
    assert end == pytest.approx(2.0, abs=0.15)


def test_export_mp3_trimmed_duration(opus_source, tmp_path):
    dst = tmp_path / "out.mp3"
    progress = []
    audio.export(
        opus_source, dst,
        audio.ExportSpec(start=3.0, end=8.0, fmt="mp3", quality="192"),
        on_progress=progress.append,
    )
    p = audio.probe(dst)
    assert p.codec == "mp3"
    assert p.duration == pytest.approx(5.0, abs=0.06)
    assert progress and progress[-1] == pytest.approx(1.0)


def test_export_fade_in_starts_quiet(opus_source, tmp_path):
    dst = tmp_path / "fade.wav"
    audio.export(opus_source, dst, audio.ExportSpec(start=2.5, end=8.0, fade_in=1.0, fmt="wav", quality="lossless"))
    pcm = decode_pcm(dst)
    first_100ms = pcm[:800]
    steady = pcm[8000 * 2: 8000 * 3]
    assert rms(first_100ms) < 0.15 * rms(steady)


def test_export_fade_out_ends_quiet(opus_source, tmp_path):
    dst = tmp_path / "fadeout.flac"
    audio.export(opus_source, dst, audio.ExportSpec(start=3.0, end=9.0, fade_out=1.5, fmt="flac", quality="lossless"))
    pcm = decode_pcm(dst)
    assert rms(pcm[-400:]) < 0.1 * rms(pcm[8000: 8000 * 2])


@pytest.mark.parametrize(
    "fmt,quality,codec",
    [
        ("mp3", "320", "mp3"),
        ("mp3", "v0", "mp3"),
        ("m4a", "256", "aac"),
        ("opus", "128", "opus"),
        ("ogg", "q6", "vorbis"),
        ("flac", "lossless", "flac"),
        ("wav", "lossless", "pcm_s16le"),
    ],
)
def test_every_format_encodes(opus_source, tmp_path, fmt, quality, codec):
    dst = tmp_path / f"out.{formats.FORMATS[fmt].ext}"
    audio.export(opus_source, dst, audio.ExportSpec(start=0, end=12.0, fmt=fmt, quality=quality))
    assert audio.probe(dst).codec == codec


def test_original_copies_stream_without_reencoding(opus_source, tmp_path):
    dst = tmp_path / "copy.opus"
    audio.export(opus_source, dst, audio.ExportSpec(start=0, end=12.0, fmt="opus", quality="original"))
    p = audio.probe(dst)
    assert p.codec == "opus"
    assert p.duration == pytest.approx(12.0, abs=0.1)


def test_original_aac_into_m4a(aac_source, tmp_path):
    dst = tmp_path / "copy.m4a"
    audio.export(aac_source, dst, audio.ExportSpec(start=1.0, end=6.0, fmt="m4a", quality="original"))
    assert audio.probe(dst).duration == pytest.approx(5.0, abs=0.1)


def test_original_with_fades_is_refused(opus_source, tmp_path):
    with pytest.raises(InvalidInput):
        audio.export(
            opus_source, tmp_path / "x.opus",
            audio.ExportSpec(start=0, end=5, fade_in=1, fmt="opus", quality="original"),
        )


def test_unknown_quality_refused(opus_source, tmp_path):
    with pytest.raises(InvalidInput):
        audio.export(opus_source, tmp_path / "x.mp3", audio.ExportSpec(start=0, end=5, fmt="mp3", quality="999"))


def test_quality_options_offer_original_only_when_codec_matches():
    assert "original" in [q.id for q in formats.quality_options("opus", "opus")]
    assert "original" in [q.id for q in formats.quality_options("m4a", "aac")]
    assert "original" not in [q.id for q in formats.quality_options("mp3", "opus")]
    assert "original" not in [q.id for q in formats.quality_options("m4a", "opus")]


def test_lossless_formats_carry_honest_note_for_lossy_source():
    assert "aucun gain" in formats.format_note("flac", "opus")
    assert formats.format_note("mp3", "opus") == ""


def test_ensure_audio_only_strips_video(tmp_path):
    import subprocess

    src = tmp_path / "source.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:d=3",
         "-f", "lavfi", "-i", "sine=f=440:r=44100:d=3",
         "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)],
        check=True,
    )
    out = audio.ensure_audio_only(src)
    assert out != src and out.suffix == ".m4a"
    assert not audio.has_video(out)
    assert audio.probe(out).codec == "aac"


def test_ensure_audio_only_keeps_pure_audio(opus_source):
    assert audio.ensure_audio_only(opus_source) == opus_source


def test_peaks_rate_bounds_memory_for_long_tracks():
    assert audio.peaks_rate(240) == 8000
    # 4 h de mix : le PCM décodé doit rester sous ~16 Mo (8 M échantillons de 2 octets)
    assert audio.peaks_rate(4 * 3600) * 4 * 3600 <= 8_000_000
    assert audio.peaks_rate(4 * 3600) >= 400
    assert audio.peaks_rate(0) == 8000


def test_fingerprint_of_selection(opus_source):
    fp, used = audio.fingerprint(opus_source, start=2.0, end=12.0)
    assert fp and fp.strip() == fp and len(fp) > 10
    assert used == pytest.approx(10.0)


def test_fingerprint_caps_length(opus_source):
    _, used = audio.fingerprint(opus_source, start=0, end=12.0, max_length=5)
    assert used == 5


@pytest.mark.parametrize("fixture,fmt", [("opus_source", "opus"), ("aac_source", "m4a")])
def test_trimmed_original_copy_really_decodes(request, tmp_path, fixture, fmt):
    """Régression : une copie de flux découpée (« Original ») annonçait la bonne durée mais ne contenait aucun audio lisible."""
    src = request.getfixturevalue(fixture)
    dst = tmp_path / f"cut.{formats.FORMATS[fmt].ext}"
    audio.export(src, dst, audio.ExportSpec(start=2.5, end=11.5, fmt=fmt, quality="original"))
    pcm = decode_pcm(dst)
    assert len(pcm) / 8000 == pytest.approx(9.0, abs=0.15)
    assert rms(pcm) > 1000  # du sinus, pas du silence


def test_hires_peaks_100_per_second(opus_source, tmp_path):
    data = audio.compute_hires_peaks(opus_source, duration=12.0)
    assert isinstance(data, bytes)
    assert len(data) == pytest.approx(1200, abs=3)  # 100 valeurs par seconde, 1 octet chacune
    assert max(data[:180]) < 10          # 2 s de silence au début
    assert min(data[300:1100]) > 20      # sinus ensuite
