"""``gmail.users.messages.untrash``: ``POST gmail/v1/users/{userId}/messages/{id}/untrash``.

Reference: ``docs/upstream/discovery.json``,
``resources.users.resources.messages.methods.untrash``: "Removes the specified message from
the trash."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes, and ``id`` "The ID of
the message to remove from Trash.". The method takes no request body. The answer is
``schemas.Message``. Five quota units (``docs/upstream/pages/quota.md``).
"""

from urllib.parse import quote

from xippios.core import AsyncClient, parse

from xippios.google.mail._client import SOURCE
from xippios.google.mail.models import Message

__all__ = ["messages_untrash"]

ENDPOINT = "gmail.users.messages.untrash"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def messages_untrash(client: AsyncClient, id: str) -> Message:
    """gmail.users.messages.untrash: take a message out of the trash; 5 units.

    Sends no body. A ``POST`` is sent once: core repeats no write after a 429, a 5xx or a
    transport failure (sdk-core ADR-0011).

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the message's id, e.g. ``"19a0b0c0d0e0f001"``; sent as one path
            segment.
    """
    answer = await client.post_json(f"messages/{quote(id, safe='')}/untrash")
    return parse(Message, answer, source=SOURCE, endpoint=ENDPOINT)
