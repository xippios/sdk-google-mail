"""The sender of a composing task, ``send_as_email`` (https://github.com/xippios/sdk-google-mail/issues/150).

``create_draft``, ``update_draft`` and ``send_message`` take one bare address that the mailbox
sends as, its primary address or an alias that Gmail holds as ``accepted``, by the rules of
https://github.com/xippios/sdk-google-mail/issues/179, points (b) to (e): a display name or a
line break is refused before any request; the mailbox's send-as list is read, 1 unit, in the
place of the account's address, and an address that it lacks, or holds as an alias not
accepted, is refused after that read; the From is built from the row, its ``display_name`` and
its ``send_as_email``; an update that names no sender keeps the From of its draft where it
names one address; a reply writes no From unless a sender is given.

The tests replay ``list_send_as/ok``, demo's list of 2026-12-23, its primary address with no
name and an accepted alias, each under a placeholder of its own, read from the fixture and
never pinned; ``get_profile/ok`` and the draft and write recordings of the other test modules
serve the reads and the writes around it. The recordings of 2026-12-23, one run of the demo
account under its write grant, hold a chosen sender through every task that writes or reads
it, in this order: the preview of a draft from the alias (``create_draft/alias_preview``), the
draft (``create_draft/alias``, the list, and ``create_draft/alias_2``) and its read
(``get_draft/alias``), its update that names no sender (``update_draft/alias``, the draft's
headers, and ``update_draft/alias_2``) and its read (``get_draft/alias_updated``), its send
(``send_draft/alias``), the sent message's read (``get_message/alias``) and trash
(``trash_message/alias``), then a message from the alias (``send_message/alias`` and
``send_message/alias_2``), its read (``get_message/alias_sent``) and trash
(``trash_message/alias_sent``). The recorder writes every address of a message as
``user@example.com``, so a read back names the sender as it names any address; the address
that went out is compared at runtime by the live test. A form of the list or of a draft that was not
recorded, an alias not accepted or a name with a line break, is built from a recording and
names its kind (conventions §10), and a row handed to the composer is an input of its test.
"""

import base64
import email
import email.policy
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from email.headerregistry import Address
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import InvalidRequestError, ValidationError
from xippios.core.testing import (
    ReplayFixture,
    fixture_path,
    load_fixture,
    mcp_call,
    sent_bodies,
)

from xippios.google.mail import tasks, tasks_write
from xippios.google.mail._client import DEMO, SOURCE, client_for
from xippios.google.mail._compose import (
    POLICY,
    addresses,
    check_sender,
    compose,
    encode_raw,
    preview_headers,
    sender_address,
)
from xippios.google.mail.mcp_write import server as write_server
from xippios.google.mail.models import (
    ComposePreview,
    DecodedDraft,
    DecodedMessage,
    Draft,
    Message,
    SendAs,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
OWN = "user@example.com"
"""Demo's address as every fixture holds it, scrubbed: the one recipient of a recording."""
MARK = "xippios-live"
BODY = "Hello from the sender tests.\nA second line."
SUBJECT = f"{MARK} alias"
SEND_AS_LIST = "gmail.users.settings.sendAs.list"
GET_PROFILE = "gmail.users.getProfile"
DRAFTS_GET = "gmail.users.drafts.get"
MESSAGES_GET = "gmail.users.messages.get"
SENDER_READ = (
    "The mailbox's send-as list was read, one settings.sendAs.list request of 1 quota unit, "
    "and nothing was written."
)
DRAFT_THEN_LIST = (
    "The draft and the mailbox's send-as list were read, a drafts.get of 60 quota units and a "
    "settings.sendAs.list of 1, and nothing was written."
)
HEADERS_THEN_LIST = (
    "The draft's headers and the mailbox's send-as list were read, a drafts.get of 20 quota "
    "units and a settings.sendAs.list of 1, and nothing was written."
)
ORIGINAL_THEN_LIST = (
    "The original's headers and the mailbox's send-as list were read, a messages.get of 20 "
    "quota units and a settings.sendAs.list of 1, and nothing was written."
)
DRAFT_ORIGINAL_THEN_LIST = (
    "The draft, the original's headers and the mailbox's send-as list were read, a drafts.get "
    "of 60 quota units, a messages.get of 20 and a settings.sendAs.list of 1, and nothing was "
    "written."
)
COMPOSING = ("create_draft", "send_message", "update_draft")
LISTING = "list_send_as (over MCP, the tool google_mail_list_send_as on the read server)"
"""How a refusal of a sender names the list to choose from: the task, then its MCP tool, which
the read server serves, since the write tools that refuse serve no list (conventions §8)."""
ANOTHER_SENDER = (
    "The draft's From is another address than the account's, and an update that names "
    "in_reply_to_message_id writes no From unless send_as_email is given, so Gmail sets the "
    "account's address; give send_as_email to keep the draft's sender."
)
"""The warning of an update that names an original and no sender, of a draft from another
address than the account's."""


def answer(endpoint: str, case: str) -> Any:
    """The recorded answer's JSON."""
    return json.loads(load_fixture(fixture_path(FIXTURES, endpoint, case)).response.body)


def recorded_rows() -> list[dict[str, Any]]:
    """The rows of ``list_send_as/ok`` as Gmail sent them, the scrub's placeholders in them."""
    rows: list[dict[str, Any]] = answer("list_send_as", "ok")["sendAs"]
    return rows


def primary_row() -> dict[str, Any]:
    """The recorded list's primary address."""
    return next(row for row in recorded_rows() if row.get("isPrimary") is True)


def alias_row() -> dict[str, Any]:
    """The recorded list's first alias that Gmail holds as ``accepted``."""
    return next(
        row
        for row in recorded_rows()
        if row.get("isPrimary") is not True and row.get("verificationStatus") == "accepted"
    )


def from_of(row: dict[str, Any]) -> str:
    """The From that a row's name and address make, as a preview shows it decoded."""
    name = row.get("displayName") or ""
    return str(Address(display_name=name, addr_spec=row["sendAsEmail"]))


def decoded(raw: str) -> EmailMessage:
    """``raw`` read back: base64url, its padding restored, then the RFC 2822 text."""
    data = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    message = email.message_from_bytes(data, policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    return message


def gmail_calls(respx_mock: respx.MockRouter) -> list[str]:
    """What went to Gmail, by method and path; the token request left out."""
    return [
        f"{call.request.method} {call.request.url.path.removeprefix('/gmail/v1/users/me/')}"
        for call in respx_mock.calls
        if call.request.url.host == "gmail.googleapis.com"
    ]


def shown(preview: ComposePreview) -> list[tuple[str, str]]:
    return [(header.name, header.value) for header in preview.headers]


def draft_id() -> str:
    """The id of ``get_draft/ok``'s draft, which ``update_draft/ok`` changed."""
    return str(answer("get_draft", "ok")["id"])


def compose_call(name: str, **kwargs: Any) -> Any:
    """``name``'s call with a marked subject and a body to demo, ``update_draft`` on
    ``get_draft/ok``'s draft."""
    task = getattr(tasks_write, name)
    given = {"to": [OWN], "subject": SUBJECT, "body": BODY, **kwargs}
    if name == "update_draft":
        return task(DEMO, draft_id(), **given)
    return task(DEMO, **given)


def serve_list(respx_mock: respx.MockRouter, changed: dict[str, Any]) -> respx.Route:
    """Answer the send-as list with ``list_send_as/ok``, its alias's row then ``changed``.

    NOT RECORDED: ``list_send_as/ok`` changed in memory, its accepted alias's row given the
    fields of ``changed``, for a form of the list that demo's mailbox does not hold
    (conventions §10, kind 4).
    """
    listing = answer("list_send_as", "ok")
    for row in listing["sendAs"]:
        if row["sendAsEmail"] == alias_row()["sendAsEmail"]:
            row.update(changed)
    return respx_mock.get(f"{BASE}/settings/sendAs").mock(
        return_value=httpx.Response(200, json=listing)
    )


def draft_from(sender: str) -> dict[str, Any]:
    """``get_draft/ok``'s draft with ``sender`` as its From.

    NOT RECORDED: ``get_draft/ok`` changed in memory, the From of its message's headers
    ``sender``, a draft written from another address of the mailbox, which demo's recordings
    do not hold (conventions §10, kind 4).
    """
    draft: dict[str, Any] = answer("get_draft", "ok")
    headers = draft["message"]["payload"]["headers"]
    for header in headers:
        if header["name"].lower() == "from":
            header["value"] = sender
    return draft


def serve_draft(respx_mock: respx.MockRouter, draft: dict[str, Any]) -> respx.Route:
    """Answer every read of the draft's path with ``draft``, built by ``draft_from``.

    NOT RECORDED: ``draft_from``'s draft, served at its own path (conventions §10, kind 4).
    """
    return respx_mock.get(url__startswith=f"{BASE}/drafts/{draft['id']}").mock(
        return_value=httpx.Response(200, json=draft)
    )


# Refused before any request -------------------------------------------------------------

BARE = r"^send_as_email is one bare address, e\.g\. 'alias@example\.com', without a display name"
TEXT = r"^send_as_email is one bare address that the mailbox sends as, e\.g\. 'alias@example\.com'"
BREAK = r"^send_as_email must not hold a line break"


@pytest.mark.parametrize("name", COMPOSING)
@pytest.mark.parametrize("confirm", [False, True])
@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("Sales <sales@example.org>", BARE),
        ('"Sales" <sales@example.org>', BARE),
        ("<sales@example.org>", BARE),
        ("sales@example.org, other@example.org", BARE),
        ("sales", BARE),
        ("sales@", BARE),
        ("sales@example.org (Sales)", BARE),
        ("sales@example.org\nBcc: other@example.org", BREAK),
        ("sales@example.org\r\n", BREAK),
        ("sales@example.org\u2028", BREAK),
        ("", TEXT),
        ("   ", TEXT),
        (3, TEXT),
        (["sales@example.org"], TEXT),
    ],
    ids=[
        "name",
        "quoted-name",
        "angle-brackets",
        "two",
        "no-domain",
        "empty-domain",
        "comment",
        "header-injection",
        "crlf",
        "line-separator",
        "empty",
        "blank",
        "number",
        "list",
    ],
)
def test_a_sender_that_is_not_one_bare_address_is_refused_before_any_request(
    respx_mock: respx.MockRouter, name: str, confirm: bool, value: object, message: str
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/179, point (b): the From's name comes
    from the send-as list, never from the caller's text, and the refusal names the argument,
    never the value."""
    with pytest.raises(InvalidRequestError, match=message) as info:
        compose_call(name, send_as_email=value, confirm=confirm)
    assert info.value.message.endswith(". Nothing was sent.")
    assert info.value.source == SOURCE
    assert "example.org" not in info.value.message, "no address of the value"
    assert not respx_mock.calls


def test_check_sender_takes_one_bare_address_and_none() -> None:
    """The address as given, its outer blanks left out; ``None``, no sender. Each value is an
    input of the test, not an answer from Gmail."""
    assert check_sender(None) is None
    assert check_sender("sales@example.com") == "sales@example.com"
    assert check_sender("  Sales@Example.com ") == "Sales@Example.com"


@pytest.mark.parametrize("value", ["", "Sales <sales@example.org>"], ids=["no-text", "not-bare"])
def test_a_sender_refused_before_any_request_names_the_list_s_tool(value: str) -> None:
    """Conventions §8: a refusal that names the list task names its MCP tool too, and the
    refusal of an address that the list lacks names both alike
    (``test_an_address_the_list_lacks_is_refused_after_its_read``). Each value is an input of
    the test, not an answer from Gmail."""
    with pytest.raises(InvalidRequestError) as info:
        check_sender(value)
    assert LISTING in info.value.message
    assert "example.org" not in info.value.message


# The preview reads the send-as list in the place of the account's address ---------------


@pytest.mark.parametrize("name", ["create_draft", "send_message"])
def test_a_preview_with_a_sender_reads_the_send_as_list_and_shows_its_row(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, name: str
) -> None:
    """The list, 1 unit, in the place of ``users.getProfile``: ``from_`` is the row's address
    and the From header its name and address; nothing else is sent."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    alias = alias_row()
    result = compose_call(name, send_as_email=alias["sendAsEmail"])
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [SEND_AS_LIST]
    assert preview.from_ == alias["sendAsEmail"]
    assert shown(preview) == [("From", from_of(alias)), ("To", OWN), ("Subject", SUBJECT)]
    assert gmail_calls(respx_mock) == ["GET settings/sendAs"]
    assert result.meta.request == {
        "account": DEMO,
        "to": [OWN],
        "subject": SUBJECT,
        "send_as_email": alias["sendAsEmail"],
    }


def test_the_primary_address_with_no_name_is_written_bare(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Point (c): an empty ``display_name`` writes the bare address, so the From carries no
    empty quotes."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    primary = primary_row()
    assert not primary.get("displayName"), "the recording's primary has no name"
    preview = compose_call("create_draft", send_as_email=primary["sendAsEmail"]).data
    assert isinstance(preview, ComposePreview)
    assert preview.from_ == primary["sendAsEmail"]
    assert shown(preview)[0] == ("From", primary["sendAsEmail"])


def test_the_sender_is_matched_without_regard_to_case_and_written_as_listed(
    replay_fixture: ReplayFixture,
) -> None:
    """Point (b): ``SEND-AS-2@EXAMPLE.COM`` names the row of ``send-as-2@example.com``, and the
    From takes the row's address as Gmail lists it."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    alias = alias_row()
    preview = compose_call("send_message", send_as_email=alias["sendAsEmail"].upper()).data
    assert isinstance(preview, ComposePreview)
    assert preview.from_ == alias["sendAsEmail"]
    assert shown(preview)[0] == ("From", from_of(alias))


@pytest.mark.parametrize(
    ("name", "confirm", "said"),
    [
        ("create_draft", False, SENDER_READ),
        ("create_draft", True, SENDER_READ),
        ("send_message", False, SENDER_READ),
        ("send_message", True, SENDER_READ),
        ("update_draft", False, DRAFT_THEN_LIST),
        ("update_draft", True, HEADERS_THEN_LIST),
    ],
)
def test_an_address_the_list_lacks_is_refused_after_its_read(
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    name: str,
    confirm: bool,
    said: str,
) -> None:
    """Point (b) and conventions §5: the refusal words each read that the call sent, an
    update's of its draft before the list's, says that nothing was written, names
    ``list_send_as``, and names no address; no write is sent.

    NOT RECORDED as such: ``get_draft/ok``, recorded with ``format=full``, answers the
    confirmed update's ``format=metadata`` read of the same draft, whose ``threadId`` and
    headers, all the call reads, the two forms hold alike (conventions §10, kind 3).
    """
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    if name == "update_draft":
        replay_fixture("get_draft", "ok")
    with pytest.raises(InvalidRequestError) as info:
        compose_call(name, send_as_email="nobody@example.org", confirm=confirm)
    text = info.value.message
    assert text.startswith(
        "send_as_email is not an address that account demo sends as: the mailbox's send-as "
        f"list holds it neither as its primary address nor as an alias; {LISTING} lists them"
    )
    assert text.endswith(said)
    assert "example.org" not in text
    assert all(call.startswith("GET ") for call in gmail_calls(respx_mock)), "no write"
    assert gmail_calls(respx_mock)[-1] == "GET settings/sendAs"


@pytest.mark.parametrize(
    ("name", "confirm", "said"),
    [
        ("create_draft", False, ORIGINAL_THEN_LIST),
        ("send_message", True, ORIGINAL_THEN_LIST),
        ("update_draft", False, DRAFT_ORIGINAL_THEN_LIST),
        ("update_draft", True, ORIGINAL_THEN_LIST),
    ],
)
def test_a_reply_s_refused_sender_words_the_original_s_read_too(
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    name: str,
    confirm: bool,
    said: str,
) -> None:
    """Point (b) and conventions §5: a reply reads its original's headers before the list, and
    an update's preview its draft before both, so the refusal words those reads too; an
    update that names an original reads no draft when confirmed."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("create_draft", "reply")
    replay_fixture("list_send_as", "ok")
    if name == "update_draft" and not confirm:
        replay_fixture("get_draft", "ok")
    original = answer("create_draft", "reply")["id"]
    with pytest.raises(InvalidRequestError) as info:
        compose_call(
            name,
            in_reply_to_message_id=original,
            send_as_email="nobody@example.org",
            confirm=confirm,
        )
    text = info.value.message
    assert text.startswith("send_as_email is not an address that account demo sends as")
    assert text.endswith(said)
    assert "example.org" not in text
    calls = gmail_calls(respx_mock)
    assert all(call.startswith("GET ") for call in calls), "no write"
    assert calls[-2:] == [f"GET messages/{original}", "GET settings/sendAs"]


@pytest.mark.parametrize("status", ["pending", None])
def test_an_alias_that_gmail_has_not_accepted_is_refused_after_the_read(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, status: str | None
) -> None:
    """Point (b): Gmail sends from the primary address and from an ``accepted`` alias alone,
    so an alias ``pending``, or with no status, is refused, naming its status; see
    ``serve_list`` for the list served (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "write")
    serve_list(respx_mock, {"verificationStatus": status})
    alias = alias_row()
    with pytest.raises(InvalidRequestError) as info:
        compose_call("send_message", send_as_email=alias["sendAsEmail"], confirm=True)
    text = info.value.message
    said = "whose verification status is pending" if status else "with no verification status"
    assert text.startswith(
        f"send_as_email names an alias of account demo {said}, not accepted, so Gmail does not "
        "send from it; list_send_as"
    )
    assert text.endswith(SENDER_READ)
    assert alias["sendAsEmail"] not in text
    assert gmail_calls(respx_mock) == ["GET settings/sendAs"]


def test_a_preview_with_a_sender_states_when_the_list_was_read(
    replay_fixture: ReplayFixture, dated: Callable[..., None]
) -> None:
    """Conventions §4: the list's answer, the one the preview read; the time is an input of
    the test, not an answer from Gmail."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    at = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    dated("settings_send_as_list", at)
    result = compose_call("create_draft", send_as_email=alias_row()["sendAsEmail"])
    assert result.meta.retrieved_at == at


@pytest.mark.anyio
async def test_a_preview_with_a_sender_over_mcp_shows_the_row(
    replay_fixture: ReplayFixture,
) -> None:
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    alias = alias_row()
    payload = await mcp_call(
        write_server,
        "google_mail_create_draft",
        {
            "account": DEMO,
            "to": [OWN],
            "subject": SUBJECT,
            "body": BODY,
            "send_as_email": alias["sendAsEmail"],
        },
    )
    data = payload["data"]
    assert data["performed"] is False
    assert (data["from_"], data["reads"]) == (alias["sendAsEmail"], [SEND_AS_LIST])
    assert data["headers"][0] == {"name": "From", "value": from_of(alias)}


# Confirmed: the list's read, then the write with the row's From -------------------------


@pytest.mark.parametrize(
    ("name", "case", "write"),
    [
        ("create_draft", "ok", "POST drafts"),
        ("send_message", "ok", "POST messages/send"),
    ],
)
def test_a_confirmed_call_with_a_sender_writes_the_row_s_from(
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    dated: Callable[..., None],
    name: str,
    case: str,
    write: str,
) -> None:
    """One request more than without a sender, the list's, which the confirmed call reads
    again rather than trust a preview's; the From is the row's name and address, and
    ``meta.retrieved_at`` the list's answer, the one read (conventions §4). The recorded
    write's request holds ``REDACTED`` in the place of its ``raw``, so what was sent is read
    from the route; the time is an input of the test, not an answer from Gmail."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    route = replay_fixture(name, case)
    at = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
    dated("settings_send_as_list", at)
    alias = alias_row()
    result = compose_call(name, send_as_email=alias["sendAsEmail"], confirm=True)
    assert isinstance(result.data, Draft | Message)
    assert gmail_calls(respx_mock) == ["GET settings/sendAs", write]
    sent = sent_bodies(route)[-1]
    message = decoded(sent.get("message", sent)["raw"])
    (sender,) = message["From"].addresses
    assert (sender.display_name, sender.addr_spec) == (
        alias.get("displayName") or "",
        alias["sendAsEmail"],
    )
    assert (message["To"], message["Subject"]) == (OWN, SUBJECT)
    assert result.meta.request["send_as_email"] == alias["sendAsEmail"]
    assert result.meta.retrieved_at == at


def test_an_update_with_a_sender_writes_the_row_s_from_in_the_place_of_the_draft_s(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The preview reads the draft, then the list in the place of the account's address; the
    confirmed call reads the draft's headers, then the list, then writes the row's From.

    NOT RECORDED as such: ``get_draft/ok``, recorded with ``format=full``, answers the
    confirmed call's ``format=metadata`` read of the same draft, whose ``threadId`` and
    headers, all the call reads, the two forms hold alike (conventions §10, kind 3).
    """
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_draft", "ok")
    replay_fixture("list_send_as", "ok")
    alias = alias_row()
    preview = compose_call("update_draft", send_as_email=alias["sendAsEmail"]).data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [DRAFTS_GET, SEND_AS_LIST]
    assert preview.from_ == alias["sendAsEmail"]
    assert shown(preview)[0] == ("From", from_of(alias)), "the row's, not the draft's"
    route = replay_fixture("update_draft", "ok")
    previewed = len(gmail_calls(respx_mock))
    result = compose_call("update_draft", send_as_email=alias["sendAsEmail"], confirm=True)
    assert isinstance(result.data, Draft)
    assert gmail_calls(respx_mock)[previewed:] == [
        f"GET drafts/{draft_id()}",
        "GET settings/sendAs",
        f"PUT drafts/{draft_id()}",
    ]
    message = decoded(sent_bodies(route)[-1]["message"]["raw"])
    assert message["From"] == from_of(alias)


# What an update keeps, and what a reply writes ------------------------------------------


@pytest.mark.usefixtures("profile")
def test_an_update_without_a_sender_keeps_the_draft_s_other_address(
    respx_mock: respx.MockRouter, replay_fixture: ReplayFixture
) -> None:
    """Point (d): a draft written from another address of the mailbox keeps that From, name
    and address, with no request more; the preview shows it and its address as ``from_``,
    beside the account's address that it read as before. See ``draft_from`` and
    ``serve_draft`` for the draft served (conventions §10, kind 4)."""
    stored = draft_from("Sales Desk <sales@example.com>")
    serve_draft(respx_mock, stored)
    preview = compose_call("update_draft").data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [DRAFTS_GET, GET_PROFILE]
    assert preview.from_ == "sales@example.com"
    assert shown(preview)[0] == ("From", "Sales Desk <sales@example.com>")
    assert preview.warnings == []
    route = replay_fixture("update_draft", "ok")
    previewed = len(gmail_calls(respx_mock))
    compose_call("update_draft", confirm=True)
    assert gmail_calls(respx_mock)[previewed:] == [
        f"GET drafts/{draft_id()}",
        f"PUT drafts/{draft_id()}",
    ]
    message = decoded(sent_bodies(route)[-1]["message"]["raw"])
    (sender,) = message["From"].addresses
    assert (sender.display_name, sender.addr_spec) == ("Sales Desk", "sales@example.com")


@pytest.mark.parametrize(
    ("stored", "kept"),
    [
        ("", None),
        ("not an address", None),
        ("a@example.com, b@example.com", None),
        ("Zoë <zoe@bücher.example>", ("Zoë", "zoe@xn--bcher-kva.example")),
    ],
    ids=["empty", "no-address", "two", "idna"],
)
@pytest.mark.usefixtures("profile")
def test_an_update_keeps_a_from_that_names_one_address_and_no_other(
    respx_mock: respx.MockRouter,
    replay_fixture: ReplayFixture,
    stored: str,
    kept: tuple[str, str] | None,
) -> None:
    """A stored From that names no single address is not written, and Gmail sets the
    account's; a domain outside ASCII goes out in its IDNA form, as a recipient's does. See
    ``draft_from`` and ``serve_draft`` for the draft served (conventions §10, kind 4)."""
    serve_draft(respx_mock, draft_from(stored))
    route = replay_fixture("update_draft", "ok")
    compose_call("update_draft", confirm=True)
    message = decoded(sent_bodies(route)[-1]["message"]["raw"])
    if kept is None:
        assert message["From"] is None
    else:
        (sender,) = message["From"].addresses
        assert (sender.display_name, sender.addr_spec) == kept


@pytest.mark.usefixtures("profile")
def test_an_update_that_names_an_original_warns_of_a_draft_from_another_address(
    respx_mock: respx.MockRouter, replay_fixture: ReplayFixture
) -> None:
    """Point (d): such an update reads no draft when confirmed and writes no From, so Gmail
    sets the account's address, and the preview warns of it without naming an address; a
    sender given keeps the draft's From out of it, and a draft from the account's address,
    in other letter cases, is no other sender. See ``draft_from`` and ``serve_draft`` for
    the drafts served (conventions §10, kind 4)."""
    replay_fixture("create_draft", "reply")
    original = answer("create_draft", "reply")["id"]
    route = serve_draft(respx_mock, draft_from("Sales Desk <sales@example.com>"))
    preview = compose_call("update_draft", in_reply_to_message_id=original).data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [DRAFTS_GET, MESSAGES_GET, GET_PROFILE]
    assert preview.warnings == [ANOTHER_SENDER]
    assert "From" not in dict(shown(preview)), "the update writes none"
    assert preview.from_ == OWN, "Gmail sets the account's address"
    route.mock(return_value=httpx.Response(200, json=draft_from(f"Demo <{OWN.upper()}>")))
    same = compose_call("update_draft", in_reply_to_message_id=original).data
    assert isinstance(same, ComposePreview)
    assert same.warnings == []
    route.mock(return_value=httpx.Response(200, json=draft_from("Sales Desk <sales@example.com>")))
    replay_fixture("list_send_as", "ok")
    alias = alias_row()
    chosen = compose_call(
        "update_draft", in_reply_to_message_id=original, send_as_email=alias["sendAsEmail"]
    ).data
    assert isinstance(chosen, ComposePreview)
    assert chosen.reads == [DRAFTS_GET, MESSAGES_GET, SEND_AS_LIST]
    assert chosen.warnings == []
    assert shown(chosen)[0] == ("From", from_of(alias))


def test_a_reply_with_a_sender_reads_the_original_then_the_list(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Point (e): a reply takes the row's From where a sender is given, after the original's
    read, which a reply makes first."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("create_draft", "reply")
    replay_fixture("list_send_as", "ok")
    original = answer("create_draft", "reply")["id"]
    alias = alias_row()
    preview = compose_call(
        "send_message",
        subject="",
        in_reply_to_message_id=original,
        send_as_email=alias["sendAsEmail"],
    ).data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [MESSAGES_GET, SEND_AS_LIST]
    assert shown(preview)[0] == ("From", from_of(alias))
    assert gmail_calls(respx_mock) == [f"GET messages/{original}", "GET settings/sendAs"]


# The composer's From, from a row -------------------------------------------------------


def row(name: str | None, address: str = "sales@example.com") -> SendAs:
    """A row of the send-as list with ``name`` and ``address``, an input of the test, not an
    answer from Gmail."""
    return SendAs(send_as_email=address, display_name=name)


def sent_from(sender: Address) -> Address:
    """The From of a message composed with ``sender``, read back from its ``raw``."""
    message = compose(
        to=addresses("to", [OWN], required=True), subject="s", body="b", sender=sender
    )
    data = encode_raw(message)
    assert data.isascii()
    (found,) = decoded(data)["From"].addresses
    assert isinstance(found, Address)
    return found


@pytest.mark.parametrize(
    ("name", "shown_name"),
    [
        ("Sales Desk", "Sales Desk"),
        ("Sales\nDesk", "Sales Desk"),
        ("Sales\r\nDesk\u2028East", "Sales Desk East"),
        ("Zoë Müller", "Zoë Müller"),
        ('Sales, "EU" (main)', 'Sales, "EU" (main)'),
        ("Ein sehr langer Name " * 6, ("Ein sehr langer Name " * 6).strip()),
        ("", ""),
        (None, ""),
        ("  ", ""),
    ],
    ids=["plain", "lf", "breaks", "non-ascii", "specials", "long", "empty", "none", "blank"],
)
def test_the_from_carries_the_row_s_name_on_one_line(name: str | None, shown_name: str) -> None:
    """Point (c): a line break in the name, which the library refuses in a header, is taken as
    a space; a name outside ASCII and one past a line's length go out in seven bits and read
    back the same; an empty name writes the bare address. The folding differs between Python
    versions, so this test runs on each that CI runs."""
    sender = sender_address(row(name))
    found = sent_from(sender)
    assert found.addr_spec == "sales@example.com"
    assert found.display_name == shown_name
    if not shown_name:
        message = compose(to=[found], subject="s", body="b", sender=sender)
        assert str(message["From"]) == "sales@example.com"


def test_a_row_whose_domain_is_outside_ascii_is_written_in_its_idna_form() -> None:
    assert sent_from(sender_address(row("Bücher", "verkauf@bücher.example"))).addr_spec == (
        "verkauf@xn--bcher-kva.example"
    )


@pytest.mark.parametrize("address", ["not an address", "a@example.com, b@example.com", "a@"])
def test_a_row_that_names_no_single_address_is_gmail_s_answer_refused(address: str) -> None:
    """The list's answer, not the caller's argument: core's ``ValidationError``."""
    with pytest.raises(
        ValidationError, match=r"^gmail\.users\.settings\.sendAs\.list answered a send_as_email"
    ):
        sender_address(row("Sales", address))


def test_a_message_without_a_sender_carries_no_from() -> None:
    """Gmail sets From for the account whose bearer sends; ``preview_headers`` shows From first
    where a message carries one. The addresses are inputs of the test, not answers from
    Gmail."""
    to = addresses("to", ["alice@example.com"], required=True)
    plain = compose(to=to, subject="s", body="b")
    assert plain["From"] is None
    chosen = compose(to=to, subject="s", body="b", sender=sender_address(row("Sales")))
    assert [header.name for header in preview_headers(chosen)] == ["From", "To", "Subject"]
    assert chosen.policy == POLICY


# What the tools say ----------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize("name", COMPOSING)
async def test_each_composing_tool_says_how_to_choose_the_sender(name: str) -> None:
    """The argument's line names the list to choose from, the refusals, the read it spends and
    that no signature is added; the description names the sender and the signature too."""
    tools = {tool.name: tool for tool in await write_server.list_tools()}
    tool = tools[f"google_mail_{name}"]
    line = " ".join(str(tool.input_schema["properties"]["send_as_email"]["description"]).split())
    assert "``google_mail_list_send_as`` on the read server" in line
    assert "compared without regard to case" in line
    assert "refused after the list's read" in line
    assert "a display name or a line break before any request" in line
    assert "The preview reads the send-as list, 1 unit, in the place of the account's" in line
    assert "No signature is added, which Gmail adds in its web interface alone." in line
    description = " ".join((tool.description or "").split())
    assert "``send_as_email``" in description
    assert "signature" in description


def stated_counts(name: str) -> dict[str, list[tuple[int, int]]]:
    """The requests and attempts that ``name``'s description states, of the preview and of the
    confirmed call, each as ``(requests, attempts)``, a lone ``1`` of a write left out."""
    tool = getattr(tasks_write, name)
    description = " ".join((tool.__doc__ or "").split("Args:")[0].split())
    preview = re.search(r"The preview sends (.*?)(?:, and the confirmed call|;)", description)
    confirmed = re.search(r"[Tt]he confirmed call (?!fails)([^.;]*)", description)
    assert preview is not None, description
    assert confirmed is not None, description
    return {
        clause: [
            (int(requests), int(attempts))
            for requests, attempts in re.findall(r"(\d+)(?: requests?)? in (\d+)", found[1])
        ]
        for clause, found in (("preview", preview), ("confirmed", confirmed))
    }


@pytest.mark.parametrize("confirm", [False, True], ids=["preview", "confirmed"])
@pytest.mark.parametrize("reply", [False, True], ids=["new", "reply"])
@pytest.mark.parametrize("name", COMPOSING)
def test_a_call_with_a_sender_sends_what_its_description_states(
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    name: str,
    reply: bool,
    confirm: bool,
) -> None:
    """Conventions §8: a description states the most requests that one call spends, retries
    counted. Counted here from what a call with ``send_as_email`` sends: each read at the
    client's attempts and the write once (sdk-core ADR-0011), the token's refresh left out, as
    every count of the package leaves it. The count stands in the description's sentence of the
    preview or of the confirmed call, and a reply's, the most that the sentence states.

    NOT RECORDED as such: ``get_draft/ok``, recorded with ``format=full``, answers the
    confirmed update's ``format=metadata`` read of the same draft, whose ``threadId`` and
    headers, all the call reads, the two forms hold alike (conventions §10, kind 3).
    """
    replay_fixture("oauth2_token", "write")
    replay_fixture("list_send_as", "ok")
    given: dict[str, Any] = {"send_as_email": alias_row()["sendAsEmail"], "confirm": confirm}
    if reply:
        replay_fixture("create_draft", "reply")
        given["in_reply_to_message_id"] = answer("create_draft", "reply")["id"]
    if name == "update_draft" and not (reply and confirm):
        replay_fixture("get_draft", "ok")
    if confirm:
        replay_fixture(name, "ok")
    compose_call(name, **given)
    methods = [
        call.request.method
        for call in respx_mock.calls
        if call.request.url.host == "gmail.googleapis.com"
    ]
    per_read = client_for(DEMO).config.retry.max_attempts
    counted = (len(methods), sum(per_read if method == "GET" else 1 for method in methods))
    stated = stated_counts(name)["confirmed" if confirm else "preview"]
    assert counted in stated, (counted, stated)
    if reply:
        assert max(stated) == counted, "a reply with a sender spends the most"


@pytest.mark.anyio
async def test_the_draft_tools_say_that_a_draft_goes_out_from_its_from() -> None:
    """Points (c) and (d): a draft holds the From that it was stored or updated with, an
    alias's among them, so ``send_draft`` says that Gmail sends it from that From, and
    ``update_draft`` that its preview shows the From that it keeps."""
    tools = {tool.name: tool for tool in await write_server.list_tools()}
    send = " ".join((tools["google_mail_send_draft"].description or "").split())
    assert "from the From that it holds, the account's address where it holds none" in send
    assert "from the account's address," not in send
    update = " ".join((tools["google_mail_update_draft"].description or "").split())
    assert "and shows it as ``from_``, or the From that it keeps;" in update


@pytest.mark.anyio
async def test_update_draft_says_that_it_keeps_a_from_of_one_address_alone() -> None:
    """Point (d): ``Kept.of`` keeps the draft's From where it names one address and no other
    (``test_an_update_keeps_a_from_that_names_one_address_and_no_other``), so the tool's
    description and the line of ``send_as_email`` name that limit
    (https://github.com/xippios/sdk-google-mail/issues/193)."""
    tools = {tool.name: tool for tool in await write_server.list_tools()}
    tool = tools["google_mail_update_draft"]
    description = " ".join((tool.description or "").split())
    assert "its conversation and its From where it names one address," in description
    line = " ".join(str(tool.input_schema["properties"]["send_as_email"]["description"]).split())
    assert "Omitted, the draft keeps the From it holds where that From names one address" in line


# The recordings of 2026-12-23 ------------------------------------------------------------

RECORDED_SUBJECT = f"{MARK} alias"
RECORDED_SEND = f"{MARK} alias send"
WRITTEN = "Written by the xippios-google-mail fixture recorder."
CHANGED = "Changed by the xippios-google-mail fixture recorder."
"""The subjects and texts that the recorder was given, inputs of the recordings."""


def recorded_draft_id() -> str:
    """The draft that ``create_draft/alias_2`` stored, which the later recordings name."""
    return str(answer("create_draft", "alias_2")["id"])


def test_the_recorded_preview_from_the_alias_reads_the_list_alone(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """``create_draft/alias_preview``: the one read of the preview, the list, which names the
    alias as ``list_send_as/ok`` does."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("create_draft", "alias_preview")
    assert answer("create_draft", "alias_preview") == answer("list_send_as", "ok")
    alias = alias_row()
    result = tasks_write.create_draft(
        DEMO, to=[OWN], subject=RECORDED_SUBJECT, body=WRITTEN, send_as_email=alias["sendAsEmail"]
    )
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [SEND_AS_LIST]
    assert preview.from_ == alias["sendAsEmail"]
    assert shown(preview)[0] == ("From", from_of(alias))
    assert gmail_calls(respx_mock) == ["GET settings/sendAs"]


@pytest.mark.parametrize(
    ("name", "subject", "write"),
    [
        ("create_draft", RECORDED_SUBJECT, "POST drafts"),
        ("send_message", RECORDED_SEND, "POST messages/send"),
    ],
)
def test_the_recorded_writes_from_the_alias_read_the_list_then_write(
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    name: str,
    subject: str,
    write: str,
) -> None:
    """``create_draft/alias`` and ``send_message/alias``, the list, then ``_2``, the write,
    whose recorded request holds ``REDACTED`` in the place of ``raw``: what was sent is read
    from the route, the From that the row makes."""
    replay_fixture("oauth2_token", "write")
    replay_fixture(name, "alias")
    route = replay_fixture(name, "alias_2")
    expected = answer(name, "alias_2")
    alias = alias_row()
    task = getattr(tasks_write, name)
    result = task(
        DEMO,
        to=[OWN],
        subject=subject,
        body=WRITTEN,
        send_as_email=alias["sendAsEmail"],
        confirm=True,
    )
    assert isinstance(result.data, Draft | Message)
    assert result.data.id == expected["id"]
    assert gmail_calls(respx_mock) == ["GET settings/sendAs", write]
    sent = sent_bodies(route)[-1]
    message = decoded(sent.get("message", sent)["raw"])
    assert message["From"] == from_of(alias)
    assert (message["To"], message["Subject"]) == (OWN, subject)
    if name == "send_message":
        assert isinstance(result.data, Message)
        assert {"SENT", "INBOX"} <= set(result.data.label_ids), "to the mailbox itself"


@pytest.mark.parametrize(
    ("case", "text", "message_of"),
    [
        ("alias", WRITTEN, "create_draft/alias_2"),
        ("alias_updated", CHANGED, "update_draft/alias_2"),
    ],
)
def test_the_recorded_draft_reads_back_with_its_text_and_a_from(
    replay_fixture: ReplayFixture, case: str, text: str, message_of: str
) -> None:
    """``get_draft/alias`` and ``get_draft/alias_updated``: the draft that the alias stored,
    under its marked subject, before and after the update that named no sender and an empty
    subject. Its From reads ``User <user@example.com>``, as the recorder writes any address."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_draft", case)
    draft = tasks.get_draft(DEMO, recorded_draft_id()).data
    assert isinstance(draft, DecodedDraft)
    endpoint, of = message_of.split("/")
    assert draft.message.id == answer(endpoint, of)["message"]["id"]
    headers = {header.name: header.value for header in draft.message.headers}
    assert headers["Subject"] == RECORDED_SUBJECT
    assert headers["From"] == "User <user@example.com>"
    assert (draft.message.text or "").strip() == text


def test_the_recorded_update_without_a_sender_writes_the_draft_s_from_again(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """``update_draft/alias``, the draft's headers with ``format=metadata``, then
    ``update_draft/alias_2``: the update sends the From and the subject that the draft holds,
    under its id, and Gmail gives its message a new id."""
    replay_fixture("oauth2_token", "write")
    read = replay_fixture("update_draft", "alias")
    route = replay_fixture("update_draft", "alias_2")
    draft_id = recorded_draft_id()
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject="", body=CHANGED, confirm=True
    )
    draft = result.data
    assert isinstance(draft, Draft)
    assert draft.id == draft_id
    assert draft.message is not None
    assert draft.message.id != answer("create_draft", "alias_2")["message"]["id"], "a new id"
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}", f"PUT drafts/{draft_id}"]
    assert httpx.URL(str(read.calls[0].request.url)).params.get("format") == "metadata"
    stored = {
        header["name"]: header["value"]
        for header in answer("update_draft", "alias")["message"]["payload"]["headers"]
    }
    message = decoded(sent_bodies(route)[-1]["message"]["raw"])
    assert (message["From"], message["Subject"]) == (stored["From"], RECORDED_SUBJECT)
    assert result.meta.request.get("send_as_email") is None


def test_the_recorded_draft_is_sent_into_its_message_s_thread(
    replay_fixture: ReplayFixture,
) -> None:
    """``send_draft/alias``: the sent message has an id of its own, in the thread of the
    updated draft's message, and is filed to the mailbox itself."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("send_draft", "alias")
    expected = answer("send_draft", "alias")
    result = tasks_write.send_draft(DEMO, recorded_draft_id(), confirm=True)
    sent = result.data
    assert isinstance(sent, Message)
    assert sent.id == expected["id"]
    assert sent.thread_id == answer("update_draft", "alias_2")["message"]["threadId"]
    assert {"SENT", "INBOX"} <= set(sent.label_ids)


@pytest.mark.parametrize(
    ("case", "sent_by", "subject", "text"),
    [
        ("alias", "send_draft/alias", RECORDED_SUBJECT, CHANGED),
        ("alias_sent", "send_message/alias_2", RECORDED_SEND, WRITTEN),
    ],
)
def test_the_recorded_messages_from_the_alias_read_back(
    replay_fixture: ReplayFixture, case: str, sent_by: str, subject: str, text: str
) -> None:
    """``get_message/alias`` and ``get_message/alias_sent``: each message that the alias
    sent, with its subject, its text and a From, which reads ``User <user@example.com>``."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", case)
    endpoint, of = sent_by.split("/")
    message_id = answer(endpoint, of)["id"]
    view = tasks.get_message(DEMO, message_id).data
    assert isinstance(view, DecodedMessage)
    assert view.id == message_id
    headers = {header.name: header.value for header in view.headers}
    assert headers["Subject"] == subject
    assert headers["From"] == "User <user@example.com>"
    assert (view.text or "").strip() == text
    assert {"SENT", "INBOX"} <= set(view.label_ids)


@pytest.mark.parametrize("case", ["alias", "alias_sent"])
def test_the_recorded_messages_from_the_alias_are_trashed(
    replay_fixture: ReplayFixture, case: str
) -> None:
    """``trash_message/alias`` and ``trash_message/alias_sent``: each sent message in the
    trash, out of the inbox."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("trash_message", case)
    expected = answer("trash_message", case)
    result = tasks_write.trash_message(DEMO, expected["id"], confirm=True)
    assert isinstance(result.data, Message)
    assert result.data.id == expected["id"]
    assert "TRASH" in result.data.label_ids
    assert "INBOX" not in result.data.label_ids
