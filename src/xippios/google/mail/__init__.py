"""Public API: ``__version__`` and the task functions re-exported here (conventions §2).

Upstream: Gmail. Every task takes ``account``, a declared account, first, except
``list_accounts``, which takes no argument and lists the declared accounts' names. The
write tasks (``create_draft``, ``update_draft``, ``send_draft``, ``delete_draft``,
``send_message``, ``modify_message``, ``trash_message``, ``untrash_message``,
``create_label``, ``update_label`` and ``delete_label``, from ``tasks_write``) preview
unless called with ``confirm=True``.
"""

from xippios.google.mail._version import __version__
from xippios.google.mail.tasks import (
    get_attachment,
    get_draft,
    get_label,
    get_message,
    get_profile,
    get_thread,
    list_accounts,
    list_drafts,
    list_labels,
    list_messages,
    list_send_as,
    search_messages,
)
from xippios.google.mail.tasks_write import (
    create_draft,
    create_label,
    delete_draft,
    delete_label,
    modify_message,
    send_draft,
    send_message,
    trash_message,
    untrash_message,
    update_draft,
    update_label,
)

__all__ = [
    "__version__",
    "create_draft",
    "create_label",
    "delete_draft",
    "delete_label",
    "get_attachment",
    "get_draft",
    "get_label",
    "get_message",
    "get_profile",
    "get_thread",
    "list_accounts",
    "list_drafts",
    "list_labels",
    "list_messages",
    "list_send_as",
    "modify_message",
    "search_messages",
    "send_draft",
    "send_message",
    "trash_message",
    "untrash_message",
    "update_draft",
    "update_label",
]
