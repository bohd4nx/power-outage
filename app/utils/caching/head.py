from starlette.types import ASGIApp, Message, Receive, Scope, Send


class HeadAsGet:
    """Відповідає на HEAD як на GET без тіла: заголовки (ETag, довжина) ті самі.

    Окремі HEAD-маршрути подвоїли б операції в OpenAPI.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "HEAD":
            await self.app(scope, receive, send)
            return

        async def without_body(message: Message) -> None:
            if message["type"] == "http.response.body":
                message = {**message, "body": b"", "more_body": False}
            await send(message)

        await self.app({**scope, "method": "GET"}, receive, without_body)
