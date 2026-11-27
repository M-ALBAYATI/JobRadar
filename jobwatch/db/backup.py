import sqlite3
from pathlib import Path

from loguru import logger

from jobwatch.config import Settings, get_settings
from jobwatch.core.clock import now


def backup_database(settings: Settings | None = None) -> Path:
    """VACUUM INTO backups/jobwatch-YYYYMMDD.db; en fazla settings.backup_keep kopya kalır."""
    s = settings or get_settings()
    s.backup_dir.mkdir(parents=True, exist_ok=True)
    target = s.backup_dir / f"jobwatch-{now():%Y%m%d}.db"
    if target.exists():
        target.unlink()
    conn = sqlite3.connect(str(s.db_path), isolation_level=None)
    try:
        conn.execute("VACUUM INTO ?", (str(target),))
    finally:
        conn.close()
    logger.info("Yedek alındı: {}", target)

    backups = sorted(s.backup_dir.glob("jobwatch-*.db"))
    for old in backups[: max(0, len(backups) - s.backup_keep)]:
        old.unlink()
        logger.info("Eski yedek silindi: {}", old)
    return target
