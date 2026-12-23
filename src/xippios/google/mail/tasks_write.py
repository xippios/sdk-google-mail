"""Write tasks for Gmail: drafts and labels written and deleted, messages sent and changed.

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
  ``ComposePreview``, the message's From where it sets one, a chosen sender's or the one an
  update keeps of its draft, and its To, Cc, Bcc, Subject, In-Reply-To and References as
  the standard library renders them (``_compose``), the body's first ``PREVIEW_LINES``
  (10) lines and its line count, whether it carries a plain-text and an HTML part, each
  attachment's name, media type and size, the ``threadId`` and ``warnings``, a sentence for
  each thing the confirmed call would lose: a file or an HTML part of the draft that an update
  does not give again, by their count the Cc and Bcc recipients of the draft that it gives in
  none of ``to``, ``cc`` and ``bcc``, a kept conversation under another subject, a draft's
  other sender that an update naming an original does not keep, and a
  subject that stays empty; for ``send_draft`` the same
  of the stored draft, as Gmail gives it, so a draft of HTML alone shows no line and says
  that it has no plain text; for ``delete_draft``, ``modify_message``, ``trash_message``
  and ``untrash_message`` an ``ActionPreview``, the id, for a draft its message's headers,
  for a message the message as ``search_messages`` shows it and, for a modify, the labels;
  for ``create_label``, ``update_label`` and ``delete_label`` a
  ``LabelPreview``, the fields the call would send and, for a change or a deletion, the label
  as it stands. Each says in ``action`` what the confirmed call does, and names in ``reads``
  the operations it read (sdk-core ADR-0050). The previews of the three tasks that take a
  draft's ``id`` read the draft first, as ``tasks.get_draft`` does (``drafts.get``,
  ``format=full``, 60 quota units), so a draft that does not exist is refused there by
  Gmail's answer, before any write. The confirmed ``update_draft`` that names no original
  reads the draft's headers (``format=metadata``, 20 quota units) and keeps the draft's
  conversation, its subject where the call's ``subject`` is empty and its From where it
  names one address and the call names no sender (``_compose.Kept``); the confirmed
  ``send_draft`` and ``delete_draft`` do not read it. The previews of
  ``update_label`` and ``delete_label`` read the label the same way, as ``tasks.get_label``
  does (``labels.get``, 1 quota unit), and those of ``modify_message``, ``trash_message`` and
  ``untrash_message`` the message, as ``tasks.search_messages`` reads one (``messages.get``,
  ``format=metadata``, 20 quota units), so a message that does not exist is refused there; a
  modify's preview reads the mailbox's labels too (``labels.list``, 1 quota unit) and refuses a
  label id that no label has. The previews of ``create_draft``, ``update_draft`` and
  ``send_message`` read the account's address, as ``tasks.get_profile`` does
  (``users.getProfile``, 1 quota unit), and show it in ``from_``, or, where the call names a
  sender, ``send_as_email``, the mailbox's send-as list in its place (``settings.sendAs.list``,
  1 quota unit), which the confirmed call reads too, and refuse an address that the list does
  not hold as the primary or as an accepted alias
  (https://github.com/xippios/sdk-google-mail/issues/179).
  A reply's headers are the original's, so its preview reads the original once
  (``messages.get``, ``format=metadata`` with Message-ID, References and Subject, 20 quota
  units), and the confirmed call reads it again. The preview of ``create_label`` reads
  nothing; no confirmed call reads but a reply's, an update's of a draft and a chosen
  sender's.
- **Confirmed.** With ``confirm=True`` a task sends the write and returns upstream's
  answer: the ``Draft`` stored or changed, the ``Message`` sent, modified, trashed or
  restored, the ``Label`` made or changed, as Gmail answers them, and for a draft's or a
  label's deletion, which upstream answers without a body, ``DraftDeleted`` or
  ``LabelDeleted``.
- **Before any request** every argument is checked (``_compose.addresses``,
  ``check_recipients``, ``check_subject``, ``check_html``, ``check_attachments``,
  ``check_sender``, ``_check_id``,
  ``_labels``, ``_label_fields``) and the account looked up: an undeclared account, a
  recipient that is not one address, a sender that is not one bare address, more than 500
  recipients in To, Cc and Bcc together, a
  header value with a line break, an attachment that is no file in base64, an empty modify,
  a blank label name, a visibility outside upstream's values, a colour without both of its
  hex strings or a label change that names no field is an ``InvalidRequestError`` and
  nothing is sent, not even the token request. A recipient's domain outside ASCII goes out in
  its IDNA form.

``meta.endpoint`` is the write operation's id in the discovery document
(``gmail.users.messages.send``), for the preview as for the confirmed call, and
``meta.tenant`` the account. ``meta.request`` is ``account`` and the parameters: a draft's
``id``, ``to``, ``cc``, ``bcc``, ``subject``, ``in_reply_to_message_id``, ``send_as_email``
and each attachment's ``filename`` and ``mime_type`` under the task's names and the
``threadId`` sent, for a modify ``id``, ``addLabelIds`` and ``removeLabelIds`` under
upstream's, for a label its ``id`` and the fields sent, ``name``,
``messageListVisibility``, ``labelListVisibility`` and ``color``, under upstream's; never
the message's ``body``, its ``html`` or an attachment's ``data``, which go to upstream
inside ``raw`` and nowhere else (sdk-core ADR-0017; conventions §4). ``meta.retrieved_at``
is the time of the oldest answer that the call read: of a preview the oldest of its reads, of
a reply's confirmed call the original's, of a confirmed update's that names no original the
draft's, and the send-as list's where it is older; of every other call it is when the task
answered, since core's ``post_json`` gives no time and a call without a read has none.
``published_at`` and ``vintage`` stay empty.

Quota units (``docs/upstream/pages/quota.md``): ``create_draft`` 10, ``update_draft`` 15,
``send_draft`` 100, ``send_message`` 100, ``delete_draft`` 10, ``modify_message`` 5,
``trash_message`` 20, ``untrash_message`` 5, ``create_label`` 5, ``delete_label`` 5 and
``update_label`` 5, those of ``labels.update``, since the page names none for
``labels.patch``; a reply 20 more for the original's read, and its preview 20; a confirmed
``update_draft`` that names no original 20 more for the draft's headers; the preview of
``update_draft``, ``send_draft`` and ``delete_draft`` 60 for the draft's read, that of
``update_label`` and ``delete_label`` 1 for the label's, that of ``modify_message``,
``trash_message`` and ``untrash_message`` 20 for the message's, a modify's 1 more for the
labels, and that of a composing task 1 for the profile or, with a sender, 1 for the send-as
list, which a confirmed call with a sender reads too.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import getaddresses
from enum import StrEnum
from typing import Any

from pydantic import ValidationError
from xippios.core import Result, sync
from xippios.core import ValidationError as AnswerShapeError

from xippios.google.mail import api
from xippios.google.mail._client import SOURCE, client_for, refused, refused_after
from xippios.google.mail._compose import (
    LIST_SEND_AS,
    PREVIEW_LINES,
    REPLY_HEADERS,
    File,
    Kept,
    Reply,
    addresses,
    check_attachments,
    check_html,
    check_recipients,
    check_sender,
    check_subject,
    compose,
    encode_raw,
    preview_headers,
    sender_address,
    stored_headers,
)
from xippios.google.mail._decode import header_value
from xippios.google.mail.api.drafts_create import ENDPOINT as DRAFTS_CREATE
from xippios.google.mail.api.drafts_delete import ENDPOINT as DRAFTS_DELETE
from xippios.google.mail.api.drafts_get import ENDPOINT as DRAFTS_GET
from xippios.google.mail.api.drafts_send import ENDPOINT as DRAFTS_SEND
from xippios.google.mail.api.drafts_update import ENDPOINT as DRAFTS_UPDATE
from xippios.google.mail.api.get_profile import ENDPOINT as GET_PROFILE
from xippios.google.mail.api.labels_create import ENDPOINT as LABELS_CREATE
from xippios.google.mail.api.labels_delete import ENDPOINT as LABELS_DELETE
from xippios.google.mail.api.labels_get import ENDPOINT as LABELS_GET
from xippios.google.mail.api.labels_list import ENDPOINT as LABELS_LIST
from xippios.google.mail.api.labels_patch import ENDPOINT as LABELS_PATCH
from xippios.google.mail.api.messages_get import ENDPOINT as MESSAGES_GET
from xippios.google.mail.api.messages_modify import ENDPOINT as MESSAGES_MODIFY
from xippios.google.mail.api.messages_send import ENDPOINT as MESSAGES_SEND
from xippios.google.mail.api.messages_trash import ENDPOINT as MESSAGES_TRASH
from xippios.google.mail.api.messages_untrash import ENDPOINT as MESSAGES_UNTRASH
from xippios.google.mail.api.settings_send_as_list import ENDPOINT as SEND_AS_LIST
from xippios.google.mail.models import (
    ActionPreview,
    AttachedFile,
    ComposePreview,
    DecodedMessage,
    Draft,
    DraftDeleted,
    Label,
    LabelColor,
    LabelDeleted,
    LabelFields,
    LabelListVisibility,
    LabelPreview,
    Message,
    MessageListVisibility,
    OutgoingAttachment,
    SendAs,
    VerificationStatus,
)
from xippios.google.mail.tasks import (
    DRAFT_ID,
    LABEL_ID,
    MESSAGE_ID,
    _check_id,
    _meta,
    _read_draft,
    _read_label,
    _read_labels,
    _read_profile,
    _read_row,
)

__all__ = [
    "create_draft",
    "create_label",
    "delete_draft",
    "delete_label",
    "modify_message",
    "send_draft",
    "send_message",
    "trash_message",
    "untrash_message",
    "update_draft",
    "update_label",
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
"""``modify_message``'s, ``trash_message``'s and ``untrash_message``'s data: the preview or
the message changed."""
LabelOutcome = LabelPreview | Label
"""``create_label``'s and ``update_label``'s data: the preview or the label made or changed."""
LabelDeleteOutcome = LabelPreview | LabelDeleted
"""``delete_label``'s data: the preview (``performed`` false) or the acknowledgement."""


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
    sender: str | None


def _given(
    to: object,
    subject: object,
    body: object,
    cc: object,
    bcc: object,
    in_reply_to_message_id: object,
    html: object,
    files: object,
    send_as_email: object,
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
        check_sender(send_as_email),
    )


@dataclass(frozen=True)
class _Read:
    """A read that a composing call sends before the send-as list's, as a refusal words it.

    Attributes:
        what: What was read, e.g. ``"the draft"``.
        operation: The operation, by its method id minus ``gmail.users.``.
        units: Its quota units.
    """

    what: str
    operation: str
    units: int


DRAFT_READ = _Read("the draft", "drafts.get", 60)
"""An update's preview's read of its draft, ``format=full``, as ``get_draft`` reads it."""
KEPT_READ = _Read("the draft's headers", "drafts.get", 20)
"""An update's confirmed read of its draft's headers, ``format=metadata`` (``_read_kept``)."""
ORIGINAL_READ = _Read("the original's headers", "messages.get", 20)
"""A reply's read of its original's headers, ``format=metadata``."""


def _sender_read(before: Sequence[_Read]) -> str:
    """What a refusal of ``send_as_email`` says was sent, the reads ``before`` it first.

    Then the list's read, and that nothing was written (conventions §5), e.g. "The draft and
    the mailbox's send-as list were read, a drafts.get of 60 quota units and a
    settings.sendAs.list of 1, and nothing was written."
    """
    if not before:
        return (
            "The mailbox's send-as list was read, one settings.sendAs.list request of 1 quota "
            "unit, and nothing was written."
        )
    reads = [*before, _Read("the mailbox's send-as list", "settings.sendAs.list", 1)]
    first, *rest = reads
    what = _listed([each.what for each in reads])
    costs = _listed(
        [
            f"a {first.operation} of {first.units} quota units",
            *(f"a {each.operation} of {each.units}" for each in rest),
        ]
    )
    return f"{what[0].upper()}{what[1:]} were read, {costs}, and nothing was written."


def _listed(items: Sequence[str]) -> str:
    """``items`` joined as a sentence lists them: ``a``, ``a and b``, ``a, b and c``."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


async def _read_sender(
    account: str, send_as_email: str, before: Sequence[_Read] = ()
) -> tuple[SendAs, datetime]:
    """The row of the send-as list that names ``send_as_email``, and when the list was read.

    One ``settings.sendAs.list``, 1 quota unit, as ``tasks.list_send_as`` reads it. The
    address is compared without regard to case, and only the primary address or an alias that
    Gmail holds as ``accepted`` is a sender
    (https://github.com/xippios/sdk-google-mail/issues/179, point (b)). ``before`` are the
    reads that the call sent ahead of the list's, which a refusal words with it.

    Raises:
        InvalidRequestError: The list lacks the address, or holds it as an alias that is not
            accepted, after the read; the refusal names the argument, never the address, and
            words every read that the call sent.
    """
    answer = await api.settings_send_as_list(client_for(account))
    wanted = send_as_email.lower()
    rows = answer.payload.send_as
    row = next((each for each in rows if each.send_as_email.lower() == wanted), None)
    listing = f"{LIST_SEND_AS} lists them, each alias with its verification status"
    if row is None:
        raise refused_after(
            f"send_as_email is not an address that account {account} sends as: the mailbox's "
            f"send-as list holds it neither as its primary address nor as an alias; {listing}",
            _sender_read(before),
        )
    if row.is_primary is not True and row.verification_status != VerificationStatus.ACCEPTED:
        status = (
            "with no verification status"
            if row.verification_status is None
            else f"whose verification status is {row.verification_status.value}"
        )
        raise refused_after(
            f"send_as_email names an alias of account {account} {status}, not accepted, so "
            f"Gmail does not send from it; {listing}",
            _sender_read(before),
        )
    return row, answer.retrieved_at


@dataclass(frozen=True)
class _Composed:
    """A composing call's message and what it read to build it.

    Attributes:
        message: The message to send or store.
        joined: The conversation it joins: a reply's original, what an update keeps of its
            draft, or ``None``.
        read_at: When the original's read was answered; ``None`` for a message that answers
            none.
        sender: The row of the send-as list that ``send_as_email`` named; ``None`` where the
            call names no sender.
        sender_at: When that list was read; ``None`` where it was not.
    """

    message: EmailMessage
    joined: Reply | Kept | None
    read_at: datetime | None
    sender: SendAs | None
    sender_at: datetime | None


async def _compose(
    account: str, given: _Given, kept: Kept | None = None, read_first: Sequence[_Read] = ()
) -> _Composed:
    """The message, the conversation it joins and the reads that built it.

    The account is looked up before the requests, a reply's read of the original's headers
    (``format=metadata``) and, for a chosen sender, the send-as list's read, which refuses
    an address that the mailbox does not send as, wording ``read_first``, what the call read
    before it came here, and the original's read with its own. ``kept``, what an update keeps
    of its draft, is the conversation where the call names no original, and its From the
    message's where the call names no sender.
    """
    client = client_for(account)
    joined: Reply | Kept | None = kept
    read_at = None
    before = list(read_first)
    if given.original_id is not None:
        original = await api.messages_get(
            client, given.original_id, format="metadata", metadata_headers=REPLY_HEADERS
        )
        joined, read_at = Reply.of(original.payload), original.retrieved_at
        before.append(ORIGINAL_READ)
    row: SendAs | None = None
    row_at: datetime | None = None
    sender: Address | None = joined.sender if isinstance(joined, Kept) else None
    if given.sender is not None:
        row, row_at = await _read_sender(account, given.sender, before)
        sender = sender_address(row)
    message = compose(
        to=given.to,
        cc=given.cc,
        bcc=given.bcc,
        subject=given.subject,
        body=given.text,
        reply=joined,
        html=given.html,
        files=given.files,
        sender=sender,
    )
    return _Composed(message, joined, read_at, row, row_at)


async def _read_kept(account: str, id: str) -> tuple[Kept, datetime]:
    """What the confirmed update keeps of the draft ``id``, and when it was read.

    One ``drafts.get`` with ``format=metadata``, 20 quota units: the draft's ``threadId`` and
    headers, all the call keeps, as a reply's confirmed call reads its original's headers
    alone; an id that names no draft is refused there, before the write.

    Raises:
        ValidationError: Gmail answered a draft without its message.
    """
    answer = await api.drafts_get(client_for(account), id, format="metadata")
    message = answer.payload.message
    if message is None:
        raise AnswerShapeError(
            f"{DRAFTS_GET} answered draft {id} without its message", raw=None, source=SOURCE
        )
    headers = message.payload.headers if message.payload is not None else []
    return Kept.of(message.thread_id, headers), answer.retrieved_at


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
    reply: Reply | Kept | None,
    send_as_email: object,
) -> dict[str, Any]:
    """``meta.request`` of a composing task, ``account`` aside, never a body or a file's content.

    Each attachment is named by its ``filename`` and ``mime_type``; the html and the files'
    data go inside ``raw`` alone. ``threadId`` is the one sent, a reply's original's or the
    one an update keeps of its draft; ``send_as_email`` the sender as the call names it.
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
        "send_as_email": send_as_email,
        "threadId": None if reply is None else reply.thread_id,
    }


@dataclass(frozen=True)
class _Shown:
    """The sender a composing preview shows, and what it read to show it.

    Attributes:
        address: ``from_``: the address the message goes out from.
        own: The account's address as ``users.getProfile`` answered it; ``None`` where the
            preview read the send-as list in its place.
        read_at: When that read was answered.
    """

    address: str
    own: str | None
    read_at: datetime | None


async def _shown(account: str, composed: _Composed) -> _Shown:
    """The sender of ``composed`` as its preview shows it.

    A chosen sender is its row's address, read with the send-as list, which the preview read in
    the place of the account's address. Else the preview reads the account's address, as
    0.5.0's did (``users.getProfile``, 1 quota unit), and shows the From that an update keeps of
    its draft where it keeps one, and the account's address, which Gmail sets as From, where
    the message carries none.
    """
    if composed.sender is not None:
        return _Shown(composed.sender.send_as_email, None, composed.sender_at)
    profile, profile_at = await _read_profile(account)
    kept = composed.joined.sender if isinstance(composed.joined, Kept) else None
    address = profile.email_address if kept is None else kept.addr_spec
    return _Shown(address, profile.email_address, profile_at)


def _another_sender(stored: Kept, given: _Given, shown: _Shown) -> list[str]:
    """The warning of an update with an original and no sender, of a draft from elsewhere.

    Where the draft went from another address than the account's
    (https://github.com/xippios/sdk-google-mail/issues/179, point (d)): such an update reads
    no draft when confirmed and writes no From, so Gmail sets the account's address. The
    warning names no address.
    """
    if given.original_id is None or given.sender is not None or shown.own is None:
        return []
    if stored.sender is None or stored.sender.addr_spec.lower() == shown.own.lower():
        return []
    return [
        "The draft's From is another address than the account's, and an update that names "
        "in_reply_to_message_id writes no From unless send_as_email is given, so Gmail sets "
        "the account's address; give send_as_email to keep the draft's sender."
    ]


def _compose_preview(
    endpoint: str,
    action: str,
    composed: _Composed,
    given: _Given,
    sender: str,
    *,
    empty_subject: str,
    read_first: Sequence[str] = (),
    lost: Sequence[str] = (),
) -> ComposePreview:
    """The preview of a composed message from ``sender``.

    ``reads`` names ``read_first``, then a reply's read, then the send-as list's for a chosen
    sender or else the profile's, in the order the preview read them. ``warnings`` holds
    ``lost``, what an update drops of its draft or puts at risk, then ``empty_subject`` where
    the message carries no subject.
    """
    message, reply = composed.message, composed.joined
    lines = given.text.splitlines()
    subject = message["Subject"]
    untitled = subject is None or not str(subject).strip()
    replied = [MESSAGES_GET] if isinstance(reply, Reply) else []
    return ComposePreview(
        endpoint=endpoint,
        action=action,
        reads=[*read_first, *replied, SEND_AS_LIST if composed.sender else GET_PROFILE],
        from_=sender,
        thread_id=None if reply is None else reply.thread_id,
        headers=preview_headers(message),
        body_lines=lines[:PREVIEW_LINES],
        body_line_count=len(lines),
        has_text=True,
        has_html=given.html is not None,
        attachments=[file.named() for file in given.files],
        warnings=[*lost, *([empty_subject] if untitled else [])],
    )


def _file_named(filename: str | None, mime_type: str | None, size: int | None) -> str:
    """A file as a preview names it: ``"note.txt" (text/plain, 9 bytes)``."""
    named = f'"{filename}"' if filename else "without a name"
    facts = [fact for fact in (mime_type, None if size is None else f"{size} bytes") if fact]
    return f"{named} ({', '.join(facts)})" if facts else named


def _lost(stored: DecodedMessage, given: _Given) -> list[str]:
    """What an update drops of the draft ``stored``, one sentence each, in the draft's order.

    Each file of the draft that ``given`` does not give again, a file of the same name, the
    draft's HTML part where ``given`` holds no ``html``, and the recipients of its Cc and of
    its Bcc that ``given`` holds in none of ``to``, ``cc`` and ``bcc``, by their address
    without regard to case and counted, never named: the new message is the call's whole
    message (https://github.com/xippios/sdk-google-mail/issues/119). A recipient moved to
    another header stays in the draft and is no loss.
    """
    left = Counter(file.filename for file in given.files)
    lost = []
    for each in stored.attachments:
        if each.filename and left[each.filename] > 0:
            left[each.filename] -= 1
            continue
        named = _file_named(each.filename, each.mime_type, each.size)
        lost.append(
            f"The draft's file {named} is not given again in attachments, so the update "
            "removes it from the draft."
        )
    if stored.html is not None and given.html is None:
        lost.append(
            "The draft's HTML part is not given again in html, so the update removes it from "
            "the draft."
        )
    kept = {address.addr_spec.lower() for address in (*given.to, *given.cc, *given.bcc)}
    for header in ("Cc", "Bcc"):
        dropped = _not_given_again(header_value(stored.headers, header), kept)
        if dropped == 1:
            lost.append(
                f"1 recipient of the draft's {header} is not given again in to, cc or bcc, so "
                "the update removes it from the draft."
            )
        elif dropped:
            lost.append(
                f"{dropped} recipients of the draft's {header} are not given again in to, cc "
                "or bcc, so the update removes them from the draft."
            )
    return lost


def _not_given_again(stored: str | None, kept: set[str]) -> int:
    """How many addresses of the header value ``stored`` stand in none of ``kept``.

    ``kept`` holds the call's addresses of ``to``, ``cc`` and ``bcc`` in lower case.
    """
    return sum(
        1 for _, address in getaddresses([stored or ""]) if address and address.lower() not in kept
    )


def _changes_subject(joined: Reply | Kept | None, given: _Given) -> bool:
    """Whether an update keeps the draft's conversation under a subject that is not its own.

    Gmail's threading rule, ``Message.threadId`` in ``docs/upstream/discovery.json``, asks the
    ``Subject`` headers to match; what Gmail does with a draft whose subject does not was
    never recorded.
    """
    if not isinstance(joined, Kept) or joined.thread_id is None or not given.subject:
        return False
    return " ".join(given.subject.split()) != " ".join((joined.subject or "").split())


def _another_subject(joined: Reply | Kept | None, given: _Given) -> list[str]:
    """The warning of an update that keeps the draft's conversation under another subject."""
    if not _changes_subject(joined, given):
        return []
    return [
        "The subject is not the draft's, and Gmail's threading rule asks the Subject headers "
        "of a conversation to match, so the update may take the draft out of its conversation. "
        "This package holds no recording of what Gmail does then."
    ]


def _keeping(joined: Reply | Kept | None, given: _Given) -> str:
    """``, which keeps the draft's conversation and its subject``, the parts that hold."""
    if not isinstance(joined, Kept):
        return ""
    if _changes_subject(joined, given):
        return ", which names the draft's conversation under another subject"
    parts = []
    if joined.thread_id is not None:
        parts.append("the draft's conversation")
    if not given.subject and joined.subject is not None:
        parts.append("its subject" if parts else "the draft's subject")
    return f", which keeps {' and '.join(parts)}" if parts else ""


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
    send_as_email: str | None = None,
    confirm: bool = False,
) -> Result[DraftOutcome]:
    r"""Store a new message as a draft in an account's mailbox, sending nothing.

    The draft waits in Drafts until it is sent from Gmail or ``google_mail_delete_draft``
    deletes it by its ``id``. From is the account's address, or ``send_as_email``'s, with no
    signature. Without ``confirm=true`` nothing is stored: the answer is a preview
    (``performed`` false) with the sender, the headers, the body's first 10 lines, the
    attachments and ``warnings``. 10 quota units. The preview reads the account's address,
    as ``google_mail_get_profile`` does, or with ``send_as_email`` the send-as list, 1 unit,
    and shows it as ``from_``; a reply reads the original first, 20 units. The preview sends
    1 request in 4 attempts, retries counted, 2 in 8 for a reply, and the confirmed call 1, 2
    in 5 for a reply or with a sender, 3 in 9 for both; the preview's ``reads`` names what it
    read. If the confirmed call fails, ``google_mail_list_drafts`` on the read server, by
    ``q``, shows whether it was applied.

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
            ``google_mail_list_messages`` on the read server. The reply joins the
            original's conversation: the draft carries its ``threadId``, In-Reply-To and
            References, and keeps its subject unless given another.
        html: An HTML version of the message, sent beside the plain text, e.g.
            ``"<p>Hi Alice,</p><p>see you on <b>Friday</b>.</p>"``; omitted, none.
        attachments: Files to attach, each an object of ``filename``, ``mime_type`` and
            ``data``, the content in base64, e.g. ``[{"filename": "invoice.pdf",
            "mime_type": "application/pdf", "data": "JVBERi0xLjQK..."}]``; the preview
            names each with its type and size.
        send_as_email: The address to send from, bare, e.g. ``"sales@example.com"``: the
            mailbox's primary address or an alias whose ``verification_status`` is
            ``accepted``, as ``google_mail_list_send_as`` on the read server lists them,
            compared without regard to case. The From carries that row's ``display_name`` and
            address. An address that the list lacks or holds as an alias not accepted is
            refused after the list's read, and a display name or a line break before any
            request. The preview reads the send-as list, 1 unit, in the place of the account's
            address, and the confirmed call reads it too, one request more in 4 attempts. No
            signature is added, which Gmail adds in its web interface alone. Omitted, Gmail
            sets From to the account's address, for a reply too: the reply does not take the
            address that the original was sent to, which its To names.
        confirm: ``true`` stores the draft; ``false`` (the default) only previews it.
    """
    given = _given(
        to, subject, body, cc, bcc, in_reply_to_message_id, html, attachments, send_as_email
    )
    composed = await _compose(account, given)
    sent = _sent(
        to, subject, cc, bcc, in_reply_to_message_id, given.files, composed.joined, send_as_email
    )
    read_at = _oldest(composed.read_at, composed.sender_at)
    if confirm is not True:
        shown = await _shown(account, composed)
        action = (
            f"store this message as a draft in the mailbox of account {account}; nothing is sent"
        )
        preview = _compose_preview(
            DRAFTS_CREATE,
            action,
            composed,
            given,
            shown.address,
            empty_subject="The subject is empty, so the draft is stored without one.",
        )
        return Result[DraftOutcome](
            data=preview,
            meta=_meta(account, DRAFTS_CREATE, sent, retrieved_at=_oldest(read_at, shown.read_at)),
        )
    draft = await api.drafts_create(
        client_for(account), raw=encode_raw(composed.message), thread_id=sent["threadId"]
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
    naming the draft and showing its From, To, Cc, Bcc and Subject; call again with
    ``confirm=true`` to delete it. 10 quota units. The preview reads the draft first, as
    ``google_mail_get_draft`` does, 60 units, and refuses an id that names no draft: it
    sends 1 request in 4 attempts, retries counted, and the confirmed call 1; the
    preview's ``reads`` names that read. If the confirmed call fails,
    ``google_mail_list_drafts`` on the read server, which lists each draft by its ``id``,
    shows whether it was applied.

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
    send_as_email: str | None = None,
    confirm: bool = False,
) -> Result[SendOutcome]:
    r"""Send a message from an account to its To, Cc and Bcc recipients, 500 at most.

    From is the account's address, or ``send_as_email``'s, with no signature; the message
    stays in Sent and cannot be called back. Without ``confirm=true`` nothing is sent: the
    answer is a preview (``performed`` false) with the sender, the headers, the body's first
    10 lines, the attachments and ``warnings``, which names a subject left empty. 100 quota
    units. The preview reads the account's address, as ``google_mail_get_profile`` does, or
    with ``send_as_email`` the send-as list, 1 unit, and shows it as ``from_``; a reply reads
    the original first, 20 units. The preview sends 1 request in 4 attempts, retries counted,
    2 in 8 for a reply, and the confirmed call 1, 2 in 5 for a reply or with a sender, 3 in 9
    for both; the preview's ``reads`` names what it read. If the confirmed call fails,
    ``google_mail_search_messages`` on the read server with ``q="in:sent"`` shows whether it
    was applied.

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
            ``google_mail_list_messages`` on the read server. The reply joins the
            original's conversation: the message carries its ``threadId``, In-Reply-To and
            References, and keeps its subject unless given another.
        html: An HTML version of the message, sent beside the plain text, e.g.
            ``"<p>Hi Alice,</p><p>see you on <b>Friday</b>.</p>"``; omitted, none.
        attachments: Files to attach, each an object of ``filename``, ``mime_type`` and
            ``data``, the content in base64, e.g. ``[{"filename": "invoice.pdf",
            "mime_type": "application/pdf", "data": "JVBERi0xLjQK..."}]``; the preview
            names each with its type and size.
        send_as_email: The address to send from, bare, e.g. ``"sales@example.com"``: the
            mailbox's primary address or an alias whose ``verification_status`` is
            ``accepted``, as ``google_mail_list_send_as`` on the read server lists them,
            compared without regard to case. The From carries that row's ``display_name`` and
            address. An address that the list lacks or holds as an alias not accepted is
            refused after the list's read, and a display name or a line break before any
            request. The preview reads the send-as list, 1 unit, in the place of the account's
            address, and the confirmed call reads it too, one request more in 4 attempts. No
            signature is added, which Gmail adds in its web interface alone. Omitted, Gmail
            sets From to the account's address, for a reply too: the reply does not take the
            address that the original was sent to, which its To names.
        confirm: ``true`` sends the message; ``false`` (the default) only previews it.
    """
    given = _given(
        to, subject, body, cc, bcc, in_reply_to_message_id, html, attachments, send_as_email
    )
    composed = await _compose(account, given)
    sent = _sent(
        to, subject, cc, bcc, in_reply_to_message_id, given.files, composed.joined, send_as_email
    )
    read_at = _oldest(composed.read_at, composed.sender_at)
    if confirm is not True:
        shown = await _shown(account, composed)
        action = (
            f"send this message from account {account} to its To, Cc and Bcc recipients; "
            "once sent it cannot be called back"
        )
        preview = _compose_preview(
            MESSAGES_SEND,
            action,
            composed,
            given,
            shown.address,
            empty_subject="The subject is empty, so the message is sent without one.",
        )
        return Result[SendOutcome](
            data=preview,
            meta=_meta(account, MESSAGES_SEND, sent, retrieved_at=_oldest(read_at, shown.read_at)),
        )
    answer = await api.messages_send(
        client_for(account), raw=encode_raw(composed.message), thread_id=sent["threadId"]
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
    send_as_email: str | None = None,
    confirm: bool = False,
) -> Result[DraftOutcome]:
    r"""Replace a draft's message, sending nothing.

    It keeps its ``id`` and, without ``in_reply_to_message_id``, its conversation and its
    From where it names one address, or ``send_as_email``'s, with no signature; ``warnings``
    names what it drops or risks. Without ``confirm=true`` nothing changes. 15 quota units. The
    preview reads the draft first, as ``google_mail_get_draft`` does, 60 units, and refuses
    an id that names no draft, then the account's address, as ``google_mail_get_profile``
    does, or with ``send_as_email`` the send-as list, 1 unit, and shows it as ``from_``, or
    the From that it keeps; a reply reads the original too, 20 units. The preview sends 2
    requests in 8 attempts, retries counted, 3 in 12 for a reply; the preview's ``reads``
    names them. The confirmed call reads the draft's headers first, 20 units, or the
    original, and sends 2 in 5, 3 in 9 with a sender. If the confirmed call fails,
    ``google_mail_get_draft`` on the read server, by ``id``, shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The draft's ``id``, e.g. ``"r-1234567890123456789"``, from
            ``google_mail_list_drafts`` on the read server; not the id of its message.
        to: The recipients, a list of one address at least, e.g.
            ``["alice@example.com"]`` or ``["Alice <alice@example.com>", "bob@example.com"]``.
        subject: The subject, e.g. ``"Lunch on Friday"``; ``""`` keeps the draft's subject,
            or, with ``in_reply_to_message_id``, takes ``Re: `` and the original's subject.
            Another subject in a kept conversation is a risk, which the preview warns of:
            Gmail's threading rule asks the Subject headers to match, and this package
            holds no recording of what Gmail does then.
        body: The message's plain text, e.g. ``"Hi Alice,\n\nsee you on Friday."``.
        cc: Copy recipients, a list of addresses, e.g. ``["carol@example.com"]``. A Cc
            recipient of the draft given in none of ``to``, ``cc`` and ``bcc`` is removed,
            which the preview counts.
        bcc: Blind copy recipients, a list of addresses, e.g. ``["dave@example.com"]``. A
            Bcc recipient of the draft given in none of ``to``, ``cc`` and ``bcc`` is removed,
            which the preview counts.
        in_reply_to_message_id: The id of the message this answers, e.g.
            ``"19a0b0c0d0e0f001"``, from ``google_mail_search_messages`` on the read server;
            the reply joins the original's conversation as for ``google_mail_create_draft``.
            Omitted, the new message keeps the draft's conversation, its ``threadId``,
            In-Reply-To and References, where the draft answers a message, and Gmail keeps it
            there where the subject stays the draft's; a new draft leaves the conversation,
            ``google_mail_create_draft`` and then ``google_mail_delete_draft``.
        html: An HTML version of the message, sent beside the plain text, e.g.
            ``"<p>Hi Alice,</p><p>see you on <b>Friday</b>.</p>"``; omitted, none, and an
            HTML part of the draft is removed, which the preview warns of.
        attachments: Files to attach, each an object of ``filename``, ``mime_type`` and
            ``data``, the content in base64, e.g. ``[{"filename": "invoice.pdf",
            "mime_type": "application/pdf", "data": "JVBERi0xLjQK..."}]``; the preview
            names each with its type and size. A file of the draft that is not given again,
            by its ``filename``, is removed, which the preview warns of.
        send_as_email: The address to send from, bare, e.g. ``"sales@example.com"``: the
            mailbox's primary address or an alias whose ``verification_status`` is
            ``accepted``, as ``google_mail_list_send_as`` on the read server lists them,
            compared without regard to case; the From carries that row's ``display_name``
            and address. An address that the list lacks or holds as an alias not accepted is
            refused after the list's read, and a display name or a line break before any
            request. The preview reads the send-as list, 1 unit, in the place of the account's
            address, and the confirmed call reads it too, one request more in 4 attempts. No
            signature is added, which Gmail adds in its web interface alone. Omitted, the
            draft keeps the From it holds where that From names one address, which the
            preview shows as ``from_``; with ``in_reply_to_message_id`` the confirmed call
            reads no draft, so Gmail sets From to the account's address, and the preview
            warns where the draft had another.
        confirm: ``true`` replaces the draft's message; ``false`` (the default) only
            previews it.
    """
    _check_id("id", id, DRAFT_ID)
    given = _given(
        to, subject, body, cc, bcc, in_reply_to_message_id, html, attachments, send_as_email
    )
    if confirm is not True:
        draft, draft_read_at = await _read_draft(account, id, include_html=True)
        stored = draft.message
        kept = Kept.of(stored.thread_id, stored.headers)
        composed = await _compose(account, given, kept, read_first=[DRAFT_READ])
        joined = composed.joined
        sent = {
            "id": id,
            **_sent(
                to, subject, cc, bcc, in_reply_to_message_id, given.files, joined, send_as_email
            ),
        }
        shown = await _shown(account, composed)
        action = (
            f"replace the message of the draft {id} of account {account} with this message"
            f"{_keeping(joined, given)}; nothing is sent"
        )
        lost = [
            *_lost(stored, given),
            *_another_subject(joined, given),
            *_another_sender(kept, given, shown),
        ]
        preview = _compose_preview(
            DRAFTS_UPDATE,
            action,
            composed,
            given,
            shown.address,
            empty_subject="The subject stays empty, so the draft is stored without one.",
            read_first=[DRAFTS_GET],
            lost=lost,
        )
        oldest = _oldest(draft_read_at, composed.read_at, composed.sender_at, shown.read_at)
        return Result[DraftOutcome](
            data=preview, meta=_meta(account, DRAFTS_UPDATE, sent, retrieved_at=oldest)
        )
    confirmed_kept: Kept | None = None
    kept_at: datetime | None = None
    if given.original_id is None:
        confirmed_kept, kept_at = await _read_kept(account, id)
    composed = await _compose(
        account, given, confirmed_kept, read_first=[] if confirmed_kept is None else [KEPT_READ]
    )
    sent = {
        "id": id,
        **_sent(
            to,
            subject,
            cc,
            bcc,
            in_reply_to_message_id,
            given.files,
            composed.joined,
            send_as_email,
        ),
    }
    changed = await api.drafts_update(
        client_for(account), id, raw=encode_raw(composed.message), thread_id=sent["threadId"]
    )
    oldest = _oldest(kept_at, composed.read_at, composed.sender_at)
    return Result[DraftOutcome](
        data=changed, meta=_meta(account, DRAFTS_UPDATE, sent, retrieved_at=oldest)
    )


update_draft = sync(update_draft_async)


async def send_draft_async(account: str, id: str, *, confirm: bool = False) -> Result[SendOutcome]:
    """Send a stored draft of an account to its To, Cc and Bcc recipients, as it stands.

    Gmail sends the draft's message from the From that it holds, the account's address where
    it holds none, keeps it in its Sent label and removes the draft; a message sent cannot be
    called back. Without ``confirm=true`` nothing is sent: the answer is a preview
    (``performed`` false) with the draft's From, To, Cc, Bcc, Subject, In-Reply-To and
    References, its body's first 10 lines, whether it has a plain text and an HTML part, and
    its attachments; call again with ``confirm=true``. 100 quota units. The preview reads the
    draft first, as ``google_mail_get_draft`` does, 60 units, and refuses an id that names no
    draft: it sends 1 request in 4 attempts, retries counted, and the confirmed call 1; the
    preview's ``reads`` names that read. If the confirmed call fails,
    ``google_mail_search_messages`` on the read server with ``q="in:sent"`` shows whether it
    was applied.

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
        # The lines are the sender's plain text alone: a draft of HTML alone has none, as
        # get_draft's text_from says, and the preview names its HTML part (ADR-0002,
        # decision 3 (c)).
        plain = draft.message.text if draft.message.text_from == "text/plain" else None
        lines = (plain or "").splitlines()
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
            has_text=plain is not None,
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
    labels such as ``STARRED``, ``UNREAD`` or ``INBOX`` and the user's own (``Label_1``).
    The answer is the message with the labels it carries afterwards. Without
    ``confirm=true`` nothing changes: the answer is a preview (``performed`` false) with
    the message and the labels; call again with ``confirm=true``. 5 quota units. The
    preview reads the message first, as ``google_mail_search_messages`` shows one, 20
    units, and refuses an id that names no message, then the labels, as
    ``google_mail_list_labels`` does, 1 unit, and refuses a label id that no label has: it
    sends 2 requests in 8 attempts, retries counted, and the confirmed call 1; the
    preview's ``reads`` names both. If the confirmed call fails,
    ``google_mail_get_message`` on the read server, by the message's ``label_ids``, shows
    whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The message's ``id``, e.g. ``"19a0b0c0d0e0f001"``, from
            ``google_mail_search_messages`` or ``google_mail_list_messages``.
        add_label_ids: Label ids to add, at most 100, e.g. ``["STARRED"]`` or
            ``["Label_1"]``; this or ``remove_label_ids`` names one label at least.
        remove_label_ids: Label ids to remove, at most 100, e.g. ``["UNREAD"]``;
            ``["TRASH"]`` takes a message out of the trash, as
            ``google_mail_untrash_message`` does.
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
        row, read_at = await _read_row(account, id)
        labels, labels_at = await _read_labels(account)
        held = {label.id for label in labels}
        for name, ids in (("add_label_ids", add), ("remove_label_ids", remove)):
            lacking = next((each for each in ids if each not in held), None)
            if lacking is not None:
                raise refused_after(
                    f"{name} holds {lacking}, which no label of account {account} has; "
                    "list_labels (over MCP, the tool google_mail_list_labels) lists the "
                    "label ids",
                    "The message and the mailbox's labels were read, a messages.get of 20 "
                    "quota units and a labels.list of 1, and nothing was changed.",
                )
        preview = ActionPreview(
            endpoint=MESSAGES_MODIFY,
            action=f"{_change(add, remove)} the message {id} of account {account}",
            id=id,
            reads=[MESSAGES_GET, LABELS_LIST],
            message=row,
            add_label_ids=add,
            remove_label_ids=remove,
        )
        oldest = _oldest(read_at, labels_at)
        return Result[ChangeOutcome](
            data=preview, meta=_meta(account, MESSAGES_MODIFY, sent, retrieved_at=oldest)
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
    them; ``google_mail_untrash_message`` takes it out again. Without ``confirm=true``
    nothing moves: the answer is a preview (``performed`` false) with the message, its
    sender, subject and labels; call again with ``confirm=true`` to trash it. 20 quota
    units. The preview reads the message first, as ``google_mail_search_messages`` shows
    one, 20 units, and refuses an id that names no message: it sends 1 request in 4
    attempts, retries counted, and the confirmed call 1; the preview's ``reads`` names that
    read. If the confirmed call fails, ``google_mail_get_message`` on the read server, by the
    message's ``label_ids``, shows whether it was applied.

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
        row, read_at = await _read_row(account, id)
        preview = ActionPreview(
            endpoint=MESSAGES_TRASH,
            action=f"move the message {id} of account {account} to the trash",
            id=id,
            reads=[MESSAGES_GET],
            message=row,
        )
        return Result[ChangeOutcome](
            data=preview, meta=_meta(account, MESSAGES_TRASH, sent, retrieved_at=read_at)
        )
    answer = await api.messages_trash(client, id)
    return Result[ChangeOutcome](
        data=answer, meta=_meta(account, MESSAGES_TRASH, sent, retrieved_at=None)
    )


trash_message = sync(trash_message_async)


async def untrash_message_async(
    account: str, id: str, *, confirm: bool = False
) -> Result[ChangeOutcome]:
    """Take one message of an account's mailbox out of the trash, undoing a trash.

    The answer is the message with the labels it carries afterwards, ``TRASH`` no longer
    among them; Gmail puts back no label that the trash took, ``INBOX`` among them, which
    ``google_mail_modify_message`` adds again. Without ``confirm=true`` nothing moves: the
    answer is a preview (``performed`` false) with the message, its sender, subject and
    labels; call again with ``confirm=true`` to restore it. 5 quota units. The preview reads
    the message first, as ``google_mail_search_messages`` shows one, 20 units, and refuses an
    id that names no message: it sends 1 request in 4 attempts, retries counted, and the
    confirmed call 1; the preview's ``reads`` names that read. If the confirmed call fails,
    ``google_mail_get_message`` on the read server, by the message's ``label_ids``, shows
    whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The message's ``id``, e.g. ``"19a0b0c0d0e0f001"``, from
            ``google_mail_search_messages`` with ``include_spam_trash=true``, which finds a
            message in the trash.
        confirm: ``true`` restores the message; ``false`` (the default) only previews it.
    """
    _check_id("id", id, MESSAGE_ID)
    client = client_for(account)
    sent = {"id": id}
    if confirm is not True:
        row, read_at = await _read_row(account, id)
        preview = ActionPreview(
            endpoint=MESSAGES_UNTRASH,
            action=f"take the message {id} of account {account} out of the trash",
            id=id,
            reads=[MESSAGES_GET],
            message=row,
        )
        return Result[ChangeOutcome](
            data=preview, meta=_meta(account, MESSAGES_UNTRASH, sent, retrieved_at=read_at)
        )
    answer = await api.messages_untrash(client, id)
    return Result[ChangeOutcome](
        data=answer, meta=_meta(account, MESSAGES_UNTRASH, sent, retrieved_at=None)
    )


untrash_message = sync(untrash_message_async)


def _label_fields(
    name: object, message_list_visibility: object, label_list_visibility: object, color: object
) -> LabelFields:
    """A label's fields that a call gives, checked in this order before any request.

    ``None`` is a field not given. A visibility is one of upstream's values, and a colour holds
    both of its hex strings, which the discovery document's ``LabelColor`` requires "in order
    to set the color of a label"; which hex strings Gmail's palette takes is Gmail's to answer.
    """
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise refused(f"name is the label's display name, e.g. 'Invoices', not {name!r}")
    visibilities: dict[str, str] = {}
    kinds: tuple[tuple[str, object, type[StrEnum]], ...] = (
        ("message_list_visibility", message_list_visibility, MessageListVisibility),
        ("label_list_visibility", label_list_visibility, LabelListVisibility),
    )
    for key, value, kind in kinds:
        allowed = [member.value for member in kind]
        if value is None:
            continue
        if not isinstance(value, str) or value not in allowed:
            raise refused(f"{key} is one of {', '.join(allowed)}, not {value!r}")
        visibilities[key] = value
    colors: LabelColor | None = None
    if color is not None:
        example = "e.g. {'textColor': '#ffffff', 'backgroundColor': '#16a766'}"
        try:
            colors = LabelColor.model_validate(color)
        except ValidationError:
            colors = None
        if colors is None or colors.text_color is None or colors.background_color is None:
            raise refused(f"color takes both textColor and backgroundColor, {example}")
    return LabelFields.model_validate({"name": name, **visibilities, "color": colors})


def _label_body(fields: LabelFields) -> dict[str, Any]:
    """What a call sends of ``fields``: each field given, under upstream's names."""
    return {key: value for key, value in fields.dump_upstream().items() if value is not None}


def _named(label: Label, id: str) -> str:
    """``the label "<name>" (<id>)``, how an action names the label that the preview read."""
    return f'the label "{label.name}" ({id})'


async def create_label_async(
    account: str,
    *,
    name: str,
    message_list_visibility: MessageListVisibility | None = None,
    label_list_visibility: LabelListVisibility | None = None,
    color: LabelColor | None = None,
    confirm: bool = False,
) -> Result[LabelOutcome]:
    """Make a new label in an account's mailbox, for ``google_mail_modify_message`` to apply.

    Gmail gives the label its ``id``, e.g. ``Label_12``, which the answer carries and
    ``add_label_ids`` of ``google_mail_modify_message`` takes. Without ``confirm=true``
    nothing is made: the answer is a preview (``performed`` false) of the fields the call
    would send; call again with ``confirm=true``. 5 quota units. The preview sends no
    request, and its ``reads`` is empty. If the confirmed call fails,
    ``google_mail_list_labels`` on the read server, by the label's ``name``, shows whether it
    was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        name: The label's display name, e.g. ``"Invoices"``.
        message_list_visibility: Whether Gmail's web interface shows the label in its list of
            messages: ``show`` or ``hide``; omitted, it is not sent.
        label_list_visibility: Whether Gmail's web interface shows the label in its list of
            labels: ``labelShow``, ``labelShowIfUnread`` or ``labelHide``; omitted, it is not
            sent.
        color: The label's colours, both hex strings from Gmail's palette, e.g.
            ``{"textColor": "#ffffff", "backgroundColor": "#16a766"}``; omitted, none.
        confirm: ``true`` makes the label; ``false`` (the default) only previews it.
    """
    if name is None:
        raise refused("name is the label's display name, e.g. 'Invoices', not None")
    fields = _label_fields(name, message_list_visibility, label_list_visibility, color)
    body = _label_body(fields)
    client = client_for(account)
    if confirm is not True:
        preview = LabelPreview(
            endpoint=LABELS_CREATE,
            action=f'make the label "{name}" in the mailbox of account {account}',
            reads=[],
            id=None,
            label=None,
            fields=fields,
        )
        return Result[LabelOutcome](
            data=preview, meta=_meta(account, LABELS_CREATE, body, retrieved_at=None)
        )
    made = await api.labels_create(client, label=body)
    return Result[LabelOutcome](
        data=made, meta=_meta(account, LABELS_CREATE, body, retrieved_at=None)
    )


create_label = sync(create_label_async)


async def update_label_async(
    account: str,
    id: str,
    *,
    name: str | None = None,
    message_list_visibility: MessageListVisibility | None = None,
    label_list_visibility: LabelListVisibility | None = None,
    color: LabelColor | None = None,
    confirm: bool = False,
) -> Result[LabelOutcome]:
    """Change a label of an account's mailbox: its name, where it is shown or its colours.

    Only what is given changes; the label keeps its ``id``, its other fields and the messages
    that carry it (``labels.patch``). A system label, such as ``INBOX``, cannot be changed.
    Without ``confirm=true`` nothing changes: the answer is a preview (``performed`` false)
    with the label as it stands and the fields the call would send; call again with
    ``confirm=true``. 5 quota units, those of ``labels.update``, the same change, since the
    quota page names none for ``labels.patch``. The preview reads the label first, as
    ``google_mail_get_label`` does, 1 unit, and refuses an id that names no label: it sends 1
    request in 4 attempts, retries counted, and the confirmed call 1; the preview's ``reads``
    names that read. If the confirmed call fails, ``google_mail_get_label`` on the read
    server, by the label's ``id``, shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The label's ``id``, e.g. ``"Label_1"``, as ``google_mail_list_labels`` on the
            read server lists it; not its name.
        name: The label's new display name, e.g. ``"Invoices paid"``; omitted, it stays.
        message_list_visibility: ``show`` or ``hide``, whether Gmail's web interface shows
            the label in its list of messages; omitted, it stays.
        label_list_visibility: ``labelShow``, ``labelShowIfUnread`` or ``labelHide``,
            whether it shows the label in its list of labels; omitted, it stays.
        color: The label's new colours, both hex strings from Gmail's palette, e.g.
            ``{"textColor": "#ffffff", "backgroundColor": "#16a766"}``; omitted, they stay.
        confirm: ``true`` changes the label; ``false`` (the default) only previews it.
    """
    _check_id("id", id, LABEL_ID)
    fields = _label_fields(name, message_list_visibility, label_list_visibility, color)
    body = _label_body(fields)
    if not body:
        raise refused(
            "name, message_list_visibility, label_list_visibility and color are all omitted; "
            "name one change at least, e.g. name='Invoices paid'"
        )
    client = client_for(account)
    sent = {"id": id, **body}
    if confirm is not True:
        label, read_at = await _read_label(account, id)
        preview = LabelPreview(
            endpoint=LABELS_PATCH,
            action=(
                f"change {', '.join(body)} of {_named(label, id)} of account {account}; "
                "the label keeps every other field"
            ),
            reads=[LABELS_GET],
            id=id,
            label=label,
            fields=fields,
        )
        return Result[LabelOutcome](
            data=preview, meta=_meta(account, LABELS_PATCH, sent, retrieved_at=read_at)
        )
    changed = await api.labels_patch(client, id, label=body)
    return Result[LabelOutcome](
        data=changed, meta=_meta(account, LABELS_PATCH, sent, retrieved_at=None)
    )


update_label = sync(update_label_async)


async def delete_label_async(
    account: str, id: str, *, confirm: bool = False
) -> Result[LabelDeleteOutcome]:
    """Delete a label of an account's mailbox immediately and permanently.

    Gmail removes the label from every message and thread that carries it
    (``labels.delete``). A system label, such as ``INBOX``, cannot be deleted. Without
    ``confirm=true`` nothing is deleted: the answer is a preview (``performed`` false) with
    the label as it stands, its name and how many messages carry it; call again with
    ``confirm=true``. 5 quota units. The preview reads the label first, as
    ``google_mail_get_label`` does, 1 unit, and refuses an id that names no label: it sends 1
    request in 4 attempts, retries counted, and the confirmed call 1; the preview's ``reads``
    names that read. If the confirmed call fails, ``google_mail_get_label`` on the read
    server, by the label's ``id``, shows whether it was applied.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` on the read server lists them.
        id: The label's ``id``, e.g. ``"Label_1"``, as ``google_mail_list_labels`` on the
            read server lists it; not its name.
        confirm: ``true`` deletes the label; ``false`` (the default) only previews it.
    """
    _check_id("id", id, LABEL_ID)
    client = client_for(account)
    sent = {"id": id}
    if confirm is not True:
        label, read_at = await _read_label(account, id)
        preview = LabelPreview(
            endpoint=LABELS_DELETE,
            action=(
                f"delete {_named(label, id)} of account {account} immediately and permanently, "
                "and remove it from every message and thread that carries it"
            ),
            reads=[LABELS_GET],
            id=id,
            label=label,
            fields=None,
        )
        return Result[LabelDeleteOutcome](
            data=preview, meta=_meta(account, LABELS_DELETE, sent, retrieved_at=read_at)
        )
    await api.labels_delete(client, id)
    return Result[LabelDeleteOutcome](
        data=LabelDeleted(id=id), meta=_meta(account, LABELS_DELETE, sent, retrieved_at=None)
    )


delete_label = sync(delete_label_async)
