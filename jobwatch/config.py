from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    db_path: Path = Field(default=Path("jobwatch.db"), validation_alias="JOBWATCH_DB_PATH")
    log_dir: Path = Field(default=Path("logs"), validation_alias="JOBWATCH_LOG_DIR")
    backup_dir: Path = Field(default=Path("backups"), validation_alias="JOBWATCH_BACKUP_DIR")
    user_agent: str = Field(default=DEFAULT_USER_AGENT, validation_alias="JOBWATCH_USER_AGENT")
    kariyer_profile_dir: Path = Path(".playwright-profile")
    anthropic_api_key: str = ""
    jooble_api_key: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_to: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    teams_webhook_url: str = ""

    dedup_window_days: int = 30
    repost_window_days: int = 90
    health_max_age_hours: int = 26
    backup_keep: int = 14
    # İlan sitelerinin kullanım koşulları nedeniyle herkese açık sitede varsayılan olarak yalnız şirket kaynakları var.
    site_include_boards: bool = False

    @field_validator("db_path", "log_dir", "backup_dir", "kariyer_profile_dir", mode="after")
    @classmethod
    def _resolve_to_project_root(cls, value: Path) -> Path:
        return value if value.is_absolute() else PROJECT_ROOT / value


@lru_cache
def get_settings() -> Settings:
    return Settings()
