"""Attachments in and out, an HTML part, a domain outside ASCII and the bound of 500 recipients.

``get_attachment`` reads one attachment's content, as text where it is text, as a PDF's text by
pypdf and as Gmail's base64 for the rest, with the bytes whole for a Python caller (this
package's ADR-0001, decision 3, as amended on the maintainer's decision of 2026-12-04). The
composing tasks take ``html`` and ``attachments``, their previews name each file with its type
and size, and ``send_draft``'s preview names a stored draft's files and says whether it has a
plain text (https://github.com/xippios/sdk-google-mail/issues/103). A recipient on a domain
outside ASCII goes out in its IDNA form (https://github.com/xippios/sdk-google-mail/issues/7),
and more than 500 recipients are refused before any request
(https://github.com/xippios/sdk-google-mail/issues/30).

A test that serves an answer that was not recorded for its request says where it comes from and
names its kind (conventions §10); a message built in memory is an input of its test.
"""

import base64
import email
import email.policy
import io
import json
from collections.abc import Callable
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from pypdf import PdfReader
from xippios.core import InvalidRequestError, ValidationError
from xippios.core.testing import (
    ReplayFixture,
    fixture_path,
    load_fixture,
    mcp_call,
    sent_bodies,
    sent_urls,
)

from xippios.google.mail import tasks, tasks_write
from xippios.google.mail._client import DEMO, SOURCE
from xippios.google.mail._compose import MAX_RECIPIENTS, addresses
from xippios.google.mail._decode import decode_attachment
from xippios.google.mail.mcp import server as read_server
from xippios.google.mail.mcp_write import server as write_server
from xippios.google.mail.models import (
    AttachedFile,
    AttachmentContent,
    ComposePreview,
    MessagePartBody,
    OutgoingAttachment,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
OWN = "user@example.com"
MARK = "xippios-live"
BODY = "Hello from the attachment tests.\nA second line."
HTML = "<p>Hello from the <b>attachment</b> tests.</p>"
MESSAGE = "19a0b0c0d0e0f001"
ATTACHMENT = "ANGjdJ8-att_1"
"""An attachment id of Gmail's alphabet, letters, digits, ``-`` and ``_``."""
ENDPOINT = "gmail.users.messages.attachments.get"
W: Any = tasks_write
"""The module untyped, so a test can pass what a type checker would refuse, a file as the JSON
object that an MCP client sends among it."""


def b64url(data: bytes) -> str:
    """``data`` as Gmail's ``body.data``: base64url without padding."""
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def tiny_pdf(pages: list[str]) -> bytes:
    """A PDF of one line of Helvetica text per page, its cross-reference table counted.

    The file is an input of the test, not an answer from Gmail.
    """
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    font = 3 + 2 * len(pages)
    for i, text in enumerate(pages):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    size = len(objects) + 1
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref))
    return out.getvalue()


PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
"""The first bytes of a PNG file, its signature and header: no text and no PDF."""


def served(respx_mock: respx.MockRouter, content: bytes) -> tuple[respx.Route, str]:
    """``messages.attachments.get`` of ``MESSAGE``'s ``ATTACHMENT`` answering ``content``.

    NOT RECORDED: the answer is composed from the discovery document's
    ``schemas.MessagePartBody``, ``size`` and ``data`` in base64url, the shape in which the
    recorded messages carry their parts' bodies (conventions §10, kind 2).
    """
    data = b64url(content)
    route = respx_mock.get(f"{BASE}/messages/{MESSAGE}/attachments/{ATTACHMENT}").respond(
        200, json={"size": len(content), "data": data}
    )
    return route, data


# get_attachment ----------------------------------------------------------------------


def test_a_text_attachment_comes_back_as_its_text(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    content = "Grüße aus Zürich.\nA second line.\n".encode()
    route, _ = served(respx_mock, content)
    result = tasks.get_attachment(DEMO, MESSAGE, ATTACHMENT)
    read = result.data
    assert isinstance(read, AttachmentContent)
    assert (read.form, read.text, read.data) == ("text", content.decode(), None)
    assert (read.size, read.content) == (len(content), content), "the bytes whole in Python"
    assert sent_urls(route) == [f"{BASE}/messages/{MESSAGE}/attachments/{ATTACHMENT}"]
    meta = result.meta
    assert (meta.source, meta.endpoint, meta.tenant) == (SOURCE, ENDPOINT, DEMO)
    assert meta.request == {"account": DEMO, "messageId": MESSAGE, "id": ATTACHMENT}


def test_a_pdf_comes_back_as_its_pages_text(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    content = tiny_pdf(["Invoice 2026-104", "Total due on receipt"])
    served(respx_mock, content)
    read = tasks.get_attachment(DEMO, MESSAGE, ATTACHMENT).data
    assert read.form == "pdf"
    assert read.text == "Invoice 2026-104\fTotal due on receipt", "a form feed between pages"
    assert (read.data, read.content) == (None, content)


def test_anything_else_comes_back_as_gmail_s_base64(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    _, data = served(respx_mock, PNG)
    read = tasks.get_attachment(DEMO, MESSAGE, ATTACHMENT).data
    assert (read.form, read.text, read.data) == ("base64", None, data), "as Gmail gave it"
    assert read.content == PNG


@pytest.mark.parametrize(
    ("content", "form"),
    [
        (b"%PDF-1.4\n\xff\xfe a damaged file", "base64"),
        (b"%PDF-1.4\nno PDF behind the header", "text"),
        (b"\xef\xbb\xbfwith a byte order mark", "text"),
        (b"text with a NUL\x00 byte", "base64"),
        (b"", "text"),
    ],
    ids=["damaged-pdf", "ascii-not-a-pdf", "bom", "nul", "empty"],
)
def test_the_form_follows_the_content(content: bytes, form: str) -> None:
    """A ``MessagePartBody`` built here is an input of the test, not an answer from Gmail."""
    body = MessagePartBody(size=len(content), data=b64url(content))
    read = decode_attachment(body, endpoint=ENDPOINT, id=ATTACHMENT)
    assert read.form == form
    assert read.content == content
    assert (read.data is not None) == (form == "base64")
    if form == "text":
        assert read.text == content.decode("utf-8-sig")


def test_data_that_is_not_base64url_is_gmail_s_fault_named() -> None:
    """A ``MessagePartBody`` built here is an input of the test, not an answer from Gmail."""
    body = MessagePartBody(size=3, data="a")
    with pytest.raises(ValidationError, match=rf"^google-mail {ENDPOINT}: attachment {ATTACHMENT}"):
        decode_attachment(body, endpoint=ENDPOINT, id=ATTACHMENT)


def test_the_bytes_stay_out_of_every_json_answer() -> None:
    """A model built here is an input of the test, not an answer from Gmail."""
    read = AttachmentContent(size=3, form="text", text="abc", data=None, content=b"abc")
    assert json.loads(read.model_dump_json()) == {
        "size": 3,
        "form": "text",
        "text": "abc",
        "data": None,
    }
    assert "content" not in AttachmentContent.model_json_schema(mode="serialization")["properties"]
    assert "abc" not in repr(read).replace("text='abc'", "")


@pytest.mark.anyio
async def test_get_attachment_over_mcp(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    content = tiny_pdf(["Over MCP"])
    served(respx_mock, content)
    payload = await mcp_call(
        read_server,
        "google_mail_get_attachment",
        {"account": DEMO, "message_id": MESSAGE, "id": ATTACHMENT},
    )
    assert payload["data"] == {
        "size": len(content),
        "form": "pdf",
        "text": "Over MCP",
        "data": None,
    }
    assert payload["meta"]["request"] == {"account": DEMO, "messageId": MESSAGE, "id": ATTACHMENT}


def test_get_attachment_has_a_cap_of_its_own_with_a_note() -> None:
    cap = tasks.MCP_CAPS["get_attachment"]
    assert "no start to resume with" in (cap.note or "")


# The composed message: its parts -----------------------------------------------------

NOTE = {"filename": "note.txt", "mime_type": "text/plain", "data": b64url(b"See you!\n")}
"""A file as an MCP client sends it, a JSON object; from Python an ``OutgoingAttachment``."""
PDF = tiny_pdf(["xippios-live attachment"])
INVOICE = OutgoingAttachment(
    filename="Rechnung ü.pdf",
    mime_type="application/pdf",
    data=base64.b64encode(PDF).decode("ascii"),
)


def decoded(raw: str) -> EmailMessage:
    """``raw`` read back: base64url, its padding restored, then the RFC 2822 text."""
    data = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    message = email.message_from_bytes(data, policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    return message


def test_a_message_with_html_and_files_is_sent_as_its_parts(
    replay_fixture: ReplayFixture,
) -> None:
    """The decoded ``raw`` holds the text and the HTML as alternatives, then each file."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("send_message", "ok")
    W.send_message(
        DEMO,
        to=[OWN],
        subject=f"{MARK} attached",
        body=BODY,
        html=HTML,
        attachments=[NOTE, INVOICE],
        confirm=True,
    )
    message = decoded(sent_bodies(route)[-1]["raw"])
    assert message.get_content_type() == "multipart/mixed"
    alternative, note, invoice = message.iter_parts()
    assert alternative.get_content_type() == "multipart/alternative"
    text, html = alternative.iter_parts()
    assert (text.get_content_type(), html.get_content_type()) == ("text/plain", "text/html")
    assert text.get_content().replace("\r\n", "\n") == BODY + "\n"
    assert html.get_content().replace("\r\n", "\n") == HTML + "\n"
    assert (note.get_filename(), note.get_content_type()) == ("note.txt", "text/plain")
    assert note.get_payload(decode=True) == b"See you!\n"
    assert (invoice.get_filename(), invoice.get_content_type()) == (
        "Rechnung ü.pdf",
        "application/pdf",
    )
    assert invoice.get_payload(decode=True) == PDF
    assert invoice["Content-Transfer-Encoding"] == "base64"
    pdf = invoice.get_payload(decode=True)
    assert isinstance(pdf, bytes)
    reader = PdfReader(io.BytesIO(pdf))
    assert reader.pages[0].extract_text() == "xippios-live attachment"


def test_a_message_without_html_or_files_stays_one_text_part(
    replay_fixture: ReplayFixture,
) -> None:
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("send_message", "ok")
    tasks_write.send_message(DEMO, to=[OWN], subject=f"{MARK} send", body=BODY, confirm=True)
    assert decoded(sent_bodies(route)[-1]["raw"]).get_content_type() == "text/plain"


@pytest.mark.parametrize("name", ["create_draft", "send_message", "update_draft"])
def test_a_preview_names_each_file_and_the_html_part(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, name: str
) -> None:
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_draft", "ok")
    draft = json.loads(load_fixture(fixture_path(FIXTURES, "get_draft", "ok")).response.body)
    task: Any = getattr(tasks_write, name)
    by_id = (draft["id"],) if name == "update_draft" else ()
    result = task(
        DEMO,
        *by_id,
        to=[OWN],
        subject=f"{MARK} attached",
        body=BODY,
        html=HTML,
        attachments=[NOTE, INVOICE],
    )
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert (preview.has_text, preview.has_html) == (True, True)
    assert preview.attachments == [
        AttachedFile(filename="note.txt", mime_type="text/plain", size=9),
        AttachedFile(filename="Rechnung ü.pdf", mime_type="application/pdf", size=len(PDF)),
    ]
    request = result.meta.request
    assert request["attachments"] == [
        {"filename": "note.txt", "mime_type": "text/plain"},
        {"filename": "Rechnung ü.pdf", "mime_type": "application/pdf"},
    ]
    dumped = result.meta.model_dump_json()
    assert "html" not in request, "the HTML part is the message's body"
    assert NOTE["data"] not in dumped, "never a file's content"
    assert "<b>" not in dumped


def test_a_preview_without_files_names_none(respx_mock: respx.MockRouter) -> None:
    result = tasks_write.send_message(DEMO, to=[OWN], subject=f"{MARK} send", body=BODY)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert (preview.has_text, preview.has_html, preview.attachments) == (True, False, [])
    assert "attachments" not in result.meta.request
    assert not respx_mock.calls


@pytest.mark.parametrize(
    "data",
    [
        base64.b64encode(b"\xfb\xff hello").decode(),
        base64.urlsafe_b64encode(b"\xfb\xff hello").decode(),
        base64.urlsafe_b64encode(b"\xfb\xff hello").decode().rstrip("="),
    ],
    ids=["standard", "url-safe", "unpadded"],
)
def test_a_file_s_data_takes_either_alphabet_with_or_without_padding(
    respx_mock: respx.MockRouter, data: str
) -> None:
    file = {"filename": "f.bin", "mime_type": "application/octet-stream", "data": data}
    preview = W.create_draft(DEMO, to=[OWN], subject="s", body="b", attachments=[file]).data
    assert isinstance(preview, ComposePreview)
    assert preview.attachments[0].size == len(b"\xfb\xff hello")
    assert not respx_mock.calls


@pytest.mark.anyio
async def test_a_preview_over_mcp_names_the_files(respx_mock: respx.MockRouter) -> None:
    payload = await mcp_call(
        write_server,
        "google_mail_send_message",
        {
            "account": DEMO,
            "to": [OWN],
            "subject": f"{MARK} send",
            "body": BODY,
            "html": HTML,
            "attachments": [NOTE],
        },
    )
    data = payload["data"]
    assert data["attachments"] == [{"filename": "note.txt", "mime_type": "text/plain", "size": 9}]
    assert (data["has_text"], data["has_html"]) == (True, True)
    assert not respx_mock.calls


def _send(**given: Any) -> Callable[[], Any]:
    return lambda: W.send_message(DEMO, to=[OWN], subject="s", body="b", **given)


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (_send(attachments=NOTE), r"^attachments takes a list of files"),
        (_send(attachments=[3]), r"^attachments\[0\] is a file with filename, mime_type and data"),
        (
            _send(attachments=[{"filename": "a.txt", "mime_type": "text/plain"}]),
            r"^attachments\[0\]\.data: Field required",
        ),
        (_send(attachments=[NOTE | {"size": 9}]), r"^attachments\[0\]\.size: Extra inputs"),
        (_send(attachments=[NOTE | {"filename": " "}]), r"^attachments\[0\]\.filename is the"),
        (
            _send(attachments=[NOTE, NOTE | {"filename": "a\r\nBcc: x"}]),
            r"^attachments\[1\]\.filename holds no line break",
        ),
        (_send(attachments=[NOTE | {"mime_type": "pdf"}]), r"^attachments\[0\]\.mime_type is a"),
        (
            _send(attachments=[NOTE | {"mime_type": "text/plain; charset=utf-8"}]),
            r"^attachments\[0\]\.mime_type is a media type, type/subtype without parameters",
        ),
        (
            _send(attachments=[NOTE | {"mime_type": "message/rfc822"}]),
            r"^attachments\[0\]\.mime_type is 'message/rfc822', a MIME container",
        ),
        (_send(attachments=[NOTE | {"data": "not base64!"}]), r"^attachments\[0\]\.data is the"),
        (_send(attachments=[NOTE | {"data": "abcde"}]), r"^attachments\[0\]\.data is the"),
        (_send(html=b"<p>x</p>"), r"^html is the message's HTML part as text, not bytes"),
    ],
)
def test_a_bad_file_or_html_is_refused_before_any_request(
    respx_mock: respx.MockRouter, call: Callable[[], Any], message: str
) -> None:
    with pytest.raises(InvalidRequestError, match=message) as info:
        call()
    assert info.value.message.endswith(". Nothing was sent.")
    assert not respx_mock.calls


# A domain outside ASCII --------------------------------------------------------------


def test_a_domain_outside_ascii_goes_out_in_its_idna_form(
    replay_fixture: ReplayFixture,
) -> None:
    """The row's proof: a recipient on ``bücher.example`` is sent as ``xn--bcher-kva.example``."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("send_message", "ok")
    to = ["Jürgen <j@Bücher.example>", "j@faß.example"]
    preview = tasks_write.send_message(DEMO, to=to, subject="s", body="b").data
    assert isinstance(preview, ComposePreview)
    shown = {header.name: header.value for header in preview.headers}
    assert shown["To"] == "Jürgen <j@xn--bcher-kva.example>, j@xn--fa-hia.example"
    tasks_write.send_message(DEMO, to=to, subject="s", body="b", confirm=True)
    sent = decoded(sent_bodies(route)[-1]["raw"])
    assert sent["To"] == "Jürgen <j@xn--bcher-kva.example>, j@xn--fa-hia.example"


def test_the_idna_form_is_uts_46_and_idna_2008() -> None:
    """``ß`` stays a letter of its own, as IDNA 2008 has it, where IDNA 2003 maps it to ss."""
    (address,) = addresses("cc", ["j@straße.example"], required=False)
    assert address.domain == "xn--strae-oqa.example"


def test_a_domain_that_is_no_internationalized_name_is_refused(
    respx_mock: respx.MockRouter,
) -> None:
    with pytest.raises(InvalidRequestError, match=r"^bcc: the domain of an address is not a valid"):
        W.send_message(DEMO, to=[OWN], subject="s", body="b", bcc=["j@bücher-.example"])
    assert not respx_mock.calls


# The bound of 500 recipients ---------------------------------------------------------


def recipients(count: int) -> dict[str, list[str]]:
    """``count`` addresses split over To, Cc and Bcc."""
    every = [f"r{n}@example.com" for n in range(count)]
    return {"to": every[:200], "cc": every[200:400], "bcc": every[400:]}


@pytest.mark.parametrize("name", ["create_draft", "send_message", "update_draft"])
def test_500_recipients_are_taken_and_501_refused_before_any_request(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, name: str
) -> None:
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_draft", "ok")
    draft = json.loads(load_fixture(fixture_path(FIXTURES, "get_draft", "ok")).response.body)
    task: Any = getattr(tasks_write, name)
    by_id = (draft["id"],) if name == "update_draft" else ()
    assert MAX_RECIPIENTS == 500
    with pytest.raises(InvalidRequestError) as info:
        task(DEMO, *by_id, subject="s", body="b", **recipients(501), confirm=True)
    assert info.value.message == (
        "to, cc and bcc hold 501 recipients together; Gmail takes 500 a message at most, so "
        "send several messages. Nothing was sent."
    )
    assert not respx_mock.calls
    preview = task(DEMO, *by_id, subject="s", body="b", **recipients(500)).data
    assert isinstance(preview, ComposePreview)
    shown = {header.name: header.value for header in preview.headers}
    assert sum(len(shown[name].split(", ")) for name in ("To", "Cc", "Bcc")) == 500


# send_draft's preview of a stored draft's files and HTML -----------------------------


def test_send_draft_s_preview_names_a_draft_s_files_and_its_missing_text(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/103.

    NOT RECORDED: ``get_draft/ok`` changed in memory, its message's payload replaced by an
    HTML part and a PDF held as an attachment, in the shape of ``schemas.MessagePart``, for a
    form of draft that was not recorded (conventions §10, kind 4).
    """
    replay_fixture("oauth2_token", "write")
    stored = json.loads(load_fixture(fixture_path(FIXTURES, "get_draft", "ok")).response.body)
    headers = stored["message"]["payload"]["headers"]
    stored["message"]["payload"] = {
        "partId": "",
        "mimeType": "multipart/mixed",
        "filename": "",
        "headers": headers,
        "body": {"size": 0},
        "parts": [
            {
                "partId": "0",
                "mimeType": "text/html",
                "filename": "",
                "headers": [{"name": "Content-Type", "value": 'text/html; charset="UTF-8"'}],
                "body": {"size": len(HTML), "data": b64url(HTML.encode())},
            },
            {
                "partId": "1",
                "mimeType": "application/pdf",
                "filename": "invoice.pdf",
                "headers": [{"name": "Content-Type", "value": "application/pdf"}],
                "body": {"size": 862, "attachmentId": "att-1"},
            },
        ],
    }
    respx_mock.get(url__startswith=f"{BASE}/drafts/{stored['id']}").mock(
        return_value=httpx.Response(200, json=stored)
    )
    preview = tasks_write.send_draft(DEMO, stored["id"]).data
    assert isinstance(preview, ComposePreview)
    assert (preview.has_text, preview.has_html) == (False, True)
    assert (preview.body_lines, preview.body_line_count) == ([], 0)
    assert preview.attachments == [
        AttachedFile(filename="invoice.pdf", mime_type="application/pdf", size=862)
    ]


def test_send_draft_s_preview_of_a_plain_draft_has_text_and_no_files(
    replay_fixture: ReplayFixture,
) -> None:
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_draft", "ok")
    stored = json.loads(load_fixture(fixture_path(FIXTURES, "get_draft", "ok")).response.body)
    preview = tasks_write.send_draft(DEMO, stored["id"]).data
    assert isinstance(preview, ComposePreview)
    assert (preview.has_text, preview.has_html, preview.attachments) == (True, False, [])
