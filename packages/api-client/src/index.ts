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

export class BottleOSClient {
  constructor(private readonly baseUrl: string) {}

  async getHealth(): Promise<HealthResponse> {
    const res = await fetch(`${this.baseUrl}/api/v1/health`);
    if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
    return res.json() as Promise<HealthResponse>;
  }

  async getBiodynamicCalendar(
    countryCode: CountryCode = "CN",
    days = 7,
  ): Promise<BiodynamicCalendarResponse> {
    const params = new URLSearchParams({
      country_code: countryCode,
      days: String(days),
    });
    const res = await fetch(`${this.baseUrl}/api/v1/biodynamic/calendar?${params.toString()}`);
    if (!res.ok) throw new Error(`Biodynamic calendar failed: ${res.status}`);
    return res.json() as Promise<BiodynamicCalendarResponse>;
  }
}
