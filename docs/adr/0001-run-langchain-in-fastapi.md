# Run the LangChain harness inside FastAPI

The chat POC uses a single FastAPI backend that owns the conversation lifecycle and runs the LangChain harness in the same Python process. The Next.js frontend, FastAPI backend, and PostgreSQL live in one repository and start together with Docker Compose. This keeps the chat flow in one backend and gives contributors a repeatable way to run the app end to end.

Keep Next.js in `apps/web`, FastAPI in `apps/api`, and Docker Compose at the repository root. Within FastAPI, keep conversation and reply behavior together in the `chat` module.

The first milestone is a local, single-user chat that streams replies and can reopen saved conversations. Add sign-in and conversation ownership after this base is working, before sharing the POC with testers.
