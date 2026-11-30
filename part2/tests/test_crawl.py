import asyncio
import json
import sqlite3

import httpx
import pytest
from conftest import response

from peakfuel import db
from peakfuel.crawl import Crawler, Pacer, retry_seconds


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def time(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


@pytest.mark.parametrize("rollback", [False, True])
async def test_replay_final_received_attempt_before_budget_check(
    tmp_path, stores, keywords, rollback
) -> None:
    path = tmp_path / "replay.db"
    conn = db.connect(path)
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    for _ in range(2):
        attempt = db.begin_attempt(conn, 1, 1, "/v1/search")
        db.finish_attempt(conn, attempt, 503, b"unavailable", "http_503")
    final = db.begin_attempt(conn, 1, 1, "/v1/search")
    raw = json.dumps(response(total=8)).encode()
    db.finish_attempt(conn, final, 200, raw, None)
    conn.close()  # Crash boundary: body committed, normalization not committed.
    conn = db.connect(path)

    def no_network(request: httpx.Request) -> httpx.Response:
        raise AssertionError("replaying saved evidence must not dispatch a request")

    async with httpx.AsyncClient(transport=httpx.MockTransport(no_network)) as client:
        if rollback:
            conn.executescript("""CREATE TRIGGER reject_second
              BEFORE INSERT ON placements WHEN NEW.position=2
              BEGIN SELECT RAISE(ABORT,'normalization failure'); END;
            """)
            with pytest.raises(sqlite3.IntegrityError, match="normalization failure"):
                await Crawler(conn, "http://test", client=client).run()
            assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 0
            saved = conn.execute(
                "SELECT outcome,body FROM attempts WHERE id=?", (final,)
            ).fetchone()
            assert tuple(saved) == ("received", raw)
            assert conn.execute("SELECT attempt_id FROM pages").fetchone()[0] is None
            conn.execute("DROP TRIGGER reject_second")
            conn.close()
            conn = db.connect(path)
        await Crawler(conn, "http://test", client=client).run()
        await Crawler(conn, "http://test", client=client).run()
    assert db.status(conn)["coverage"] == {"complete": 1}
    assert db.page_budget(conn, 1, 1) == 3
    assert conn.execute("SELECT count(*) FROM placements").fetchone()[0] == 8
    assert conn.execute("SELECT attempt_id FROM pages").fetchone()[0] == final
    assert (
        conn.execute("SELECT outcome FROM attempts WHERE id=?", (final,)).fetchone()[0]
        == "accepted"
    )
    conn.close()


@pytest.mark.parametrize("invalid", ["soft_empty", "identity", "json"])
async def test_replay_final_received_body_rejects_invalid_evidence(
    tmp_path, stores, keywords, invalid
) -> None:
    conn = db.connect(tmp_path / "invalid-replay.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    for _ in range(2):
        attempt = db.begin_attempt(conn, 1, 1, "/v1/search")
        db.finish_attempt(conn, attempt, 503, b"unavailable", "http_503")
    body = response(total=0)
    if invalid == "soft_empty":
        del body["total"]
    else:
        body["store_id"] = "S03"
    raw = b"not json" if invalid == "json" else json.dumps(body).encode()
    final = db.begin_attempt(conn, 1, 1, "/v1/search")
    db.finish_attempt(conn, final, 200, raw, None)

    def no_network(request: httpx.Request) -> httpx.Response:
        raise AssertionError("exhausted budget must remain exhausted")

    async with httpx.AsyncClient(transport=httpx.MockTransport(no_network)) as client:
        await Crawler(conn, "http://test", client=client).run()
    error = "soft_empty" if invalid == "soft_empty" else "invalid_response"
    assert db.status(conn)["coverage"] == {"missing": 1}
    assert (
        conn.execute("SELECT reason FROM cells").fetchone()[0]
        == f"transient_exhausted:{error}"
    )
    assert conn.execute(
        "SELECT outcome,error,body FROM attempts WHERE id=?", (final,)
    ).fetchone()[:] == ("rejected", error, raw)
    assert db.page_budget(conn, 1, 1) == 3
    conn.close()


async def test_cooldown_extension_while_another_worker_sleeps() -> None:
    clock = Clock()
    sleeping = asyncio.Event()
    release = asyncio.Event()
    delays = []

    async def controlled_sleep(seconds: float) -> None:
        delays.append(seconds)
        if len(delays) == 1:
            sleeping.set()
            await release.wait()
        clock.now += seconds

    pacer = Pacer(10, clock.time, controlled_sleep)
    pacer.cooldown(2)
    waiter = asyncio.create_task(pacer.wait())
    try:
        await asyncio.wait_for(sleeping.wait(), timeout=1)
        clock.now = 1
        pacer.cooldown(5)  # A second worker extends the deadline to t=6.
        release.set()
        await asyncio.wait_for(waiter, timeout=1)
    finally:
        if not waiter.done():
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
    assert delays == [2, 3]
    assert clock.now == 6


async def test_pacing_and_shared_cooldown() -> None:
    clock = Clock()
    pacer = Pacer(2, clock.time, clock.sleep)
    await pacer.wait()
    await pacer.wait()
    assert clock.now == 0.5
    pacer.cooldown(3)
    await pacer.wait()
    assert clock.now == 3.5


async def test_crawl_exhaustion_resume_and_partial(tmp_path, stores, keywords) -> None:
    conn = db.connect(tmp_path / "crawl.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    clock = Clock()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["page"] == "2":
            return httpx.Response(502, json={"error": "upstream"})
        return httpx.Response(200, json=response())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        crawler = Crawler(
            conn, "http://test", client=client, pacer=Pacer(12, clock.time, clock.sleep)
        )
        await crawler.run()
        first = db.status(conn)
        await crawler.run()
    assert db.status(conn) == first
    assert first["coverage"] == {"partial": 1}
    assert first["attempts"] == 4
    assert (
        conn.execute("SELECT reason FROM cells").fetchone()[0]
        == "transient_exhausted:http_502"
    )
    assert conn.execute("SELECT first_screen,full_search FROM cells").fetchone()[:] == (
        1,
        0,
    )


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("soft", "missing"),
        ("empty", "genuine_empty"),
        ("recover", "soft_fail_resolved"),
        ("permanent", "missing"),
        ("timeout", "missing"),
    ],
)
async def test_outcomes_and_raw_attempts(
    tmp_path, stores, keywords, mode, expected
) -> None:
    conn = db.connect(tmp_path / "crawl.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    clock = Clock()
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if mode == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if mode == "permanent":
            return httpx.Response(400, json={"error": "bad_request"})
        body = response(total=8 if mode == "recover" and calls > 1 else 0)
        if mode == "soft" or (mode == "recover" and calls == 1):
            del body["total"]
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Crawler(
            conn, "http://test", client=client, pacer=Pacer(12, clock.time, clock.sleep)
        ).run()
    assert db.status(conn)["coverage"] == {expected: 1}
    assert db.status(conn)["attempts"] == {
        "empty": 1,
        "recover": 2,
        "permanent": 1,
    }.get(mode, 3)
    assert (
        conn.execute(
            "SELECT count(*) FROM attempts WHERE outcome='running'"
        ).fetchone()[0]
        == 0
    )
    if mode != "timeout":
        assert json.loads(
            conn.execute("SELECT body FROM attempts LIMIT 1").fetchone()[0]
        )


async def test_cancel_persists_attempt_and_resume_budget(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "crawl.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    entered = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        task = asyncio.create_task(Crawler(conn, "http://test", client=client).run())
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    db.resume(conn)
    assert db.page_budget(conn, 1, 1) == 1
    assert conn.execute("SELECT outcome FROM attempts").fetchone()[0] == "interrupted"


async def test_429_waits_globally_and_s10_timeout(tmp_path, keywords) -> None:
    conn = db.connect(tmp_path / "crawl.db")
    stores = [
        {"store_id": "S10", "name": "Baner", "city": "Pune", "lat": 18.5, "lng": 73.8}
    ]
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-01", "http://test")
    clock = Clock()
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(clock.now)
        assert request.extensions["timeout"]["read"] == 10
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        body = response(total=0)
        body["store_id"] = "S10"
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Crawler(
            conn, "http://test", client=client, pacer=Pacer(12, clock.time, clock.sleep)
        ).run()
    assert calls[1] - calls[0] >= 3
    assert db.status(conn)["coverage"] == {"genuine_empty": 1}


async def test_catalog_429_initialization_and_persisted_bootstrap(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "new.db")
    clock = Clock()
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        if request.url.path == "/v1/stores":
            return httpx.Response(200, json={"stores": stores[:1]})
        if request.url.path == "/v1/keywords":
            return httpx.Response(200, json={"keywords": keywords})
        return httpx.Response(200, json=response(total=0))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        crawler = Crawler(
            conn, "http://test", client=client, pacer=Pacer(10, clock.time, clock.sleep)
        )
        await crawler.run("2026-11-01", "2026-11-01")
        await crawler.run("2026-11-01", "2026-11-01")
    assert calls == 4
    assert db.status(conn)["coverage"] == {"genuine_empty": 1}


async def test_exhausted_interrupted_budget_dispatches_nothing(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "budget.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    for _ in range(3):
        db.begin_attempt(conn, 1, 1, "/v1/search")

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("exhausted page must never be dispatched")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Crawler(conn, "http://test", client=client).run()
    assert db.status(conn)["pages"] == {"exhausted": 1}
    assert db.page_budget(conn, 1, 1) == 3


async def test_catalog_validation_rejected_and_budget_persisted(tmp_path) -> None:
    conn = db.connect(tmp_path / "catalog.db")
    clock = Clock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"stores": [{"store_id": "S01"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        crawler = Crawler(
            conn, "http://test", client=client, pacer=Pacer(10, clock.time, clock.sleep)
        )
        for _ in range(2):
            with pytest.raises(RuntimeError, match="catalog"):
                await crawler.run("2026-11-01", "2026-11-01")
    assert db.status(conn)["attempts"] == 3
    assert (
        conn.execute(
            "SELECT count(*) FROM attempts WHERE error='invalid_catalog'"
        ).fetchone()[0]
        == 3
    )


async def test_cached_unvalidated_catalog_is_revalidated_after_crash(tmp_path) -> None:
    conn = db.connect(tmp_path / "cached.db")
    attempt = db.begin_attempt(conn, None, None, "/v1/stores")
    db.finish_attempt(conn, attempt, 200, b'{"stores": []}', None)
    clock = Clock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        crawler = Crawler(
            conn, "http://test", client=client, pacer=Pacer(10, clock.time, clock.sleep)
        )
        with pytest.raises(RuntimeError, match="catalog"):
            await crawler.run("2026-11-01", "2026-11-01")
    assert db.status(conn)["attempts"] == 3
    assert (
        conn.execute("SELECT error FROM attempts WHERE id=?", (attempt,)).fetchone()[0]
        == "invalid_catalog"
    )


async def test_global_limit_and_one_request_per_store(tmp_path, keywords) -> None:
    conn = db.connect(tmp_path / "concurrency.db")
    stores = [
        {"store_id": s, "name": s, "city": "Pune", "lat": 18.5, "lng": 73.8}
        for s in ("S01", "S03", "S10")
    ]
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-02", "http://test")
    clock = Clock()
    active = 0
    peak = 0
    per_store = {}
    release = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        store = request.url.params["store"]
        per_store[store] = per_store.get(store, 0) + 1
        assert per_store[store] == 1
        active += 1
        peak = max(peak, active)
        if active == 2:
            release.set()
        await asyncio.wait_for(release.wait(), timeout=2)
        await asyncio.sleep(0)
        body = response(total=0)
        body["store_id"] = store
        body["day"] = request.url.params["day"]
        active -= 1
        per_store[store] -= 1
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Crawler(
            conn,
            "http://test",
            client=client,
            concurrency=2,
            pacer=Pacer(10, clock.time, clock.sleep),
        ).run()
    assert peak == 2
    assert db.status(conn)["coverage"] == {"genuine_empty": 6}


async def test_one_stores_429_delays_other_stores(tmp_path, stores, keywords) -> None:
    conn = db.connect(tmp_path / "cooldown.db")
    db.initialize(conn, stores[:2], keywords, "2026-11-01", "2026-11-01", "http://test")
    clock = Clock()
    times = []

    def handler(request: httpx.Request) -> httpx.Response:
        times.append(clock.now)
        if len(times) == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        body = response(total=0)
        body["store_id"] = request.url.params["store"]
        return httpx.Response(200, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Crawler(
            conn, "http://test", client=client, pacer=Pacer(10, clock.time, clock.sleep)
        ).run()
    assert times[1] - times[0] >= 5
    assert db.status(conn)["coverage"] == {"genuine_empty": 2}


async def test_429_uses_header_delay_without_extra_backoff(
    tmp_path, stores, keywords
) -> None:
    conn = db.connect(tmp_path / "retry.db")
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-01", "http://test")
    clock = Clock()
    times = []

    def handler(request: httpx.Request) -> httpx.Response:
        times.append(clock.now)
        if len(times) < 3:
            return httpx.Response(429, headers={"Retry-After": "0.25"})
        return httpx.Response(200, json=response(total=0))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await Crawler(
            conn, "http://test", client=client, pacer=Pacer(10, clock.time, clock.sleep)
        ).run()
    assert times == [0, 0.25, 0.5]


@pytest.mark.parametrize(
    "value,expected",
    [
        ("0.25", 0.25),
        ("-1", 0),
        ("nan", 1),
        ("garbage", 1),
        (None, 1),
        ("Wed, 21 Oct 2015 07:28:00 GMT", 0),
    ],
)
def test_retry_after_numeric_date_and_invalid_values(value, expected) -> None:
    assert retry_seconds(value) == expected
