"use client";

import { BottleOSClient, type EditorialFeedItem } from "@bottleos/api-client";
import { useEffect, useMemo, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export default function JournalPage() {
  const client = useMemo(() => new BottleOSClient(API_BASE), []);
  const [region, setRegion] = useState<string>("");
  const [items, setItems] = useState<EditorialFeedItem[]>([]);

  useEffect(() => {
    let cancelled = false;
    client
      .getEditorialFeed(region || undefined)
      .then((d) => !cancelled && setItems(d))
      .catch(() => !cancelled && setItems([]));
    return () => {
      cancelled = true;
    };
  }, [client, region]);

  return (
    <div className="space-y-6">
      <div className="space-y-1 border-b border-[var(--border-hairline)] pb-4">
        <p className="editorial-label">Daily Curated Press</p>
        <h1 className="font-editorial text-3xl sm:text-4xl font-medium text-[var(--text-primary)]">
          <span className="block whitespace-nowrap">Fine Wine Journal</span>
          <span className="block text-2xl sm:text-3xl text-[var(--text-primary)]/90 whitespace-nowrap mt-0.5">
            每日精选与权威酒评
          </span>
        </h1>
      </div>

      <div className="flex items-center gap-1.5 overflow-x-auto pb-1">
        {[
          { key: "", label: "全部" },
          { key: "burgundy", label: "勃艮第" },
          { key: "bordeaux", label: "波尔多" },
          { key: "champagne", label: "香槟" },
        ].map((f) => (
          <button
            key={f.key}
            type="button"
            onClick={() => setRegion(f.key)}
            className={`px-3 py-1 rounded-full text-xs whitespace-nowrap transition-colors cursor-pointer ${
              region === f.key
                ? "bg-[var(--text-primary)] text-[var(--bg-canvas)]"
                : "border border-[var(--border-hairline)] text-[var(--text-secondary)]"
            }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="space-y-3.5">
        {items.map((item) => (
          <a
            key={item.id}
            href={item.source_url}
            target="_blank"
            rel="noreferrer"
            className="block editorial-card p-5 space-y-2 hover:border-[#D2C7B8] transition-colors"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="editorial-label text-[var(--accent-champagne)] truncate">
                {item.region_tags.join(" · ")} · {item.category}
              </span>
              <span className="text-xs text-[var(--text-secondary)] tabular-nums shrink-0">
                {item.published_at.slice(5, 10)}
              </span>
            </div>
            <h2 className="font-editorial text-xl font-medium text-[var(--text-primary)] truncate">
              {item.title_cn}
            </h2>
            <p className="text-sm text-[var(--text-secondary)] line-clamp-2">{item.summary_cn}</p>
          </a>
        ))}
      </div>
    </div>
  );
}
