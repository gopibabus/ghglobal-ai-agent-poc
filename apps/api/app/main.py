import asyncio
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .chat.langchain_model import LangChainReplyModel
from .chat.models import ChatError, ReplyModel
from .chat.replies import ChatReplies
from .chat.routes import chat_router
from .chat.storage import ChatStorage
from .settings import Settings

# psycopg's async connection needs a selector event loop on Windows.
if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def create_app(settings: Settings | None = None, *, model: ReplyModel | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    storage = ChatStorage(settings.database_url)
    replies = ChatReplies(storage, model if model is not None else LangChainReplyModel(settings),
                          settings.context_tokens, settings.reply_timeout)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await storage.pool.open(wait=True)
        try:
            await storage.initialize()
            yield
        finally:
            await storage.pool.close()

    app = FastAPI(title="GH Global Chat API", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(ChatError)
    async def chat_error(_request: Request, error: ChatError) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": error.detail})

    app.include_router(chat_router(storage, replies))
    return app
