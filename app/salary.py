"""Job salaries as PLN per month in UoP terms, so they compare with your expected salary."""
import re

from app.config import settings

PLAUSIBLE = (3000, 100000)
_AMOUNT = r"\d[\d,.\s]*"
_SALARY = re.compile(rf"({_AMOUNT})(?:\s*[–-]\s*({_AMOUNT}))?\s*([A-Z]{{3}})\s*/\s*(hour|day|month|year)", re.IGNORECASE)


def _rates() -> dict[str, float]:
    rates = {"PLN": 1.0}
    for part in settings.salary_rates.split(","):
        code, _, value = part.partition("=")
        try:
            rates[code.strip().upper()] = float(value)
        except ValueError:
            continue
    return rates


def _number(text: str) -> float | None:
    digits = re.sub(r"[,\s]", "", text.strip()).rstrip(".")
    try:
        return float(digits)
    except ValueError:
        return None


def monthly_salary(text: str | None, contract: str | None = None) -> tuple[int, int] | None:
    """(low, high) PLN per month in UoP terms, or None when there's no usable salary."""
    match = _SALARY.search(text or "")
    if not match:
        return None
    low, high = _number(match.group(1)), _number(match.group(2)) if match.group(2) else None
    currency, period = match.group(3).upper(), match.group(4).lower()
    rate = _rates().get(currency)
    if low is None or rate is None:
        return None
    high = high if high is not None else low
    if not high:
        return None
    low = low or high

    def gross(period: str) -> float:
        return rate * {"hour": settings.salary_hours_per_month, "day": settings.salary_days_per_month,
                       "month": 1, "year": 1 / 12}[period]

    def monthly(period: str) -> tuple[int, int]:
        factor = gross(period)
        if contract == "b2b" or period in ("hour", "day"):
            factor *= settings.salary_b2b_factor
        return round(low * factor), round(high * factor)

    periods = (period,) if period != "month" else ("month", "hour", "day", "year")
    for option in periods:
        if PLAUSIBLE[0] <= high * gross(option) <= PLAUSIBLE[1]:
            return monthly(option)
    return monthly(period) if period != "month" else None


def salary_points(low: int | None, high: int | None, expected: int | None) -> tuple[int, str, str]:
    """(points, reason, concern) for a job's monthly range against your expected salary."""
    if not expected or high is None:
        return 0, "", ""
    if high < expected:
        return (-settings.salary_below_penalty, "",
                f"Pays at most {high:,} PLN/month, below your {expected:,}")
    if low is not None and low >= expected:
        return settings.salary_above_bonus, f"Pays at least {low:,} PLN/month", ""
    return 0, f"Pays up to {high:,} PLN/month", ""
