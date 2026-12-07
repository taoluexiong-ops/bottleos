from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from app.core.config import Settings, get_settings


@dataclass(frozen=True)
class SearchResultItem:
    title: str
    url: str
    snippet: str
    source_domain: str
    price_hint: str | None = None
    currency_hint: str | None = None


# PRD 6.1: 9-country compliant vertical wine merchant whitelist
COUNTRY_MERCHANT_WHITELIST: dict[str, list[str]] = {
    "HK": [
        "finewineexperience.com",
        "rngwine.com",
        "bbr.com",
        "watsonswine.com",
        "rareandfinewines.com",
        "ginsbergchan.com",
        "pontiwinecellars.com.hk",
    ],
    # CN anchors on HK duty-free retail + WS + Auctions (no Taobao/JD)
    "CN": [
        "finewineexperience.com",
        "rngwine.com",
        "bbr.com",
        "watsonswine.com",
        "ginsbergchan.com",
    ],
    "US": [
        "klwines.com",
        "wine.com",
        "totalwine.com",
        "benchmarkwine.com",
        "zachys.com",
    ],
    "UK": [
        "bbr.com",
        "farrvintners.com",
        "laywheeler.com",
        "idealwine.com",
    ],
    "FR": [
        "idealwine.com",
        "millesima.fr",
        "lavinia.com",
        "chateaunet.com",
    ],
    "DE": [
        "gute-weine.de",
        "hawesko.de",
        "pinard-de-picard.de",
        "weinhalle.de",
        "belvini.de",
    ],
    "CH": [
        "moevenpick-wein.com",
        "bauraulacvins.ch",
        "smithandsmith.ch",
        "gerstl.ch",
        "vergani.ch",
        "mondovino.ch",
    ],
    "JP": [
        "enoteca.co.jp",
        "firadis.net",
        "winelink.jp",
    ],
    "SG": [
        "grandcruwineconcierge.com",
        "crystalwines.com",
        "1855thebottleshop.com",
    ],
}

AUCTION_HOUSE_DOMAINS: list[str] = [
    "sothebys.com",
    "christies.com",
    "zachys.com",
    "ackerwines.com",
    "idealwine.com",
    "klwines.com",
]

SERPER_GL_MAP: dict[str, str] = {
    "CN": "hk",
    "HK": "hk",
    "US": "us",
    "UK": "uk",
    "FR": "fr",
    "DE": "de",
    "CH": "ch",
    "JP": "jp",
    "SG": "sg",
}


class BaseSearchProvider(ABC):
    provider_name: str

    @abstractmethod
    async def search(
        self,
        query: str,
        *,
        country_code: str = "HK",
        num_results: int = 8,
    ) -> list[SearchResultItem]:
        raise NotImplementedError


class SerperSearchProvider(BaseSearchProvider):
    """Primary public Search API: fast Google SERP snippets with site: precision."""

    provider_name = "serper"
    endpoint = "https://google.serper.dev/search"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def search(
        self,
        query: str,
        *,
        country_code: str = "HK",
        num_results: int = 8,
    ) -> list[SearchResultItem]:
        if not self._settings.serper_api_key:
            raise RuntimeError("SERPER_API_KEY is not configured")

        payload = {
            "q": query,
            "gl": SERPER_GL_MAP.get(country_code.upper(), "us"),
            "num": num_results,
        }
        headers = {
            "X-API-KEY": self._settings.serper_api_key,
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(self.endpoint, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        items: list[SearchResultItem] = []
        for row in data.get("organic", []):
            link = str(row.get("link", ""))
            domain = link.split("/")[2] if "://" in link and len(link.split("/")) > 2 else ""
            items.append(
                SearchResultItem(
                    title=str(row.get("title", "")),
                    url=link,
                    snippet=str(row.get("snippet", "")),
                    source_domain=domain,
                    price_hint=str(row["priceRange"]) if "priceRange" in row else None,
                    currency_hint=str(row["currency"]) if "currency" in row else None,
                )
            )
        return items


class TavilySearchProvider(BaseSearchProvider):
    """Optional secondary Search API for deeper snippet extraction and editorial news."""

    provider_name = "tavily"
    endpoint = "https://api.tavily.com/search"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def search(
        self,
        query: str,
        *,
        country_code: str = "HK",
        num_results: int = 8,
    ) -> list[SearchResultItem]:
        if not self._settings.tavily_api_key:
            raise RuntimeError("TAVILY_API_KEY is not configured")

        payload = {
            "api_key": self._settings.tavily_api_key,
            "query": query,
            "max_results": num_results,
            "search_depth": "basic",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(self.endpoint, json=payload)
            resp.raise_for_status()
            data = resp.json()

        items: list[SearchResultItem] = []
        for row in data.get("results", []):
            link = str(row.get("url", ""))
            domain = link.split("/")[2] if "://" in link and len(link.split("/")) > 2 else ""
            items.append(
                SearchResultItem(
                    title=str(row.get("title", "")),
                    url=link,
                    snippet=str(row.get("content", "")),
                    source_domain=domain,
                )
            )
        return items


class MockSearchProvider(BaseSearchProvider):
    provider_name = "mock"

    async def search(
        self,
        query: str,
        *,
        country_code: str = "HK",
        num_results: int = 8,
    ) -> list[SearchResultItem]:
        return [
            SearchResultItem(
                title=f"Mock Wine-Searcher Result for {query}",
                url="https://www.wine-searcher.com/find/mock-wine",
                snippet="Avg. Price (ex-tax) $350 / 750ml",
                source_domain="www.wine-searcher.com",
                price_hint="350",
                currency_hint="USD",
            )
        ]


def get_search_provider(
    override: str | None = None,
    settings: Settings | None = None,
) -> BaseSearchProvider:
    cfg = settings or get_settings()
    name = (override or cfg.search_default_provider).lower()
    if name == "serper":
        return SerperSearchProvider(cfg)
    if name == "tavily":
        return TavilySearchProvider(cfg)
    if name == "mock":
        return MockSearchProvider()
    raise ValueError(f"Unsupported search provider: {name}")
