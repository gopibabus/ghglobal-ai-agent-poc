import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing

from anyio import CancelScope
from tiktoken import get_encoding

from .models import ChatError, PromptMessage, ReplyAttempt, ReplyModel
from .storage import ChatStorage

logger = logging.getLogger(__name__)


class ChatReplies:
    def __init__(self, storage: ChatStorage, model: ReplyModel, context_tokens: int, timeout: int):
        self.storage = storage
        self.model = model
        self.context_tokens = context_tokens
        self.timeout = timeout
        if context_tokens < 32 or timeout < 1:
            raise ValueError("Set CHAT_CONTEXT_TOKENS to at least 32 and CHAT_REPLY_TIMEOUT to at least 1.")
        self.encoding = get_encoding("o200k_base")

    def tokens(self, message: PromptMessage) -> int:
        return len(self.encoding.encode_ordinary(message.content)) + 8

    def validate_message(self, content: str) -> None:
        if self.tokens(PromptMessage("user", content)) > self.context_tokens:
            raise ChatError(422, "This message exceeds the model input budget. Shorten it and try again.")

    async def model_context(self, attempt: ReplyAttempt) -> list[PromptMessage]:
        latest = PromptMessage("user", attempt.user_content)
        remaining = self.context_tokens - self.tokens(latest)
        if remaining < 0:
            raise ChatError(422, "The saved message exceeds the current model input budget.")
        history = []
        async with aclosing(self.storage.recent_pairs(attempt)) as pairs:
            async for pair in pairs:
                cost = sum(self.tokens(message) for message in pair)
                if cost > remaining:
                    break
                remaining -= cost
                history.append(pair)
        return [message for pair in reversed(history) for message in pair] + [latest]

    async def stream(self, attempt: ReplyAttempt) -> AsyncIterator[tuple[str, dict[str, str]]]:
        completed_id = None
        failure = "The assistant couldn't finish this reply. Try again."
        try:
            yield "started", {"conversation_id": str(attempt.conversation_id), "user_message_id": str(attempt.user_message_id)}
            pieces = []
            deadline = asyncio.get_running_loop().time() + self.timeout
            async with asyncio.timeout_at(deadline):
                messages = await self.model_context(attempt)
            async with aclosing(self.model.stream(messages)) as response:
                while True:
                    async with asyncio.timeout_at(deadline):
                        text = await anext(response, None)
                    if text is None:
                        break
                    if text:
                        pieces.append(text)
                        yield "delta", {"text": text}
            content = "".join(pieces)
            if not content.strip():
                raise ChatError(502, "The model returned an empty reply. Try again.")
            async with asyncio.timeout_at(deadline):
                completed_id = await self.storage.complete_reply(attempt, content)
        except ChatError as error:
            failure = error.detail
        except TimeoutError:
            failure = "The reply timed out. Try again."
        except Exception as error:
            logger.warning("Reply failed (%s)", type(error).__name__)
        finally:
            if completed_id is None:
                with CancelScope(shield=True):
                    try:
                        await self.storage.fail_reply(attempt)
                    except Exception as error:
                        logger.warning("Could not clear reply attempt (%s)", type(error).__name__)
        if completed_id is None:
            yield "failed", {"message": failure}
        else:
            yield "completed", {"assistant_message_id": str(completed_id)}
