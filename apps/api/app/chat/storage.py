from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .models import ChatError, Conversation, ConversationSummary, Message, PromptMessage, ReplyAttempt


class ChatStorage:
    def __init__(self, database_url: str):
        self.pool = AsyncConnectionPool(database_url, open=False, min_size=1, max_size=8, kwargs={"row_factory": dict_row})

    async def initialize(self) -> None:
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        async with self.pool.connection() as db:
            await db.execute("SELECT pg_advisory_xact_lock(182053897)")
            await db.execute(schema)

    async def list_conversations(self) -> list[ConversationSummary]:
        async with self.pool.connection() as db:
            rows = await db.execute("SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC, id")
            return [ConversationSummary.model_validate(row) for row in await rows.fetchall()]

    async def get_conversation(self, conversation_id: UUID) -> Conversation:
        async with self.pool.connection() as db:
            rows = await db.execute("SELECT id, title, updated_at FROM conversations WHERE id = %s", (conversation_id,))
            conversation = await rows.fetchone()
            if conversation is None:
                raise ChatError(404, "Conversation not found.")
            rows = await db.execute(
                """
                SELECT user_message_id, user_content, reply_message_id, reply_content,
                    CASE WHEN status = 'running' AND expires_at <= now() THEN 'failed' ELSE status END AS status
                FROM turns WHERE conversation_id = %s ORDER BY position
                """,
                (conversation_id,),
            )
            messages = []
            for row in await rows.fetchall():
                messages.append(Message(id=row["user_message_id"], role="user", content=row["user_content"],
                                        reply_status=row["status"]))
                if row["reply_message_id"]:
                    messages.append(Message(id=row["reply_message_id"], role="assistant", content=row["reply_content"]))
            return Conversation(**conversation, messages=messages)

    async def start_reply(
        self,
        *,
        conversation_id: UUID | None,
        content: str | None = None,
        retry_id: UUID | None = None,
        lease_seconds: int,
    ) -> ReplyAttempt:
        attempt_id = uuid4()
        async with self.pool.connection() as db:
            if conversation_id is None:
                conversation_id = uuid4()
                title = " ".join((content or "").split())
                if len(title) > 67:
                    title = title[:67].rstrip() + "…"
                await db.execute("INSERT INTO conversations (id, title) VALUES (%s, %s)", (conversation_id, title))
            else:
                lock = await db.execute("SELECT id FROM conversations WHERE id = %s FOR UPDATE", (conversation_id,))
                if await lock.fetchone() is None:
                    raise ChatError(404, "Conversation not found.")
                await db.execute(
                    """
                    UPDATE turns SET status = 'failed', attempt_id = NULL, expires_at = NULL
                    WHERE conversation_id = %s AND status = 'running' AND expires_at <= now()
                    """,
                    (conversation_id,),
                )
                running = await db.execute(
                    "SELECT 1 FROM turns WHERE conversation_id = %s AND status = 'running'", (conversation_id,),
                )
                if await running.fetchone() is not None:
                    raise ChatError(409, "A reply is already running in this conversation.")

            if retry_id is None:
                rows = await db.execute(
                    """
                    INSERT INTO turns (conversation_id, user_message_id, user_content, status, attempt_id, expires_at)
                    VALUES (%s, %s, %s, 'running', %s, now() + %s * interval '1 second')
                    RETURNING user_message_id, position, user_content
                    """,
                    (conversation_id, uuid4(), content, attempt_id, lease_seconds),
                )
            else:
                target = await db.execute(
                    "SELECT status FROM turns WHERE conversation_id = %s AND user_message_id = %s",
                    (conversation_id, retry_id),
                )
                row = await target.fetchone()
                if row is None:
                    raise ChatError(404, "Message not found in this conversation.")
                if row["status"] != "failed":
                    raise ChatError(409, "Only a failed reply can be retried.")
                rows = await db.execute(
                    """
                    UPDATE turns SET status = 'running', attempt_id = %s, expires_at = now() + %s * interval '1 second'
                    WHERE conversation_id = %s AND user_message_id = %s
                    RETURNING user_message_id, position, user_content
                    """,
                    (attempt_id, lease_seconds, conversation_id, retry_id),
                )
            row = await rows.fetchone()
            await db.execute("UPDATE conversations SET updated_at = now() WHERE id = %s", (conversation_id,))
            return ReplyAttempt(conversation_id=conversation_id, attempt_id=attempt_id, **row)

    async def recent_pairs(self, attempt: ReplyAttempt) -> AsyncIterator[list[PromptMessage]]:
        async with self.pool.connection() as db, db.cursor(name="chat_history") as cursor:
            await cursor.execute(
                """
                SELECT user_content, reply_content FROM turns
                WHERE conversation_id = %s AND position < %s ORDER BY position DESC
                """,
                (attempt.conversation_id, attempt.position),
            )
            async for row in cursor:
                messages = [PromptMessage("user", row["user_content"])]
                if row["reply_content"] is not None:
                    messages.append(PromptMessage("assistant", row["reply_content"]))
                yield messages

    async def complete_reply(self, attempt: ReplyAttempt, content: str) -> UUID:
        reply_id = uuid4()
        async with self.pool.connection() as db:
            # Keep the lock order shared by starting and finishing an attempt.
            await db.execute("SELECT id FROM conversations WHERE id = %s FOR UPDATE", (attempt.conversation_id,))
            result = await db.execute(
                """
                UPDATE turns SET status = 'completed', reply_message_id = %s, reply_content = %s,
                    attempt_id = NULL, expires_at = NULL
                WHERE user_message_id = %s AND attempt_id = %s AND expires_at > now()
                """,
                (reply_id, content, attempt.user_message_id, attempt.attempt_id),
            )
            if result.rowcount != 1:
                raise ChatError(409, "This reply attempt expired. Retry the saved message.")
            await db.execute("UPDATE conversations SET updated_at = now() WHERE id = %s", (attempt.conversation_id,))
        return reply_id

    async def fail_reply(self, attempt: ReplyAttempt) -> None:
        async with self.pool.connection() as db:
            await db.execute(
                """
                UPDATE turns SET status = 'failed', attempt_id = NULL, expires_at = NULL
                WHERE user_message_id = %s AND attempt_id = %s
                """,
                (attempt.user_message_id, attempt.attempt_id),
            )
