from collections.abc import AsyncGenerator, Sequence

from langchain.agents import create_agent
from langchain.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_openai import ChatOpenAI

from ..settings import Settings
from .models import ChatError, PromptMessage


class LangChainReplyModel:
    def __init__(self, settings: Settings):
        self.agent = None
        if settings.openai_api_key:
            model = ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                timeout=settings.reply_timeout,
                max_retries=0,
            )
            self.agent = create_agent(model=model, tools=[])

    async def stream(self, messages: Sequence[PromptMessage]) -> AsyncGenerator[str, None]:
        if self.agent is None:
            raise ChatError(503, "Set OPENAI_API_KEY in the backend environment and restart FastAPI before retrying.")

        inputs = [HumanMessage(item.content) if item.role == "user" else AIMessage(item.content) for item in messages]
        async for item in self.agent.astream({"messages": inputs}, stream_mode="messages", version="v2"):
            chunk, _metadata = item["data"]
            if isinstance(chunk, AIMessageChunk):
                metadata = chunk.response_metadata
                finish_reason = metadata.get("normalized_finish_reason") or metadata.get("finish_reason")
                if finish_reason in {"length", "content_filter", "error", "incomplete", "failed"}:
                    raise ChatError(502, "The model stopped before finishing this reply. Try again.")
                if chunk.text:
                    yield chunk.text
