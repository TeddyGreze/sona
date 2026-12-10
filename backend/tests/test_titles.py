import pytest

from music.titles import Meta, clean_title, suggest_meta


def meta(**info) -> Meta:
    return suggest_meta(info)


def test_artist_dash_title_with_vevo_uploader():
    m = meta(title="Daft Punk - One More Time (Official Video)", uploader="DaftPunkVEVO")
    assert (m.artist, m.title) == ("Daft Punk", "One More Time")


def test_french_clip_officiel_and_4k():
    m = meta(title="Stromae - Alors On Danse [Clip Officiel] 4K", uploader="stromaeVEVO")
    assert (m.artist, m.title) == ("Stromae", "Alors On Danse")


def test_topic_channel_gives_artist():
    m = meta(title="Hello", uploader="Adele - Topic", channel="Adele - Topic")
    assert (m.artist, m.title) == ("Adele", "Hello")


def test_ytdlp_music_fields_take_priority():
    m = meta(
        title="Random upload title (Official Video)",
        track="Bohemian Rhapsody",
        artist="Queen",
        album="A Night at the Opera",
        uploader="Some channel",
    )
    assert (m.artist, m.title, m.album) == ("Queen", "Bohemian Rhapsody", "A Night at the Opera")


def test_multiple_artists_field_uses_first_list_format():
    m = meta(title="x", track="Song", artists=["A", "B"])
    assert m.artist == "A, B"


def test_feat_is_kept():
    assert clean_title("Song (feat. X) [Official Music Video]") == "Song (feat. X)"


def test_lyrics_after_pipe_removed():
    assert clean_title("Title | Lyrics") == "Title"


def test_remastered_kept():
    assert clean_title("Song (Remastered 2011)") == "Song (Remastered 2011)"


@pytest.mark.parametrize(
    "raw",
    [
        "Song (Official Audio)",
        "Song [Official Lyric Video]",
        "Song (Lyrics)",
        "Song (Visualizer)",
        "Song [HD]",
        "Song (Official HD Video)",
        "Song (Clip officiel)",
        "Song (Vidéo officielle)",
        "Song (Audio officiel)",
        "Song 【MV】",
        "Song (Official Music Video) | Universal",
    ],
)
def test_noise_suffixes_removed(raw):
    assert clean_title(raw) == "Song"


def test_quoted_title_unwrapped():
    m = meta(title='Artist - "Song Name"', uploader="Artist")
    assert m.title == "Song Name"


def test_soundcloud_style_no_dash():
    m = meta(title="Night Drive", uploader="Some Producer")
    assert (m.artist, m.title) == ("Some Producer", "Night Drive")


def test_uploader_official_suffix_cleaned():
    m = meta(title="Track", uploader="Coldplay Official")
    assert m.artist == "Coldplay"


def test_empty_info():
    m = meta()
    assert m.title == "" and m.artist == ""
