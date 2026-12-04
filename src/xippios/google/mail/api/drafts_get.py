"""``gmail.users.drafts.get``: ``GET gmail/v1/users/{userId}/drafts/{id}``, one draft.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.drafts.methods.get``:
"Gets the specified draft."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes, and
``id`` "The ID of the draft to retrieve.", the draft's own id, not its message's. The query
parameter ``format`` ("The format to return the draft in.") takes ``minimal``, ``full``,
``raw`` or ``metadata``, default ``full``; the method has no ``metadataHeaders``, so
``metadata`` returns every header of the draft's message. The answer is ``schemas.Draft``.
Quota units (``docs/upstream/pages/quota.md``): 20, or 60 when ``format`` is ``full``,
upstream's default, ``raw`` or ``html``.

``raw`` is not offered, as for ``messages_get``: no task reads a message as its RFC 2822
text (https://github.com/xippios/sdk-google-mail/issues/27).
"""

from urllib.parse import quote

from xippios.core import Answer, AsyncClient

from xippios.google.mail.api.messages_get import MessageFormat
from xippios.google.mail.models import Draft

__all__ = ["drafts_get"]

ENDPOINT = "gmail.users.drafts.get"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def drafts_get(
    client: AsyncClient, id: str, *, format: MessageFormat | None = None
) -> Answer[Draft]:
    """gmail.users.drafts.get: one draft; 20 units, 60 with ``format`` ``full``.

    A parameter left ``None`` is not sent, so upstream's default applies: ``format``
    ``full``, 60 units.

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the draft's id, e.g. ``"r-1234567890123456789"``, a ``Draft``'s
            ``id``; sent as one path segment.
        format: ``format``: ``"minimal"``, ``"metadata"`` or ``"full"``.
    """
    params = {"format": format} if format is not None else None
    path = f"drafts/{quote(id, safe='')}"
    return await client.get_answer(path, params=params, parse=Draft, endpoint=ENDPOINT)
