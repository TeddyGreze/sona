import threading
import time

import pytest

from music import audio
from music.cancel import CancelToken, Cancelled


def test_cancel_kills_running_ffmpeg():
    token = CancelToken()
    # -re : lecture en temps réel, la commande durerait 30 s sans annulation
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-f", "lavfi", "-i", "sine=d=30", "-f", "null", "-"]
    outcome = {}

    def worker():
        try:
            audio._run(args, timeout=60, token=token)
            outcome["result"] = "finished"
        except Cancelled:
            outcome["result"] = "cancelled"

    t = threading.Thread(target=worker)
    started = time.monotonic()
    t.start()
    time.sleep(0.5)
    token.cancel()
    t.join(5)
    assert not t.is_alive()
    assert outcome["result"] == "cancelled"
    assert time.monotonic() - started < 4


def test_export_with_cancelled_token_raises_and_leaves_no_file(opus_source, tmp_path):
    token = CancelToken()
    token.cancel()
    dst = tmp_path / "x.mp3"
    with pytest.raises(Cancelled):
        audio.export(opus_source, dst, audio.ExportSpec(0, 10, "mp3", "192"), token=token)
    assert not dst.exists()


def test_wait_slot_gives_up_when_cancelled():
    sem = threading.BoundedSemaphore(1)
    sem.acquire()
    token = CancelToken()
    threading.Timer(0.3, token.cancel).start()
    with pytest.raises(Cancelled):
        token.wait_slot(sem, poll=0.05)


def test_wait_slot_acquires_when_free():
    sem = threading.BoundedSemaphore(1)
    token = CancelToken()
    token.wait_slot(sem)
    assert not sem.acquire(blocking=False)
