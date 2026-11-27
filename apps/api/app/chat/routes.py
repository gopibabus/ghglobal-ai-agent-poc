import json
from contextlib import aclosing
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from fastapi.sse import EventSourceResponse, format_sse_event

from .models import Conversation, ConversationSummary, MessageInput, ReplyAttempt
from .replies import ChatReplies
from .storage import ChatStorage

EXAMPLE_ID = "83b5baad-a06f-47fb-90ac-1806a84950cc"
EXAMPLE_MESSAGE_ID = "c8cf6f3a-094a-42dc-9766-e51526a93716"
EXAMPLE_REPLY_ID = "25b66b43-483c-4ff3-9ce0-648ad1c8b507"
EXAMPLE_SUMMARY = {"id": EXAMPLE_ID, "title": "My dog's name is Milo.", "updated_at": "2026-01-01T09:00:00Z"}
EXAMPLE_CONVERSATION = {
    **EXAMPLE_SUMMARY,
    "messages": [
        {"id": EXAMPLE_MESSAGE_ID, "role": "user", "content": "My dog's name is Milo.", "reply_status": "completed"},
        {"id": EXAMPLE_REPLY_ID, "role": "assistant", "content": "Got it.", "reply_status": None},
    ],
}
STREAM_DESCRIPTION = (
    "The response starts with `started` (conversation_id and user_message_id). "
    "Each `delta` contains text. The stream ends with `completed` (assistant_message_id) "
    "after the transcript is saved, or `failed` (message) when the reply can be retried."
)
STREAM_RESPONSES = {
    200: {
        "description": "Server-Sent Events with JSON payloads.",
        "content": {"text/event-stream": {"examples": {
            "success": {"value": (
                f'event: started\ndata: {{"conversation_id":"{EXAMPLE_ID}",'
                f'"user_message_id":"{EXAMPLE_MESSAGE_ID}"}}\n\n'
                'event: delta\ndata: {"text":"Got it."}\n\n'
                f'event: completed\ndata: {{"assistant_message_id":"{EXAMPLE_REPLY_ID}"}}\n\n'
            )},
            "failure": {"value": 'event: failed\ndata: {"message":"The reply timed out. Try again."}\n\n'},
        }}},
    },
}
MESSAGE_RESPONSES = {
    **STREAM_RESPONSES,
    422: {
        "description": "Invalid request or message exceeds the model input budget.",
        "content": {"application/json": {
            "schema": {"oneOf": [
                {"$ref": "#/components/schemas/HTTPValidationError"},
                {"type": "object", "required": ["detail"], "properties": {"detail": {"type": "string"}}},
            ]},
            "examples": {
                "invalid_body": {"value": {"detail": [{"loc": ["body", "content"], "msg": "Message text is required", "type": "string_too_short"}]}},
                "input_budget": {"value": {"detail": "This message exceeds the model input budget. Shorten it and try again."}},
            },
        }},
    },
}


def error_response(detail: str) -> dict:
    return {"description": detail, "content": {"application/json": {"example": {"detail": detail}}}}


class ChatStreamResponse(EventSourceResponse):
    async def stream_response(self, send):
        try:
            await super().stream_response(send)
        finally:
            # Close the producer even when the client disconnects while an event is being sent.
            with CancelScope(shield=True):
                await self.body_iterator.aclose()


def chat_router(storage: ChatStorage, replies: ChatReplies) -> APIRouter:
    router = APIRouter(prefix="/api/conversations", tags=["Conversations"])

    def stream(attempt: ReplyAttempt) -> EventSourceResponse:
        async def body():
            async with aclosing(replies.stream(attempt)) as events:
                async for name, payload in events:
                    yield format_sse_event(event=name, data_str=json.dumps(payload, ensure_ascii=False))

        return ChatStreamResponse(body(), headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @router.get("", summary="List recent conversations", responses={
        200: {"content": {"application/json": {"example": [EXAMPLE_SUMMARY]}}},
    })
    async def list_conversations() -> list[ConversationSummary]:
        return await storage.list_conversations()

    @router.get("/{conversation_id}", summary="Open a conversation", responses={
        200: {"content": {"application/json": {"example": EXAMPLE_CONVERSATION}}},
        404: error_response("Conversation not found."),
    })
    async def get_conversation(conversation_id: UUID) -> Conversation:
        return await storage.get_conversation(conversation_id)

    @router.post("", summary="Start a conversation", description=STREAM_DESCRIPTION,
                 response_class=StreamingResponse, responses=MESSAGE_RESPONSES)
    async def start_conversation(message: MessageInput) -> EventSourceResponse:
        replies.validate_message(message.content)
        return stream(await storage.start_reply(conversation_id=None, content=message.content,
                                               lease_seconds=replies.timeout + 15))

    @router.post("/{conversation_id}/messages", summary="Send a message", description=STREAM_DESCRIPTION,
                 response_class=StreamingResponse, responses={
        **MESSAGE_RESPONSES,
        404: error_response("Conversation not found."),
        409: error_response("A reply is already running in this conversation."),
    })
    async def send_message(conversation_id: UUID, message: MessageInput) -> EventSourceResponse:
        replies.validate_message(message.content)
        return stream(await storage.start_reply(conversation_id=conversation_id, content=message.content,
                                               lease_seconds=replies.timeout + 15))

    @router.post("/{conversation_id}/messages/{message_id}/retry", summary="Retry a failed reply",
                 description=STREAM_DESCRIPTION, response_class=StreamingResponse, responses={
        **STREAM_RESPONSES,
        404: error_response("Message not found in this conversation."),
        409: {
            "description": "The reply has not failed, or another reply is already running.",
            "content": {"application/json": {"examples": {
                "not_retryable": {"value": {"detail": "Only a failed reply can be retried."}},
                "active_reply": {"value": {"detail": "A reply is already running in this conversation."}},
            }}},
        },
    })
    async def retry_reply(conversation_id: UUID, message_id: UUID) -> EventSourceResponse:
        return stream(await storage.start_reply(conversation_id=conversation_id, retry_id=message_id,
                                               lease_seconds=replies.timeout + 15))

    return router
