export type CountryCode = "CN" | "HK" | "US" | "UK" | "FR" | "DE" | "CH" | "JP" | "SG";

export interface CountryConfig {
  code: CountryCode;
  nameCn: string;
  nameEn: string;
  currency: string;
  currencySymbol: string;
  timezone: string;
  pricingNote?: string;
}

export const SUPPORTED_COUNTRIES: Record<CountryCode, CountryConfig> = {
  CN: {
    code: "CN",
    nameCn: "中国内地",
    nameEn: "China",
    currency: "CNY",
    currencySymbol: "¥",
    timezone: "Asia/Shanghai",
    pricingNote: "锚定全球 WS 参考均价 + 香港免税零售参考价 + 拍卖行参考价",
  },
  HK: {
    code: "HK",
    nameCn: "中国香港",
    nameEn: "Hong Kong",
    currency: "HKD",
    currencySymbol: "HK$",
    timezone: "Asia/Hong_Kong",
  },
  US: {
    code: "US",
    nameCn: "美国",
    nameEn: "United States",
    currency: "USD",
    currencySymbol: "$",
    timezone: "America/New_York",
  },
  UK: {
    code: "UK",
    nameCn: "英国",
    nameEn: "United Kingdom",
    currency: "GBP",
    currencySymbol: "£",
    timezone: "Europe/London",
  },
  FR: {
    code: "FR",
    nameCn: "法国",
    nameEn: "France",
    currency: "EUR",
    currencySymbol: "€",
    timezone: "Europe/Paris",
  },
  DE: {
    code: "DE",
    nameCn: "德国",
    nameEn: "Germany",
    currency: "EUR",
    currencySymbol: "€",
    timezone: "Europe/Berlin",
  },
  CH: {
    code: "CH",
    nameCn: "瑞士",
    nameEn: "Switzerland",
    currency: "CHF",
    currencySymbol: "CHF ",
    timezone: "Europe/Zurich",
  },
  JP: {
    code: "JP",
    nameCn: "日本",
    nameEn: "Japan",
    currency: "JPY",
    currencySymbol: "¥",
    timezone: "Asia/Tokyo",
  },
  SG: {
    code: "SG",
    nameCn: "新加坡",
    nameEn: "Singapore",
    currency: "SGD",
    currencySymbol: "S$",
    timezone: "Asia/Singapore",
  },
};

export const COUNTRY_LIST: CountryConfig[] = Object.values(SUPPORTED_COUNTRIES);

export type CurrencyCode = "CNY" | "HKD" | "USD" | "GBP" | "EUR" | "CHF" | "JPY" | "SGD";

export interface CurrencyConfig {
  code: CurrencyCode;
  symbol: string;
}

export const SUPPORTED_CURRENCIES: CurrencyConfig[] = [
  { code: "CNY", symbol: "¥" },
  { code: "HKD", symbol: "HK$" },
  { code: "USD", symbol: "$" },
  { code: "GBP", symbol: "£" },
  { code: "EUR", symbol: "€" },
  { code: "CHF", symbol: "CHF " },
  { code: "JPY", symbol: "¥" },
  { code: "SGD", symbol: "S$" },
];

export interface FreeInputValidation {
  valid: boolean;
  cjkCount: number;
  latinDigitCount: number;
  reason?: string;
}

/**
 * PRD 2.2: Free users are strictly limited to single-wine short text search:
 * <= 30 ASCII letters/digits OR <= 20 Chinese characters, single line.
 */
export function validateFreeSearchInput(raw: string): FreeInputValidation {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { valid: false, cjkCount: 0, latinDigitCount: 0, reason: "请输入酒款名称" };
  }
  if (trimmed.includes("\n") || trimmed.includes("\r")) {
    return {
      valid: false,
      cjkCount: 0,
      latinDigitCount: 0,
      reason: "多行酒单批量核查仅限内测（Beta）与 Pro 会员",
    };
  }
  const cjkMatches = trimmed.match(/[\u4e00-\u9fff]/g) ?? [];
  const latinDigitMatches = trimmed.match(/[A-Za-z0-9]/g) ?? [];
  const cjkCount = cjkMatches.length;
  const latinDigitCount = latinDigitMatches.length;

  if (cjkCount > 0) {
    // Mixed or Chinese query: cap at 20 Chinese characters and <= 30 total weighted units
    const weighted = cjkCount * 1.5 + latinDigitCount;
    if (cjkCount > 20 || weighted > 30) {
      return {
        valid: false,
        cjkCount,
        latinDigitCount,
        reason: "免费版单次查询上限为 20 个中文字或 30 个英文字母/数字",
      };
    }
  } else if (latinDigitCount > 30) {
    return {
      valid: false,
      cjkCount,
      latinDigitCount,
      reason: "免费版单次查询上限为 30 个英文字母/数字",
    };
  }

  return { valid: true, cjkCount, latinDigitCount };
}

export type BiodynamicDayType = "fruit" | "flower" | "leaf" | "root" | "unfavorable";

export const BIODYNAMIC_LABELS: Record<
  BiodynamicDayType,
  { cn: string; en: string; hint: string; favorable: boolean }
> = {
  fruit: {
    cn: "果日",
    en: "Fruit Day",
    hint: "果香与结构感最佳，适合开启勃艮第与波尔多名庄",
    favorable: true,
  },
  flower: {
    cn: "花日",
    en: "Flower Day",
    hint: "芳香物质绽放，尤其利好芳香型白葡萄酒与白中白香槟",
    favorable: true,
  },
  leaf: {
    cn: "叶日",
    en: "Leaf Day",
    hint: "草本与矿物感偏显，建议适当延长醒酒时间",
    favorable: false,
  },
  root: {
    cn: "根日",
    en: "Root Day",
    hint: "酒体略显紧闭，建议提前醒酒或优先选择成熟年份",
    favorable: false,
  },
  unfavorable: {
    cn: "节点日",
    en: "Unfavorable",
    hint: "月交点/近远地点天象波动，珍藏老酒建议另择果日或花日",
    favorable: false,
  },
};

export function formatPrice(amount: number, country: CountryCode): string {
  const cfg = SUPPORTED_COUNTRIES[country];
  const rounded = cfg.currency === "JPY" ? Math.round(amount) : Math.round(amount);
  return `${cfg.currencySymbol}${rounded.toLocaleString("en-US")}`;
}
