"""``gmail.users.labels.create``: ``POST gmail/v1/users/{userId}/labels``, a new label.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.labels.methods.create``:
"Creates a label."; the path's ``userId`` is ``me``, which ``BASE_URL`` fixes. The request body
is ``schemas.Label``: its ``name``, ``messageListVisibility``, ``labelListVisibility`` and
``color``; the document marks the first three "required" for ``labels.create``, and Gmail
made a label from a ``name`` and a ``color`` alone (``docs/upstream/OBSERVED.md``). The answer
is ``schemas.Label``, the label made, with the ``id`` Gmail gave it. Five quota units
(``docs/upstream/pages/quota.md``).
"""

from typing import Any

from xippios.core import AsyncClient, parse

from xippios.google.mail._client import SOURCE
from xippios.google.mail.models import Label

__all__ = ["labels_create"]

ENDPOINT = "gmail.users.labels.create"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def labels_create(client: AsyncClient, *, label: dict[str, Any]) -> Label:
    """gmail.users.labels.create: make a label; 5 units.

    Sends ``label`` as the body, as given. A ``POST`` is sent once: core repeats no write
    after a 429, a 5xx or a transport failure (sdk-core ADR-0011).

    Args:
        client: The account's client, ``_client.client_for(account)``.
        label: The ``Label`` to make under upstream's names, e.g. ``{"name": "Invoices",
            "labelListVisibility": "labelShow"}``.
    """
    answer = await client.post_json("labels", json=label)
    return parse(Label, answer, source=SOURCE, endpoint=ENDPOINT)
