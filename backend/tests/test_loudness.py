import math
import re

import pytest

from music import loudness

PASS1 = """[Parsed_loudnorm_0 @ 0000] 
{
	"input_i" : "-21.03",
	"input_tp" : "-8.97",
	"input_lra" : "0.00",
	"input_thresh" : "-31.03",
	"output_i" : "-14.01",
	"output_tp" : "-1.97",
	"output_lra" : "0.00",
	"output_thresh" : "-24.01",
	"normalization_type" : "dynamic",
	"target_offset" : "-0.01"
}
"""


def test_parse_loudnorm_json():
    m = loudness.parse_loudnorm(PASS1)
    assert (m.integrated, m.true_peak, m.lra, m.threshold, m.offset) == (-21.03, -8.97, 0.0, -31.03, -0.01)
    assert m.normalization_type == "dynamic"
    assert m.valid


@pytest.mark.parametrize("value", ["-inf", "inf", "nan", "-99.00"])
def test_invalid_measurements(value):
    m = loudness.parse_loudnorm(PASS1.replace('"-21.03"', f'"{value}"'))
    assert not m.valid


def test_parse_garbage_returns_none():
    assert loudness.parse_loudnorm("no json here") is None


def test_replaygain_reference_is_minus_18():
    assert loudness.replaygain_gain(-14.0) == pytest.approx(-4.0)
    assert loudness.format_gain(-4.0) == "-4.00 dB"
    assert loudness.format_gain(3.214) == "+3.21 dB"
    assert loudness.format_peak(-1.0) == "0.891251"


def test_r128_gain_uses_minus_23_reference_in_q78():
    # RFC 7845 : gain relatif à -23 LUFS, entier signé Q7.8 (gain × 256)
    assert loudness.r128_gain(-14.0) == -2304
    assert loudness.r128_gain(-23.0) == 0
    assert loudness.r128_gain(-30.5) == 1920
    assert loudness.r128_gain(400.0) == -32768  # borné à un int16


ITUNNORM = re.compile(r"^( [0-9A-F]{8}){10}$")


@pytest.mark.parametrize("gain", [-12.0, -4.0, 0.0, 3.5, 20.0])
def test_itunnorm_strict_format(gain):
    assert ITUNNORM.match(loudness.itunnorm(gain, -1.0))


def test_itunnorm_values():
    fields = loudness.itunnorm(0.0, 0.0).split()
    assert fields[0] == fields[1] == "000003E8"   # 1000 × 10^(0/10)
    assert fields[2] == fields[3] == "000009C4"   # 2500 × 10^(0/10)
    assert fields[6] == fields[7] == "00007FFF"   # crête pleine échelle, 16 bits
    louder = loudness.itunnorm(-6.0, -1.0).split()
    assert int(louder[0], 16) == round(1000 * 10 ** 0.6)


def test_measure_real_file(opus_source):
    m = loudness.measure(opus_source, start=2.5, length=8)
    assert m.valid and -30 < m.integrated < -10 and m.true_peak < 0


def test_measure_silence_is_invalid(opus_source):
    m = loudness.measure(opus_source, start=0, length=1.5)
    assert m is None or not m.valid


def test_lossy_formats_keep_true_peak_headroom():
    # Les encodeurs avec perte ajoutent un peu de crête : on vise plus bas pour finir sous -1 dBTP.
    assert loudness.true_peak_target("mp3") == -1.5 and loudness.true_peak_target("opus") == -1.5
    assert loudness.true_peak_target("flac") == -1.0 and loudness.true_peak_target("wav") == -1.0


def test_linear_gain_reaches_target_when_peaks_allow():
    gain, limited = loudness.linear_gain(loudness.Measure(-20.0, -9.0, 5, -30, 0), tp_target=-1.0)
    assert gain == pytest.approx(6.0) and limited is False


def test_linear_gain_is_capped_by_true_peak_instead_of_compressing():
    # -13 LUFS, crête -0,3 dBTP : -1 dB suffirait pour -14 LUFS, mais la crête impose -1,7 dB (cible -2 dBTP)
    gain, limited = loudness.linear_gain(loudness.Measure(-13.0, -0.3, 5, -23, 0), tp_target=-2.0)
    assert gain == pytest.approx(-1.7) and limited is True


def test_quiet_track_with_loud_peaks_stays_quieter():
    gain, limited = loudness.linear_gain(loudness.Measure(-24.0, -1.0, 15, -34, 0), tp_target=-1.0)
    assert gain == pytest.approx(0.0) and limited is True


def test_minimum_length_for_reliable_measure():
    assert loudness.MIN_MEASURE_S == 3.0
