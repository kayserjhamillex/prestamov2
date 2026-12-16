from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "CrediDiario"
    ENV: str = "development"
    DATABASE_URL: str = "postgresql+psycopg://credidiario:credidiario@localhost:5432/credidiario"

    JWT_SECRET: str = "change-me-in-production-please-32chars"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = 30
    REFRESH_TOKEN_DAYS: int = 7

    CORS_ORIGINS: str = "http://localhost:5173"
    PUBLIC_BASE_URL: str = "http://localhost:5173"
    # Firma HMAC-SHA256 de los webhooks salientes (cabecera X-CrediDiario-Signature).
    WEBHOOK_SECRET: str = ""
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_MB: int = 5
    TIMEZONE: str = "America/Lima"

    FIRST_ADMIN_USERNAME: str = "admin"
    FIRST_ADMIN_PASSWORD: str = "Admin123*"
    SEED_DEMO_ON_START: bool = False

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
