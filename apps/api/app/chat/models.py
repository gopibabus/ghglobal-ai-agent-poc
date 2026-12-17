from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator


class MessageInput(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12_000)]

    model_config = ConfigDict(json_schema_extra={"examples": [{"content": "My dog's name is Milo."}]})

    @field_validator("content")
    @classmethod
    def validate_text(cls, content: str) -> str:
        if "\0" in content:
            raise ValueError("Message text must not contain a null character.")
        return content


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    updated_at: datetime


class Message(BaseModel):
    id: UUID
    role: Literal["user", "assistant"]
    content: str
    reply_status: Literal["running", "failed", "completed"] | None = None


class Conversation(ConversationSummary):
    messages: list[Message]


@dataclass(frozen=True)
class PromptMessage:
    role: Literal["user", "assistant"]
    content: str


class ReplyModel(Protocol):
    def stream(self, messages: Sequence[PromptMessage]) -> AsyncGenerator[str, None]: ...


@dataclass(frozen=True)
class ReplyAttempt:
    conversation_id: UUID
    user_message_id: UUID
    attempt_id: UUID
    position: int
    user_content: str


class ChatError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
