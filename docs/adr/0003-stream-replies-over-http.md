# Stream replies over HTTP

The browser submits a message with an HTTP POST and receives Server-Sent Events on the same response. FastAPI exposes application events for reply text, successful completion, and failure, and allows one active reply per conversation. This keeps the browser interface independent of the LangChain event format.

Use FastAPI's generated OpenAPI schema and Swagger UI at `/docs` as the API reference. Document each endpoint's request, response, and error cases with examples. Document stream event names and payloads alongside the streaming endpoint.

Test the core flow through the FastAPI endpoints with real PostgreSQL and a deterministic model substitute. Verify that completed conversations reopen and that retrying a failed reply preserves one copy of the user's message.
