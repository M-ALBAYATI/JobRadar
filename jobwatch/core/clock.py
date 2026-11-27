from datetime import datetime


def now() -> datetime:
    """Yerel saat, mikrosaniyesiz (SQLite'ta okunabilir kalsın)."""
    return datetime.now().replace(microsecond=0)
