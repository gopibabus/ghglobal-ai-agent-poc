import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


class TestModel:
    __test__ = False

    def __init__(self):
        self.fail_next = False
        self.started = Event()
        self.release = Event()

    async def stream(self, messages):
        latest = messages[-1].content
        if latest == "Hold the reply":
            self.started.set()
            if not await asyncio.to_thread(self.release.wait, 5):
                raise TimeoutError("Test did not release the model")
        if latest == "Slow reply":
            yield "This reply will time out"
            await asyncio.sleep(5)
        if self.fail_next:
            self.fail_next = False
            yield "This reply will fail"
            raise RuntimeError("model failed")
        if latest == "What is my dog's name?":
            yield "Milo" if any("dog is named Milo" in item.content for item in messages) else "Unknown"
            return
        yield "Got "
        yield "it."


def events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    named_events = []
    for event in response.text.replace("\r\n", "\n").split("\n\n"):
        fields = dict(line.split(": ", 1) for line in event.splitlines() if ": " in line)
        if "event" in fields:
            named_events.append((fields["event"], json.loads(fields["data"])))
    return named_events


def send(client, content, conversation_id=None):
    path = f"/api/conversations/{conversation_id}/messages" if conversation_id else "/api/conversations"
    return client.post(path, json={"content": content})


def test_chat_streams_and_reopens_with_context(database_url):
    settings = Settings(database_url=database_url)
    with TestClient(create_app(settings, model=TestModel())) as client:
        stream = events(send(client, "My dog is named Milo"))
        assert [name for name, _ in stream] == ["started", "delta", "delta", "completed"]
        assert [payload["text"] for name, payload in stream if name == "delta"] == ["Got ", "it."]
        conversation_id = stream[0][1]["conversation_id"]

    with TestClient(create_app(settings, model=TestModel())) as client:
        assert client.get("/api/conversations").json()[0]["title"] == "My dog is named Milo"
        transcript = client.get(f"/api/conversations/{conversation_id}").json()["messages"]
        assert [(message["role"], message["content"]) for message in transcript] == [
            ("user", "My dog is named Milo"),
            ("assistant", "Got it."),
        ]
        follow_up = events(send(client, "What is my dog's name?", conversation_id))
        assert ("delta", {"text": "Milo"}) in follow_up
        other_conversation = events(send(client, "What is my dog's name?"))
        assert ("delta", {"text": "Unknown"}) in other_conversation


def test_failed_reply_can_be_retried_without_duplicate_messages(database_url):
    model = TestModel()
    model.fail_next = True
    with TestClient(create_app(Settings(database_url=database_url), model=model)) as client:
        stream = events(send(client, "Please reply"))
        assert [name for name, _ in stream] == ["started", "delta", "failed"]
        conversation_id = stream[0][1]["conversation_id"]
        user_message_id = stream[0][1]["user_message_id"]
        url = f"/api/conversations/{conversation_id}"
        transcript = client.get(url).json()["messages"]
        assert [message["content"] for message in transcript] == ["Please reply"]
        assert transcript[0]["reply_status"] == "failed"

        retry_url = f"{url}/messages/{user_message_id}/retry"
        assert events(client.post(retry_url))[-1][0] == "completed"
        assert client.post(retry_url).status_code == 409
        assert [message["content"] for message in client.get(url).json()["messages"]] == [
            "Please reply",
            "Got it.",
        ]


def test_only_one_reply_can_run_in_a_conversation(database_url):
    model = TestModel()
    with TestClient(create_app(Settings(database_url=database_url), model=model)) as client:
        model.fail_next = True
        first = events(send(client, "First message"))[0][1]
        conversation_id = first["conversation_id"]
        retry_url = f"/api/conversations/{conversation_id}/messages/{first['user_message_id']}/retry"
        with ThreadPoolExecutor(1) as worker:
            waiting = worker.submit(send, client, "Hold the reply", conversation_id)
            try:
                assert model.started.wait(5)
                assert send(client, "Second reply", conversation_id).status_code == 409
                assert client.post(retry_url).status_code == 409
            finally:
                model.release.set()
            assert events(waiting.result(timeout=5))[-1][0] == "completed"
        assert events(send(client, "Next reply", conversation_id))[-1][0] == "completed"


def test_reply_timeout_releases_the_conversation(database_url):
    settings = Settings(database_url=database_url, reply_timeout=1)
    with TestClient(create_app(settings, model=TestModel())) as client:
        stream = events(send(client, "Slow reply"))
        assert [event for event, _ in stream] == ["started", "delta", "failed"]
        assert "timed out" in stream[-1][1]["message"]
        conversation_id = stream[0][1]["conversation_id"]
        transcript = client.get(f"/api/conversations/{conversation_id}").json()["messages"]
        assert [(message["content"], message["reply_status"]) for message in transcript] == [("Slow reply", "failed")]
        assert events(send(client, "Next reply", conversation_id))[-1][0] == "completed"


def test_context_budget_does_not_truncate_the_transcript(database_url):
    settings = Settings(database_url=database_url, context_tokens=256)
    with TestClient(create_app(settings, model=TestModel())) as client:
        conversation_id = events(send(client, "My dog is named Milo"))[0][1]["conversation_id"]
        assert events(send(client, " filler" * 230, conversation_id))[-1][0] == "completed"
        assert ("delta", {"text": "Unknown"}) in events(send(client, "What is my dog's name?", conversation_id))
        assert client.get(f"/api/conversations/{conversation_id}").json()["messages"][0]["content"] == (
            "My dog is named Milo"
        )


def test_openapi_documents_the_stream_and_input_errors(database_url):
    with TestClient(create_app(Settings(database_url=database_url), model=TestModel())) as client:
        response = client.get("/openapi.json")
        route = response.json()["paths"]["/api/conversations"]["post"]
        assert "text/event-stream" in route["responses"]["200"]["content"]
        assert "422" in route["responses"]
        assert "HTTPValidationError" in response.json()["components"]["schemas"]
        assert client.get("/docs").status_code == 200
        assert send(client, "  ").status_code == 422
        assert send(client, "before\0after").status_code == 422
