"""``gmail.users.labels.get``: ``GET gmail/v1/users/{userId}/labels/{id}``, one label.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.labels.methods.get``:
"Gets the specified label."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes, and
``id`` "The ID of the label to retrieve.". The method takes no query parameter. The answer is
``schemas.Label``, its counts and colour among it, which ``labels.list`` leaves out. One quota
unit (``docs/upstream/pages/quota.md``).
"""

from urllib.parse import quote

from xippios.core import Answer, AsyncClient

from xippios.google.mail.models import Label

__all__ = ["labels_get"]

ENDPOINT = "gmail.users.labels.get"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def labels_get(client: AsyncClient, id: str) -> Answer[Label]:
    """gmail.users.labels.get: one label of the mailbox, with its counts; 1 unit.

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the label's id, e.g. ``"Label_1"`` or ``"INBOX"``; sent as one path
            segment.
    """
    path = f"labels/{quote(id, safe='')}"
    return await client.get_answer(path, parse=Label, endpoint=ENDPOINT)
