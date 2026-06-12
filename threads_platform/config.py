from decouple import config
from dataclasses import dataclass, field


@dataclass
class Settings:
    # Threads API
    threads_app_id: str = config("THREADS_APP_ID", default="1309503364678769")
    threads_app_secret: str = config("THREADS_APP_SECRET", default="")
    threads_access_token: str = config("THREADS_ACCESS_TOKEN", default="")
    threads_user_id: str = config("THREADS_USER_ID", default="")
    redirect_uri: str = config("REDIRECT_URI", default="https://localhost/callback")

    # Telegram
    telegram_bot_token: str = config("TELEGRAM_BOT_TOKEN", default="")
    telegram_chat_id: str = config("TELEGRAM_CHAT_ID", default="")

    # LLM (Gemini / Imagen)
    gemini_api_key: str = config("GEMINI_API_KEY", default="")
    imagen_project_id: str = config("GOOGLE_CLOUD_PROJECT", default="")
    imagen_location: str = config("IMAGEN_LOCATION", default="us-central1")
    imagen_model: str = config("IMAGEN_MODEL", default="imagen-3.0-generate-001")

    # Database
    database_url: str = config("DATABASE_URL", default="postgresql://postgres:postgres@localhost:5432/threads_platform")
    redis_url: str = config("REDIS_URL", default="redis://localhost:6379/0")

    # Meta Marketing API (separate token with ads_management permission)
    meta_access_token: str = config("META_ACCESS_TOKEN", default="")
    meta_ad_account_id: str = config("META_AD_ACCOUNT_ID", default="")

    # API Security
    api_bearer_token: str = config("API_BEARER_TOKEN", default="change-me")

    # Posting
    max_posts_per_day: int = 250
    text_post_limit: int = 500

    # Ads defaults
    ads_default_currency: str = "USD"
    ads_min_budget_daily: float = 5.0
    ads_roas_target: float = 3.0
    ads_max_cpa: float = 50.0


settings = Settings()