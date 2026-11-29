"""Настройки сервиса из переменных окружения (см. корневой .env.example)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model_classify: str = ""
    llm_model_reasoning: str = ""
    llm_model_chat: str = ""
    llm_card_chat_model: str = Field(default="z-ai/glm-5.3-flash", min_length=1)
    llm_chat_max_tokens: int = Field(default=20_000, gt=0)
    embeddings_model: str = ""
    llm_daily_budget_rub: float = 500
    llm_cache_enabled: bool = True

    agent_max_steps: int = 12
    agent_max_critic_iterations: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
