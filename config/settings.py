from functools import lru_cache
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram Bot
    bot_token: str = Field(default="", alias="BOT_TOKEN")
    admin_bot_token: str = Field(default="", alias="ADMIN_BOT_TOKEN")
    bot_username: str = Field(default="DecentralisedNetworkBot", alias="BOT_USERNAME")
    bot_mode: str = Field(default="polling", alias="BOT_MODE")
    webhook_url: str = Field(default="", alias="WEBHOOK_URL")
    webhook_path: str = Field(default="/webhook", alias="WEBHOOK_PATH")
    webhook_secret: str = Field(default="", alias="WEBHOOK_SECRET")

    # Supabase PostgreSQL
    supabase_url: str = Field(default="", alias="SUPABASE_URL")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")
    supabase_service_role_key: str = Field(default="", alias="SUPABASE_SERVICE_ROLE_KEY")
    database_url: str = Field(default="", alias="DATABASE_URL")

    # GitHub Private Data Sync
    github_token: str = Field(default="", alias="GITHUB_TOKEN")
    github_data_repo: str = Field(default="", alias="GITHUB_DATA_REPO")

    # Access Control & Contacts
    super_admin_ids_raw: str = Field(default="", alias="SUPER_ADMIN_IDS")
    network_manager_url: str = Field(default="https://t.me/BayLight_Manager_2025_07", alias="NETWORK_MANAGER_URL")
    webapp_url: str = Field(
        default="https://pocomon9.github.io/decentralised-network-bot/?v=3",
        alias="WEBAPP_URL",
    )

    # App
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @property
    def super_admin_ids(self) -> List[int]:
        """Parse comma-separated numeric Telegram user IDs."""
        ids: List[int] = []
        for part in self.super_admin_ids_raw.split(","):
            part = part.strip()
            if part.isdigit():
                ids.append(int(part))
        return ids


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
