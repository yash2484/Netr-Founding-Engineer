import io
import sys
from datetime import UTC, datetime

import pytest

from zepto_crawl.cli import build_parser, configure_stdio, run_date_for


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
