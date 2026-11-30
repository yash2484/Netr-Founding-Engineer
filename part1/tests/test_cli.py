import io
import sys
from datetime import UTC, datetime

import pytest
from mcp.client.auth import OAuthTokenError

from zepto_crawl import cli
from zepto_crawl.cli import build_parser, configure_stdio, run_date_for
from zepto_crawl.client import ServerRefusingError


def test_configure_stdio_prints_rupee_on_cp1252_console(monkeypatch):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(io.BytesIO(), encoding="cp1252"))
    configure_stdio()
    print("₹78")
    sys.stdout.flush()
    assert raw.getvalue().decode("utf-8").strip() == "₹78"


def test_run_date_uses_india_time():
    assert run_date_for(datetime(2026, 11, 28, 20, 0, tzinfo=UTC)) == "2026-11-29"  # 01:30 IST
    assert run_date_for(datetime(2026, 11, 28, 18, 0, tzinfo=UTC)) == "2026-11-28"  # 23:30 IST


def test_crawl_filters_parse():
    args = build_parser().parse_args(
        ["crawl", "--date", "2026-11-29", "--locality", "koramangala-5th-block", "--keyword", "protein bar"]
    )
    assert (args.command, args.date, args.locality, args.keyword) == (
        "crawl",
        "2026-11-29",
        ["koramangala-5th-block"],
        ["protein bar"],
    )


def test_unknown_keyword_rejected():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["crawl", "--keyword", "bananas"])


def _failing(exc: BaseException):
    async def run() -> int:
        raise exc

    return run


def test_sdk_oauth_error_is_reported_as_login_problem(monkeypatch, capsys):
    group = ExceptionGroup("session", [OAuthTokenError("state mismatch")])
    monkeypatch.setattr(cli, "_check", _failing(group))
    assert cli.main(["check"]) == 2
    assert "Login problem" in capsys.readouterr().err


def test_server_refusing_stops_with_resume_hint(monkeypatch, capsys):
    group = ExceptionGroup("session", [ServerRefusingError("5 calls in a row failed")])
    monkeypatch.setattr(cli, "_check", _failing(group))
    assert cli.main(["check"]) == 3
    assert "resume" in capsys.readouterr().err
