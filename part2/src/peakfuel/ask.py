"""Validated semantic selection; deterministic claims from the dashboard's analytics."""

import logging
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool

from peakfuel.analytics import Scope
from peakfuel.api_models import (
    AnswerResult,
    AskRequest,
    AskResponse,
    Filters,
    Intent,
    QuestionIntent,
)
from peakfuel.api_service import FORMULAS, APIError, Reader, scope_info
from peakfuel.ask_provider import IntentProvider, InvalidIntent, validate_intent

logger = logging.getLogger(__name__)


def question_context(path: str | Path, filters: Filters) -> dict[str, Any]:
    with Reader(path) as reader:
        scope = reader.scope(filters)
        return {
            "as_of": scope.end,
            "scope": scope_info(scope).model_dump(mode="json"),
            "catalogs": reader.catalogs.model_dump(mode="json"),
        }


def resolve_intent(reader: Reader, base: Scope, intent: QuestionIntent) -> Scope:
    if intent.clarification:
        # Never render arbitrary model text as an answer or numerical claim.
        raise InvalidIntent(
            "Clarify the metric, channel, entities and dates for this question."
        )
    if (intent.intent == Intent.presence and intent.metric != "presence") or (
        intent.intent == Intent.visibility and intent.metric != "slot_share"
    ):
        raise InvalidIntent("Choose slot share (visibility) or presence explicitly.")
    if intent.grouping != "overall" and intent.intent not in (
        Intent.visibility,
        Intent.presence,
        Intent.coverage,
    ):
        raise InvalidIntent("This question supports overall grouping only.")
    start, end = date.fromisoformat(base.start), date.fromisoformat(base.end)
    if intent.period == "absolute":
        if intent.start is None or intent.end is None:
            raise InvalidIntent("Supply both start and end dataset dates.")
        start, end = intent.start, intent.end
    elif intent.start is not None or intent.end is not None:
        raise InvalidIntent("Use absolute dates or a relative period, not both.")
    elif intent.period == "today":
        start = end
    elif intent.period == "yesterday":
        start = end = end - timedelta(days=1)
    elif intent.period == "last_7_days":
        start = end - timedelta(days=6)
    city = base.city if intent.city_mode == "inherit" else intent.city
    stores = list(base.stores) if intent.stores_mode == "inherit" else intent.stores
    keywords = (
        list(base.keywords) if intent.keywords_mode == "inherit" else intent.keywords
    )
    if intent.city_mode == "all" and stores:
        raise InvalidIntent(
            "All cities conflicts with selected stores. "
            "Clarify whether to include all stores as well."
        )
    # Modes distinguish keeping a UI selection from explicitly removing it.
    return reader.scope(
        Filters(
            start=start,
            end=end,
            city=city,
            stores=stores,
            keywords=keywords,
            depth=intent.depth or base.depth,
        )
    )


def grouped_scopes(
    reader: Reader, scope: Scope, grouping: str
) -> list[tuple[str, Scope]]:
    if grouping == "overall":
        return [("overall", scope)]
    if grouping == "day":
        first, last = date.fromisoformat(scope.start), date.fromisoformat(scope.end)
        return [
            (
                day.isoformat(),
                replace(scope, start=day.isoformat(), end=day.isoformat()),
            )
            for day in (
                first + timedelta(days=i) for i in range((last - first).days + 1)
            )
        ]
    if grouping == "store":
        stores = sorted(
            {
                s.canonical_id
                for s in reader.catalogs.stores
                if (not scope.city or s.city == scope.city)
                and (not scope.stores or s.canonical_id in scope.stores)
            }
        )
        return [(s, replace(scope, stores=(s,))) for s in stores]
    if grouping == "keyword":
        keywords = scope.keywords or tuple(k.keyword for k in reader.catalogs.keywords)
        return [(k, replace(scope, keywords=(k,))) for k in keywords]
    cities = [scope.city] if scope.city else reader.catalogs.cities
    store_cities = {s.canonical_id: s.city for s in reader.catalogs.stores}
    return [
        (
            c,
            replace(
                scope,
                city=c,
                stores=tuple(s for s in scope.stores if store_cities[s] == c),
            ),
        )
        for c in cities
        if not scope.stores or any(store_cities[s] == c for s in scope.stores)
    ]


def render_answer(
    path: str | Path, request: AskRequest, payload: dict[str, Any]
) -> AskResponse:
    intent = validate_intent(payload)
    with Reader(path) as reader:
        base = reader.scope(request.filters)
        try:
            scope = resolve_intent(reader, base, intent)
        except APIError as exc:
            raise InvalidIntent(exc.message) from None
        groups = grouped_scopes(reader, scope, intent.grouping)
        if len(groups) > 100:
            raise InvalidIntent(
                "Select at most 100 groups using narrower dates or filters."
            )
        results = []
        messages = []
        all_warnings: set[str] = set()
        if scope != base:
            all_warnings.add(
                "Question changes selected scope; use the returned scope for evidence."
            )
        channels = (
            ("organic", "sponsored") if intent.channel == "both" else (intent.channel,)
        )
        for label, group in groups:
            dashboard = reader.dashboard(group)
            all_warnings.update(dashboard.warnings)
            result = AnswerResult(
                group=label, scope=dashboard.scope, coverage=dashboard.coverage
            )
            if intent.intent in (Intent.visibility, Intent.presence, Intent.explain):
                result.visibility = dashboard.visibility
                result.comparison = dashboard.comparison
                for channel in channels:
                    metrics = (
                        dashboard.visibility.organic
                        if channel == "organic"
                        else dashboard.visibility.sponsored
                    )
                    ratio = (
                        metrics.slot_share
                        if intent.metric == "slot_share"
                        else metrics.presence
                    )
                    value = (
                        repr(ratio.value)
                        if ratio.value is not None
                        else "undefined (zero denominator)"
                        if metrics.eligible_cells
                        else "unmeasured"
                    )
                    messages.append(
                        f"{label}: {channel} {intent.metric}={value} "
                        f"(numerator={ratio.numerator!r}, "
                        f"denominator={ratio.denominator!r})."
                    )
            elif intent.intent == Intent.coverage:
                messages.append(
                    f"{label}: coverage " + dashboard.coverage.model_dump_json() + "."
                )
            else:
                if intent.intent == Intent.losses:
                    losses = [r for r in dashboard.losses if r.channel in channels]
                    result.losses = losses[:100]
                    row_count = len(losses)
                elif intent.intent == Intent.stock:
                    stock = dashboard.stock
                    result.stock = stock[:100]
                    row_count = len(stock)
                else:
                    competitors = [
                        r
                        for r in dashboard.competitor_movement
                        if r.channel in channels
                    ]
                    result.competitor_movement = competitors[:100]
                    row_count = len(competitors)
                result.total_rows = row_count
                result.truncated = row_count > 100
                messages.append(
                    f"{label}: {row_count} {intent.intent.value} rows from analytics; "
                    "exact values and source references are in results."
                )
            results.append(result)
        pages = [
            reader.page(scope, q)
            for q in ("cells", "observations", "known_products", "source_attempts")
        ]
        attempts = pages[-1]
        ids = sorted(
            {
                int(r["attempt_id"])
                for r in attempts.rows
                if isinstance(r["attempt_id"], int)
            }
        )
        if any(p.next_offset is not None for p in pages):
            all_warnings.add(
                "Evidence is paginated: retrieve subsequent /api/evidence pages "
                "with the returned scope; "
                "results use all matching evidence, not just the first page."
            )
        if any(r.truncated for r in results):
            all_warnings.add(
                "Result rows are capped at 100; narrow scope to inspect remaining rows."
            )
        return AskResponse(
            status="answered",
            answer=" ".join(messages),
            scope=scope_info(scope),
            intent=intent,
            results=results,
            evidence=pages,
            source_attempt_ids=ids,
            source_attempts_total=attempts.total_rows,
            formulas=FORMULAS,
            warnings=sorted(all_warnings),
        )


async def answer_question(
    path: str | Path,
    request: AskRequest,
    provider: IntentProvider,
) -> AskResponse:
    context = await run_in_threadpool(question_context, path, request.filters)
    try:
        payload = await provider.interpret(request.question, context)
        return await run_in_threadpool(render_answer, path, request, payload)
    except InvalidIntent as exc:
        logger.warning("ask_intent_rejected")
        return AskResponse(
            status="clarification",
            answer=str(exc) + " "
            "Supported questions: visibility, presence, losses, stock, "
            "competitors, coverage, explain.",
            scope=scope_info(
                Scope(
                    **{
                        **context["scope"],
                        "stores": tuple(context["scope"]["stores"]),
                        "keywords": tuple(context["scope"]["keywords"]),
                    }
                )
            ),
        )
