"""``gmail.users.settings.sendAs.list``: ``GET gmail/v1/users/{userId}/settings/sendAs``.

Reference: ``docs/upstream/discovery.json``,
``resources.users.resources.settings.resources.sendAs.methods.list``: "Lists the send-as
aliases for the specified account. The result includes the primary send-as address associated
with the account as well as any custom "from" aliases."; its one parameter, the path's
``userId``, is ``me``, which ``BASE_URL`` fixes. The answer is ``schemas.ListSendAsResponse``,
readable under ``gmail.readonly`` and ``gmail.modify`` alike. One quota unit
(``docs/upstream/pages/quota.md``).
"""

from xippios.core import Answer, AsyncClient

from xippios.google.mail.models import ListSendAsResponse

__all__ = ["settings_send_as_list"]

ENDPOINT = "gmail.users.settings.sendAs.list"
"""The operation's id in the discovery document, ``meta.endpoint`` verbatim."""


async def settings_send_as_list(client: AsyncClient) -> Answer[ListSendAsResponse]:
    """gmail.users.settings.sendAs.list: the addresses the mailbox ``client`` signs for sends as.

    Args:
        client: The account's client, ``_client.client_for(account)``.
    """
    return await client.get_answer("settings/sendAs", parse=ListSendAsResponse, endpoint=ENDPOINT)
