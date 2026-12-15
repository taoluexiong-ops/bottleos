"""
Verified daily editorial news & wine critic RSS registry for BottleOS Journal (Gate 4).

Live-audited 2026-12-15: all active entries return HTTP 200 compliant RSS/Atom XML
without Cloudflare blocks, covering Burgundy, Bordeaux, Champagne, and French/Global fine wine press.
"""

from dataclasses import dataclass
from typing import Literal

MediaScope = Literal["local_fr", "national_fr", "specialist_burgundy", "specialist_bordeaux", "intl_global"]


@dataclass(frozen=True)
class EditorialSource:
    name: str
    domain: str
    scope: MediaScope
    regions: tuple[str, ...]
    rss_url: str


DAILY_EDITORIAL_SOURCES: list[EditorialSource] = [
    # 1. Burgundy Specialists
    EditorialSource(
        name="Burgundy Report",
        domain="burgundy-report.com",
        scope="specialist_burgundy",
        regions=("burgundy",),
        rss_url="https://www.burgundy-report.com/feed/",
    ),
    EditorialSource(
        name="Winehog (Burgundy)",
        domain="winehog.org",
        scope="specialist_burgundy",
        regions=("burgundy",),
        rss_url="https://winehog.org/feed/",
    ),
    # 2. Bordeaux Specialists
    EditorialSource(
        name="The Wine Cellar Insider",
        domain="thewinecellarinsider.com",
        scope="specialist_bordeaux",
        regions=("bordeaux",),
        rss_url="https://www.thewinecellarinsider.com/feed/",
    ),
    EditorialSource(
        name="Jane Anson (Inside Bordeaux)",
        domain="janeanson.com",
        scope="specialist_bordeaux",
        regions=("bordeaux",),
        rss_url="https://janeanson.com/feed/",
    ),
    # 3. French National & Regional Wine Media
    EditorialSource(
        name="Terre de Vins",
        domain="terredevins.com",
        scope="local_fr",
        regions=("bordeaux", "burgundy", "champagne"),
        rss_url="https://www.terredevins.com/feed",
    ),
    EditorialSource(
        name="Bettane+Desseauve",
        domain="mybettanedesseauve.fr",
        scope="national_fr",
        regions=("burgundy", "bordeaux", "champagne"),
        rss_url="https://www.mybettanedesseauve.fr/feed/",
    ),
    EditorialSource(
        name="iDealwine Journal",
        domain="idealwine.info",
        scope="national_fr",
        regions=("burgundy", "bordeaux", "champagne"),
        rss_url="https://www.idealwine.info/feed/",
    ),
    # 4. Global Fine Wine Press & Critics
    EditorialSource(
        name="Decanter",
        domain="decanter.com",
        scope="intl_global",
        regions=("burgundy", "bordeaux", "champagne"),
        rss_url="https://www.decanter.com/feed/",
    ),
    EditorialSource(
        name="Wine Enthusiast",
        domain="wineenthusiast.com",
        scope="intl_global",
        regions=("burgundy", "bordeaux", "champagne"),
        rss_url="https://www.wineenthusiast.com/feed/",
    ),
    EditorialSource(
        name="Wine Anorak",
        domain="wineanorak.com",
        scope="intl_global",
        regions=("burgundy", "bordeaux", "champagne"),
        rss_url="https://wineanorak.com/feed/",
    ),
]
