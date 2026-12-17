# Local chat implementation checkpoints

Scope and acceptance criteria live in the [local chat milestone spec](local-chat-milestone.md). Verify each checkpoint and report what passed before starting the next one.

| Checkpoint | Status | Done when |
| --- | --- | --- |
| 1. Repo layout and dependencies | Verified | The `apps/api` and `apps/web` directories have their own dependency manifests and lockfiles. Both dependency sets install, and Git ignores local environments, caches, and build outputs. |
| 2. Frontend scaffold | Verified | A minimal Next.js App Router screen renders using TypeScript, Tailwind, and shadcn/ui. The production frontend build passes independently of the backend. |
| 3. Backend and PostgreSQL startup | Verified | Docker Compose starts PostgreSQL and FastAPI, initializes the schema, and serves Swagger at `/docs`. The startup instructions work on a fresh checkout. |
| 4. Save, stream, and reopen a conversation | Verified | The documented FastAPI endpoints pass the successful streaming, transcript persistence, and follow-up tests using real PostgreSQL and a deterministic model. |
| 5. Failed replies and overlapping requests | Verified | The integration tests cover mid-stream failure, retry without a duplicate user message, and two overlapping requests for one conversation. |
| 6. Connect the UI and verify the demo | Verified | The browser can start, reopen, and continue a conversation, show reply failures, and retry. The documented Docker Compose demo streams a real OpenAI reply when a credential is configured. |

## Verification evidence

Checkpoint 1 passed. `uv lock --check` and `uv sync --check` confirmed the Python environment matches its lockfile. `npm ls --depth=0` and `next --version` confirmed the frontend dependencies are installed.

Checkpoint 2 passed. `npm run build` compiled, type-checked, and prerendered the frontend shell.

Checkpoint 3 passed. Docker Compose built and started a fresh PostgreSQL volume and the FastAPI image. Both containers reported healthy, and `/docs` and `/openapi.json` returned the documented conversation interface.

Checkpoints 4 and 5 passed. On the final source files, `docker compose up --build --wait` succeeded and `docker compose run --build --rm api-test` passed eight tests against PostgreSQL, including persistence across API restarts, context isolation and trimming, streamed failure, timeout, retry, and overlap protection. A local OpenAI-protocol fixture also verified that the LangChain integration saves a completed stream and leaves a truncated reply available for retry.

Checkpoint 6 passed browser verification with live OpenAI replies and real PostgreSQL. Reply text appeared before completion. After reloading and reopening the conversation from the sidebar, the model recalled the fictional dog's name, and the follow-up reply survived another reload. The deterministic browser checks also verified the mobile history drawer and retry without duplicate user messages.
