"""The RFC 2822 text of a message the write tasks send, built with the standard library.

``messages.send`` and ``drafts.create`` take a message as ``raw``, "The entire email
message in an RFC 2822 formatted and base64url encoded string" (``schemas.Message`` in
``docs/upstream/discovery.json``). ``compose`` builds it with
``email.message.EmailMessage`` under ``email.policy.SMTP`` held to seven bits
(``cte_type="7bit"``), so the text is the US-ASCII RFC 2822 describes: lines end in CRLF,
a header with characters outside ASCII goes out RFC 2047 encoded, and the body, a
``text/plain`` part in UTF-8, goes out as it is when it is ASCII and quoted-printable or
base64 otherwise, as the library chooses. An ``html`` part makes the text and it a
``multipart/alternative``, the text first, and attachments make the whole a
``multipart/mixed``, the text or the alternative first and then each file, base64 encoded,
with its ``filename`` (RFC 2183; RFC 2231 for one outside ASCII). ``encode_raw`` encodes the
bytes base64url (RFC 4648 §5) without padding. The package sets no bound of its own on the
size: Gmail's refusal of a message too large for ``raw`` is classified as it comes, and the
upload that a larger message takes stays out (https://github.com/xippios/sdk-google-mail/issues/95).

The message carries To, Cc, Bcc, Subject and, for a reply, In-Reply-To and References;
``Date`` and ``Message-ID`` are left out, and so is ``From`` unless the caller chose a sender
or an update keeps its draft's: Gmail sets them for the account whose bearer sends
(``docs/upstream/OBSERVED.md``).
``Bcc`` stays in the text: ``messages.send`` "Sends the specified message to the
recipients in the ``To``, ``Cc``, and ``Bcc`` headers".

A chosen sender is one bare address, ``send_as_email``, checked before any request
(``check_sender``), never a display name or a header the caller writes: the From is built
from the row of the mailbox's send-as list that names it (``sender_address``), its
``display_name`` and its ``send_as_email``, a line break in the name taken as a space and an
empty name written as the bare address (https://github.com/xippios/sdk-google-mail/issues/179,
point (c)). Gmail adds an address's signature in its web interface alone, so the message
carries none.

Every value is checked before anything is sent (``addresses``, ``check_recipients``,
``check_subject``, ``check_attachments``, ``check_html``): an address list is a list, each
item one address with a domain, display name allowed (``Alice <alice@example.com>``), and no
header value holds a line break, any character that ``str.splitlines`` splits on, which
would start a header of its own. To, Cc and Bcc hold ``MAX_RECIPIENTS`` (500) addresses
together at most, Gmail's limit "per email message" (``docs/upstream/pages/quota.md``). A
domain outside ASCII goes out in its IDNA form, its labels mapped by UTS #46 and encoded by
IDNA 2008 (the ``idna`` package, which the standard library's IDNA 2003 codec is not), so
``j@bücher.example`` is sent as ``j@xn--bcher-kva.example``: the library would write the
domain as an RFC 2047 encoded word inside the addr-spec, which RFC 2047 forbids. A display
name may hold any character; it goes out encoded.

A reply (``Reply``, from the original's ``format=metadata`` read) follows the discovery
document's rule for adding a message or draft to a thread (``schemas.Message.threadId``):
"The requested ``threadId`` must be specified ... The ``References`` and ``In-Reply-To``
headers must be set in compliance with the RFC 2822 standard ... The ``Subject`` headers
must match." So ``threadId`` is the original's, In-Reply-To its Message-ID, References
its References followed by its Message-ID (RFC 2822 §3.6.4), and the Subject, when the
caller gives none, ``Re: `` and the original's, unless that starts with ``Re:`` already. A
line break in one of those headers of the original, which the library refuses in a header
value, goes out as a space, the whitespace that a folded header unfolds to (``Reply.of``).

An update of a draft that names no original keeps what the draft holds (``Kept``, from the
draft's ``drafts.get`` read): a draft that answers a message stays in its conversation, its
``threadId``, In-Reply-To and References sent again as they stand, an empty Subject keeps
the draft's (https://github.com/xippios/sdk-google-mail/issues/131), and its From goes again
where it names one address and the call chooses no sender
(https://github.com/xippios/sdk-google-mail/issues/179, point (d)).
"""

import base64
import binascii
import email.policy
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from email.headerregistry import Address, HeaderRegistry
from email.message import EmailMessage

import idna
import pydantic
from xippios.core import ValidationError as AnswerShapeError

from xippios.google.mail._client import SOURCE, refused
from xippios.google.mail._decode import header_value
from xippios.google.mail.api.settings_send_as_list import ENDPOINT as SEND_AS_LIST
from xippios.google.mail.models import (
    AttachedFile,
    Message,
    MessagePartHeader,
    OutgoingAttachment,
    SendAs,
)

__all__ = [
    "LIST_SEND_AS",
    "MAX_RECIPIENTS",
    "POLICY",
    "PREVIEW_HEADERS",
    "PREVIEW_LINES",
    "REPLY_HEADERS",
    "File",
    "Kept",
    "Reply",
    "addresses",
    "check_attachments",
    "check_html",
    "check_recipients",
    "check_sender",
    "check_subject",
    "compose",
    "encode_raw",
    "preview_headers",
    "sender_address",
    "stored_headers",
]

POLICY = email.policy.SMTP.clone(cte_type="7bit")
"""CRLF line ends, 78-character lines, and nothing but US-ASCII in the text."""
PREVIEW_HEADERS = ("From", "To", "Cc", "Bcc", "Subject", "In-Reply-To", "References")
"""The headers a preview shows, each only when set, in this order."""
PREVIEW_LINES = 10
"""How many of the body's lines a preview shows."""
REPLY_HEADERS = ["Message-ID", "References", "Subject"]
"""The ``metadataHeaders`` a reply reads from the original (``messages.get``, 20 units)."""
MAX_RECIPIENTS = 500
"""Gmail's limit: "there's also a limit of 500 recipients per email message"
(``docs/upstream/pages/quota.md``), To, Cc and Bcc together."""
LIST_SEND_AS = "list_send_as (over MCP, the tool google_mail_list_send_as on the read server)"
"""How every refusal of a sender names the list to choose from: the task and its MCP tool
(sdk-core conventions §8), on the read server, since the write tools that refuse serve none."""
_REGISTRY = HeaderRegistry()
_MEDIA_TYPE = re.compile(
    r"(?P<main>[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*)/(?P<sub>[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*)"
)
"""A media type without parameters, ``type/subtype``, each a restricted name (RFC 6838, 4.2)."""
_CONTAINERS = frozenset({"multipart", "message"})
"""The top-level types whose body takes no base64 (RFC 2045, 6.4; RFC 2046, 5.2.1)."""
_BASE64 = re.compile(r"[A-Za-z0-9+/_-]*={0,2}")
"""Base64 text of the standard or the URL-safe alphabet, its padding optional."""


def _breaks_a_line(value: str) -> bool:
    """Whether ``value`` holds a character that ``str.splitlines`` splits on.

    CR and LF, and the vertical tab, the form feed, U+001C to U+001E, U+0085, U+2028 and
    U+2029, each of which the standard library refuses in a header value.
    """
    return bool(value) and value.splitlines() != [value]


def _ascii_domain(name: str, domain: str) -> str:
    """``domain`` in its IDNA form, its labels mapped by UTS #46; the refusal names ``name``."""
    try:
        return idna.encode(domain, uts46=True).decode("ascii")
    except idna.IDNAError:
        raise refused(
            f"{name}: the domain of an address is not a valid internationalized domain name"
        ) from None


def _one_address(name: str, value: object) -> Address:
    """``value`` as one address, or the refusal naming ``name``; never the value itself."""
    if not isinstance(value, str) or not value.strip():
        raise refused(f"{name}: each item is an address, e.g. 'alice@example.com'")
    if _breaks_a_line(value):
        raise refused(f"{name}: an address must not hold a line break")
    header = _REGISTRY("To", value)
    # An AddressHeader, which typeshed cannot type as the registry's dynamic class.
    found: tuple[Address, ...] = getattr(header, "addresses", ())
    if header.defects or len(found) != 1 or not found[0].username or not found[0].domain:
        raise refused(
            f"{name}: each item is one address with a domain, e.g. 'alice@example.com' or "
            "'Alice <alice@example.com>'; several addresses are several items"
        )
    (address,) = found
    if address.domain.isascii():
        return address
    # RFC 2047 forbids an encoded word inside an addr-spec, where the library puts one.
    domain = _ascii_domain(name, address.domain)
    return Address(display_name=address.display_name, username=address.username, domain=domain)


def addresses(name: str, values: object, *, required: bool) -> list[Address]:
    """The addresses of ``to``, ``cc`` or ``bcc``, checked before any request.

    Args:
        name: The parameter, e.g. ``"to"``, which a refusal names with the place of the
            item in its list, counted from 0, ``to[2]``, never the address.
        values: A list of addresses, e.g. ``["alice@example.com", "Bob <bob@example.com>"]``,
            or ``None``.
        required: At least one address must be given (``to``).

    Returns:
        The addresses, a domain outside ASCII in its IDNA form, e.g. ``j@bücher.example`` as
        ``j@xn--bcher-kva.example``.

    Raises:
        InvalidRequestError: ``values`` is not a list, holds an item that is not one
            address with a domain, whose domain is no valid internationalized domain name or
            that holds a line break, or is empty while ``required``.
    """
    if values is None:
        values = []
    if isinstance(values, str | bytes) or not isinstance(values, Sequence):
        raise refused(
            f"{name} takes a list of addresses, e.g. ['alice@example.com'], "
            f"not {type(values).__name__}"
        )
    if required and not values:
        raise refused(f"{name} takes one address at least, e.g. ['alice@example.com']")
    return [_one_address(f"{name}[{index}]", value) for index, value in enumerate(values)]


def check_sender(value: object) -> str | None:
    """``send_as_email`` when it is ``None`` or one bare address, checked before any request.

    The address alone, as a row of ``list_send_as`` names it, ``alias@example.com``: no
    display name, no angle brackets and no line break, since the From's name comes from the
    mailbox's send-as list and never from the caller's text.

    Raises:
        InvalidRequestError: ``value`` is not text, holds a line break, or is not one address
            with a domain and nothing else; the refusal names the argument, never the value,
            and, but for a line break, the list to choose from (``LIST_SEND_AS``).
    """
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise refused(
            "send_as_email is one bare address that the mailbox sends as, e.g. "
            f"'alias@example.com', as {LIST_SEND_AS} lists them"
        )
    if _breaks_a_line(value):
        raise refused("send_as_email must not hold a line break")
    header = _REGISTRY("From", value)
    found: tuple[Address, ...] = getattr(header, "addresses", ())
    bare = (
        not header.defects
        and len(found) == 1
        and bool(found[0].username)
        and bool(found[0].domain)
        and not found[0].display_name
        and found[0].addr_spec == value.strip()
    )
    if not bare:
        raise refused(
            "send_as_email is one bare address, e.g. 'alias@example.com', without a display "
            "name or angle brackets: the From takes its name from the mailbox's send-as list, "
            f"which {LIST_SEND_AS} lists"
        )
    return value.strip()


def sender_address(row: SendAs) -> Address:
    """The From of a message sent as ``row``, a row of the mailbox's send-as list.

    Its ``display_name`` and its ``send_as_email``, never the caller's text: a line break in
    the name, which the library refuses in a header value, is taken as a space, and an empty
    name writes the bare address. A domain outside ASCII goes out in its IDNA form, as a
    recipient's does.

    Raises:
        ValidationError: The row's ``send_as_email`` is not one address with a domain.
    """
    parsed = _REGISTRY("From", row.send_as_email)
    found: tuple[Address, ...] = getattr(parsed, "addresses", ())
    if parsed.defects or len(found) != 1 or not found[0].username or not found[0].domain:
        raise AnswerShapeError(
            f"{SEND_AS_LIST} answered a send_as_email that is not one address",
            raw=None,
            source=SOURCE,
        )
    (address,) = found
    domain = address.domain
    if not domain.isascii():
        try:
            domain = idna.encode(domain, uts46=True).decode("ascii")
        except idna.IDNAError:
            raise AnswerShapeError(
                f"{SEND_AS_LIST} answered a send_as_email whose domain is no valid "
                "internationalized domain name",
                raw=None,
                source=SOURCE,
            ) from None
    name = _one_line(row.display_name) or ""
    return Address(
        display_name=name if name.strip() else "", username=address.username, domain=domain
    )


def check_recipients(*lists: Sequence[Address]) -> None:
    """Refuse To, Cc and Bcc that hold more than ``MAX_RECIPIENTS`` addresses together.

    Raises:
        InvalidRequestError: The lists hold more than 500 addresses, naming the count and
            the limit.
    """
    count = sum(len(each) for each in lists)
    if count > MAX_RECIPIENTS:
        raise refused(
            f"to, cc and bcc hold {count} recipients together; Gmail takes {MAX_RECIPIENTS} "
            "a message at most, so send several messages"
        )


def check_html(html: object) -> str | None:
    """``html`` when it is text or ``None``.

    Raises:
        InvalidRequestError: ``html`` is neither.
    """
    if html is not None and not isinstance(html, str):
        raise refused(f"html is the message's HTML part as text, not {type(html).__name__}")
    return html


@dataclass(frozen=True, slots=True)
class File:
    """An attachment checked, its content decoded: what ``compose`` attaches.

    Attributes:
        filename: The file's name.
        maintype: Its media type's top-level type, e.g. ``application``.
        subtype: Its subtype, e.g. ``pdf``.
        content: Its bytes.
    """

    filename: str
    maintype: str
    subtype: str
    content: bytes

    def named(self) -> AttachedFile:
        """The file as a preview names it: its name, its media type and its size."""
        mime_type = f"{self.maintype}/{self.subtype}"
        return AttachedFile(filename=self.filename, mime_type=mime_type, size=len(self.content))


def _attachment(where: str, item: object) -> OutgoingAttachment:
    """One ``attachments`` item as an ``OutgoingAttachment``; refused by its first error."""
    if isinstance(item, Mapping):
        try:
            item = OutgoingAttachment.model_validate(dict(item))
        except pydantic.ValidationError as error:
            detail = error.errors()[0]
            field = ".".join(str(part) for part in detail["loc"])
            raise refused(f"{where}.{field}: {detail['msg']}") from None
    if not isinstance(item, OutgoingAttachment):
        raise refused(
            f"{where} is a file with filename, mime_type and data, not {type(item).__name__}"
        )
    return item


def _file(where: str, item: OutgoingAttachment) -> File:
    """The checked file of ``item``, its ``data`` decoded."""
    filename, mime_type, data = item.filename, item.mime_type, item.data
    if not isinstance(filename, str) or not filename.strip():
        raise refused(f"{where}.filename is the file's name, e.g. 'invoice.pdf'")
    if _breaks_a_line(filename):
        raise refused(f"{where}.filename must not hold a line break")
    found = _MEDIA_TYPE.fullmatch(mime_type) if isinstance(mime_type, str) else None
    if found is None:
        raise refused(
            f"{where}.mime_type is a media type, type/subtype without parameters, e.g. "
            "'application/pdf' or 'text/plain'"
        )
    if found["main"].lower() in _CONTAINERS:
        raise refused(
            f"{where}.mime_type is {mime_type!r}, a MIME container, which a file's base64 body "
            "cannot carry; send the file as 'application/octet-stream'"
        )
    if not isinstance(data, str) or not _BASE64.fullmatch(data):
        raise refused(f"{where}.data is the file's content in base64, e.g. 'aGVsbG8=' for hello")
    standard = data.replace("-", "+").replace("_", "/")
    try:
        content = base64.b64decode(standard + "=" * (-len(standard) % 4), validate=True)
    except binascii.Error:
        raise refused(
            f"{where}.data is the file's content in base64, e.g. 'aGVsbG8=' for hello"
        ) from None
    return File(filename, found["main"], found["sub"], content)


def check_attachments(values: object) -> list[File]:
    """The files of ``attachments``, checked and decoded before any request.

    Args:
        values: A list of files, each an ``OutgoingAttachment`` or a mapping of its
            ``filename``, ``mime_type`` and ``data``, e.g. ``[{"filename": "note.txt",
            "mime_type": "text/plain", "data": "aGVsbG8="}]``, or ``None``.

    Raises:
        InvalidRequestError: ``values`` is not a list, or an item is no such file, its
            name empty or with a line break, its media type no ``type/subtype`` or a MIME
            container, or its data no base64; the refusal names the item's place.
    """
    if values is None:
        return []
    if isinstance(values, str | bytes | Mapping) or not isinstance(values, Sequence):
        raise refused(
            "attachments takes a list of files, e.g. [{'filename': 'note.txt', "
            f"'mime_type': 'text/plain', 'data': 'aGVsbG8='}}], not {type(values).__name__}"
        )
    return [
        _file(f"attachments[{index}]", _attachment(f"attachments[{index}]", item))
        for index, item in enumerate(values)
    ]


def check_subject(subject: object) -> str:
    """``subject`` when it is text without a line break.

    Raises:
        InvalidRequestError: ``subject`` is not text or holds a line break.
    """
    if not isinstance(subject, str):
        raise refused(f"subject is text, e.g. 'Lunch on Friday', not {type(subject).__name__}")
    if _breaks_a_line(subject):
        raise refused("subject must not hold a line break")
    return subject


def _one_line(value: str | None) -> str | None:
    """``value`` with each line break, as ``_breaks_a_line`` finds one, made one space."""
    if value is None or not _breaks_a_line(value):
        return value
    return " ".join(value.splitlines())


@dataclass(frozen=True, slots=True)
class Reply:
    """What a reply takes from the message it answers, read with ``format=metadata``.

    Each header is taken on one line: a line break in it, which Gmail was not seen to send
    and the library refuses in a header value, becomes a space
    (https://github.com/xippios/sdk-google-mail/issues/105).

    Attributes:
        thread_id: The original's ``threadId``, which the reply sends.
        message_id: Its ``Message-ID`` header, the reply's ``In-Reply-To``; ``None`` when
            it has none, and then the reply sets neither In-Reply-To nor References.
        references: Its ``References`` header, if any.
        subject: Its ``Subject`` header, if any.
    """

    thread_id: str | None
    message_id: str | None
    references: str | None
    subject: str | None

    @classmethod
    def of(cls, original: Message) -> "Reply":
        """The reply's part of ``original``, a ``messages.get`` answer with its headers."""
        headers = original.payload.headers if original.payload is not None else []
        return cls(
            thread_id=original.thread_id,
            message_id=_one_line(header_value(headers, "Message-ID")),
            references=_one_line(header_value(headers, "References")),
            subject=_one_line(header_value(headers, "Subject")),
        )

    def in_reply_to_header(self) -> str | None:
        """The reply's In-Reply-To: the original's Message-ID."""
        return self.message_id

    def references_header(self) -> str | None:
        """The reply's References: the original's References, then its Message-ID."""
        if self.message_id is None:
            return None
        return " ".join(part for part in (self.references, self.message_id) if part)

    def subject_for(self, given: str) -> str:
        """``given``, or, when it is empty, ``Re: `` and the original's subject."""
        if given:
            return given
        original = (self.subject or "").strip()
        if original.lower().startswith("re:"):
            return original
        return f"Re: {original}" if original else "Re:"


def _stated(value: str | None) -> str | None:
    """``value`` on one line, as ``_one_line`` takes it; ``None`` where it is empty."""
    line = _one_line(value)
    return line if line is not None and line.strip() else None


def _stored_sender(value: str | None) -> Address | None:
    """A stored From as one address, on one line, a domain outside ASCII in its IDNA form.

    ``None`` where ``value`` is empty or names no single address with a domain, and where
    that one address's domain is outside ASCII and has no IDNA form by UTS #46 and IDNA
    2008, which the composer cannot write: the update then writes no From, and Gmail sets
    the account's.
    """
    line = _stated(value)
    if line is None:
        return None
    parsed = _REGISTRY("From", line)
    found: tuple[Address, ...] = getattr(parsed, "addresses", ())
    if parsed.defects or len(found) != 1 or not found[0].username or not found[0].domain:
        return None
    (address,) = found
    if address.domain.isascii():
        return address
    try:
        domain = idna.encode(address.domain, uts46=True).decode("ascii")
    except idna.IDNAError:
        return None
    return Address(display_name=address.display_name, username=address.username, domain=domain)


@dataclass(frozen=True, slots=True)
class Kept:
    """What an update keeps of the draft it changes, where the call names no original.

    Read from the draft's ``threadId`` and headers (``drafts.get``). A draft that answers a
    message, its In-Reply-To or References set, stays in that message's conversation: the
    update sends its ``threadId`` and both headers again as the draft holds them, the
    discovery document's rule for joining a thread (the module docstring). A draft that
    answers none keeps no ``threadId``, and Gmail gives the new message a conversation of its
    own, which held the draft alone. An empty Subject keeps the draft's. The draft's From
    goes again where the call chooses no sender, as Gmail stored it, where it names one
    address; a From that names none or several is not kept, and Gmail sets the account's.
    Each header is taken on one line, as ``Reply.of`` takes the original's.

    Attributes:
        thread_id: The draft's ``threadId`` where it answers a message; else ``None``.
        in_reply_to: The draft's In-Reply-To, if any.
        references: The draft's References, if any.
        subject: The draft's Subject, if any.
        sender: The draft's From as one address, its display name kept; ``None`` where the
            draft has no From that names one address.
    """

    thread_id: str | None
    in_reply_to: str | None
    references: str | None
    subject: str | None
    sender: Address | None = None

    @classmethod
    def of(cls, thread_id: str | None, headers: list[MessagePartHeader]) -> "Kept":
        """What an update keeps of a draft of ``thread_id`` and ``headers``, its message's."""
        in_reply_to = _stated(header_value(headers, "In-Reply-To"))
        references = _stated(header_value(headers, "References"))
        answers = in_reply_to is not None or references is not None
        return cls(
            thread_id=thread_id if answers else None,
            in_reply_to=in_reply_to,
            references=references,
            subject=_stated(header_value(headers, "Subject")),
            sender=_stored_sender(header_value(headers, "From")),
        )

    def in_reply_to_header(self) -> str | None:
        """The draft's In-Reply-To, as it stands."""
        return self.in_reply_to

    def references_header(self) -> str | None:
        """The draft's References, as it stands."""
        return self.references

    def subject_for(self, given: str) -> str:
        """``given``, or, when it is empty, the draft's subject."""
        return given or (self.subject or "")


def compose(
    *,
    to: Sequence[Address],
    subject: str,
    body: str,
    cc: Sequence[Address] = (),
    bcc: Sequence[Address] = (),
    reply: Reply | Kept | None = None,
    html: str | None = None,
    files: Sequence[File] = (),
    sender: Address | None = None,
) -> EmailMessage:
    """The message: its headers, its ``text/plain`` part in UTF-8, a ``From`` where given.

    An ``html`` part goes beside the text in a ``multipart/alternative``, and the files after
    them in a ``multipart/mixed`` (the module docstring).

    Args:
        to: The To addresses, from ``addresses``.
        subject: The Subject; for a reply an empty one becomes ``Re: <original>``, for an
            update that keeps its draft's the draft's.
        body: The plain text, e.g. ``"Thanks, see you on Friday."``.
        cc: The Cc addresses.
        bcc: The Bcc addresses.
        reply: The conversation the message joins and the subject an empty one takes: the
            original's part, for a reply, or what an update keeps of its draft.
        html: The HTML part, e.g. ``"<p>Thanks, see you on <b>Friday</b>.</p>"``; ``None``
            for none.
        files: The attachments, from ``check_attachments``.
        sender: The From, a row of the send-as list as ``sender_address`` builds it or what
            an update keeps of its draft (``Kept.sender``); ``None`` writes none, and Gmail
            sets the account's address.
    """
    message = EmailMessage(policy=POLICY)
    if sender is not None:
        message["From"] = sender
    message["To"] = ", ".join(str(address) for address in to)
    if cc:
        message["Cc"] = ", ".join(str(address) for address in cc)
    if bcc:
        message["Bcc"] = ", ".join(str(address) for address in bcc)
    subject = subject if reply is None else reply.subject_for(subject)
    if subject:
        message["Subject"] = subject
    in_reply_to = None if reply is None else reply.in_reply_to_header()
    references = None if reply is None else reply.references_header()
    if in_reply_to is not None:
        message["In-Reply-To"] = in_reply_to
    if references is not None:
        message["References"] = references
    message.set_content(body, charset="utf-8")
    if html is not None:
        message.add_alternative(html, subtype="html", charset="utf-8")
    for file in files:
        message.add_attachment(
            file.content, maintype=file.maintype, subtype=file.subtype, filename=file.filename
        )
    return message


def encode_raw(message: EmailMessage) -> str:
    """``raw``: the message's bytes, base64url encoded (RFC 4648 §5), without padding."""
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")


def preview_headers(message: EmailMessage) -> list[MessagePartHeader]:
    """The headers of ``PREVIEW_HEADERS`` the message carries, decoded, in that order."""
    return [
        MessagePartHeader(name=name, value=str(message[name]))
        for name in PREVIEW_HEADERS
        if message[name] is not None
    ]


def stored_headers(headers: list[MessagePartHeader]) -> list[MessagePartHeader]:
    """The headers of ``PREVIEW_HEADERS`` among a stored message's, as Gmail gives them.

    The headers of a draft read with ``drafts.get``, e.g. its decoded view's: the first
    of each name, compared without regard to case, in ``PREVIEW_HEADERS``' order, under
    that name.
    """
    found = ((name, header_value(headers, name)) for name in PREVIEW_HEADERS)
    return [MessagePartHeader(name=name, value=value) for name, value in found if value is not None]
