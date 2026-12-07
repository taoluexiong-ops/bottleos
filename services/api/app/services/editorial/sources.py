"""
Curated daily editorial news & wine critic media registry for BottleOS Journal.

Covers:
1. Local regional press in Burgundy, Bordeaux, and Champagne (FR)
2. French national fine-wine press
3. International & key launch-region wine media (HK, DE, CH, UK, US)
"""

from dataclasses import dataclass
from typing import Literal

MediaScope = Literal["local_fr", "national_fr", "intl_hk", "intl_de_ch", "intl_global"]


@dataclass(frozen=True)
class EditorialSource:
    name: str
    domain: str
    scope: MediaScope
    regions: tuple[str, ...]
    rss_url: str | None = None


DAILY_EDITORIAL_SOURCES: list[EditorialSource] = [
    # 1. Local Regional Press (Burgundy / Champagne / Bordeaux)
    EditorialSource(
        name="Bourgogne Aujourd'hui",
        domain="bourgogne-aujourdhui.com",
        scope="local_fr",
        regions=("burgundy",),
    ),
    EditorialSource(
        name="BIVB (Bourgogne Wines)",
        domain="bourgogne-wines.com",
        scope="local_fr",
        regions=("burgundy",),
    ),
    EditorialSource(
        name="L'Union Champagne / CIVC",
        domain="champagne.fr",
        scope="local_fr",
        regions=("champagne",),
    ),
    EditorialSource(
        name="Terre de Vins (Bordeaux)",
        domain="terredevins.com",
        scope="local_fr",
        regions=("bordeaux", "burgundy", "champagne"),
    ),
    # 2. French National Wine Media
    EditorialSource(
        name="La Revue du Vin de France (RVF)",
        domain="larvf.com",
        scope="national_fr",
        regions=("burgundy", "bordeaux", "champagne"),
    ),
    EditorialSource(
        name="Bettane+Desseauve",
        domain="mybettanedesseauve.fr",
        scope="national_fr",
        regions=("burgundy", "bordeaux", "champagne"),
    ),
    # 3. Hong Kong / Asia Fine Wine Press
    EditorialSource(
        name="The Drinks Business Asia (HK)",
        domain="thedrinksbusiness.com",
        scope="intl_hk",
        regions=("bordeaux", "burgundy", "champagne"),
    ),
    # 4. Germany & Switzerland Wine Press (DACH)
    EditorialSource(
        name="Vinum (CH / DE)",
        domain="vinum.eu",
        scope="intl_de_ch",
        regions=("burgundy", "bordeaux", "champagne"),
    ),
    EditorialSource(
        name="Falstaff Wein (DE / CH)",
        domain="falstaff.com",
        scope="intl_de_ch",
        regions=("burgundy", "bordeaux", "champagne"),
    ),
    # 5. Global Fine Wine & Critic Columns
    EditorialSource(
        name="Decanter",
        domain="decanter.com",
        scope="intl_global",
        regions=("burgundy", "bordeaux", "champagne"),
    ),
    EditorialSource(
        name="Wine-Searcher News",
        domain="wine-searcher.com",
        scope="intl_global",
        regions=("burgundy", "bordeaux", "champagne"),
    ),
]
