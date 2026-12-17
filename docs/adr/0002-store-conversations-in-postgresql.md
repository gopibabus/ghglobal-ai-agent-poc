# Store conversations in PostgreSQL

PostgreSQL is the source of truth for conversations and their messages. The transcript must be available when a user reopens a conversation, regardless of which model or agent workflow produced its replies.

The UI shows the full transcript. Each model request includes the latest user message and as much recent history as fits within the input budget.

Save the user's message before generating a reply. Save the assistant's message once the reply completes. A failed reply keeps the original user message available for retry.
