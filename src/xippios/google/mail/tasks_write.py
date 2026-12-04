"""Write tasks for Gmail: drafts stored, changed, sent and deleted, messages sent and changed.

Served only by ``xippios-google-mail-mcp-write``, never by the read server and never on
the HTTP router (conventions §8; sdk-core ADR-0026: read and write never mix). ``__all__`` lists
the sync names; ``mcp_write.py`` registers exactly them.

``account: str`` is the first, required parameter of every write task, and ``confirm:
bool = False`` its last (sdk-core ADR-0036, decision 9). The gate is ``confirm is True``: from
Python, anything but ``True`` (``"true"``, ``1``) previews; over MCP the tool schema turns
``"true"``, ``"yes"``, ``"1"`` and ``1`` into ``True`` and ``"false"``, ``"no"``, ``"0"``
and ``0`` into ``False``, and refuses anything else.

- **Preview.** Without ``confirm`` a task sends nothing to the write endpoint. Its
  ``Result`` holds a preview: for ``create_draft``, ``send_message`` and ``update_draft`` a
  ``ComposePreview``, the message's To, Cc, Bcc, Subject, In-Reply-To and References as
  the standard library renders them (``_compose``), the body's first ``PREVIEW_LINES``
  (10) lines and its line count, whether it carries a plain-text and an HTML part, each
  attachment's name, media type and size, and the ``threadId``; for ``send_draft`` the same
  of the stored draft, as Gmail gives it, so a draft of HTML alone shows no line and says
  that it has no plain text; for ``delete_draft``, ``modify_message`` and
  ``trash_message`` an ``ActionPreview``, the id, for a draft its message's headers and,
  for a modify, the labels. Each says in ``action`` what the confirmed call does, and names
  in ``reads`` the operations it read (sdk-core ADR-0050). The previews of the three tasks
  that take a draft's ``id`` read the draft first, as ``tasks.get_draft`` does
  (``drafts.get``, ``format=full``, 60 quota units), so a draft that does not exist is
  refused there by Gmail's answer, before any write; the confirmed call does not read it.
  A reply's headers are the original's, so its preview reads the original once
  (``messages.get``, ``format=metadata`` with Message-ID, References and Subject, 20 quota
  units), and the confirmed call reads it again. The previews of ``create_draft``,
  ``send_message``, ``modify_message`` and ``trash_message`` read nothing else.
- **Confirmed.** With ``confirm=True`` a task sends the write and returns upstream's
  answer: the ``Draft`` stored or changed, the ``Message`` sent, modified or trashed, as
  Gmail answers them (ids and labels), and for a draft's deletion, which upstream answers
  without a body, ``DraftDeleted``.
- **Before any request** every argument is checked (``_compose.addresses``,
  ``check_recipients``, ``check_subject``, ``check_html``, ``check_attachments``, ``_check_id``,
  ``_labels``) and the account looked up: an undeclared account, a recipient that is not one
  address, more than 500 recipients in To, Cc and Bcc together, a header value with a line
  break, an attachment that is no file in base64 or an empty modify is an
  ``InvalidRequestError`` and nothing is sent, not even the token request. A recipient's
  domain outside ASCII goes out in its IDNA form.

``meta.endpoint`` is the write operation's id in the discovery document
(``gmail.users.messages.send``), for the preview as for the confirmed call, and
``meta.tenant`` the account. ``meta.request`` is ``account`` and the parameters: a draft's
``id``, ``to``, ``cc``, ``bcc``, ``subject``, ``in_reply_to_message_id`` and each
attachment's ``filename`` and ``mime_type`` under the task's names and the ``threadId``
sent, for a modify ``id``, ``addLabelIds`` and ``removeLabelIds`` under upstream's; never
the message's ``body``, its ``html`` or an attachment's ``data``, which go to upstream
inside ``raw`` and nowhere else (sdk-core ADR-0017; conventions §4). ``meta.retrieved_at``
is the time of the oldest answer that the call read: of a preview that read a draft the
draft's, of a reply the original's, its confirmed call too; of every other call it is when
the task answered, since core's ``post_json`` gives no time and a call without a read has
none. ``published_at`` and ``vintage`` stay empty.

Quota units (``docs/upstream/pages/quota.md``): ``create_draft`` 10, ``update_draft`` 15,
``send_draft`` 100, ``send_message`` 100, ``delete_draft`` 10, ``modify_message`` 5,
``trash_message`` 20; a reply 20 more for the original's read, and its preview 20; the
preview of ``update_draft``, ``send_draft`` and ``delete_draft`` 60 for the draft's read.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Any

from xippios.core import Result, sync

from xippios.google.mail import api
from xippios.google.mail._client import client_for, refused
from xippios.google.mail._compose import (
    PREVIEW_LINES,
    REPLY_HEADERS,
    File,
    Reply,
    addresses,
    check_attachments,
    check_html,
    check_recipients,
    check_subject,
    compose,
    encode_raw,
    preview_headers,
    stored_headers,
)
from xippios.google.mail.api.drafts_create import ENDPOINT as DRAFTS_CREATE
from xippios.google.mail.api.drafts_delete import ENDPOINT as DRAFTS_DELETE
from xippios.google.mail.api.drafts_get import ENDPOINT as DRAFTS_GET
from xippios.google.mail.api.drafts_send import ENDPOINT as DRAFTS_SEND
from xippios.google.mail.api.drafts_update import ENDPOINT as DRAFTS_UPDATE
from xippios.google.mail.api.messages_get import ENDPOINT as MESSAGES_GET
from xippios.google.mail.api.messages_modify import ENDPOINT as MESSAGES_MODIFY
from xippios.google.mail.api.messages_send import ENDPOINT as MESSAGES_SEND
from xippios.google.mail.api.messages_trash import ENDPOINT as MESSAGES_TRASH
from xippios.google.mail.models import (
    ActionPreview,
    AttachedFile,
    ComposePreview,
    Draft,
    DraftDeleted,
    Message,
    OutgoingAttachment,
)
from xippios.google.mail.tasks import DRAFT_ID, MESSAGE_ID, _check_id, _meta, _read_draft

__all__ = [
    "create_draft",
    "delete_draft",
    "modify_message",
    "send_draft",
    "send_message",
    "trash_message",
    "update_draft",
]

MCP_INSTRUCTIONS = (
    "Gmail write tools via xippios. Every tool takes account, the name of a configured "
    "account, which the read server's google_mail_list_accounts lists. Every tool returns a "
    "preview and changes nothing unless confirm=true is passed. Call it once without confirm, "
    "show the preview, then confirm."
)
"""The write server's instructions, which core's ``ToolSet.from_tasks`` reads (sdk-core
ADR-0063, decision 7)."""
MCP_BOUND_INSTRUCTIONS = (
    "Gmail write tools via xippios. Every tool returns a preview and changes nothing unless "
    "confirm=true is passed. Call it once without confirm, show the preview, then confirm."
)
"""Those of a server bound to one account, which core ends with the account's sentence."""

MAX_LABELS = 100
"""``ModifyMessageRequest``: "You can add up to 100 labels with each update", and remove."""

DraftOutcome = ComposePreview | Draft
"""``create_draft``'s and ``update_draft``'s data: the preview (``performed`` false) or the
draft stored."""
SendOutcome = ComposePreview | Message
"""``send_message``'s and ``send_draft``'s data: the preview (``performed`` false) or the
message sent."""
DeleteOutcome = ActionPreview | DraftDeleted
"""``delete_draft``'s data: the preview (``performed`` false) or the acknowledgement."""
ChangeOutcome = ActionPreview | Message
"""``modify_message``'s and ``trash_message``'s data: the preview or the message changed."""


def _labels(name: str, values: object) -> list[str]:
    """``values`` as a list of label ids, at most ``MAX_LABELS``; ``None`` is ``[]``."""
    if values is None:
        return []
    if isinstance(values, str | bytes) or not isinstance(values, Sequence):
        raise refused(f"{name} takes a list of label ids, e.g. ['STARRED'], not a single value")
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise refused(f"{name}: each item is a label id, e.g. 'STARRED' or 'Label_1'")
    if len(values) > MAX_LABELS:
        raise refused(f"{name} holds {len(values)} labels; upstream takes {MAX_LABELS} at most")
    return list(values)


def _body(body: object) -> str:
    if not isinstance(body, str):
        raise refused(f"body is the message's plain text, not {type(body).__name__}")
    return body


@dataclass(frozen=True)
class _Given:
    """A composing call's message arguments, checked; nothing sent yet."""

    to: list[Address]
    cc: list[Address]
    bcc: list[Address]
    subject: str
    text: str
    original_id: str | None
    html: str | None
    files: list[File]


def _given(
    to: object,
    subject: object,
    body: object,
    cc: object,
    bcc: object,
    in_reply_to_message_id: object,
    html: object,
    files: object,
) -> _Given:
    """The message's arguments checked, in this order, before any request."""
    recipients = addresses("to", to, required=True)
    copies = addresses("cc", cc, required=False)
    blind = addresses("bcc", bcc, required=False)
    check_recipients(recipients, copies, blind)
    text = _body(body)
    given = check_subject(subject)
    original_id = (
        None
        if in_reply_to_message_id is None
        else _check_id("in_reply_to_message_id", in_reply_to_message_id, MESSAGE_ID)
    )
    return _Given(
        recipients,
        copies,
        blind,
        given,
        text,
        original_id,
        check_html(html),
        check_attachments(files),
    )


async def _compose(
    account: str, given: _Given
) -> tuple[EmailMessage, Reply | None, datetime | None]:
    """The message, the reply's part of the original and when the original was read.

    The account is looked up before the one request a reply makes, the original's
    ``format=metadata`` read. The time is when that read was answered; both are ``None``
    for a message that answers none.
    """
    client = client_for(account)
    reply, read_at = None, None
    if given.original_id is not None:
        original = await api.messages_get(
            client, given.original_id, format="metadata", metadata_headers=REPLY_HEADERS
        )
        reply, read_at = Reply.of(original.payload), original.retrieved_at
    message = compose(
        to=given.to,
        cc=given.cc,
        bcc=given.bcc,
        subject=given.subject,
        body=given.text,
        reply=reply,
        html=given.html,
        files=given.files,
    )
    return message, reply, read_at


def _oldest(*times: datetime | None) -> datetime | None:
    """The oldest of the answers' times that a call read; ``None`` where it read none."""
    read = [time for time in times if time is not None]
    return min(read) if read else None


def _sent(
    to: object,
    subject: object,
    cc: object,
    bcc: object,
    in_reply_to_message_id: object,
    files: Sequence[File],
    reply: Reply | None,
) -> dict[str, Any]:
    """``meta.request`` of a composing task, ``account`` aside, never a body or a file's content.

    Each attachment is named by its ``filename`` and ``mime_type``; the html and the files'
    data go inside ``raw`` alone.
    """
    named = [
        {"filename": file.filename, "mime_type": f"{file.maintype}/{file.subtype}"}
        for file in files
    ]
    return {
        "to": to,
        "cc": cc,
        "bcc": bcc,
        "subject": subject,
        "in_reply_to_message_id": in_reply_to_message_id,
        "attachments": named or None,
        "threadId": None if reply is None else reply.thread_id,
    }


def _compose_preview(
    endpoint: str,
    action: str,
    message: EmailMessage,
    given: _Given,
    reply: Reply | None,
    *,
    read_first: Sequence[str] = (),
) -> ComposePreview:
    """The preview of a composed message; ``reads`` names ``read_first``, then a reply's read."""
    lines = given.text.splitlines()
    return ComposePreview(
        endpoint=endpoint,
        action=action,
        reads=[*read_first, *([] if reply is None else [MESSAGES_GET])],
        thread_id=None if reply is None else reply.thread_id,
        headers=preview_headers(message),
        body_lines=lines[:PREVIEW_LINES],
        body_line_count=len(lines),
        has_text=True,
        has_html=given.html is not None,
        attachments=[file.named() for file in given.files],
    )


async def create_draft_async(
    account: str,
    *,
    to: list[str],
    subject: str,
    body: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    in_reply_to_message_id: str | None = None,
    html: str | None = None,
    attachments: list[OutgoingAttachment] | None = None,
    confirm: bool = False,
) -> Result[DraftOutcome]:
    r"""Store a new message as a draft in an account's mailbox, sending nothing.

    The draft waits in the mailbox's Drafts until someone sends it from Gmail or
    ``google_mail_delete_draft`` deletes it by the ``id`` this tool returns. Gmail sets
    From to the account's address. A reply (``in_reply_to_message_id``) joins the
    original's conversation: the draft carries its ``threadId``, In-Reply-To and
    References, and keeps its subject unless given another. Without ``confirm=true``
    nothing is stored: the answer is a preview (``performed`` false) with the headers,
    the body's first 10 lines and the attachments; call again with ``confirm=true``.
    10 quota units. A reply reads the original first, 20 units more: its preview sends 1
    request in 4 attempts, retries counted, and the confirmed call 2 in 5; the preview's
    ``reads`` names that read, else it is empty. If the confirmed call fails,
    ``google_mail_list_messages`` on the read server with ``label_ids=["DRAFT"]`` shows
    whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        to: The recipients, a list of one address at least, e.g.
            ``["alice@example.com"]`` or ``["Alice <alice@example.com>", "bob@example.com"]``.
        subject: The subject, e.g. ``"Lunch on Friday"``; for a reply ``""`` takes
            ``Re: `` and the original's subject, which Gmail needs to match to keep the
            reply in its conversation.
        body: The message's plain text, e.g. ``"Hi Alice,\n\nsee you on Friday."``.
        cc: Copy recipients, a list of addresses, e.g. ``["carol@example.com"]``.
        bcc: Blind copy recipients, a list of addresses, e.g. ``["dave@example.com"]``.
        in_reply_to_message_id: The id of the message this answers, e.g.
            ``"19a0b0c0d0e0f001"``, from ``google_mail_search_messages`` or
            ``google_mail_list_messages`` on the read server.
        html: An HTML version of the message, sent beside the plain text, e.g.
            ``"<p>Hi Alice,</p><p>see you on <b>Friday</b>.</p>"``; omitted, none.
        attachments: Files to attach, each an object of ``filename``, ``mime_type`` and
            ``data``, the content in base64, e.g. ``[{"filename": "invoice.pdf",
            "mime_type": "application/pdf", "data": "JVBERi0xLjQK..."}]``; the preview
            names each with its type and size.
        confirm: ``true`` stores the draft; ``false`` (the default) only previews it.
    """
    given = _given(to, subject, body, cc, bcc, in_reply_to_message_id, html, attachments)
    message, reply, read_at = await _compose(account, given)
    sent = _sent(to, subject, cc, bcc, in_reply_to_message_id, given.files, reply)
    if confirm is not True:
        action = (
            f"store this message as a draft in the mailbox of account {account}; nothing is sent"
        )
        preview = _compose_preview(DRAFTS_CREATE, action, message, given, reply)
        return Result[DraftOutcome](
            data=preview, meta=_meta(account, DRAFTS_CREATE, sent, retrieved_at=read_at)
        )
    draft = await api.drafts_create(
        client_for(account), raw=encode_raw(message), thread_id=sent["threadId"]
    )
    return Result[DraftOutcome](
        data=draft, meta=_meta(account, DRAFTS_CREATE, sent, retrieved_at=read_at)
    )


create_draft = sync(create_draft_async)


async def delete_draft_async(
    account: str, id: str, *, confirm: bool = False
) -> Result[DeleteOutcome]:
    """Delete a draft of an account's mailbox immediately and permanently.

    The draft is not moved to the trash: it is gone (``drafts.delete``). Without
    ``confirm=true`` nothing is deleted: the answer is a preview (``performed`` false)
    naming the draft and showing its To, Cc, Bcc and Subject; call again with
    ``confirm=true`` to delete it. 10 quota units. The preview reads the draft first, as
    ``google_mail_get_draft`` does, 60 units, and refuses an id that names no draft: it
    sends 1 request in 4 attempts, retries counted, and the confirmed call 1; the
    preview's ``reads`` names that read. If the confirmed call fails,
    ``google_mail_list_messages`` on the read server with ``label_ids=["DRAFT"]``, which
    lists a draft by its message's id, shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The draft's ``id``, e.g. ``"r-1234567890123456789"``, as
            ``google_mail_create_draft`` returned it; not the id of the draft's message.
        confirm: ``true`` deletes the draft; ``false`` (the default) only previews it.
    """
    _check_id("id", id, DRAFT_ID)
    client = client_for(account)
    sent = {"id": id}
    if confirm is not True:
        draft, read_at = await _read_draft(account, id)
        preview = ActionPreview(
            endpoint=DRAFTS_DELETE,
            action=(
                f"delete the draft {id} of account {account} immediately and "
                "permanently; it is not moved to the trash"
            ),
            id=id,
            reads=[DRAFTS_GET],
            headers=stored_headers(draft.message.headers),
        )
        return Result[DeleteOutcome](
            data=preview, meta=_meta(account, DRAFTS_DELETE, sent, retrieved_at=read_at)
        )
    await api.drafts_delete(client, id)
    return Result[DeleteOutcome](
        data=DraftDeleted(id=id), meta=_meta(account, DRAFTS_DELETE, sent, retrieved_at=None)
    )


delete_draft = sync(delete_draft_async)


async def send_message_async(
    account: str,
    *,
    to: list[str],
    subject: str,
    body: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    in_reply_to_message_id: str | None = None,
    html: str | None = None,
    attachments: list[OutgoingAttachment] | None = None,
    confirm: bool = False,
) -> Result[SendOutcome]:
    r"""Send a message from an account to its To, Cc and Bcc recipients, 500 at most.

    Gmail sets From to the account's address and keeps the message in its Sent label; a
    message sent cannot be called back. A reply (``in_reply_to_message_id``) joins the
    original's conversation: the message carries its ``threadId``, In-Reply-To and
    References, and keeps its subject unless given another. Without ``confirm=true``
    nothing is sent: the answer is a preview (``performed`` false) with the headers, the
    body's first 10 lines and the attachments; call again with ``confirm=true``. 100 quota
    units. A reply reads the original first, 20 units more: its preview sends 1 request in
    4 attempts, retries counted, and the confirmed call 2 in 5; the preview's ``reads`` names
    that read, else it is empty. If the confirmed call fails, ``google_mail_search_messages``
    on the read server with ``q="in:sent"`` shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        to: The recipients, a list of one address at least, e.g.
            ``["alice@example.com"]`` or ``["Alice <alice@example.com>", "bob@example.com"]``.
        subject: The subject, e.g. ``"Lunch on Friday"``; for a reply ``""`` takes
            ``Re: `` and the original's subject, which Gmail needs to match to keep the
            reply in its conversation.
        body: The message's plain text, e.g. ``"Hi Alice,\n\nsee you on Friday."``.
        cc: Copy recipients, a list of addresses, e.g. ``["carol@example.com"]``.
        bcc: Blind copy recipients, a list of addresses, e.g. ``["dave@example.com"]``;
            the others do not see them.
        in_reply_to_message_id: The id of the message this answers, e.g.
            ``"19a0b0c0d0e0f001"``, from ``google_mail_search_messages`` or
            ``google_mail_list_messages`` on the read server.
        html: An HTML version of the message, sent beside the plain text, e.g.
            ``"<p>Hi Alice,</p><p>see you on <b>Friday</b>.</p>"``; omitted, none.
        attachments: Files to attach, each an object of ``filename``, ``mime_type`` and
            ``data``, the content in base64, e.g. ``[{"filename": "invoice.pdf",
            "mime_type": "application/pdf", "data": "JVBERi0xLjQK..."}]``; the preview
            names each with its type and size.
        confirm: ``true`` sends the message; ``false`` (the default) only previews it.
    """
    given = _given(to, subject, body, cc, bcc, in_reply_to_message_id, html, attachments)
    message, reply, read_at = await _compose(account, given)
    sent = _sent(to, subject, cc, bcc, in_reply_to_message_id, given.files, reply)
    if confirm is not True:
        action = (
            f"send this message from account {account} to its To, Cc and Bcc recipients; "
            "once sent it cannot be called back"
        )
        preview = _compose_preview(MESSAGES_SEND, action, message, given, reply)
        return Result[SendOutcome](
            data=preview, meta=_meta(account, MESSAGES_SEND, sent, retrieved_at=read_at)
        )
    answer = await api.messages_send(
        client_for(account), raw=encode_raw(message), thread_id=sent["threadId"]
    )
    return Result[SendOutcome](
        data=answer, meta=_meta(account, MESSAGES_SEND, sent, retrieved_at=read_at)
    )


send_message = sync(send_message_async)


async def update_draft_async(
    account: str,
    id: str,
    *,
    to: list[str],
    subject: str,
    body: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    in_reply_to_message_id: str | None = None,
    html: str | None = None,
    attachments: list[OutgoingAttachment] | None = None,
    confirm: bool = False,
) -> Result[DraftOutcome]:
    r"""Replace the message of a stored draft with a new message, sending nothing.

    The draft keeps its ``id``, and Gmail sets From to the account's address. A reply
    (``in_reply_to_message_id``) joins the original's conversation as for
    ``google_mail_create_draft``. Without ``confirm=true`` nothing changes: the answer is a
    preview (``performed`` false) with the new headers, the body's first 10 lines and the
    attachments; call again with ``confirm=true`` to replace the draft's message. 15 quota
    units. The preview reads the draft first, as ``google_mail_get_draft`` does, 60 units,
    and refuses an id that names no draft; a reply reads the original too, 20 units more.
    The preview sends 1 request in 4 attempts, retries counted, 2 in 8 for a reply, and the
    confirmed call 1, 2 in 5 for a reply; the preview's ``reads`` names what it read. If the
    confirmed call fails, ``google_mail_get_draft`` on the read server, by the draft's
    ``id``, shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The draft's ``id``, e.g. ``"r-1234567890123456789"``, from
            ``google_mail_list_drafts`` on the read server; not the id of its message.
        to: The recipients, a list of one address at least, e.g.
            ``["alice@example.com"]`` or ``["Alice <alice@example.com>", "bob@example.com"]``.
        subject: The subject, e.g. ``"Lunch on Friday"``; for a reply ``""`` takes
            ``Re: `` and the original's subject.
        body: The message's plain text, e.g. ``"Hi Alice,\n\nsee you on Friday."``.
        cc: Copy recipients, a list of addresses, e.g. ``["carol@example.com"]``.
        bcc: Blind copy recipients, a list of addresses, e.g. ``["dave@example.com"]``.
        in_reply_to_message_id: The id of the message this answers, e.g.
            ``"19a0b0c0d0e0f001"``, from ``google_mail_search_messages`` on the read server.
            For a reply draft, pass it again: without it, the new message leaves the
            original's conversation for a conversation of its own.
        html: An HTML version of the message, sent beside the plain text, e.g.
            ``"<p>Hi Alice,</p><p>see you on <b>Friday</b>.</p>"``; omitted, none.
        attachments: Files to attach, each an object of ``filename``, ``mime_type`` and
            ``data``, the content in base64, e.g. ``[{"filename": "invoice.pdf",
            "mime_type": "application/pdf", "data": "JVBERi0xLjQK..."}]``; the preview
            names each with its type and size.
        confirm: ``true`` replaces the draft's message; ``false`` (the default) only
            previews it.
    """
    _check_id("id", id, DRAFT_ID)
    given = _given(to, subject, body, cc, bcc, in_reply_to_message_id, html, attachments)
    draft_read_at = None
    if confirm is not True:
        _, draft_read_at = await _read_draft(account, id)
    message, reply, read_at = await _compose(account, given)
    sent = {"id": id, **_sent(to, subject, cc, bcc, in_reply_to_message_id, given.files, reply)}
    if confirm is not True:
        action = (
            f"replace the message of the draft {id} of account {account} with this message; "
            "nothing is sent"
        )
        preview = _compose_preview(
            DRAFTS_UPDATE, action, message, given, reply, read_first=[DRAFTS_GET]
        )
        return Result[DraftOutcome](
            data=preview,
            meta=_meta(account, DRAFTS_UPDATE, sent, retrieved_at=_oldest(draft_read_at, read_at)),
        )
    draft = await api.drafts_update(
        client_for(account), id, raw=encode_raw(message), thread_id=sent["threadId"]
    )
    return Result[DraftOutcome](
        data=draft, meta=_meta(account, DRAFTS_UPDATE, sent, retrieved_at=read_at)
    )


update_draft = sync(update_draft_async)


async def send_draft_async(account: str, id: str, *, confirm: bool = False) -> Result[SendOutcome]:
    """Send a stored draft of an account to its To, Cc and Bcc recipients, as it stands.

    Gmail sends the draft's message from the account's address, keeps it in its Sent label
    and removes the draft; a message sent cannot be called back. Without ``confirm=true``
    nothing is sent: the answer is a preview (``performed`` false) with the draft's To, Cc,
    Bcc, Subject, In-Reply-To and References, its body's first 10 lines, whether it has a
    plain text and an HTML part, and its attachments; call again with ``confirm=true``. 100
    quota units. The preview reads the draft first, as ``google_mail_get_draft`` does, 60
    units, and refuses an id that names no draft: it sends 1 request in 4 attempts, retries
    counted, and the confirmed call 1; the preview's ``reads`` names that read. If the
    confirmed call fails, ``google_mail_search_messages`` on the read server with
    ``q="in:sent"`` shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The draft's ``id``, e.g. ``"r-1234567890123456789"``, from
            ``google_mail_list_drafts`` on the read server; not the id of its message.
        confirm: ``true`` sends the draft; ``false`` (the default) only previews it.
    """
    _check_id("id", id, DRAFT_ID)
    client = client_for(account)
    sent = {"id": id}
    if confirm is not True:
        draft, read_at = await _read_draft(account, id, include_html=True)
        lines = (draft.message.text or "").splitlines()
        files = [
            AttachedFile(filename=each.filename or None, mime_type=each.mime_type, size=each.size)
            for each in draft.message.attachments
        ]
        preview = ComposePreview(
            endpoint=DRAFTS_SEND,
            action=(
                f"send the draft {id} of account {account} to its To, Cc and Bcc recipients; "
                "once sent it cannot be called back"
            ),
            reads=[DRAFTS_GET],
            thread_id=draft.message.thread_id,
            headers=stored_headers(draft.message.headers),
            body_lines=lines[:PREVIEW_LINES],
            body_line_count=len(lines),
            has_text=draft.message.text is not None,
            has_html=draft.message.html is not None,
            attachments=files,
        )
        return Result[SendOutcome](
            data=preview, meta=_meta(account, DRAFTS_SEND, sent, retrieved_at=read_at)
        )
    answer = await api.drafts_send(client, id)
    return Result[SendOutcome](
        data=answer, meta=_meta(account, DRAFTS_SEND, sent, retrieved_at=None)
    )


send_draft = sync(send_draft_async)


def _change(add: list[str], remove: list[str]) -> str:
    """``add the labels A to and remove the labels B from``, the parts that apply."""
    parts = []
    if add:
        parts.append(f"add the labels {', '.join(add)} to")
    if remove:
        parts.append(f"remove the labels {', '.join(remove)} from")
    return " and ".join(parts)


async def modify_message_async(
    account: str,
    id: str,
    *,
    add_label_ids: list[str] | None = None,
    remove_label_ids: list[str] | None = None,
    confirm: bool = False,
) -> Result[ChangeOutcome]:
    """Add labels to and remove labels from one message of an account's mailbox.

    Label ids are those ``google_mail_list_labels`` on the read server lists: system
    labels such as ``STARRED``, ``UNREAD``, ``IMPORTANT`` or ``INBOX`` and the user's own
    (``Label_1``); one label at least, at most 100 to add and 100 to remove. The answer
    is the message with the labels it carries afterwards. Without ``confirm=true``
    nothing changes: the answer is a preview (``performed`` false) naming the message
    and the labels; call again with ``confirm=true`` to change them. The preview sends no
    request, and its ``reads`` is empty. 5 quota units. If the confirmed call fails,
    ``google_mail_get_message`` on the read server, by the message's ``label_ids``, shows
    whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The message's ``id``, e.g. ``"19a0b0c0d0e0f001"``, from
            ``google_mail_search_messages`` or ``google_mail_list_messages``.
        add_label_ids: Label ids to add, e.g. ``["STARRED"]`` or ``["Label_1"]``.
        remove_label_ids: Label ids to remove, e.g. ``["UNREAD"]``.
        confirm: ``true`` changes the labels; ``false`` (the default) only previews it.
    """
    _check_id("id", id, MESSAGE_ID)
    add = _labels("add_label_ids", add_label_ids)
    remove = _labels("remove_label_ids", remove_label_ids)
    if not add and not remove:
        raise refused(
            "add_label_ids and remove_label_ids are both empty; name one label at least, "
            "e.g. add_label_ids=['STARRED']"
        )
    client = client_for(account)
    sent = {"id": id, "addLabelIds": add or None, "removeLabelIds": remove or None}
    if confirm is not True:
        preview = ActionPreview(
            endpoint=MESSAGES_MODIFY,
            action=f"{_change(add, remove)} the message {id} of account {account}",
            id=id,
            reads=[],
            add_label_ids=add,
            remove_label_ids=remove,
        )
        return Result[ChangeOutcome](
            data=preview, meta=_meta(account, MESSAGES_MODIFY, sent, retrieved_at=None)
        )
    answer = await api.messages_modify(client, id, add_label_ids=add, remove_label_ids=remove)
    return Result[ChangeOutcome](
        data=answer, meta=_meta(account, MESSAGES_MODIFY, sent, retrieved_at=None)
    )


modify_message = sync(modify_message_async)


async def trash_message_async(
    account: str, id: str, *, confirm: bool = False
) -> Result[ChangeOutcome]:
    """Move one message of an account's mailbox to the trash.

    The answer is the message with the labels it carries afterwards, ``TRASH`` among
    them. Without ``confirm=true`` nothing moves: the answer is a preview (``performed``
    false) naming the message; call again with ``confirm=true`` to trash it. The preview
    sends no request, and its ``reads`` is empty. 20 quota units. If the confirmed call
    fails, ``google_mail_get_message`` on the read server, by the message's ``label_ids``,
    shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The message's ``id``, e.g. ``"19a0b0c0d0e0f001"``, from
            ``google_mail_search_messages`` or ``google_mail_list_messages``.
        confirm: ``true`` trashes the message; ``false`` (the default) only previews it.
    """
    _check_id("id", id, MESSAGE_ID)
    client = client_for(account)
    sent = {"id": id}
    if confirm is not True:
        preview = ActionPreview(
            endpoint=MESSAGES_TRASH,
            action=f"move the message {id} of account {account} to the trash",
            id=id,
            reads=[],
        )
        return Result[ChangeOutcome](
            data=preview, meta=_meta(account, MESSAGES_TRASH, sent, retrieved_at=None)
        )
    answer = await api.messages_trash(client, id)
    return Result[ChangeOutcome](
        data=answer, meta=_meta(account, MESSAGES_TRASH, sent, retrieved_at=None)
    )


trash_message = sync(trash_message_async)
