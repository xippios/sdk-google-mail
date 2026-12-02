"""The recorder's own scrub step and its last check, offline, on made-up exchanges.

``scripts/record_fixture.py`` is no package module, so it is loaded from its path. The
values below are made up in the shapes Google's credentials take (``1//``, ``GOCSPX-``,
``ya29.``); none is a credential. The messages are made up in memory in the shape of the
discovery document's ``Message`` (``format=full``): they test the scrubber, not a fixture.

NOT RECORDED, since a recording keeps nothing the scrub removes: every exchange below is
composed from the token answer's table in ``docs/upstream/pages/oauth2-web-server.md``,
the discovery document's schemas and the shapes the fixtures were recorded in, with
made-up values (conventions §10, kind 2). The message's ``raw``, beside a ``format=full``
payload as upstream never sends it, is an input to the scrub under test, no answer of Gmail's.
"""

import base64
import email
import email.policy
import importlib.util
import json
import os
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

ROOT = Path(__file__).resolve().parents[1]
REFRESH = "1//made-up/refresh+token"  # pragma: allowlist secret
CLIENT_ID = "123-made-up.apps.googleusercontent.com"
CLIENT_SECRET = "GOCSPX-made-up-secret"  # pragma: allowlist secret
ACCESS = "ya29.made-up-access-token"  # pragma: allowlist secret
SECRETS = [REFRESH, CLIENT_SECRET, CLIENT_ID, ACCESS]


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
    request = httpx.Request("GET", "https://gmail.googleapis.com/gmail/v1/users/me/profile")
    body = {"emailAddress": "someone.else@example.org", "messagesTotal": 3}
    return httpx.Response(200, json=body, request=request)


def scrubbed(recorder: ModuleType, response: httpx.Response) -> Fixture:
    fixture: Fixture = recorder.rewrite(
        fixture_from_response(response, scrub=Scrub(secrets=SECRETS)), SECRETS
    )
    return fixture


def test_the_refresh_is_written_without_a_credential(recorder: ModuleType) -> None:
    fixture = scrubbed(recorder, refresh_exchange())
    assert fixture.request.body == (
        "client_id=REDACTED&client_secret=REDACTED&grant_type=refresh_token&refresh_token=REDACTED"
    )
    assert json.loads(fixture.response.body)["access_token"] == REDACTED
    text = fixture_text(fixture)
    assert recorder.check(text, fixture, SECRETS) == []
    for shape in recorder.TOKEN_SHAPES:
        assert shape not in text


def test_core_alone_leaves_the_encoded_refresh_token_which_the_check_refuses(
    recorder: ModuleType,
) -> None:
    """A refresh token's ``/`` is ``%2F`` in a form body: core's plain scrub misses it."""
    fixture = fixture_from_response(refresh_exchange(), scrub=Scrub(secrets=SECRETS))
    leaks = recorder.check(fixture_text(fixture), fixture, SECRETS)
    assert "a value of the refresh token, the client pair or an answer's token" in leaks
    assert "a refresh token's shape (1//)" in leaks


def test_every_address_becomes_the_placeholder(recorder: ModuleType) -> None:
    fixture = scrubbed(recorder, profile_exchange())
    assert json.loads(fixture.response.body)["emailAddress"] == "user@example.com"
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []
    raw = fixture_from_response(profile_exchange())
    leaks = recorder.check(fixture_text(raw), raw, SECRETS)
    assert leaks == ["an e-mail address other than user@example.com"]


def test_a_token_field_left_in_an_answer_is_refused(recorder: ModuleType) -> None:
    request = httpx.Request("POST", "https://oauth2.googleapis.com/token")
    response = httpx.Response(200, json={"id_token": "an-unknown-value"}, request=request)
    raw = fixture_from_response(response)
    assert recorder.check(fixture_text(raw), raw, []) == ["a value under id_token"]
    fixture = recorder.rewrite(raw, [])
    assert recorder.check(fixture_text(fixture), fixture, []) == []


def test_forms_of_a_secret_cover_the_encodings(recorder: ModuleType) -> None:
    assert set(recorder.forms_of("1//a+b")) == {"1//a+b", "1%2F%2Fa%2Bb", "1\\/\\/a+b"}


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
        ("drafts", None),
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
    """A ``format=full`` message as upstream shapes it, with everything §2.7 scrubs."""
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
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []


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
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []


def test_an_unscrubbed_message_is_refused(recorder: ModuleType) -> None:
    raw = fixture_from_response(message_exchange(made_up_message()))
    leaks = recorder.check(fixture_text(raw), raw, SECRETS)
    assert leaks == [
        "an e-mail address other than user@example.com",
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
    leaks = recorder.check(fixture_text(left), left, SECRETS)
    assert leaks == ["an e-mail address other than user@example.com"]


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
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []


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
    fixture = scrubbed(recorder, message_exchange(message))
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == [
        "a <...@...> other than <n@example.com> and <user@example.com>, in a decoded body.data"
    ]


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
    assert "a Google account's profile-picture URL" in recorder.check(
        fixture_text(raw), raw, SECRETS
    )
    fixture = scrubbed(recorder, message_exchange(message))
    scrubbed_message = json.loads(fixture.response.body)
    page_after = unb64url(scrubbed_message["payload"]["body"]["data"]).decode()
    assert 'src="https://lh3.googleusercontent.com/a/REDACTED"' in page_after
    assert scrubbed_message["snippet"] == "see https://lh3.googleusercontent.com/a/REDACTED"
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []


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
        if case != "ok":  # the committed fixtures keep "Google", recorded before the rule
            headers = {h["name"]: h["value"] for h in json.loads(body)["payload"]["headers"]}
            assert headers["From"] == "User <user@example.com>"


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
        {"name": "Subject", "value": "Lunch with Alice Example <user@example.com>"},
    ], "Reply-To is off the allowlist; a Subject is no address header"
    assert payload["parts"][0]["headers"] == [
        {"name": "From", "value": "User <user@example.com>"},
        {"name": "Cc", "value": "User <user@example.com>, user@example.com"},
    ]


# The write tasks under the write safety rule ------------------------------------------

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"


def send_exchange(raw: Any) -> httpx.Response:
    """A made-up ``messages.send``: the request with its raw, the answer's ids and labels."""
    request = httpx.Request("POST", f"{GMAIL}/messages/send", json={"raw": raw, "threadId": "t1"})
    body = {"id": "19a0000000000009", "threadId": "t1", "labelIds": ["SENT"]}
    return httpx.Response(200, json=body, request=request)


COMPOSED = b64url("To: demo.inbox@example.net\r\nSubject: xippios-live\r\n\r\nhello\r\n")


def test_a_write_s_raw_is_kept_as_redacted(recorder: ModuleType) -> None:
    """sdk-core ADR-0066, decision 7: a request's field is redacted and never dropped."""
    fixture = scrubbed(recorder, send_exchange(COMPOSED))
    assert json.loads(fixture.request.body or "") == {"raw": REDACTED, "threadId": "t1"}
    assert json.loads(fixture.response.body)["labelIds"] == ["SENT"]
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []


@pytest.mark.parametrize(
    "raw",
    [COMPOSED, f"{REDACTED}{COMPOSED}", f"{REDACTED} ", REDACTED.lower(), "", None, [REDACTED]],
)
def test_any_other_raw_in_the_request_body_is_refused(recorder: ModuleType, raw: Any) -> None:
    left = fixture_from_response(send_exchange(raw))
    leaks = recorder.check(fixture_text(left), left, SECRETS)
    assert leaks == ["a raw field, a whole message, in the request body"]


@pytest.mark.parametrize("raw", [COMPOSED, REDACTED])
def test_an_answer_s_raw_is_dropped_and_refused(recorder: ModuleType, raw: str) -> None:
    """The rule of a request's field speaks of none of an answer's, so ``REDACTED`` goes too."""
    response = message_exchange({"id": "m1", "raw": raw})
    left = fixture_from_response(response)
    leaks = recorder.check(fixture_text(left), left, SECRETS)
    assert leaks == ["a raw field, a whole message"]
    fixture = scrubbed(recorder, response)
    assert json.loads(fixture.response.body) == {"id": "m1"}
    assert recorder.check(fixture_text(fixture), fixture, SECRETS) == []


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
    ],
)
def test_a_write_recording_refuses_before_any_request(
    recorder: ModuleType, respx_mock: respx.MockRouter, argv: list[str]
) -> None:
    """No recipient is ever named on the command line, and every subject carries the marker."""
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


def test_a_draft_is_deleted_and_recorded_by_its_id(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """What cleans up after ``create_draft``: one request, answered without a body."""
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    token = replay_fixture("oauth2_token", "write")
    delete = replay_fixture("delete_draft", "ok")
    served = load_fixture(fixture_path(ROOT / "tests" / "fixtures", "delete_draft", "ok"))
    draft_id = served.request.url.rsplit("/", 1)[-1]
    assert recorder.main(["delete_draft", "ok", f"id={draft_id}", "confirm=true"]) == 0
    assert (token.call_count, delete.call_count) == (1, 1)
    written = load_fixture(tmp_path / "fixtures" / "delete_draft" / "ok.json")
    assert (written.request, written.response) == (served.request, served.response)


@pytest.mark.parametrize(("subject", "status"), [("Lunch", 1), ("xippios-live send", 0)])
def test_only_a_marked_message_is_trashed(
    recorder: ModuleType,
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    subject: str,
    status: int,
) -> None:
    monkeypatch.setattr(recorder, "ROOT", tmp_path)
    monkeypatch.setattr(recorder, "FIXTURES", tmp_path / "fixtures")
    token = replay_fixture("oauth2_token", "ok")
    metadata = {"id": "m1", "payload": {"headers": [{"name": "Subject", "value": subject}]}}
    read = respx_mock.get(f"{GMAIL}/messages/m1").respond(200, json=metadata)
    trash = respx_mock.post(f"{GMAIL}/messages/m1/trash").respond(
        200, json={"id": "m1", "threadId": "m1", "labelIds": ["TRASH"]}
    )
    assert recorder.main(["trash_message", "ok", "id=m1", "confirm=true"]) == status
    assert read.call_count == 1
    assert httpx.URL(sent_urls(read)[0]).params.get_list("metadataHeaders") == ["Subject"]
    assert (token.call_count, trash.call_count) == ((2, 1) if status == 0 else (1, 0))
    assert (tmp_path / "fixtures" / "trash_message").exists() == (status == 0)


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


@pytest.mark.parametrize(
    ("method", "path", "units"),
    [
        ("POST", "drafts", 10),
        ("DELETE", "drafts/r-1", 10),
        ("POST", "messages/send", 100),
        ("POST", "messages/m1/modify", 5),
        ("POST", "messages/m1/trash", 20),
        ("GET", "drafts", None),
        ("DELETE", "messages/m1", None),
    ],
)
def test_the_units_of_a_write_follow_the_quota_page(
    recorder: ModuleType, method: str, path: str, units: int | None
) -> None:
    assert recorder.units_of(f"{GMAIL}/{path}", method) == units
