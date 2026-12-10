# GH Global AI Agent codebase guide

GH Global AI Agent is a local assistant chat application. A contributor can start a conversation, watch a reply stream in, reload the browser, and continue the same conversation. A failed reply can be retried from the saved user message.

Next.js serves the browser interface and forwards chat requests to FastAPI. FastAPI owns the conversation and reply logic, calls OpenAI through LangChain, and stores the transcript in PostgreSQL. [Backend architecture](adr/0001-run-langchain-in-fastapi.md)

## Run the project locally

Follow the [README](../README.md#run-locally) to set up `.env` and start the stack with `docker compose up --build --wait`. The default addresses are [Chat on port 3000](http://localhost:3000) and [Swagger UI on port 8000](http://localhost:8000/docs). Swagger shows endpoint parameters, response examples, and the chat stream events.

## How the Python backend starts

1. **Read configuration.** Docker Compose supplies the database URL and passes the chat settings from `.env` into the API container. `Settings.from_environment()` reads the OpenAI key, model name, context budget, and reply timeout. [Compose](../compose.yaml) · [Settings](../apps/api/app/settings.py)
2. **Create the FastAPI app.** The backend container starts Uvicorn, the HTTP server, with `app.main:create_app --factory`. `create_app()` creates `ChatStorage` and a `LangChainReplyModel`, passes both into `ChatReplies`, and mounts the chat router. This is the same wiring step as creating an Express app and mounting its router. [Backend Dockerfile](../apps/api/Dockerfile) · [Application factory](../apps/api/app/main.py)
3. **Open PostgreSQL.** FastAPI's lifespan handler opens the connection pool and calls `storage.initialize()` before serving requests. That method applies the initial SQL schema. The lifespan handler closes the pool at shutdown. The `chat-data` volume keeps conversations across ordinary Compose restarts. [Storage initialization](../apps/api/app/chat/storage.py) · [Database schema](../apps/api/app/chat/schema.sql)

## Follow a message from the browser to OpenAI

1. **Submit the message.** The browser calls `POST /api/conversations` for a new conversation or `POST /api/conversations/{conversation_id}/messages` for a follow-up. The Next.js route forwards the request and passes the response body back as a stream. [Browser API client](../apps/web/lib/chat-api.ts) · [Next.js proxy](../apps/web/app/api/conversations/%5B%5B...segments%5D%5D/route.ts)
2. **Validate and save.** FastAPI validates the body with `MessageInput`, then calls `storage.start_reply()`. That saves the user message and marks its reply `running`. For an existing conversation, a row lock and a unique index enforce one active reply at a time. The response stream starts with a `started` event containing the conversation and user message IDs. [Routes](../apps/api/app/chat/routes.py) · [Request models](../apps/api/app/chat/models.py) · [Storage](../apps/api/app/chat/storage.py)
3. **Assemble the model input.** `ChatReplies.model_context()` starts with the latest user message, adds earlier messages from the same conversation within `CHAT_CONTEXT_TOKENS`, and puts them in chronological order. The full transcript remains available when the browser reopens the conversation. For example, a follow-up asking for a dog's name can refer to an earlier message that named Milo. [Reply orchestration](../apps/api/app/chat/replies.py) · [Conversation storage decision](adr/0002-store-conversations-in-postgresql.md)
4. **Stream the answer.** The LangChain adapter produces text chunks. `ChatReplies.stream()` sends each piece as a `delta` event, and the browser appends it to the visible reply. [Model adapter](../apps/api/app/chat/langchain_model.py) · [Streaming decision](adr/0003-stream-replies-over-http.md)
5. **Finish or retry.** On success, the backend saves the complete assistant message before sending `completed`. On failure or timeout, it marks the attempt `failed` and keeps the original user message available. Retry sends `POST /api/conversations/{conversation_id}/messages/{message_id}/retry` and uses that saved message. [Reply orchestration](../apps/api/app/chat/replies.py) · [Retry route](../apps/api/app/chat/routes.py)

## Where LangChain fits

OpenAI generates the reply. LangChain builds the model workflow, and LangGraph runs it inside the FastAPI process. The integration lives in [langchain_model.py](../apps/api/app/chat/langchain_model.py).

- `ChatOpenAI(...)` configures the provider connection using the model name, key, and timeout.
- `create_agent(model=model, tools=[])` builds the workflow with an empty tool list. The workflow runs one model call to produce the reply.
- `agent.astream(...)` runs the workflow with our selected `HumanMessage` and `AIMessage` objects. The adapter reads `AIMessageChunk` objects and yields their text to `ChatReplies`. In JavaScript terms, this is the Python equivalent of consuming an `AsyncGenerator` with `for await...of`. [LangChain streaming reference](https://docs.langchain.com/oss/python/langchain/streaming)

`ReplyModel` in [models.py](../apps/api/app/chat/models.py) defines the interface between the application and the model. It takes a sequence of messages and yields text. `create_app()` can accept a substitute with that interface, so the chat routes and PostgreSQL behavior can be tested with predictable replies. The library source itself is installed by `uv` into `apps/api/.venv`. On Windows, look under `.venv/Lib/site-packages` for the `langchain`, `langchain_openai`, and `langgraph` packages.

## Backend file reference

Paths in this section are relative to `apps/api`.

| File | Contents and responsibility |
| --- | --- |
| [`app/main.py`](../apps/api/app/main.py) | Creates FastAPI, wires the dependencies, manages startup and shutdown, and registers the HTTP error handler. |
| [`app/settings.py`](../apps/api/app/settings.py) | Defines the backend settings, their defaults, and the environment variables that supply them. |
| [`app/__init__.py`](../apps/api/app/__init__.py), [`app/chat/__init__.py`](../apps/api/app/chat/__init__.py) | Empty package markers for Python imports. |
| [`app/chat/routes.py`](../apps/api/app/chat/routes.py) | Defines the conversation endpoints, their OpenAPI examples, and the HTTP encoding for Server-Sent Events. |
| [`app/chat/models.py`](../apps/api/app/chat/models.py) | Defines Pydantic request and response models, the model interface, and the data for an in-progress reply attempt. |
| [`app/chat/replies.py`](../apps/api/app/chat/replies.py) | Selects context, sets the reply deadline, streams text events, and decides when to save or fail an attempt. |
| [`app/chat/storage.py`](../apps/api/app/chat/storage.py) | Uses `psycopg` to read and write PostgreSQL. Owns transactions, conversation ordering, and reply state changes. |
| [`app/chat/schema.sql`](../apps/api/app/chat/schema.sql) | Creates the `conversations` and `turns` tables and their constraints and indexes. One turn holds a user message, the reply status, and the assistant message once saved. |
| [`app/chat/langchain_model.py`](../apps/api/app/chat/langchain_model.py) | Adapts the app's messages to LangChain, runs the OpenAI workflow, and converts its output into text chunks. |
| [`tests/conftest.py`](../apps/api/tests/conftest.py) | Creates an isolated PostgreSQL schema for each test and cleans it up afterward. |
| [`tests/test_chat.py`](../apps/api/tests/test_chat.py) | Exercises the FastAPI interface with real PostgreSQL and a deterministic model substitute. Covers the chat flow, persistence, retries, deadlines, concurrent requests, and Swagger. |
| [`tests/test_openai_stream.py`](../apps/api/tests/test_openai_stream.py) | Exercises the real LangChain adapter against a local OpenAI-compatible test server. Checks how complete and truncated streams affect the saved transcript. |
| [`pyproject.toml`](../apps/api/pyproject.toml), [`uv.lock`](../apps/api/uv.lock) | Declare Python dependencies and record the resolved versions that `uv` installs. These play the roles of `package.json` and `package-lock.json`. |
| [`Dockerfile`](../apps/api/Dockerfile), [`.dockerignore`](../apps/api/.dockerignore) | Build separate runtime and test images. Keep the host Python environment and caches out of the build context. |

## Frontend file reference

Paths in this section are relative to `apps/web`.

| File | Contents and responsibility |
| --- | --- |
| [`app/page.tsx`](../apps/web/app/page.tsx) | Mounts `ChatWorkspace` at the home page. |
| [`app/layout.tsx`](../apps/web/app/layout.tsx), [`app/globals.css`](../apps/web/app/globals.css) | Set the root document, page metadata, global Tailwind styles, and theme tokens. |
| [`components/chat-workspace.tsx`](../apps/web/components/chat-workspace.tsx) | Owns the conversation sidebar, selected conversation, composer, and visible reply. The `chat` query parameter lets a selected conversation reopen on reload. |
| [`lib/chat-api.ts`](../apps/web/lib/chat-api.ts) | Defines the frontend conversation types, loads conversation data, and parses the backend's named stream events. |
| [Conversation route handler](../apps/web/app/api/conversations/%5B%5B...segments%5D%5D/route.ts) | Uses the server-side `CHAT_API_URL` setting to forward browser requests to FastAPI. |
| [`components/ui/button.tsx`](../apps/web/components/ui/button.tsx), [`components/ui/textarea.tsx`](../apps/web/components/ui/textarea.tsx) | Provide the reusable shadcn/ui button and textarea. |
| [`lib/utils.ts`](../apps/web/lib/utils.ts) | Provides `cn()` to combine and merge Tailwind classes. |
| [`components.json`](../apps/web/components.json), [`postcss.config.mjs`](../apps/web/postcss.config.mjs), [`tsconfig.json`](../apps/web/tsconfig.json) | Configure shadcn/ui, Tailwind's PostCSS plugin, and TypeScript. |
| [`package.json`](../apps/web/package.json), [`package-lock.json`](../apps/web/package-lock.json) | Define npm commands and the frontend dependency tree. |
| [`Dockerfile`](../apps/web/Dockerfile), [`.dockerignore`](../apps/web/.dockerignore) | Build and run the production Next.js app in Docker. Keep local dependencies, build output, and environment files out of the image build context. |

## Root files and project decisions

| File | Contents and responsibility |
| --- | --- |
| [`README.md`](../README.md) | Local setup, the commands to start and stop the app, and the test command. |
| [`compose.yaml`](../compose.yaml) | Connects the `web`, `api`, and `db` services. Defines the PostgreSQL volume and the `api-test` service. |
| [`.env.example`](../.env.example), [`.gitignore`](../.gitignore) | Show the supported local settings and keep the real `.env`, dependency folders, and generated files out of Git. |
| [`GLOSSARY.md`](../GLOSSARY.md) | Defines terms used across the code and docs, including conversation, message, and transcript. |
| [Architecture decisions](adr/) | Explain [backend ownership](adr/0001-run-langchain-in-fastapi.md), [transcript storage](adr/0002-store-conversations-in-postgresql.md), [HTTP streaming](adr/0003-stream-replies-over-http.md), and [privacy for future traces](adr/0004-keep-conversation-content-out-of-traces.md). |
| [Milestone spec](specs/local-chat-milestone.md), [checkpoints](specs/local-chat-checkpoints.md) | Record the first milestone's behavior and what was verified. The spec also records follow-on work such as sign-in, Langfuse tracing, and document search. |

## Make and verify a change

Start with the file that owns the behavior. For a new stream event, update the backend event producer and the Swagger examples, then update the parser and rendering in the frontend. For a conversation storage change, check the `CREATE TABLE IF NOT EXISTS` statements in `schema.sql`. They create a fresh schema. Changes to existing tables need a migration that preserves saved conversations. [Stream event producer](../apps/api/app/chat/replies.py) · [Frontend stream parser](../apps/web/lib/chat-api.ts) · [Database schema](../apps/api/app/chat/schema.sql)

Run the backend suite from the repo root. It uses a local PostgreSQL database and substitutes the model call, so contributors can run it without a hosted API key.

```sh
docker compose run --build --rm api-test
```

For an end-to-end browser check with OpenAI configured, send `My dog's name is Milo`, watch the reply stream, and reload. Reopen the saved conversation from the sidebar and ask `What's my dog's name?`. Check the transcript after a second reload. [Local demo instructions](../README.md#run-locally)
