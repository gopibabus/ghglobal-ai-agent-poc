# Keep conversation content out of traces

Add Langfuse once the first chat path works. Record the model, duration, token counts when available, and a sanitized failure category. Keep message and reply text out of traces so debugging model calls does not create a second copy of private conversations.
