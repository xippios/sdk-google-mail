"""The recorder's own scrub step and its last check, offline, on made-up exchanges.

``scripts/record_fixture.py`` is no package module, so it is loaded from its path. The
values below are made up in the shapes Google's credentials take (``1//``, ``GOCSPX-``,
``ya29.``); none is a credential. The exchanges are inputs of the tests, since a recording
keeps nothing that the scrub removes: each helper below says what its exchange is made of,
the token answer's table in ``docs/upstream/pages/oauth2-web-server.md``, the discovery
document's schemas and the shapes that the fixtures were recorded in, with made-up values.
"""

import base64
import email
import email.policy
import importlib.util
import json
import os
import re
import sys
from email.message import EmailMessage
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import quote, quote_plus

import httpx
import pytest
import respx
from xippios.core import InvalidRequestError
from xippios.core.testing import (
    REDACTED,
    Fixture,
    ReplayFixture,
    Scrub,
    fixture_from_response,
    fixture_path,
    fixture_text,
    load_fixture,
    sent_bodies,
    sent_urls,
)

from xippios.google.mail._client import DEMO, TENANTS
from xippios.google.mail._decode import HEADERS
from xippios.google.mail.models import ListSendAsResponse, OutgoingAttachment

ROOT = Path(__file__).resolve().parents[1]
REFRESH = "1//made-up/refresh+token"  # pragma: allowlist secret
CLIENT_ID = "123-made-up.apps.googleusercontent.com"
CLIENT_SECRET = "GOCSPX-made-up-secret"  # pragma: allowlist secret
ACCESS = "ya29.made-up-access-token"  # pragma: allowlist secret
SECRETS = [REFRESH, CLIENT_SECRET, CLIENT_ID, ACCESS]
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
RECORDED = sorted((ROOT / "tests" / "fixtures").rglob("*.json"))
KEEP_THE_NAME = {"get_message/ok", "get_thread/ok"}


@pytest.fixture(scope="module")
def recorder() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "record_fixture", ROOT / "scripts" / "record_fixture.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("record_fixture", module)
    spec.loader.exec_module(module)
    return module


def refresh_exchange() -> httpx.Response:
    """A refresh of an access token with made-up credentials, as the recorder sends it.

    The exchange is an input of the test, not an answer from Google's token endpoint.
    """
    form = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "refresh_token",
        "refresh_token": REFRESH,
    }
    request = httpx.Request("POST", "https://oauth2.googleapis.com/token", data=form)
    answer = {"access_token": ACCESS, "expires_in": 3599, "scope": "s", "token_type": "Bearer"}
    return httpx.Response(200, json=answer, request=request)


def profile_exchange() -> httpx.Response:
    """A ``users.getProfile`` of a made-up address.

    The exchange is an input of the test, not an answer from Gmail.
    """
    request = httpx.Request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile")
    body = {"emailAddress": "someone.else@example.org", "messagesTotal": 3}
    return httpx.Response(200, json=body, request=request)


def scrubbed(recorder: ModuleType, response: httpx.Response) -> Fixture:
    """The exchange as a recording builds it: core's scrub, then the recorder's step."""
    return fixture_from_response(response, scrub=Scrub(secrets=SECRETS), rewrite=recorder.step)


def test_the_refresh_is_written_without_a_credential(recorder: ModuleType) -> None:
    fixture = scrubbed(recorder, refresh_exchange())
    assert fixture.request.body == (
        "client_id=REDACTED&client_secret=REDACTED&grant_type=refresh_token&refresh_token=REDACTED"
    )
    assert json.loads(fixture.response.body)["access_token"] == REDACTED
    text = fixture_text(fixture)
    assert recorder.check(text, fixture) == []
    for shape in recorder.TOKEN_SHAPES:
        assert shape not in text


def test_a_secret_s_encoded_form_is_core_s_to_redact(recorder: ModuleType) -> None:
    """A refresh token's ``/`` is ``%2F`` in a form body (sdk-core ADR-0066, decision 11)."""
    sent = refresh_exchange()
    assert quote_plus(REFRESH) in sent.request.content.decode(), "the form that is sent"
    fixture = fixture_from_response(sent, scrub=Scrub(secrets=SECRETS))
    assert quote_plus(REFRESH) not in fixture_text(fixture)
    assert recorder.check(fixture_text(fixture), fixture) == [], "nothing is left for the step"
    assert recorder.step(fixture) == (fixture, [])


def test_a_credential_core_is_not_told_of_is_redacted_by_its_field(recorder: ModuleType) -> None:
    """``--garbage-token`` and ``--garbage-client`` send values no variable holds."""
    unnamed = fixture_from_response(refresh_exchange())
    leaks = recorder.check(fixture_text(unnamed), unnamed)
    assert "a refresh token's shape (1//)" in leaks
    fixture, replaced = recorder.step(unnamed)
    assert fixture.request.body == (
        "client_id=REDACTED&client_secret=REDACTED&grant_type=refresh_token&refresh_token=REDACTED"
    )
    assert json.loads(fixture.response.body)["access_token"] == REDACTED
    assert set(replaced) == {*SECRETS, quote_plus(REFRESH)}


def test_the_step_returns_every_value_that_it_replaced(recorder: ModuleType) -> None:
    """What core looks for in the fixture afterwards (sdk-core ADR-0066, decisions 1 and 2)."""
    message = made_up_message()
    plain, html = parts_of(message["payload"])[2:4]
    _, replaced = recorder.step(fixture_from_response(message_exchange(message)))
    assert set(replaced) == {
        message["raw"],
        plain["body"]["data"],
        html["body"]["data"],
        "bob@corp.example.org",
        "demo.inbox@example.net",
        "Alice Example <alice@corp.example.org>",
        "<CAmade-up-1@mail.example.net>",
        "<parent-0@corp.example.org>",
        "<p-1@x.example>",
        ATTACHMENT,
    }
    _, replaced = recorder.step(fixture_from_response(send_exchange(COMPOSED)))
    assert replaced == [COMPOSED]


def test_a_value_left_where_the_step_does_not_look_is_refused(recorder: ModuleType) -> None:
    """The step numbers an ``attachmentId`` by its key: the same id elsewhere stays as it came."""
    with pytest.raises(ValueError, match="a value the rewrite step replaced") as info:
        scrubbed(recorder, message_exchange(made_up_message(snippet=f"see {ATTACHMENT}")))
    assert ATTACHMENT not in str(info.value)


@pytest.mark.parametrize("path", RECORDED, ids=lambda path: f"{path.parent.name}/{path.stem}")
def test_a_recorded_fixture_passes_through_the_step(recorder: ModuleType, path: Path) -> None:
    """It comes back as it stands, so the step reads today's recordings as it wrote them.

    The two of ``KEEP_THE_NAME`` were recorded before the rule on display names and keep
    ``Google``: the step takes that name, and nothing else.
    """
    fixture = load_fixture(path)
    rewritten, replaced = recorder.step(fixture)
    kept = f"{path.parent.name}/{path.stem}" in KEEP_THE_NAME
    assert set(replaced) == ({"Google <user@example.com>"} if kept else set())
    named = fixture_text(fixture).replace("Google <user@", "User <user@")
    assert fixture_text(rewritten) == named


def test_every_address_becomes_the_placeholder(recorder: ModuleType) -> None:
    fixture = scrubbed(recorder, profile_exchange())
    assert json.loads(fixture.response.body)["emailAddress"] == "user@example.com"
    assert recorder.check(fixture_text(fixture), fixture) == []
    raw = fixture_from_response(profile_exchange())
    leaks = recorder.check(fixture_text(raw), raw)
    assert leaks == ["an e-mail address other than user@example.com and send-as-<n>@example.com"]


def test_a_token_field_left_in_an_answer_is_refused(recorder: ModuleType) -> None:
    """The answer is an input of the test, not an answer from Google's token endpoint."""
    request = httpx.Request("POST", "https://oauth2.googleapis.com/token")
    response = httpx.Response(200, json={"id_token": "an-unknown-value"}, request=request)
    raw = fixture_from_response(response)
    assert recorder.check(fixture_text(raw), raw) == ["a value under id_token"]
    fixture, replaced = recorder.step(raw)
    assert json.loads(fixture.response.body) == {"id_token": REDACTED}
    assert replaced == ["an-unknown-value"]


@pytest.mark.parametrize(
    "argv",
    [
        ["get_profile", "ok", "--garbage-token"],
        ["oauth2_token", "ok", "--garbage-bearer"],
        ["messages_modify", "refused"],
        ["messages_modify", "refused", "id=abc", "addLabelIds=X"],
        ["threads_get", "ok"],
        ["get_profile", "Bad-Case"],
        ["get_message", "ok"],
        ["get_message", "ok", "id=a", "id=b"],
        ["search_messages", "ok", "q=x", "max_results=two"],
        ["search_messages", "ok", "q=x", "include_html=true"],
        ["get_thread", "ok", "id=t", "start=-1"],
        ["get_message", "ok", "id=m", "include_html=yes"],
        ["list_labels", "ok", "account=work"],
        ["list_labels", "ok", "--garbage-bearer"],
    ],
)
def test_the_command_line_refuses_what_it_does_not_record(
    recorder: ModuleType, argv: list[str]
) -> None:
    with pytest.raises(SystemExit) as info:
        recorder.parse_args(argv)
    assert info.value.code == 2


# The demo-only rule -------------------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["get_profile", "ok", "--account", "work"],
        ["get_profile", "ok", "--account=work"],
        ["get_profile", "ok", "account=work"],
        ["oauth2_token", "ok", "--account", "work"],
    ],
)
def test_no_account_but_demo_can_be_named(
    recorder: ModuleType, respx_mock: respx.MockRouter, argv: list[str]
) -> None:
    with pytest.raises(SystemExit) as info:
        recorder.main(argv)
    assert info.value.code == 2
    assert not respx_mock.calls, "refused before any request"


def test_the_recorder_reaches_demo_alone_whatever_is_declared(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """``GOOGLE_ACCOUNTS`` is dropped, and every client and auth is demo's."""
    monkeypatch.setenv(TENANTS.list_var, "work")
    monkeypatch.setenv(TENANTS.var("work", "REFRESH_TOKEN"), "work-token")
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    accounts: list[str] = []
    for name in ("client_for", "refresh_auth"):
        original = getattr(recorder, name)

        def spy(account: str, *args: Any, _original: Any = original, **kwargs: Any) -> Any:
            accounts.append(account)
            return _original(account, *args, **kwargs)

        monkeypatch.setattr(recorder, name, spy)
    token = replay_fixture("oauth2_token", "ok")
    profile = replay_fixture("get_profile", "ok")
    assert recorder.main(["get_profile", "ok"]) == 0
    assert TENANTS.list_var not in os.environ
    assert set(accounts) == {DEMO}
    assert (token.call_count, profile.call_count) == (1, 1)
    assert (tmp_path / "fixtures" / "get_profile" / "ok.json").is_file()


def test_without_demo_the_recorder_sends_nothing(
    recorder: ModuleType,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv(TENANTS.var(DEMO, "REFRESH_TOKEN"))
    monkeypatch.setenv(TENANTS.list_var, "work")
    monkeypatch.setenv(TENANTS.var("work", "REFRESH_TOKEN"), "work-token")
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    with pytest.raises(InvalidRequestError, match=r"^unknown tenant 'demo'"):
        recorder.main(["get_profile", "ok"])
    assert not respx_mock.calls
    assert not (tmp_path / "fixtures").exists()


# Message scrub and task recordings ----------------------------------------------------


def test_a_task_s_arguments_are_typed_by_its_signature(recorder: ModuleType) -> None:
    args = recorder.parse_args(
        ["list_messages", "label", "label_ids=INBOX", "label_ids=UNREAD", "max_results=2"]
    )
    assert args.task_arguments == {"label_ids": ["INBOX", "UNREAD"], "max_results": 2}
    args = recorder.parse_args(["get_message", "ok", "id=abc", "include_html=true"])
    assert args.task_arguments == {"id": "abc", "include_html": True}
    assert recorder.parse_args(["list_labels", "ok"]).task_arguments == {}
    assert recorder.parse_args(["list_send_as", "ok"]).task_arguments == {}
    args = recorder.parse_args(["get_attachment", "text", "message_id=m1", "id=a1"])
    assert args.task_arguments == {"message_id": "m1", "id": "a1"}


def test_a_file_to_attach_is_named_by_its_path(recorder: ModuleType, tmp_path: Path) -> None:
    """``attachments=<path>``, repeated for each file, reads the file: its name, its media type
    by its extension, ``application/octet-stream`` where none is known, and its content in
    base64; ``html=`` is the HTML part as given."""
    note = tmp_path / "note.txt"
    note.write_bytes(b"See you!\n")
    blob = tmp_path / "blob"
    blob.write_bytes(b"\x00\x01")
    argv = [
        "send_message",
        "attached",
        "subject=xippios-live attached",
        "body=b",
        "html=<p>b</p>",
        f"attachments={note}",
        f"attachments={blob}",
        "confirm=true",
    ]
    assert recorder.parse_args(argv).task_arguments == {
        "subject": "xippios-live attached",
        "body": "b",
        "html": "<p>b</p>",
        "attachments": [
            OutgoingAttachment(filename="note.txt", mime_type="text/plain", data="U2VlIHlvdSEK"),
            OutgoingAttachment(filename="blob", mime_type="application/octet-stream", data="AAE="),
        ],
        "confirm": True,
    }


def test_a_file_to_attach_that_is_not_there_is_refused(
    recorder: ModuleType, respx_mock: respx.MockRouter, tmp_path: Path
) -> None:
    argv = ["send_message", "x", "subject=xippios-live x", "body=b"]
    with pytest.raises(SystemExit) as info:
        recorder.parse_args([*argv, f"attachments={tmp_path / 'missing.txt'}"])
    assert info.value.code == 2
    with pytest.raises(SystemExit):
        recorder.parse_args([*argv, f"attachments={tmp_path}"])
    assert not respx_mock.calls


@pytest.mark.parametrize(
    ("url", "units"),
    [
        ("profile", 1),
        ("labels", 1),
        ("messages?maxResults=2", 5),
        ("messages/abc?format=metadata&metadataHeaders=From", 20),
        ("messages/abc?format=full", 60),
        ("messages/abc", 60),
        ("threads/abc?format=full", 120),
        ("threads/abc?format=minimal", 40),
        ("messages/abc/attachments/att-1", 20),
        ("drafts?q=subject%3Axippios-live", 5),
        ("drafts/r-1", 60),
        ("drafts/r-1?format=full", 60),
        ("drafts/r-1?format=metadata", 20),
        ("settings/sendAs", 1),
        ("history", None),
    ],
)
def test_the_units_of_a_call_follow_the_quota_page(
    recorder: ModuleType, url: str, units: int | None
) -> None:
    assert recorder.units_of(f"https://gmail.googleapis.com/gmail/v1/users/me/{url}") == units


def b64url(text: str, charset: str = "utf-8") -> str:
    """Base64url without padding, as the made-up bodies below are encoded."""
    return base64.urlsafe_b64encode(text.encode(charset)).decode().rstrip("=")


def unb64url(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


ATTACHMENT = "ANGjdJ8made-up-attachment-id_0123456789"  # pragma: allowlist secret


def made_up_message(**overrides: Any) -> dict[str, Any]:
    """A ``format=full`` message as upstream shapes it, with everything that the step scrubs.

    Its ``raw`` stands beside the payload, as upstream never sends it.
    """
    plain = "Hi,\r\nwrite to bob@corp.example.org or <bob@corp.example.org>.\r\n"
    html = '<p>Hi, <a href="mailto:bob@corp.example.org">Bob</a></p>'
    message = {
        "id": "18f0000000000007",
        "threadId": "18f0000000000007",
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": "Hi, write to bob@corp.example.org",
        "historyId": "1353",
        "internalDate": "1761746531000",
        "sizeEstimate": 5120,
        "raw": b64url("From: alice@corp.example.org"),
        "payload": {
            "partId": "",
            "mimeType": "multipart/mixed",
            "filename": "",
            "headers": [
                {"name": "Received", "value": "from mx.corp.example.org (203.0.113.7)"},
                {"name": "DKIM-Signature", "value": "v=1; a=rsa-sha256; d=corp.example.org"},
                {"name": "ARC-Seal", "value": "i=1; a=rsa-sha256; cv=none"},
                {"name": "X-Google-Smtp-Source", "value": "AGHT+made-up"},
                {"name": "MIME-Version", "value": "1.0"},
                {"name": "From", "value": "Alice Example <alice@corp.example.org>"},
                {"name": "Date", "value": "Thu, 29 Oct 2026 14:02:11 +0100"},
                {"name": "Message-Id", "value": "<CAmade-up-1@mail.example.net>"},
                {"name": "References", "value": "<parent-0@corp.example.org> <p-1@x.example>"},
                {"name": "In-Reply-To", "value": "<p-1@x.example>"},
                {"name": "Subject", "value": "Lunch"},
                {"name": "To", "value": "demo.inbox@example.net"},
                {"name": "Content-Type", "value": 'multipart/mixed; boundary="000abc"'},
            ],
            "body": {"size": 0},
            "parts": [
                {
                    "partId": "0",
                    "mimeType": "multipart/alternative",
                    "filename": "",
                    "headers": [{"name": "Content-Type", "value": "multipart/alternative"}],
                    "body": {"size": 0},
                    "parts": [
                        {
                            "partId": "0.0",
                            "mimeType": "text/plain",
                            "filename": "",
                            "headers": [
                                {"name": "Content-Type", "value": 'text/plain; charset="UTF-8"'},
                                {"name": "Content-Transfer-Encoding", "value": "quoted-printable"},
                            ],
                            "body": {"size": len(plain), "data": b64url(plain)},
                        },
                        {
                            "partId": "0.1",
                            "mimeType": "text/html",
                            "filename": "",
                            "headers": [{"name": "Content-Type", "value": "text/html"}],
                            "body": {"size": len(html), "data": b64url(html)},
                        },
                    ],
                },
                {
                    "partId": "1",
                    "mimeType": "application/pdf",
                    "filename": "menu.pdf",
                    "headers": [
                        {"name": "Content-Type", "value": 'application/pdf; name="menu.pdf"'},
                        {"name": "Content-Disposition", "value": "attachment"},
                    ],
                    "body": {"size": 2048, "attachmentId": ATTACHMENT},
                },
            ],
        },
    }
    message.update(overrides)
    return message


MESSAGE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/18f0000000000007"


def message_exchange(body: Any, url: str = MESSAGE_URL) -> httpx.Response:
    """A ``messages.get`` answered with ``body``, a message made up in memory.

    The exchange is an input of the test, not an answer from Gmail.
    """
    return httpx.Response(200, json=body, request=httpx.Request("GET", url))


def parts_of(part: dict[str, Any]) -> list[dict[str, Any]]:
    return [part, *(item for child in part.get("parts", []) for item in parts_of(child))]


def test_a_message_keeps_the_allowlisted_headers_and_numbered_ids(recorder: ModuleType) -> None:
    fixture = scrubbed(recorder, message_exchange(made_up_message()))
    payload = json.loads(fixture.response.body)["payload"]
    assert [h["name"] for h in payload["headers"]] == [
        "MIME-Version",
        "From",
        "Date",
        "Message-Id",
        "References",
        "In-Reply-To",
        "Subject",
        "To",
        "Content-Type",
    ]
    values = {h["name"]: h["value"] for h in payload["headers"]}
    assert values["Message-Id"] == "<1@example.com>"
    assert values["References"] == "<2@example.com> <3@example.com>"
    assert values["In-Reply-To"] == "<3@example.com>", "the same id, the same number"
    assert values["From"] == "User <user@example.com>", "the display name goes too"
    assert values["To"] == "user@example.com"
    plain_headers = parts_of(payload)[2]["headers"]
    assert [h["name"] for h in plain_headers] == ["Content-Type"], "every part's headers"


def test_a_message_s_bodies_are_decoded_scrubbed_and_encoded_again(recorder: ModuleType) -> None:
    original = made_up_message()
    fixture = scrubbed(recorder, message_exchange(original))
    message = json.loads(fixture.response.body)
    plain, html = parts_of(message["payload"])[2:4]
    text = unb64url(plain["body"]["data"]).decode()
    assert text == "Hi,\r\nwrite to user@example.com or <user@example.com>.\r\n"
    assert "mailto:user@example.com" in unb64url(html["body"]["data"]).decode()
    sizes = [part["body"]["size"] for part in parts_of(original["payload"])]
    assert [part["body"]["size"] for part in parts_of(message["payload"])] == sizes
    assert "=" not in plain["body"]["data"], "upstream's padding kept: none"
    assert message["snippet"] == "Hi, write to user@example.com"
    assert "raw" not in message
    assert parts_of(message["payload"])[4]["body"]["attachmentId"] == "att-1"
    assert (message["id"], message["threadId"]) == (original["id"], original["threadId"])
    assert recorder.check(fixture_text(fixture), fixture) == []


def test_bytes_in_another_charset_survive_the_body_scrub(recorder: ModuleType) -> None:
    latin = "Grüße an bob@corp.example.org"
    message = made_up_message(
        payload={
            "partId": "",
            "mimeType": "text/plain",
            "filename": "",
            "headers": [{"name": "Content-Type", "value": "text/plain; charset=iso-8859-1"}],
            "body": {"size": 29, "data": b64url(latin, "iso-8859-1") + "=="},
        }
    )
    fixture = scrubbed(recorder, message_exchange(message))
    data = json.loads(fixture.response.body)["payload"]["body"]["data"]
    assert unb64url(data) == "Grüße an user@example.com".encode("iso-8859-1")
    assert data.endswith("="), "upstream's padding kept"


def test_a_thread_numbers_one_id_once_across_its_messages(recorder: ModuleType) -> None:
    first = made_up_message()
    reply = made_up_message(id="18f0000000000008")
    reply["payload"] = {
        **reply["payload"],
        "headers": [
            {"name": "Message-ID", "value": "<CAmade-up-2@mail.example.net>"},
            {"name": "In-Reply-To", "value": "<CAmade-up-1@mail.example.net>"},
        ],
    }
    url = "https://gmail.googleapis.com/gmail/v1/users/me/threads/18f0000000000007"
    thread = {"id": first["threadId"], "historyId": "1353", "messages": [first, reply]}
    fixture = scrubbed(recorder, message_exchange(thread, url))
    messages = json.loads(fixture.response.body)["messages"]
    headers = [{h["name"]: h["value"] for h in m["payload"]["headers"]} for m in messages]
    assert headers[0]["Message-Id"] == "<1@example.com>"
    assert headers[1] == {"Message-ID": "<4@example.com>", "In-Reply-To": "<1@example.com>"}
    assert [m["payload"]["parts"][1]["body"]["attachmentId"] for m in messages[:1]] == ["att-1"]


def test_an_attachment_id_is_numbered_in_the_path_and_the_body_alike(
    recorder: ModuleType,
) -> None:
    url = f"{MESSAGE_URL}/attachments/{ATTACHMENT}"
    response = message_exchange({"attachmentId": ATTACHMENT, "size": 3, "data": b64url("abc")}, url)
    fixture = scrubbed(recorder, response)
    assert fixture.request.url == f"{MESSAGE_URL}/attachments/att-1"
    assert json.loads(fixture.response.body)["attachmentId"] == "att-1"
    assert recorder.check(fixture_text(fixture), fixture) == []


def test_an_unscrubbed_message_is_refused(recorder: ModuleType) -> None:
    raw = fixture_from_response(message_exchange(made_up_message()))
    leaks = recorder.check(fixture_text(raw), raw)
    assert leaks == [
        "an e-mail address other than user@example.com and send-as-<n>@example.com",
        "a <...@...> other than <n@example.com> and <user@example.com>, in the fixture's "
        "text and a decoded body.data",
        "a MIME header outside the allowlist (ARC-Seal, Content-Disposition, "
        "Content-Transfer-Encoding, DKIM-Signature, Received, X-Google-Smtp-Source)",
        "a raw field, a whole message",
        "an attachmentId that is not att-<n>",
    ]


def test_an_address_left_in_a_decoded_body_is_refused(recorder: ModuleType) -> None:
    """The check decodes every ``body.data``: an address there is invisible as base64url."""
    fixture = scrubbed(recorder, message_exchange(made_up_message()))
    message = json.loads(fixture.response.body)
    message["payload"]["parts"][0]["parts"][0]["body"]["data"] = b64url("to bob@x.example")
    left = fixture.model_copy(
        update={"response": fixture.response.model_copy(update={"body": json.dumps(message)})}
    )
    assert "bob@x.example" not in fixture_text(left)
    leaks = recorder.check(fixture_text(left), left)
    assert leaks == ["an e-mail address other than user@example.com and send-as-<n>@example.com"]


def test_an_answer_the_message_step_leaves_alone_keeps_upstream_s_text(
    recorder: ModuleType,
) -> None:
    text = '{\n  "labels": [\n    {\n      "id": "INBOX"\n    }\n  ]\n}\n'
    assert recorder.MessageScrub().body(text) == text


def test_a_link_in_angle_brackets_is_no_message_id(recorder: ModuleType) -> None:
    """A plain-text mail writes its links ``<https://...>``; one may carry an address."""
    text = "Check it: <https://accounts.example/alert?Email=bob@corp.example.org&x=1>\r\n"
    body = {"size": len(text), "data": b64url(text)}
    message = made_up_message(
        payload={"partId": "", "mimeType": "text/plain", "filename": "", "body": body}
    )
    fixture = scrubbed(recorder, message_exchange(message))
    data = json.loads(fixture.response.body)["payload"]["body"]["data"]
    assert "Email=user@example.com&x=1>" in unb64url(data).decode()
    assert recorder.check(fixture_text(fixture), fixture) == []


def test_an_unnumbered_id_in_a_decoded_body_is_refused_by_where(recorder: ModuleType) -> None:
    text = "In-Reply-To: <abc.123@localhost>\r\n"
    message = made_up_message(
        payload={
            "partId": "",
            "mimeType": "text/plain",
            "filename": "",
            "body": {"data": b64url(text)},
        }
    )
    refusal = (
        "the fixture would hold a <...@...> other than <n@example.com> and <user@example.com>, "
        "in a decoded body.data"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(refusal)}$"):
        scrubbed(recorder, message_exchange(message))


def test_a_profile_picture_url_is_redacted(recorder: ModuleType) -> None:
    """A security notice shows the avatar of the account it names: it identifies a person."""
    avatar = "https://lh3.googleusercontent.com/a/ACg8ocMadeUpAvatarId=s96-c"
    page = f'<img src="{avatar}" alt=""><p>bob@corp.example.org</p>'
    message = made_up_message(
        snippet=f"see {avatar}",
        payload={
            "partId": "",
            "mimeType": "text/html",
            "filename": "",
            "body": {"data": b64url(page)},
        },
    )
    raw = fixture_from_response(message_exchange(message))
    assert "a Google account's profile-picture URL" in recorder.check(fixture_text(raw), raw)
    fixture = scrubbed(recorder, message_exchange(message))
    scrubbed_message = json.loads(fixture.response.body)
    page_after = unb64url(scrubbed_message["payload"]["body"]["data"]).decode()
    assert 'src="https://lh3.googleusercontent.com/a/REDACTED"' in page_after
    assert scrubbed_message["snippet"] == "see https://lh3.googleusercontent.com/a/REDACTED"
    assert recorder.check(fixture_text(fixture), fixture) == []


def test_a_task_recording_writes_each_exchange_under_the_task(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The search's list and two metadata calls, replayed, written as ok, ok_2 and ok_3."""
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    routes = [replay_fixture("search_messages", case) for case in ("ok", "ok_2", "ok_3")]
    argv = ["search_messages", "ok", "q=newer_than:1y", "max_results=2"]
    assert recorder.main(argv) == 0
    written = sorted(p.name for p in (tmp_path / "fixtures" / "search_messages").iterdir())
    assert written == ["ok.json", "ok_2.json", "ok_3.json"]
    assert [route.call_count for route in routes] == [1, 1, 1]
    for case in ("ok", "ok_2", "ok_3"):
        again = json.loads((tmp_path / "fixtures" / "search_messages" / f"{case}.json").read_text())
        kept = json.loads(
            (ROOT / "tests" / "fixtures" / "search_messages" / f"{case}.json").read_text()
        )
        body = again["response"]["body"]
        assert recorder.MessageScrub().body(body) == body, "the scrub is idempotent"
        assert again["request"] == kept["request"]
        if case != "ok":  # a display name is the placeholder's
            headers = {h["name"]: h["value"] for h in json.loads(body)["payload"]["headers"]}
            assert headers["From"] == "User <user@example.com>"


def test_a_task_s_request_is_sent_once_and_its_error_writes_nothing(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The client for one attempt that a recording of a task keeps (sdk-core ADR-0066, 9).

    NOT RECORDED: the ``backendError`` sample of ``docs/upstream/pages/handle-errors.md``, in
    the shape of the recorded error answers (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    error = {"domain": "global", "reason": "backendError", "message": "Backend Error"}
    labels = respx_mock.get(f"{GMAIL}/labels").respond(
        500, json={"error": {"errors": [error], "code": 500, "message": "Backend Error"}}
    )
    assert recorder.main(["list_labels", "ok"]) == 1
    assert labels.call_count == 1
    assert not (tmp_path / "fixtures").exists()


def test_a_redirect_is_not_recorded(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Core refuses it (sdk-core ADR-0066, decision 4), and the recorder says so and ends with 1.

    NOT RECORDED: a 302, which Gmail is not seen to send for the profile (conventions §10,
    kind 5).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    moved = respx_mock.get(f"{GMAIL}/profile").respond(302, headers={"Location": f"{GMAIL}/x"})
    assert recorder.main(["get_profile", "moved"]) == 1
    assert moved.call_count == 1
    assert capsys.readouterr().out.startswith("not written fixtures/get_profile/moved.json: ")
    assert not (tmp_path / "fixtures").exists()


def test_a_task_that_fails_writes_nothing(
    recorder: ModuleType,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    assert recorder.main(["search_messages", "ok", "q=x", "max_results=24"]) == 1
    assert not respx_mock.calls
    assert not (tmp_path / "fixtures").exists()


@pytest.mark.parametrize(
    ("value", "scrubbed"),
    [
        ("Alice Example <alice@corp.example.org>", "User <user@example.com>"),
        ('"Doe, John" <john@corp.example.org>', "User <user@example.com>"),
        ('"" <john@corp.example.org>', "<user@example.com>"),
        ("<john@corp.example.org>", "<user@example.com>"),
        ("john@corp.example.org", "user@example.com"),
        (
            'Alice <a@x.example>, "Doe, John" <j@y.example>,<c@z.example>, d@w.example',
            "User <user@example.com>, User <user@example.com>,<user@example.com>, user@example.com",
        ),
        ("undisclosed-recipients:;", "undisclosed-recipients:;"),
    ],
)
def test_an_address_header_keeps_no_display_name(
    recorder: ModuleType, value: str, scrubbed: str
) -> None:
    assert recorder.scrub_emails(recorder.scrub_display_names(value)) == scrubbed


def test_display_names_go_on_every_part_s_address_headers_alone(recorder: ModuleType) -> None:
    """From, To, Cc and Bcc of the payload and of a part; Subject keeps its words."""
    forwarded = {
        "partId": "1",
        "mimeType": "message/rfc822",
        "filename": "",
        "headers": [
            {"name": "From", "value": '"Bob Builder" <bob@corp.example.org>'},
            {"name": "Cc", "value": "Carol <carol@corp.example.org>, dave@corp.example.org"},
        ],
        "body": {"size": 0},
    }
    message = made_up_message()
    message["payload"]["headers"] = [
        {"name": "To", "value": "Alice Example <alice@corp.example.org>"},
        {"name": "bcc", "value": "Eve <eve@corp.example.org>"},
        {"name": "Reply-To", "value": "Alice Example <alice@corp.example.org>"},
        {"name": "Subject", "value": "Lunch with Alice Example <alice@corp.example.org>"},
    ]
    message["payload"]["parts"] = [forwarded]
    payload = json.loads(scrubbed(recorder, message_exchange(message)).response.body)["payload"]
    assert payload["headers"] == [
        {"name": "To", "value": "User <user@example.com>"},
        {"name": "bcc", "value": "User <user@example.com>"},
        {"name": "Reply-To", "value": "User <user@example.com>"},
        {"name": "Subject", "value": "Lunch with Alice Example <user@example.com>"},
    ], "Reply-To is kept and scrubbed as an address header; a Subject is no address header"
    assert payload["parts"][0]["headers"] == [
        {"name": "From", "value": "User <user@example.com>"},
        {"name": "Cc", "value": "User <user@example.com>, user@example.com"},
    ]


def test_the_recorder_keeps_every_header_that_the_view_shows(recorder: ModuleType) -> None:
    """A fixture can hold each header of the decoded view, the four of
    https://github.com/xippios/sdk-google-mail/issues/25 among them."""
    kept = {name.lower() for name in recorder.HEADER_ALLOWLIST}
    assert {name.lower() for name in HEADERS} <= kept


LEAVE = "https://lists.example.org/leave?u=8f3a2b&list=lunch"
"""A made-up link to leave a list, which names its subscriber by ``u``."""


def test_a_list_s_headers_are_kept_and_its_links_to_leave_redacted(recorder: ModuleType) -> None:
    """Sender and Reply-To lose their names and addresses, List-Id stays as given, and each
    link of List-Unsubscribe reads ``<REDACTED>``, in the header and wherever the message
    repeats it, an HTML body's ``&amp;`` among them (ADR-0002, decision 3 (a))."""
    message = made_up_message()
    message["payload"]["headers"] += [
        {"name": "Sender", "value": "Lunch list <lunch-bounces@lists.example.org>"},
        {"name": "Reply-To", "value": "lunch@lists.example.org"},
        {"name": "List-Id", "value": "Lunch <lunch.lists.example.org>"},
        {
            "name": "List-Unsubscribe",
            "value": f"<mailto:leave-8f3a2b@lists.example.org?subject=leave>, <{LEAVE}>",
        },
    ]
    html_part = parts_of(message["payload"])[3]
    html = f'<p>Hi</p><a href="{LEAVE.replace("&", "&amp;")}">Leave</a> or {LEAVE}'
    html_part["body"] = {"size": len(html), "data": b64url(html)}
    fixture = scrubbed(recorder, message_exchange(message))
    payload = json.loads(fixture.response.body)["payload"]
    values = {h["name"]: h["value"] for h in payload["headers"]}
    assert values["Sender"] == "User <user@example.com>"
    assert values["Reply-To"] == "user@example.com"
    assert values["List-Id"] == "Lunch <lunch.lists.example.org>"
    assert values["List-Unsubscribe"] == f"<{REDACTED}>, <{REDACTED}>"
    html_after = unb64url(parts_of(payload)[3]["body"]["data"]).decode()
    assert html_after == f'<p>Hi</p><a href="{REDACTED}">Leave</a> or {REDACTED}'
    assert "8f3a2b" not in fixture_text(fixture)
    assert recorder.check(fixture_text(fixture), fixture) == []


def test_a_link_to_leave_a_list_left_in_the_header_is_refused(recorder: ModuleType) -> None:
    message = made_up_message()
    message["payload"]["headers"].append(
        {"name": "List-Unsubscribe", "value": f"<{REDACTED}>, <{LEAVE}>"}
    )
    raw = fixture_from_response(message_exchange(message))
    leaks = recorder.check(fixture_text(raw), raw)
    assert "a link of List-Unsubscribe that is not <REDACTED>" in leaks


# The write tasks under the write safety rule ------------------------------------------


def send_exchange(raw: Any) -> httpx.Response:
    """A made-up ``messages.send``: the request with its raw, the answer's ids and labels.

    The exchange is an input of the test, not an answer from Gmail.
    """
    request = httpx.Request("POST", f"{GMAIL}/messages/send", json={"raw": raw, "threadId": "t1"})
    body = {"id": "19a0000000000009", "threadId": "t1", "labelIds": ["SENT"]}
    return httpx.Response(200, json=body, request=request)


COMPOSED = b64url("To: demo.inbox@example.net\r\nSubject: xippios-live\r\n\r\nhello\r\n")


def test_a_write_s_raw_is_kept_as_redacted(recorder: ModuleType) -> None:
    """sdk-core ADR-0066, decision 7: a request's field is redacted and never dropped."""
    fixture = scrubbed(recorder, send_exchange(COMPOSED))
    assert json.loads(fixture.request.body or "") == {"raw": REDACTED, "threadId": "t1"}
    assert json.loads(fixture.response.body)["labelIds"] == ["SENT"]
    assert recorder.check(fixture_text(fixture), fixture) == []


@pytest.mark.parametrize(
    "raw",
    [COMPOSED, f"{REDACTED}{COMPOSED}", f"{REDACTED} ", REDACTED.lower(), "", None, [REDACTED]],
)
def test_any_other_raw_in_the_request_body_is_refused(recorder: ModuleType, raw: Any) -> None:
    left = fixture_from_response(send_exchange(raw))
    leaks = recorder.check(fixture_text(left), left)
    assert leaks == ["a raw field, a whole message, in the request body"]


@pytest.mark.parametrize("raw", [COMPOSED, REDACTED])
def test_an_answer_s_raw_is_dropped_and_refused(recorder: ModuleType, raw: str) -> None:
    """The rule of a request's field speaks of none of an answer's, so ``REDACTED`` goes too.

    The message is an input of the test, not an answer from Gmail.
    """
    response = message_exchange({"id": "m1", "raw": raw})
    left = fixture_from_response(response)
    leaks = recorder.check(fixture_text(left), left)
    assert leaks == ["a raw field, a whole message"]
    fixture = scrubbed(recorder, response)
    assert json.loads(fixture.response.body) == {"id": "m1"}
    assert recorder.check(fixture_text(fixture), fixture) == []


@pytest.mark.parametrize(
    "argv",
    [
        ["send_message", "ok", "subject=xippios-live send", "body=b", "to=other@example.org"],
        ["create_draft", "ok", "subject=xippios-live draft", "body=b", "cc=other@example.org"],
        ["send_message", "ok", "subject=xippios-live send", "body=b", "bcc=other@example.org"],
        ["create_draft", "ok", "subject=no marker", "body=b", "confirm=true"],
        ["send_message", "ok", "body=b"],
        ["trash_message", "ok", "confirm=true"],
        ["modify_message", "ok", "id=m", "add_label_ids=STARRED", "confirm=yes"],
        ["delete_draft", "ok", "id=r-1", "account=work"],
        ["send_message", "ok", "subject=xippios-live", "body=b", "--garbage-bearer"],
        ["update_draft", "ok", "id=r-1", "subject=xippios-live", "body=b", "to=x@example.org"],
        ["update_draft", "ok", "id=r-1", "subject=no marker", "body=b", "confirm=true"],
        ["update_draft", "ok", "id=r-1", "subject=", "body=b", "in_reply_to_message_id=m1"],
        ["create_draft", "ok", "subject=", "body=b"],
        ["send_message", "ok", "subject=", "body=b", "confirm=true"],
        ["send_draft", "ok", "confirm=true"],
        ["send_draft", "ok", "id=r-1", "to=other@example.org", "confirm=true"],
        ["create_draft", "ok", "subject=xippios-live", "body=b", "send_as_email=a@example.org"],
        [
            "send_message",
            "ok",
            "subject=xippios-live",
            "body=b",
            "send_as_email=a@example.org",
            "--from-alias",
            "confirm=true",
        ],
        ["update_draft", "ok", "id=r-1", "subject=", "body=b", "send_as_email=a@example.org"],
        ["send_draft", "alias", "id=r-1", "--from-alias", "confirm=true"],
        ["get_draft", "alias", "id=r-1", "--from-alias"],
        ["trash_message", "alias", "id=m1", "--from-alias", "confirm=true"],
        ["get_profile", "ok", "--from-alias"],
    ],
)
def test_a_write_recording_refuses_before_any_request(
    recorder: ModuleType, respx_mock: respx.MockRouter, argv: list[str]
) -> None:
    """No recipient and no sender is ever named on the command line, ``--from-alias`` goes with a
    composing task alone, and every subject carries the marker."""
    with pytest.raises(SystemExit) as info:
        recorder.main(argv)
    assert info.value.code == 2
    assert not respx_mock.calls


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"to": ["other@example.org"]}, r"^to holds an address other than demo's own"),
        ({"to": ["user@example.com"], "cc": ["x@example.org"]}, r"^cc holds an address other"),
        ({"to": ["user@example.com", "x@example.org"]}, r"^to holds an address other"),
        ({"to": ["user@example.com"], "bcc": ["a@example.org, user@example.com"]}, r"^bcc "),
        ({"to": []}, r"^to names no address"),
    ],
)
def test_self_only_refuses_any_address_but_demo_s_own(
    recorder: ModuleType, arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message) as info:
        recorder.self_only(arguments, "user@example.com")
    assert "example.org" not in str(info.value), "the refusal names no address"
    recorder.self_only({"to": ["Demo <USER@example.com>"]}, "user@example.com")


@pytest.mark.parametrize("body", ["Quokka marmalade", "Käsekuchen für Zürich"])
@pytest.mark.parametrize(
    ("task", "subject", "kept"),
    [
        ("create_draft", "xippios-live draft", {"message": {"raw": REDACTED}}),
        ("send_message", "xippios-live send", {"raw": REDACTED}),
    ],
)
def test_a_composing_recording_is_written_and_keeps_nothing_of_the_message(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    task: str,
    subject: str,
    kept: dict[str, Any],
    body: str,
) -> None:
    """From the command line to the file, the recorded answer served.

    The check runs after the write was sent, so a file it refuses is a message sent for
    nothing. NOT RECORDED: the profile, the discovery document's ``Profile`` with a made-up
    address (conventions §10, kind 2), since the recorded one holds the placeholder, which
    would hide an address that the scrub left.
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    own = "demo.inbox@example.net"
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    token = replay_fixture("oauth2_token", "write")
    profile = respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": own, **counts})
    write = replay_fixture(task, "ok")
    assert recorder.main([task, "ok", f"subject={subject}", f"body={body}", "confirm=true"]) == 0
    assert (token.call_count, profile.call_count, write.call_count) == (2, 1, 1)
    sent = sent_bodies(write)[-1]
    raw = sent.get("message", sent)["raw"]
    message = email.message_from_bytes(unb64url(raw), policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    assert (message["To"], message["Subject"]) == (own, subject), "to demo's own address alone"
    assert message.get_content().strip() == body
    files = list((tmp_path / "fixtures" / task).iterdir())
    assert [path.name for path in files] == ["ok.json"], "the profile read is not recorded"
    text = files[0].read_text()
    written = load_fixture(files[0])
    assert json.loads(written.request.body or "") == kept
    served = load_fixture(fixture_path(ROOT / "tests" / "fixtures", task, "ok"))
    assert written.response.body == served.response.body
    for word in ("demo.inbox", "xippios-live", *body.split()):
        forms = {word, json.dumps(word)[1:-1], quote(word, safe=""), quote_plus(word)}
        assert not [form for form in forms if form in text]
    pieces = {raw[at : at + 8] for at in range(len(raw) - 7)}
    assert not [piece for piece in pieces if piece in text], "no piece of the base64url text"


def test_a_recording_with_files_and_html_keeps_nothing_of_them(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The files and the HTML go to Gmail inside ``raw``, which the file keeps as ``REDACTED``.

    NOT RECORDED: the profile, the discovery document's ``Profile`` with a made-up address
    (conventions §10, kind 2), as in the test above.
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    own = "demo.inbox@example.net"
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    content = b"A note that no fixture keeps.\n"
    note = tmp_path / "note.txt"
    note.write_bytes(content)
    replay_fixture("oauth2_token", "write")
    respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": own, **counts})
    write = replay_fixture("send_message", "ok")
    argv = [
        "send_message",
        "attached",
        "subject=xippios-live attached",
        "body=b",
        "html=<p>An HTML part</p>",
        f"attachments={note}",
        "confirm=true",
    ]
    assert recorder.main(argv) == 0
    raw = sent_bodies(write)[-1]["raw"]
    message = email.message_from_bytes(unb64url(raw), policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    (file,) = message.iter_attachments()
    assert (file.get_filename(), file.get_payload(decode=True)) == ("note.txt", content)
    path = tmp_path / "fixtures" / "send_message" / "attached.json"
    assert json.loads(load_fixture(path).request.body or "") == {"raw": REDACTED}
    text = path.read_text()
    encoded = base64.b64encode(content).decode()
    for piece in ("A note", "An HTML part", "note.txt", encoded[:12], encoded[-12:]):
        assert piece not in text


def test_a_draft_is_deleted_and_recorded_by_its_id(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """What cleans up after ``create_draft``: its subject read, then one request, answered
    without a body.

    NOT RECORDED: the draft's headers, ``made_up_draft``'s (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    token = replay_fixture("oauth2_token", "write")
    delete = replay_fixture("delete_draft", "ok")
    served = load_fixture(fixture_path(ROOT / "tests" / "fixtures", "delete_draft", "ok"))
    draft_id = served.request.url.rsplit("/", 1)[-1]
    read = respx_mock.get(f"{GMAIL}/drafts/{draft_id}").respond(
        200, json=made_up_draft("xippios-live draft", To=OWN)
    )
    assert recorder.main(["delete_draft", "ok", f"id={draft_id}", "confirm=true"]) == 0
    assert (token.call_count, read.call_count, delete.call_count) == (2, 1, 1)
    written = load_fixture(tmp_path / "fixtures" / "delete_draft" / "ok.json")
    assert (written.request, written.response) == (served.request, served.response)
    assert [path.name for path in (tmp_path / "fixtures" / "delete_draft").iterdir()] == [
        "ok.json"
    ], "the check is not recorded"


OWN = "demo.inbox@example.net"
"""Demo's made-up address, as the profiles below answer it."""


def made_up_draft(subject: str, **headers: str) -> dict[str, Any]:
    """A draft as ``drafts.get`` answers it with ``format=metadata``: the discovery document's
    ``Draft`` in the shape of ``create_draft/ok``'s answer, its message's Subject ``subject``
    and the headers ``headers`` (``To=...``), made up (conventions §10, kind 2)."""
    found = [{"name": "Subject", "value": subject}]
    found += [{"name": name, "value": value} for name, value in headers.items()]
    message = {"id": "m1", "threadId": "m1", "labelIds": ["DRAFT"], "payload": {"headers": found}}
    return {"id": "r-1", "message": message}


# NOT RECORDED: the answers to the writes, the discovery document's Draft and Message
# and drafts.delete's empty answer, made up (conventions §10, kind 2).
DRAFT_WRITES = [
    (
        "update_draft",
        ["subject=xippios-live changed", "body=Marmalade"],
        "PUT",
        "drafts/r-1",
        httpx.Response(200, json={"id": "r-1", "message": {"id": "m2", "threadId": "m2"}}),
    ),
    (
        "send_draft",
        [],
        "POST",
        "drafts/send",
        httpx.Response(200, json={"id": "m1", "threadId": "m1", "labelIds": ["SENT"]}),
    ),
    ("delete_draft", [], "DELETE", "drafts/r-1", httpx.Response(204)),
]
"""Each write on a stored draft: its task, its own arguments beside ``id=r-1 confirm=true``,
its request and Gmail's answer."""


@pytest.mark.parametrize(("subject", "status"), [("Lunch", 1), ("xippios-live draft", 0)])
@pytest.mark.parametrize(
    ("task", "arguments", "method", "path", "answer"),
    DRAFT_WRITES,
    ids=[write[0] for write in DRAFT_WRITES],
)
def test_only_a_marked_draft_is_changed_sent_or_deleted(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    task: str,
    arguments: list[str],
    method: str,
    path: str,
    answer: httpx.Response,
    subject: str,
    status: int,
) -> None:
    """The draft's subject is read first (``format=metadata``, 20 units), and one without the
    marker stops the write; a draft changed or sent is addressed to demo's own address.

    NOT RECORDED: the draft, ``made_up_draft``'s, and the profile, the discovery document's
    ``Profile`` with a made-up address (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    profile = respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": OWN, **counts})
    read = respx_mock.get(f"{GMAIL}/drafts/r-1").respond(200, json=made_up_draft(subject, To=OWN))
    write = respx_mock.route(method=method, url=f"{GMAIL}/{path}").mock(return_value=answer)
    assert recorder.main([task, "ok", "id=r-1", *arguments, "confirm=true"]) == status
    lines = capsys.readouterr().out.splitlines()
    # A confirmed update reads the draft's headers itself, after the check, before its write.
    assert read.call_count == (2 if task == "update_draft" and status == 0 else 1)
    assert {httpx.URL(url).params.get("format") for url in sent_urls(read)} == {"metadata"}
    assert lines[0] == "checked: GET the draft's headers (20 quota units)"
    assert write.call_count == (1 if status == 0 else 0)
    assert profile.call_count == (1 if status == 0 and task != "delete_draft" else 0)
    assert (tmp_path / "fixtures" / task).exists() == (status == 0)
    if status == 1:
        assert lines[1:] == [
            f"nothing written: {task} refused: the draft's subject carries no xippios-live"
        ]
    elif task == "update_draft":
        raw = sent_bodies(write)[0]["message"]["raw"]
        message = email.message_from_bytes(unb64url(raw), policy=email.policy.default)
        assert (message["To"], message["Subject"]) == (OWN, "xippios-live changed")
    elif task == "send_draft":
        assert sent_bodies(write) == [{"id": "r-1"}]


def test_an_update_that_names_no_original_takes_an_empty_subject_and_keeps_the_marked_one(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The update keeps the draft's subject, which the recorder read and held to the marker
    before the task ran, so the message written carries the marker; with an original named,
    an empty subject would take the original's, and the command line refuses it.

    NOT RECORDED: the draft, ``made_up_draft``'s, the profile and the answer to the write, the
    discovery document's ``Profile`` and ``Draft`` with made-up values (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": OWN, **counts})
    read = respx_mock.get(f"{GMAIL}/drafts/r-1").respond(
        200, json=made_up_draft("xippios-live draft", To=OWN)
    )
    write = respx_mock.put(f"{GMAIL}/drafts/r-1").respond(
        200, json={"id": "r-1", "message": {"id": "m2", "threadId": "m2"}}
    )
    argv = ["update_draft", "ok", "id=r-1", "subject=", "body=Marmalade", "confirm=true"]
    assert recorder.main(argv) == 0
    assert read.call_count == 2, "the recorder's check, then the task's own read"
    raw = sent_bodies(write)[0]["message"]["raw"]
    message = email.message_from_bytes(unb64url(raw), policy=email.policy.default)
    assert (message["To"], message["Subject"]) == (OWN, "xippios-live draft")
    assert sorted(path.name for path in (tmp_path / "fixtures" / "update_draft").iterdir()) == [
        "ok.json",
        "ok_2.json",
    ], "the read of the draft's headers, then the write"


@pytest.mark.parametrize(
    ("headers", "refusal"),
    [
        ({"To": "other@example.org"}, "the draft's to holds an address other than demo's own"),
        ({"To": OWN, "Cc": "other@example.org"}, "the draft's cc holds an address other"),
        ({"To": OWN, "Bcc": "Other <other@example.org>"}, "the draft's bcc holds an address"),
        ({"To": f"{OWN}, other@example.org"}, "the draft's to holds an address other"),
        ({}, "the draft's to names no address"),
    ],
    ids=["to", "cc", "bcc", "two", "none"],
)
def test_a_draft_is_sent_to_demo_s_own_address_alone(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    headers: dict[str, str],
    refusal: str,
) -> None:
    """The draft's To, Cc and Bcc, read with its subject, are held to demo's own address, read
    from the profile, before the send; the refusal names no address.

    NOT RECORDED: the draft, ``made_up_draft``'s, and the profile, as above (conventions §10,
    kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    profile = respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": OWN, **counts})
    respx_mock.get(f"{GMAIL}/drafts/r-1").respond(
        200, json=made_up_draft("xippios-live draft", **headers)
    )
    send = respx_mock.post(f"{GMAIL}/drafts/send").respond(200, json={"id": "m1"})
    assert recorder.main(["send_draft", "ok", "id=r-1", "confirm=true"]) == 1
    out = capsys.readouterr().out
    assert out.splitlines()[-1].startswith(f"nothing written: send_draft refused: {refusal}")
    assert "example.org" not in out
    assert "demo.inbox" not in out
    assert (profile.call_count, send.call_count) == (1, 0)
    assert not (tmp_path / "fixtures").exists()


@pytest.mark.parametrize(
    ("task", "verb"), [("trash_message", "trash"), ("untrash_message", "untrash")]
)
@pytest.mark.parametrize(("subject", "status"), [("Lunch", 1), ("xippios-live send", 0)])
def test_only_a_marked_message_is_trashed_or_untrashed(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    subject: str,
    status: int,
    task: str,
    verb: str,
) -> None:
    """The subject is read before the write, and one without the marker stops it.

    NOT RECORDED: the message and the answer to the write, the discovery document's ``Message``
    with a made-up subject, in the shape of the recorded ones (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    token = replay_fixture("oauth2_token", "ok")
    metadata = {"id": "m1", "payload": {"headers": [{"name": "Subject", "value": subject}]}}
    read = respx_mock.get(f"{GMAIL}/messages/m1").respond(200, json=metadata)
    labels = ["TRASH"] if verb == "trash" else ["INBOX"]
    write = respx_mock.post(f"{GMAIL}/messages/m1/{verb}").respond(
        200, json={"id": "m1", "threadId": "m1", "labelIds": labels}
    )
    assert recorder.main([task, "ok", "id=m1", "confirm=true"]) == status
    assert read.call_count == 1
    assert httpx.URL(sent_urls(read)[0]).params.get_list("metadataHeaders") == ["Subject"]
    assert (token.call_count, write.call_count) == ((2, 1) if status == 0 else (1, 0))
    assert (tmp_path / "fixtures" / task).exists() == (status == 0)


@pytest.mark.parametrize(("subject", "status"), [("Lunch", 1), ("xippios-live send", 0)])
def test_only_a_marked_message_is_modified(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    subject: str,
    status: int,
) -> None:
    """As for the trash: the subject is read before the write.

    NOT RECORDED: the message and the answer to the write, the discovery document's ``Message``
    with a made-up subject, in the shape of the recorded ones (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    metadata = {"id": "m1", "payload": {"headers": [{"name": "Subject", "value": subject}]}}
    read = respx_mock.get(f"{GMAIL}/messages/m1").respond(200, json=metadata)
    modify = respx_mock.post(f"{GMAIL}/messages/m1/modify").respond(
        200, json={"id": "m1", "threadId": "m1", "labelIds": ["STARRED"]}
    )
    argv = ["modify_message", "ok", "id=m1", "add_label_ids=STARRED", "confirm=true"]
    assert recorder.main(argv) == status
    assert read.call_count == 1
    assert httpx.URL(sent_urls(read)[0]).params.get_list("metadataHeaders") == ["Subject"]
    assert modify.call_count == (1 if status == 0 else 0)
    assert (tmp_path / "fixtures" / "modify_message").exists() == (status == 0)


# What the recorder says of a write it sent and did not record, and of a refused read ----


DRAFT = ["create_draft", "ok", "subject=xippios-live Quokka", "body=Marmalade on toast"]
"""A confirmed draft's command; its subject's and body's words stand in no output."""


def record_a_draft(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    answer: httpx.Response,
) -> tuple[int, list[str], respx.Route]:
    """``DRAFT`` confirmed, its write answered with ``answer``: the status, the output's lines
    and the write's route; no file is written, and no address, subject or text is printed.

    The profile is the discovery document's ``Profile`` with a made-up address (conventions
    §10, kind 2), as in the composing recording above.
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": OWN, **counts})
    write = respx_mock.post(f"{GMAIL}/drafts").mock(return_value=answer)
    status = recorder.main([*DRAFT, "confirm=true"])
    out = capsys.readouterr().out
    assert not (tmp_path / "fixtures").exists(), "no file is written"
    assert not [word for word in ("demo.inbox", "Quokka", "Marmalade", "toast") if word in out]
    assert write.call_count == 1, "the write is sent once"
    return status, out.splitlines(), write


def test_a_draft_whose_file_is_refused_is_named_by_its_id(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The line ``sent:`` names the draft that Gmail stored, which ``delete_draft`` takes.

    NOT RECORDED: ``create_draft/ok``'s recorded answer with a made-up access token's shape
    set in its message's ``snippet`` in memory, a form Gmail was not seen to send
    (conventions §10, kind 4).
    """
    recorded = load_fixture(fixture_path(ROOT / "tests" / "fixtures", "create_draft", "ok"))
    stored = json.loads(recorded.response.body)
    stored["message"]["snippet"] = ACCESS
    answer = httpx.Response(recorded.response.status, json=stored)
    status, lines, _ = record_a_draft(
        recorder, replay_fixture, respx_mock, monkeypatch, tmp_path, capsys, answer
    )
    assert status == 1
    assert lines[:2] == [
        "checked: GET profile (1 quota unit)",
        f"sent: POST 200 (10 quota units), id {stored['id']}",
    ]
    assert lines[2].startswith("nothing written: fixtures/create_draft/ok.json: the fixture")
    assert len(lines) == 3


def test_a_draft_that_the_task_refuses_after_its_write_is_named_by_its_id(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The responses that came before the task's error are printed, each with its id.

    NOT RECORDED: a ``Draft`` whose ``message`` is no object, which fails the model after the
    write and which Gmail was not seen to send (conventions §10, kind 5).
    """
    answer = httpx.Response(200, json={"id": "r-made-up-2", "message": "no message"})
    status, lines, _ = record_a_draft(
        recorder, replay_fixture, respx_mock, monkeypatch, tmp_path, capsys, answer
    )
    assert status == 1
    assert lines[1] == "sent: POST 200 (10 quota units), id r-made-up-2"
    assert lines[2].startswith("nothing written: create_draft raised ValidationError: ")
    assert len(lines) == 3, "an answer that names an id was applied: no sentence of doubt"


def test_a_draft_whose_write_met_a_503_may_have_been_applied(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No answer names an id, so the recorder says that the write may have been applied and
    what finds it.

    NOT RECORDED: the ``backendError`` sample of ``docs/upstream/pages/handle-errors.md`` as a
    503, one of the statuses the page lists beside it (conventions §10, kind 2).
    """
    error = {"domain": "global", "reason": "backendError", "message": "Backend Error"}
    body = {"error": {"errors": [error], "code": 503, "message": "Backend Error"}}
    status, lines, _ = record_a_draft(
        recorder,
        replay_fixture,
        respx_mock,
        monkeypatch,
        tmp_path,
        capsys,
        httpx.Response(503, json=body),
    )
    assert status == 1
    assert lines[1] == "sent: POST 503 (10 quota units)"
    assert lines[2].startswith("nothing written: create_draft raised UpstreamError: 503 from POST")
    assert lines[2].endswith("The request was sent once and its outcome is unknown.")
    assert lines[3:] == [
        'the write may have been applied: the search subject:"xippios-live" finds it, '
        "in:drafts for a draft"
    ]


@pytest.mark.parametrize(
    ("argv", "status", "error", "units"),
    [
        (["get_message", "missing", "id=1000000000000000"], 404, "NotFoundError", 60),
        (
            ["list_messages", "bad_token", "page_token=not-a-page-token"],
            400,
            "InvalidRequestError",
            5,
        ),
    ],
    ids=["404", "400"],
)
def test_a_read_that_gmail_refuses_is_recorded(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    status: int,
    error: str,
    units: int,
) -> None:
    """A read task's 404 or 400 is written as its fixture, so a replay holds the class: the
    recordings of an unknown id and of a bad page token, replayed, are written again as they
    stand."""
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    read = replay_fixture(argv[0], argv[1])
    assert recorder.main(argv) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"sent: GET {status} ({units} quota units)"
    assert lines[1].startswith(f"{argv[0]} raised {error}: ")
    assert lines[1].endswith("; its answer is recorded")
    assert lines[2].endswith(f"-> fixtures/{argv[0]}/{argv[1]}.json")
    written = load_fixture(tmp_path / "fixtures" / argv[0] / f"{argv[1]}.json")
    kept = load_fixture(ROOT / "tests" / "fixtures" / argv[0] / f"{argv[1]}.json")
    assert written.response.status == status
    assert (written.request, written.response.body) == (kept.request, kept.response.body)
    assert read.call_count == 1


def test_a_read_s_5xx_is_not_recorded(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A failure is no refusal: the line ``sent:`` and the error, nothing written.

    NOT RECORDED: the ``backendError`` sample of ``docs/upstream/pages/handle-errors.md``
    (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    error = {"domain": "global", "reason": "backendError", "message": "Backend Error"}
    body = {"error": {"errors": [error], "code": 500, "message": "Backend Error"}}
    respx_mock.get(f"{GMAIL}/messages/1000000000000000").respond(500, json=body)
    assert recorder.main(["get_message", "missing", "id=1000000000000000"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "sent: GET 500 (60 quota units)"
    assert lines[1].startswith("nothing written: get_message raised UpstreamError: 500 from GET")
    assert not (tmp_path / "fixtures").exists()


def gmail_403(reason: str, message: str) -> dict[str, Any]:
    """The sample for ``reason`` of ``docs/upstream/pages/handle-errors.md``, an HTTP 403."""
    error = {"domain": "global", "reason": reason, "message": message}
    return {"error": {"errors": [error], "code": 403, "message": message}}


def test_a_read_s_403_is_recorded_as_a_404_and_a_400_are(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A refusal of the read that is no spent quota is written as the task's fixture, so that a
    replay holds its class, ``AuthError``.

    NOT RECORDED: the sample for ``domainPolicy`` of ``docs/upstream/pages/handle-errors.md``,
    which no read of the demo account was seen to send (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    body = gmail_403("domainPolicy", "The domain administrators have disabled Gmail apps.")
    read = respx_mock.get(f"{GMAIL}/messages/1000000000000000").respond(403, json=body)
    assert recorder.main(["get_message", "refused", "id=1000000000000000"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "sent: GET 403 (60 quota units)"
    assert lines[1].startswith("get_message raised AuthError: ")
    assert lines[1].endswith("; its answer is recorded")
    assert lines[2].endswith("-> fixtures/get_message/refused.json")
    written = load_fixture(tmp_path / "fixtures" / "get_message" / "refused.json")
    assert written.response.status == 403
    assert json.loads(written.response.body) == body
    assert read.call_count == 1


def test_a_read_s_403_of_a_spent_quota_is_not_recorded(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A spent quota is no refusal of the read as asked: the line ``sent:`` and the error,
    nothing written, as for a 5xx.

    NOT RECORDED: the sample for ``userRateLimitExceeded`` of
    ``docs/upstream/pages/handle-errors.md`` (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "ok")
    body = gmail_403("userRateLimitExceeded", "User Rate Limit Exceeded")
    respx_mock.get(f"{GMAIL}/messages/1000000000000000").respond(403, json=body)
    assert recorder.main(["get_message", "refused", "id=1000000000000000"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "sent: GET 403 (60 quota units)"
    assert lines[1].startswith("nothing written: get_message raised RateLimitError: ")
    assert not (tmp_path / "fixtures").exists()


@pytest.mark.parametrize(
    ("method", "path", "units"),
    [
        ("POST", "drafts", 10),
        ("DELETE", "drafts/r-1", 10),
        ("POST", "messages/send", 100),
        ("POST", "messages/m1/modify", 5),
        ("POST", "messages/m1/trash", 20),
        ("POST", "messages/m1/untrash", 5),
        ("PUT", "drafts/r-1", 15),
        ("POST", "drafts/send", 100),
        ("PUT", "messages/m1", None),
        ("DELETE", "messages/m1", None),
    ],
)
def test_the_units_of_a_write_follow_the_quota_page(
    recorder: ModuleType, method: str, path: str, units: int | None
) -> None:
    assert recorder.units_of(f"{GMAIL}/{path}", method) == units


# Labels: made, changed and deleted only with the marker -------------------------------

LABEL_COLOR = '{"textColor": "#ffffff", "backgroundColor": "#16a766"}'
"""A colour of the palette that ``schemas.LabelColor`` lists, as the command line takes it."""


def made_up_label(name: str) -> dict[str, Any]:
    """A user label as ``labels.get`` answers it: the discovery document's ``Label`` in the
    shape of ``list_labels/ok``'s items, named ``name``, made up (conventions §10, kind 2)."""
    return {"id": "Label_7", "name": name, "type": "user", "messagesTotal": 0}


@pytest.mark.parametrize(
    "argv",
    [
        ["create_label", "ok", "name=Invoices", "confirm=true"],
        ["create_label", "ok", "confirm=true"],
        ["create_label", "ok", "name=xippios-live label", "color=green"],
        ["create_label", "ok", "name=xippios-live label", 'color={"textColor": 1}x'],
        ["update_label", "ok", "id=Label_7", "name=Invoices", "confirm=true"],
        ["delete_label", "ok", "confirm=true"],
        ["get_label", "ok"],
    ],
    ids=[
        "unmarked",
        "nameless",
        "colour-no-json",
        "colour-bad-json",
        "renamed-unmarked",
        "no-id",
        "get-no-id",
    ],
)
def test_a_label_recording_refuses_before_any_request(
    recorder: ModuleType, respx_mock: respx.MockRouter, argv: list[str]
) -> None:
    """A label that demo makes, or names anew, carries the marker in its name."""
    with pytest.raises(SystemExit) as info:
        recorder.main(argv)
    assert info.value.code == 2
    assert not respx_mock.calls


def test_a_colour_is_given_as_a_json_object(recorder: ModuleType) -> None:
    args = recorder.parse_args(
        ["create_label", "ok", "name=xippios-live label", f"color={LABEL_COLOR}", "confirm=true"]
    )
    color = args.task_arguments["color"]
    assert (color.text_color, color.background_color) == ("#ffffff", "#16a766")
    assert args.task_arguments["name"] == "xippios-live label"
    assert args.task_arguments["confirm"] is True
    args = recorder.parse_args(
        ["update_label", "ok", "id=Label_7", "label_list_visibility=labelHide"]
    )
    assert args.task_arguments == {"id": "Label_7", "label_list_visibility": "labelHide"}


def test_a_marked_label_is_made_without_a_check_and_recorded(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The marker stands in the name given, so nothing is read before the write.

    NOT RECORDED: the answer, ``made_up_label``'s (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    token = replay_fixture("oauth2_token", "write")
    write = respx_mock.post(f"{GMAIL}/labels").respond(
        200, json=made_up_label("xippios-live label")
    )
    argv = ["create_label", "ok", "name=xippios-live label", f"color={LABEL_COLOR}", "confirm=true"]
    assert recorder.main(argv) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "sent: POST 200 (5 quota units), id Label_7"
    assert (token.call_count, write.call_count) == (1, 1), "no check before the write"
    assert sent_bodies(write) == [{"name": "xippios-live label", "color": json.loads(LABEL_COLOR)}]
    written = load_fixture(tmp_path / "fixtures" / "create_label" / "ok.json")
    assert json.loads(written.request.body or "") == sent_bodies(write)[0]


# NOT RECORDED: the answers to the writes, the discovery document's Label and labels.delete's
# empty answer, made up (conventions §10, kind 2).
LABEL_WRITES = [
    (
        "update_label",
        ["name=xippios-live label renamed"],
        "PATCH",
        httpx.Response(200, json=made_up_label("xippios-live label renamed")),
    ),
    ("delete_label", [], "DELETE", httpx.Response(204)),
]
"""Each write on a stored label: its task, its own arguments beside ``id=Label_7
confirm=true``, its method and Gmail's answer."""


@pytest.mark.parametrize(("name", "status"), [("Invoices", 1), ("xippios-live label", 0)])
@pytest.mark.parametrize(
    ("task", "arguments", "method", "answer"), LABEL_WRITES, ids=[w[0] for w in LABEL_WRITES]
)
def test_only_a_marked_label_is_changed_or_deleted(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    task: str,
    arguments: list[str],
    method: str,
    answer: httpx.Response,
    name: str,
    status: int,
) -> None:
    """The label's name is read first (``labels.get``, 1 unit, not recorded), and one without
    the marker stops the write, a system label's among them.

    NOT RECORDED: the label, ``made_up_label``'s (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    read = respx_mock.get(f"{GMAIL}/labels/Label_7").respond(200, json=made_up_label(name))
    write = respx_mock.route(method=method, url=f"{GMAIL}/labels/Label_7").mock(return_value=answer)
    assert recorder.main([task, "ok", "id=Label_7", *arguments, "confirm=true"]) == status
    lines = capsys.readouterr().out.splitlines()
    assert read.call_count == 1
    assert lines[0] == "checked: GET the label's name (1 quota unit)"
    assert write.call_count == (1 if status == 0 else 0)
    assert (tmp_path / "fixtures" / task).exists() == (status == 0)
    if status == 1:
        assert lines[1:] == [
            f"nothing written: {task} refused: the label's name carries no xippios-live"
        ]
    else:
        files = [path.name for path in (tmp_path / "fixtures" / task).iterdir()]
        assert files == ["ok.json"], "the check is not recorded"
    if status == 0 and task == "update_label":
        assert sent_bodies(write) == [{"name": "xippios-live label renamed"}]


def test_a_label_whose_write_met_a_503_may_have_been_made(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """No answer names an id, so the recorder says what finds the label.

    NOT RECORDED: the ``backendError`` sample of ``docs/upstream/pages/handle-errors.md`` as a
    503, one of the statuses the page lists beside it (conventions §10, kind 2).
    """
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    error = {"domain": "global", "reason": "backendError", "message": "Backend Error"}
    body = {"error": {"errors": [error], "code": 503, "message": "Backend Error"}}
    write = respx_mock.post(f"{GMAIL}/labels").respond(503, json=body)
    assert recorder.main(["create_label", "ok", "name=xippios-live label", "confirm=true"]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert write.call_count == 1, "sent once"
    assert lines[0] == "sent: POST 503 (5 quota units)"
    assert lines[1].endswith("The request was sent once and its outcome is unknown.")
    assert lines[2:] == [
        "the write may have been applied: list_labels names a label whose name carries xippios-live"
    ]
    assert not (tmp_path / "fixtures").exists()


@pytest.mark.parametrize(
    ("method", "path", "units"),
    [
        ("GET", "labels/Label_7", 1),
        ("POST", "labels", 5),
        ("PATCH", "labels/Label_7", 5),
        ("DELETE", "labels/Label_7", 5),
        ("PUT", "labels/Label_7", None),
    ],
)
def test_the_units_of_a_label_s_call_follow_the_quota_page(
    recorder: ModuleType, method: str, path: str, units: int | None
) -> None:
    """``labels.patch`` has no row of its own: ``labels.update``'s 5, the same change; the
    recorder sends no ``labels.update``."""
    assert recorder.units_of(f"{GMAIL}/{path}", method) == units


# The send-as list ----------------------------------------------------------------------

SEND_AS_URL = f"{GMAIL}/settings/sendAs"
PRIMARY, ALIAS = "demo.inbox@example.net", "Alias.Sender@corp.example.org"
SMTP_USER, SMTP_PASSWORD = "alias.sender", "made-up-smtp-password"  # pragma: allowlist secret


def made_up_send_as() -> dict[str, Any]:
    """A ``settings.sendAs.list`` answer in the discovery document's ``ListSendAsResponse`` and
    ``SendAs`` shapes, with made-up values: the primary with a name and a signature, then an
    alias with neither, whose reply-to is the primary's address in other letter cases and whose
    SMTP relay carries the two fields that Gmail never fills."""
    return {
        "sendAs": [
            {
                "sendAsEmail": PRIMARY,
                "displayName": "Demo Inbox",
                "replyToAddress": "",
                "signature": f'<div>Demo Inbox, <a href="mailto:{PRIMARY}">mail</a></div>',
                "isPrimary": True,
                "isDefault": True,
            },
            {
                "sendAsEmail": ALIAS,
                "displayName": "",
                "replyToAddress": "Demo.Inbox@example.net",
                "signature": "",
                "isDefault": False,
                "treatAsAlias": True,
                "verificationStatus": "accepted",
                "smtpMsa": {
                    "host": "smtp.corp.example.org",
                    "port": 587,
                    "securityMode": "starttls",
                    "username": SMTP_USER,
                    "password": SMTP_PASSWORD,
                },
            },
        ]
    }


def send_as_exchange(body: Any) -> httpx.Response:
    """A ``settings.sendAs.list`` answered with ``body``, a list made up in memory.

    The exchange is an input of the test, not an answer from Gmail.
    """
    return httpx.Response(200, json=body, request=httpx.Request("GET", SEND_AS_URL))


def test_each_send_as_address_gets_a_placeholder_of_its_own(recorder: ModuleType) -> None:
    """Numbered in the list's order, so a replay tells the rows apart, and the same address in
    another field, compared without regard to case, the same placeholder."""
    fixture = scrubbed(recorder, send_as_exchange(made_up_send_as()))
    primary, alias = json.loads(fixture.response.body)["sendAs"]
    assert (primary["sendAsEmail"], alias["sendAsEmail"]) == (
        "send-as-1@example.com",
        "send-as-2@example.com",
    )
    assert alias["replyToAddress"] == "send-as-1@example.com", "the primary's, in other cases"
    assert primary["replyToAddress"] == ""
    assert (primary["isPrimary"], primary["isDefault"]) == (True, True)
    assert (alias["verificationStatus"], alias["treatAsAlias"]) == ("accepted", True)
    assert recorder.check(fixture_text(fixture), fixture) == []
    text = fixture_text(fixture)
    assert PRIMARY not in text
    assert ALIAS.lower() not in text.lower()


def test_a_send_as_name_signature_and_smtp_host_become_fixed_words(recorder: ModuleType) -> None:
    """An empty name or signature stays empty, which tells a row without one; the relay keeps
    its port and security mode, and its username and password, which Gmail never fills, are
    redacted should they come."""
    fixture = scrubbed(recorder, send_as_exchange(made_up_send_as()))
    primary, alias = json.loads(fixture.response.body)["sendAs"]
    assert (primary["displayName"], primary["signature"]) == ("User", "Signature")
    assert (alias["displayName"], alias["signature"]) == ("", "")
    assert alias["smtpMsa"] == {
        "host": "smtp.example.com",
        "port": 587,
        "securityMode": "starttls",
        "username": REDACTED,
        "password": REDACTED,
    }
    assert (recorder.SEND_AS_NAME, recorder.SEND_AS_SIGNATURE, recorder.SEND_AS_HOST) == (
        "User",
        "Signature",
        "smtp.example.com",
    )


def test_the_send_as_step_returns_every_value_that_it_replaced(recorder: ModuleType) -> None:
    """What core looks for in the fixture afterwards (sdk-core ADR-0066, decisions 1 and 2;
    https://github.com/xippios/sdk-google-mail/issues/190): the addresses, the relay's username
    and password, and the name, the signature and the host that became fixed words. An empty
    name or signature stays empty, and a value that is its fixed word already is no
    replacement, so neither is returned."""
    listing = made_up_send_as()
    primary, alias = listing["sendAs"]
    _, replaced = recorder.step(fixture_from_response(send_as_exchange(listing)))
    assert set(replaced) == {
        PRIMARY,
        ALIAS,
        "Demo.Inbox@example.net",
        SMTP_USER,
        SMTP_PASSWORD,
        "Demo Inbox",
        primary["signature"],
        "smtp.corp.example.org",
    }
    primary.update(displayName="User", signature="Signature")
    alias["smtpMsa"]["host"] = "smtp.example.com"
    _, replaced = recorder.step(fixture_from_response(send_as_exchange(listing)))
    assert set(replaced) == {PRIMARY, ALIAS, "Demo.Inbox@example.net", SMTP_USER, SMTP_PASSWORD}


def test_a_send_as_name_that_stands_elsewhere_in_the_answer_refuses_the_recording(
    recorder: ModuleType,
) -> None:
    """Core searches the whole fixture for each value that the step returned, as a plain
    substring in its letter case, keys and fixed words among it (sdk-core ADR-0066, decision 2),
    so a display name that is also a word of the answer, ``Alias`` in the key ``treatAsAlias``,
    refuses the recording, which writes nothing and names no value: it fails closed. The list
    is ``made_up_send_as`` with that name, an input of the test, not an answer from Gmail."""
    listing = made_up_send_as()
    listing["sendAs"][1]["displayName"] = "Alias"
    with pytest.raises(ValueError, match="a value the rewrite step replaced") as info:
        scrubbed(recorder, send_as_exchange(listing))
    assert "Alias" not in str(info.value)


def test_a_scrubbed_send_as_list_passes_the_step_again_unchanged(recorder: ModuleType) -> None:
    """So the step reads a recording of the list as it wrote it."""
    fixture = scrubbed(recorder, send_as_exchange(made_up_send_as()))
    assert '"sendAsEmail": "send-as-2@example.com"' in fixture.response.body
    again, replaced = recorder.step(fixture)
    assert replaced == []
    assert fixture_text(again) == fixture_text(fixture)


def scrubbed_send_as(recorder: ModuleType, **changed: Any) -> Fixture:
    """The scrubbed list of ``made_up_send_as``, its alias's row then ``changed`` in memory.

    The changed row is an input of the test, not an answer from Gmail.
    """
    fixture = scrubbed(recorder, send_as_exchange(made_up_send_as()))
    body = json.loads(fixture.response.body)
    body["sendAs"][1].update(changed)
    return fixture.model_copy(
        update={"response": fixture.response.model_copy(update={"body": json.dumps(body)})}
    )


@pytest.mark.parametrize(
    ("changed", "leak"),
    [
        (
            {"sendAsEmail": "user@example.com"},
            "a send-as row whose sendAsEmail is not send-as-<n>@example.com",
        ),
        (
            {"sendAsEmail": "send-as-1@example.com"},
            "two send-as rows under one placeholder",
        ),
        ({"displayName": "Kai"}, "a send-as displayName other than User"),
        ({"signature": "<div>Kai</div>"}, "a send-as signature other than Signature"),
        (
            {"smtpMsa": {"host": "smtp.corp.example.org", "port": 587}},
            "an SMTP host other than smtp.example.com",
        ),
        (
            {"smtpMsa": {"host": "smtp.example.com", "password": SMTP_PASSWORD}},
            "an SMTP username or password that is not REDACTED",
        ),
    ],
    ids=["address", "shared", "name", "signature", "host", "password"],
)
def test_the_check_refuses_a_send_as_row_that_the_step_did_not_make(
    recorder: ModuleType, changed: dict[str, Any], leak: str
) -> None:
    left = scrubbed_send_as(recorder, **changed)
    assert recorder.check(fixture_text(left), left) == [leak]


def test_an_unscrubbed_send_as_list_is_refused(recorder: ModuleType) -> None:
    raw = fixture_from_response(send_as_exchange(made_up_send_as()))
    assert recorder.check(fixture_text(raw), raw) == [
        "an e-mail address other than user@example.com and send-as-<n>@example.com",
        "a send-as displayName other than User",
        "a send-as row whose sendAsEmail is not send-as-<n>@example.com",
        "a send-as signature other than Signature",
        "an SMTP host other than smtp.example.com",
        "an SMTP username or password that is not REDACTED",
    ]


def test_the_send_as_list_is_a_read_task_of_one_unit(recorder: ModuleType) -> None:
    """Recorded through the task, ``settings.sendAs.list`` at 1 unit (``quota.md``)."""
    assert recorder.TASKS["list_send_as"].__name__ == "list_send_as_async"
    assert "list_send_as" not in recorder.WRITE_TASKS
    assert recorder.units_of(SEND_AS_URL) == 1


# A composing recording from demo's alias ----------------------------------------------

DEMO_ALIAS = "Alias.Sender@corp.example.org"
PENDING = "pending.alias@corp.example.org"


def made_up_aliases(*, accepted: bool = True) -> dict[str, Any]:
    """Demo's send-as list: its primary, an alias that Gmail has not accepted, and, where
    ``accepted`` holds, an accepted alias with a name, in the discovery document's
    ``ListSendAsResponse`` and ``SendAs`` shapes with made-up values (conventions §10,
    kind 2)."""
    rows: list[dict[str, Any]] = [
        {"sendAsEmail": OWN, "displayName": "Demo Inbox", "isPrimary": True, "isDefault": True},
        {"sendAsEmail": PENDING, "displayName": "Pending", "verificationStatus": "pending"},
    ]
    if accepted:
        rows.append(
            {
                "sendAsEmail": DEMO_ALIAS,
                "displayName": "Demo Sales",
                "isDefault": False,
                "treatAsAlias": True,
                "verificationStatus": "accepted",
            }
        )
    return {"sendAs": rows}


@pytest.mark.parametrize(("task", "write"), [("create_draft", "ok"), ("send_message", "ok")])
@pytest.mark.parametrize("confirm", [True, False], ids=["confirmed", "preview"])
def test_a_recording_from_demo_s_alias_fills_the_sender_and_prints_no_address(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    task: str,
    write: str,
    confirm: bool,
) -> None:
    """``--from-alias``: the check reads the profile and the send-as list through demo's client,
    neither recorded, and fills the first accepted alias, never the pending one; the task then
    reads the list again, in the place of the profile, and that read is recorded, each address
    under a placeholder of its own, before the write. Neither the output nor a file holds an
    address, the alias's name or the message. The profile and the list are made up (conventions
    §10, kind 2), as ``made_up_aliases`` says.
    """
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    token = replay_fixture("oauth2_token", "write")
    profile = respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": OWN, **counts})
    listing = respx_mock.get(SEND_AS_URL).respond(200, json=made_up_aliases())
    sent = replay_fixture(task, write)
    argv = [task, "alias", "subject=xippios-live alias", "body=Marmalade", "--from-alias"]
    assert recorder.main([*argv, *(["confirm=true"] if confirm else [])]) == 0
    out = capsys.readouterr().out
    assert (token.call_count, profile.call_count, listing.call_count) == (2, 1, 2)
    assert "checked: GET the send-as list (1 quota unit)" in out.splitlines()
    files = sorted(each.name for each in (tmp_path / "fixtures" / task).iterdir())
    assert files == (["alias.json", "alias_2.json"] if confirm else ["alias.json"])
    recorded_list = load_fixture(tmp_path / "fixtures" / task / "alias.json")
    assert [row["sendAsEmail"] for row in json.loads(recorded_list.response.body)["sendAs"]] == [
        "send-as-1@example.com",
        "send-as-2@example.com",
        "send-as-3@example.com",
    ]
    texts = [(tmp_path / "fixtures" / task / name).read_text() for name in files]
    for word in ("demo.inbox", "corp.example.org", "Demo Sales", "Marmalade"):
        assert word.lower() not in out.lower()
        assert not [text for text in texts if word.lower() in text.lower()]
    if not confirm:
        assert sent.call_count == 0, "a preview writes nothing"
        return
    assert sent.call_count == 1
    raw = sent_bodies(sent)[-1]
    message = email.message_from_bytes(
        unb64url(raw.get("message", raw)["raw"]), policy=email.policy.default
    )
    assert isinstance(message, EmailMessage)
    (sender,) = message["From"].addresses
    assert (sender.display_name, sender.addr_spec) == ("Demo Sales", DEMO_ALIAS)
    assert message["To"] == OWN, "to demo's own address alone"


def test_a_recording_from_an_alias_that_demo_lacks_is_refused_before_any_write(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A list without an accepted alias beside the primary refuses the recording, which then
    neither skips nor sends from another address; nothing is written. The profile and the list
    are made up (conventions §10, kind 2), as ``made_up_aliases`` says."""
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    replay_fixture("oauth2_token", "write")
    counts = {"messagesTotal": 3, "threadsTotal": 3, "historyId": "1353"}
    respx_mock.get(f"{GMAIL}/profile").respond(200, json={"emailAddress": OWN, **counts})
    listing = respx_mock.get(SEND_AS_URL).respond(200, json=made_up_aliases(accepted=False))
    write = respx_mock.post(f"{GMAIL}/messages/send").respond(200, json={})
    argv = ["send_message", "alias", "subject=xippios-live alias", "body=b", "--from-alias"]
    assert recorder.main([*argv, "confirm=true"]) == 1
    out = capsys.readouterr().out
    assert (
        "nothing written: send_message refused: demo's send-as list holds no alias that Gmail "
        "accepted beside the primary address"
    ) in out
    assert (listing.call_count, write.call_count) == (1, 0)
    assert not (tmp_path / "fixtures").exists()
    assert "corp.example.org" not in out


def test_alias_of_takes_the_first_accepted_address_beside_the_primary(
    recorder: ModuleType,
) -> None:
    """In the list's order; the rows are inputs of the test, not answers from Gmail."""
    rows = ListSendAsResponse.model_validate(made_up_aliases()).send_as
    assert recorder.alias_of(rows) == DEMO_ALIAS
    assert recorder.alias_of(rows[:2]) is None, "the primary and a pending alias"
    assert recorder.alias_of([]) is None


def test_a_draft_read_from_demo_s_alias_keeps_neither_its_name_nor_its_address(
    recorder: ModuleType,
) -> None:
    """The read-backs of run C: a draft or a message from demo's alias is scrubbed as any
    other, its From ``User <user@example.com>``, and passes the check. The message is made up,
    an input of the test, not an answer from Gmail."""
    message = made_up_message()
    for header in message["payload"]["headers"]:
        if header["name"] == "From":
            header["value"] = f"Demo Sales <{DEMO_ALIAS}>"
    url = f"{GMAIL}/drafts/r-1234567890123456789"
    fixture = scrubbed(
        recorder, message_exchange({"id": "r-1234567890123456789", "message": message}, url)
    )
    body = json.loads(fixture.response.body)
    headers = {h["name"]: h["value"] for h in body["message"]["payload"]["headers"]}
    assert headers["From"] == "User <user@example.com>"
    text = fixture_text(fixture)
    assert recorder.check(text, fixture) == []
    assert DEMO_ALIAS.lower() not in text.lower()
    assert "Demo Sales" not in text


DRAFT_ID = "r-1234567890123456789"
MESSAGE_ID = "18f0000000000007"
"""Ids in the shapes Gmail gives them, made up for the commands below."""


@pytest.mark.parametrize(
    ("argv", "alias", "arguments"),
    [
        (["list_send_as", "alias"], False, set()),
        (
            [
                "create_draft",
                "alias_preview",
                "subject=xippios-live alias",
                "body=b",
                "--from-alias",
            ],
            True,
            {"subject", "body"},
        ),
        (
            [
                "create_draft",
                "alias",
                "subject=xippios-live alias",
                "body=b",
                "--from-alias",
                "confirm=true",
            ],
            True,
            {"subject", "body", "confirm"},
        ),
        (["get_draft", "alias", f"id={DRAFT_ID}"], False, {"id"}),
        (
            ["update_draft", "alias", f"id={DRAFT_ID}", "subject=", "body=b", "confirm=true"],
            False,
            {"id", "subject", "body", "confirm"},
        ),
        (["get_draft", "alias_updated", f"id={DRAFT_ID}"], False, {"id"}),
        (["send_draft", "alias", f"id={DRAFT_ID}", "confirm=true"], False, {"id", "confirm"}),
        (["get_message", "alias", f"id={MESSAGE_ID}"], False, {"id"}),
        (["trash_message", "alias", f"id={MESSAGE_ID}", "confirm=true"], False, {"id", "confirm"}),
        (
            [
                "send_message",
                "alias",
                "subject=xippios-live alias send",
                "body=b",
                "--from-alias",
                "confirm=true",
            ],
            True,
            {"subject", "body", "confirm"},
        ),
        (["get_message", "alias_sent", f"id={MESSAGE_ID}"], False, {"id"}),
        (
            ["trash_message", "alias_sent", f"id={MESSAGE_ID}", "confirm=true"],
            False,
            {"id", "confirm"},
        ),
    ],
)
def test_the_recordings_of_a_chosen_sender_are_admitted_as_the_module_lists_them(
    recorder: ModuleType, argv: list[str], alias: bool, arguments: set[str]
) -> None:
    """The commands of the module doc, in its order, offline: each task is known and its
    arguments fill, and none names a sender, which ``--from-alias`` fills at the moment it
    records. The ids are inputs of the test, not answers from Gmail."""
    args = recorder.parse_args(argv)
    assert args.from_alias is alias
    assert set(args.task_arguments) == arguments
    assert recorder.SENDER not in args.task_arguments
