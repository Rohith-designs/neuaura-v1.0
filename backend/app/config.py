from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    NEUAURA_MODE: str = "demo"
    APP_ENV: str = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    FRONTEND_URL: str = "http://localhost:5173"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    DATABASE_URL: str = f"sqlite+aiosqlite:///{(ROOT_DIR / 'backend' / 'neuaura.db').as_posix()}"
    DATABASE_SYNC_URL: str = f"sqlite:///{(ROOT_DIR / 'backend' / 'neuaura.db').as_posix()}"

    JWT_SECRET_KEY: str = "neuaura-local-dev-jwt-secret-change-in-production-64chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 720
    DEVICE_TOKEN_SECRET: str = "neuaura-local-dev-device-secret-change-in-production"
    ALLOW_DEMO_AUTH: bool = True

    AUDIO_DELETE_AFTER_PROCESSING: bool = True
    TRANSCRIPT_RETENTION_DAYS: int = 30
    MAX_AUDIO_UPLOAD_MB: int = 15

    SPEECH_PROVIDER: str = "auto"
    SARVAM_API_KEY: str = ""
    SARVAM_BASE_URL: str = "https://api.sarvam.ai"
    SARVAM_STT_MODEL: str = "saaras:v3"
    SARVAM_TTS_MODEL: str = "bulbul:v3"
    SARVAM_TRANSLATE_MODEL: str = "mayura:v1"
    WHISPER_MODEL_SIZE: str = "base"

    LLM_PROVIDER: str = "auto"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    POS_PROVIDER: str = "simulator"
    POS_API_KEY: str = ""
    POS_API_URL: str = ""
    PAYMENT_PROVIDER: str = "simulator"
    PAYMENT_WEBHOOK_SECRET: str = ""

    DEFAULT_TIMEZONE: str = "Asia/Kolkata"
    DEFAULT_CURRENCY: str = "INR"
    DEMO_ZERO_TAX_MODE: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_demo_mode(self) -> bool:
        return self.NEUAURA_MODE.lower() == "demo"


@lru_cache
def get_settings() -> Settings:
    return Settings()
