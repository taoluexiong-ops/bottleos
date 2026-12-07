import type { BiodynamicDayType, CountryCode } from "@bottleos/shared-utils";

export interface BiodynamicSlot {
  start_time_local: string;
  end_time_local: string;
  start_time_utc: string;
  end_time_utc: string;
  day_type: BiodynamicDayType;
  zodiac_sign: string;
}

export interface BiodynamicCalendarResponse {
  country_code: CountryCode;
  timezone: string;
  current: BiodynamicSlot | null;
  next_transition: BiodynamicSlot | null;
  summary_banner: string;
  slots: BiodynamicSlot[];
}

export interface HealthResponse {
  status: string;
  environment: string;
  llm_default_provider: string;
  search_default_provider: string;
  database: string;
  redis: string;
}

export type RegionType = "burgundy" | "bordeaux" | "champagne" | "other";

export interface ParsedWineItem {
  raw_text: string;
  official_name_fr: string;
  display_name_cn: string;
  producer: string;
  region: RegionType;
  sub_region?: string | null;
  vintage: string;
  bottle_size_ml: number;
  is_second_wine: boolean;
  champagne_edition?: string | null;
  disgorgement_info?: string | null;
  dosage_style?: string | null;
  tier: number;
  menu_price?: number | null;
  menu_currency?: string | null;
  confidence: number;
  needs_review: boolean;
  candidate_matches: string[];
  wine_vintage_id?: string | null;
}

export interface IngestParseResponse {
  scan_session_id: string;
  input_type: "text" | "image" | "excel" | "pdf";
  country_code: CountryCode;
  total_count: number;
  requires_selection: boolean;
  tier_breakdown: {
    tier1_count: number;
    tier2_count: number;
    tier3_count: number;
    out_of_scope_count: number;
  };
  items: ParsedWineItem[];
  provider_used: string;
  latency_ms: number;
}

export interface PriceQuote {
  source_type: "ws_ref" | "local_retail" | "auction";
  source_name: string;
  source_url: string;
  price_amount: number;
  currency: string;
  converted_price: number;
  display_currency: string;
  lot_note?: string | null;
  checked_at: string;
}

export interface WinePricingResult {
  wine_vintage_id?: string | null;
  official_name_fr: string;
  display_name_cn: string;
  region: RegionType;
  vintage: string;
  bottle_size_ml: number;
  tier: number;
  menu_price?: number | null;
  menu_currency?: string | null;
  display_currency: string;
  market_avg_price?: number | null;
  market_min_price?: number | null;
  market_max_price?: number | null;
  markup_multiple?: number | null;
  value_verdict: "bargain" | "fair" | "high_markup" | "unknown";
  price_status: "ok" | "stale" | "no_public_price";
  cache_hit: boolean;
  cache_age_days?: number | null;
  anomaly_triggered: boolean;
  quotes: PriceQuote[];
}

export interface SommelierEvaluation {
  wine_vintage_id?: string | null;
  official_name_fr: string;
  vintage: string;
  vintage_score?: number | null;
  drink_status?: string | null;
  concise_insights: string;
  pairing_and_decant: string;
  biodynamic_note: string;
  composite_score: number;
}

export interface SingleWineSearchResponse {
  query: string;
  country_code: CountryCode;
  parsed: ParsedWineItem;
  pricing: WinePricingResult;
  sommelier: SommelierEvaluation;
}

export interface AnalyzeStreamCallbacks {
  onSessionStarted?: (payload: { scan_session_id: string | null; total_items: number }) => void;
  onItemPriced?: (payload: { index: number; pricing: WinePricingResult }) => void;
  onItemSommelier?: (payload: { index: number; sommelier: SommelierEvaluation }) => void;
  onItemDoubleChecked?: (payload: {
    index: number;
    reason: string;
    pricing: WinePricingResult;
  }) => void;
  onCompleted?: (payload: { total_processed: number }) => void;
}

export class BottleOSClient {
  constructor(
    private readonly baseUrl: string,
    private readonly defaultHeaders: Record<string, string> = {},
  ) {}

  async getHealth(): Promise<HealthResponse> {
    const res = await fetch(`${this.baseUrl}/api/v1/health`, { headers: this.defaultHeaders });
    if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
    return res.json() as Promise<HealthResponse>;
  }

  async getBiodynamicCalendar(
    countryCode: CountryCode = "CN",
    days = 7,
  ): Promise<BiodynamicCalendarResponse> {
    const params = new URLSearchParams({ country_code: countryCode, days: String(days) });
    const res = await fetch(`${this.baseUrl}/api/v1/biodynamic/calendar?${params.toString()}`, {
      headers: this.defaultHeaders,
    });
    if (!res.ok) throw new Error(`Biodynamic calendar failed: ${res.status}`);
    return res.json() as Promise<BiodynamicCalendarResponse>;
  }

  async parseInput(opts: {
    text?: string;
    file?: File;
    countryCode: CountryCode;
    llmProvider?: "gemini" | "openai" | "mock";
  }): Promise<IngestParseResponse> {
    const form = new FormData();
    form.append("country_code", opts.countryCode);
    if (opts.text) form.append("text", opts.text);
    if (opts.file) form.append("file", opts.file);

    const headers: Record<string, string> = { ...this.defaultHeaders };
    if (opts.llmProvider) headers["X-LLM-Provider"] = opts.llmProvider;

    const res = await fetch(`${this.baseUrl}/api/v1/ingest/parse`, {
      method: "POST",
      headers,
      body: form,
    });
    if (!res.ok) {
      const err = (await res.json().catch(() => ({}))) as { detail?: string };
      throw new Error(err.detail || `Parse failed (${res.status})`);
    }
    return res.json() as Promise<IngestParseResponse>;
  }

  async searchSingleWine(
    query: string,
    countryCode: CountryCode = "CN",
    opts?: {
      displayCurrency?: string;
      llmProvider?: "gemini" | "openai" | "mock";
      searchProvider?: "serper" | "tavily" | "mock";
    },
  ): Promise<SingleWineSearchResponse> {
    const params = new URLSearchParams({ q: query, country_code: countryCode });
    if (opts?.displayCurrency) params.set("display_currency", opts.displayCurrency);
    const headers: Record<string, string> = { ...this.defaultHeaders };
    if (opts?.llmProvider) headers["X-LLM-Provider"] = opts.llmProvider;
    if (opts?.searchProvider) headers["X-Search-Provider"] = opts.searchProvider;

    const res = await fetch(`${this.baseUrl}/api/v1/wines/search?${params.toString()}`, { headers });
    if (!res.ok) {
      const err = (await res.json().catch(() => ({}))) as { detail?: string };
      throw new Error(err.detail || `Search failed (${res.status})`);
    }
    return res.json() as Promise<SingleWineSearchResponse>;
  }

  async doubleCheckWine(
    vintageId: string,
    countryCode: CountryCode = "CN",
    menuPrice?: number,
    menuCurrency?: string,
    displayCurrency?: string,
  ): Promise<WinePricingResult> {
    const params = new URLSearchParams({ country_code: countryCode });
    if (menuPrice !== undefined) params.set("menu_price", String(menuPrice));
    if (menuCurrency) params.set("menu_currency", menuCurrency);
    if (displayCurrency) params.set("display_currency", displayCurrency);

    const res = await fetch(
      `${this.baseUrl}/api/v1/wines/${vintageId}/double-check?${params.toString()}`,
      { method: "POST", headers: this.defaultHeaders },
    );
    if (!res.ok) throw new Error(`Double check failed: ${res.status}`);
    return res.json() as Promise<WinePricingResult>;
  }

  async analyzeStream(
    payload: {
      scan_session_id?: string | null;
      country_code: CountryCode;
      display_currency?: string;
      items: ParsedWineItem[];
    },
    callbacks: AnalyzeStreamCallbacks,
    searchProvider?: "serper" | "tavily" | "mock",
  ): Promise<void> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...this.defaultHeaders,
    };
    if (searchProvider) headers["X-Search-Provider"] = searchProvider;

    const res = await fetch(`${this.baseUrl}/api/v1/wines/analyze-stream`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
    if (!res.ok || !res.body) {
      throw new Error(`Analyze stream failed: ${res.status}`);
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";

      for (const frame of frames) {
        let eventName = "message";
        let dataLine = "";
        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLine += line.slice(5).trim();
        }
        if (!dataLine) continue;
        const parsed = JSON.parse(dataLine);
        if (eventName === "session_started") callbacks.onSessionStarted?.(parsed);
        else if (eventName === "item_priced") callbacks.onItemPriced?.(parsed);
        else if (eventName === "item_sommelier") callbacks.onItemSommelier?.(parsed);
        else if (eventName === "item_double_checked") callbacks.onItemDoubleChecked?.(parsed);
        else if (eventName === "completed") callbacks.onCompleted?.(parsed);
      }
    }
  }

  async getEditorialFeed(region?: string): Promise<EditorialFeedItem[]> {
    const params = region ? `?region=${encodeURIComponent(region)}` : "";
    const res = await fetch(`${this.baseUrl}/api/v1/feed/editorial${params}`, {
      headers: this.defaultHeaders,
    });
    if (!res.ok) throw new Error(`Editorial feed failed: ${res.status}`);
    return res.json() as Promise<EditorialFeedItem[]>;
  }

  async listArchives(filters?: {
    region?: string;
    biodynamic_day_type?: string;
    q?: string;
  }): Promise<ArchiveItem[]> {
    const params = new URLSearchParams();
    if (filters?.region) params.set("region", filters.region);
    if (filters?.biodynamic_day_type) params.set("biodynamic_day_type", filters.biodynamic_day_type);
    if (filters?.q) params.set("q", filters.q);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await fetch(`${this.baseUrl}/api/v1/archives${qs}`, {
      headers: this.defaultHeaders,
    });
    if (!res.ok) throw new Error(`List archives failed: ${res.status}`);
    return res.json() as Promise<ArchiveItem[]>;
  }

  async createArchive(payload: {
    wine_vintage_id?: string;
    wine_query?: string;
    country_code?: CountryCode;
    consumed_at?: string;
    paid_price?: number;
    paid_currency?: string;
    user_rating?: number;
    user_notes?: string;
  }): Promise<ArchiveItem> {
    const res = await fetch(`${this.baseUrl}/api/v1/archives`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...this.defaultHeaders },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`Create archive failed: ${res.status}`);
    return res.json() as Promise<ArchiveItem>;
  }

  async updateArchive(
    archiveId: string,
    payload: {
      consumed_at?: string;
      paid_price?: number;
      paid_currency?: string;
      user_rating?: number;
      user_notes?: string;
    },
  ): Promise<ArchiveItem> {
    const res = await fetch(`${this.baseUrl}/api/v1/archives/${archiveId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...this.defaultHeaders },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`Update archive failed: ${res.status}`);
    return res.json() as Promise<ArchiveItem>;
  }

  async deleteArchive(archiveId: string): Promise<void> {
    const res = await fetch(`${this.baseUrl}/api/v1/archives/${archiveId}`, {
      method: "DELETE",
      headers: this.defaultHeaders,
    });
    if (!res.ok) throw new Error(`Delete archive failed: ${res.status}`);
  }
}

export interface EditorialFeedItem {
  id: string;
  region_tags: string[];
  category: string;
  title_cn: string;
  summary_cn: string;
  source_name: string;
  source_url: string;
  published_at: string;
}

export interface ArchiveItem {
  id: string;
  wine_vintage_id: string;
  official_name_fr: string;
  display_name_cn: string;
  region: string;
  vintage: string;
  bottle_size_ml: number;
  photo_url?: string | null;
  consumed_at: string;
  biodynamic_day_type: BiodynamicDayType;
  paid_price?: number | null;
  paid_currency?: string | null;
  market_ref_price_snapshot?: number | null;
  user_rating?: number | null;
  user_notes?: string | null;
  insights_snapshot?: string | null;
  created_at: string;
}
