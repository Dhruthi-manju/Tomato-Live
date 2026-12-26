
from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings , SettingsConfigDict
#BaseSettings reads the env file
#SettingsConfigDict configures how settings are loaded


class Settings(BaseSettings):

    # Load configuration from the .env file
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False, #allows env variable names to be matched without casesensitivity
        extra="ignore"
    )

    # Application configuration
    APP_NAME: str = "Tomato Live"
    APP_ENV: str = "development"
    DEBUG: bool = True

    # Application security
    SECRET_KEY: str
    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24 * 7

    @field_validator("DEBUG", mode="before")
    @classmethod
    def clean_debug_value(cls, value):
            if isinstance(value, str):
                return value.strip()
            return value
    
    # Database
    DATABASE_URL: str

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Payment webhook
    WEBHOOK_SECRET: str

    # Feature flags
    ENABLE_EVAL_ENDPOINTS: bool = True

    # Dispatch configuration
    DISPATCH_RADIUS_KM: float = 5.0
    OFFER_TIMEOUT_SECONDS: int = 30
    RIDER_OFFLINE_SECONDS: int = 60
    DEFAULT_RIDER_CAPACITY: int = 2


@lru_cache() # creates the settings object only once and caches it for future use, improving performance by avoiding repeated instantiation
def get_settings() -> Settings:
    return Settings()
