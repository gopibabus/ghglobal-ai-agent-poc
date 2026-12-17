# First local chat milestone

Status: Draft

## Problem statement

We need a working baseline for a general-purpose assistant that contributors can run locally and extend together. The first milestone should prove the full chat path and make it easy to learn how the frontend, Python backend, LangChain, and database fit together. A user should be able to close the browser, return to a saved conversation, and keep talking about the same subject.

## Solution

Build a local, single-user text chat. The user starts a conversation, sees the assistant's reply appear as it is generated, and can reopen that conversation from a recent-conversations sidebar. A follow-up uses earlier messages from that conversation. If generation fails, the user can retry the reply from the message they already sent.

The first successful demo starts the app with Docker Compose, opens a new chat, sends “My dog's name is Milo,” and watches the reply stream. After reloading the browser, the user opens the same conversation and asks “What's my dog's name?” The saved transcript is visible, and the reply uses the earlier message.

## User stories

1. As a contributor, I want documented local setup and one Docker Compose command to start the app after configuration, so I can run the same stack as the rest of the team.
2. As a contributor, I want to configure the OpenAI credential and model on the backend, so I can run real replies with my own settings.
3. As a user, I want to start a conversation from the sidebar, so I can begin a new topic.
4. As a user, I want to submit a text message and see the assistant's reply arrive progressively, so I can begin reading while it is generated.
5. As a user, I want recent conversations to have titles derived from their first messages, so I can find the one I want to reopen.
6. As a user, I want a completed conversation to survive a browser reload, so I can reopen it and read the full transcript.
7. As a user, I want a follow-up to use relevant recent messages from the same conversation, so I can refer to details I already provided.
8. As a user, I want older messages to remain visible even when the model receives only the history that fits its input budget, so I can still review what was said.
9. As a user, I want to know when a reply fails, so I can tell whether the text I saw was complete.
10. As a user, I want to retry a failed reply from my saved message, so the transcript keeps one copy of what I sent.
11. As a user, I want only one active reply per conversation, so two tabs cannot produce competing replies for the same conversation.
12. As a frontend contributor, I want Swagger documentation for every endpoint, including examples of stream events and errors, so I can integrate directly against the HTTP interface.
13. As a contributor, I want tests that exercise the chat flow with real PostgreSQL and predictable model replies, so I can verify changes without an OpenAI credential.

## Implementation decisions

- Run Next.js with shadcn/ui, one FastAPI backend, and PostgreSQL from the same repository with Docker Compose. FastAPI runs the LangChain harness in-process. The local setup instructions cover backend configuration, database initialization, startup, and the chat demo. [ADR 0001](../adr/0001-run-langchain-in-fastapi.md)
- Keep list, open, send, and retry behavior in the backend `chat` module. FastAPI routes validate HTTP requests and translate outcomes into documented responses. The frontend renders the conversation list, composer, transcript, streamed reply, and failure state. The model integration translates between LangChain and the chat module's reply interface.
- PostgreSQL owns saved conversations and their ordered messages. For each reply, use the current user message and as much recent history from that conversation as fits within the input budget. Use one configurable hosted OpenAI model through LangChain. Keep the OpenAI credential on the backend. [ADR 0002](../adr/0002-store-conversations-in-postgresql.md)
- Save the user message before generating a reply. Save the assistant message when generation succeeds, and signal completion after the save succeeds. On failure, keep the user message eligible for retry and leave incomplete assistant text out of the saved transcript. A retry refers to the existing user message.
- Enforce one active reply per conversation on the backend. Keep the reply available for retry when an attempt fails, and allow a new request once the active attempt ends.
- Accept a message with an HTTP POST and stream Server-Sent Events on the same response. Expose application-level events for incremental text, successful completion, and failure. Use FastAPI's generated OpenAPI schema and Swagger UI at `/docs`. Each endpoint documents request and response shapes, status codes, and error examples. The streaming endpoint also describes event names, payloads, and completion behavior. [ADR 0003](../adr/0003-stream-replies-over-http.md)

## Testing decisions

Use the FastAPI HTTP interface as the automated test surface for the chat flow. Exercise the chat routes, reply handling, and database persistence together with real PostgreSQL. Substitute a deterministic model at the model integration so tests can force success, a pause, or a failure. Verify behavior through HTTP responses and the reopened transcript. These tests establish the repo's first integration-test pattern.

- **Successful reply.** Sending a message yields incremental text events and a completion event. Reopening the conversation returns the saved user and assistant messages in order.
- **Conversation context.** A follow-up uses recent messages from its own conversation. A long transcript remains readable in full while the model receives the bounded history.
- **Failure and retry.** A model failure after some streamed text produces a failure event and leaves the saved user message available. Retrying produces a completed reply and preserves a single copy of the original user message.
- **Overlapping requests.** While a reply is active, a second send or retry in the same conversation gets a documented conflict response. The active reply can still finish successfully.
- **Browser verification.** Run the demo from a fresh local setup with a configured OpenAI credential. Check that reply text appears before completion, the sidebar can reopen the saved conversation after a reload, and Swagger documents the endpoints used by the UI.

## Follow-on milestones

- Add Langfuse after the first chat path is working. Traces capture model, duration, token usage when available, and sanitized failures. [ADR 0004](../adr/0004-keep-conversation-content-out-of-traces.md)
- Add sign-in and private conversation ownership before sharing the POC with 2–5 testers. Include Markdown with code blocks and conversation deletion in that POC.
- Introduce document Q&A and choose between Chroma and Qdrant after the general-purpose chat POC.

## Further notes

Use the first working reply as the teaching example. Walk through one request from the Next.js composer to FastAPI, inspect which messages go to LangChain, and follow the streamed text back to the browser. Then reopen the conversation to see how the saved transcript and the model input serve different jobs.
