"""``gmail.users.drafts.update``: ``PUT gmail/v1/users/{userId}/drafts/{id}``, a draft replaced.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.drafts.methods.update``:
"Replaces a draft's content."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes, and
``id`` "The ID of the draft to update.". The request body is ``schemas.Draft``: its ``id``,
"The immutable ID of the draft.", the path's, and its ``message`` with ``raw``, "The entire
email message in an RFC 2822 formatted and base64url encoded string", and, for a reply, the
``threadId`` of the conversation, as for ``drafts.create``. The answer is ``schemas.Draft``,
the draft with its new message. Fifteen quota units (``docs/upstream/pages/quota.md``).

The method's media upload (``/upload/gmail/v1/...``) is not used: the message goes in
``raw``.
"""

from typing import Any
from urllib.parse import quote

from xippios.core import AsyncClient, parse
from xippios.core.client._core import decode_json

from xippios.google.mail._client import SOURCE
from xippios.google.mail.models import Draft

__all__ = ["drafts_update"]

ENDPOINT = "gmail.users.drafts.update"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def drafts_update(
    client: AsyncClient, id: str, *, raw: str, thread_id: str | None = None
) -> Draft:
    """gmail.users.drafts.update: replace a draft's message; 15 units.

    Sends ``{"id": id, "message": {"raw": raw, "threadId": thread_id}}``, ``threadId`` left
    out when ``None``. A ``PUT`` is sent once: core repeats no write after a 429, a 5xx or a
    transport failure (sdk-core ADR-0011). Core has no ``put_json``, so the answer is
    decoded with core's ``decode_json``, the decoder ``post_json`` uses, which refuses a
    body that is not JSON (sdk-core ADR-0059, decision 3).

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the draft's id, e.g. ``"r-1234567890123456789"``; sent as one path
            segment and as the body's ``id``.
        raw: ``message.raw``, the message's RFC 2822 text, base64url encoded
            (``_compose.encode_raw``).
        thread_id: ``message.threadId``, the thread a reply joins, e.g.
            ``"19a0b0c0d0e0f001"``.
    """
    message: dict[str, Any] = {"raw": raw}
    if thread_id is not None:
        message["threadId"] = thread_id
    response = await client.request(
        "PUT", f"drafts/{quote(id, safe='')}", json={"id": id, "message": message}
    )
    answer = decode_json(response, source=SOURCE)
    return parse(Draft, answer, source=SOURCE, endpoint=ENDPOINT)
