"use client";

import { BottleOSClient, type ArchiveItem } from "@bottleos/api-client";
import { BIODYNAMIC_LABELS } from "@bottleos/shared-utils";
import { Download, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export default function ArchivePage() {
  const client = useMemo(() => new BottleOSClient(API_BASE), []);
  const [items, setItems] = useState<ArchiveItem[]>([]);
  const [regionFilter, setRegionFilter] = useState("");
  const [vintageFilter, setVintageFilter] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  const [wineQuery, setWineQuery] = useState("");
  const [paidPrice, setPaidPrice] = useState("");
  const [userRating, setUserRating] = useState("");
  const [userNotes, setUserNotes] = useState("");
  const [consumedAt, setConsumedAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [submitting, setSubmitting] = useState(false);

  const loadArchives = useCallback(async () => {
    try {
      const data = await client.listArchives(regionFilter ? { region: regionFilter } : undefined);
      setItems(data);
    } catch {
      setItems([]);
    }
  }, [client, regionFilter]);

  useEffect(() => {
    loadArchives();
  }, [loadArchives]);

  const availableVintages = useMemo(() => {
    const uniq = Array.from(
      new Set(items.map((i) => (/^\d{4}$/.test(i.vintage) ? i.vintage : "NV"))),
    );
    return uniq.sort((a, b) => (a === "NV" ? 1 : b === "NV" ? -1 : Number(b) - Number(a)));
  }, [items]);

  const visibleItems = useMemo(() => {
    if (!vintageFilter) return items;
    return items.filter((i) => (/^\d{4}$/.test(i.vintage) ? i.vintage : "NV") === vintageFilter);
  }, [items, vintageFilter]);

  async function handleCreate() {
    if (!wineQuery.trim()) return;
    setSubmitting(true);
    try {
      await client.createArchive({
        wine_query: wineQuery.trim(),
        country_code: "CN",
        consumed_at: new Date(consumedAt).toISOString(),
        paid_price: paidPrice ? Number(paidPrice) : undefined,
        paid_currency: "CNY",
        user_rating: userRating ? Number(userRating) : undefined,
        user_notes: userNotes.trim() || undefined,
      });
      setWineQuery("");
      setPaidPrice("");
      setUserRating("");
      setUserNotes("");
      setShowAdd(false);
      await loadArchives();
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: string) {
    await client.deleteArchive(id);
    setItems((prev) => prev.filter((i) => i.id !== id));
  }

  return (
    <div className="space-y-6">
      <div className="space-y-1 border-b border-[var(--border-hairline)] pb-4">
        <p className="editorial-label">Personal Tasting Cellar</p>
        <h1 className="font-editorial text-3xl sm:text-4xl font-medium text-[var(--text-primary)]">
          <span className="block whitespace-nowrap">Private Wine Archive</span>
          <span className="block text-2xl sm:text-3xl text-[var(--text-primary)]/90 whitespace-nowrap mt-0.5">
            个人酒簿与品饮档案
          </span>
        </h1>
      </div>

      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-[var(--text-secondary)] tabular-nums">已收录 {items.length} 瓶</p>
        <div className="flex items-center gap-2">
          <a
            href={`${API_BASE}/api/v1/archives/export?fmt=csv`}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-full border border-[var(--border-hairline)] text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <Download strokeWidth={1.5} className="w-3.5 h-3.5" />
            <span>导出 CSV</span>
          </a>
          <button
            type="button"
            onClick={() => setShowAdd((v) => !v)}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[var(--accent-burgundy)] text-white text-sm font-medium cursor-pointer"
          >
            <Plus strokeWidth={1.5} className="w-4 h-4" />
            <span>记录一瓶</span>
          </button>
        </div>
      </div>

      {/* Region & Vintage Filters */}
      <div className="flex flex-wrap items-center gap-2">
        {[
          { key: "", label: "全部产区" },
          { key: "burgundy", label: "勃艮第" },
          { key: "bordeaux", label: "波尔多" },
          { key: "champagne", label: "香槟" },
        ].map((f) => (
          <button
            key={f.key}
            type="button"
            onClick={() => setRegionFilter(f.key)}
            className={`px-3 py-1 rounded-full text-xs border transition-colors cursor-pointer ${
              regionFilter === f.key
                ? "border-[var(--accent-burgundy)] text-[var(--accent-burgundy)] bg-[var(--bg-surface)]"
                : "border-[var(--border-hairline)] text-[var(--text-secondary)]"
            }`}
          >
            {f.label}
          </button>
        ))}

        <select
          aria-label="按年份筛选"
          value={vintageFilter}
          onChange={(e) => setVintageFilter(e.target.value)}
          className="px-3 py-1 rounded-full text-xs border border-[var(--border-hairline)] bg-[var(--bg-surface)] text-[var(--text-primary)] tabular-nums cursor-pointer"
        >
          <option value="">全部年份</option>
          {availableVintages.map((v) => (
            <option key={v} value={v}>
              {v === "NV" ? "NV（无年份）" : v}
            </option>
          ))}
        </select>
      </div>

      {/* Add Form */}
      {showAdd && (
        <div className="editorial-card p-5 space-y-3">
          <p className="editorial-label">新增品饮记录（自动补全市场均价与开瓶生物动力日）</p>
          <input
            value={wineQuery}
            onChange={(e) => setWineQuery(e.target.value)}
            placeholder="酒款名称与年份（如 Krug 171、拉菲 2018）"
            className="w-full px-3 py-2 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] text-sm focus:outline-none"
          />
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <input
              type="datetime-local"
              value={consumedAt}
              onChange={(e) => setConsumedAt(e.target.value)}
              className="px-3 py-2 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] text-sm tabular-nums"
            />
            <input
              type="number"
              value={paidPrice}
              onChange={(e) => setPaidPrice(e.target.value)}
              placeholder="实际入手/餐厅价（选填）"
              className="px-3 py-2 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] text-sm tabular-nums"
            />
            <input
              type="number"
              value={userRating}
              onChange={(e) => setUserRating(e.target.value)}
              placeholder="个人评分 0-100（选填）"
              className="px-3 py-2 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] text-sm tabular-nums"
            />
          </div>
          <textarea
            rows={2}
            value={userNotes}
            onChange={(e) => setUserNotes(e.target.value)}
            placeholder="品饮笔记（选填）"
            className="w-full px-3 py-2 rounded-[var(--radius-md)] bg-[var(--bg-elevated)] text-sm focus:outline-none"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAdd(false)}
              className="px-3 py-1.5 text-xs text-[var(--text-secondary)] cursor-pointer"
            >
              取消
            </button>
            <button
              type="button"
              disabled={submitting || !wineQuery.trim()}
              onClick={handleCreate}
              className="px-4 py-1.5 rounded-[var(--radius-md)] bg-[var(--accent-burgundy)] text-white text-xs font-medium disabled:opacity-40 cursor-pointer"
            >
              {submitting ? "保存中..." : "保存到 Archive"}
            </button>
          </div>
        </div>
      )}

      {/* Archive List */}
      {visibleItems.length === 0 ? (
        <div className="editorial-card p-8 text-center space-y-2">
          <p className="font-editorial text-xl">尚未收录品饮记录</p>
          <p className="text-sm text-[var(--text-secondary)]">
            可在 Tab 1 核查酒款后一键点击「收录酒簿」，或点击右上角「记录一瓶」手动录入。
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {visibleItems.map((item) => {
            const bio = BIODYNAMIC_LABELS[item.biodynamic_day_type];
            return (
              <article key={item.id} className="editorial-card p-5 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="editorial-label">
                      {item.region} · {bio.cn} · {item.consumed_at.slice(0, 10)}
                    </p>
                    <h2 className="font-editorial text-2xl font-medium">
                      {item.official_name_fr}{" "}
                      <span className="tabular-nums text-[var(--text-secondary)]">{item.vintage}</span>
                    </h2>
                    <p className="text-xs text-[var(--text-secondary)]">{item.display_name_cn}</p>
                  </div>
                  <div className="text-right space-y-1">
                    {item.user_rating !== null && item.user_rating !== undefined && (
                      <p className="tabular-nums text-lg font-medium text-[var(--accent-champagne)]">
                        {item.user_rating} pts
                      </p>
                    )}
                    {item.paid_price !== null && item.paid_price !== undefined && (
                      <p className="tabular-nums text-xs text-[var(--text-secondary)]">
                        入手 {item.paid_currency} {item.paid_price.toLocaleString("en-US")}
                      </p>
                    )}
                  </div>
                </div>

                {item.user_notes && <p className="text-sm">{item.user_notes}</p>}
                {item.insights_snapshot && (
                  <p className="text-xs text-[var(--text-secondary)]">{item.insights_snapshot}</p>
                )}

                <div className="flex justify-end">
                  <button
                    type="button"
                    onClick={() => handleDelete(item.id)}
                    className="inline-flex items-center gap-1 text-xs text-[var(--text-secondary)] hover:text-[var(--semantic-caution)] cursor-pointer"
                  >
                    <Trash2 strokeWidth={1.5} className="w-3.5 h-3.5" />
                    <span>删除</span>
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
