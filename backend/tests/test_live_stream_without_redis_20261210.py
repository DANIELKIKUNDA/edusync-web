"""Robot bulletins, 10/12/2026: with the real-time service (Redis) unreachable, the live stream failed at once and every
browser reconnected without pause — 184 000 reconnects in one run saturated the API. Now the stream answers calmly:
« retry in 30 s », then stays open and quiet for a while; the screen waits before retrying (frontend test)."""
import asyncio

from edusync.shared.infrastructure import realtime


def collect(gen_factory):
    async def run():
        return [chunk async for chunk in gen_factory()]
    return asyncio.run(run())


def test_school_stream_without_redis_asks_to_wait_instead_of_failing(monkeypatch):
    monkeypatch.setattr(realtime, "UNAVAILABLE_HOLD_SECONDS", 1)
    calls = {"n": 0}

    async def still_there():
        calls["n"] += 1
        return False
    chunks = collect(lambda: realtime.school_events("redis://127.0.0.1:1/0", "00000000-0000-0000-0000-000000000001", still_there))
    assert chunks and chunks[0].startswith(b"retry: 30000") and b"event: unavailable" in chunks[0]
    assert not any(b"event: ready" in c for c in chunks)
    assert calls["n"] >= 1   # it held the connection (checked the client) instead of closing at once


def test_inbox_stream_without_redis_asks_to_wait_too(monkeypatch):
    monkeypatch.setattr(realtime, "UNAVAILABLE_HOLD_SECONDS", 1)

    async def gone():
        return True
    chunks = collect(lambda: realtime.inbox_events("redis://127.0.0.1:1/0", "u", "s", gone))
    assert chunks and b"event: unavailable" in chunks[0]
