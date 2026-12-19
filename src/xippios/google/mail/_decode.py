"""The decoded view of a message: its MIME tree read by role.

sdk-core ADR-0025, "The decoded view", and this package's ADR-0002.

``decode_message`` turns a ``Message`` fetched with ``format=full`` into a
``DecodedMessage``. Decoding the tree is parsing a value, the one override conventions
§3 permits a projection, and the view picks the tree's parts by their MIME role, under
the role's name; the fields ``Message`` itself has are copied with
``UpstreamModel.project``. The faithful tree stays on ``Message.payload``.

The walk is depth first, in upstream's order, the top-level part first: a part's
``parts`` are its children. A part is an attachment when it carries a ``filename`` or its
body is held as an attachment (``body.attachmentId``); the walk lists it and does not
descend into it, so a forwarded message attached as ``message/rfc822`` gives no text.

- ``headers``: the top-level part's headers whose name, compared without regard to case,
  is one of ``HEADERS``, in upstream's order, name and value as upstream gives them.
- ``text``: the body of the first ``text/plain`` part that is no attachment, and where the
  message has none, the text of the first ``text/html`` part that is no attachment
  (``html_text``); ``text_from`` names the part's media type, ``None`` where it has neither
  (this package's ADR-0002, decision 3 (c)). ``html``: the body of the first ``text/html``
  part, when asked for. A body is ``body.data``, base64url (``RFC 4648`` §5, the padding
  upstream may leave out restored), decoded to bytes and then to text by the ``charset``
  parameter of the part's ``Content-Type`` header when it has one and Python knows it,
  else as UTF-8; bytes the charset cannot read become U+FFFD, the replacement character.
  A part that declares Latin-1 or Windows-1252 over bytes that are UTF-8 beyond ASCII
  reads as UTF-8 (``decode_body``; ADR-0002, decision 3 (b)). A part with no ``data`` (an
  empty body) gives ``""``; no such part gives ``None``.
- ``snippet``: Gmail's, its HTML entities decoded (ADR-0002, decision 3 (d)); the wrapper's
  ``Message`` keeps it as sent.
- ``attachments``: each attachment's ``partId``, ``filename``, ``mimeType``,
  ``body.size`` and ``body.attachmentId``, never its content.

``decode_attachment`` reads one attachment's content, the answer of
``messages.attachments.get``, which carries no media type, so the form follows the content
(this package's ADR-0002, decision 3 (a), which carries the maintainer's decision of
2026-12-04): content that starts with ``%PDF-``, a PDF's header, is read with pypdf for its
pages' text, as sdk-core's conventions §2 have a source read a PDF; else UTF-8 without a
NUL byte is text, the rule by which git tells text from a binary file; and the rest, a PDF
that pypdf cannot read and that is no text among it, is given as Gmail's base64url, as it
came.
"""

import base64
import binascii
import codecs
import io
import re
from collections.abc import Iterator
from email.message import Message as EmailHeaders
from html import unescape
from html.parser import HTMLParser

from pypdf import PdfReader
from xippios.core import ValidationError

from xippios.google.mail._client import SOURCE
from xippios.google.mail.models import (
    Attachment,
    AttachmentContent,
    AttachmentForm,
    DecodedMessage,
    Message,
    MessagePart,
    MessagePartBody,
    MessagePartHeader,
    TextFrom,
)

__all__ = [
    "HEADERS",
    "PDF_HEADER",
    "PDF_PAGE_BREAK",
    "READ_AS_UTF8",
    "decode_attachment",
    "decode_body",
    "decode_message",
    "decode_snippet",
    "header_value",
    "html_text",
]

PDF_HEADER = b"%PDF-"
"""The bytes a PDF file starts with (ISO 32000-1, 7.5.2, "File Header")."""
PDF_PAGE_BREAK = "\f"
"""What stands between two pages' text of a PDF read: a form feed, as pdftotext writes it."""

HEADERS = (
    "From",
    "To",
    "Cc",
    "Bcc",
    "Date",
    "Subject",
    "Message-ID",
    "In-Reply-To",
    "References",
    "Reply-To",
    "Sender",
    "List-Id",
    "List-Unsubscribe",
)
"""The headers a decoded view keeps, compared without regard to case: the nine of sdk-core
ADR-0025 and, by this package's ADR-0002, decision 3 (a), where a reply goes (Reply-To), who
sent for From (Sender) and the list a message came from and how to leave it (List-Id,
List-Unsubscribe)."""
_KEPT = frozenset(name.lower() for name in HEADERS)


def header_value(headers: list[MessagePartHeader], name: str) -> str | None:
    """The value of the first header called ``name``, without regard to case; else ``None``.

    Args:
        headers: A part's headers, e.g. ``message.payload.headers``.
        name: A header name, e.g. ``"Subject"``.
    """
    wanted = name.lower()
    return next((header.value for header in headers if header.name.lower() == wanted), None)


def _charset(part: MessagePart) -> str | None:
    """The ``charset`` parameter of the part's ``Content-Type`` header, lower-cased."""
    value = header_value(part.headers, "Content-Type")
    if value is None:
        return None
    parsed = EmailHeaders()
    parsed["Content-Type"] = value
    return parsed.get_content_charset()


READ_AS_UTF8 = frozenset({"iso8859-1", "cp1252"})
"""The codecs, by the names Python's ``codecs.lookup`` gives them, whose declaration yields to
UTF-8 bytes: Latin-1 and Windows-1252, under any of their aliases (``latin1``,
``windows-1252``). Some mail programs declare one of them over a UTF-8 body (this package's
ADR-0002, decision 3 (b))."""


def _is_utf8_beyond_ascii(raw: bytes) -> bool:
    """Whether ``raw`` decodes strictly as UTF-8 and holds a sequence of several bytes."""
    if raw.isascii():
        return False
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def decode_body(data: str, charset: str | None = None) -> str:
    """``body.data`` as text: base64url decoded, then read in ``charset``, else UTF-8.

    Bytes the charset cannot read become U+FFFD; a charset Python does not know reads as
    UTF-8 the same way. A charset of ``READ_AS_UTF8`` reads as UTF-8 where the bytes are
    UTF-8 beyond ASCII: a true Latin-1 or Windows-1252 text with a letter outside ASCII is
    almost never valid UTF-8, so a part that declares its charset rightly reads as declared.

    Args:
        data: A part's ``body.data``, base64url with or without its padding.
        charset: The part's ``charset``, e.g. ``"iso-8859-1"``; ``None`` for UTF-8.

    Raises:
        binascii.Error: ``data`` is not base64url.
    """
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    try:
        codec = codecs.lookup(charset or "utf-8").name
        if codec in READ_AS_UTF8 and _is_utf8_beyond_ascii(raw):
            codec = "utf-8"
        return raw.decode(codec, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


_HIDDEN = frozenset({"script", "style", "title"})
"""The elements whose content a browser does not show as the page's text."""
_BLOCKS = frozenset(
    {
        "address", "article", "aside", "blockquote", "caption", "center", "dd", "details",
        "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
        "h1", "h2", "h3", "h4", "h5", "h6", "header", "hgroup", "hr", "li", "main", "nav",
        "ol", "p", "pre", "section", "summary", "table", "tr", "ul",
    }
)  # fmt: skip
"""The elements whose start and end break a line: HTML's blocks and a table's row."""
_CELLS = frozenset({"td", "th"})
"""A table's cells, which a space parts on their row's line."""
_WHITESPACE = re.compile(r"[ \t\n\r\f]+")
"""HTML's whitespace, which a browser collapses to one space outside ``pre``."""


class _Text(HTMLParser):
    """The text of an HTML document, as ``html_text`` reads it."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.line = ""
        self.hidden = 0
        self.pre = 0
        self.pre_opened = False

    def _end_line(self, *, hard: bool = False) -> None:
        """End the line: a block's boundary ends one that holds text, a ``br`` any."""
        line, self.line = self.line.rstrip(), ""
        if line or hard:
            self.lines.append(line)

    def _flow(self, text: str) -> None:
        """Add text outside ``pre``, its whitespace collapsed, none at a line's start."""
        text = _WHITESPACE.sub(" ", text)
        if not self.line.strip() or self.line.endswith(" "):
            text = text.lstrip(" ")
        self.line += text

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN:
            self.hidden += 1
        elif tag == "br":
            self._end_line(hard=True)
        elif tag in _BLOCKS:
            self._end_line()
            if tag == "pre":
                self.pre += 1
                self.pre_opened = True
        elif tag in _CELLS:
            self._flow(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag in _BLOCKS:
            self._end_line()
            if tag == "pre":
                self.pre = max(0, self.pre - 1)

    def handle_data(self, data: str) -> None:
        if self.hidden:
            return
        if not self.pre:
            self._flow(data)
            return
        if self.pre_opened:  # a line break right after <pre> is no part of its text
            data = data[2:] if data.startswith("\r\n") else data.removeprefix("\n")
        self.pre_opened = False
        first, *rest = data.split("\n")
        self.line += first
        for line in rest:
            self._end_line(hard=True)
            self.line += line

    def text(self) -> str:
        """The lines read, no blank one at either end and never two in a row."""
        self._end_line()
        kept: list[str] = []
        for line in self.lines:
            if line or (kept and kept[-1]):
                kept.append(line)
        while kept and not kept[-1]:
            kept.pop()
        return "\n".join(kept)


def html_text(markup: str) -> str:
    """The text of an HTML part, read with the standard library's ``html.parser``.

    The tags are dropped and the entities decoded; the content of ``script``, ``style`` and
    ``title``, which a browser does not show, is left out; the whitespace of the markup is
    collapsed outside ``pre`` as a browser collapses it; the start and the end of a block
    (``p``, ``div``, ``li``, a table's ``tr`` and the others of ``_BLOCKS``) and each ``br``
    break a line, and a space parts a row's cells. A line's ends are stripped, and runs of
    blank lines are one (this package's ADR-0002, decision 3 (c)).

    Args:
        markup: A ``text/html`` part's body, decoded, e.g. ``"<p>Guten Morgen</p>"``.
    """
    parser = _Text()
    parser.feed(markup)
    parser.close()
    return parser.text()


def decode_snippet(snippet: str | None) -> str | None:
    """Gmail's ``snippet`` with its HTML entities decoded, ``&#39;`` as an apostrophe.

    Gmail sends a snippet as HTML text; the decoded view and a search's row show it as text,
    and the wrapper's ``Message`` keeps it as sent (this package's ADR-0002, decision 3 (d)).

    Args:
        snippet: A message's ``snippet``, e.g. ``"It&#39;s ready"``; ``None`` stays ``None``.
    """
    return None if snippet is None else unescape(snippet)


def _is_attachment(part: MessagePart) -> bool:
    return bool(part.filename) or (part.body is not None and part.body.attachment_id is not None)


def _walk(part: MessagePart) -> Iterator[MessagePart]:
    """``part`` and its descendants, depth first, not descending into an attachment."""
    yield part
    if _is_attachment(part):
        return
    for child in part.parts:
        yield from _walk(child)


def _text_of(
    parts: list[MessagePart], mime_type: str, message_id: str, endpoint: str
) -> str | None:
    """The decoded body of the first part of ``mime_type`` that is no attachment."""
    for part in parts:
        if (part.mime_type or "").lower() != mime_type or _is_attachment(part):
            continue
        data = part.body.data if part.body is not None else None
        if not data:
            return ""
        try:
            return decode_body(data, _charset(part))
        except binascii.Error:
            raise ValidationError(
                f"{SOURCE} {endpoint}: message {message_id}, part {part.part_id!r}: "
                "body.data is not base64url",
                raw=data,
                source=SOURCE,
            ) from None
    return None


def decode_message(
    message: Message, *, endpoint: str, include_html: bool = False
) -> DecodedMessage:
    """The decoded view of ``message``, one fetched with ``format=full`` (module docstring).

    Args:
        message: The message, its ``payload`` the whole MIME tree.
        endpoint: The operation the message came from, which an error names, e.g.
            ``"gmail.users.messages.get"`` or ``"gmail.users.threads.get"``.
        include_html: Decode the first ``text/html`` part into ``html`` as well; ``False``
            leaves ``html`` ``None``.

    Raises:
        ValidationError: The ``text/plain`` or ``text/html`` part chosen holds a
            ``body.data`` that is not base64url, the ``text/html`` one where it is asked for
            or the message has no ``text/plain`` part.
    """
    payload = message.payload
    parts = list(_walk(payload)) if payload is not None else []
    headers = [h for h in payload.headers if h.name.lower() in _KEPT] if payload else []
    text = _text_of(parts, "text/plain", message.id, endpoint)
    text_from: TextFrom | None = "text/plain" if text is not None else None
    markup = (
        _text_of(parts, "text/html", message.id, endpoint) if include_html or text is None else None
    )
    if text is None and markup is not None:
        text, text_from = html_text(markup), "text/html"
    attachments = [
        Attachment(
            part_id=part.part_id,
            filename=part.filename,
            mime_type=part.mime_type,
            size=part.body.size if part.body is not None else None,
            attachment_id=part.body.attachment_id if part.body is not None else None,
        )
        for part in parts
        if _is_attachment(part)
    ]
    return DecodedMessage.project(
        message,
        snippet=decode_snippet(message.snippet),
        headers=headers,
        text=text,
        text_from=text_from,
        html=markup if include_html else None,
        attachments=attachments,
    )


def _as_text(content: bytes) -> str | None:
    """``content`` decoded as UTF-8, a byte order mark dropped; ``None`` if it is no text."""
    if b"\x00" in content:
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _pdf_text(content: bytes) -> str | None:
    """The text pypdf extracts from a PDF's pages, ``PDF_PAGE_BREAK`` between two; else ``None``.

    ``None`` where pypdf cannot read the file, a damaged file or one encrypted with a password
    other than the empty one, which pypdf tries itself: any error it raises on it, since pypdf
    raises more than its own errors on a damaged file. A file encrypted with AES under the empty
    password is read, by ``cryptography``, which the package requires through pypdf's extra
    ``crypto``.
    """
    try:
        reader = PdfReader(io.BytesIO(content))
        return PDF_PAGE_BREAK.join(page.extract_text() for page in reader.pages)
    except Exception:  # pypdf raises more than its own errors on a damaged file
        return None


def decode_attachment(body: MessagePartBody, *, endpoint: str, id: str) -> AttachmentContent:
    """One attachment's content from Gmail's answer, in the form the module docstring gives.

    Args:
        body: The answer of ``messages.attachments.get``, its content in ``data``.
        endpoint: The operation it came from, which an error names, e.g.
            ``"gmail.users.messages.attachments.get"``.
        id: The attachment's id, which an error names.

    Raises:
        ValidationError: ``data`` is not base64url.
    """
    data = body.data or ""
    try:
        content = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except binascii.Error:
        raise ValidationError(
            f"{SOURCE} {endpoint}: attachment {id}: data is not base64url", raw=data, source=SOURCE
        ) from None
    text = _pdf_text(content) if content.startswith(PDF_HEADER) else None
    form: AttachmentForm = "pdf"
    if text is None:
        text = _as_text(content)
        form = "text" if text is not None else "base64"
    return AttachmentContent(
        size=body.size,
        form=form,
        text=text,
        data=body.data if form == "base64" else None,
        content=content,
    )
