import asyncio
import threading

from music.jobs import JobStore


async def test_subscriber_gets_snapshot_then_events_from_threads():
    store = JobStore()
    job = store.create("track")
    job.publish({"type": "progress", "value": 0.1})

    received = []

    async def consume():
        async for event in store.subscribe(job.id):
            received.append(event)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.01)

    def worker():
        job.publish({"type": "progress", "value": 0.5})
        job.publish({"type": "ready"}, final=True)

    threading.Thread(target=worker).start()
    await asyncio.wait_for(task, 2)
    assert received[0] == {"type": "progress", "value": 0.1}
    assert received[-1] == {"type": "ready"}


async def test_late_subscriber_to_finished_job_gets_final_event():
    store = JobStore()
    job = store.create("export")
    job.publish({"type": "error", "message": "x"}, final=True)
    events = [e async for e in store.subscribe(job.id)]
    assert events == [{"type": "error", "message": "x"}]


def test_get_unknown_returns_none():
    assert JobStore().get("nope") is None
