"""``gmail.users.drafts.list``: ``GET gmail/v1/users/{userId}/drafts``, the drafts' ids.

Reference: ``docs/upstream/discovery.json``, ``resources.users.resources.drafts.methods.list``:
"Lists the drafts in the user's mailbox."; the path's ``userId`` is ``me``, which
``BASE_URL`` fixes. The query parameters, under upstream's names: ``q`` ("Only return draft
messages matching the specified query. Supports the same query format as the Gmail search
box."), ``maxResults`` (default 100, at most 500), ``pageToken`` and ``includeSpamTrash``
(default ``false``). The answer is ``schemas.ListDraftsResponse``, whose drafts carry their
``id`` and a message with "only an ``id`` and a ``threadId``". Five quota units
(``docs/upstream/pages/quota.md``).
"""

from xippios.core import Answer, AsyncClient

from xippios.google.mail.models import ListDraftsResponse

__all__ = ["drafts_list"]

ENDPOINT = "gmail.users.drafts.list"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def drafts_list(
    client: AsyncClient,
    *,
    q: str | None = None,
    max_results: int | None = None,
    page_token: str | None = None,
    include_spam_trash: bool | None = None,
) -> Answer[ListDraftsResponse]:
    """gmail.users.drafts.list: one page of the drafts that match; 5 units.

    A parameter left ``None`` is not sent, so upstream's default applies.

    Args:
        client: The account's client, ``_client.client_for(account)``.
        q: ``q``, sent verbatim, e.g. ``"subject:invoice"``.
        max_results: ``maxResults``, e.g. ``10``; upstream's default 100, at most 500.
        page_token: ``pageToken``, a previous page's ``nextPageToken``.
        include_spam_trash: ``includeSpamTrash``, sent as ``true`` or ``false``.
    """
    sent = {
        "q": q,
        "maxResults": max_results,
        "pageToken": page_token,
        "includeSpamTrash": include_spam_trash,
    }
    params = {name: value for name, value in sent.items() if value is not None}
    return await client.get_answer(
        "drafts", params=params or None, parse=ListDraftsResponse, endpoint=ENDPOINT
    )
