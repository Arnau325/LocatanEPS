from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.errors import error_response


class RequestLimits:
    def __init__(self, app: ASGIApp, limit: int = 32_768) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        identifier = uuid4().hex
        scope.setdefault("state", {})["request_id"] = identifier
        if scope["method"] != "POST" or scope["path"].rstrip("/") != "/api/v1/analyses":
            await self.app(scope, receive, send)
            return

        chunks = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            if len(chunks) + len(body) > self.limit:
                response = error_response(
                    identifier, 413, "REQUEST_TOO_LARGE", "La petición supera el tamaño permitido."
                )
                await response(scope, receive, send)
                return
            chunks.extend(body)
            if not message.get("more_body", False):
                break

        buffered = True

        async def limited_receive() -> Message:
            nonlocal buffered
            if buffered:
                buffered = False
                return {"type": "http.request", "body": bytes(chunks), "more_body": False}
            return await receive()

        await self.app(scope, limited_receive, send)
