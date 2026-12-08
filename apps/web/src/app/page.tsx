"use client";

import {
  BottleOSClient,
  type BiodynamicCalendarResponse,
  type EditorialFeedItem,
  type IngestParseResponse,
  type ParsedWineItem,
  type SommelierEvaluation,
  type WinePricingResult,
} from "@bottleos/api-client";
import {
  BIODYNAMIC_LABELS,
  COUNTRY_LIST,
  SUPPORTED_COUNTRIES,
  type CountryCode,
} from "@bottleos/shared-utils";
import {
  BookmarkPlus,
  Camera,
  Check,
  ExternalLink,
  FileSpreadsheet,
  Flower2,
  Leaf,
  RefreshCw,
  Sparkles,
  Sprout,
  Sun,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

function BiodynamicIcon({ type }: { type: string }) {
  switch (type) {
    case "fruit":
      return <Sun strokeWidth={1.5} className="w-4 h-4 text-[var(--accent-champagne)]" />;
    case "flower":
      return <Flower2 strokeWidth={1.5} className="w-4 h-4 text-[var(--semantic-value)]" />;
    case "leaf":
      return <Leaf strokeWidth={1.5} className="w-4 h-4 text-[var(--text-secondary)]" />;
    default:
      return <Sprout strokeWidth={1.5} className="w-4 h-4 text-[var(--semantic-caution)]" />;
  }
}

interface LiveWineCard {
  item: ParsedWineItem;
  pricing?: WinePricingResult;
  sommelier?: SommelierEvaluation;
  doubleCheckedReason?: string;
  doubleChecking?: boolean;
  archived?: boolean;
}

export default function DiscoverPage() {
  const [country, setCountry] = useState<CountryCode>("CN");
  const [query, setQuery] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [providerMode, setProviderMode] = useState<"mock" | "gemini" | "openai">("mock");
  const [biodynamic, setBiodynamic] = useState<BiodynamicCalendarResponse | null>(null);
  const [showCalendar, setShowCalendar] = useState(false);
  const [feed, setFeed] = useState<EditorialFeedItem[]>([]);

  // Parse & Stream state
  const [loadingParse, setLoadingParse] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [previewResponse, setPreviewResponse] = useState<IngestParseResponse | null>(null);
  const [selectedIndexes, setSelectedIndexes] = useState<Set<number>>(new Set());
  const [cards, setCards] = useState<LiveWineCard[]>([]);

  const photoInputRef = useRef<HTMLInputElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const client = useMemo(() => new BottleOSClient(API_BASE), []);

  useEffect(() => {
    let cancelled = false;
    client
      .getBiodynamicCalendar(country, 7)
      .then((d) => !cancelled && setBiodynamic(d))
      .catch(() => !cancelled && setBiodynamic(null));
    return () => {
      cancelled = true;
    };
  }, [client, country]);

  useEffect(() => {
    let cancelled = false;
    client
      .getEditorialFeed()
      .then((d) => !cancelled && setFeed(d))
      .catch(() => !cancelled && setFeed([]));
    return () => {
      cancelled = true;
    };
  }, [client]);

  async function runStreamForItems(items: ParsedWineItem[], scanSessionId?: string | null) {
    setStreaming(true);
    setPreviewResponse(null);
    const ordered = [...items].sort((a, b) => a.tier - b.tier || a.official_name_fr.localeCompare(b.official_name_fr));
    setCards(ordered.map((item) => ({ item })));

    const savedCurrency =
      typeof window !== "undefined"
        ? window.localStorage.getItem("bottleos_currency") || undefined
        : undefined;

    try {
      await client.analyzeStream(
        {
          scan_session_id: scanSessionId ?? null,
          country_code: country,
          display_currency: savedCurrency,
          items: ordered,
        },
        {
          onItemPriced: ({ index, pricing }) => {
            setCards((prev) =>
              prev.map((c, idx) => (idx === index ? { ...c, pricing } : c)),
            );
          },
          onItemSommelier: ({ index, sommelier }) => {
            setCards((prev) =>
              prev.map((c, idx) => (idx === index ? { ...c, sommelier } : c)),
            );
          },
          onItemDoubleChecked: ({ index, reason, pricing }) => {
            setCards((prev) =>
              prev.map((c, idx) =>
                idx === index ? { ...c, pricing, doubleCheckedReason: reason } : c,
              ),
            );
          },
        },
        providerMode === "mock" ? "mock" : "serper",
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "流式查价失败");
    } finally {
      setStreaming(false);
    }
  }

  async function handleSubmit() {
    if (!query.trim() && !selectedFile) return;
    setErrorMsg(null);
    setLoadingParse(true);
    setCards([]);
    setPreviewResponse(null);

    try {
      const parsed = await client.parseInput({
        text: query.trim() || undefined,
        file: selectedFile ?? undefined,
        countryCode: country,
        llmProvider: providerMode,
      });

      if (parsed.items.length === 0) {
        setErrorMsg("未能识别出有效的勃艮第 / 波尔多 / 香槟酒款，请补充更完整名称。");
        return;
      }

      if (parsed.requires_selection) {
        setPreviewResponse(parsed);
        const defaultSet = new Set<number>();
        parsed.items.forEach((it, idx) => {
          if (it.tier <= 2 && it.region !== "other") defaultSet.add(idx);
        });
        setSelectedIndexes(defaultSet);
      } else {
        await runStreamForItems(parsed.items, parsed.scan_session_id);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "解析失败");
    } finally {
      setLoadingParse(false);
    }
  }

  async function handleDoubleCheck(idx: number) {
    const card = cards[idx];
    const vintageId = card?.item.wine_vintage_id;
    if (!vintageId) return;
    setCards((prev) => prev.map((c, i) => (i === idx ? { ...c, doubleChecking: true } : c)));
    try {
      const updated = await client.doubleCheckWine(
        vintageId,
        country,
        card.item.menu_price ?? undefined,
        card.item.menu_currency ?? undefined,
      );
      setCards((prev) =>
        prev.map((c, i) =>
          i === idx
            ? { ...c, pricing: updated, doubleChecking: false, doubleCheckedReason: "manual" }
            : c,
        ),
      );
    } catch {
      setCards((prev) => prev.map((c, i) => (i === idx ? { ...c, doubleChecking: false } : c)));
    }
  }

  async function handleSaveArchive(idx: number) {
    const card = cards[idx];
    if (!card?.item.wine_vintage_id) return;
    try {
      await client.createArchive({
        wine_vintage_id: card.item.wine_vintage_id,
        country_code: country,
        paid_price: card.item.menu_price ?? undefined,
        paid_currency: card.item.menu_currency ?? SUPPORTED_COUNTRIES[country].currency,
      });
      setCards((prev) => prev.map((c, i) => (i === idx ? { ...c, archived: true } : c)));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "收录 Archive 失败");
    }
  }

  const currentType = biodynamic?.current?.day_type ?? "fruit";
  const bioInfo = BIODYNAMIC_LABELS[currentType];

  return (
    <div className="space-y-10">
      {/* Top Bar: Biodynamic Left | Compact Location Right Corner */}
      <section className="flex items-center justify-between gap-3 px-4 py-2.5 rounded-full bg-[var(--bg-elevated)] border border-[var(--border-hairline)]">
        <button
          type="button"
          onClick={() => setShowCalendar((v) => !v)}
          className="flex items-center gap-2 min-w-0 flex-1 text-left text-sm text-[var(--text-primary)] hover:opacity-80 transition-opacity cursor-pointer"
        >
          <BiodynamicIcon type={currentType} />
          <span className="tabular-nums truncate">
            {biodynamic?.summary_banner || `${bioInfo.cn} · 生物动力日历`}
          </span>
        </button>

        <div className="h-3.5 w-px bg-[var(--border-hairline)] shrink-0" />

        <div className="flex items-center gap-1.5 shrink-0">
          <select
            aria-label="选择所在地"
            value={country}
            onChange={(e) => setCountry(e.target.value as CountryCode)}
            className="bg-transparent text-sm font-medium text-[var(--text-primary)] tabular-nums focus:outline-none cursor-pointer"
          >
            {COUNTRY_LIST.map((c) => (
              <option key={c.code} value={c.code}>
                {c.code}
              </option>
            ))}
          </select>
        </div>
      </section>

      {showCalendar && biodynamic && (
        <section className="editorial-card px-5 py-4 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-2.5">
            <span className="editorial-label">Biodynamic · 未来 7 日 ({biodynamic.timezone})</span>
            <span className="text-xs text-[var(--text-secondary)]">Maria Thun 本地星历</span>
          </div>
          <div className="divide-y divide-[var(--border-hairline)]">
            {biodynamic.slots.slice(0, 7).map((slot) => {
              const info = BIODYNAMIC_LABELS[slot.day_type];
              return (
                <div
                  key={slot.start_time_utc}
                  className="grid grid-cols-[96px_76px_1fr] sm:grid-cols-[96px_76px_150px_1fr] items-center h-11 gap-3 text-xs"
                >
                  <span className="tabular-nums font-medium truncate">
                    {slot.start_time_local.slice(5, 10)}
                  </span>
                  <span className="inline-flex items-center gap-1.5 font-medium whitespace-nowrap">
                    <BiodynamicIcon type={slot.day_type} />
                    <span>{info.cn}</span>
                  </span>
                  <span className="tabular-nums text-[var(--text-secondary)] whitespace-nowrap">
                    {slot.start_time_local.slice(11, 16)} – {slot.end_time_local.slice(11, 16)}
                  </span>
                  <span className="hidden sm:block text-right text-[var(--text-secondary)] truncate">
                    {info.hint}
                  </span>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Core Omni-Input Center */}
      <section className="space-y-4 pt-2">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <p className="editorial-label">Burgundy · Bordeaux · Champagne</p>
            <h1 className="font-editorial text-3xl sm:text-4xl font-medium text-[var(--text-primary)]">
              Wine Menu Copilot
              <br />
              <span className="text-2xl sm:text-3xl">酒单核查与选酒决策</span>
            </h1>
          </div>

          <div className="flex items-center gap-1.5 text-xs">
            <span className="editorial-label mr-1">Engine</span>
            {(["mock", "gemini", "openai"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setProviderMode(m)}
                className={`px-2.5 py-1 rounded-[var(--radius-sm)] border text-xs transition-colors cursor-pointer ${
                  providerMode === m
                    ? "border-[var(--accent-burgundy)] text-[var(--accent-burgundy)] bg-[var(--bg-surface)]"
                    : "border-[var(--border-hairline)] text-[var(--text-secondary)]"
                }`}
              >
                {m === "mock" ? "Demo" : m === "gemini" ? "Gemini" : "GPT"}
              </button>
            ))}
          </div>
        </div>

        <div className="editorial-card p-4 sm:p-5 space-y-4">
          <textarea
            rows={3}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入单款酒名（如 Krug 171、DRC RSV 2019、拉菲 2018），或粘贴多行餐厅酒单..."
            className="w-full resize-none bg-[var(--bg-elevated)] rounded-[var(--radius-md)] px-4 py-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] focus:outline-none focus:ring-1 focus:ring-[var(--accent-burgundy)]"
          />

          {selectedFile && (
            <div className="flex items-center justify-between px-3 py-2 rounded-[var(--radius-sm)] bg-[var(--bg-elevated)] text-xs">
              <span>已选择文件：{selectedFile.name}</span>
              <button
                type="button"
                onClick={() => setSelectedFile(null)}
                className="text-[var(--semantic-caution)] cursor-pointer"
              >
                移除
              </button>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <input
                ref={photoInputRef}
                type="file"
                accept="image/*"
                capture="environment"
                className="hidden"
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
              />
              <input
                ref={fileInputRef}
                type="file"
                accept=".xlsx,.xls,.csv,.pdf"
                className="hidden"
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
              />
              <button
                type="button"
                onClick={() => photoInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)] border border-[var(--border-hairline)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
              >
                <Camera strokeWidth={1.5} className="w-4 h-4" />
                <span>拍照 / 相册</span>
              </button>
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)] border border-[var(--border-hairline)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
              >
                <FileSpreadsheet strokeWidth={1.5} className="w-4 h-4" />
                <span>Excel / PDF</span>
              </button>
            </div>

            <button
              type="button"
              disabled={(!query.trim() && !selectedFile) || loadingParse || streaming}
              onClick={handleSubmit}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-[var(--radius-md)] bg-[var(--accent-burgundy)] text-white text-sm font-medium disabled:opacity-40 transition-opacity cursor-pointer"
            >
              <Sparkles strokeWidth={1.5} className="w-4 h-4" />
              <span>{loadingParse ? "解析中..." : streaming ? "核查中..." : "核查行情"}</span>
            </button>
          </div>

          {errorMsg && <p className="text-xs text-[var(--semantic-caution)]">{errorMsg}</p>}
          {SUPPORTED_COUNTRIES[country].pricingNote && (
            <p className="text-xs text-[var(--text-secondary)]">
              {SUPPORTED_COUNTRIES[country].pricingNote}
            </p>
          )}
        </div>
      </section>

      {/* Large Wine List (>15) Selection Preview */}
      {previewResponse && (
        <section className="editorial-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-hairline)] pb-3">
            <div>
              <p className="editorial-label">Layer 1 Preview · 共识别 {previewResponse.total_count} 款</p>
              <p className="text-sm text-[var(--text-secondary)]">
                Tier 1: {previewResponse.tier_breakdown.tier1_count} · Tier 2:{" "}
                {previewResponse.tier_breakdown.tier2_count} · Tier 3:{" "}
                {previewResponse.tier_breakdown.tier3_count}
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                const chosen = previewResponse.items.filter((_, idx) => selectedIndexes.has(idx));
                if (chosen.length > 0) runStreamForItems(chosen, previewResponse.scan_session_id);
              }}
              className="px-4 py-2 rounded-[var(--radius-md)] bg-[var(--accent-burgundy)] text-white text-xs font-medium cursor-pointer"
            >
              核查已选 {selectedIndexes.size} 款
            </button>
          </div>

          <div className="max-h-72 overflow-y-auto divide-y divide-[var(--border-hairline)]">
            {previewResponse.items.map((it, idx) => (
              <label key={`${it.official_name_fr}-${idx}`} className="py-2 flex items-center justify-between gap-3 text-sm cursor-pointer">
                <div className="flex items-center gap-2.5">
                  <input
                    type="checkbox"
                    checked={selectedIndexes.has(idx)}
                    onChange={(e) => {
                      const next = new Set(selectedIndexes);
                      if (e.target.checked) next.add(idx);
                      else next.delete(idx);
                      setSelectedIndexes(next);
                    }}
                  />
                  <span className="font-editorial text-base">{it.official_name_fr}</span>
                  <span className="tabular-nums text-xs text-[var(--text-secondary)]">{it.vintage}</span>
                </div>
                <span className="editorial-label">Tier {it.tier}</span>
              </label>
            ))}
          </div>
        </section>
      )}

      {/* Live SSE Wine Cards */}
      {cards.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-baseline justify-between">
            <h2 className="font-editorial text-2xl font-medium">核查结果</h2>
            <span className="editorial-label">
              {streaming ? "Streaming Live..." : `${cards.length} Bottles`}
            </span>
          </div>

          <div className="space-y-4">
            {cards.map((card, idx) => {
              const p = card.pricing;
              const s = card.sommelier;
              const premiumPct =
                p?.markup_multiple !== null && p?.markup_multiple !== undefined
                  ? Math.round((p.markup_multiple - 1) * 100)
                  : null;
              const verdictColor =
                premiumPct !== null
                  ? premiumPct <= 0
                    ? "text-[var(--semantic-value)]"
                    : "text-[var(--semantic-caution)]"
                  : "text-[var(--text-secondary)]";

              return (
                <article key={`${card.item.official_name_fr}-${idx}`} className="editorial-card p-5 space-y-4">
                  {/* Header Row */}
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="editorial-label">{card.item.region}</span>
                        {card.item.tier === 1 && (
                          <span className="editorial-label text-[var(--accent-champagne)]">· Tier 1</span>
                        )}
                        {card.item.bottle_size_ml !== 750 && (
                          <span className="editorial-label text-[var(--semantic-caution)]">
                            · {card.item.bottle_size_ml}ml
                          </span>
                        )}
                        {card.item.is_second_wine && (
                          <span className="editorial-label text-[var(--semantic-caution)]">· 副牌</span>
                        )}
                      </div>
                      <h3 className="font-editorial text-2xl font-medium text-[var(--text-primary)]">
                        {card.item.official_name_fr}{" "}
                        <span className="tabular-nums text-[var(--text-secondary)]">{card.item.vintage}</span>
                      </h3>
                      {card.item.display_name_cn && (
                        <p className="text-xs text-[var(--text-secondary)]">{card.item.display_name_cn}</p>
                      )}
                    </div>

                    {/* Price & Premium Block */}
                    <div className="text-right space-y-1">
                      {p ? (
                        p.price_status === "no_public_price" ? (
                          <p className="text-xs text-[var(--text-secondary)]">暂无足够公开报价</p>
                        ) : (
                          <>
                            <p className="tabular-nums text-lg font-medium text-[var(--text-primary)]">
                              {p.display_currency} {p.market_avg_price?.toLocaleString("en-US")}
                            </p>
                            <p className={`tabular-nums text-xs font-medium ${verdictColor}`}>
                              {premiumPct !== null
                                ? `溢价程度 ${premiumPct > 0 ? `+${premiumPct}%` : `${premiumPct}%`}`
                                : `参考区间 ${p.market_min_price}–${p.market_max_price}`}
                            </p>
                            {card.doubleCheckedReason && (
                              <p className="text-[11px] text-[var(--semantic-value)]">已完成实时复核</p>
                            )}
                          </>
                        )
                      ) : (
                        <p className="text-xs text-[var(--text-secondary)]">查价中...</p>
                      )}
                    </div>
                  </div>

                  {/* Sommelier Insights */}
                  {s && (
                    <div className="pt-3 border-t border-[var(--border-hairline)] space-y-1.5 text-sm">
                      <p className="text-[var(--text-primary)]">{s.concise_insights}</p>
                      <p className="text-xs text-[var(--text-secondary)]">{s.pairing_and_decant}</p>
                      <p className="text-xs text-[var(--text-secondary)]">{s.biodynamic_note}</p>
                    </div>
                  )}

                  {/* Source Links & Actions */}
                  {p && (
                    <div className="pt-3 border-t border-[var(--border-hairline)] flex flex-wrap items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-3">
                        {p.quotes.slice(0, 3).map((q) => (
                          <a
                            key={q.source_url}
                            href={q.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] underline underline-offset-2"
                          >
                            <span className="tabular-nums">
                              {q.source_name}: {q.currency} {q.price_amount}
                            </span>
                            <ExternalLink strokeWidth={1.5} className="w-3 h-3" />
                          </a>
                        ))}
                      </div>

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={card.doubleChecking}
                          onClick={() => handleDoubleCheck(idx)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[var(--radius-sm)] border border-[var(--border-hairline)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                        >
                          <RefreshCw strokeWidth={1.5} className={`w-3.5 h-3.5 ${card.doubleChecking ? "animate-spin" : ""}`} />
                          <span>Double Check</span>
                        </button>
                        <button
                          type="button"
                          disabled={card.archived}
                          onClick={() => handleSaveArchive(idx)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-[var(--radius-sm)] border border-[var(--border-hairline)] text-xs text-[var(--accent-burgundy)] hover:bg-[var(--bg-elevated)] cursor-pointer"
                        >
                          {card.archived ? (
                            <>
                              <Check strokeWidth={1.5} className="w-3.5 h-3.5" />
                              <span>已收录</span>
                            </>
                          ) : (
                            <>
                              <BookmarkPlus strokeWidth={1.5} className="w-3.5 h-3.5" />
                              <span>收录 Archive</span>
                            </>
                          )}
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </section>
      )}

      {/* Below the Fold: Curated Editorial Journal */}
      <section className="space-y-4 pt-6 border-t border-[var(--border-hairline)]">
        <div className="flex items-baseline justify-between">
          <h2 className="font-editorial text-2xl font-medium">Journal · 三大产区精选</h2>
          <span className="editorial-label">Burgundy · Bordeaux · Champagne</span>
        </div>
        <div className="space-y-3">
          {feed.map((item) => (
            <article key={item.id} className="editorial-card p-5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="editorial-label text-[var(--accent-champagne)]">
                  {item.region_tags.join(" · ")} · {item.category}
                </span>
                <span className="text-xs text-[var(--text-secondary)]">{item.source_name}</span>
              </div>
              <h3 className="font-editorial text-xl font-medium">{item.title_cn}</h3>
              <p className="text-sm text-[var(--text-secondary)]">{item.summary_cn}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
