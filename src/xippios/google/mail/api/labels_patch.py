"""``gmail.users.labels.patch``: ``PATCH gmail/v1/users/{userId}/labels/{id}``, a label changed.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.labels.methods.patch``:
"Patch the specified label."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes, and
``id`` "The ID of the label to update.". The request body is ``schemas.Label``, its fields
that change alone. The answer is ``schemas.Label``, the label as it stands afterwards. The
quota page names no units for ``labels.patch``; ``labels.update``, the same change sent
whole, costs five (``docs/upstream/pages/quota.md``).

``labels.update`` (``PUT``) is not wrapped: it is a second way to the same change, which
takes the label whole, ``id``, ``name`` and both visibilities "required".
"""

from typing import Any
from urllib.parse import quote

from xippios.core import AsyncClient, parse
from xippios.core.client._core import decode_json

from xippios.google.mail._client import SOURCE
from xippios.google.mail.models import Label

__all__ = ["labels_patch"]

ENDPOINT = "gmail.users.labels.patch"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def labels_patch(client: AsyncClient, id: str, *, label: dict[str, Any]) -> Label:
    """gmail.users.labels.patch: change the fields of a label that ``label`` names.

    Sends ``label`` as the body, as given. A ``PATCH`` is sent once: core repeats no write
    after a 429, a 5xx or a transport failure (sdk-core ADR-0011). Core has no
    ``patch_json``, so the answer is decoded with core's ``decode_json``, the decoder
    ``post_json`` uses, which refuses a body that is not JSON (sdk-core ADR-0059, decision 3).

    Args:
        client: The account's client, ``_client.client_for(account)``.
        id: ``id``, the label's id, e.g. ``"Label_1"``; sent as one path segment.
        label: The fields to change under upstream's names, e.g. ``{"name": "Paid"}``.
    """
    response = await client.request("PATCH", f"labels/{quote(id, safe='')}", json=label)
    answer = decode_json(response, source=SOURCE)
    return parse(Label, answer, source=SOURCE, endpoint=ENDPOINT)
