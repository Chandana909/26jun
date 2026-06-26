"""
Centralized application settings, loaded from environment / .env.
Nothing in this codebase should read os.environ directly outside this file.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM (Groq -- OpenAI-compatible chat completions, no built-in tools/
    # browsing; all scraping is done separately via Selenium)
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"

    # Financial data
    INSTAFINANCIALS_API_KEY: str = ""

    # Session
    REDIS_URL: str = "redis://localhost:6379"
    SESSION_TTL_SECONDS: int = 3600 * 6

    # App
    PORT: int = 8001
    ENVIRONMENT: str = "development"
    PRIVATE_COMPANY_DISCOUNT_DEFAULT: float = 0.25


settings = Settings()
