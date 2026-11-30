"""OneBot v11 stand-ins shared by the tests: a fake NapCat client and event builders."""
from __future__ import annotations

import asyncio
import itertools
import json
import time
from typing import Any, Callable

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

BOT_ID = "10000"
BOT_NAME = "纳西妲"
USER = "111"
GROUP = "500"
STRANGER = "999"
GROUP_CHAT = f"napcat_group_{GROUP}"
PRIVATE_CHAT = f"napcat_private_{USER}"

_message_ids = itertools.count(1000)


async def async_wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> None:
    """Poll ``predicate`` on the running loop until it holds or ``timeout`` elapses."""
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"condition not met within {timeout}s")
        await asyncio.sleep(0.01)


def failed(message: str, retcode: int = 100) -> dict:
    """A OneBot failure response, usable as a FakeNapCat handler value."""
    return {"status": "failed", "retcode": retcode, "message": message, "data": None}


class FakeNapCat:
    """Dials the adapter's reverse WebSocket the way NapCat does and answers OneBot actions.

    ``handlers`` maps an action name to the response ``data`` (or ``failed(...)``), or to a
    callable taking the request params and returning one of those. ``None`` never answers; the
    test can still reply later with ``answer()``. Unknown actions succeed with empty data.
    """

    def __init__(self, port: int, handlers: dict[str, Any] | None = None, token: str = ""):
        self.port = port
        self.token = token
        self.handlers: dict[str, Any] = {
            "get_login_info": {"user_id": int(BOT_ID), "nickname": BOT_NAME},
            "send_group_msg": lambda _: {"message_id": next(_message_ids)},
            "send_private_msg": lambda _: {"message_id": next(_message_ids)},
            **(handlers or {}),
        }
        self.requests: list[dict] = []
        self.conn: ClientConnection | None = None
        self._reader: asyncio.Task | None = None

    async def start(self, *, token_in_query: bool = False) -> None:
        url = f"ws://127.0.0.1:{self.port}/"
        headers = None
        if self.token and token_in_query:
            url += f"?access_token={self.token}"
        elif self.token:
            headers = {"Authorization": f"Bearer {self.token}"}
        self.conn = await connect(url, additional_headers=headers)
        self._reader = asyncio.create_task(self._serve())

    async def _serve(self) -> None:
        try:
            async for raw in self.conn:
                request = json.loads(raw)
                self.requests.append(request)
                response = self._respond(request["action"], request["params"])
                if response is not None:
                    await self.conn.send(json.dumps({**response, "echo": request["echo"]}))
        except ConnectionClosed:
            pass

    def _respond(self, action: str, params: dict) -> dict | None:
        handler = self.handlers.get(action, {})
        result = handler(params) if callable(handler) else handler
        if result is None:
            return None
        if isinstance(result, dict) and "status" in result:
            return result
        return {"status": "ok", "retcode": 0, "data": result}

    async def answer(self, request: dict, data: Any) -> None:
        """Reply to a request whose handler held it back."""
        await self.conn.send(json.dumps({"status": "ok", "retcode": 0, "data": data, "echo": request["echo"]}))

    def requests_of(self, action: str) -> list[dict]:
        return [request for request in self.requests if request["action"] == action]

    def calls_of(self, action: str) -> list[dict]:
        return [request["params"] for request in self.requests_of(action)]

    async def wait_for_requests(self, action: str, count: int) -> list[dict]:
        await async_wait_until(lambda: len(self.requests_of(action)) >= count)
        return self.requests_of(action)

    async def wait_for_calls(self, action: str, count: int) -> list[dict]:
        return [request["params"] for request in await self.wait_for_requests(action, count)]

    async def push(self, event: dict | str) -> None:
        await self.conn.send(event if isinstance(event, str) else json.dumps(event))

    async def wait_closed(self) -> int | None:
        await asyncio.wait_for(self.conn.wait_closed(), 5)
        return self.conn.close_code

    async def close(self) -> None:
        if self.conn is not None:
            await self.conn.close()
        if self._reader is not None:
            await asyncio.gather(self._reader, return_exceptions=True)


def server_port(ws) -> int:
    """The port the plugin's WS server actually bound (tests configure port 0)."""
    return ws.服务端.sockets[0].getsockname()[1]


# ── OneBot message segments ──

def text(value: str) -> dict:
    return {"type": "text", "data": {"text": value}}


def at(qq: str) -> dict:
    return {"type": "at", "data": {"qq": str(qq)}}


def reply(message_id) -> dict:
    return {"type": "reply", "data": {"id": str(message_id)}}


def face(face_id) -> dict:
    return {"type": "face", "data": {"id": str(face_id)}}


def media(kind: str, url: str, name: str = "media.bin", size: int | None = None, path: str | None = None) -> dict:
    data: dict[str, Any] = {"file": name, "url": url}
    if size is not None:
        data["file_size"] = str(size)
    if path is not None:
        data["path"] = path
    return {"type": kind, "data": data}


# ── OneBot events ──

def group_message(*segments, user_id=USER, group_id=GROUP, message_id=None, card="群友",
                  nickname="昵称", group_name="测试群") -> dict:
    return {
        "post_type": "message", "message_type": "group", "self_id": int(BOT_ID),
        "user_id": int(user_id), "group_id": int(group_id), "group_name": group_name,
        "message_id": message_id if message_id is not None else next(_message_ids),
        "sender": {"user_id": int(user_id), "card": card, "nickname": nickname},
        "message": list(segments),
    }


def private_message(*segments, user_id=USER, message_id=None, nickname="昵称") -> dict:
    return {
        "post_type": "message", "message_type": "private", "self_id": int(BOT_ID),
        "user_id": int(user_id),
        "message_id": message_id if message_id is not None else next(_message_ids),
        "sender": {"user_id": int(user_id), "nickname": nickname},
        "message": list(segments),
    }


def emoji_like(message_id, emoji_id, user_id=USER, group_id=GROUP) -> dict:
    return {
        "post_type": "notice", "notice_type": "group_msg_emoji_like", "self_id": int(BOT_ID),
        "user_id": int(user_id), "group_id": int(group_id), "message_id": int(message_id),
        "likes": [{"emoji_id": str(emoji_id), "count": 1}],
    }


def heartbeat() -> dict:
    return {
        "post_type": "meta_event", "meta_event_type": "heartbeat", "self_id": int(BOT_ID),
        "status": {"online": True, "good": True}, "interval": 30000,
    }
