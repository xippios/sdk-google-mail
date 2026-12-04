"""The draft tasks: ``list_drafts`` and ``get_draft`` read, ``update_draft``, ``send_draft``
and ``delete_draft`` write, and the previews of the three writes read the draft first.

A draft's preview reads it as ``get_draft`` does (``drafts.get``, ``format=full``), so a
draft that does not exist is refused there, before any write (sdk-core ADR-0050, decision
2). The tests here hold what each task sends, its preview's ``reads`` and what a confirmed
call returns; each serves a recorded answer of another request, says which and names its
kind (conventions §10).
"""

import base64
import email
import email.policy
import json
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import Result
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
from xippios.google.mail.mcp import server as read_server
from xippios.google.mail.mcp_write import server as write_server
from xippios.google.mail.models import (
    ActionPreview,
    ComposePreview,
    DecodedDraft,
    Draft,
    ListDraftsResponse,
    Message,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
OWN = "user@example.com"
MARK = "xippios-live"
BODY = "Hello from the draft tests.\nA second line."
DRAFTS_GET = "gmail.users.drafts.get"


def answer(endpoint: str, case: str) -> Any:
    """The recorded answer's JSON."""
    return json.loads(load_fixture(fixture_path(FIXTURES, endpoint, case)).response.body)


def decoded(raw: str) -> EmailMessage:
    """``raw`` read back: base64url, its padding restored, then the RFC 2822 text."""
    data = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    message = email.message_from_bytes(data, policy=email.policy.default)
    assert isinstance(message, EmailMessage)
    return message


def assert_meta(result: Result[Any], endpoint: str, request: dict[str, Any]) -> None:
    meta = result.meta
    assert (meta.source, meta.endpoint, meta.tenant) == (SOURCE, endpoint, DEMO)
    assert meta.request == {"account": DEMO, **request}
    assert (meta.published_at, meta.vintage, meta.total) == (None, None, None)


def stored(respx_mock: respx.MockRouter) -> tuple[str, respx.Route]:
    """``create_draft/ok``'s draft id and the route of its ``drafts.get``.

    NOT RECORDED as such: ``create_draft/ok``'s answer, the draft stored, is served for that
    draft's ``drafts.get``, in a test that asserts only what was sent and what the task
    does with the answer (conventions §10, kind 3).
    """
    draft = answer("create_draft", "ok")
    route = respx_mock.get(f"{BASE}/drafts/{draft['id']}").respond(200, json=draft)
    return str(draft["id"]), route


def gmail_calls(respx_mock: respx.MockRouter) -> list[str]:
    """What went to Gmail, by method and path; the token request left out."""
    return [
        f"{call.request.method} {call.request.url.path.removeprefix('/gmail/v1/users/me/')}"
        for call in respx_mock.calls
        if call.request.url.host == "gmail.googleapis.com"
    ]


# The reads ---------------------------------------------------------------------------


def test_list_drafts_sends_its_parameters_under_upstream_s_names(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``list_messages/ok``, a page of ``messages.list``, is served for
    ``drafts.list``, in a test that asserts only what was sent (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "ok")
    route = respx_mock.get(f"{BASE}/drafts").respond(200, json=answer("list_messages", "ok"))
    result = tasks.list_drafts(
        DEMO, q=f"subject:{MARK}", max_results=2, page_token="t2", include_spam_trash=True
    )
    assert isinstance(result.data, ListDraftsResponse)
    query = httpx.URL(sent_urls(route)[-1]).params
    assert dict(query) == {
        "q": f"subject:{MARK}",
        "maxResults": "2",
        "pageToken": "t2",
        "includeSpamTrash": "true",
    }
    assert_meta(
        result,
        "gmail.users.drafts.list",
        {"q": f"subject:{MARK}", "maxResults": 2, "pageToken": "t2", "includeSpamTrash": True},
    )
    tasks.list_drafts(DEMO)
    assert httpx.URL(sent_urls(route)[-1]).params == httpx.QueryParams(), "upstream's defaults"


def test_get_draft_reads_it_whole_and_shows_its_message_as_the_decoded_view(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    draft_id, route = stored(respx_mock)
    expected = answer("create_draft", "ok")
    result = tasks.get_draft(DEMO, draft_id)
    draft = result.data
    assert isinstance(draft, DecodedDraft)
    assert draft.id == draft_id
    assert draft.message.id == expected["message"]["id"]
    assert draft.message.label_ids == ["DRAFT"]
    assert draft.message.html is None, "no HTML: get_draft takes no include_html"
    assert httpx.URL(sent_urls(route)[-1]).params.get_list("format") == ["full"]
    assert_meta(result, DRAFTS_GET, {"id": draft_id, "format": "full"})


@pytest.mark.anyio
async def test_get_draft_over_mcp(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    draft_id, _ = stored(respx_mock)
    payload = await mcp_call(
        read_server, "google_mail_get_draft", {"account": DEMO, "id": draft_id}
    )
    assert payload["data"]["id"] == draft_id
    assert payload["data"]["message"]["label_ids"] == ["DRAFT"]


# The previews read the draft ---------------------------------------------------------


def test_update_draft_s_preview_reads_the_draft_and_writes_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(respx_mock)
    subject = f"{MARK} draft changed"
    result = tasks_write.update_draft(DEMO, draft_id, to=[OWN], subject=subject, body=BODY)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.endpoint == "gmail.users.drafts.update"
    assert preview.reads == [DRAFTS_GET]
    assert [(h.name, h.value) for h in preview.headers] == [("To", OWN), ("Subject", subject)]
    assert preview.body_lines == BODY.splitlines()
    assert preview.thread_id is None
    assert preview.action == (
        f"replace the message of the draft {draft_id} of account demo with this message; "
        "nothing is sent"
    )
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}"]
    assert_meta(
        result, "gmail.users.drafts.update", {"id": draft_id, "to": [OWN], "subject": subject}
    )


def test_a_reply_s_update_reads_the_draft_then_the_original(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The draft first, so an unknown draft spends no read of the original."""
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(respx_mock)
    replay_fixture("create_draft", "reply")
    original = answer("create_draft", "reply")
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject="", body=BODY, in_reply_to_message_id=original["id"]
    )
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [DRAFTS_GET, "gmail.users.messages.get"], "in the order read"
    assert preview.thread_id == original["threadId"]
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}", f"GET messages/{original['id']}"]


def test_send_draft_s_preview_reads_the_draft_and_sends_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(respx_mock)
    expected = answer("create_draft", "ok")
    result = tasks_write.send_draft(DEMO, draft_id)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.endpoint == "gmail.users.drafts.send"
    assert preview.reads == [DRAFTS_GET]
    assert preview.thread_id == expected["message"]["threadId"], "the draft's, as stored"
    assert preview.action == (
        f"send the draft {draft_id} of account demo to its To, Cc and Bcc recipients; "
        "once sent it cannot be called back"
    )
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}"]
    assert_meta(result, "gmail.users.drafts.send", {"id": draft_id})


def test_delete_draft_s_preview_reads_the_draft_and_deletes_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(respx_mock)
    result = tasks_write.delete_draft(DEMO, draft_id)
    preview = result.data
    assert isinstance(preview, ActionPreview)
    assert preview.reads == [DRAFTS_GET]
    assert preview.action == (
        f"delete the draft {draft_id} of account demo immediately and permanently; "
        "it is not moved to the trash"
    )
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}"]
    assert_meta(result, "gmail.users.drafts.delete", {"id": draft_id})


# Confirmed: the write alone ----------------------------------------------------------


def test_update_draft_puts_the_new_message_under_the_draft_s_id(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``create_draft/ok``'s answer, the draft stored, is served for
    ``drafts.update``, in a test that asserts only what was sent (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "write")
    stored_draft = answer("create_draft", "ok")
    draft_id = stored_draft["id"]
    route = respx_mock.put(f"{BASE}/drafts/{draft_id}").respond(200, json=stored_draft)
    subject = f"{MARK} draft changed"
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject=subject, body=BODY, confirm=True
    )
    assert isinstance(result.data, Draft)
    sent = sent_bodies(route)[-1]
    assert set(sent) == {"id", "message"}
    assert sent["id"] == draft_id
    assert set(sent["message"]) == {"raw"}, "no threadId for a new conversation"
    message = decoded(sent["message"]["raw"])
    assert (message["To"], message["Subject"], message["From"]) == (OWN, subject, None)
    assert gmail_calls(respx_mock) == [f"PUT drafts/{draft_id}"], "no read when confirmed"
    assert_meta(
        result, "gmail.users.drafts.update", {"id": draft_id, "to": [OWN], "subject": subject}
    )


def test_send_draft_posts_the_draft_s_id(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``send_message/ok``'s answer, a message sent, is served for
    ``drafts.send``, in a test that asserts only what was sent (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "write")
    route = respx_mock.post(f"{BASE}/drafts/send").respond(200, json=answer("send_message", "ok"))
    result = tasks_write.send_draft(DEMO, "r-1", confirm=True)
    assert isinstance(result.data, Message)
    assert sent_bodies(route)[-1] == {"id": "r-1"}
    assert gmail_calls(respx_mock) == ["POST drafts/send"], "no read when confirmed"
    assert_meta(result, "gmail.users.drafts.send", {"id": "r-1"})


@pytest.mark.anyio
async def test_send_draft_over_mcp_previews_first(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(respx_mock)
    payload = await mcp_call(
        write_server, "google_mail_send_draft", {"account": DEMO, "id": draft_id}
    )
    assert payload["data"]["performed"] is False
    assert payload["data"]["reads"] == [DRAFTS_GET]
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}"]
