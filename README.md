# GH Global AI Agent

Local, single-user assistant chat built with Next.js, FastAPI, LangChain, and PostgreSQL.

## Run locally

Install Docker with the Compose plugin. Copy `.env.example` to `.env` and set `OPENAI_API_KEY` for hosted replies. `OPENAI_MODEL` selects the model used by the Python backend. Start the stack from the repository root.

```sh
docker compose up --build --wait
```

Open the [chat app](http://localhost:3000) and [Swagger UI](http://localhost:8000/docs). The ports can be changed in `.env`. FastAPI initializes the conversation schema on startup. The `chat-data` volume retains conversations across restarts.

To try a follow-up, send “My dog's name is Milo” and watch the reply stream. Reload the page, reopen the conversation from the sidebar, and ask “What's my dog's name?” The earlier message should inform the answer.

Stop the stack with `docker compose down`.

## Integration tests

```sh
docker compose run --build --rm api-test
```

The tests use PostgreSQL and a deterministic reply model. Each test uses its own database schema. For host development, `apps/api` uses `uv` and `apps/web` uses npm. Set `TEST_DATABASE_URL` before running `uv run python -m pytest` against a PostgreSQL instance you control.

## Walk through a reply

Start with the composer in `apps/web`. The FastAPI conversation routes receive the message, and the chat module saves it before reading the history that fits the model's input budget. The LangChain integration sends those messages to the configured model. FastAPI streams reply text back to the browser and signals completion after PostgreSQL saves the assistant message.

[Codebase guide](docs/codebase-guide.md) covers backend startup, the path of a streamed reply, and what each source file owns.

[Milestone spec](docs/specs/local-chat-milestone.md) · [Implementation checkpoints](docs/specs/local-chat-checkpoints.md)
