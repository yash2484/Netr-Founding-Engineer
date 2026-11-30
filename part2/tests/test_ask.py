import importlib.util
import json
import sqlite3

import httpx
import pytest
from test_api import dataset as dataset  # noqa: F401


def test_ask_module_exists() -> None:
    assert importlib.util.find_spec("peakfuel.ask") is not None


def intent(**updates):
    return {
        "intent": "visibility",
        "period": "selected",
        "start": None,
        "end": None,
        "city_mode": "set" if updates.get("city") else "inherit",
        "stores_mode": "set" if updates.get("stores") else "inherit",
        "keywords_mode": "set" if updates.get("keywords") else "inherit",
        "city": None,
        "stores": [],
        "keywords": [],
        "depth": None,
        "channel": "both",
        "grouping": "overall",
        "metric": "slot_share",
        "clarification": None,
        **updates,
    }


class FixedProvider:
    def __init__(self, payload):
        self.payload = payload
        self.context = None

    async def interpret(self, question, context):
        self.context = context
        return self.payload


async def test_truthful_ask_same_scope_partial_nulls_and_evidence(dataset):
    from peakfuel.api import create_app

    provider = FixedProvider(intent())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(dataset, provider=provider)),
        base_url="http://test",
    ) as client:
        dashboard = (await client.get("/api/dashboard")).json()
        answer = (
            await client.post("/api/ask", json={"question": "visibility?"})
        ).json()
        assert answer["status"] == "answered"
        assert answer["scope"] == dashboard["scope"]
        assert answer["results"][0]["visibility"] == dashboard["visibility"]
        assert answer["results"][0]["coverage"] == dashboard["coverage"]
        assert answer["warnings"]
        assert answer["formulas"]["slot_share"]
        assert len(answer["evidence"]) == 4
        assert answer["source_attempt_ids"] == [1, 2]
        assert "numerator=552000.0, denominator=552000.0" in answer["answer"]
        conn = sqlite3.connect(dataset)
        conn.row_factory = sqlite3.Row
        for query in answer["evidence"]:
            assert [
                dict(r) for r in conn.execute(query["sql"], query["params"])
            ] == query["rows"]
        conn.close()
        null = (
            await client.post(
                "/api/ask",
                json={
                    "question": "full visibility?",
                    "filters": {"depth": "full_search", "stores": ["S03"]},
                },
            )
        ).json()
        assert (
            null["results"][0]["visibility"]["organic"]["slot_share"]["value"] is None
        )
        assert "unmeasured" in null["answer"]


@pytest.mark.parametrize(
    "payload",
    [
        intent(intent="delete"),
        intent(metric="revenue"),
        intent(sql="SELECT 1"),
        intent(stores=["S99"]),
        intent(city="Atlantis"),
        intent(keywords=["unknown"]),
        intent(start="2026-12-01", end="2026-12-02", period="absolute"),
        intent(intent="stock", grouping="city"),
        intent(clarification="Which channel?"),
    ],
)
async def test_unsupported_or_ambiguous_intent_clarifies(dataset, payload):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(payload))
        ),
        base_url="http://test",
    ) as client:
        answer = await client.post("/api/ask", json={"question": "ambiguous?"})
        assert answer.status_code == 200
        assert answer.json()["status"] == "clarification"
        assert answer.json()["results"] == []


@pytest.mark.parametrize(
    "period,start,end",
    [
        ("today", "2026-11-08", "2026-11-08"),
        ("yesterday", "2026-11-07", "2026-11-07"),
        ("last_7_days", "2026-11-02", "2026-11-08"),
    ],
)
async def test_relative_dates_use_selected_dataset_asof(dataset, period, start, end):
    from peakfuel.api import create_app

    provider = FixedProvider(intent(period=period))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(dataset, provider=provider)),
        base_url="http://test",
    ) as client:
        answer = (
            await client.post(
                "/api/ask",
                json={
                    "question": "relative visibility",
                    "filters": {"end": "2026-11-08"},
                },
            )
        ).json()
        assert answer["scope"]["start"] == start
        assert answer["scope"]["end"] == end
        assert provider.context["as_of"] == "2026-11-08"


@pytest.mark.parametrize("name", ["openai", "anthropic"])
async def test_provider_request_and_validation(name):
    from peakfuel.ask_provider import HTTPIntentProvider, ProviderError

    def handle(request):
        body = json.loads(request.content)
        assert body["model"] == "explicit-model"
        assert "as_of" in str(body)
        if name == "openai":
            assert request.url.path == "/v1/chat/completions"
            assert request.headers["authorization"] == "Bearer test-only"
            schema = body["response_format"]["json_schema"]
            assert schema["strict"] is True
            assert set(schema["schema"]["required"]) == set(
                schema["schema"]["properties"]
            )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": json.dumps(intent())},
                        }
                    ]
                },
            )
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "test-only"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert body["tool_choice"] == {"type": "tool", "name": "interpret_question"}
        assert body["tools"][0]["input_schema"]["additionalProperties"] is False
        return httpx.Response(
            200,
            json={
                "stop_reason": "tool_use",
                "content": [
                    {
                        "type": "tool_use",
                        "name": "interpret_question",
                        "input": intent(),
                    }
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        provider = HTTPIntentProvider(
            name, "test-only", "explicit-model", client=client
        )
        assert (await provider.interpret("visibility", {"as_of": "2026-11-10"}))[
            "intent"
        ] == "visibility"
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"choices": [], "content": []})
        )
    ) as client:
        with pytest.raises(ProviderError):
            await HTTPIntentProvider(
                name, "test-only", "explicit-model", client=client
            ).interpret("?", {})


@pytest.mark.parametrize(
    "env,reason",
    [
        ({}, "API_KEY"),
        ({"OPENAI_API_KEY": "x", "ANTHROPIC_API_KEY": "y"}, "PEAKFUEL_PROVIDER"),
        ({"OPENAI_API_KEY": "x"}, "PEAKFUEL_MODEL"),
        ({"PEAKFUEL_PROVIDER": "other"}, "PEAKFUEL_PROVIDER"),
    ],
)
def test_provider_configuration_unavailable(env, reason):
    from peakfuel.ask_provider import ProviderError, provider_from_env

    with pytest.raises(ProviderError, match=reason):
        provider_from_env(env)


@pytest.mark.parametrize(
    "kind", ["presence", "losses", "stock", "competitors", "coverage", "explain"]
)
async def test_all_supported_intents_return_analytics_contract(dataset, kind):
    from peakfuel.api import create_app

    payload = intent(
        intent=kind, metric="presence" if kind == "presence" else "slot_share"
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(payload))
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post(
                "/api/ask",
                json={
                    "question": kind,
                    "filters": {"start": "2026-11-09", "stores": ["S01"]},
                },
            )
        ).json()
        assert result["status"] == "answered"
        data = result["results"][0]
        if kind in ("presence", "explain"):
            assert data["visibility"]["organic"]["presence"]["value"] == 0.5
        if kind == "losses":
            assert data["losses"][0]["current"]["value"] is None
            assert data["losses"][0]["current_presence"] == 0
        if kind == "stock":
            assert {r["state"] for r in data["stock"]} == {"in_stock", "unknown"}
            observed = next(r for r in data["stock"] if r["observations"])
            assert observed["observations"][0]["attempt_id"] == 1
        if kind == "coverage":
            assert data["coverage"]["states"] == {"partial": 1, "genuine_empty": 1}


@pytest.mark.parametrize(
    "grouping,count", [("day", 7), ("store", 2), ("keyword", 1), ("city", 1)]
)
async def test_grouping_uses_analytics_on_each_explicit_scope(dataset, grouping, count):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(intent(grouping=grouping)))
        ),
        base_url="http://test",
    ) as client:
        answer = (
            await client.post("/api/ask", json={"question": "group visibility"})
        ).json()
        assert answer["status"] == "answered"
        assert len(answer["results"]) == count
        for result in answer["results"]:
            params = [
                (k, item)
                for k, v in result["scope"].items()
                if v is not None
                for item in (v if isinstance(v, list) else [v])
            ]
            actual = (await client.get("/api/dashboard", params=params)).json()
            assert result["visibility"] == actual["visibility"]


@pytest.mark.parametrize(
    "payload",
    [
        intent(stores="S01"),
        intent(stores=[True]),
        intent(start="bad", period="absolute"),
        intent(period="absolute", start="2026-11-01"),
        intent(period="selected", start="2026-11-01"),
        intent(intent="presence"),
    ],
)
async def test_strict_intent_validation_does_not_coerce_or_ignore(dataset, payload):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(payload))
        ),
        base_url="http://test",
    ) as client:
        answer = await client.post("/api/ask", json={"question": "invalid?"})
        assert answer.json()["status"] == "clarification"


@pytest.mark.parametrize("name", ["openai", "anthropic"])
@pytest.mark.parametrize(
    "failure", ["truncated", "invalid_intent", "http_error", "oversized"]
)
async def test_provider_rejects_invalid_responses(name, failure):
    from peakfuel.ask_provider import HTTPIntentProvider, InvalidIntent, ProviderError

    def handle(request):
        if failure == "http_error":
            return httpx.Response(401, text="NEVER_EXPOSE_PROVIDER_BODY")
        if failure == "oversized":
            return httpx.Response(200, content=b" " * 131073)
        payload = intent(sql="SELECT 1") if failure == "invalid_intent" else intent()
        envelope = (
            {
                "choices": [
                    {
                        "finish_reason": "length" if failure == "truncated" else "stop",
                        "message": {"content": json.dumps(payload)},
                    }
                ]
            }
            if name == "openai"
            else {
                "stop_reason": "max_tokens" if failure == "truncated" else "tool_use",
                "content": [
                    {"type": "tool_use", "name": "interpret_question", "input": payload}
                ],
            }
        )
        return httpx.Response(200, json=envelope)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        expected = InvalidIntent if failure == "invalid_intent" else ProviderError
        with pytest.raises(expected) as error:
            await HTTPIntentProvider(
                name, "test-only", "model", client=client
            ).interpret("?", {})
        assert "NEVER_EXPOSE" not in str(error.value)


@pytest.mark.parametrize("name", ["openai", "anthropic"])
@pytest.mark.parametrize("malformed", [None, [], "not-an-object", {"wrong": True}])
async def test_provider_envelope_fields_are_validated(name, malformed):
    from peakfuel.ask_provider import HTTPIntentProvider, ProviderError

    envelope = (
        {"choices": [{"finish_reason": "stop", "message": malformed}]}
        if name == "openai"
        else {
            "stop_reason": "tool_use",
            "content": [malformed],
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=envelope))
    ) as client:
        with pytest.raises(ProviderError):
            await HTTPIntentProvider(
                name, "test-only", "model", client=client
            ).interpret("?", {})


@pytest.mark.parametrize("selected", ["openai", "anthropic"])
def test_explicit_provider_with_both_keys(selected):
    from peakfuel.ask_provider import HTTPIntentProvider, provider_from_env

    provider = provider_from_env(
        {
            "OPENAI_API_KEY": "test-openai",
            "ANTHROPIC_API_KEY": "test-anthropic",
            "PEAKFUEL_MODEL": "explicit-model",
            "PEAKFUEL_PROVIDER": selected,
        }
    )
    assert isinstance(provider, HTTPIntentProvider)
    assert provider.name == selected
    assert provider.model == "explicit-model"


async def test_ask_competitor_changes_keep_both_attempt_references(
    tmp_path, stores, keywords
):
    from conftest import response
    from test_analytics import ingest

    from peakfuel import db
    from peakfuel.api import create_app

    path = tmp_path / "competitors.db"
    conn = db.connect(path)
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-02", "http://test")
    ingest(conn, 1, response(total=8))
    after = response(total=8, brand="Brawn")
    after["day"] = "2026-11-02"
    ingest(conn, 2, after)
    conn.close()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(path, provider=FixedProvider(intent(intent="competitors")))
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post("/api/ask", json={"question": "Who took slots?"})
        ).json()
        competitors = result["results"][0]["competitor_movement"]
        assert {r["channel"] for r in competitors} == {"organic", "sponsored"}
        assert competitors[0]["current"]["value"] == 1
        assert competitors[0]["slot_changes"][0]["previous_attempt_id"] == 1
        assert competitors[0]["slot_changes"][0]["current_attempt_id"] == 2


async def test_bounded_ask_results_and_evidence_do_not_claim_complete_pages(
    tmp_path, stores, keywords
):
    from conftest import response
    from test_analytics import ingest

    from peakfuel import db
    from peakfuel.api import create_app

    path = tmp_path / "bounded.db"
    conn = db.connect(path)
    db.initialize(conn, stores[:1], keywords, "2026-11-01", "2026-11-30", "http://test")
    for day in range(1, 31):
        body = response(total=8)
        body["day"] = f"2026-11-{day:02d}"
        ingest(conn, day, body)
    conn.close()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(path, provider=FixedProvider(intent(intent="stock")))
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post(
                "/api/ask",
                json={"question": "stock", "filters": {"start": "2026-11-01"}},
            )
        ).json()
        assert result["results"][0]["total_rows"] == 240
        assert result["results"][0]["truncated"] is True
        assert len(result["results"][0]["stock"]) == 100
        observations = next(q for q in result["evidence"] if q["id"] == "observations")
        assert observations["total_rows"] == 240
        assert observations["next_offset"] == 100
        assert len(observations["rows"]) == 100
        assert any("paginated" in w for w in result["warnings"])


async def test_ask_measured_empty_has_undefined_share_not_unmeasured(dataset):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(intent()))
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post(
                "/api/ask",
                json={
                    "question": "share",
                    "filters": {"start": "2026-11-10", "stores": ["S01"]},
                },
            )
        ).json()
        assert "undefined" in result["answer"]
        assert "unmeasured" not in result["answer"]
        assert result["results"][0]["visibility"]["organic"]["presence"]["value"] == 0


@pytest.fixture
def scope_dataset(tmp_path):
    from conftest import response
    from test_analytics import ingest

    from peakfuel import db

    path = tmp_path / "scope.db"
    conn = db.connect(path)
    stores = [
        {"store_id": s, "name": s, "city": c, "lat": lat, "lng": lng}
        for s, c, lat, lng in [
            ("S01", "Bengaluru", 12.9, 77.6),
            ("S08", "Pune", 18.5, 73.8),
        ]
    ]
    keywords = [
        {"keyword": k, "monthly_searches": 100} for k in ("protein bar", "oats")
    ]
    db.initialize(conn, stores, keywords, "2026-11-01", "2026-11-01", "http://test")
    for cell in conn.execute("SELECT * FROM cells ORDER BY id").fetchall():
        body = response(
            total=8,
            brand="Peakfuel"
            if cell["store_id"] == "S01" and cell["keyword"] == "protein bar"
            else "Brawn",
        )
        body.update(store_id=cell["store_id"], keyword=cell["keyword"])
        ingest(conn, cell["id"], body)
    conn.close()
    return path


@pytest.mark.parametrize(
    "dimension,filters,expected_scope",
    [
        ("city", {"city": "Bengaluru", "keywords": ["protein bar"]}, None),
        ("stores", {"stores": ["S01"], "keywords": ["protein bar"]}, []),
        ("keywords", {"stores": ["S01"], "keywords": ["protein bar"]}, []),
    ],
)
async def test_explicit_all_clears_selected_dimension_numerically(
    scope_dataset, dimension, filters, expected_scope
):
    from peakfuel.api import create_app

    provider = FixedProvider(intent(**{dimension + "_mode": "all"}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(scope_dataset, provider=provider)),
        base_url="http://test",
    ) as client:
        selected = (
            await client.get(
                "/api/dashboard",
                params=[
                    (k, item)
                    for k, v in filters.items()
                    for item in (v if isinstance(v, list) else [v])
                ],
            )
        ).json()
        assert selected["visibility"]["organic"]["slot_share"]["value"] == 1
        answer = (
            await client.post(
                "/api/ask",
                json={
                    "question": "visibility across all " + dimension,
                    "filters": filters,
                },
            )
        ).json()
        assert answer["status"] == "answered"
        assert answer["scope"][dimension] == expected_scope
        ratio = answer["results"][0]["visibility"]["organic"]["slot_share"]
        assert ratio == {"value": 0.5, "numerator": 600.0, "denominator": 1200.0}
        assert answer["source_attempts_total"] == 2
        assert any("changes selected scope" in w for w in answer["warnings"])
        if dimension == "city":
            pune = (
                await client.get(
                    "/api/dashboard", params={"city": "Pune", "keywords": "protein bar"}
                )
            ).json()
            assert pune["visibility"]["organic"]["slot_share"]["value"] == 0


@pytest.mark.parametrize(
    "updates",
    [
        {"city_mode": "set"},
        {"stores_mode": "set"},
        {"keywords_mode": "set"},
        {"city_mode": "all", "city": "Bengaluru"},
        {"stores_mode": "inherit", "stores": ["S01"]},
        {"keywords_mode": "all", "keywords": ["protein bar"]},
        {"city_mode": "invalid"},
    ],
)
async def test_scope_modes_reject_contradictory_values(dataset, updates):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(intent(**updates)))
        ),
        base_url="http://test",
    ) as client:
        answer = (await client.post("/api/ask", json={"question": "visibility"})).json()
        assert answer["status"] == "clarification"
        assert answer["results"] == []


@pytest.mark.parametrize("name", ["openai", "anthropic"])
async def test_explicit_provider_refusal_returns_clarification(dataset, name):
    from peakfuel.api import create_app
    from peakfuel.ask_provider import HTTPIntentProvider

    envelope = (
        {
            "stop_reason": "refusal",
            "content": [{"type": "text", "text": "DO_NOT_EXPOSE_REFUSAL_TEXT"}],
        }
        if name == "anthropic"
        else {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"refusal": "DO_NOT_EXPOSE_REFUSAL_TEXT"},
                }
            ]
        }
    )
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=envelope))
    ) as provider_client:
        provider = HTTPIntentProvider(
            name, "test-only", "model", client=provider_client
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(dataset, provider=provider)),
            base_url="http://test",
        ) as client:
            response = await client.post("/api/ask", json={"question": "visibility"})
            assert response.status_code == 200
            assert response.json()["status"] == "clarification"
            assert response.json()["results"] == []
            assert response.json()["evidence"] == []
            assert "DO_NOT_EXPOSE" not in response.text


async def test_all_cities_with_retained_store_requests_clarification(scope_dataset):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(
                scope_dataset, provider=FixedProvider(intent(city_mode="all"))
            )
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post(
                "/api/ask",
                json={
                    "question": "across all cities",
                    "filters": {"city": "Bengaluru", "stores": ["S01"]},
                },
            )
        ).json()
        assert result["status"] == "clarification"
        assert result["results"] == []
        assert "stores" in result["answer"]


@pytest.mark.parametrize("name", ["openai", "anthropic"])
async def test_provider_all_modes_schema_and_request_expand_selected_scope(
    scope_dataset, name
):
    from peakfuel.api import create_app
    from peakfuel.ask_provider import HTTPIntentProvider

    def handle(request):
        body = json.loads(request.content)
        schema = (
            body["response_format"]["json_schema"]["schema"]
            if name == "openai"
            else body["tools"][0]["input_schema"]
        )
        for dimension in ("city", "stores", "keywords"):
            field = dimension + "_mode"
            assert field in schema["required"]
            assert schema["properties"][field]["enum"] == ["inherit", "set", "all"]
        instructions = (
            body["messages"][0]["content"] if name == "openai" else body["system"]
        )
        assert "'Across all cities' means city_mode=all" in instructions
        payload = intent(city_mode="all", stores_mode="all", keywords_mode="all")
        envelope = (
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(payload)},
                    }
                ]
            }
            if name == "openai"
            else {
                "stop_reason": "tool_use",
                "content": [
                    {"type": "tool_use", "name": "interpret_question", "input": payload}
                ],
            }
        )
        return httpx.Response(200, json=envelope)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handle)
    ) as provider_client:
        provider = HTTPIntentProvider(
            name, "test-only", "model", client=provider_client
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=create_app(scope_dataset, provider=provider)
            ),
            base_url="http://test",
        ) as client:
            result = (
                await client.post(
                    "/api/ask",
                    json={
                        "question": "across all cities, stores and keywords",
                        "filters": {
                            "city": "Bengaluru",
                            "stores": ["S01"],
                            "keywords": ["protein bar"],
                        },
                    },
                )
            ).json()
            assert result["status"] == "answered"
            assert result["scope"]["city"] is None
            assert result["scope"]["stores"] == result["scope"]["keywords"] == []
            assert (
                result["results"][0]["visibility"]["organic"]["slot_share"]["value"]
                == 0.25
            )


async def test_missing_scope_modes_clarifies_instead_of_narrowing(dataset):
    from peakfuel.api import create_app

    payload = intent()
    for field in ("city_mode", "stores_mode", "keywords_mode"):
        del payload[field]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(dataset, provider=FixedProvider(payload))
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post(
                "/api/ask",
                json={
                    "question": "across all cities",
                    "filters": {"city": "Bengaluru"},
                },
            )
        ).json()
        assert result["status"] == "clarification"
        assert result["results"] == []


@pytest.mark.parametrize(
    "updates,filters,expected",
    [
        ({}, {"city": "Bengaluru", "keywords": ["protein bar"]}, 1.0),
        ({"city": "Pune"}, {"city": "Bengaluru", "keywords": ["protein bar"]}, 0.0),
        ({"stores": ["S08"]}, {"stores": ["S01"], "keywords": ["protein bar"]}, 0.0),
        ({"keywords": ["oats"]}, {"stores": ["S01"], "keywords": ["protein bar"]}, 0.0),
    ],
)
async def test_inherit_and_set_modes_preserve_or_replace_filters(
    scope_dataset, updates, filters, expected
):
    from peakfuel.api import create_app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(
            app=create_app(scope_dataset, provider=FixedProvider(intent(**updates)))
        ),
        base_url="http://test",
    ) as client:
        result = (
            await client.post(
                "/api/ask", json={"question": "visibility", "filters": filters}
            )
        ).json()
        assert result["status"] == "answered"
        assert (
            result["results"][0]["visibility"]["organic"]["slot_share"]["value"]
            == expected
        )
