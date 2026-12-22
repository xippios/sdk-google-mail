"""Replay tests of the read tasks on labels, messages and threads (conventions §10).

Every Gmail exchange replays the refresh first (``oauth2_token/ok``, demo's readonly grant),
then fixtures recorded from demo's mailbox, through a task or, under ``messages_list/``,
through the wrapper, each on the day its ``recorded_at`` gives. Values are read from the
fixtures, not pinned, so a re-recording breaks no assertion on content.
What was sent is compared through ``sent_query`` and ``sent_urls``, never a request kept
from ``route.calls``. A recorded list that answers another query, in a test of what was
sent, names its kind there (conventions §10). The messages built in memory, for the rules of
the model and the decoder that the recorded mailbox does not show, are inputs of their tests.
"""

import base64
import inspect
import json
import re
import typing
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Any

import httpx
import pydantic
import pytest
import respx
from xippios.core import (
    Answer,
    InvalidRequestError,
    NotFoundError,
    Result,
    ResultCap,
    ResultMeta,
    ValidationError,
    parse,
    sync,
)
from xippios.core.mcp import cap_result
from xippios.core.testing import (
    Fixture,
    ReplayFixture,
    assert_projection,
    assert_time_between,
    fixture_path,
    load_fixture,
    mcp_call,
    mcp_call_text,
    recorded_query,
    sent_query,
    sent_urls,
)

from xippios.google.mail import api, tasks
from xippios.google.mail._client import DEMO, SOURCE, client_for
from xippios.google.mail._decode import HEADERS, decode_message
from xippios.google.mail.mcp import server
from xippios.google.mail.models import (
    DecodedMessage,
    Label,
    ListLabelsResponse,
    ListMessagesResponse,
    Message,
    MessagePartBody,
    Profile,
    SearchPage,
    SearchRow,
    Thread,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
GET, THREAD = "gmail.users.messages.get", "gmail.users.threads.get"
KEPT = {name.lower() for name in HEADERS}


def recorded(endpoint: str, case: str) -> Fixture:
    return load_fixture(fixture_path(FIXTURES, endpoint, case))


def answer(endpoint: str, case: str) -> Any:
    """The recorded answer's JSON."""
    return json.loads(recorded(endpoint, case).response.body)


def text_of(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8")


def part_text(message: dict[str, Any], mime_type: str) -> str:
    """The decoded body of the recorded message's first part of ``mime_type``."""
    stack = [message["payload"]]
    while stack:
        part = stack.pop(0)
        if part["mimeType"] == mime_type and not part.get("filename"):
            return text_of(part["body"]["data"])
        stack[:0] = part.get("parts", [])
    raise AssertionError(f"the recorded message has no {mime_type} part")


def assert_meta(result: Any, endpoint: str, request: dict[str, Any]) -> None:
    meta = result.meta
    assert (meta.source, meta.endpoint, meta.tenant) == (SOURCE, endpoint, DEMO)
    assert meta.request == {"account": DEMO, **request}
    assert (meta.published_at, meta.vintage, meta.total) == (None, None, None)


# The answers and their times -----------------------------------------------------------

READ_WRAPPERS: dict[str, type[Any]] = {
    "get_profile": Profile,
    "labels_list": ListLabelsResponse,
    "messages_attachments_get": MessagePartBody,
    "messages_get": Message,
    "messages_list": ListMessagesResponse,
    "threads_get": Thread,
}
AT = datetime(2026, 12, 2, 9, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize(("name", "model"), READ_WRAPPERS.items(), ids=READ_WRAPPERS)
def test_a_read_wrapper_returns_core_s_answer_of_its_model(name: str, model: type[Any]) -> None:
    """The parsed answer with the time it was retrieved (conventions §4)."""
    returned = typing.get_type_hints(getattr(api, name))["return"]
    assert (typing.get_origin(returned), typing.get_args(returned)) == (Answer, (model,))


ONE_ANSWER: dict[str, tuple[str, str, Callable[[], Result[Any]]]] = {
    "get_profile": ("get_profile", "get_profile", lambda: tasks.get_profile(DEMO)),
    "list_labels": ("labels_list", "list_labels", lambda: tasks.list_labels(DEMO)),
    "list_messages": (
        "messages_list",
        "list_messages",
        lambda: tasks.list_messages(DEMO, max_results=2),
    ),
    "get_message": (
        "messages_get",
        "get_message",
        lambda: tasks.get_message(DEMO, answer("get_message", "ok")["id"]),
    ),
    "get_thread": (
        "threads_get",
        "get_thread",
        lambda: tasks.get_thread(DEMO, answer("get_thread", "ok")["id"]),
    ),
}
"""A task of one request: its wrapper, its fixtures' directory and the recorded call."""


@pytest.mark.parametrize(("wrapper", "endpoint", "call"), ONE_ANSWER.values(), ids=ONE_ANSWER)
def test_a_task_states_when_its_answer_was_retrieved(
    replay_fixture: ReplayFixture,
    dated: Callable[..., None],
    wrapper: str,
    endpoint: str,
    call: Callable[[], Result[Any]],
) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture(endpoint, "ok")
    dated(wrapper, AT)
    assert call().meta.retrieved_at == AT


def test_a_search_states_the_time_of_its_oldest_answer(
    replay_fixture: ReplayFixture, dated: Callable[..., None]
) -> None:
    """The list and one read for each message: the oldest of the three (conventions §4)."""
    mount_search(replay_fixture)
    dated("messages_list", AT + timedelta(seconds=1))
    dated("messages_get", AT, AT + timedelta(seconds=2))
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=2)
    assert result.meta.retrieved_at == AT


# list_labels -------------------------------------------------------------------------


def test_list_labels_returns_the_recorded_labels(replay_fixture: ReplayFixture) -> None:
    token = replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_labels", "ok")
    expected = answer("list_labels", "ok")["labels"]
    before = datetime.now(UTC)
    result = tasks.list_labels(DEMO)
    after = datetime.now(UTC)
    assert all(isinstance(label, Label) for label in result.data)
    assert [label.id for label in result.data] == [label["id"] for label in expected]
    assert [label.type for label in result.data] == [label["type"] for label in expected]
    inbox = next(label for label in result.data if label.id == "INBOX")
    assert inbox.messages_total is None, "labels.list sends no counts"
    assert_meta(result, "gmail.users.labels.list", {})
    assert_time_between(result.meta.retrieved_at, before, after)
    assert sent_urls(route) == [f"{BASE}/labels"]
    assert token.call_count == 1


@pytest.mark.anyio
async def test_list_labels_over_mcp(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_labels", "ok")
    payload = await mcp_call(server, "google_mail_list_labels", {"account": DEMO})
    assert len(payload["data"]) == len(answer("list_labels", "ok")["labels"])
    assert "note" not in payload, "the labels fit the default cap"
    assert {"id", "name", "type", "message_list_visibility"} <= set(payload["data"][0])


# list_messages -----------------------------------------------------------------------


def test_list_messages_returns_upstream_s_page_of_ids(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_messages", "ok", match_params=["maxResults"])
    expected = answer("list_messages", "ok")
    result = tasks.list_messages(DEMO, max_results=2)
    assert isinstance(result.data, ListMessagesResponse)
    assert [(m.id, m.thread_id) for m in result.data.messages] == [
        (m["id"], m["threadId"]) for m in expected["messages"]
    ]
    assert result.data.next_page_token == expected["nextPageToken"]
    assert result.data.result_size_estimate == expected["resultSizeEstimate"]
    assert result.meta.total is None, "an estimate is no count (sdk-core ADR-0034)"
    assert_meta(result, "gmail.users.messages.list", {"maxResults": 2})
    assert sent_query(route) == recorded_query(recorded("list_messages", "ok"))
    assert sent_query(route) == {"maxResults": "2"}


def test_list_messages_takes_its_next_page_by_the_token_of_the_first(
    replay_fixture: ReplayFixture,
) -> None:
    replay_fixture("oauth2_token", "ok")
    second = replay_fixture("list_messages", "page", match_params=["pageToken"])
    replay_fixture("list_messages", "ok", match_params=["maxResults"])
    first = tasks.list_messages(DEMO, max_results=2)
    result = tasks.list_messages(DEMO, max_results=2, page_token=first.data.next_page_token)
    ids = [m.id for m in result.data.messages]
    assert ids == [m["id"] for m in answer("list_messages", "page")["messages"]]
    assert not set(ids) & {m.id for m in first.data.messages}
    assert sent_query(second) == recorded_query(recorded("list_messages", "page"))
    assert sent_query(second)["pageToken"] == answer("list_messages", "ok")["nextPageToken"]


def test_an_answer_without_messages_is_an_empty_page(replay_fixture: ReplayFixture) -> None:
    """Gmail leaves ``messages`` out where nothing matches (``docs/upstream/OBSERVED.md``)."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_messages", "updates")
    result = tasks.list_messages(DEMO, q="category:updates", max_results=1)
    assert "messages" not in answer("list_messages", "updates")
    assert (result.data.messages, result.data.next_page_token) == ([], None)
    assert result.data.result_size_estimate == 0
    assert sent_urls(route) == [recorded("list_messages", "updates").request.url]


UNKNOWN_LABEL = "Label_0000000000"
"""The label id of ``list_messages/unknown_label``, which no label of the mailbox has."""
LACKING = (
    f"label_ids holds {UNKNOWN_LABEL!r}, which no label of account demo has as its id; a label "
    "is named by its id, not by its name, a system label's in capitals such as INBOX, and "
    "list_labels (over MCP, the tool google_mail_list_labels) lists the label ids. "
)
"""The first sentence of the refusal of ``UNKNOWN_LABEL``, before what was sent."""


def gmail_calls(respx_mock: respx.MockRouter) -> list[str]:
    """What went to Gmail, by method and path; the token request left out."""
    return [
        f"{call.request.method} {call.request.url.path.removeprefix('/gmail/v1/users/me/')}"
        for call in respx_mock.calls
        if call.request.url.host == "gmail.googleapis.com"
    ]


def test_a_label_id_that_no_label_has_is_refused_after_the_empty_answer(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail answers an unknown label id with an empty list (``docs/upstream/OBSERVED.md``),
    so the task reads the labels once and refuses the id, saying what was sent."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_messages", "unknown_label")
    replay_fixture("list_labels", "ok")
    assert UNKNOWN_LABEL not in {label["id"] for label in answer("list_labels", "ok")["labels"]}
    with pytest.raises(InvalidRequestError) as info:
        tasks.list_messages(DEMO, label_ids=[UNKNOWN_LABEL])
    assert info.value.message == LACKING + (
        "The messages were listed, a messages.list of 5 quota units that matched no message, "
        "and the mailbox's labels read, a labels.list of 1."
    )
    assert gmail_calls(respx_mock) == ["GET messages", "GET labels"]


def test_a_search_refuses_a_label_id_that_no_label_has_after_the_empty_answer(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``list_messages/unknown_label``, sent without ``q``, answers the
    search's list with ``q`` too, as Gmail answers a label id that no label has whatever the
    query, since every message listed must carry the label (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_messages", "unknown_label")
    replay_fixture("list_labels", "ok")
    with pytest.raises(InvalidRequestError) as info:
        tasks.search_messages(DEMO, "newer_than:1y", label_ids=["INBOX", UNKNOWN_LABEL])
    assert info.value.message == LACKING + (
        "The messages were searched, a messages.list of 5 quota units that matched no message, "
        "and the mailbox's labels read, a labels.list of 1."
    )
    assert gmail_calls(respx_mock) == ["GET messages", "GET labels"]


def test_a_label_that_stands_keeps_the_empty_answer_after_the_read_of_the_labels(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """A label without such messages is no mistake: the empty page comes back as Gmail gave it.

    NOT RECORDED as such: ``list_messages/updates``, the empty answer to
    ``q=category:updates``, answers the call that adds ``labelIds=INBOX``, as Gmail answers a
    query that matched no message whatever label narrows it (conventions §10, kind 3).
    """
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_messages", "updates")
    labels = replay_fixture("list_labels", "ok")
    result = tasks.list_messages(DEMO, q="category:updates", label_ids=["INBOX"])
    assert (result.data.messages, result.data.result_size_estimate) == ([], 0)
    assert labels.call_count == 1
    assert gmail_calls(respx_mock) == ["GET messages", "GET labels"]


def test_an_answer_with_messages_reads_no_labels(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_messages", "label")
    result = tasks.list_messages(DEMO, label_ids=["INBOX"])
    assert result.data.messages
    assert gmail_calls(respx_mock) == ["GET messages"], "one request, no read of the labels"


@pytest.mark.parametrize(
    ("case", "label"),
    [("label_lowercase", "inbox"), ("label_name", "Receipts")],
    ids=["a system label in lowercase", "a word that no label has as its id"],
)
def test_gmail_refuses_some_label_ids_itself_and_no_labels_are_read(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, case: str, label: str
) -> None:
    """The recordings of 2026-12-18: Gmail answered ``inbox`` and ``Receipts`` with HTTP 400
    ``Invalid label``, where it answers ``Label_0000000000`` with an empty list
    (``docs/upstream/OBSERVED.md``), so the refusal is Gmail's, with what to check after it."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("messages_list", case, match_params=["labelIds"])
    with pytest.raises(InvalidRequestError) as info:
        tasks.list_messages(DEMO, label_ids=[label], max_results=1)
    assert info.value.message == (
        f"GET /gmail/v1/users/me/messages answered HTTP 400 invalidArgument: Invalid label: "
        f"{label}. A label is named by its id, not by its name, a system label's in capitals "
        "such as INBOX, and list_labels (over MCP, the tool google_mail_list_labels) lists the "
        "account's labels by id."
    )
    assert sent_urls(route) == [recorded("messages_list", case).request.url]
    assert gmail_calls(respx_mock) == ["GET messages"], "a 400 reads no labels"


@pytest.mark.parametrize("max_results", [0, 501])
def test_list_messages_refuses_a_page_size_outside_gmail_s_bound(
    respx_mock: respx.MockRouter, max_results: int
) -> None:
    """``discovery.json``: "The maximum allowed value for this field is 500"; 0.4.0 sent both."""
    with pytest.raises(InvalidRequestError) as info:
        tasks.list_messages(DEMO, max_results=max_results)
    assert info.value.message == (
        f"max_results is {max_results}; list_messages takes 1 to 500 ids a page, Gmail's bound, "
        "or none for Gmail's default of 100. Nothing was sent."
    )
    assert not respx_mock.calls


def test_a_page_token_that_no_page_gave_is_refused_by_gmail(replay_fixture: ReplayFixture) -> None:
    """Gmail's words whole and nothing after them: another 400 of the list than ``Invalid
    label`` gets no label's hint."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_messages", "bad_token")
    with pytest.raises(InvalidRequestError) as info:
        tasks.list_messages(DEMO, page_token="not-a-page-token")
    assert info.value.message == (
        "GET /gmail/v1/users/me/messages answered HTTP 400 invalidArgument: Invalid pageToken"
    )
    assert sent_urls(route) == [recorded("list_messages", "bad_token").request.url]


def test_list_messages_sends_q_verbatim(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_messages", "query", match_params=["q"])
    result = tasks.list_messages(DEMO, q="newer_than:1y")
    assert sent_query(route) == {"q": "newer_than:1y"}
    assert sent_query(route) == recorded_query(recorded("list_messages", "query"))
    assert len(result.data.messages) == len(answer("list_messages", "query")["messages"])
    assert result.data.next_page_token is None, "the whole mailbox fits one page"
    assert result.meta.request == {"account": DEMO, "q": "newer_than:1y"}


def test_list_messages_repeats_label_ids(replay_fixture: ReplayFixture) -> None:
    """NOT RECORDED as such: the recorded list of one label answers the call with two, of
    which only what was sent is asserted (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_messages", "label", match_params=["labelIds"])
    result = tasks.list_messages(DEMO, label_ids=["INBOX"])
    assert sent_query(route) == recorded_query(recorded("list_messages", "label"))
    assert result.meta.request == {"account": DEMO, "labelIds": ["INBOX"]}
    two = replay_fixture("list_messages", "label")  # the path alone
    tasks.list_messages(DEMO, label_ids=["INBOX", "UNREAD"])
    assert httpx.URL(sent_urls(two)[-1]).params.get_list("labelIds") == ["INBOX", "UNREAD"]


def test_list_messages_sends_include_spam_trash_only_when_true(
    replay_fixture: ReplayFixture,
) -> None:
    """NOT RECORDED as such: the recorded list of ``maxResults=2`` answers both calls, of
    which only what was sent is asserted (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_messages", "ok")  # the path alone
    result = tasks.list_messages(DEMO, include_spam_trash=True, page_token="0123")
    assert sent_query(route) == {"includeSpamTrash": "true", "pageToken": "0123"}
    assert result.meta.request == {"account": DEMO, "includeSpamTrash": True, "pageToken": "0123"}
    tasks.list_messages(DEMO)
    assert sent_query(route) == {}


@pytest.mark.anyio
async def test_list_messages_over_mcp(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_messages", "ok")
    payload = await mcp_call(
        server, "google_mail_list_messages", {"account": DEMO, "max_results": 2}
    )
    expected = answer("list_messages", "ok")
    assert payload["data"]["result_size_estimate"] == expected["resultSizeEstimate"]
    assert [m["id"] for m in payload["data"]["messages"]] == [m["id"] for m in expected["messages"]]
    assert set(payload["data"]["messages"][0]) == {"id", "thread_id"}
    assert payload["meta"]["total"] is None


# search_messages ---------------------------------------------------------------------


def mount_search(replay_fixture: ReplayFixture) -> tuple[respx.Route, list[respx.Route]]:
    """The search's three recorded exchanges: the list, then one metadata call per id."""
    replay_fixture("oauth2_token", "ok")
    listed = replay_fixture("search_messages", "ok", match_params=["q"])
    gets = [replay_fixture("search_messages", case) for case in ("ok_2", "ok_3")]
    return listed, gets


def headers_of(message: dict[str, Any]) -> dict[str, str]:
    return {header["name"]: header["value"] for header in message["payload"]["headers"]}


SEARCHED = ["From", "To", "Cc", "Subject", "Date"]
"""The headers a search asks for, the five a ``SearchRow`` shows."""
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def test_search_messages_shows_each_match_s_headers(replay_fixture: ReplayFixture) -> None:
    """Each row's ids, labels, time, size, five headers and snippet, as the metadata read
    answers them."""
    listed, gets = mount_search(replay_fixture)
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=2)
    expected = [answer("search_messages", case) for case in ("ok_2", "ok_3")]
    assert isinstance(result.data, SearchPage)
    assert all(isinstance(row, SearchRow) for row in result.data.messages)
    assert [row.id for row in result.data.messages] == [
        m["id"] for m in answer("search_messages", "ok")["messages"]
    ]
    for row, message in zip(result.data.messages, expected, strict=True):
        headers = headers_of(message)
        assert (row.from_, row.to, row.cc, row.subject, row.date) == (
            headers.get("From"),
            headers.get("To"),
            headers.get("Cc"),
            headers.get("Subject"),
            headers.get("Date"),
        )
        assert (row.thread_id, row.snippet) == (message["threadId"], message["snippet"])
        assert row.label_ids == message["labelIds"]
        assert row.internal_date == EPOCH + timedelta(milliseconds=int(message["internalDate"]))
        assert row.size_estimate == message["sizeEstimate"]
    assert_meta(
        result,
        "gmail.users.messages.list",
        {
            "q": "newer_than:1y",
            "maxResults": 2,
            "format": "metadata",
            "metadataHeaders": SEARCHED,
        },
    )
    assert sent_query(listed) == {"q": "newer_than:1y", "maxResults": "2"}
    assert sent_query(listed) == recorded_query(recorded("search_messages", "ok"))
    for route, case in zip(gets, ("ok_2", "ok_3"), strict=True):
        assert route.call_count == 1
        sent = httpx.URL(sent_urls(route)[0])
        assert sent.params.get_list("format") == ["metadata"]
        assert sent.params.get_list("metadataHeaders") == SEARCHED
        assert sent_urls(route) == [recorded("search_messages", case).request.url]


def test_a_search_answers_its_next_page_token_on_the_data(replay_fixture: ReplayFixture) -> None:
    """The cursor stays on the data under upstream's name, and no note repeats it
    (conventions §4)."""
    mount_search(replay_fixture)
    listed = answer("search_messages", "ok")
    assert listed["nextPageToken"]
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=2)
    assert result.data.next_page_token == listed["nextPageToken"]
    assert result.data.result_size_estimate == listed["resultSizeEstimate"]
    assert result.meta.total is None, "an estimate is no count (sdk-core ADR-0034)"
    assert result.meta.notes == []
    assert "notes" not in result.model_dump()["meta"]


def test_a_search_takes_its_next_page_by_the_token_of_the_first(
    replay_fixture: ReplayFixture,
) -> None:
    """Two pages of one search, as recorded: the second sent with the first one's
    ``next_page_token``, its rows other messages."""
    replay_fixture("oauth2_token", "ok")
    second = replay_fixture("search_messages", "page", match_params=["q", "pageToken"])
    replay_fixture("search_messages", "ok", match_params=["q"])
    for case in ("ok_2", "ok_3", "page_2", "page_3"):
        replay_fixture("search_messages", case)
    first = tasks.search_messages(DEMO, "newer_than:1y", max_results=2)
    token = first.data.next_page_token
    assert token == answer("search_messages", "ok")["nextPageToken"]
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=2, page_token=token)
    shown = [row.id for row in result.data.messages]
    assert shown == [m["id"] for m in answer("search_messages", "page")["messages"]]
    assert not set(shown) & {row.id for row in first.data.messages}
    assert [row.subject for row in result.data.messages] == [
        headers_of(answer("search_messages", case))["Subject"] for case in ("page_2", "page_3")
    ]
    assert result.data.next_page_token == answer("search_messages", "page")["nextPageToken"]
    assert sent_query(second) == recorded_query(recorded("search_messages", "page"))
    assert (result.meta.request or {})["pageToken"] == token


def test_the_last_page_of_a_search_names_no_next_page(replay_fixture: ReplayFixture) -> None:
    """NOT RECORDED as such: the recorded list of the search with its ``nextPageToken`` removed
    in memory, a last page of two matches, which upstream was not seen to send (conventions
    §10, kind 4)."""
    listed, _ = mount_search(replay_fixture)
    page = answer("search_messages", "ok")
    del page["nextPageToken"]
    listed.respond(json=page)
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=2)
    rows = result.data.messages
    assert [row.id for row in rows] == [message["id"] for message in page["messages"]]
    assert result.data.next_page_token is None


def test_a_search_sends_its_page_token_and_spam_and_trash(replay_fixture: ReplayFixture) -> None:
    """NOT RECORDED as such: the recorded search answers a call with a page token and
    ``include_spam_trash``, of which only what was sent is asserted (conventions §10, kind 3)."""
    listed, _ = mount_search(replay_fixture)
    result = tasks.search_messages(
        DEMO, "newer_than:1y", max_results=2, page_token="0123", include_spam_trash=True
    )
    assert sent_query(listed) == {
        "q": "newer_than:1y",
        "maxResults": "2",
        "pageToken": "0123",
        "includeSpamTrash": "true",
    }
    assert result.meta.request == {
        "account": DEMO,
        "q": "newer_than:1y",
        "maxResults": 2,
        "pageToken": "0123",
        "includeSpamTrash": True,
        "format": "metadata",
        "metadataHeaders": SEARCHED,
    }
    tasks.search_messages(DEMO, "newer_than:1y", max_results=2, include_spam_trash=False)
    assert sent_query(listed) == {"q": "newer_than:1y", "maxResults": "2"}


@pytest.mark.parametrize("max_results", [0, 24, 500])
def test_search_messages_shows_at_most_23_messages(
    respx_mock: respx.MockRouter, max_results: int
) -> None:
    refusal = (
        rf"^max_results is {max_results}; search_messages shows 1 to 23 messages a page, .*"
        r"the next page with page_token, .*\. Nothing was sent\.$"
    )
    with pytest.raises(InvalidRequestError, match=refusal):
        tasks.search_messages(DEMO, "newer_than:1y", max_results=max_results)
    assert not respx_mock.calls, "refused before any request, the token's included"


def test_search_messages_takes_23_messages(replay_fixture: ReplayFixture) -> None:
    """NOT RECORDED: the recorded list of ``maxResults=2`` answers ``maxResults=23``
    (conventions §10, kind 3), since only what was sent is asserted."""
    listed, gets = mount_search(replay_fixture)
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=23)
    assert sent_query(listed) == {"q": "newer_than:1y", "maxResults": "23"}
    assert (result.meta.request or {})["maxResults"] == 23
    assert [route.call_count for route in gets] == [1, 1], "one request for each message found"


def page_sizes() -> tuple[int, int]:
    """The default and the most of ``maxResults`` of ``users.messages.list``, as the discovery
    document states them."""
    document = json.loads((ROOT / "docs/upstream/discovery.json").read_text(encoding="utf-8"))
    methods = document["resources"]["users"]["resources"]["messages"]["methods"]
    parameter = methods["list"]["parameters"]["maxResults"]
    most = re.search(
        r"The maximum allowed value for this field is (\d+)\.", parameter["description"]
    )
    assert most is not None, parameter["description"]
    return int(parameter["default"]), int(most.group(1))


def test_search_messages_states_the_most_one_call_sends() -> None:
    """The list and one request a message, each at the client's attempts (conventions §8),
    and the quota units of ``docs/upstream/pages/quota.md``: 5 for the list, 20 a message."""
    requests = tasks.SEARCH_MAX_RESULTS + 1
    attempts = requests * client_for(DEMO).config.retry.max_attempts
    assert (requests, attempts) == (24, 96)
    description = " ".join((tasks.search_messages.__doc__ or "").split("Args:")[0].split())
    assert f"at most {requests} requests in {attempts} attempts, retries counted" in description
    assert f"{5 + 20 * tasks.SEARCH_MAX_RESULTS} of the 6,000 units" in description
    labels_read = 2 * client_for(DEMO).config.retry.max_attempts
    assert f"reads the labels once, 1 unit: 2 requests in {labels_read} attempts" in description


def test_list_messages_states_the_most_one_call_sends() -> None:
    """The list and, where ``label_ids`` meets a page without messages, the read of the labels,
    each at the client's attempts (conventions §8;
    https://github.com/xippios/sdk-google-mail/issues/152)."""
    requests = 2
    attempts = requests * client_for(DEMO).config.retry.max_attempts
    assert (requests, attempts) == (2, 8)
    description = " ".join((tasks.list_messages.__doc__ or "").split("Args:")[0].split())
    assert f"at most {requests} requests in {attempts} attempts, retries counted" in description


def test_the_default_page_names_upstream_s_own_and_why_it_is_smaller() -> None:
    """Upstream's default is the discovery document's, and the package's is smaller where a
    task sends one more request for each row, which its docstring says (the maintainer's
    decision of 2026-12-02, https://github.com/xippios/sdk-core/issues/648). ``list_messages``
    sends no size unless the caller names one, so upstream's default holds."""
    default, most = page_sizes()
    text = " ".join((tasks.search_messages.__doc__ or "").split())
    shown = inspect.signature(tasks.search_messages).parameters["max_results"].default
    assert (shown, shown < default) == (20, True)
    assert f"default {shown}, smaller than upstream's default of {default}, since each" in text
    assert inspect.signature(tasks.list_messages).parameters["max_results"].default is None
    listed = " ".join((tasks.list_messages.__doc__ or "").split())
    assert f"from 1 to {most}, e.g. ``10``; upstream's default {default}" in listed


@pytest.mark.parametrize("name", ["list_messages", "search_messages", "list_drafts"])
def test_a_listing_tool_names_get_label_for_a_label_s_true_count(name: str) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/124: ``result_size_estimate`` is
    Gmail's estimate, no count, so the summary of each description, before its arguments,
    names the tool that reads a label's count."""
    summary = (inspect.getdoc(getattr(tasks, f"{name}_async")) or "").split("\nArgs:")[0]
    assert "google_mail_get_label" in summary


@pytest.mark.anyio
async def test_search_messages_over_mcp(replay_fixture: ReplayFixture) -> None:
    mount_search(replay_fixture)
    payload = await mcp_call(
        server,
        "google_mail_search_messages",
        {"account": DEMO, "q": "newer_than:1y", "max_results": 2},
    )
    rows = payload["data"]["messages"]
    assert [set(row) for row in rows] == [set(SearchRow.model_fields)] * 2
    assert set(SearchRow.model_fields) == {
        "id",
        "thread_id",
        "label_ids",
        "internal_date",
        "size_estimate",
        "from_",
        "to",
        "cc",
        "subject",
        "date",
        "snippet",
    }
    assert rows[0]["from_"] == headers_of(answer("search_messages", "ok_2"))["From"]
    listed = answer("search_messages", "ok")
    assert payload["data"]["next_page_token"] == listed["nextPageToken"]
    assert "notes" not in payload["meta"]


NAMED = '"Person {n:03d}" <person{n:03d}@example.com>'
"""A named address of 36 bytes, 38 with the comma and space that join it, 40 as JSON writes
it."""


def long_page(replay_fixture: ReplayFixture, recipients: int) -> Result[SearchPage]:
    """The recorded search's page as 23 rows, each the first row with a To and a Cc of
    ``recipients`` named addresses: an input of the test, not an answer from Gmail."""
    mount_search(replay_fixture)
    result = tasks.search_messages(DEMO, "newer_than:1y", max_results=2)
    many = ", ".join(NAMED.format(n=n) for n in range(recipients))
    row = result.data.messages[0].model_copy(update={"to": many, "cc": many})
    rows = [row] * tasks.SEARCH_MAX_RESULTS
    return result.model_copy(update={"data": result.data.model_copy(update={"messages": rows})})


def test_a_full_page_with_long_to_and_cc_returns_whole_with_its_cursor(
    replay_fixture: ReplayFixture,
) -> None:
    """23 rows, each with 75 addresses in To and 75 in Cc, fit the search's byte bound, so
    the ``next_page_token`` follows the last row shown (sdk-core ADR-0038, decision 4)."""
    page = long_page(replay_fixture, 75)
    capped = json.loads(cap_result(page, tasks.MCP_CAPS["search_messages"]))
    assert "note" not in capped
    assert len(capped["data"]["messages"]) == tasks.SEARCH_MAX_RESULTS
    assert capped["data"]["next_page_token"] == page.data.next_page_token


def test_a_page_past_the_search_s_bound_says_to_ask_for_fewer(
    replay_fixture: ReplayFixture,
) -> None:
    """With 90 addresses in To and 90 in Cc the page passes the bound and is cut by its rows;
    the note says that the cursor follows the page's last row and names ``max_results``."""
    page = long_page(replay_fixture, 90)
    cap = tasks.MCP_CAPS["search_messages"]
    capped = json.loads(cap_result(page, cap))
    shown = len(capped["data"]["messages"])
    assert 0 < shown < tasks.SEARCH_MAX_RESULTS
    assert capped["note"] == (
        f"showing {shown} of {tasks.SEARCH_MAX_RESULTS} rows (cap: 200 rows or "
        f"{cap.max_bytes} bytes); {cap.note}"
    )
    assert cap.note == (
        "the page's next_page_token follows its last row, not the last row shown: call again "
        "with a smaller max_results and every other argument unchanged, to see each row "
        "before you page on"
    )


@pytest.mark.anyio
async def test_the_bound_holds_over_mcp(respx_mock: respx.MockRouter) -> None:
    text = await mcp_call_text(
        server, "google_mail_search_messages", {"account": DEMO, "q": "x", "max_results": 24}
    )
    assert text.startswith("error: InvalidRequestError: max_results is 24; search_messages")
    assert not respx_mock.calls


# get_message -------------------------------------------------------------------------


def test_get_message_returns_the_decoded_view(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    result = tasks.get_message(DEMO, message["id"])
    view = result.data
    assert isinstance(view, DecodedMessage)
    assert_projection(
        view,
        Message.model_validate(message),
        headers=view.headers,
        text=view.text,
        text_from="text/plain",
        html=None,
        attachments=[],
    )
    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    assert view.internal_date == epoch + timedelta(milliseconds=int(message["internalDate"]))
    assert view.internal_date is not None
    assert view.internal_date.utcoffset() == timedelta(0), "an aware UTC datetime"
    kept = [h for h in message["payload"]["headers"] if h["name"].lower() in KEPT]
    assert [(h.name, h.value) for h in view.headers] == [(h["name"], h["value"]) for h in kept]
    names = {h["name"] for h in message["payload"]["headers"]}
    assert {"Content-Type", "MIME-Version"} <= names, "recorded, and left out of the view"
    assert {h.name for h in view.headers} == names - {"Content-Type", "MIME-Version"}
    assert view.text == part_text(message, "text/plain")
    assert view.html is None, "html only on request"
    assert view.attachments == [], "the recorded message carries none"
    assert result.meta.notes == [], "the answer fits the cap whole"
    assert_meta(
        result,
        "gmail.users.messages.get",
        {"id": message["id"], "format": "full", "include_html": False, "start": 0},
    )
    assert sent_query(route) == {"format": "full"}
    assert sent_urls(route) == [recorded("get_message", "ok").request.url]


@pytest.mark.parametrize(
    ("task", "endpoint", "path", "record", "check"),
    [
        (
            tasks.get_message,
            "get_message",
            "messages",
            "message",
            "the id may belong to another account, and a draft's id is not the id of its "
            "message; list_messages (over MCP, the tool google_mail_list_messages) lists the "
            "account's messages",
        ),
        (
            tasks.get_thread,
            "get_thread",
            "threads",
            "thread",
            "the id may belong to another account, and a thread is named by the thread_id that "
            "its messages carry; list_messages (over MCP, the tool google_mail_list_messages) "
            "lists them",
        ),
    ],
    ids=["get_message", "get_thread"],
)
def test_an_unknown_id_is_gmail_s_404_with_what_to_check(
    replay_fixture: ReplayFixture,
    task: Callable[..., Result[Any]],
    endpoint: str,
    path: str,
    record: str,
    check: str,
) -> None:
    """Gmail's reason and message whole, then what the caller can check: 0.4.0 gave the first
    200 characters of the answer's JSON, cut inside it."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture(endpoint, "missing")
    with pytest.raises(NotFoundError) as info:
        task(DEMO, "1000000000000000")
    assert info.value.message == (
        f"GET /gmail/v1/users/me/{path}/1000000000000000 answered HTTP 404 notFound: Requested "
        f"entity was not found. No {record} of this id stands in account demo: {check}."
    )
    assert sent_urls(route) == [recorded(endpoint, "missing").request.url]
    assert route.call_count == 1, "a 404 is not sent again"


def test_get_message_decodes_the_html_on_request(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    result = tasks.get_message(DEMO, message["id"], include_html=True)
    assert result.data.html == part_text(message, "text/html")
    assert result.data.text == part_text(message, "text/plain")
    assert result.meta.request["include_html"] is True
    assert result.meta.notes == [], "text and HTML fit the cap whole, as in 0.4.0"


def test_the_decoded_view_reads_a_snippet_s_entities_decoded(replay_fixture: ReplayFixture) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/125 (ADR-0002, decision 3 (d)): the
    recording of 2026-12-04, whose snippet Gmail sent with ``&#39;``, which the recording
    keeps."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", "attached")
    sent = answer("get_message", "attached")
    assert "&#39;" in sent["snippet"], "as Gmail sent it"
    view = tasks.get_message(DEMO, sent["id"]).data
    assert view.snippet == unescape(sent["snippet"])
    assert "step's networked turn" in (view.snippet or "")


def test_a_search_row_reads_a_snippet_s_entities_decoded(replay_fixture: ReplayFixture) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/125: the search of 2026-12-04 in the
    trash, whose one message's snippet Gmail sent with ``&#39;``, which the recording keeps."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("search_messages", "trashed")
    replay_fixture("search_messages", "trashed_2")
    sent = answer("search_messages", "trashed_2")
    assert "&#39;" in sent["snippet"], "as Gmail sent it"
    page = tasks.search_messages(
        DEMO, 'in:trash subject:"xippios-live"', max_results=1, include_spam_trash=True
    ).data
    (row,) = page.messages
    assert row.snippet == unescape(sent["snippet"])
    assert "step's networked turn" in (row.snippet or "")


@pytest.mark.anyio
async def test_get_message_over_mcp(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    arguments = {"account": DEMO, "id": message["id"]}
    payload = await mcp_call(server, "google_mail_get_message", arguments)
    assert payload["data"]["text"] == part_text(message, "text/plain")
    assert payload["data"]["html"] is None
    assert sorted(payload["data"]) == sorted(DecodedMessage.model_fields)
    sent_at = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(
        milliseconds=int(message["internalDate"])
    )
    assert payload["data"]["internal_date"] == sent_at.isoformat().replace("+00:00", "Z")
    with_html = await mcp_call(
        server, "google_mail_get_message", {**arguments, "include_html": True}
    )
    assert with_html["data"]["html"] == part_text(message, "text/html")
    assert "notes" not in with_html["meta"], "one part, as in 0.4.0"


# get_message in parts (https://github.com/xippios/sdk-google-mail/issues/38) ----------


CAP = ResultCap().max_bytes
"""Core's result cap in bytes, the size of every tool of a message (sdk-core ADR-0038)."""

CONTROL = "\x01"
"""A control character, which core's JSON writes as ``\\u0001``: 6 bytes, the most that one
character takes in an answer, so a text of them is the worst case of the parts."""

TEXTS = {
    "ascii": ("Wer bringt morgen das Brot mit? " * 5_000, 1),
    "outside-ascii": ("Frühstück um acht, 朝ご飯は八時。 " * 6_000, 3),
    "control": (CONTROL * 25_000, 6),
}
"""Invented texts past the cap, each with the most bytes that one of its characters takes as
core's JSON writes it."""

RESUME = re.compile(r"; resume with start=(\d+)\.$")


def holds(message_id: str, text: str, html: str | None = None) -> str:
    held = f"Message {message_id}'s text holds {len(text)} characters"
    return held if html is None else f"{held} and its html {len(html)}"


def long_mail(text: str, html: str = "<p></p>", recipients: int = 0) -> dict[str, Any]:
    """NOT RECORDED: ``get_message/ok``'s answer changed in memory, its ``text/plain`` part
    holding ``text``, its ``text/html`` part ``html`` and, where ``recipients`` is given, its
    To and Cc that many named addresses each, a mail longer than any recorded one (conventions
    §10, kind 4)."""
    message: dict[str, Any] = answer("get_message", "ok")
    payload = message["payload"]
    plain, markup = payload["parts"]
    plain["headers"] = charset("plain", "utf-8")
    plain["body"] = {"size": len(text.encode()), "data": b64url(text)}
    markup["body"] = {"size": len(html.encode()), "data": b64url(html)}
    if recipients:
        many = ", ".join(NAMED.format(n=n) for n in range(recipients))
        payload["headers"] = [h for h in payload["headers"] if h["name"] not in ("To", "Cc")]
        payload["headers"] += [{"name": "To", "value": many}, {"name": "Cc", "value": many}]
    return message


def read_in_parts(
    message_id: str, start: int = 0, **arguments: Any
) -> list[Result[DecodedMessage]]:
    """Every part of a message from Python, from ``start`` on, each next ``start`` the one
    that its part's note names, until a part notes nothing."""
    parts = []
    while True:
        part = tasks.get_message(DEMO, message_id, start=start, **arguments)
        parts.append(part)
        if not part.meta.notes:
            return parts
        (note,) = part.meta.notes
        found = RESUME.search(note)
        assert found, note
        start = int(found.group(1))


async def read_over_mcp(message_id: str, **arguments: Any) -> list[tuple[str, dict[str, Any]]]:
    """Every part of a message over MCP, as ``read_in_parts`` reads it: each answer's text
    and the JSON it holds, checked to stay within the cap and to parse as the whole answer,
    with neither core's preview nor its cut note."""
    parts, start = [], 0
    while True:
        raw = await mcp_call_text(
            server,
            "google_mail_get_message",
            {"account": DEMO, "id": message_id, **arguments, "start": start},
        )
        assert len(raw.encode()) <= CAP, "within the cap, as core counts it"
        payload = json.loads(raw)
        assert not {"note", "preview"} & set(payload), "neither cut nor previewed by core"
        parts.append((raw, payload))
        notes = payload["meta"].get("notes", [])
        if not notes:
            return parts
        found = RESUME.search(notes[0])
        assert found, notes[0]
        start = int(found.group(1))


def test_a_recorded_mail_read_in_parts_joins_to_its_whole_text(
    replay_fixture: ReplayFixture,
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/38 (ADR-0002, decision 3 (e)):
    ``get_message/ok``'s text read 500 characters at a time; each part that ends before the
    text does names the text's length and the ``start`` to resume with, the last names
    nothing, ``meta.total`` stays empty, and the parts join to the whole text."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    whole = part_text(message, "text/plain")
    parts = read_in_parts(message["id"], limit=500)
    assert len(parts) == -(-len(whole) // 500) > 2
    assert "".join(part.data.text or "" for part in parts) == whole
    for number, part in enumerate(parts[:-1]):
        start = 500 * number
        assert part.meta.notes == [
            f"{holds(message['id'], whole)}, of which this answer shows 500 from "
            f"start={start}; resume with start={start + 500}."
        ]
        assert (part.meta.request["start"], part.meta.request["limit"]) == (start, 500)
        assert part.meta.total is None
    assert route.call_count == len(parts), "each part is one request of the whole message"


def test_a_recorded_mail_with_its_html_read_in_parts_joins_to_both(
    replay_fixture: ReplayFixture,
) -> None:
    """``start`` and ``limit`` cut ``html`` by the window that cuts ``text``, and the parts go
    on to the end of the longer: ``get_message/ok``'s HTML, longer than its text, read 2,000
    characters at a time."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    text, html = part_text(message, "text/plain"), part_text(message, "text/html")
    assert len(text) < 2_000 < len(html), "as recorded"
    parts = read_in_parts(message["id"], limit=2_000, include_html=True)
    assert len(parts) == -(-len(html) // 2_000)
    assert "".join(part.data.text or "" for part in parts) == text
    assert "".join(part.data.html or "" for part in parts) == html
    assert parts[0].meta.notes == [
        f"{holds(message['id'], text, html)}, of which this answer shows at most 2000 of each "
        "from start=0; resume with start=2000."
    ]


@pytest.mark.parametrize("limit", [1, 10**9])
def test_a_limit_is_never_refused_for_its_size(replay_fixture: ReplayFixture, limit: int) -> None:
    """A ``limit`` is the most characters the caller wants: one past the text answers the
    whole text with no note, as 0.4.0 answered it."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    whole = part_text(message, "text/plain")
    result = tasks.get_message(DEMO, message["id"], limit=limit)
    assert result.data.text == whole[:limit]
    assert (result.meta.notes == []) is (limit >= len(whole))


@pytest.mark.parametrize(
    ("start", "limit", "says"),
    [
        (-1, None, "start is -1; it counts the characters of the text from 0. Nothing was sent."),
        (0, 0, "limit is 0; show at least 1 character, or omit it. Nothing was sent."),
    ],
    ids=["start", "limit"],
)
def test_get_message_refuses_a_bad_part_before_any_request(
    respx_mock: respx.MockRouter, start: int, limit: int | None, says: str
) -> None:
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_message(DEMO, "19a0b0c0d0e0f001", start=start, limit=limit)
    assert info.value.message == says
    assert not respx_mock.calls


@pytest.mark.parametrize("past", [0, 1])
def test_a_start_at_or_past_the_text_s_end_is_refused_with_its_length(
    replay_fixture: ReplayFixture, past: int
) -> None:
    """The task learns the text's length from its one request, so the refusal comes after
    it and says what was sent, as ``get_thread`` refuses a ``start`` past its end."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    length = len(part_text(message, "text/plain"))
    start = length + past
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_message(DEMO, message["id"], start=start)
    assert info.value.message == (
        f"start is {start}; message {message['id']}'s text holds {length} characters, counted "
        f"from 0, so start is below {length}. The message was read, one messages.get request "
        "of 60 quota units, and none of it is shown."
    )
    assert route.call_count == 1, "the one request, which found the length"


def test_a_start_past_the_text_and_the_html_is_refused_with_both_lengths(
    replay_fixture: ReplayFixture,
) -> None:
    """With ``include_html`` a ``start`` past the text and short of the HTML's end shows the
    HTML on, and one past both is refused, naming both lengths."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_message", "ok")
    message = answer("get_message", "ok")
    text, html = part_text(message, "text/plain"), part_text(message, "text/html")
    on = tasks.get_message(DEMO, message["id"], include_html=True, start=len(text))
    assert (on.data.text, on.data.html) == ("", html[len(text) :])
    assert on.meta.notes == [], "the rest of the HTML fits the cap"
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_message(DEMO, message["id"], include_html=True, start=len(html))
    assert info.value.message.startswith(
        f"start is {len(html)}; message {message['id']}'s text holds {len(text)} characters and "
        f"its html {len(html)}, counted from 0, so start is below {len(html)}. The message was "
        "read"
    )


def no_text_answer() -> dict[str, Any]:
    """NOT RECORDED: a message of one attached file and no text part, in
    ``schemas.Message``'s shape as the recorded messages carry their parts; no recorded
    message is one (conventions §10, kind 2)."""
    attached = {**leaf("1", "application/pdf"), "filename": "plan.pdf"}
    attached["body"] = {"size": 1200, "attachmentId": "att-1"}
    return {
        "id": "19a0b0c0d0e0f003",
        "threadId": "19a0b0c0d0e0f003",
        "labelIds": ["INBOX"],
        "snippet": "",
        "payload": {**leaf("", "multipart/mixed"), "parts": [attached]},
    }


def test_start_0_answers_a_message_without_text_as_before(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """``start`` 0 is never refused, so a message without a text answers as 0.4.0 answered
    it, and a ``start`` past 0 is refused, the text holding nothing. NOT RECORDED:
    ``no_text_answer``'s message (conventions §10, kind 2)."""
    replay_fixture("oauth2_token", "ok")
    message = no_text_answer()
    respx_mock.get(url__startswith=f"{BASE}/messages/{message['id']}").respond(200, json=message)
    result = tasks.get_message(DEMO, message["id"])
    assert (result.data.text, result.meta.notes) == (None, [])
    assert [a.filename for a in result.data.attachments] == ["plan.pdf"]
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_message(DEMO, message["id"], start=1)
    assert info.value.message.startswith(
        f"start is 1; message {message['id']}'s text holds 0 characters, counted from 0, so "
        "start is 0. The message was read"
    )


@pytest.mark.anyio
@pytest.mark.parametrize("kind", sorted(TEXTS))
async def test_a_mail_past_the_cap_comes_in_parts_that_join_to_its_text(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, kind: str
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/38 (ADR-0002, decision 3 (e)): a
    text past the cap, of ASCII, of characters outside it and of control characters, which
    core's JSON writes in 6 bytes each, read over MCP from ``start`` 0 by the notes. Each
    answer stays within the cap as core counts it and parses whole, where 0.4.0 answered a
    preview whose inner JSON did not parse; a part is the longest that fits, so one more
    character would pass the cap; and the parts join to the whole text. NOT RECORDED:
    ``long_mail``'s answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    text, width = TEXTS[kind]
    message = long_mail(text)
    respx_mock.get(url__startswith=f"{BASE}/messages/{message['id']}").respond(200, json=message)
    parts = await read_over_mcp(message["id"])
    assert len(parts) > 1
    assert "".join(payload["data"]["text"] for _, payload in parts) == text
    start = 0
    for raw, payload in parts[:-1]:
        shown = len(payload["data"]["text"])
        assert payload["meta"]["notes"] == [
            f"{holds(message['id'], text)}, of which this answer shows {shown} from "
            f"start={start}, as many as fit under the result cap; resume with "
            f"start={start + shown}."
        ]
        assert CAP - len(raw.encode()) < width + 3, "one more character would not fit"
        start += shown


@pytest.mark.anyio
async def test_a_mail_past_the_cap_with_its_html_comes_in_one_window_for_both(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The worst case with ``include_html``: a text and an HTML of control characters, past
    the cap together, read over MCP by one window that cuts both, the longest for which both
    fit. NOT RECORDED: ``long_mail``'s answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    text = CONTROL * 12_000
    html = "<p>" + CONTROL * 15_000 + "</p>"
    message = long_mail(text, html)
    respx_mock.get(url__startswith=f"{BASE}/messages/{message['id']}").respond(200, json=message)
    parts = await read_over_mcp(message["id"], include_html=True)
    assert len(parts) > 2
    assert "".join(payload["data"]["text"] for _, payload in parts) == text
    assert "".join(payload["data"]["html"] for _, payload in parts) == html
    raw, first = parts[0]
    shown = len(first["data"]["html"])
    assert len(first["data"]["text"]) == shown, "one window for both"
    assert first["meta"]["notes"] == [
        f"{holds(message['id'], text, html)}, of which this answer shows at most {shown} of "
        f"each from start=0, as many as fit under the result cap; resume with start={shown}."
    ]
    assert CAP - len(raw.encode()) < 2 * 6 + 3, "one more character of each would not fit"


def test_a_limit_past_what_fits_shows_fewer_and_says_so(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/38: a ``limit`` larger than the cap
    holds is answered with what fits, from Python as over MCP, and the note says so; a
    smaller one is answered whole and its note says nothing of the cap. NOT RECORDED:
    ``long_mail``'s answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    text, _ = TEXTS["ascii"]
    message = long_mail(text)
    respx_mock.get(url__startswith=f"{BASE}/messages/{message['id']}").respond(200, json=message)
    large = tasks.get_message(DEMO, message["id"], limit=100_000)
    shown = len(large.data.text or "")
    assert 0 < shown < 100_000
    assert large.meta.notes == [
        f"{holds(message['id'], text)}, of which this answer shows {shown} from start=0, as "
        f"many as fit under the result cap; resume with start={shown}."
    ]
    assert large.meta.request["limit"] == 100_000
    small = tasks.get_message(DEMO, message["id"], limit=10, start=7)
    assert small.data.text == text[7:17]
    assert small.meta.notes == [
        f"{holds(message['id'], text)}, of which this answer shows 10 from start=7; resume "
        "with start=17."
    ]


@pytest.mark.parametrize("name", ["get_message", "get_thread", "get_draft"])
def test_the_description_says_a_mail_that_fits_comes_whole_and_names_the_cap(name: str) -> None:
    """ADR-0002, decision 3 (e): an agent reads in the tool's description, the docstring
    before ``Args:`` (sdk-core conventions §8), that a mail that fits the cap comes whole and
    a longer text in parts, and the cap's size, which is core's."""
    doc = inspect.getdoc(getattr(tasks, f"{name}_async")) or ""
    description = " ".join(doc.split("Args:")[0].split())
    assert f"{ResultCap().max_bytes:,} bytes" in description
    assert "whole" in description
    assert tasks.MCP_CAPS[name].max_bytes == ResultCap().max_bytes


@pytest.mark.parametrize(
    ("name", "units"), [("get_message", 60), ("get_thread", 120), ("get_draft", 60)]
)
def test_the_description_says_what_one_part_spends(name: str, units: int) -> None:
    """sdk-core's conventions §8: a package's own ``start`` and ``limit`` are no paged cap,
    each part one run of the task, which sends upstream what the first part sent, and the
    tool's description, the docstring before ``Args:``, states what one part spends: one
    request of the quota units of ``docs/upstream/pages/quota.md``
    (https://github.com/xippios/sdk-google-mail/issues/157)."""
    doc = inspect.getdoc(getattr(tasks, f"{name}_async")) or ""
    description = " ".join(doc.split("Args:")[0].split())
    assert f"One call, {units} quota units, whatever part is shown." in description


# get_thread --------------------------------------------------------------------------


def test_get_thread_returns_each_message_s_view_as_text(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_thread", "ok")
    thread = answer("get_thread", "ok")
    result = tasks.get_thread(DEMO, thread["id"])
    assert [view.id for view in result.data] == [m["id"] for m in thread["messages"]]
    for view, message in zip(result.data, thread["messages"], strict=True):
        assert view == decode_message(Message.model_validate(message), endpoint=THREAD)
        assert view.text == part_text(message, "text/plain")
        assert view.html is None, "a thread's views carry text only"
    assert_meta(
        result, "gmail.users.threads.get", {"id": thread["id"], "format": "full", "start": 0}
    )
    assert sent_query(route) == {"format": "full"}
    assert sent_urls(route) == [recorded("get_thread", "ok").request.url]


def test_get_thread_shows_the_slice_start_and_limit_name(replay_fixture: ReplayFixture) -> None:
    """``get_thread/two``: a message and the reply to it, in the order Gmail answered them."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_thread", "two")
    thread = answer("get_thread", "two")
    first, reply = thread["messages"]
    whole = tasks.get_thread(DEMO, thread["id"])
    assert [view.id for view in whole.data] == [first["id"], reply["id"]]
    head = tasks.get_thread(DEMO, thread["id"], start=0, limit=1)
    assert [view.id for view in head.data] == [first["id"]]
    assert (head.meta.request["start"], head.meta.request["limit"]) == (0, 1)
    tail = tasks.get_thread(DEMO, thread["id"], start=1)
    assert [view.id for view in tail.data] == [reply["id"]]
    assert "limit" not in tail.meta.request, "an omitted limit is not recorded"
    assert tail.meta.request["start"] == 1
    replied = {h.name.lower(): h.value for h in tail.data[0].headers}
    opened = {h.name.lower(): h.value for h in head.data[0].headers}
    assert replied["in-reply-to"] == opened["message-id"], "the second answers the first"
    assert route.call_count == 3, "each slice is one request of the whole thread"


@pytest.mark.parametrize("case", ["ok", "two"])
@pytest.mark.parametrize("past", [0, 1])
def test_a_start_at_or_past_the_thread_s_end_is_refused_after_its_read(
    replay_fixture: ReplayFixture, past: int, case: str
) -> None:
    """The task learns the thread's length from its one request, so the refusal comes after
    it, names the length and says what was sent, where 0.3.0 answered ``[]``."""
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_thread", case)
    thread = answer("get_thread", case)
    count = len(thread["messages"])
    start = count + past
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_thread(DEMO, thread["id"], start=start)
    shown = "message" if count == 1 else "messages"
    assert info.value.message == (
        f"start is {start}; thread {thread['id']} holds {count} {shown}, counted from 0, so "
        f"start is below {count}. The thread was read, one threads.get request of 120 quota "
        "units, and none of it is shown."
    )
    assert route.call_count == 1, "the one request, which found the length"


@pytest.mark.parametrize(("start", "limit"), [(-1, None), (0, 0), (2, -3)])
def test_get_thread_refuses_a_bad_slice_before_any_request(
    respx_mock: respx.MockRouter, start: int, limit: int | None
) -> None:
    with pytest.raises(
        InvalidRequestError, match=r"^(start|limit) is -?\d+;.*\. Nothing was sent\.$"
    ):
        tasks.get_thread(DEMO, "19a0b0c0d0e0f001", start=start, limit=limit)
    assert not respx_mock.calls


def test_a_cut_thread_says_where_to_resume(replay_fixture: ReplayFixture) -> None:
    """Core's cap reads the integer ``start`` of ``meta.request`` (conventions §8): the
    recorded thread of two, as the task returns it, cut at one row; the note is the tool's
    own, from ``MCP_CAPS``."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_thread", "two")
    thread = answer("get_thread", "two")
    result = tasks.get_thread(DEMO, thread["id"])
    note = tasks.MCP_CAPS["get_thread"].note
    capped = json.loads(cap_result(result, ResultCap(max_rows=1, note=note)))
    assert [view["id"] for view in capped["data"]] == [thread["messages"][0]["id"]]
    assert capped["note"] == (
        f"showing 1 of 2 rows (cap: 1 rows or 65536 bytes); {note}; resume with start=1"
    )


def test_a_part_short_of_the_thread_s_end_notes_its_length_and_where_to_resume(
    replay_fixture: ReplayFixture,
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/124: ``get_thread/two``, a thread of
    two, read with ``limit=1``, says in ``meta.notes`` how many messages the thread holds, the
    part asked for and the ``start`` to resume with, as core's cut note words a resume, and
    leaves the resume after a cut to the cut's note, which knows what was shown.
    ``meta.total`` stays empty, since Gmail reports no count (sdk-core conventions §4). A part
    that reaches the thread's end notes nothing."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_thread", "two")
    thread = answer("get_thread", "two")
    head = tasks.get_thread(DEMO, thread["id"], limit=1)
    assert [view.id for view in head.data] == [thread["messages"][0]["id"]]
    assert head.meta.notes == [
        f"Thread {thread['id']} holds 2 messages, and this part asks for 1 of them from "
        "start=0; resume with start=1, or, where the answer is cut, as its note says."
    ]
    assert head.meta.total is None
    for start, limit in [(0, None), (0, 2), (1, 1), (1, 5)]:
        whole = tasks.get_thread(DEMO, thread["id"], start=start, limit=limit)
        assert whole.meta.notes == [], f"start={start}, limit={limit} reaches the end"


@pytest.mark.anyio
async def test_the_note_on_a_part_of_a_thread_reaches_an_agent(
    replay_fixture: ReplayFixture,
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/124, over MCP: the note stands in the
    answer's ``meta``, beside no cut note of the tool, since the part fits the cap."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_thread", "two")
    thread = answer("get_thread", "two")
    payload = await mcp_call(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"], "limit": 1}
    )
    assert payload["meta"]["notes"] == [
        f"Thread {thread['id']} holds 2 messages, and this part asks for 1 of them from "
        "start=0; resume with start=1, or, where the answer is cut, as its note says."
    ]
    assert "note" not in payload
    assert "total" not in payload["meta"] or payload["meta"]["total"] is None


def long_thread_answer() -> dict[str, Any]:
    """NOT RECORDED: no recorded thread holds messages long enough for the cap, so a thread of
    four invented messages of 30,000 characters each is written in ``schemas.Thread``'s shape,
    each message with one ``text/plain`` part as the recorded messages carry their parts
    (conventions §10, kind 2)."""
    thread = "19a0b0c0d0e0f010"
    messages = [
        {
            "id": f"19a0b0c0d0e0f01{n}",
            "threadId": thread,
            "labelIds": ["INBOX"],
            "snippet": f"Brief {n}",
            "payload": leaf(
                "",
                "text/plain",
                b64url((f"Brief {n}, Zeile. " * 1700)[:30_000]),
                headers=charset("plain", "utf-8"),
            ),
        }
        for n in range(4)
    ]
    return {"id": thread, "messages": messages}


@pytest.mark.anyio
async def test_a_part_cut_by_the_cap_leaves_the_resume_to_the_cut_note(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/124, over MCP and past the cap: a part
    of three messages of a thread of four, of which the cap shows two. Core keeps ``meta`` as
    the task wrote it and its cut note resumes at ``start`` plus the rows shown; the task's
    note names the thread's length and the part asked for, and leaves the resume after a cut
    to that note, so the two never name different starts as the place to resume. The thread
    is ``long_thread_answer``'s, an input of the test, not an answer from Gmail."""
    replay_fixture("oauth2_token", "ok")
    thread = long_thread_answer()
    respx_mock.get(url__startswith=f"{BASE}/threads/{thread['id']}").respond(200, json=thread)
    payload = await mcp_call(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"], "limit": 3}
    )
    shown = [view["id"] for view in payload["data"]]
    assert shown == [message["id"] for message in thread["messages"][:2]]
    cap = tasks.MCP_CAPS["get_thread"]
    assert payload["note"] == (
        f"showing 2 of 3 rows (cap: {cap.max_rows} rows or {cap.max_bytes} bytes); "
        f"{cap.note}; resume with start=2"
    )
    assert payload["meta"]["notes"] == [
        f"Thread {thread['id']} holds 4 messages, and this part asks for 3 of them from "
        "start=0; resume with start=3, or, where the answer is cut, as its note says."
    ]


def alone(message_id: str, place: int, thread_id: str, count: int) -> str:
    """The note of ``get_thread`` on the message at ``place`` of a thread of ``count``
    messages, whose row alone passes the cap."""
    after = (
        f"start={place + 1} goes on with the thread after it"
        if place + 1 < count
        else "it is the thread's last message"
    )
    return (
        f"Message {message_id}, at {place} in thread {thread_id} counted from 0, is a row that "
        "alone passes the result cap: get_message (over MCP, the tool google_mail_get_message) "
        f"reads its text in parts by start and limit, and {after}."
    )


def long_thread(texts: list[str]) -> dict[str, Any]:
    """NOT RECORDED: ``get_thread/two``'s answer changed in memory, each message's one
    ``text/plain`` part holding its text of ``texts``, a thread longer than any recorded one
    (conventions §10, kind 4)."""
    thread: dict[str, Any] = answer("get_thread", "two")
    for message, text in zip(thread["messages"], texts, strict=True):
        message["payload"]["body"] = {"size": len(text.encode()), "data": b64url(text)}
    return thread


def test_a_thread_past_the_cap_answers_every_text_whole_to_a_python_caller(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/157 (ADR-0002, decision 3 (e)):
    ``get_thread`` cuts no text. The first message's text passes the cap; a Python caller gets
    it whole beside the short reply, and the note names the message by its id and its place,
    ``get_message`` for its text and the ``start`` that goes on with the thread, after the
    note of a part short of the thread's end where ``limit`` asks for one. A part that holds
    the reply alone fits the cap and notes nothing. NOT RECORDED: ``long_thread``'s answer
    (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    long, _ = TEXTS["ascii"]
    thread = long_thread([long, "Ich."])
    first, reply = thread["messages"]
    route = respx_mock.get(url__startswith=f"{BASE}/threads/{thread['id']}")
    route.respond(200, json=thread)
    result = tasks.get_thread(DEMO, thread["id"])
    assert [view.text for view in result.data] == [long, "Ich."]
    assert result.meta.notes == [alone(first["id"], 0, thread["id"], 2)]
    head = tasks.get_thread(DEMO, thread["id"], limit=1)
    assert [view.text for view in head.data] == [long]
    assert head.meta.notes == [
        f"Thread {thread['id']} holds 2 messages, and this part asks for 1 of them from "
        "start=0; resume with start=1, or, where the answer is cut, as its note says.",
        alone(first["id"], 0, thread["id"], 2),
    ]
    tail = tasks.get_thread(DEMO, thread["id"], start=1)
    assert ([view.id for view in tail.data], tail.meta.notes) == ([reply["id"]], [])
    assert route.call_count == 3, "one threads.get a call, as before"


@pytest.mark.anyio
async def test_over_mcp_a_long_message_is_named_while_core_shows_no_row_of_it(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/157, over MCP: core cuts the thread
    by its rows and shows none, since the first row alone exceeds the cap, and keeps ``meta``
    as the task wrote it, so the note on that message reaches the agent beside zero rows. The
    ``start`` that it names shows the reply, and ``get_message`` reads the first message's
    text in parts that join to the whole. NOT RECORDED: ``long_thread``'s answer, and its first
    message served alone as ``get_message``'s (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    long, _ = TEXTS["ascii"]
    thread = long_thread([long, "Ich."])
    first, reply = thread["messages"]
    respx_mock.get(url__startswith=f"{BASE}/threads/{thread['id']}").respond(200, json=thread)
    respx_mock.get(url__startswith=f"{BASE}/messages/{first['id']}").respond(200, json=first)
    raw = await mcp_call_text(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"]}
    )
    assert len(raw.encode()) <= CAP
    payload = json.loads(raw)
    cap = tasks.MCP_CAPS["get_thread"]
    assert payload["data"] == []
    assert payload["note"] == (
        f"showing 0 of 2 rows (cap: {cap.max_rows} rows or {cap.max_bytes} bytes); the row at "
        f"offset 0 alone exceeds the byte cap; {cap.note}"
    )
    assert payload["meta"]["notes"] == [alone(first["id"], 0, thread["id"], 2)]
    after = await mcp_call(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"], "start": 1}
    )
    assert [view["id"] for view in after["data"]] == [reply["id"]]
    assert "note" not in after
    parts = await read_over_mcp(first["id"])
    assert "".join(part["data"]["text"] for _, part in parts) == long


@pytest.mark.anyio
async def test_a_long_last_message_is_named_as_the_thread_s_last(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/157: where the long message is the
    thread's last, core shows the rows before it and resumes at it, then shows none of it, and
    the note on it, the same from either ``start``, says that it is the thread's last. Its text
    is of control characters, which core's JSON writes in 6 bytes each. NOT RECORDED:
    ``long_thread``'s answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    texts = ["Bis morgen.", CONTROL * 12_000]
    thread = long_thread(texts)
    first, last = thread["messages"]
    respx_mock.get(url__startswith=f"{BASE}/threads/{thread['id']}").respond(200, json=thread)
    named = [alone(last["id"], 1, thread["id"], 2)]
    cap = tasks.MCP_CAPS["get_thread"]
    head = await mcp_call(server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"]})
    assert [view["id"] for view in head["data"]] == [first["id"]]
    assert head["note"] == (
        f"showing 1 of 2 rows (cap: {cap.max_rows} rows or {cap.max_bytes} bytes); {cap.note}; "
        "resume with start=1"
    )
    assert head["meta"]["notes"] == named
    rest = await mcp_call(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"], "start": 1}
    )
    assert rest["data"] == []
    assert rest["note"] == (
        f"showing 0 of 1 rows (cap: {cap.max_rows} rows or {cap.max_bytes} bytes); the row at "
        f"offset 1 alone exceeds the byte cap; {cap.note}"
    )
    assert rest["meta"]["notes"] == named
    whole = tasks.get_thread(DEMO, thread["id"])
    assert ([view.text for view in whole.data], whole.meta.notes) == (texts, named)


@pytest.mark.anyio
async def test_a_thread_past_the_cap_whose_rows_each_fit_names_no_message(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """A thread past the cap whose every row fits alone carries no note on a message: core
    shows the rows that fit and its note resumes at the next, which the next call shows. NOT
    RECORDED: ``long_thread``'s answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    texts = ["Wer bringt das Brot? " * 2_000, "Ich bringe das Brot. " * 2_000]
    thread = long_thread(texts)
    first, reply = thread["messages"]
    respx_mock.get(url__startswith=f"{BASE}/threads/{thread['id']}").respond(200, json=thread)
    whole = tasks.get_thread(DEMO, thread["id"])
    assert ([view.text for view in whole.data], whole.meta.notes) == (texts, [])
    cap = tasks.MCP_CAPS["get_thread"]
    head = await mcp_call(server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"]})
    assert [view["id"] for view in head["data"]] == [first["id"]]
    assert head["note"].endswith(f"; {cap.note}; resume with start=1")
    assert "notes" not in head["meta"]
    tail = await mcp_call(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"], "start": 1}
    )
    assert [view["id"] for view in tail["data"]] == [reply["id"]]
    assert "note" not in tail


def one_message_thread(text: str) -> dict[str, Any]:
    """NOT RECORDED: ``get_thread/two``'s answer with its first message alone, whose one
    ``text/plain`` part holds ``text``, a thread whose answer reaches the cap (conventions §10,
    kind 4)."""
    thread = long_thread([text, ""])
    thread["messages"] = thread["messages"][:1]
    return thread


@pytest.mark.anyio
async def test_a_thread_whose_answer_fits_the_cap_comes_whole_and_one_byte_more_is_named(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/pull/146, the review's first finding, and
    https://github.com/xippios/sdk-google-mail/issues/157 (ADR-0002, decision 3 (e)): a thread
    whose answer fits the cap comes whole and without a note, as in 0.4.0, up to its last
    byte. One byte more, and the one message is a row that alone passes the cap: a Python
    caller gets its text whole, core shows an agent no row, and both read the note that names
    it as the thread's last. One message of ``a``s, which JSON writes in one byte each, whose
    answer is the cap's size and then one byte more. NOT RECORDED: ``one_message_thread``'s
    answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    route = respx_mock.get(url__startswith=f"{BASE}/threads/")

    async def read(length: int) -> tuple[int, dict[str, Any], Result[list[DecodedMessage]]]:
        thread = one_message_thread("a" * length)
        route.respond(200, json=thread)
        raw = await mcp_call_text(
            server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"]}
        )
        return len(raw.encode()), json.loads(raw), await tasks.get_thread_async(DEMO, thread["id"])

    size, _, _ = await read(1_000)
    fits = 1_000 + CAP - size
    size, whole, result = await read(fits)
    assert size == CAP, "the cap's size, to the byte"
    assert not {"note", "preview"} & set(whole)
    assert "notes" not in whole["meta"]
    assert [view["text"] for view in whole["data"]] == ["a" * fits]
    assert (result.data[0].text, result.meta.notes) == ("a" * fits, [])
    size, over, result = await read(fits + 1)
    assert size <= CAP
    assert over["data"] == []
    assert "the row at offset 0 alone exceeds the byte cap" in over["note"]
    (view,) = result.data
    assert view.text == "a" * (fits + 1), "whole, for a Python caller"
    assert result.meta.notes == [alone(view.id, 0, answer("get_thread", "two")["id"], 1)]
    assert over["meta"]["notes"] == result.meta.notes


def test_the_room_kept_for_core_s_note_holds_its_longest_note() -> None:
    """``get_thread`` names a message whose row does not fit the cap beside ``meta`` and
    ``CUT_NOTE_ROOM`` bytes, where core writes its note on a cut list, so a row that it names
    in no note fits a page of one row and the note. Core's note on a thread of 10,000
    messages from start 9,999,999, longer than Gmail's, fits the room, its key included. The
    rows are inputs of the test, not an answer from Gmail."""
    cap = tasks.MCP_CAPS["get_thread"]
    for rows in (["x" * 400] * 10_000, ["x" * (2 * CAP)] * 2):
        meta = ResultMeta(source=SOURCE, endpoint=THREAD, request={"start": 9_999_999})
        capped = json.loads(cap_result(Result(data=rows, meta=meta), cap))
        note = ',"note":' + json.dumps(capped["note"], ensure_ascii=False)
        assert len(note.encode()) <= tasks.CUT_NOTE_ROOM, capped["note"]


@pytest.mark.anyio
async def test_get_thread_over_mcp(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_thread", "two")
    thread = answer("get_thread", "two")
    payload = await mcp_call(
        server, "google_mail_get_thread", {"account": DEMO, "id": thread["id"], "start": 1}
    )
    assert [view["id"] for view in payload["data"]] == [thread["messages"][1]["id"]]
    assert payload["meta"]["request"]["start"] == 1
    assert "note" not in payload, "the reply fits the cap"


def test_mcp_caps_name_five_tools_and_the_search_alone_passes_the_default_bytes() -> None:
    """The search's page returns whole with its cursor, a byte bound of its own and the row
    bound unchanged (sdk-core ADR-0038, decision 4); the message, the draft, the attachment and
    the thread keep the default."""
    assert set(tasks.MCP_CAPS) == {
        "get_message",
        "get_draft",
        "get_attachment",
        "get_thread",
        "search_messages",
    }
    for name in ("get_message", "get_draft", "get_attachment", "get_thread"):
        cap = tasks.MCP_CAPS[name]
        assert (cap.max_rows, cap.max_bytes) == (ResultCap().max_rows, ResultCap().max_bytes)
    assert tasks.MCP_CAPS["get_thread"].note == (
        "page through the thread with start and limit; meta.notes names each message whose row "
        "alone passes the cap by its id and its place, google_mail_get_message reads its text "
        "in parts, and the start that it names goes on with the thread after it"
    )
    for name in ("get_message", "get_draft"):
        note = tasks.MCP_CAPS[name].note or ""
        assert "leaves no room under the cap for a part of" in note, name
    search = tasks.MCP_CAPS["search_messages"]
    assert (search.max_rows, search.max_bytes) == (ResultCap().max_rows, 160 * 1024)
    assert not search.paged, "a second run of the search reads Gmail again"


@pytest.mark.anyio
async def test_a_message_whose_headers_alone_pass_the_cap_keeps_the_preview_and_its_note(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """sdk-core ADR-0038: a result that holds no list and passes the cap is a preview and the
    note. Where the headers alone pass the cap, here a To and a Cc of 2,000 named addresses
    each, no part of the text fits beside them, so the task answers the whole text with no
    note of its own, and over MCP core's preview carries the tool's note, which says why and
    no longer that no ``start`` resumes the text. The note gives the cause as ``_in_parts``
    applies it, no room beside the rest of the answer, of which such headers are one case
    (https://github.com/xippios/sdk-google-mail/issues/170). NOT RECORDED: ``long_mail``'s
    answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    message = long_mail("Bis morgen.", recipients=2_000)
    respx_mock.get(url__startswith=f"{BASE}/messages/{message['id']}").respond(200, json=message)
    result = tasks.get_message(DEMO, message["id"])
    assert (result.data.text, result.meta.notes) == ("Bis morgen.", [])
    raw = await mcp_call_text(
        server, "google_mail_get_message", {"account": DEMO, "id": message["id"]}
    )
    capped = json.loads(raw)
    assert set(capped) == {"note", "preview"}
    cap = tasks.MCP_CAPS["get_message"]
    assert re.fullmatch(
        rf"result is \d+ bytes, over the cap of {CAP}; {re.escape(cap.note or '')}", capped["note"]
    )
    assert cap.note == (
        "the preview is the first 64 KB of the result, since the rest of the answer leaves no "
        "room under the cap for a part of the message's text, as where its headers or its list "
        "of attachments alone pass the cap; read the message in a mail client"
    )
    assert "no start to resume with" not in capped["note"]


def test_internal_date_is_parsed_to_an_aware_utc_datetime() -> None:
    """``internalDate``, epoch milliseconds as a string, kept to the millisecond.

    Each message, its ``internalDate`` as the discovery document gives it or ``soon``, is an
    input of the test, not an answer from Gmail.
    """
    message = Message.model_validate({"id": "m1", "internalDate": "1793267674123"})
    assert message.internal_date == datetime(2026, 10, 29, 9, 54, 34, 123000, tzinfo=UTC)
    assert message.model_dump(mode="json")["internal_date"] == "2026-10-29T09:54:34.123000Z"
    assert Message.model_validate({"id": "m1"}).internal_date is None
    with pytest.raises(pydantic.ValidationError):
        Message.model_validate({"id": "m1", "internalDate": "soon"})


def test_internal_date_keeps_an_aware_datetime_as_it_is() -> None:
    """The ``datetime`` and the ``int``, as Python code may give them: each message is an input
    of the test, not an answer from Gmail."""
    sent_at = datetime(2026, 10, 29, 10, 54, 34, tzinfo=timezone(timedelta(hours=1)))
    message = Message.model_validate({"id": "m1", "internalDate": sent_at})
    assert message.internal_date == sent_at
    assert message.internal_date is not None
    assert message.internal_date.utcoffset() == timedelta(hours=1), "unchanged, zone and all"
    assert Message.model_validate({"id": "m1", "internalDate": -1}).internal_date == datetime(
        1969, 12, 31, 23, 59, 59, 999000, tzinfo=UTC
    ), "an int, a minus allowed"


@pytest.mark.parametrize(
    ("value", "says"),
    [
        ("253402300800000", "outside the years 1 to 9999"),
        ("-62135596800001", "outside the years 1 to 9999"),
        ("9" * 30, "outside the years 1 to 9999"),
        (10**30, "outside the years 1 to 9999"),
        ("+123", "not text that is not an integer"),
        ("1793267674.5", "not text that is not an integer"),
        ("2026-10-29T09:54:34", "not text that is not an integer"),
        ("", "not text that is not an integer"),
        (1793267674.5, "not float"),
        (True, "not bool"),
        (datetime(2026, 10, 29, 9, 54, 34), "a datetime without a zone"),
    ],
    ids=[
        "year-10000",
        "year-0",
        "past-c-int-text",
        "past-c-int",
        "plus-sign",
        "decimal-text",
        "zone-less-iso",
        "empty",
        "float",
        "bool",
        "naive",
    ],
)
def test_internal_date_refuses_every_other_shape(value: object, says: str) -> None:
    """A refusal is core's ``ValidationError``, naming the shape and never the value.

    Each ``value``, given as a message's ``internalDate``, is an input of the test, not an
    answer from Gmail.
    """
    with pytest.raises(ValidationError) as info:
        parse(Message, {"id": "m1", "internalDate": value}, source=SOURCE, endpoint=GET)
    assert "first at internalDate (value_error)" in info.value.message
    assert says in info.value.message
    if isinstance(value, str) and value:
        assert value not in info.value.message


# the decoder, on messages built in memory --------------------------------------------


def b64url(text: str, charset: str = "utf-8") -> str:
    return base64.urlsafe_b64encode(text.encode(charset)).decode().rstrip("=")


def made_up(payload: dict[str, Any]) -> Message:
    """A message of ``payload`` in the discovery document's shape, for the decoder.

    The message is an input of the test, not an answer from Gmail.
    """
    return Message.model_validate(
        {"id": "m1", "threadId": "t1", "labelIds": ["INBOX"], "snippet": "s", "payload": payload}
    )


def leaf(part_id: str, mime_type: str, data: str | None = None, **extra: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"size": 0 if data is None else len(data)}
    if data is not None:
        body["data"] = data
    return {
        "partId": part_id,
        "mimeType": mime_type,
        "filename": "",
        "headers": [],
        "body": body,
        **extra,
    }


def test_the_decoder_walks_the_tree_by_role() -> None:
    attached_text = {
        **leaf("1", "text/plain"),
        "filename": "notes.txt",
        "body": {"size": 12, "attachmentId": "att-1"},
    }
    forwarded = {
        **leaf("2", "message/rfc822"),
        "filename": "fwd.eml",
        "body": {"size": 99, "attachmentId": "att-2"},
        "parts": [leaf("2.0", "text/plain", b64url("forwarded text"))],
    }
    message = made_up(
        {
            **leaf("", "multipart/mixed"),
            "headers": [
                {"name": "Received", "value": "from a host"},
                {"name": "subject", "value": "Lunch"},
                {"name": "From", "value": "Alice <alice@example.com>"},
            ],
            "parts": [
                attached_text,
                {
                    **leaf("0", "multipart/alternative"),
                    "parts": [
                        leaf(
                            "0.0",
                            "text/plain",
                            b64url("Grüße", "iso-8859-1") + "==",
                            headers=[
                                {
                                    "name": "Content-Type",
                                    "value": 'text/plain; charset="ISO-8859-1"',
                                }
                            ],
                        ),
                        leaf("0.1", "text/html", b64url("<p>Grüße</p>")),
                    ],
                },
                forwarded,
            ],
        }
    )
    view = decode_message(message, endpoint=GET, include_html=True)
    assert [(h.name, h.value) for h in view.headers] == [
        ("subject", "Lunch"),
        ("From", "Alice <alice@example.com>"),
    ], "upstream's names and order, compared without regard to case"
    assert view.text == "Grüße", "the first text/plain that is no attachment, in its charset"
    assert view.html == "<p>Grüße</p>"
    assert [
        (a.part_id, a.filename, a.mime_type, a.size, a.attachment_id) for a in view.attachments
    ] == [
        ("1", "notes.txt", "text/plain", 12, "att-1"),
        ("2", "fwd.eml", "message/rfc822", 99, "att-2"),
    ], "metadata only; an attached message is not descended into"
    assert decode_message(message, endpoint=GET).html is None


def test_the_view_keeps_where_a_reply_goes_and_the_list_a_message_came_from() -> None:
    """Reply-To, Sender, List-Id and List-Unsubscribe beside the nine headers (ADR-0002,
    decision 3 (a), which carries https://github.com/xippios/sdk-google-mail/issues/25); every
    other header still goes. The message is an input of the test, not an answer from Gmail."""
    headers = [
        {"name": "From", "value": "Alice <alice@example.com>"},
        {"name": "Reply-To", "value": "Lunch team <team@example.com>"},
        {"name": "sender", "value": "lunch-bounces@example.com"},
        {"name": "List-Id", "value": "Lunch <lunch.example.com>"},
        {
            "name": "List-Unsubscribe",
            "value": "<mailto:leave@example.com>, <https://example.com/leave?list=lunch>",
        },
        {"name": "List-Unsubscribe-Post", "value": "List-Unsubscribe=One-Click"},
        {"name": "X-Mailer", "value": "a mailer"},
    ]
    message = made_up({**leaf("", "text/plain", b64url("hi")), "headers": headers})
    view = decode_message(message, endpoint=GET)
    assert [(h.name, h.value) for h in view.headers] == [
        (h["name"], h["value"]) for h in headers[:5]
    ], "upstream's names, values and order, compared without regard to case"
    assert HEADERS[-4:] == ("Reply-To", "Sender", "List-Id", "List-Unsubscribe")


def test_the_decoder_s_edges() -> None:
    """A missing part, an empty one, an unknown charset and a ``body.data`` that is no
    base64url (``abcde``): each message is an input of the test, not an answer from Gmail."""
    html_only = decode_message(made_up(leaf("", "text/html", b64url("<b>x</b>"))), endpoint=GET)
    assert (html_only.text, html_only.text_from) == ("x", "text/html"), "ADR-0002, decision 3 (c)"
    empty = decode_message(made_up(leaf("", "text/plain")), endpoint=GET)
    assert (empty.text, empty.text_from) == ("", "text/plain"), "an empty body"
    empty_html = decode_message(made_up(leaf("", "text/html")), endpoint=GET)
    assert (empty_html.text, empty_html.text_from) == ("", "text/html")
    unknown = leaf(
        "",
        "text/plain",
        b64url("café"),
        headers=[{"name": "Content-Type", "value": "text/plain; charset=x-unknown"}],
    )
    assert decode_message(made_up(unknown), endpoint=GET).text == "café", (
        "an unknown charset reads as UTF-8"
    )
    broken = leaf("", "text/plain", b64url("abc", "utf-16"))
    assert "�" in (decode_message(made_up(broken), endpoint=GET).text or ""), (
        "bytes UTF-8 cannot read"
    )
    with pytest.raises(ValidationError, match=r"messages.get: message m1, part '': body.data is"):
        decode_message(made_up(leaf("", "text/plain", "abcde")), endpoint=GET)
    no_payload = Message.model_validate({"id": "m1"})
    assert decode_message(no_payload, endpoint=GET).headers == []
    assert decode_message(no_payload, endpoint=GET).text is None
    assert decode_message(no_payload, endpoint=GET).text_from is None, "neither part"


WORD = "Frühstück"
"""An invented German word with two letters outside ASCII, each two bytes in UTF-8."""


def charset(kind: str, declared: str) -> list[dict[str, str]]:
    """The headers of a ``text/<kind>`` part that declares ``declared`` as its charset."""
    return [{"name": "Content-Type", "value": f'text/{kind}; charset="{declared}"'}]


def b64url_bytes(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


@pytest.mark.parametrize(
    "declared", ["iso-8859-1", "ISO-8859-1", "latin1", "windows-1252", "cp1252"]
)
def test_utf8_bytes_declared_latin1_or_windows1252_read_as_written(declared: str) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/122 (ADR-0002, decision 3 (b)): the
    UTF-8 bytes of a part that declares Latin-1 or Windows-1252, by any of Python's names for
    them, read as UTF-8, in ``text`` and ``html`` alike, where each letter outside ASCII read
    as two. The message is an input of the test, not an answer from Gmail."""
    message = made_up(
        {
            **leaf("", "multipart/alternative"),
            "parts": [
                leaf(
                    "0", "text/plain", b64url(f"{WORD} um neun"), headers=charset("plain", declared)
                ),
                leaf(
                    "1",
                    "text/html",
                    b64url(f"<p>{WORD} um neun</p>"),
                    headers=charset("html", declared),
                ),
            ],
        }
    )
    view = decode_message(message, endpoint=GET, include_html=True)
    assert (view.text, view.html) == (f"{WORD} um neun", f"<p>{WORD} um neun</p>")


@pytest.mark.parametrize(
    ("data", "declared", "reads"),
    [
        (WORD.encode("iso-8859-1"), "iso-8859-1", WORD),
        ("5 € netto".encode("cp1252"), "windows-1252", "5 € netto"),
        (b"plain ASCII", "iso-8859-1", "plain ASCII"),
        (WORD.encode("utf-8"), "iso-8859-2", WORD.encode("utf-8").decode("iso-8859-2")),
    ],
    ids=["latin1", "windows1252", "ascii", "another-charset"],
)
def test_a_part_that_declares_its_charset_rightly_reads_as_before(
    data: bytes, declared: str, reads: str
) -> None:
    """ADR-0002, decision 3 (b), its bound: true Latin-1 and Windows-1252 bytes are no valid UTF-8,
    ASCII reads alike in all three, and a part that declares another charset reads in it,
    whatever its bytes. The message is an input of the test, not an answer from Gmail."""
    part = leaf("", "text/plain", b64url_bytes(data), headers=charset("plain", declared))
    assert decode_message(made_up(part), endpoint=GET).text == reads


NEWSLETTER = (
    "<html><head><title>Wochenpost</title><style>p { color: red; }</style></head><body>\r\n"
    "<h1>Frühstück &amp; Kaffee</h1>\r\n"
    "<p>Wir treffen uns\r\n   um <b>neun</b>&nbsp;Uhr.</p>\r\n"
    "<script>zaehle();</script>\r\n"
    "<ul><li>Brot</li><li>Käse</li></ul>\r\n"
    "<table><tr><td>Mo</td> <td>Di</td></tr></table>\r\n"
    "<pre>\r\n  eins\r\n  zwei</pre>\r\n"
    "Bis bald<br>Die Bäckerei<br><br>Ende\r\n"
    "</body></html>"
)
"""An invented mail of HTML alone, as a newsletter is written, with CRLF line ends."""
NEWSLETTER_TEXT = (
    "Frühstück & Kaffee\n"
    "Wir treffen uns um neun\xa0Uhr.\n"
    "Brot\n"
    "Käse\n"
    "Mo Di\n"
    "  eins\n"
    "  zwei\n"
    "Bis bald\n"
    "Die Bäckerei\n"
    "\n"
    "Ende"
)
"""``NEWSLETTER`` as text: the tags dropped, the entities decoded, the title, the style and the
script left out, the whitespace collapsed outside ``pre``, a block's start and end and each
``br`` a line break, the table's cells on one line."""


def test_a_mail_of_html_alone_answers_the_text_of_its_html() -> None:
    """https://github.com/xippios/sdk-google-mail/issues/123 (ADR-0002, decision 3 (c)): no
    ``text/plain`` part, so ``text`` is the first ``text/html`` part's text, and ``text_from``
    says so; ``html`` stays the markup, on request. The message is an input of the test, not
    an answer from Gmail."""
    part = leaf("", "text/html", b64url(NEWSLETTER), headers=charset("html", "utf-8"))
    view = decode_message(made_up(part), endpoint=GET)
    assert (view.text, view.text_from, view.html) == (NEWSLETTER_TEXT, "text/html", None)
    asked = decode_message(made_up(part), endpoint=GET, include_html=True)
    assert (asked.text, asked.html) == (NEWSLETTER_TEXT, NEWSLETTER)


def test_a_mail_of_both_parts_answers_its_plain_text() -> None:
    """ADR-0002, decision 3 (c): the sender's plain text stands, the HTML beside it is not read
    for ``text``, and an attached HTML file is no part of the mail's text. The message is an
    input of the test, not an answer from Gmail."""
    attached = {**leaf("2", "text/html", b64url("<p>Anhang</p>")), "filename": "seite.html"}
    both = made_up(
        {
            **leaf("", "multipart/mixed"),
            "parts": [
                {
                    **leaf("0", "multipart/alternative"),
                    "parts": [
                        leaf("0.0", "text/plain", b64url("Bis morgen")),
                        leaf("0.1", "text/html", b64url("<p>Bis <i>morgen</i>!</p>")),
                    ],
                },
                attached,
            ],
        }
    )
    view = decode_message(both, endpoint=GET)
    assert (view.text, view.text_from) == ("Bis morgen", "text/plain")
    html_attached = made_up({**leaf("", "multipart/mixed"), "parts": [attached]})
    alone = decode_message(html_attached, endpoint=GET)
    assert (alone.text, alone.text_from) == (None, None), "an attachment is no text"


GUTEN_MORGEN = "<p>Guten Morgen,</p><p>die Br&ouml;tchen sind fertig.</p>"
"""An invented mail's HTML, its only text part."""


def html_alone_answer() -> dict[str, Any]:
    """NOT RECORDED: no recorded mail is of HTML alone, and the package composes none, so the
    message is written in ``schemas.Message``'s shape with one ``text/html`` part, as the
    recorded messages carry their parts (conventions §10, kind 2)."""
    return {
        "id": "19a0b0c0d0e0f002",
        "threadId": "19a0b0c0d0e0f002",
        "labelIds": ["INBOX"],
        "snippet": "Guten Morgen, die Br&ouml;tchen sind fertig.",
        "payload": leaf("", "text/html", b64url(GUTEN_MORGEN), headers=charset("html", "UTF-8")),
    }


@pytest.mark.parametrize("name", ["get_message", "get_thread", "get_draft"])
def test_each_task_that_decodes_a_mail_of_html_alone_answers_its_text(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, name: str
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/123: the three tasks that answer the
    decoded view. NOT RECORDED: ``html_alone_answer``'s message, in a thread and a draft of
    ``schemas.Thread``'s and ``schemas.Draft``'s shapes (conventions §10, kind 2)."""
    replay_fixture("oauth2_token", "ok")
    message = html_alone_answer()
    thread, draft = message["threadId"], "r-1234567890123456789"
    served = {
        "get_message": (f"messages/{message['id']}", message),
        "get_thread": (f"threads/{thread}", {"id": thread, "messages": [message]}),
        "get_draft": (f"drafts/{draft}", {"id": draft, "message": message}),
    }
    path, body = served[name]
    respx_mock.get(url__startswith=f"{BASE}/{path}").respond(200, json=body)
    if name == "get_message":
        view = tasks.get_message(DEMO, message["id"]).data
    elif name == "get_thread":
        (view,) = tasks.get_thread(DEMO, thread).data
    else:
        view = tasks.get_draft(DEMO, draft).data.message
    assert (view.text, view.text_from) == (
        "Guten Morgen,\ndie Brötchen sind fertig.",
        "text/html",
    )
    assert view.snippet == "Guten Morgen, die Brötchen sind fertig.", "ADR-0002, decision 3 (d)"


# messages_attachments_get, the wrapper without a task --------------------------------


@pytest.mark.anyio
async def test_messages_attachments_get_sends_both_ids_as_path_segments(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED: the recorded mailbox holds no attachment, so the answer is composed
    from the discovery document's ``schemas.MessagePartBody`` in the shape the recorded
    messages carry their parts' bodies (conventions §10, kind 2)."""
    replay_fixture("oauth2_token", "ok")
    url = f"{BASE}/messages/19a0b0c0d0e0f001/attachments/att%2F1"
    route = respx_mock.get(url).respond(200, json={"size": 3, "data": b64url("abc")})
    read = await api.messages_attachments_get(client_for(DEMO), "19a0b0c0d0e0f001", "att/1")
    body = read.payload
    assert isinstance(body, MessagePartBody)
    assert (body.size, text_of(body.data or "")) == (3, "abc")
    assert sent_urls(route) == [url]


def test_every_read_task_has_a_sync_twin() -> None:
    for name in ("list_labels", "list_messages", "search_messages", "get_message", "get_thread"):
        twin = getattr(tasks, f"{name}_async")
        assert getattr(tasks, name).async_fn is twin
        assert sync(twin).__name__ == name


def test_a_decode_error_names_the_operation_the_message_came_from() -> None:
    """Not always ``messages.get``: here ``threads.get``, which the caller asked."""
    broken = made_up(leaf("", "text/plain", "abcde"))
    with pytest.raises(ValidationError, match=r"^google-mail gmail.users.threads.get: message m1"):
        decode_message(broken, endpoint=THREAD)
