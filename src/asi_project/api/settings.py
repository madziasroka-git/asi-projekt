"""Konfiguracja API ze zmiennych środowiskowych (lokalnie z pliku .env)."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Ustawienia usługi. API_KEY nie ma wartości domyślnej — musi przyjść z env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        protected_namespaces=(),
    )

    api_key: str
    model_path: Path = Path("data/06_models/production")
    persistence: Literal["sql", "disabled"] = "disabled"
    database_url: str = "sqlite:///data/predictions.db"
