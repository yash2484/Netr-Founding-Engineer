import pytest

from zepto_crawl import storage
from zepto_crawl.storage import Envelope, RawStore, slugify

DATE, LOC, KW = "2026-11-29", "koramangala-5th-block", "protein bar"


def env(text: str = '{"products":[]}', **context) -> Envelope:
    return Envelope(
        tool="search_products",
        arguments={"query": KW, "pageNumber": 0},
        fetched_at="2026-11-29T10:00:00Z",
        is_error=False,
        text=text,
        context=context,
    )


def test_write_then_read_roundtrip(tmp_path):
    store = RawStore(tmp_path)
    path = store.page_path(DATE, LOC, KW, 0)
    original = env(page=0, terminal=False)
    store.write(path, original)
    assert path == tmp_path / "runs" / DATE / LOC / "protein-bar" / "page_00.json"
    assert store.read(path) == original


def test_paths_layout(tmp_path):
    store = RawStore(tmp_path)
    assert store.failed_path(DATE, LOC, KW, 3).name == "page_03.failed.json"
    assert store.binding_path(DATE, LOC) == tmp_path / "runs" / DATE / LOC / "binding.json"
    assert store.binding_check_path(DATE, LOC, KW).name == "protein-bar.json"
    assert store.binding_check_path(DATE, LOC, None).name == "_initial.json"
    assert store.catalog_path("1fdab57d-5b36") == tmp_path / "catalog" / "1fdab57d-5b36.json"
    assert store.outcomes_path(DATE) == tmp_path / "runs" / DATE / "outcomes.json"


def test_catalog_path_rejects_unsafe_id(tmp_path):
    with pytest.raises(ValueError):
        RawStore(tmp_path).catalog_path("../../etc/passwd")


def test_truncated_file_reads_as_none(tmp_path):
    store = RawStore(tmp_path)
    path = store.page_path(DATE, LOC, KW, 0)
    store.write(path, env())
    path.write_bytes(path.read_bytes()[:40])
    assert store.read(path) is None
    assert store.read(store.page_path(DATE, LOC, KW, 9)) is None


def test_write_is_atomic(tmp_path, monkeypatch):
    store = RawStore(tmp_path)
    path = store.page_path(DATE, LOC, KW, 0)
    first = env(text='{"first":true}')
    store.write(path, first)

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(storage.os, "replace", boom)
    with pytest.raises(OSError):
        store.write(path, env(text='{"second":true}'))
    assert store.read(path) == first
    assert [p.name for p in path.parent.iterdir()] == ["page_00.json"]


def test_saved_pages_stop_at_first_gap(tmp_path):
    store = RawStore(tmp_path)
    for n in (0, 1, 3):
        store.write(store.page_path(DATE, LOC, KW, n), env(page=n))
    assert [n for n, _ in store.saved_pages(DATE, LOC, KW)] == [0, 1]


def test_saved_pages_stop_at_unreadable_page(tmp_path):
    store = RawStore(tmp_path)
    for n in (0, 1, 2):
        store.write(store.page_path(DATE, LOC, KW, n), env(page=n))
    store.page_path(DATE, LOC, KW, 1).write_text("{trunc", encoding="utf-8")
    assert [n for n, _ in store.saved_pages(DATE, LOC, KW)] == [0]


def test_saved_pages_ignore_failed_files(tmp_path):
    store = RawStore(tmp_path)
    store.write(store.page_path(DATE, LOC, KW, 0), env())
    store.write(store.failed_path(DATE, LOC, KW, 1), env(text="Store not selected"))
    assert [n for n, _ in store.saved_pages(DATE, LOC, KW)] == [0]


def test_slugify():
    assert slugify("protein bar") == "protein-bar"
    assert slugify("Whitefield (ITPL Main Road)") == "whitefield-itpl-main-road"
