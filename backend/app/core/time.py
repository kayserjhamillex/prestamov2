from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings

TZ = ZoneInfo(settings.TIMEZONE)


def now() -> datetime:
    """Fecha y hora actual en America/Lima (aware)."""
    return datetime.now(TZ)


def today() -> date:
    return now().date()
