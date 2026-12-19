import calendar
from datetime import date

from app.calculations.schemas import InvalidParameterError


def month_bounds(year: int, month: int) -> tuple[date, date]:
    if not (1 <= month <= 12):
        raise InvalidParameterError(f"month must be 1-12, got {month}")
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)
