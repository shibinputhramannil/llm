import asyncio

import pytest
from fakeredis import FakeAsyncRedis
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.limits import Counter, Limiter, MemoryCounter, RedisCounter
from gateway.main import create_app
from gateway.speech import Audio


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Speech:
    async def transcribe(self, audio: bytes, content_type: str) -> str:
        return "ശരി"

    async def synthesize(self, text: str) -> Audio:
        return Audio(b"RIFF", "audio/wav")

    async def close(self) -> None: ...


@pytest.mark.parametrize("kind", ["memory", "redis"])
def test_refuses_until_the_next_window(kind: str) -> None:
    async def run() -> None:
        clock = Clock()
        redis = FakeAsyncRedis()
        counter: Counter = MemoryCounter(clock) if kind == "memory" else RedisCounter(redis)
        limiter = Limiter(counter, clock)
        waits = [await limiter.seconds_to_wait("a", 2, 60) for _ in range(3)]
        # The window that holds second 1000 ends at 1020.
        assert waits == [0, 0, 21]
        assert await limiter.seconds_to_wait("b", 2, 60) == 0
        clock.now = 1020
        assert await limiter.seconds_to_wait("a", 2, 60) == 0
        if kind == "redis":
            assert 0 < await redis.ttl("limit:a:16") <= 60

    asyncio.run(run())


def test_old_counts_are_forgotten() -> None:
    async def run() -> None:
        clock = Clock()
        counter = MemoryCounter(clock)
        await counter.add("a", 60)
        clock.now += 60
        await counter.add("b", 60)
        assert list(counter._counts) == ["b"]

    asyncio.run(run())


def test_still_limits_when_redis_is_down() -> None:
    async def run() -> None:
        redis = FakeAsyncRedis(connected=False)
        limiter = Limiter(RedisCounter(redis), Clock())
        assert [await limiter.seconds_to_wait("a", 1, 60) for _ in range(2)] == [0, 21]

    asyncio.run(run())


def test_one_user_gets_429_with_a_time_to_wait() -> None:
    client = TestClient(create_app(Settings(requests_per_minute=1), speech=Speech()))
    assert client.post("/speak", json={"text": "ശരി"}).status_code == 200
    refused = client.post("/speak", json={"text": "ശരി"})
    assert refused.status_code == 429
    assert 0 < int(refused.headers["Retry-After"]) <= 61
    assert refused.json()["detail"].startswith("Too many requests")
    assert client.get("/health").status_code == 200


def test_recordings_are_limited_for_everyone_together() -> None:
    app = create_app(Settings(recordings_per_day=1), speech=Speech())
    files = {"audio": ("recording", b"x", "audio/webm")}
    first = TestClient(app, client=("10.0.0.1", 1)).post("/transcribe", files=files)
    second = TestClient(app, client=("10.0.0.2", 1)).post("/transcribe", files=files)
    assert (first.status_code, second.status_code) == (200, 429)
    assert "used up" in second.json()["detail"]
