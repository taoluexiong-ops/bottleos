"""Live RSS/Atom editorial fetcher & three-region classifier for BottleOS Journal (Gate 4)."""

import asyncio
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EditorialFeedItem
from app.services.editorial.sources import DAILY_EDITORIAL_SOURCES, EditorialSource

HTML_TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")

REGION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "burgundy": (
        "burgundy", "bourgogne", "chablis", "meursault", "puligny", "chassagne",
        "montrachet", "gevrey", "chambertin", "chambolle", "musigny", "vosne",
        "romanée", "romanee", "cote de nuits", "côte de nuits", "cote de beaune",
        "côte de beaune", "beaune", "nuits-saint-georges", "volnay", "pommard",
        "corton", "morey", "vougeot", "hospices de beaune", "pinot noir",
    ),
    "bordeaux": (
        "bordeaux", "pauillac", "margaux", "saint-julien", "saint-estèphe",
        "saint-estephe", "pomerol", "saint-émilion", "saint-emilion", "pessac",
        "graves", "sauternes", "médoc", "medoc", "en primeur", "lafite",
        "latour", "mouton", "haut-brion", "petrus", "pétrus", "cheval blanc",
        "yquem", "château", "chateau",
    ),
    "champagne": (
        "champagne", "reims", "épernay", "epernay", "krug", "dom pérignon",
        "dom perignon", "cristal", "roederer", "salon", "bollinger", "pol roger",
        "taittinger", "selosse", "blanc de blancs", "côte des blancs", "cote des blancs",
        "montagne de reims", "disgorgement", "dégorgement", "champenois",
    ),
}


@dataclass
class SourceFetchReport:
    source_name: str
    rss_url: str
    status: str  # ok | error
    parsed_items: int
    relevant_items: int
    inserted_items: int
    error: str | None = None


def _clean_html(raw: str) -> str:
    txt = HTML_TAG_RE.sub(" ", raw or "")
    txt = html.unescape(txt)
    return WS_RE.sub(" ", txt).strip()


def _parse_pub_date(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(UTC)
    s = raw.strip()
    try:
        dt = parsedate_to_datetime(s)
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return datetime.now(UTC)


def _classify_regions(title: str, summary: str, source: EditorialSource) -> list[str]:
    """Match article against Burgundy/Bordeaux/Champagne keywords; keep specialist defaults."""
    blob = f"{title} {summary}".lower()
    matched = [
        region
        for region, kws in REGION_KEYWORDS.items()
        if any(kw in blob for kw in kws)
    ]
    if matched:
        return sorted(set(matched))
    # Specialist single-region sources default to their core region
    if len(source.regions) == 1:
        return [source.regions[0]]
    return []


def _classify_category(title: str, summary: str) -> str:
    blob = f"{title} {summary}".lower()
    if any(k in blob for k in ("vintage", "millésime", "millesime", "harvest", "vendanges", "en primeur", "report")):
        return "vintage_report"
    if any(k in blob for k in ("review", "tasting", "score", "notes", "dégustation", "degustation", "critic")):
        return "critic"
    return "news"


def _parse_rss_or_atom(xml_text: str, max_items: int = 15) -> list[dict[str, object]]:
    root = ET.fromstring(xml_text)
    entries: list[dict[str, object]] = []

    # RSS 2.0 <item>
    rss_items = root.findall(".//item")
    if rss_items:
        for el in rss_items[:max_items]:
            title = _clean_html(el.findtext("title") or "")
            link = (el.findtext("link") or "").strip()
            desc = _clean_html(el.findtext("description") or "")
            pub = _parse_pub_date(el.findtext("pubDate") or el.findtext("{http://purl.org/dc/elements/1.1/}date"))
            if title and link.startswith("http"):
                entries.append({"title": title, "url": link, "summary": desc or title, "published_at": pub})
        return entries

    # Atom <entry>
    ns = "{http://www.w3.org/2005/Atom}"
    for el in root.findall(f".//{ns}entry")[:max_items]:
        title = _clean_html(el.findtext(f"{ns}title") or "")
        link = ""
        for lnk in el.findall(f"{ns}link"):
            href = lnk.attrib.get("href", "")
            if href.startswith("http"):
                link = href
                break
        summary = _clean_html(el.findtext(f"{ns}summary") or el.findtext(f"{ns}content") or "")
        pub = _parse_pub_date(el.findtext(f"{ns}published") or el.findtext(f"{ns}updated"))
        if title and link:
            entries.append({"title": title, "url": link, "summary": summary or title, "published_at": pub})
    return entries


async def fetch_source_articles(
    client: httpx.AsyncClient,
    source: EditorialSource,
    max_per_source: int = 10,
) -> tuple[SourceFetchReport, list[dict[str, object]]]:
    try:
        resp = await client.get(source.rss_url)
        resp.raise_for_status()
        parsed = _parse_rss_or_atom(resp.text, max_items=max_per_source)
    except Exception as exc:
        return (
            SourceFetchReport(
                source_name=source.name,
                rss_url=source.rss_url,
                status="error",
                parsed_items=0,
                relevant_items=0,
                inserted_items=0,
                error=f"{type(exc).__name__}: {str(exc)[:120]}",
            ),
            [],
        )

    rows_to_insert: list[dict[str, object]] = []
    for entry in parsed:
        title = str(entry["title"])[:320]
        summary = str(entry["summary"])[:1200]
        regions = _classify_regions(title, summary, source)
        if not regions:
            continue
        rows_to_insert.append(
            {
                "region_tags": regions,
                "category": _classify_category(title, summary),
                "title_cn": title,
                "title_tw": title,
                "title_en": title,
                "summary_cn": summary,
                "summary_tw": summary,
                "summary_en": summary,
                "key_points_json": [summary[:220]],
                "body_paragraphs_json": [summary],
                "source_name": source.name[:120],
                "source_url": str(entry["url"]),
                "published_at": entry["published_at"],
            }
        )

    report = SourceFetchReport(
        source_name=source.name,
        rss_url=source.rss_url,
        status="ok",
        parsed_items=len(parsed),
        relevant_items=len(rows_to_insert),
        inserted_items=0,
    )
    return report, rows_to_insert


async def sync_editorial_feeds(
    db: AsyncSession,
    *,
    sources: list[EditorialSource] | None = None,
    max_per_source: int = 10,
) -> list[SourceFetchReport]:
    """Fetch all verified RSS sources concurrently and upsert unique articles by source_url."""
    target_sources = sources or DAILY_EDITORIAL_SOURCES
    async with httpx.AsyncClient(
        timeout=12.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (compatible; BottleOSBot/1.0)"},
    ) as client:
        fetched = await asyncio.gather(
            *(fetch_source_articles(client, src, max_per_source=max_per_source) for src in target_sources)
        )

    reports: list[SourceFetchReport] = []
    for report, rows in fetched:
        inserted = 0
        for row in rows:
            stmt = (
                insert(EditorialFeedItem)
                .values(**row)
                .on_conflict_do_nothing(index_elements=["source_url"])
            )
            res = await db.execute(stmt)
            if res.rowcount and res.rowcount > 0:
                inserted += 1
        report.inserted_items = inserted
        reports.append(report)

    await db.commit()
    return reports
