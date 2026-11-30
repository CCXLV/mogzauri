from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseModel):
    BASE_URL: str = "http://127.0.0.1:11434/v1"
    MODEL: str = "hf.co/Qwen/Qwen2.5-3B-Instruct-GGUF:Q4_K_M"
    TIMEOUT: float = 180


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_nested_delimiter="__",
        extra="ignore",
    )

    app_name: str = "Mogzauri"
    llm: LLMConfig = LLMConfig()
