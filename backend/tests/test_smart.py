import pytest

from music.smart import build_suggestions


def kinds(suggestions):
    return [s.kind for s in suggestions]


def test_silence_trims_both_ends():
    s = build_suggestions(duration=200, silences=[(0, 2.4), (100, 101), (197.5, 200)])
    silence = next(x for x in s if x.kind == "silence")
    assert (silence.start, silence.end) == pytest.approx((2.4, 197.5))


def test_short_silences_ignored():
    assert build_suggestions(duration=200, silences=[(0, 0.1)]) == []


def test_sponsorblock_offtopic_intro_and_outro():
    s = build_suggestions(duration=240, offtopic=[(0.0, 35.2), (220.0, 240.0)])
    sb = next(x for x in s if x.kind == "sponsorblock")
    assert (sb.start, sb.end) == pytest.approx((35.2, 220.0))


def test_sponsorblock_middle_segment_ignored():
    assert build_suggestions(duration=240, offtopic=[(100, 120)]) == []


def test_sponsorblock_intro_only():
    s = build_suggestions(duration=240, offtopic=[(0.5, 30)])
    sb = next(x for x in s if x.kind == "sponsorblock")
    assert (sb.start, sb.end) == pytest.approx((30, 240))


def test_chapters_become_suggestions():
    chapters = [
        {"start_time": 0, "end_time": 20, "title": "Intro"},
        {"start_time": 20, "end_time": 200, "title": "Song"},
        {"start_time": 200, "end_time": 230, "title": "Outro"},
    ]
    s = build_suggestions(duration=230, chapters=chapters)
    labels = [x.label for x in s if x.kind == "chapter"]
    assert labels == ["Intro", "Song", "Outro"]
    music = next(x for x in s if x.kind == "music")
    assert (music.start, music.end) == (20, 200)


def test_sponsorblock_comes_first():
    s = build_suggestions(duration=240, silences=[(0, 3)], offtopic=[(0, 30)])
    assert kinds(s)[0] == "sponsorblock"
