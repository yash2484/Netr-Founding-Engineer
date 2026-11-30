"""Fixed crawl inputs: localities, keywords, MCP endpoint, scopes and pacing."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Locality:
    """One delivery address from the brief, pinned to fixed coordinates."""

    name: str
    slug: str
    latitude: float
    longitude: float


# Pins come from OpenStreetMap Nominatim (2026-11-28). OSM has no road named "ITPL Main Road",
# so Whitefield is pinned to the "ITPL" stop on Whitefield Road (PIN 560066).
LOCALITIES: tuple[Locality, ...] = (
    Locality("Koramangala 5th Block, 560095", "koramangala-5th-block", 12.9348429, 77.6189768),
    Locality("Whitefield (ITPL Main Road), 560066", "whitefield-itpl-main-road", 12.9874754, 77.7360728),
    Locality("Yelahanka New Town, 560064", "yelahanka-new-town", 13.0978039, 77.5811889),
)

KEYWORDS: tuple[str, ...] = (
    "protein bar",
    "peanut butter",
    "greek yogurt",
    "cold coffee",
    "energy drink",
    "dark chocolate",
    "muesli",
    "ice cream",
    "chips",
    "paneer",
)

MCP_URL = "https://mcp.zepto.co.in/mcp"

TOOL_SERVICEABILITY = "get_location_serviceability"
TOOL_SEARCH = "search_products"
TOOL_DETAILS = "get_product_details"
# The only tools this crawler may call. Everything else on the server can change the cart or place orders.
ALLOWED_TOOLS: frozenset[str] = frozenset({TOOL_SERVICEABILITY, TOOL_SEARCH, TOOL_DETAILS})

READ_SCOPES = " ".join(
    (
        "tools:read",
        "dev.ucp.shopping.catalog.search:read",
        "dev.ucp.shopping.catalog.lookup:read",
        "dev.ucp.common.location.search:read",
        "dev.ucp.common.location.lookup:read",
    )
)

PAGE_SIZE = 10
MAX_PAGES = 30  # per search, counting the empty last page; the deepest on 2026-11-30 used 14
MIN_INTERVAL_S = 3.0
TARGET_BRAND = "Max Protein"

PART1_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = PART1_DIR / "data"
OUTPUT_DIR = PART1_DIR / "output"
TOKEN_DIR = Path.home() / ".zepto-crawl"
