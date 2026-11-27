import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str
    openai_api_key: str = field(default="", repr=False)
    openai_model: str = "gpt-5-nano"
    context_tokens: int = 8_000
    reply_timeout: int = 90

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            database_url=os.environ["DATABASE_URL"],
            openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
            openai_model=os.environ.get("OPENAI_MODEL", "gpt-5-nano"),
            context_tokens=int(os.environ.get("CHAT_CONTEXT_TOKENS", "8000")),
            reply_timeout=int(os.environ.get("CHAT_REPLY_TIMEOUT", "90")),
        )
