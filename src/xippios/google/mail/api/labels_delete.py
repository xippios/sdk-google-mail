"""``gmail.users.labels.delete``: ``DELETE gmail/v1/users/{userId}/labels/{id}``, a label gone.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.labels.methods.delete``:
"Immediately and permanently deletes the specified label and removes it from any messages and
threads that it's applied to."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes, and
``id`` "The ID of the label to delete.". The method has no ``response``: the answer carries no
body. Five quota units (``docs/upstream/pages/quota.md``).
"""

from urllib.parse import quote

from xippios.core import AsyncClient

__all__ = ["labels_delete"]

ENDPOINT = "gmail.users.labels.delete"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def labels_delete(client: AsyncClient, id: str) -> None:
    """gmail.users.labels.delete: delete a label permanently; 5 units; no answer body.

    An error answer raises through the client (``classify``, then core's mapping); a success
    carries no body, so there is nothing to return. A ``DELETE`` is sent once: core repeats no
    write after a 429, a 5xx or a transport failure (sdk-core ADR-0011).

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the label's id, e.g. ``"Label_1"``; sent as one path segment.
    """
    await client.request("DELETE", f"labels/{quote(id, safe='')}")
