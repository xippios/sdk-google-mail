"""The draft tasks: ``list_drafts`` and ``get_draft`` read, ``update_draft``, ``send_draft``
and ``delete_draft`` write, and the previews of the three writes read the draft first.

A draft's preview reads it as ``get_draft`` does (``drafts.get``, ``format=full``), so a
draft that does not exist is refused there, before any write (sdk-core ADR-0050, decision
2). The tests replay the recordings of 2026-12-04, one run of the demo account: a draft
created (``create_draft/source``), read whole (``get_draft/ok``), listed, changed
(``update_draft/ok``) and sent (``send_draft/ok``), and the 404 of an unknown draft id
(``get_draft/missing``). A test that serves a recorded answer for another request says which
and names its kind (conventions §10).
"""

import base64
import email
import email.policy
import importlib
import json
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import AsyncClient, NotFoundError, Result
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
from xippios.google.mail._decode import decode_message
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
GET_PROFILE = "gmail.users.getProfile"
UNKNOWN = "r1000000000000000000"
"""The draft id of ``get_draft/missing``, which names no draft of the mailbox."""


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


def stored(replay_fixture: ReplayFixture) -> tuple[str, respx.Route]:
    """``get_draft/ok``'s draft id and the route that replays its ``drafts.get``."""
    route = replay_fixture("get_draft", "ok")
    return str(answer("get_draft", "ok")["id"]), route


def gmail_calls(respx_mock: respx.MockRouter) -> list[str]:
    """What went to Gmail, by method and path; the token request left out."""
    return [
        f"{call.request.method} {call.request.url.path.removeprefix('/gmail/v1/users/me/')}"
        for call in respx_mock.calls
        if call.request.url.host == "gmail.googleapis.com"
    ]


# The reads ---------------------------------------------------------------------------


def test_list_drafts_answers_one_page_of_drafts(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_drafts", "ok")
    page = answer("list_drafts", "ok")
    result = tasks.list_drafts(DEMO, q=f"subject:{MARK}")
    assert isinstance(result.data, ListDraftsResponse)
    assert [draft.id for draft in result.data.drafts] == [d["id"] for d in page["drafts"]]
    assert [draft.message.id for draft in result.data.drafts if draft.message] == [
        d["message"]["id"] for d in page["drafts"]
    ]
    assert result.data.next_page_token is None, "one page holds them"
    assert result.data.result_size_estimate == page["resultSizeEstimate"]
    assert route.call_count == 1
    assert_meta(result, "gmail.users.drafts.list", {"q": f"subject:{MARK}"})


def test_list_drafts_sends_its_parameters_under_upstream_s_names(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``list_drafts/ok``, recorded with ``q`` alone, is served for
    every set of parameters, in a test that asserts only what was sent (conventions §10,
    kind 3)."""
    replay_fixture("oauth2_token", "ok")
    route = respx_mock.get(f"{BASE}/drafts").respond(200, json=answer("list_drafts", "ok"))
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
    replay_fixture: ReplayFixture,
) -> None:
    replay_fixture("oauth2_token", "ok")
    draft_id, route = stored(replay_fixture)
    expected = answer("get_draft", "ok")
    result = tasks.get_draft(DEMO, draft_id)
    draft = result.data
    assert isinstance(draft, DecodedDraft)
    assert draft.id == draft_id
    view = decode_message(Message.model_validate(expected["message"]), endpoint=DRAFTS_GET)
    assert draft.message == view
    assert draft.message.label_ids == ["DRAFT"]
    assert [(h.name, h.value) for h in draft.message.headers if h.name in ("To", "Subject")] == [
        ("To", OWN),
        ("Subject", f"{MARK} draft"),
    ]
    assert (draft.message.text or "").strip() == expected["message"]["snippet"]
    assert draft.message.html is None, "no HTML: get_draft takes no include_html"
    assert route.call_count == 1
    assert httpx.URL(sent_urls(route)[-1]).params.get_list("format") == ["full"]
    assert_meta(result, DRAFTS_GET, {"id": draft_id, "format": "full"})


def test_an_unknown_draft_is_gmail_s_404(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_draft", "missing")
    with pytest.raises(NotFoundError, match=rf"^404 from GET /gmail/v1/users/me/drafts/{UNKNOWN}"):
        tasks.get_draft(DEMO, UNKNOWN)
    assert route.call_count == 1, "a 404 is not sent again"


@pytest.mark.anyio
async def test_get_draft_over_mcp(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    draft_id, _ = stored(replay_fixture)
    payload = await mcp_call(
        read_server, "google_mail_get_draft", {"account": DEMO, "id": draft_id}
    )
    assert payload["data"]["id"] == draft_id
    assert payload["data"]["message"]["label_ids"] == ["DRAFT"]
    assert "note" not in payload, "a short draft fits the cap"


# The previews read the draft ---------------------------------------------------------


@pytest.mark.usefixtures("profile")
def test_update_draft_s_preview_reads_the_draft_and_writes_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The draft first, then the sender, the account's address, which the preview shows."""
    draft_id, _ = stored(replay_fixture)
    subject = f"{MARK} draft changed"
    result = tasks_write.update_draft(DEMO, draft_id, to=[OWN], subject=subject, body=BODY)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.endpoint == "gmail.users.drafts.update"
    assert preview.reads == [DRAFTS_GET, GET_PROFILE]
    assert preview.from_ == OWN
    assert [(h.name, h.value) for h in preview.headers] == [("To", OWN), ("Subject", subject)]
    assert preview.body_lines == BODY.splitlines()
    assert preview.thread_id is None
    assert preview.action == (
        f"replace the message of the draft {draft_id} of account demo with this message; "
        "nothing is sent"
    )
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}", "GET profile"]
    assert_meta(
        result, "gmail.users.drafts.update", {"id": draft_id, "to": [OWN], "subject": subject}
    )


@pytest.mark.usefixtures("profile")
def test_a_reply_s_update_reads_the_draft_then_the_original(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The draft first, so an unknown draft spends no read of the original, then the sent
    message that ``create_draft/thread`` read for its reply, then the sender."""
    draft_id, _ = stored(replay_fixture)
    replay_fixture("create_draft", "thread")
    original = answer("create_draft", "thread")
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject="", body=BODY, in_reply_to_message_id=original["id"]
    )
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.reads == [DRAFTS_GET, "gmail.users.messages.get", GET_PROFILE], "in order"
    assert preview.thread_id == original["threadId"]
    assert gmail_calls(respx_mock) == [
        f"GET drafts/{draft_id}",
        f"GET messages/{original['id']}",
        "GET profile",
    ]


def test_send_draft_s_preview_reads_the_draft_and_sends_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(replay_fixture)
    expected = answer("get_draft", "ok")
    result = tasks_write.send_draft(DEMO, draft_id)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.endpoint == "gmail.users.drafts.send"
    assert preview.reads == [DRAFTS_GET]
    assert preview.thread_id == expected["message"]["threadId"], "the draft's, as stored"
    assert [(h.name, h.value) for h in preview.headers] == [
        ("To", OWN),
        ("Subject", f"{MARK} draft"),
    ]
    assert preview.body_lines == [expected["message"]["snippet"]]
    assert preview.body_line_count == 1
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
    draft_id, _ = stored(replay_fixture)
    result = tasks_write.delete_draft(DEMO, draft_id)
    preview = result.data
    assert isinstance(preview, ActionPreview)
    assert preview.reads == [DRAFTS_GET]
    assert [(h.name, h.value) for h in preview.headers] == [
        ("To", OWN),
        ("Subject", f"{MARK} draft"),
    ]
    assert preview.action == (
        f"delete the draft {draft_id} of account demo immediately and permanently; "
        "it is not moved to the trash"
    )
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}"]
    assert_meta(result, "gmail.users.drafts.delete", {"id": draft_id})


@pytest.mark.anyio
async def test_update_draft_tells_that_a_reply_draft_keeps_its_thread_only_with_its_original() -> (
    None
):
    """A ``threadId`` is sent with ``in_reply_to_message_id`` alone, and Gmail gave the new
    message a conversation of its own where none was sent (``update_draft/ok``), so the
    argument's line, which the tool's input schema carries, says to pass it again."""
    tools = {tool.name: tool for tool in await write_server.list_tools()}
    schema = tools["google_mail_update_draft"].input_schema["properties"]
    line = " ".join(str(schema["in_reply_to_message_id"].get("description", "")).split())
    assert "pass it again" in line
    assert "conversation of its own" in line


@pytest.mark.parametrize(
    "preview",
    [
        lambda: tasks_write.update_draft(DEMO, UNKNOWN, to=[OWN], subject=MARK, body=BODY),
        lambda: tasks_write.send_draft(DEMO, UNKNOWN),
        lambda: tasks_write.delete_draft(DEMO, UNKNOWN),
    ],
    ids=["update_draft", "send_draft", "delete_draft"],
)
def test_a_preview_refuses_an_unknown_draft_by_gmail_s_404(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, preview: Any
) -> None:
    """The preview's one read is refused, and nothing more is sent: no write, no read of an
    original."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_draft", "missing")
    with pytest.raises(NotFoundError, match=rf"^404 from GET /gmail/v1/users/me/drafts/{UNKNOWN}"):
        preview()
    assert gmail_calls(respx_mock) == [f"GET drafts/{UNKNOWN}"]


# Confirmed: the write alone ----------------------------------------------------------


def test_update_draft_puts_the_new_message_under_the_draft_s_id(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail keeps the draft's id and gives its new message an id of its own."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("update_draft", "ok")
    changed = answer("update_draft", "ok")
    draft_id = changed["id"]
    subject = f"{MARK} draft updated"
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject=subject, body=BODY, confirm=True
    )
    assert isinstance(result.data, Draft)
    assert result.data.id == draft_id == answer("get_draft", "ok")["id"]
    assert result.data.message is not None
    assert result.data.message.id == changed["message"]["id"]
    assert result.data.message.id != answer("get_draft", "ok")["message"]["id"]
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


def test_update_draft_writes_through_core_s_put_json(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new message goes through the client's public ``put_json``, which decodes the
    answer, and the wrapper holds no private reader of core (conventions §6)."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("update_draft", "ok")
    draft_id = answer("update_draft", "ok")["id"]
    sent: list[tuple[str, Any]] = []
    put_json = AsyncClient.put_json

    async def spy(self: AsyncClient, path: str, **kwargs: Any) -> Any:
        sent.append((path, kwargs.get("json")))
        return await put_json(self, path, **kwargs)

    monkeypatch.setattr(AsyncClient, "put_json", spy)
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject=f"{MARK} draft updated", body=BODY, confirm=True
    )
    assert isinstance(result.data, Draft)
    assert [path for path, _ in sent] == [f"drafts/{draft_id}"]
    assert sent[0][1]["id"] == draft_id
    assert set(sent[0][1]["message"]) == {"raw"}
    wrapper = importlib.import_module("xippios.google.mail.api.drafts_update")
    assert not hasattr(wrapper, "decode_json"), "no private reader of core"


def test_send_draft_posts_the_draft_s_id(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail answers the message sent, in the thread of the draft's last message."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("send_draft", "ok")
    sent_message = answer("send_draft", "ok")
    draft_id = answer("update_draft", "ok")["id"]
    result = tasks_write.send_draft(DEMO, draft_id, confirm=True)
    assert isinstance(result.data, Message)
    assert result.data.id == sent_message["id"]
    assert result.data.thread_id == answer("update_draft", "ok")["message"]["threadId"]
    assert result.data.label_ids == ["UNREAD", "SENT", "INBOX"], "sent to demo itself"
    assert sent_bodies(route)[-1] == {"id": draft_id}
    assert gmail_calls(respx_mock) == ["POST drafts/send"], "no read when confirmed"
    assert_meta(result, "gmail.users.drafts.send", {"id": draft_id})


@pytest.mark.anyio
async def test_send_draft_over_mcp_previews_first(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    draft_id, _ = stored(replay_fixture)
    payload = await mcp_call(
        write_server, "google_mail_send_draft", {"account": DEMO, "id": draft_id}
    )
    assert payload["data"]["performed"] is False
    assert payload["data"]["reads"] == [DRAFTS_GET]
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}"]


def test_a_reply_draft_is_sent_into_its_thread(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """``send_draft/reply``: the reply draft that ``create_draft/thread`` stored in the thread
    of the message sent first is sent into that thread, as a message of its own."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("send_draft", "reply")
    stored_reply = answer("create_draft", "thread_2")
    sent_reply = answer("send_draft", "reply")
    result = tasks_write.send_draft(DEMO, stored_reply["id"], confirm=True)
    assert isinstance(result.data, Message)
    assert result.data.id == sent_reply["id"]
    assert result.data.id != stored_reply["message"]["id"], "a new id, not the draft message's"
    assert result.data.thread_id == stored_reply["message"]["threadId"]
    assert result.data.thread_id == answer("send_draft", "ok")["threadId"], "the first's thread"
    assert sent_bodies(route)[-1] == {"id": stored_reply["id"]}
    assert gmail_calls(respx_mock) == ["POST drafts/send"]
