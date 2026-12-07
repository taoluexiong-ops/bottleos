"use client";

import {
  BIODYNAMIC_LABELS,
  COUNTRY_LIST,
  SUPPORTED_COUNTRIES,
  validateFreeSearchInput,
  type CountryCode,
} from "@bottleos/shared-utils";
import { BottleOSClient, type BiodynamicCalendarResponse } from "@bottleos/api-client";
import { Camera, FileSpreadsheet, Flower2, Leaf, Sprout, Sun, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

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

export default function DiscoverPage() {
  const [country, setCountry] = useState<CountryCode>("CN");
  const [query, setQuery] = useState("");
  const [biodynamic, setBiodynamic] = useState<BiodynamicCalendarResponse | null>(null);
  const [showCalendar, setShowCalendar] = useState(false);

  const client = useMemo(() => new BottleOSClient(API_BASE), []);
  const validation = useMemo(() => (query ? validateFreeSearchInput(query) : null), [query]);

  useEffect(() => {
    let cancelled = false;
    client
      .getBiodynamicCalendar(country, 7)
      .then((data) => {
        if (!cancelled) setBiodynamic(data);
      })
      .catch(() => {
        if (!cancelled) setBiodynamic(null);
      });
    return () => {
      cancelled = true;
    };
  }, [client, country]);

  const currentType = biodynamic?.current?.day_type ?? "fruit";
  const bioInfo = BIODYNAMIC_LABELS[currentType];

  return (
    <div className="space-y-10">
      {/* Top Bar: Country Selector | Biodynamic Day */}
      <section className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] border border-[var(--border-hairline)]">
        <div className="flex items-center gap-2.5">
          <span className="editorial-label">Market</span>
          <select
            aria-label="选择国家或地区"
            value={country}
            onChange={(e) => setCountry(e.target.value as CountryCode)}
            className="bg-transparent text-sm font-medium text-[var(--text-primary)] focus:outline-none cursor-pointer"
          >
            {COUNTRY_LIST.map((c) => (
              <option key={c.code} value={c.code}>
                {c.code} · {c.nameCn} ({c.currency})
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          onClick={() => setShowCalendar((v) => !v)}
          className="flex items-center gap-2 text-sm text-[var(--text-primary)] hover:opacity-80 transition-opacity cursor-pointer"
        >
          <BiodynamicIcon type={currentType} />
          <span className="tabular-nums">
            {biodynamic?.summary_banner || `${bioInfo.cn} · 生物动力日历`}
          </span>
        </button>
      </section>

      {showCalendar && biodynamic && (
        <section className="editorial-card p-5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="editorial-label">Biodynamic Calendar · {biodynamic.timezone}</span>
            <span className="text-xs text-[var(--text-secondary)]">{bioInfo.hint}</span>
          </div>
          <div className="divide-y divide-[var(--border-hairline)]">
            {biodynamic.slots.slice(0, 6).map((slot) => {
              const info = BIODYNAMIC_LABELS[slot.day_type];
              return (
                <div key={slot.start_time_utc} className="py-2.5 flex items-center justify-between text-sm">
                  <div className="flex items-center gap-2.5">
                    <BiodynamicIcon type={slot.day_type} />
                    <span className="font-medium">{info.cn}</span>
                    <span className="text-xs text-[var(--text-secondary)]">{slot.zodiac_sign}</span>
                  </div>
                  <span className="tabular-nums text-xs text-[var(--text-secondary)]">
                    {slot.start_time_local.slice(5, 16).replace("T", " ")} →{" "}
                    {slot.end_time_local.slice(5, 16).replace("T", " ")}
                  </span>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Core Omni-Input Center */}
      <section className="space-y-4 pt-4">
        <div className="space-y-1.5">
          <p className="editorial-label">Burgundy · Bordeaux · Champagne</p>
          <h1 className="font-editorial text-3xl sm:text-4xl font-medium text-[var(--text-primary)]">
            精品酒单核查与侍酒决策
          </h1>
        </div>

        <div className="editorial-card p-4 sm:p-5 space-y-4">
          <textarea
            rows={3}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="输入单款酒名（如 Krug 171、DRC RSV 2019、拉菲 2018），或粘贴多行餐厅酒单..."
            className="w-full resize-none bg-[var(--bg-elevated)] rounded-[var(--radius-md)] px-4 py-3 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] focus:outline-none focus:ring-1 focus:ring-[var(--accent-burgundy)]"
          />

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)] border border-[var(--border-hairline)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors"
                title="Sprint 2 接入 VLM 酒单拍照识别"
              >
                <Camera strokeWidth={1.5} className="w-4 h-4" />
                <span>拍照 / 相册</span>
              </button>
              <button
                type="button"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[var(--radius-md)] border border-[var(--border-hairline)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition-colors"
                title="Sprint 2 接入 Excel / PDF 批量核查"
              >
                <FileSpreadsheet strokeWidth={1.5} className="w-4 h-4" />
                <span>Excel / PDF</span>
              </button>
            </div>

            <button
              type="button"
              disabled={!query.trim()}
              className="inline-flex items-center gap-2 px-5 py-2 rounded-[var(--radius-md)] bg-[var(--accent-burgundy)] text-white text-sm font-medium disabled:opacity-40 transition-opacity cursor-pointer"
            >
              <Sparkles strokeWidth={1.5} className="w-4 h-4" />
              <span>核查行情</span>
            </button>
          </div>

          {validation && !validation.valid && (
            <p className="text-xs text-[var(--semantic-caution)]">{validation.reason}</p>
          )}
          {SUPPORTED_COUNTRIES[country].pricingNote && (
            <p className="text-xs text-[var(--text-secondary)]">
              {SUPPORTED_COUNTRIES[country].pricingNote}
            </p>
          )}
        </div>
      </section>

      {/* Below the Fold: Curated Journal Placeholder */}
      <section className="space-y-4 pt-4 border-t border-[var(--border-hairline)]">
        <div className="flex items-baseline justify-between">
          <h2 className="font-editorial text-2xl font-medium">Journal · 三大产区精选</h2>
          <span className="editorial-label">Sprint 3 Live Feed</span>
        </div>
        <div className="editorial-card p-5 space-y-2">
          <span className="editorial-label text-[var(--accent-champagne)]">Burgundy · Vintage Report</span>
          <h3 className="font-editorial text-xl font-medium">
            2022 勃艮第红白装瓶后初评：阳光丰沛却保持罕见纯净张力
          </h3>
          <p className="text-sm text-[var(--text-secondary)]">
            夜丘与伯恩丘核心名庄在装瓶后展现出超越预期的酸度骨架，多数一级园已具备早期亲和力，特级园建议窖藏 8–15 年。
          </p>
        </div>
      </section>
    </div>
  );
}
