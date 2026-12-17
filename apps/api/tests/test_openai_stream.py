import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


@pytest.mark.parametrize(("finish_reason", "terminal_event"), [("stop", "completed"), ("length", "failed")])
def test_openai_stream_finish_reason_controls_persistence(database_url, monkeypatch, finish_reason, terminal_event):
    requests = []

    class OpenAIStream(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunks = [({"role": "assistant", "content": "A streamed reply."}, None), ({}, finish_reason)]
            for delta, reason in chunks:
                chunk = {
                    "id": "chatcmpl-test",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "gpt-5-nano",
                    "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
                }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), OpenAIStream) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
        try:
            settings = Settings(database_url=database_url, openai_api_key="test-key")
            with TestClient(create_app(settings)) as client:
                response = client.post("/api/conversations", json={"content": "Send a reply"})
                assert response.status_code == 200
                blocks = response.text.split("\n\n")
                assert blocks[-3].startswith("event: delta\n")
                assert blocks[-2].startswith(f"event: {terminal_event}\n")
                started = json.loads(blocks[0].split("data: ", 1)[1])
                transcript = client.get(f"/api/conversations/{started['conversation_id']}").json()["messages"]
                expected = ["Send a reply", "A streamed reply."] if terminal_event == "completed" else ["Send a reply"]
                assert [entry["content"] for entry in transcript] == expected
                assert transcript[0]["reply_status"] == terminal_event
        finally:
            server.shutdown()
            worker.join(timeout=2)

    assert requests[0][0] == "/v1/chat/completions"
    assert requests[0][1]["messages"][-1]["content"] == "Send a reply"
