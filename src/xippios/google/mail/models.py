"""Pydantic models mirroring Gmail's payloads, one ``UpstreamModel`` per object.

Conventions §3 and ``/add-endpoint`` give the rules. Fields are named as upstream names
them in snake_case; where upstream spells a field differently (``emailAddress``),
``Field(validation_alias=...)`` accepts that spelling on input, never ``alias=``, which the
adapters would serialise, so results serialise under the snake_case names in Python, over
MCP and over HTTP alike. Types follow the schemas of ``docs/upstream/discovery.json``: an
``integer`` is an ``int``; a ``uint64`` id that upstream sends as a JSON string,
``historyId``, stays the string it is; ``internalDate``, a timestamp upstream sends as
a string of epoch milliseconds, is parsed to an aware UTC ``datetime``
(``EpochMillis``), since conventions §3 types dates and times. A documented value set is
a ``StrEnum`` written here (``LabelType``), since the package packages no list, and
``tests/test_tasks.py`` holds each against the document (sdk-core ADR-0061, decision 12). A
field the schema has and an answer may leave out is ``None`` by default, a list ``[]``.

Three kinds of model live here. The models of the endpoint wrappers are faithful
(sdk-core ADR-0028): ``Label``, ``ListLabelsResponse``, ``MessageRef``, ``ListMessagesResponse``,
``MessagePartHeader``, ``MessagePartBody``, ``MessagePart``, ``Message`` and ``Thread``,
the MIME tree of a message whole under ``Message.payload``; ``Draft``, the answer of
``drafts.get``, ``drafts.create`` and ``drafts.update``, and ``ListDraftsResponse``;
``ModifyMessageRequest``, the body ``messages.modify`` takes, and ``LabelFields``, the
fields of a ``Label`` that ``labels.create`` and ``labels.patch`` take; ``SendAs`` with its
``SmtpMsa``, which leaves out the two fields that no answer fills, and ``ListSendAsResponse``,
the answer of ``settings.sendAs.list``. The models the read tasks
return beside them are projections: ``DecodedMessage`` with its ``Attachment`` items, the
decoded view of sdk-core ADR-0025 that ``_decode.decode_message`` builds from a ``Message``
by the parts' MIME roles (conventions §3), ``DecodedDraft``, a draft's id beside its
message's decoded view, and ``SearchPage``, a page of ``SearchRow`` items, each a message's
five metadata headers beside its ids, labels, time, size and snippet, with the list's cursor
and estimate; ``AttachmentContent``, one attachment's content as ``get_attachment`` reads it
from a ``MessagePartBody``. The write tasks (``tasks_write``) take ``OutgoingAttachment``
items, the files a composed message carries, and return upstream's answer when confirmed and,
without ``confirm``, a preview of the package's own: ``ComposePreview`` for a message to
send, store as a draft or put in a draft's place, or a stored draft to send, each attachment
named by an ``AttachedFile``, ``ActionPreview`` for a draft to delete or a message to change
or trash, and ``LabelPreview`` for a label to make, change or delete; a draft's deletion and a
label's, which upstream answers without a body, are acknowledged by ``DraftDeleted`` and
``LabelDeleted``.
"""

import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BeforeValidator, ConfigDict, Field
from xippios.core import UpstreamModel

__all__ = [
    "ActionPreview",
    "AttachedFile",
    "Attachment",
    "AttachmentContent",
    "AttachmentForm",
    "ComposePreview",
    "DecodedDraft",
    "DecodedMessage",
    "Draft",
    "DraftDeleted",
    "EpochMillis",
    "Label",
    "LabelColor",
    "LabelDeleted",
    "LabelFields",
    "LabelListVisibility",
    "LabelPreview",
    "LabelType",
    "ListDraftsResponse",
    "ListLabelsResponse",
    "ListMessagesResponse",
    "ListSendAsResponse",
    "Message",
    "MessageListVisibility",
    "MessagePart",
    "MessagePartBody",
    "MessagePartHeader",
    "MessageRef",
    "ModifyMessageRequest",
    "OutgoingAttachment",
    "Profile",
    "SearchPage",
    "SearchRow",
    "SecurityMode",
    "SendAs",
    "SmtpMsa",
    "TextFrom",
    "Thread",
    "VerificationStatus",
]


class Profile(UpstreamModel):
    """``schemas.Profile``: "Profile for a Gmail user." (``users.getProfile``).

    Attributes:
        email_address: ``emailAddress``, "The user's email address."
        messages_total: ``messagesTotal``, "The total number of messages in the mailbox."
        threads_total: ``threadsTotal``, "The total number of threads in the mailbox."
        history_id: ``historyId``, "The ID of the mailbox's current history record.", a
            ``uint64`` upstream sends as a string, kept as sent.
    """

    email_address: str = Field(validation_alias="emailAddress")
    messages_total: int = Field(validation_alias="messagesTotal")
    threads_total: int = Field(validation_alias="threadsTotal")
    history_id: str = Field(validation_alias="historyId")


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


_INTEGER = re.compile(r"-?[0-9]+")
"""An integer as text: ASCII digits, an optional leading minus and nothing else."""


def _from_epoch_millis(value: object) -> datetime:
    """``"1793267674000"`` → ``2026-10-29 09:54:34+00:00``; an aware ``datetime`` as it is.

    The milliseconds are added to the epoch as an integer, so none is lost to a float.
    Every other shape is refused with a ``ValueError`` that names the shape, never the
    value, which pydantic and core's ``parse`` turn into a ``ValidationError``: text that
    is not an integer (``"+123"``, ``"1793267674.5"``, ISO text), a ``float``, a ``bool``,
    a ``datetime`` without a zone, and a count of milliseconds outside the years 1 to
    9999 (Python's ``OverflowError``, which would otherwise escape pydantic bare).
    """
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError("a datetime without a zone; an aware datetime is taken as it is")
        return value
    if isinstance(value, str) and _INTEGER.fullmatch(value):
        millis = int(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        millis = value
    else:
        shape = "text that is not an integer" if isinstance(value, str) else type(value).__name__
        raise ValueError(f"epoch milliseconds are an integer, as text or an int, not {shape}")
    try:
        return _EPOCH + timedelta(milliseconds=millis)
    except OverflowError:
        raise ValueError("epoch milliseconds outside the years 1 to 9999") from None


EpochMillis = Annotated[AwareDatetime, BeforeValidator(_from_epoch_millis)]
"""A time upstream sends as a string of milliseconds since the epoch, as an aware UTC
``datetime`` (``internalDate``, format ``int64``). It takes an integer as text (an
optional leading minus, then ASCII digits) or as an ``int``, and an aware ``datetime``,
which it keeps as it is; anything else, naive datetimes and other numeric text included,
is refused as a ``ValidationError``."""


class LabelType(StrEnum):
    """``Label.type``: "The owner type for the label." (``schemas.Label``)."""

    SYSTEM = "system"
    """Labels created by Gmail."""
    USER = "user"
    """Custom labels created by the user or application."""


class LabelListVisibility(StrEnum):
    """``Label.labelListVisibility``: the label's visibility in the web interface's label list."""

    LABEL_SHOW = "labelShow"
    """Show the label in the label list."""
    LABEL_SHOW_IF_UNREAD = "labelShowIfUnread"
    """Show the label if there are any unread messages with that label."""
    LABEL_HIDE = "labelHide"
    """Do not show the label in the label list."""


class MessageListVisibility(StrEnum):
    """``Label.messageListVisibility``: the visibility of messages with this label."""

    SHOW = "show"
    """Show the label in the message list."""
    HIDE = "hide"
    """Do not show the label in the message list."""


class LabelColor(UpstreamModel):
    """``schemas.LabelColor``: a user label's colours, each a hex string ``#RRGGBB``.

    Attributes:
        text_color: ``textColor``, "The text color of the label, represented as hex string."
        background_color: ``backgroundColor``, "The background color represented as hex
            string #RRGGBB (ex #000000)."
    """

    text_color: str | None = Field(default=None, validation_alias="textColor")
    background_color: str | None = Field(default=None, validation_alias="backgroundColor")


class Label(UpstreamModel):
    """``schemas.Label``, a label of the mailbox: ``labels.list``'s items, ``labels.get``'s answer.

    The answer of ``labels.create`` and ``labels.patch`` too. "Labels are used to categorize
    messages and threads within the user's mailbox."
    ``labels.list`` sends "only ... an ``id``, ``name``, ``messageListVisibility``,
    ``labelListVisibility``, and ``type``" of each label (``ListLabelsResponse``); the
    counts and the colour are ``labels.get``'s and stay ``None`` in a list.

    Attributes:
        id: "The immutable ID of the label.", e.g. ``INBOX`` or ``Label_1``; what
            ``labelIds`` takes.
        name: "The display name of the label."
        type: "The owner type for the label.": ``system`` or ``user``.
        message_list_visibility: ``messageListVisibility``: ``show`` or ``hide``.
        label_list_visibility: ``labelListVisibility``: ``labelShow``,
            ``labelShowIfUnread`` or ``labelHide``.
        messages_total: ``messagesTotal``, "The total number of messages with the label."
        messages_unread: ``messagesUnread``, "The number of unread messages with the label."
        threads_total: ``threadsTotal``, "The total number of threads with the label."
        threads_unread: ``threadsUnread``, "The number of unread threads with the label."
        color: "The color to assign to the label.", user labels only.
    """

    id: str
    name: str
    type: LabelType | None = None
    message_list_visibility: MessageListVisibility | None = Field(
        default=None, validation_alias="messageListVisibility"
    )
    label_list_visibility: LabelListVisibility | None = Field(
        default=None, validation_alias="labelListVisibility"
    )
    messages_total: int | None = Field(default=None, validation_alias="messagesTotal")
    messages_unread: int | None = Field(default=None, validation_alias="messagesUnread")
    threads_total: int | None = Field(default=None, validation_alias="threadsTotal")
    threads_unread: int | None = Field(default=None, validation_alias="threadsUnread")
    color: LabelColor | None = None


class LabelFields(UpstreamModel):
    """The fields of a ``schemas.Label`` that ``labels.create`` sends and ``labels.patch`` changes.

    ``dump_upstream`` gives them under upstream's names, a field left ``None`` left out by the
    caller. ``labels.create`` takes ``name`` and, at upstream's defaults where they are left
    out, the two visibilities; ``labels.patch`` changes the fields it is given and keeps the
    rest.

    Attributes:
        name: "The display name of the label.", e.g. ``Invoices`` or ``Invoices/Paid``.
        message_list_visibility: ``messageListVisibility``: ``show`` or ``hide``.
        label_list_visibility: ``labelListVisibility``: ``labelShow``,
            ``labelShowIfUnread`` or ``labelHide``.
        color: "The color to assign to the label.", its ``textColor`` and
            ``backgroundColor`` each from Gmail's palette.
    """

    name: str | None = None
    message_list_visibility: MessageListVisibility | None = Field(
        default=None, validation_alias="messageListVisibility"
    )
    label_list_visibility: LabelListVisibility | None = Field(
        default=None, validation_alias="labelListVisibility"
    )
    color: LabelColor | None = None


class ListLabelsResponse(UpstreamModel):
    """``schemas.ListLabelsResponse``, the answer of ``users.labels.list``.

    Attributes:
        labels: "List of labels."
    """

    labels: list[Label] = Field(default_factory=list)


class VerificationStatus(StrEnum):
    """``SendAs.verificationStatus``: whether a custom address is verified for sending as."""

    VERIFICATION_STATUS_UNSPECIFIED = "verificationStatusUnspecified"
    """Unspecified verification status."""
    ACCEPTED = "accepted"
    """The address is ready to use as a send-as alias."""
    PENDING = "pending"
    """The address is awaiting verification by the owner."""


class SecurityMode(StrEnum):
    """``SmtpMsa.securityMode``: how the connection to the SMTP service is secured."""

    SECURITY_MODE_UNSPECIFIED = "securityModeUnspecified"
    """Unspecified security mode."""
    NONE = "none"
    """Communication with the remote SMTP service is unsecured. Requires port 25."""
    SSL = "ssl"
    """Communication with the remote SMTP service is secured using SSL."""
    STARTTLS = "starttls"
    """Communication with the remote SMTP service is secured using STARTTLS."""


class SmtpMsa(UpstreamModel):
    """``schemas.SmtpMsa``, the SMTP service that relays a custom address's mail.

    "Configuration for communication with an SMTP service."

    The schema's ``username`` and ``password`` are left out: each is "a write-only field ...
    never populated in responses", so no answer fills them (sdk-core conventions §3).

    Attributes:
        host: "The hostname of the SMTP service.", e.g. ``smtp.example.org``.
        port: "The port of the SMTP service.", e.g. ``587``.
        security_mode: ``securityMode``: ``none``, ``ssl`` or ``starttls``.
    """

    host: str | None = None
    port: int | None = None
    security_mode: SecurityMode | None = Field(default=None, validation_alias="securityMode")


class SendAs(UpstreamModel):
    """``schemas.SendAs``, one address the mailbox sends as: its primary or a custom alias.

    "Send-as aliases correspond to the "Send Mail As" feature in the web interface."
    ``settings.sendAs.list`` answers the primary address and every custom "from" alias.

    Attributes:
        send_as_email: ``sendAsEmail``, "The email address that appears in the "From:"
            header for mail sent using this alias."
        display_name: ``displayName``, "A name that appears in the "From:" header"; for a
            custom address, empty means that Gmail writes the primary address's name.
        reply_to_address: ``replyToAddress``, the "Reply-To:" address of mail sent with the
            alias; empty, none.
        is_primary: ``isPrimary``, "the primary address used to login to the account";
            every account has exactly one.
        is_default: ``isDefault``, the address chosen as "From:" for a new message; every
            account has exactly one.
        verification_status: ``verificationStatus``, a custom address's: ``accepted``, "ready
            to use as a send-as alias", or ``pending``.
        treat_as_alias: ``treatAsAlias``, whether Gmail treats a custom address as an alias
            of the primary address.
        signature: "An optional HTML signature that is included in messages composed with
            this alias in the Gmail web UI. This signature is added to new emails only."
        smtp_msa: ``smtpMsa``, the SMTP service that relays a custom address's mail; ``None``
            where Gmail sends it itself.
    """

    send_as_email: str = Field(validation_alias="sendAsEmail")
    display_name: str | None = Field(default=None, validation_alias="displayName")
    reply_to_address: str | None = Field(default=None, validation_alias="replyToAddress")
    is_primary: bool | None = Field(default=None, validation_alias="isPrimary")
    is_default: bool | None = Field(default=None, validation_alias="isDefault")
    verification_status: VerificationStatus | None = Field(
        default=None, validation_alias="verificationStatus"
    )
    treat_as_alias: bool | None = Field(default=None, validation_alias="treatAsAlias")
    signature: str | None = None
    smtp_msa: SmtpMsa | None = Field(default=None, validation_alias="smtpMsa")


class ListSendAsResponse(UpstreamModel):
    """``schemas.ListSendAsResponse``, the answer of ``users.settings.sendAs.list``.

    Attributes:
        send_as: ``sendAs``, "List of send-as aliases."
    """

    send_as: list[SendAs] = Field(default_factory=list, validation_alias="sendAs")


class MessageRef(UpstreamModel):
    """A message of ``ListMessagesResponse.messages``: "only an ``id`` and a ``threadId``".

    The list's items are ``schemas.Message`` resources with those two fields sent;
    ``messages.get`` fetches the rest (``Message``).

    Attributes:
        id: "The immutable ID of the message."
        thread_id: ``threadId``, "The ID of the thread the message belongs to."
    """

    id: str
    thread_id: str = Field(validation_alias="threadId")


class ListMessagesResponse(UpstreamModel):
    """``schemas.ListMessagesResponse``, the answer of ``users.messages.list``.

    Attributes:
        messages: "List of messages.", ids only; upstream leaves the field out when
            nothing matches, which reads as ``[]``.
        next_page_token: ``nextPageToken``, "Token to retrieve the next page of results in
            the list."; ``None`` on the last page.
        result_size_estimate: ``resultSizeEstimate``, "Estimated total number of results.",
            upstream's estimate, not a count.
    """

    messages: list[MessageRef] = Field(default_factory=list)
    next_page_token: str | None = Field(default=None, validation_alias="nextPageToken")
    result_size_estimate: int | None = Field(default=None, validation_alias="resultSizeEstimate")


class MessagePartHeader(UpstreamModel):
    """``schemas.MessagePartHeader``, one header of a MIME part, as upstream gives it.

    Attributes:
        name: "The name of the header before the ``:`` separator. For example, ``To``."
        value: "The value of the header after the ``:`` separator."
    """

    name: str
    value: str


class MessagePartBody(UpstreamModel):
    """``schemas.MessagePartBody``, the body of a single MIME message part.

    Also the answer of ``users.messages.attachments.get``.

    Attributes:
        attachment_id: ``attachmentId``, "the ID of an external attachment that can be
            retrieved in a separate ``messages.attachments.get`` request"; ``None`` when
            the body is in ``data``.
        data: "The body data of a MIME message part as a base64url encoded string", kept
            encoded as sent; ``None`` for a container or a body held as an attachment.
        size: "Number of bytes for the message part data (encoding notwithstanding)."
    """

    attachment_id: str | None = Field(default=None, validation_alias="attachmentId")
    data: str | None = None
    size: int | None = None


class MessagePart(UpstreamModel):
    """``schemas.MessagePart``: "A single MIME message part.", its children in ``parts``.

    Attributes:
        part_id: ``partId``, "The immutable ID of the message part."; ``""`` for the
            top-level part, ``0``, ``0.1`` and so on below it.
        mime_type: ``mimeType``, "The MIME type of the message part.", e.g. ``text/plain``.
        filename: "The filename of the attachment. Only present if this message part
            represents an attachment."; upstream sends ``""`` for every other part.
        headers: "List of headers on this message part.", the RFC 2822 headers of the
            message on the top-level part.
        body: "The message part body for this part, which may be empty for container MIME
            message parts."
        parts: "The child MIME message parts of this part.", ``[]`` for a part that is no
            container (``multipart/*``).
    """

    part_id: str | None = Field(default=None, validation_alias="partId")
    mime_type: str | None = Field(default=None, validation_alias="mimeType")
    filename: str | None = None
    headers: list[MessagePartHeader] = Field(default_factory=list)
    body: MessagePartBody | None = None
    parts: list["MessagePart"] = Field(default_factory=list)


class Message(UpstreamModel):
    """``schemas.Message``: "An email message.", the answer of ``users.messages.get``.

    What upstream fills depends on ``format``: ``minimal`` the ids and labels,
    ``metadata`` the headers too, ``full`` the whole MIME tree with each part's body in
    ``payload``. ``messages.send``, ``messages.modify`` and ``messages.trash`` answer with
    a ``Message`` too, and so does a ``Draft``'s ``message``: the ids and the labels.
    ``raw``, the base64url text of the whole message, is not modelled: no wrapper of this
    package asks for ``format=raw``, and the two that send one (``messages_send``,
    ``drafts_create``) take it as a parameter. ``classificationLabelValues``, used for
    Google Workspace accounts only, is not modelled either.

    Attributes:
        id: "The immutable ID of the message."
        thread_id: ``threadId``, "The ID of the thread the message belongs to."
        label_ids: ``labelIds``, "List of IDs of labels applied to this message."
        snippet: "A short part of the message text."
        history_id: ``historyId``, "The ID of the last history record that modified this
            message.", a ``uint64`` sent as a string, kept as sent.
        internal_date: ``internalDate``, "The internal message creation timestamp (epoch
            ms), which determines ordering in the inbox.", an ``int64`` sent as a string
            of epoch milliseconds, parsed to an aware UTC ``datetime``.
        size_estimate: ``sizeEstimate``, "Estimated size in bytes of the message."
        payload: "The parsed email structure in the message parts."
    """

    id: str
    thread_id: str | None = Field(default=None, validation_alias="threadId")
    label_ids: list[str] = Field(default_factory=list, validation_alias="labelIds")
    snippet: str | None = None
    history_id: str | None = Field(default=None, validation_alias="historyId")
    internal_date: EpochMillis | None = Field(default=None, validation_alias="internalDate")
    size_estimate: int | None = Field(default=None, validation_alias="sizeEstimate")
    payload: MessagePart | None = None


class Thread(UpstreamModel):
    """``schemas.Thread``, a collection of messages representing a conversation.

    The answer of ``users.threads.get``, its messages in the format the call asked for.

    Attributes:
        id: "The unique ID of the thread."
        history_id: ``historyId``, "The ID of the last history record that modified this
            thread.", kept as the string sent.
        snippet: "A short part of the message text."
        messages: "The list of messages in the thread."
    """

    id: str
    history_id: str | None = Field(default=None, validation_alias="historyId")
    snippet: str | None = None
    messages: list[Message] = Field(default_factory=list)


class Draft(UpstreamModel):
    """``schemas.Draft``: "A draft email in the user's mailbox.".

    ``drafts.create`` and ``drafts.update`` take a ``Draft`` whose ``message`` carries the
    RFC 2822 text in ``raw`` and answer with the draft stored: its ``id`` and its
    ``message``, of which the answer sends the ids and labels (``id``, ``threadId``,
    ``labelIds`` with ``DRAFT``). ``drafts.get`` answers the message in the format asked
    for, the whole MIME tree with ``full``, and ``drafts.list`` each draft's ``id`` with its
    message's ``id`` and ``threadId`` alone.

    Attributes:
        id: "The immutable ID of the draft.", what ``drafts.get``, ``drafts.update``,
            ``drafts.send`` and ``drafts.delete`` take; not the id of its message.
        message: "The message content of the draft."
    """

    id: str
    message: Message | None = None


class ListDraftsResponse(UpstreamModel):
    """``schemas.ListDraftsResponse``, the answer of ``users.drafts.list``.

    Attributes:
        drafts: "List of drafts. Note that the ``Message`` property in each ``Draft``
            resource only contains an ``id`` and a ``threadId``."; upstream leaves the field
            out when nothing matches, which reads as ``[]``.
        next_page_token: ``nextPageToken``, "Token to retrieve the next page of results in
            the list."; ``None`` on the last page.
        result_size_estimate: ``resultSizeEstimate``, "Estimated total number of results.",
            upstream's estimate, not a count.
    """

    drafts: list[Draft] = Field(default_factory=list)
    next_page_token: str | None = Field(default=None, validation_alias="nextPageToken")
    result_size_estimate: int | None = Field(default=None, validation_alias="resultSizeEstimate")


class ModifyMessageRequest(UpstreamModel):
    """``schemas.ModifyMessageRequest``, the body of ``users.messages.modify``.

    ``addClassificationLabels`` and ``removeClassificationLabelIds``, Classification
    Label values of Google Workspace accounts, are not modelled: no task sends them.
    ``dump_upstream`` gives the body under upstream's names.

    Attributes:
        add_label_ids: ``addLabelIds``, "A list of IDs of labels to add to this message.
            You can add up to 100 labels with each update."
        remove_label_ids: ``removeLabelIds``, "A list IDs of labels to remove from this
            message. You can remove up to 100 labels with each update."
    """

    add_label_ids: list[str] = Field(default_factory=list, validation_alias="addLabelIds")
    remove_label_ids: list[str] = Field(default_factory=list, validation_alias="removeLabelIds")


class AttachedFile(UpstreamModel):
    """A file a message carries, as a ``ComposePreview`` names it: never its content.

    Attributes:
        filename: The file's name, e.g. ``invoice.pdf``; ``None`` for a stored part that
            Gmail lists without one.
        mime_type: Its media type, e.g. ``application/pdf``.
        size: Its size in bytes: the decoded content's for a file given to a composing task,
            Gmail's ``body.size`` for a stored draft's.
    """

    filename: str | None
    mime_type: str | None
    size: int | None


class ComposePreview(UpstreamModel):
    """What ``create_draft``, ``send_message``, ``update_draft`` or ``send_draft`` would send.

    Returned while ``confirm`` is false; nothing was sent or stored. For the three tasks that
    compose, the headers are those of the message the task built (``_compose``), as the
    standard library renders them, decoded: a header with characters outside ASCII goes out
    RFC 2047 encoded. For ``send_draft`` they are those of the draft's message as Gmail
    stores it, read with ``drafts.get``, and the lines those of its plain-text part, as
    ``get_draft`` decodes it, none for a draft of HTML alone, whose ``text`` ``get_draft``
    takes from its HTML part. ``From`` is among them where the message sets it: a chosen
    sender's, ``send_as_email``, built from its row of the send-as list, or the one that
    ``update_draft`` keeps of its draft, and for ``send_draft`` the stored draft's; else Gmail
    sets it from the account, whose address the preview reads and shows in ``from_``
    (https://github.com/xippios/sdk-google-mail/issues/179). An HTML part is named, not
    shown, and each attachment by its name, type and size, never its content. What the
    confirmed call would lose or leave empty stands in ``warnings``, one sentence each
    (https://github.com/xippios/sdk-google-mail/issues/119,
    https://github.com/xippios/sdk-google-mail/issues/131).

    Attributes:
        performed: ``False``: nothing was sent. The tag that tells a preview from
            upstream's answer, which a confirmed call returns.
        endpoint: The operation the confirmed call sends, ``gmail.users.drafts.create``,
            ``gmail.users.messages.send``, ``gmail.users.drafts.update`` or
            ``gmail.users.drafts.send``.
        action: What the confirmed call does, in one sentence.
        reads: The operations the preview read, in the order it read them (sdk-core
            ADR-0050): ``gmail.users.drafts.get`` for a stored draft, which
            ``update_draft`` replaces and ``send_draft`` sends, ``gmail.users.messages.get``
            for a reply, whose headers and thread are the original's, and
            ``gmail.users.getProfile`` for a message that ``create_draft``, ``update_draft``
            or ``send_message`` composes, whose sender it shows, or in its place
            ``gmail.users.settings.sendAs.list`` where the call names ``send_as_email``.
        from_: The address the message goes out from, for the three tasks that compose:
            ``send_as_email``'s, as its row of the send-as list names it; for ``update_draft``
            without it, the address of the From that it keeps of the draft, where that From
            names one address; else the account's own, read as ``get_profile`` reads it,
            which Gmail sets as From.
            ``None`` for ``send_draft``, which shows the draft's From among ``headers``, as
            Gmail stores it. An answer names it ``from_``, as Python does, for the reason
            ``SearchRow.from_`` gives.
        thread_id: The ``threadId`` the confirmed call sends, the original's for a
            reply; for ``update_draft`` without an original the draft's own where the draft
            answers a message, which the update keeps; for ``send_draft`` the draft's
            message's, as Gmail stores it; ``None`` for a new conversation.
        headers: The message's From, To, Cc, Bcc, Subject, In-Reply-To and References,
            each only when set, in that order; for ``update_draft`` without an original the
            From, Subject, In-Reply-To and References that it keeps of the draft among them.
        body_lines: The plain text's first lines, ``PREVIEW_LINES`` (10) at most; ``[]``
            for a message without a plain-text part.
        body_line_count: How many lines the plain text has, so a cut preview says so.
        has_text: Whether the message carries a plain-text part; ``False`` for a stored
            draft of HTML alone, whose lines the preview cannot show.
        has_html: Whether the message carries an HTML part, which the preview does not show:
            the composing tasks' ``html``, or a stored draft's.
        attachments: Each file the message carries, its name, media type and size, in the
            message's order; ``[]`` for none.
        warnings: What the confirmed call would lose, one sentence each, ``[]`` where it
            loses nothing: for ``update_draft`` each file of the draft that the call does not
            give again, named as ``attachments`` names a file, the draft's HTML part where
            the call gives no ``html``, the count of the draft's Cc and of its Bcc recipients
            that the call gives in none of ``to``, ``cc`` and ``bcc``, never an address,
            the draft's conversation kept under another subject, and, for an update that
            names an original and no sender, a draft that went from another address than
            the account's, whose From the update does not keep; for the three tasks that
            compose a subject that stays empty. ``[]`` for ``send_draft``, which sends
            the draft as it stands.
    """

    performed: Literal[False] = False
    endpoint: str
    action: str
    reads: list[str]
    from_: str | None = None
    thread_id: str | None
    headers: list[MessagePartHeader]
    body_lines: list[str]
    body_line_count: int
    has_text: bool
    has_html: bool
    attachments: list[AttachedFile]
    warnings: list[str] = Field(default_factory=list)


class ActionPreview(UpstreamModel):
    """What a write task on a draft or a message would do; nothing was.

    ``delete_draft``'s, ``modify_message``'s, ``trash_message``'s or ``untrash_message``'s.
    Returned while ``confirm`` is false. The preview of ``delete_draft`` reads the draft,
    as ``get_draft`` does, and shows its message's headers; those of ``modify_message``,
    ``trash_message`` and ``untrash_message`` read the message, as ``search_messages`` reads
    one, and show it in ``message``.

    Attributes:
        performed: ``False``: nothing was changed. The tag that tells a preview from
            upstream's answer, which a confirmed call returns.
        endpoint: The operation the confirmed call sends, e.g.
            ``gmail.users.messages.trash``.
        action: What the confirmed call does, in one sentence.
        id: The draft's id (``delete_draft``) or the message's (the others).
        reads: The operations the preview read (sdk-core ADR-0050), in the order it read
            them: ``["gmail.users.drafts.get"]`` for ``delete_draft``,
            ``["gmail.users.messages.get"]`` for ``trash_message`` and ``untrash_message``, and
            ``["gmail.users.messages.get", "gmail.users.labels.list"]`` for
            ``modify_message``, which reads the mailbox's labels too.
        headers: The From, To, Cc, Bcc, Subject, In-Reply-To and References of a draft's
            message, each only when set, in that order and as Gmail gives them, for
            ``delete_draft``; ``[]`` for the others.
        message: The message as ``search_messages`` shows it, its sender, subject, date and
            the labels it carries now, for ``modify_message``, ``trash_message`` and
            ``untrash_message``; ``None`` for ``delete_draft``.
        add_label_ids: The label ids ``modify_message`` would add; ``[]`` otherwise.
        remove_label_ids: The label ids ``modify_message`` would remove; ``[]``
            otherwise.
    """

    performed: Literal[False] = False
    endpoint: str
    action: str
    id: str
    reads: list[str]
    headers: list[MessagePartHeader] = Field(default_factory=list)
    message: "SearchRow | None" = None
    add_label_ids: list[str] = Field(default_factory=list)
    remove_label_ids: list[str] = Field(default_factory=list)


class DraftDeleted(UpstreamModel):
    """``delete_draft``'s acknowledgement: upstream answers ``drafts.delete`` with no body.

    Attributes:
        performed: ``True``: upstream accepted the deletion.
        id: The id of the draft deleted, "immediately and permanently", not trashed.
    """

    performed: Literal[True] = True
    id: str


class LabelPreview(UpstreamModel):
    """What ``create_label``, ``update_label`` or ``delete_label`` would do; nothing was.

    Returned while ``confirm`` is false. The previews of ``update_label`` and ``delete_label``
    read the label first, as ``get_label`` does, and show it; that of ``create_label`` sends no
    request.

    Attributes:
        performed: ``False``: nothing was changed. The tag that tells a preview from
            upstream's answer, which a confirmed call returns.
        endpoint: The operation the confirmed call sends, ``gmail.users.labels.create``,
            ``gmail.users.labels.patch`` or ``gmail.users.labels.delete``.
        action: What the confirmed call does, in one sentence.
        reads: The operations the preview read (sdk-core ADR-0050):
            ``["gmail.users.labels.get"]`` for ``update_label`` and ``delete_label``; ``[]``
            for ``create_label``, whose preview sends no request.
        id: The label's id; ``None`` for a label to make, whose id Gmail gives it.
        label: The label as the preview read it, its name, counts and colour among it;
            ``None`` for ``create_label``.
        fields: What the confirmed call sends, each field only when it is given: the label to
            make, or the changes; ``None`` for ``delete_label``, which sends no body.
    """

    performed: Literal[False] = False
    endpoint: str
    action: str
    reads: list[str]
    id: str | None
    label: Label | None
    fields: LabelFields | None


class LabelDeleted(UpstreamModel):
    """``delete_label``'s acknowledgement: upstream answers ``labels.delete`` with no body.

    Attributes:
        performed: ``True``: upstream accepted the deletion.
        id: The id of the label deleted, "immediately and permanently", and removed from the
            messages and threads that carried it.
    """

    performed: Literal[True] = True
    id: str


class OutgoingAttachment(UpstreamModel):
    """A file that ``create_draft``, ``send_message`` or ``update_draft`` attaches.

    The composing tasks take each item as this model or as a mapping of its three fields, and
    refuse another field, before any request. The content is given in base64, the one form
    that JSON and an MCP tool's schema carry, and goes out as the part's base64 body.

    Attributes:
        filename: The file's name as the recipient sees it, e.g. ``invoice.pdf``; any
            characters but a line break, those outside ASCII sent RFC 2231 encoded.
        mime_type: Its media type, ``type/subtype``, e.g. ``application/pdf`` or
            ``text/plain``; not ``multipart/*`` or ``message/*``, the MIME containers.
        data: Its content in base64, the standard or the URL-safe alphabet, padding
            optional, e.g. ``"aGVsbG8="`` for ``hello``.
    """

    model_config = ConfigDict(extra="forbid")

    filename: str
    mime_type: str
    data: str


AttachmentForm = Literal["pdf", "text", "base64"]
"""How ``AttachmentContent`` gives an attachment's content to a reader of JSON, a value set of
the package's own: ``pdf``, a PDF that pypdf reads, its pages' text in ``text``; ``text``,
content that is UTF-8 and holds no NUL byte, decoded into ``text``; ``base64``, anything else,
Gmail's base64url as it came in ``data``."""


class AttachmentContent(UpstreamModel):
    r"""One attachment's content, as ``get_attachment`` reads it.

    The form is the maintainer's decision of 2026-12-04, which this package's ADR-0002,
    decision 3 (a), carries. ``messages.attachments.get`` answers a ``MessagePartBody`` with the
    content in ``data``, base64url, and no media type, so the form follows the content: text
    where it is text, the text of a PDF by pypdf, and Gmail's base64 for the rest
    (``AttachmentForm``). ``content`` holds the bytes whole for a Python caller and is never
    serialised, so an MCP tool and an HTTP route answer ``size``, ``form``, ``text`` and
    ``data`` alone.

    Attributes:
        size: Gmail's ``size``, the attachment's bytes, decoded.
        form: ``pdf``, ``text`` or ``base64``.
        text: The content decoded as UTF-8 (``text``), or the PDF's pages' text in order,
            each page's after a form feed (``\f``) but the first's (``pdf``); ``None`` for
            ``base64``. A PDF without a text layer, a scan, gives the page breaks alone, ``""``
            for a scan of one page.
        data: Gmail's ``data``, base64url as it came, for ``base64``; ``None`` otherwise.
        content: The attachment's bytes, whole; Python alone, never in JSON.
    """

    size: int | None
    form: AttachmentForm
    text: str | None
    data: str | None
    content: bytes = Field(exclude=True, repr=False)


class Attachment(UpstreamModel):
    """An attachment of a ``DecodedMessage``, its metadata only and never its content.

    A part of the MIME tree that carries a ``filename`` or whose body is held as an
    attachment (``body.attachmentId``). ``get_attachment`` reads its content by
    ``attachment_id`` (this package's ADR-0002, decision 3 (a)).

    Attributes:
        part_id: The part's ``partId``.
        filename: The part's ``filename``, as upstream gives it.
        mime_type: The part's ``mimeType``.
        size: The part's ``body.size``, in bytes.
        attachment_id: The part's ``body.attachmentId``.
    """

    part_id: str | None
    filename: str | None
    mime_type: str | None
    size: int | None
    attachment_id: str | None


TextFrom = Literal["text/plain", "text/html"]
"""The media type of the part that a ``DecodedMessage``'s ``text`` came from: ``text/plain``,
the sender's plain text, or ``text/html``, the text of the HTML part of a message that has no
plain one (this package's ADR-0002, decision 3 (c))."""


class DecodedMessage(UpstreamModel):
    """A message's decoded view: headers, text and attachments, by MIME role (sdk-core ADR-0025).

    The fields ``Message`` has are copied from it, ``snippet`` with its HTML entities decoded;
    ``headers``, ``text``, ``text_from``, ``html`` and ``attachments`` come from its
    ``payload``, the MIME tree, decoded by ``_decode.decode_message``: decoding the tree is
    parsing a value, the one override conventions §3 permits, and each field takes the part
    its MIME role names (this package's ADR-0002, decision 3).

    Attributes:
        id: The message's ``id``.
        thread_id: Its ``threadId``.
        label_ids: Its ``labelIds``.
        internal_date: Its ``internalDate``, an aware UTC ``datetime``, e.g.
            ``2026-10-29T09:54:34Z`` over MCP and HTTP.
        size_estimate: Its ``sizeEstimate``.
        snippet: Its ``snippet``, its HTML entities decoded, e.g. ``It's ready`` where Gmail
            sends ``It&#39;s ready``.
        headers: The top-level part's headers named From, To, Cc, Bcc, Date, Subject,
            Message-ID, In-Reply-To, References, Reply-To, Sender, List-Id and
            List-Unsubscribe, in upstream's order, each name and value as upstream gives
            them; every other header is left out.
        text: The first ``text/plain`` part's body, decoded; where there is none, the text
            of the first ``text/html`` part, its tags dropped and its entities decoded, a
            block's end a line break; ``None`` when there is neither. ``get_message`` and
            ``get_draft`` answer it whole where the answer fits the result cap, else a part,
            the characters that ``start`` and ``limit`` pick, the most that fit, with a note;
            ``get_thread`` answers it whole (this package's ADR-0002, decision 3 (e)).
        text_from: The media type of the part ``text`` came from, ``text/plain`` or
            ``text/html``; ``None`` when there is neither.
        html: The first ``text/html`` part's body, decoded, when asked for
            (``include_html``), cut by the window that cuts ``text``; ``None`` otherwise or
            when there is none.
        attachments: The attachments' metadata, in the tree's order.
    """

    id: str
    thread_id: str | None
    label_ids: list[str]
    internal_date: EpochMillis | None
    size_estimate: int | None
    snippet: str | None
    headers: list[MessagePartHeader]
    text: str | None
    text_from: TextFrom | None
    html: str | None
    attachments: list[Attachment]


class DecodedDraft(UpstreamModel):
    """A draft read by ``get_draft``: its id and its message's decoded view.

    ``id`` is the draft's own, which ``update_draft``, ``send_draft`` and ``delete_draft``
    take; ``message`` the view that ``get_message`` gives of a message, its HTML left out
    (this package's ADR-0002, decision 3 (a)), built by ``_decode.decode_message`` from the
    draft's ``message`` as ``drafts.get`` answers it with ``format=full``.

    Attributes:
        id: The draft's ``id``, e.g. ``r-1234567890123456789``; not its message's.
        message: The decoded view of the draft's message: its ids, labels (``DRAFT``
            among them), time, size, snippet, headers, text and attachments' metadata.
    """

    id: str
    message: DecodedMessage


class SearchRow(UpstreamModel):
    """A message found by ``search_messages``: its ids, labels, time, size, headers, snippet.

    ``id``, ``thread_id``, ``label_ids``, ``internal_date``, ``size_estimate`` and
    ``snippet`` are copied from the ``Message`` a ``format=metadata`` call answers, the
    snippet's HTML entities decoded (this package's ADR-0002, decision 3 (d));
    ``from_``, ``to``, ``cc``, ``subject`` and ``date`` are the values of its first
    ``From``, ``To``, ``Cc``, ``Subject`` and ``Date`` header, as upstream gives them
    (``from_`` with Python's trailing underscore, since ``from`` is a keyword, in every
    answer too, as ``from_`` below says).

    Attributes:
        id: The message's ``id``.
        thread_id: Its ``threadId``.
        label_ids: Its ``labelIds``, e.g. ``["INBOX", "UNREAD"]``.
        internal_date: Its ``internalDate``, an aware UTC ``datetime``, e.g.
            ``2026-10-29T09:54:34Z`` over MCP and HTTP.
        size_estimate: Its ``sizeEstimate``, in bytes.
        from_: Its ``From`` header's value, e.g. ``Alice <alice@example.com>``. An answer
            names it ``from_``, as Python does: sdk-core's conventions §3 spell a field's
            name as the language allows, ``from`` being a keyword of Python, and serialise
            no other name, so an agent reads the name that a Python caller reads, as
            sdk-eurostat's ``class_`` keeps JSON-stat's ``class``
            (https://github.com/xippios/sdk-google-mail/issues/120).
        to: Its ``To`` header's value; ``None`` where it has none.
        cc: Its ``Cc`` header's value; ``None`` where it has none.
        subject: Its ``Subject`` header's value.
        date: Its ``Date`` header's value, the text the sender wrote, e.g.
            ``Thu, 29 Oct 2026 14:02:11 +0100``.
        snippet: Its ``snippet``, its HTML entities decoded.
    """

    id: str
    thread_id: str | None
    label_ids: list[str]
    internal_date: EpochMillis | None
    size_estimate: int | None
    from_: str | None
    to: str | None
    cc: str | None
    subject: str | None
    date: str | None
    snippet: str | None


class SearchPage(UpstreamModel):
    """One page of ``search_messages``: the messages found, the next page's token, the estimate.

    The list's ``nextPageToken`` and ``resultSizeEstimate`` stay on the data under upstream's
    names, as ``ListMessagesResponse`` keeps them (conventions §4): ``page_token`` takes the
    token back for the next page.

    Attributes:
        messages: Each message found, in the order upstream lists them; ``[]`` when none
            matches.
        next_page_token: ``nextPageToken`` of the list, for ``page_token``; ``None`` on the
            last page.
        result_size_estimate: ``resultSizeEstimate`` of the list, upstream's estimate of
            the matches, not a count.
    """

    messages: list[SearchRow]
    next_page_token: str | None
    result_size_estimate: int | None


ActionPreview.model_rebuild()  # ``message`` names ``SearchRow``, defined after it
