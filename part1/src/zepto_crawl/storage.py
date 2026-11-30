"""Raw tool replies on disk: the crawl's evidence and its resume state.

Layout under the data root:
    runs/<date>/<locality>/binding.json                    first store binding of the run
    runs/<date>/<locality>/binding_checks/<keyword>.json   re-bind done before that keyword
    runs/<date>/<locality>/<keyword>/page_00.json          one search_products page
    runs/<date>/<locality>/<keyword>/page_00.failed.json   a page that could not be parsed
    runs/<date>/outcomes.json                              per-search status of the last crawl
    catalog/<variant id>.json                              get_product_details, shared across days
"""

import contextlib
import os
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

_SAFE_ID = re.compile(r"[0-9A-Za-z-]+")


class Envelope(BaseModel):
    """A tool reply exactly as received, plus what was asked and when."""

    tool: str
    arguments: dict[str, Any]
    fetched_at: str
    is_error: bool
    text: str
    structured_content: Any = None
    context: dict[str, Any] = Field(default_factory=dict)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


class RawStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def run_dir(self, run_date: str) -> Path:
        return self.root / "runs" / run_date

    def locality_dir(self, run_date: str, locality_slug: str) -> Path:
        return self.run_dir(run_date) / locality_slug

    def keyword_dir(self, run_date: str, locality_slug: str, keyword: str) -> Path:
        return self.locality_dir(run_date, locality_slug) / slugify(keyword)

    def page_path(self, run_date: str, locality_slug: str, keyword: str, page: int) -> Path:
        return self.keyword_dir(run_date, locality_slug, keyword) / f"page_{page:02d}.json"

    def failed_path(self, run_date: str, locality_slug: str, keyword: str, page: int) -> Path:
        return self.keyword_dir(run_date, locality_slug, keyword) / f"page_{page:02d}.failed.json"

    def binding_path(self, run_date: str, locality_slug: str) -> Path:
        return self.locality_dir(run_date, locality_slug) / "binding.json"

    def binding_check_path(self, run_date: str, locality_slug: str, keyword: str | None) -> Path:
        name = f"{slugify(keyword)}.json" if keyword else "_initial.json"
        return self.locality_dir(run_date, locality_slug) / "binding_checks" / name

    def store_check_path(self, run_date: str, locality_slug: str, keyword: str) -> Path:
        """The end-of-search details reply that shows which store the account was bound to."""
        return self.locality_dir(run_date, locality_slug) / "store_checks" / f"{slugify(keyword)}.json"

    def discard_search(self, run_date: str, locality_slug: str, keyword: str) -> Path | None:
        """Move a search's pages aside (kept as evidence), so the next run fetches it from page 0."""
        source = self.keyword_dir(run_date, locality_slug, keyword)
        if not source.exists():
            return None
        n = 1
        while (target := source.with_name(f"{source.name}.discarded-{n}")).exists():
            n += 1
        source.rename(target)
        return target

    def catalog_path(self, variant_id: str) -> Path:
        # The ID comes from the server; refuse anything that could step outside the catalog folder.
        if not _SAFE_ID.fullmatch(variant_id):
            raise ValueError(f"unsafe variant id: {variant_id!r}")
        return self.root / "catalog" / f"{variant_id}.json"

    def outcomes_path(self, run_date: str) -> Path:
        return self.run_dir(run_date) / "outcomes.json"

    def write(self, path: Path, envelope: Envelope) -> None:
        """Write atomically: a crash leaves either the old file or the new one, never half of one."""
        write_text_atomic(path, envelope.model_dump_json(indent=2))

    def read(self, path: Path) -> Envelope | None:
        """Return the saved envelope, or None if it is missing or unreadable (e.g. truncated)."""
        try:
            return Envelope.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValidationError):
            return None

    def saved_pages(self, run_date: str, locality_slug: str, keyword: str) -> list[tuple[int, Envelope]]:
        """Readable pages from page 0 upward, stopping at the first missing or unreadable one."""
        pages: list[tuple[int, Envelope]] = []
        while True:
            envelope = self.read(self.page_path(run_date, locality_slug, keyword, len(pages)))
            if envelope is None:
                return pages
            pages.append((len(pages), envelope))


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
