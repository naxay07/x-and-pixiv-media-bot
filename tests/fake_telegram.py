"""A stand-in for Telegram's bot server: hands out updates and records what the bot sends."""

import asyncio
import json

from aiohttp import web

ME = {"id": 1, "is_bot": True, "first_name": "Bot", "username": "bot"}
ABILITIES = ("can_join_groups", "can_read_all_group_messages", "supports_guest_queries", "supports_inline_queries",
             "needs_inline_query_location", "can_connect_to_business", "has_main_web_app", "has_topics_enabled",
             "allows_users_to_create_topics", "has_topic_sidebar", "can_manage_bots", "supports_join_request_queries")


class FakeTelegram:
    def __init__(self):
        self.updates, self.calls, self.refuse, self.ids = asyncio.Queue(), [], set(), 100

    def message(self, message_id, user=5, **extra):
        return {"message_id": message_id, "date": 1, "chat": {"id": user, "type": "private"}, **extra}

    def say(self, text, user=5, **extra):
        self.ids += 1
        sender = {"id": user, "is_bot": False, "first_name": "Me"}
        self.updates.put_nowait({"update_id": self.ids,
                                 "message": self.message(self.ids, user, text=text, **{"from": sender}, **extra)})

    def press(self, data, user=5):
        self.ids += 1
        self.updates.put_nowait({"update_id": self.ids, "callback_query": {
            "id": str(self.ids), "chat_instance": "1", "data": data,
            "from": {"id": user, "is_bot": False, "first_name": "Me"},
            "message": self.message(50, user, text="menu", **{"from": ME})}})

    def named(self, *methods):
        return [fields for method, fields in self.calls if method in methods]

    def button(self, label):
        """The data behind the newest button whose text contains `label`."""
        for _, fields in reversed(self.calls):
            for row in json.loads(fields.get("reply_markup") or "{}").get("inline_keyboard", []):
                for button in row:
                    if label in button["text"]:
                        return button["callback_data"]
        raise AssertionError(f"no button {label!r}")

    async def handle(self, request):
        method = request.path.rsplit("/", 1)[1]
        if method == "getMe":
            return self.ok(ME | dict.fromkeys(ABILITIES, False))
        fields = {}
        if request.content_type.startswith("multipart/"):
            async for part in await request.multipart():
                body = await part.read()
                fields[part.name] = (part.filename, len(body)) if part.filename else body.decode()
        else:
            fields = dict(await request.post())
        if method == "getUpdates":
            try:
                return self.ok([await asyncio.wait_for(self.updates.get(), 1)])
            except TimeoutError:
                return self.ok([])
        self.calls.append((method, fields))
        if method in self.refuse:
            return web.json_response({"ok": False, "error_code": 400, "description": "Bad Request: no"}, status=400)
        if method in ("setMyCommands", "answerCallbackQuery", "deleteMessage", "sendChatAction"):
            return self.ok(True)
        self.ids += 1
        sent = self.message(self.ids, text=fields.get("text", ""), **{"from": ME})
        return self.ok([sent] if method == "sendMediaGroup" else sent)

    @staticmethod
    def ok(result):
        return web.json_response({"ok": True, "result": result})

    def app(self):
        app = web.Application(client_max_size=10**9)
        app.router.add_route("*", "/{path:.*}", self.handle)
        return app
