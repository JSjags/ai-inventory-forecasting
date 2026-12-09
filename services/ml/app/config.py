"""Settings from the environment. Assumed thesis values are the defaults (assumptions.yaml)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"  # development | production | experiment
    internal_api_key: str = "change-me"  # shared with the Go API (thesis 3.4.11)
    models_dir: str = "models"
    llm_comparison_enabled: bool = False  # NFR5: must stay False in deployment
    global_seed: int = 42  # assumption A9


settings = Settings()
