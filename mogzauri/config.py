from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class GeminiConfig(BaseModel):
    API_KEY: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_nested_delimiter="__")

    app_name: str = "Mogzauri"
    gemini: GeminiConfig
