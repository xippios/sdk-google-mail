"""Endpoint wrappers, layer 1: one async function per upstream operation (conventions §2).

``/add-endpoint`` adds them. Each takes the account's client (``_client.client_for``) as
its first argument: Gmail answers for the user the bearer names, ``userId`` ``me``. A
module and its function carry the operation's id in the discovery document minus the
prefix every method shares, ``gmail.users.``, in snake case (conventions §2):
``gmail.users.messages.attachments.get`` is ``messages_attachments_get``.

The ten wrappers that read return core's ``Answer``: ``payload`` the model, ``retrieved_at``
the time that the task's ``meta`` states (conventions §4). The eleven that write,
``drafts_create``, ``drafts_update``, ``drafts_send``, ``drafts_delete``, ``labels_create``,
``labels_patch``, ``labels_delete``, ``messages_send``, ``messages_modify``,
``messages_trash`` and ``messages_untrash``, serve ``tasks_write`` only and return what
upstream answers, parsed, for core's ``post_json`` gives no time.
"""

from xippios.google.mail.api.drafts_create import drafts_create
from xippios.google.mail.api.drafts_delete import drafts_delete
from xippios.google.mail.api.drafts_get import drafts_get
from xippios.google.mail.api.drafts_list import drafts_list
from xippios.google.mail.api.drafts_send import drafts_send
from xippios.google.mail.api.drafts_update import drafts_update
from xippios.google.mail.api.get_profile import get_profile
from xippios.google.mail.api.labels_create import labels_create
from xippios.google.mail.api.labels_delete import labels_delete
from xippios.google.mail.api.labels_get import labels_get
from xippios.google.mail.api.labels_list import labels_list
from xippios.google.mail.api.labels_patch import labels_patch
from xippios.google.mail.api.messages_attachments_get import messages_attachments_get
from xippios.google.mail.api.messages_get import messages_get
from xippios.google.mail.api.messages_list import messages_list
from xippios.google.mail.api.messages_modify import messages_modify
from xippios.google.mail.api.messages_send import messages_send
from xippios.google.mail.api.messages_trash import messages_trash
from xippios.google.mail.api.messages_untrash import messages_untrash
from xippios.google.mail.api.settings_send_as_list import settings_send_as_list
from xippios.google.mail.api.threads_get import threads_get

__all__ = [
    "drafts_create",
    "drafts_delete",
    "drafts_get",
    "drafts_list",
    "drafts_send",
    "drafts_update",
    "get_profile",
    "labels_create",
    "labels_delete",
    "labels_get",
    "labels_list",
    "labels_patch",
    "messages_attachments_get",
    "messages_get",
    "messages_list",
    "messages_modify",
    "messages_send",
    "messages_trash",
    "messages_untrash",
    "settings_send_as_list",
    "threads_get",
]
