import re
from dataclasses import dataclass
from typing import Literal

UserTier = Literal["free", "beta", "pro"]

COUNTRY_TIMEZONES: dict[str, str] = {
    "CN": "Asia/Shanghai",
    "HK": "Asia/Hong_Kong",
    "US": "America/New_York",
    "UK": "Europe/London",
    "FR": "Europe/Paris",
    "DE": "Europe/Berlin",
    "CH": "Europe/Zurich",
    "JP": "Asia/Tokyo",
    "SG": "Asia/Singapore",
}

COUNTRY_CURRENCIES: dict[str, str] = {
    "CN": "CNY",
    "HK": "HKD",
    "US": "USD",
    "UK": "GBP",
    "FR": "EUR",
    "DE": "EUR",
    "CH": "CHF",
    "JP": "JPY",
    "SG": "SGD",
}

SUPPORTED_DISPLAY_CURRENCIES: frozenset[str] = frozenset(COUNTRY_CURRENCIES.values())

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_DIGIT_RE = re.compile(r"[A-Za-z0-9]")


@dataclass(frozen=True)
class InputValidationResult:
    valid: bool
    cjk_count: int
    latin_digit_count: int
    reason: str | None = None


def validate_free_search_input(raw: str) -> InputValidationResult:
    """PRD 2.2: Free users are strictly capped at <= 30 ASCII letters/digits or <= 20 CJK chars."""
    trimmed = raw.strip()
    if not trimmed:
        return InputValidationResult(False, 0, 0, "请输入酒款名称")
    if "\n" in trimmed or "\r" in trimmed:
        return InputValidationResult(
            False, 0, 0, "多行酒单批量核查仅限内测（Beta）与 Pro 会员"
        )
    cjk_count = len(CJK_RE.findall(trimmed))
    latin_digit_count = len(LATIN_DIGIT_RE.findall(trimmed))

    if cjk_count > 0:
        weighted = cjk_count * 1.5 + latin_digit_count
        if cjk_count > 20 or weighted > 30:
            return InputValidationResult(
                False,
                cjk_count,
                latin_digit_count,
                "免费版单次查询上限为 20 个中文字或 30 个英文字母/数字",
            )
    elif latin_digit_count > 30:
        return InputValidationResult(
            False,
            cjk_count,
            latin_digit_count,
            "免费版单次查询上限为 30 个英文字母/数字",
        )
    return InputValidationResult(True, cjk_count, latin_digit_count)


def can_access_archive(tier: UserTier) -> bool:
    return tier in ("beta", "pro")


def can_access_batch_ingest(tier: UserTier) -> bool:
    return tier in ("beta", "pro")
