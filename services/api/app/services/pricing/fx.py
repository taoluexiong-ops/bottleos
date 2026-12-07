"""Currency conversion table for the 9 launch markets (USD base)."""

# Baseline FX rates relative to 1 USD (updated periodically via free open FX API in production)
USD_RATES: dict[str, float] = {
    "USD": 1.0,
    "CNY": 7.25,
    "HKD": 7.78,
    "GBP": 0.79,
    "EUR": 0.92,
    "CHF": 0.88,
    "JPY": 152.0,
    "SGD": 1.34,
}


def convert_currency(amount: float, from_currency: str, to_currency: str) -> float:
    src = from_currency.upper()
    dst = to_currency.upper()
    if src == dst:
        return round(amount, 2)
    src_rate = USD_RATES.get(src, 1.0)
    dst_rate = USD_RATES.get(dst, 1.0)
    usd_value = amount / src_rate
    return round(usd_value * dst_rate, 2)
