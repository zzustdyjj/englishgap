"""Load a release only after installing its background account boundary."""
import os
from router import channel_for, identity

CHANNEL = os.environ["ENGLISHGAP_CHANNEL"]
if CHANNEL not in ("stable", "first001", "mma"):
    raise RuntimeError("Unknown release channel")

from app import accounts


def scoped_account_ids():
    with accounts.database() as db:
        return [row[0] for row in db.execute("SELECT id,username FROM users")
                if channel_for(row[1]) == CHANNEL]


# Must precede main: startup recovery and all recurring jobs use this function.
accounts.account_ids = scoped_account_ids
from app.main import app as release_app


async def app(scope, receive, send):
    if scope["type"] not in ("http", "websocket"):
        return await release_app(scope, receive, send)
    try:
        user = identity(scope.get("headers", []))
        allowed = channel_for(user[1] if user else None) == CHANNEL
    except Exception:
        allowed = False
    if not allowed:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await send({"type": "http.response.start", "status": 403, "headers": []})
            await send({"type": "http.response.body", "body": b"Wrong account channel"})
        return

    async def channel_send(message):
        if message["type"] == "http.response.start":
            headers = [(k, v) for k, v in message.get("headers", [])
                       if k.lower() not in (b"cache-control", b"x-englishgap-channel")]
            headers.extend([(b"cache-control", b"no-store"),
                            (b"x-englishgap-channel", CHANNEL.encode())])
            message = {**message, "headers": headers}
        await send(message)
    await release_app(scope, receive, channel_send)
