from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment / .env file."""

    DATABASE_URL: str = "postgresql+asyncpg://booking:booking@localhost:5432/booking"
    BOT_TOKEN: str = ""
    TIMEZONE: str = "UTC"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
