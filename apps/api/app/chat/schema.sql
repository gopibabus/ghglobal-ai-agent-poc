CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY,
    title TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS turns (
    position BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    user_message_id UUID NOT NULL UNIQUE,
    user_content TEXT NOT NULL,
    reply_message_id UUID UNIQUE,
    reply_content TEXT,
    status TEXT NOT NULL CHECK (status IN ('running', 'failed', 'completed')),
    attempt_id UUID,
    expires_at TIMESTAMPTZ,
    CONSTRAINT reply_state CHECK (
        (status = 'running' AND attempt_id IS NOT NULL AND expires_at IS NOT NULL
            AND reply_message_id IS NULL AND reply_content IS NULL)
        OR (status = 'failed' AND attempt_id IS NULL AND expires_at IS NULL
            AND reply_message_id IS NULL AND reply_content IS NULL)
        OR (status = 'completed' AND attempt_id IS NULL AND expires_at IS NULL
            AND reply_message_id IS NOT NULL AND reply_content IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS turns_conversation_position ON turns (conversation_id, position);
CREATE UNIQUE INDEX IF NOT EXISTS turns_one_active_reply ON turns (conversation_id) WHERE status = 'running';
