"""``gmail.users.drafts.send``: ``POST gmail/v1/users/{userId}/drafts/send``, a draft sent.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.drafts.methods.send``:
"Sends the specified, existing draft to the recipients in the ``To``, ``Cc``, and ``Bcc``
headers."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes. The request body is
``schemas.Draft``, whose ``id``, "The immutable ID of the draft.", is required for this
method. The answer is ``schemas.Message``, the message sent: its ids and labels. A hundred
quota units (``docs/upstream/pages/quota.md``).

The method's media upload (``/upload/gmail/v1/...``) is not used: the draft is sent as Gmail
stores it.
"""

from xippios.core import AsyncClient, parse

from xippios.google.mail._client import SOURCE
from xippios.google.mail.models import Message

__all__ = ["drafts_send"]

ENDPOINT = "gmail.users.drafts.send"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def drafts_send(client: AsyncClient, id: str) -> Message:
    """gmail.users.drafts.send: send a stored draft to its To, Cc and Bcc; 100 units.

    Sends ``{"id": id}``. A ``POST`` is sent once: core repeats no write after a 429, a 5xx
    or a transport failure (sdk-core ADR-0011), since the message may have gone.

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the draft's id, e.g. ``"r-1234567890123456789"``, a ``Draft``'s ``id``.
    """
    answer = await client.post_json("drafts/send", json={"id": id})
    return parse(Message, answer, source=SOURCE, endpoint=ENDPOINT)
