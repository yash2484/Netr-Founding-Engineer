import importlib.util

import httpx
import pytest
from conftest import response
from test_analytics import ingest

from peakfuel import db


def test_api_module_exists() -> None:
    assert importlib.util.find_spec("peakfuel.api") is not None


@pytest.fixture
def dataset(tmp_path, stores, keywords):
    path = tmp_path / "api.db"
    conn = db.connect(path)
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-10", "http://test")
    # An accepted first screen with unfinished pagination and a measured empty.
    body = response()
    body["day"] = "2026-11-09"
    ingest(conn, 9, body)
    empty = response(total=0)
    empty["day"] = "2026-11-10"
    ingest(conn, 10, empty)
    conn.close()
    return path


async def test_health_default_scope_filters_and_nulls(dataset, monkeypatch) -> None:
    from peakfuel.api import create_app

    monkeypatch.setenv("PEAKFUEL_DB", str(dataset))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        assert (await client.get("/health")).json()["status"] == "ok"
        result = (await client.get("/api/dashboard")).json()
        assert result["scope"]["start"] == "2026-11-04"
        assert result["scope"]["end"] == "2026-11-10"
        assert result["catalogs"]["dataset_end"] == "2026-11-10"
        assert result["coverage"]["states"]["partial"] == 1
        assert (
            result["daily_trend"][0]["visibility"]["organic"]["presence"]["value"]
            is None
        )
        assert all("rows" not in q for q in result["evidence"])
        filtered = await client.get(
            "/api/dashboard", params={"stores": "S07", "depth": "full_search"}
        )
        assert filtered.json()["scope"]["stores"] == ["S03"]
        assert filtered.json()["visibility"]["organic"]["slot_share"]["value"] is None
        for params in [
            {"city": "Atlantis"},
            {"stores": "S99"},
            {"keywords": "unknown"},
            {"start": "2026-11-11"},
            {"start": "2026-10-01"},
            {"depth": "bad"},
            {"sql": "DROP TABLE cells"},
        ]:
            bad = await client.get("/api/dashboard", params=params)
            assert bad.status_code == 422, bad.text
            assert bad.json()["error"]["code"]
        assert (await client.get("/openapi.json")).status_code == 404


async def test_evidence_pagination_has_exact_sql_and_empty_attempt(dataset) -> None:
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(dataset)), base_url="http://test"
    ) as client:
        result = (
            await client.get(
                "/api/evidence", params={"query_id": "source_attempts", "limit": 1}
            )
        ).json()
        query = result["query"]
        assert len(query["rows"]) == 1
        assert query["total_rows"] == 2
        assert query["next_offset"] == 1
        conn = db.connect(dataset)
        actual = [dict(r) for r in conn.execute(query["sql"], query["params"])]
        assert actual == query["rows"]
        conn.close()
        next_page = (
            await client.get(
                "/api/evidence",
                params={"query_id": "source_attempts", "limit": 1, "offset": 1},
            )
        ).json()["query"]
        assert next_page["rows"][0]["attempt_id"] == 2
        assert next_page["rows"][0]["page_state"] == "accepted"


async def test_startup_without_database_and_provider_is_actionable(
    tmp_path, monkeypatch
):
    from peakfuel.api import create_app

    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "PEAKFUEL_MODEL",
        "PEAKFUEL_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(tmp_path / "absent.db")),
        base_url="http://test",
    ) as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/api/dashboard")).status_code == 503
        missing = await client.post("/api/ask", json={"question": "visibility?"})
        assert missing.status_code == 503
        assert "API_KEY" in missing.json()["error"]["message"]
    assert not (tmp_path / "absent.db").exists()


async def test_duplicate_scalar_filters_and_http_errors_are_structured(dataset):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(dataset)), base_url="http://test"
    ) as client:
        duplicate = await client.get("/api/dashboard?city=Atlantis&city=Bengaluru")
        assert duplicate.status_code == 422
        assert duplicate.json()["error"]["code"] == "duplicate_filter"
        for url in ("/missing", "/openapi.json"):
            assert (await client.get(url)).json()["error"]["code"] == "http_error"


def test_real_uvicorn_http_without_provider_key(dataset):
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    env = os.environ.copy()
    for key in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "PEAKFUEL_PROVIDER",
        "PEAKFUEL_MODEL",
    ):
        env.pop(key, None)
    env["PEAKFUEL_DB"] = str(dataset)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "peakfuel.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2) as client:
            deadline = time.monotonic() + 10
            while True:
                try:
                    assert client.get("/health").json() == {"status": "ok"}
                    break
                except httpx.TransportError:
                    assert time.monotonic() < deadline, "Uvicorn did not start"
                    assert process.poll() is None, "Uvicorn exited early"
                    time.sleep(0.05)
            dashboard = client.get("/api/dashboard")
            assert dashboard.status_code == 200
            assert dashboard.json()["scope"]["end"] == "2026-11-10"
            assert client.get("/api/evidence").status_code == 200
            unavailable = client.post("/api/ask", json={"question": "visibility?"})
            assert unavailable.status_code == 503
            assert unavailable.json()["error"]["code"] == "ask_unavailable"
    finally:
        process.terminate()
        process.communicate(timeout=10)
