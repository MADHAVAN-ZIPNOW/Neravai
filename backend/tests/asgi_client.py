"""A minimal in-process client for the FastAPI app (the image has no httpx, so Starlette's TestClient cannot be used). It calls the ASGI
application directly: no network, no start-up events."""
import asyncio
import json
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit


async def _call(app: Any, method: str, url: str, body: bytes, headers: Dict[str, str]) -> Tuple[int, bytes]:
    parts = urlsplit(url)
    raw_headers = [(b"host", b"testserver"), (b"content-length", str(len(body)).encode())] + [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http", "path": parts.path,
             "raw_path": parts.path.encode(), "query_string": parts.query.encode(), "headers": raw_headers, "client": ("testclient", 5000),
             "server": ("testserver", 80)}
    sent = {"done": False}
    out: Dict[str, Any] = {"status": 0, "body": b""}

    async def receive() -> dict:
        if not sent["done"]:
            sent["done"] = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
        elif message["type"] == "http.response.body":
            out["body"] += message.get("body", b"")

    await app(scope, receive, send)
    return out["status"], out["body"]


class Response:
    def __init__(self, status: int, body: bytes) -> None:
        self.status_code, self.content = status, body

    def json(self) -> Any:
        return json.loads(self.content)


class Client:
    def __init__(self, app: Any) -> None:
        self.app = app

    def request(self, method: str, url: str, json_body: Optional[Any] = None, headers: Optional[Dict[str, str]] = None) -> Response:
        body = json.dumps(json_body).encode() if json_body is not None else b""
        send_headers = {"content-type": "application/json", **(headers or {})}
        return Response(*asyncio.run(_call(self.app, method, url, body, send_headers)))

    def post(self, url: str, json: Any = None, headers: Optional[Dict[str, str]] = None) -> Response:  # noqa: A002 - mirrors the usual client API
        return self.request("POST", url, json, headers)

    def get(self, url: str, headers: Optional[Dict[str, str]] = None) -> Response:
        return self.request("GET", url, None, headers)
