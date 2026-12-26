"""Join a link and its tag when they arrive as two messages, as the iOS share sheet sends them."""

import asyncio
from dataclasses import dataclass, field

from aiogram.types import Message

SENT_TOGETHER = 5  # seconds between the two messages' own dates


@dataclass
class Half:
    message: Message
    is_link: bool
    joined: asyncio.Event = field(default_factory=asyncio.Event)

    def fits(self, message: Message, is_link: bool) -> bool:
        return (self.is_link != is_link and self.message.from_user.id == message.from_user.id
                and abs((self.message.date - message.date).total_seconds()) <= SENT_TOGETHER)


class Pairing:
    def __init__(self):
        self.waiting: dict[int, list[Half]] = {}  # by chat

    async def meet(self, message: Message, is_link: bool, seconds: float) -> tuple[Message | None, bool]:
        """Return the other half, if any, and whether this message is still ours to handle.

        Whichever half arrives second handles both.
        """
        halves = self.waiting.setdefault(message.chat.id, [])
        for half in halves:
            if half.fits(message, is_link):
                halves.remove(half)
                half.joined.set()
                return half.message, True

        mine = Half(message, is_link)
        halves.append(mine)
        try:
            await asyncio.wait_for(mine.joined.wait(), seconds)
            return None, False
        except TimeoutError:
            return None, not mine.joined.is_set()
        finally:
            if mine in halves:
                halves.remove(mine)
