"""The draft tasks: ``list_drafts`` and ``get_draft`` read, ``update_draft``, ``send_draft``
and ``delete_draft`` write, and the previews of the three writes read the draft first.

A draft's preview reads it as ``get_draft`` does (``drafts.get``, ``format=full``), so a
draft that does not exist is refused there, before any write (sdk-core ADR-0050, decision
2). The tests replay the recordings of 2026-12-04, one run of the demo account: a draft
created (``create_draft/source``), read whole (``get_draft/ok``), listed, changed
(``update_draft/ok``) and sent (``send_draft/ok``), and the 404 of an unknown draft id
(``get_draft/missing``). A test that serves a recorded answer for another request says which
and names its kind (conventions §10).

An update that names no original keeps the draft's conversation and, for an empty subject,
its subject, and its preview warns of each file and HTML part of the draft that it drops
(https://github.com/xippios/sdk-google-mail/issues/131,
https://github.com/xippios/sdk-google-mail/issues/119). The recordings of 2026-12-18, one run
of the demo account, hold such an update: a marked message sent (``send_message/kept``), a
reply draft to it with an HTML part and a file (``create_draft/kept``), the preview of its
update that names no original (``update_draft/preview``), the confirmed update
(``update_draft/kept``) and the draft read back (``get_draft/kept``). A form of draft that was
not recorded, two files or no subject, is built from ``get_draft/ok`` (``reply_draft``).
"""

import base64
import email
import email.policy
import importlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import AsyncClient, InvalidRequestError, NotFoundError, Result, ResultCap
from xippios.core.testing import (
    Fixture,
    ReplayFixture,
    fixture_path,
    load_fixture,
    mcp_call,
    mcp_call_text,
    response_from_fixture,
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
    DraftDeleted,
    ListDraftsResponse,
    Message,
    OutgoingAttachment,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
OWN = "user@example.com"
STORED_FROM = "User <user@example.com>"
"""The From of every recorded draft, demo's address and name as the recorder's scrub wrote
them, which an update that names no original keeps
(https://github.com/xippios/sdk-google-mail/issues/179)."""
MARK = "xippios-live"
BODY = "Hello from the draft tests.\nA second line."
DRAFTS_GET = "gmail.users.drafts.get"
GET_PROFILE = "gmail.users.getProfile"
MESSAGES_GET = "gmail.users.messages.get"
UNKNOWN = "r1000000000000000000"
"""The draft id of ``get_draft/missing``, which names no draft of the mailbox."""
REPLY_SUBJECT = f"Re: {MARK} draft updated"
IN_REPLY_TO = "<2@example.com>"
REFERENCES = "<1@example.com> <2@example.com>"
"""The headers of ``reply_draft``, inputs of the tests: a reply to the second message of a
conversation."""
KEPT_FILE = "keep.txt"
AT = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)
"""When the confirmed update's read of the draft was answered, an input of the test."""
KEPT_SUBJECT = f"Re: {MARK} kept"
CHANGED = "Changed by the xippios-google-mail fixture recorder."
ANSWERED = "<1@example.com>"
"""The recordings of 2026-12-18: the reply draft's subject, the update's text and the
Message-ID of ``send_message/kept``'s message as the scrub numbered it, which the draft's
In-Reply-To and References name."""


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


def recorded_fixture(endpoint: str, case: str) -> Fixture:
    """The recording ``<endpoint>/<case>.json`` as core loads it."""
    return load_fixture(fixture_path(FIXTURES, endpoint, case))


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


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def reply_draft(
    *,
    subject: str | None = REPLY_SUBJECT,
    html: bool = True,
    files: tuple[str, ...] = (KEPT_FILE,),
    cc: str | None = None,
    bcc: str | None = None,
) -> dict[str, Any]:
    """``get_draft/ok``'s draft as a reply in the conversation of ``create_draft/thread``.

    NOT RECORDED: ``get_draft/ok`` changed in memory, its message's ``threadId`` the thread of
    ``create_draft/thread``'s message, its headers given ``IN_REPLY_TO`` and ``REFERENCES``,
    the Subject ``subject`` (none for ``None``) and a Cc and a Bcc where ``cc`` and ``bcc``
    hold one, and its payload, in the shape of ``schemas.MessagePart``, its recorded text
    part, an HTML part where ``html`` holds and a text file held as an attachment for each name
    of ``files``, for a form of draft that was not recorded (conventions §10, kind 4).
    """
    draft: dict[str, Any] = answer("get_draft", "ok")
    message = draft["message"]
    message["threadId"] = answer("create_draft", "thread")["threadId"]
    payload = message["payload"]
    headers = [h for h in payload["headers"] if h["name"] not in ("Subject", "Content-Type")]
    headers += [
        {"name": "Content-Type", "value": 'multipart/mixed; boundary="b1"'},
        {"name": "In-Reply-To", "value": IN_REPLY_TO},
        {"name": "References", "value": REFERENCES},
    ]
    if subject is not None:
        headers.append({"name": "Subject", "value": subject})
    for name, value in (("Cc", cc), ("Bcc", bcc)):
        if value is not None:
            headers.append({"name": name, "value": value})
    plain = 'text/plain; charset="utf-8"'
    parts = [
        {
            "partId": "0",
            "mimeType": "text/plain",
            "filename": "",
            "headers": [{"name": "Content-Type", "value": plain}],
            "body": payload["body"],
        }
    ]
    if html:
        markup = b"<p>Marmalade on <b>toast</b>.</p>"
        parts.append(
            {
                "partId": "1",
                "mimeType": "text/html",
                "filename": "",
                "headers": [{"name": "Content-Type", "value": 'text/html; charset="utf-8"'}],
                "body": {"size": len(markup), "data": b64url(markup)},
            }
        )
    for name in files:
        parts.append(
            {
                "partId": str(len(parts)),
                "mimeType": "text/plain",
                "filename": name,
                "headers": [
                    {"name": "Content-Disposition", "value": f'attachment; filename="{name}"'}
                ],
                "body": {"size": 9, "attachmentId": f"att-{len(parts)}"},
            }
        )
    message["payload"] = {
        "partId": "",
        "mimeType": "multipart/mixed",
        "filename": "",
        "headers": headers,
        "body": {"size": 0},
        "parts": parts,
    }
    return draft


def serve(respx_mock: respx.MockRouter, draft: dict[str, Any]) -> respx.Route:
    """Answer every read of the draft's path with ``draft``.

    NOT RECORDED: ``reply_draft``'s draft, served at its own path (conventions §10, kind 4).
    """
    return respx_mock.get(url__startswith=f"{BASE}/drafts/{draft['id']}").mock(
        return_value=httpx.Response(200, json=draft)
    )


def shown(preview: ComposePreview) -> list[tuple[str, str]]:
    return [(header.name, header.value) for header in preview.headers]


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
    assert_meta(result, DRAFTS_GET, {"id": draft_id, "format": "full", "start": 0})
    assert result.meta.notes == [], "the draft fits the cap whole"


NO_DRAFT = (
    f"GET /gmail/v1/users/me/drafts/{UNKNOWN} answered HTTP 404 notFound: Requested entity was "
    "not found. No draft of this id stands in account demo: the id may belong to another "
    "account, a draft's id is not the id of its message, and a draft sent or deleted stands no "
    "more; list_drafts (over MCP, the tool google_mail_list_drafts) lists the account's drafts."
)
"""What a read of ``get_draft/missing``'s id says: Gmail's words, then what to check."""


def test_an_unknown_draft_is_gmail_s_404(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_draft", "missing")
    with pytest.raises(NotFoundError) as info:
        tasks.get_draft(DEMO, UNKNOWN)
    assert info.value.message == NO_DRAFT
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


CAP = ResultCap().max_bytes
"""Core's result cap in bytes, the size of the draft's tool (sdk-core ADR-0038)."""


NAMED = '"Person {n:03d}" <person{n:03d}@example.com>'
"""A named address, as ``test_tasks_messages.py`` writes one: 40 bytes as JSON writes it."""


def long_draft(text: str, recipients: int = 0) -> dict[str, Any]:
    """NOT RECORDED: ``get_draft/ok``'s answer changed in memory, its message's one
    ``text/plain`` part holding ``text`` and, where ``recipients`` is given, its To and Cc
    that many named addresses each, a draft longer than any recorded one (conventions §10,
    kind 4)."""
    draft: dict[str, Any] = answer("get_draft", "ok")
    payload = draft["message"]["payload"]
    data = text.encode()
    payload["body"] = {"size": len(data), "data": b64url(data)}
    if recipients:
        many = ", ".join(NAMED.format(n=n) for n in range(recipients))
        payload["headers"] = [h for h in payload["headers"] if h["name"] not in ("To", "Cc")]
        payload["headers"] += [{"name": "To", "value": many}, {"name": "Cc", "value": many}]
    return draft


RESUME = re.compile(r"; resume with start=(\d+)\.$")


def holds(draft_id: str, text: str) -> str:
    return f"Draft {draft_id}'s text holds {len(text)} characters"


def read_in_parts(draft_id: str, start: int = 0, **arguments: Any) -> list[Result[DecodedDraft]]:
    """Every part of a draft's text from Python, from ``start`` on, each next ``start`` the
    one that its part's note names, until a part notes nothing."""
    parts = []
    while True:
        part = tasks.get_draft(DEMO, draft_id, start=start, **arguments)
        parts.append(part)
        if not part.meta.notes:
            return parts
        (note,) = part.meta.notes
        found = RESUME.search(note)
        assert found, note
        start = int(found.group(1))


def test_a_recorded_draft_read_in_parts_joins_to_its_whole_text(
    replay_fixture: ReplayFixture,
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/157 (ADR-0002, decision 3 (e)):
    ``get_draft/ok``'s text read 5 characters at a time, as ``get_message`` reads a message's;
    each part that ends before the text does names the text's length and the ``start`` to
    resume with, worded as ``get_message`` words it, the last names nothing, ``meta.total``
    stays empty, and the parts join to the whole text, each one ``drafts.get``."""
    replay_fixture("oauth2_token", "ok")
    draft_id, route = stored(replay_fixture)
    message = Message.model_validate(answer("get_draft", "ok")["message"])
    whole = decode_message(message, endpoint=DRAFTS_GET).text or ""
    parts = read_in_parts(draft_id, limit=5)
    assert len(parts) == -(-len(whole) // 5) > 2
    assert "".join(part.data.message.text or "" for part in parts) == whole
    for number, part in enumerate(parts[:-1]):
        start = 5 * number
        assert part.meta.notes == [
            f"{holds(draft_id, whole)}, of which this answer shows 5 from start={start}; "
            f"resume with start={start + 5}."
        ]
        assert (part.meta.request["start"], part.meta.request["limit"]) == (start, 5)
        assert part.meta.total is None
        assert part.data.id == draft_id
    assert route.call_count == len(parts), "each part is one request of the whole draft"


@pytest.mark.anyio
async def test_a_draft_past_the_cap_comes_in_parts_that_join_to_its_text(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/157 (ADR-0002, decision 3 (e)): a
    draft's text past the cap read over MCP from ``start`` 0 by the notes. Each answer stays
    within the cap as core counts it and parses whole, a part is the most that fits, so one
    more character would pass the cap, its note names the text's length and the ``start`` to
    resume with, and the parts join to the whole text, where 0.5.0's first steps cut it with a
    note that sent the caller to ``get_message``. A Python caller reads the same parts. NOT
    RECORDED: ``long_draft``'s answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    text = "Zum Frühstück bringe ich Brot mit. " * 3_000
    draft = long_draft(text)
    route = respx_mock.get(url__startswith=f"{BASE}/drafts/{draft['id']}").respond(200, json=draft)
    parts, start = [], 0
    while True:
        arguments = {"account": DEMO, "id": draft["id"], "start": start}
        raw = await mcp_call_text(read_server, "google_mail_get_draft", arguments)
        assert len(raw.encode()) <= CAP, "within the cap, as core counts it"
        payload = json.loads(raw)
        assert not {"note", "preview"} & set(payload), "neither cut nor previewed by core"
        parts.append(payload)
        if not payload["meta"].get("notes"):
            break
        shown = len(payload["data"]["message"]["text"])
        assert payload["meta"]["notes"] == [
            f"{holds(draft['id'], text)}, of which this answer shows {shown} from "
            f"start={start}, as many as fit under the result cap; resume with "
            f"start={start + shown}."
        ]
        assert CAP - len(raw.encode()) < 2 + 3, "one more character would not fit"
        start += shown
    assert len(parts) > 1
    assert "".join(payload["data"]["message"]["text"] for payload in parts) == text
    assert route.call_count == len(parts), "each part is one request of the whole draft"
    in_python = read_in_parts(draft["id"])
    assert [part.data.message.text for part in in_python] == [
        payload["data"]["message"]["text"] for payload in parts
    ]
    assert [part.meta.notes for part in in_python] == [
        payload["meta"].get("notes", []) for payload in parts
    ]


@pytest.mark.anyio
async def test_a_draft_whose_headers_alone_pass_the_cap_keeps_the_preview_and_its_note(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/171 (sdk-core ADR-0038; ADR-0002,
    decision 3 (e)): as a message's, where the headers alone pass the cap, here a To and a Cc
    of 2,000 named addresses each, no part of the text fits beside them, so the task answers
    all that was asked for: the whole text with no note of its own, or the part that ``start``
    and ``limit`` pick with its note. Over MCP core's preview, the result's first 64 KB,
    carries the tool's note, which gives the cause as ``_in_parts`` applies it
    (https://github.com/xippios/sdk-google-mail/issues/170). NOT RECORDED: ``long_draft``'s
    answer (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    text = "Bis morgen."
    draft = long_draft(text, recipients=2_000)
    respx_mock.get(url__startswith=f"{BASE}/drafts/{draft['id']}").respond(200, json=draft)
    result = tasks.get_draft(DEMO, draft["id"])
    assert (result.data.message.text, result.meta.notes) == (text, [])
    part = tasks.get_draft(DEMO, draft["id"], start=2, limit=3)
    assert part.data.message.text == text[2:5]
    assert part.meta.notes == [
        f"{holds(draft['id'], text)}, of which this answer shows 3 from start=2; resume with "
        "start=5."
    ]
    raw = await mcp_call_text(
        read_server, "google_mail_get_draft", {"account": DEMO, "id": draft["id"]}
    )
    capped = json.loads(raw)
    assert set(capped) == {"note", "preview"}
    assert len(capped["preview"].encode()) == CAP, "the result's first 64 KB"
    cap = tasks.MCP_CAPS["get_draft"]
    assert re.fullmatch(
        rf"result is \d+ bytes, over the cap of {CAP}; {re.escape(cap.note or '')}", capped["note"]
    )
    assert cap.note == (
        "the preview is the first 64 KB of the result, since the rest of the answer leaves no "
        "room under the cap for a part of the draft's text, as where its headers or its list "
        "of attachments alone pass the cap; read the draft in a mail client"
    )


@pytest.mark.parametrize(
    ("start", "limit", "says"),
    [
        (-1, None, "start is -1; it counts the characters of the text from 0. Nothing was sent."),
        (0, 0, "limit is 0; show at least 1 character, or omit it. Nothing was sent."),
    ],
    ids=["start", "limit"],
)
def test_get_draft_refuses_a_bad_part_before_any_request(
    respx_mock: respx.MockRouter, start: int, limit: int | None, says: str
) -> None:
    """As ``get_message`` refuses them: a ``start`` below 0 and a ``limit`` below 1."""
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_draft(DEMO, "r-1234567890123456789", start=start, limit=limit)
    assert info.value.message == says
    assert not respx_mock.calls


@pytest.mark.parametrize("past", [0, 1])
def test_a_start_at_or_past_the_draft_s_text_end_is_refused_with_its_length(
    replay_fixture: ReplayFixture, past: int
) -> None:
    """The task learns the text's length from its one request, so the refusal comes after it,
    names the draft by its id and says what was sent, as ``get_message`` refuses a ``start``
    past its text."""
    replay_fixture("oauth2_token", "ok")
    draft_id, route = stored(replay_fixture)
    message = Message.model_validate(answer("get_draft", "ok")["message"])
    length = len(decode_message(message, endpoint=DRAFTS_GET).text or "")
    start = length + past
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_draft(DEMO, draft_id, start=start)
    assert info.value.message == (
        f"start is {start}; draft {draft_id}'s text holds {length} characters, counted from 0, "
        f"so start is below {length}. The draft was read, one drafts.get request of 60 quota "
        "units, and none of it is shown."
    )
    assert route.call_count == 1, "the one request, which found the length"


def test_start_0_answers_a_draft_without_text_as_before(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """``start`` 0 is never refused, so a draft with an empty text answers as before, and a
    ``start`` past 0 is refused, the text holding nothing. NOT RECORDED: ``long_draft``'s
    answer with an empty text (conventions §10, kind 4)."""
    replay_fixture("oauth2_token", "ok")
    draft = long_draft("")
    respx_mock.get(url__startswith=f"{BASE}/drafts/{draft['id']}").respond(200, json=draft)
    result = tasks.get_draft(DEMO, draft["id"])
    assert (result.data.message.text or "", result.meta.notes) == ("", [])
    with pytest.raises(InvalidRequestError) as info:
        tasks.get_draft(DEMO, draft["id"], start=1)
    assert info.value.message.startswith(
        f"start is 1; draft {draft['id']}'s text holds 0 characters, counted from 0, so start "
        "is 0. The draft was read"
    )


@pytest.mark.anyio
async def test_get_draft_s_tool_takes_start_and_limit(replay_fixture: ReplayFixture) -> None:
    """The tool's input schema takes ``start`` and ``limit``, ``start`` 0 by default, and a
    call with both answers that part of ``get_draft/ok``'s text with its note and records
    both in ``meta.request``."""
    tools = {tool.name: tool for tool in await read_server.list_tools()}
    schema = tools["google_mail_get_draft"].input_schema["properties"]
    assert {"start", "limit"} <= set(schema)
    assert schema["start"].get("default") == 0
    replay_fixture("oauth2_token", "ok")
    draft_id, _ = stored(replay_fixture)
    message = Message.model_validate(answer("get_draft", "ok")["message"])
    whole = decode_message(message, endpoint=DRAFTS_GET).text or ""
    payload = await mcp_call(
        read_server,
        "google_mail_get_draft",
        {"account": DEMO, "id": draft_id, "start": 3, "limit": 5},
    )
    assert payload["data"]["message"]["text"] == whole[3:8]
    assert (payload["meta"]["request"]["start"], payload["meta"]["request"]["limit"]) == (3, 5)
    assert payload["meta"]["notes"] == [
        f"{holds(draft_id, whole)}, of which this answer shows 5 from start=3; resume with start=8."
    ]


# The previews read the draft ---------------------------------------------------------


@pytest.mark.usefixtures("profile")
def test_update_draft_s_preview_reads_the_draft_and_writes_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The draft first, then the account's address; the preview shows the From that the
    draft keeps and its address as the sender (https://github.com/xippios/sdk-google-mail/issues/179)."""
    draft_id, _ = stored(replay_fixture)
    subject = f"{MARK} draft changed"
    result = tasks_write.update_draft(DEMO, draft_id, to=[OWN], subject=subject, body=BODY)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.endpoint == "gmail.users.drafts.update"
    assert preview.reads == [DRAFTS_GET, GET_PROFILE]
    assert preview.from_ == OWN
    assert [(h.name, h.value) for h in preview.headers] == [
        ("From", STORED_FROM),
        ("To", OWN),
        ("Subject", subject),
    ]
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
        ("From", STORED_FROM),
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
        ("From", STORED_FROM),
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
async def test_update_draft_tells_what_the_draft_keeps_and_what_it_loses() -> None:
    """The lines of the arguments, which the tool's input schema carries, say that the draft
    keeps its conversation and its subject, how a draft leaves its conversation, and that a
    file or an HTML part not given again is removed; the description says what the confirmed
    call reads (https://github.com/xippios/sdk-google-mail/issues/131,
    https://github.com/xippios/sdk-google-mail/issues/119)."""
    tools = {tool.name: tool for tool in await write_server.list_tools()}
    tool = tools["google_mail_update_draft"]
    schema = tool.input_schema["properties"]

    def line(name: str) -> str:
        return " ".join(str(schema[name].get("description", "")).split())

    assert "keeps the draft's conversation" in line("in_reply_to_message_id")
    assert "where the subject stays the draft's" in line("in_reply_to_message_id")
    assert "keeps the draft's subject" in line("subject")
    assert "asks the Subject headers to match" in line("subject")
    assert "holds no recording of what Gmail does then" in line("subject")
    assert "not given again" in line("attachments")
    assert "is removed" in line("attachments")
    assert "is removed" in line("html")
    assert "given in none of ``to``, ``cc`` and ``bcc`` is removed" in line("cc")
    assert "given in none of ``to``, ``cc`` and ``bcc`` is removed" in line("bcc")
    description = " ".join((tool.description or "").split())
    assert "The confirmed call reads the draft's headers first, 20 units" in description
    assert "``warnings``" in description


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
    with pytest.raises(NotFoundError) as info:
        preview()
    assert info.value.message == NO_DRAFT
    assert gmail_calls(respx_mock) == [f"GET drafts/{UNKNOWN}"]


def test_a_deletion_sent_twice_says_that_no_such_draft_stands(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The first deletion is Gmail's recorded answer, and the second meets a 404, which cannot
    tell a draft deleted from an id that never named one: the refusal says that no such draft
    stands and that a deletion sent twice meets it, and the class stays ``NotFoundError``.

    NOT RECORDED: the second answer, composed from the row ``404 - Not Found`` of the table of
    status codes in ``docs/upstream/pages/handle-errors.md``, in the error shape of the recorded
    404s (conventions §10, kind 2); the first is ``delete_draft/ok`` at its own request.
    """
    replay_fixture("oauth2_token", "write")
    deleted = recorded_fixture("delete_draft", "ok")
    draft_id = deleted.request.url.rsplit("/", 1)[1]
    said = "The requested resource couldn't be found."
    error = {"message": said, "domain": "global", "reason": "notFound"}
    gone = {"error": {"code": 404, "message": said, "errors": [error], "status": "NOT_FOUND"}}
    route = respx_mock.delete(deleted.request.url)
    route.side_effect = [response_from_fixture(deleted), httpx.Response(404, json=gone)]
    first = tasks_write.delete_draft(DEMO, draft_id, confirm=True)
    assert first.data == DraftDeleted(id=draft_id)
    with pytest.raises(NotFoundError) as info:
        tasks_write.delete_draft(DEMO, draft_id, confirm=True)
    assert info.value.message == (
        f"DELETE /gmail/v1/users/me/drafts/{draft_id} answered HTTP 404 notFound: {said} No "
        "draft of this id stands in account demo: a deletion sent twice meets this, as do an "
        "id of another account and the id of a draft's message; list_drafts (over MCP, the "
        "tool google_mail_list_drafts) lists the account's drafts."
    )
    assert route.call_count == 2, "each deletion sent once"


@pytest.mark.parametrize("max_results", [0, 501])
def test_list_drafts_refuses_a_page_size_outside_gmail_s_bound(
    respx_mock: respx.MockRouter, max_results: int
) -> None:
    """``discovery.json``: "The maximum allowed value for this field is 500"; 0.4.0 sent both."""
    with pytest.raises(InvalidRequestError) as info:
        tasks.list_drafts(DEMO, max_results=max_results)
    assert info.value.message == (
        f"max_results is {max_results}; list_drafts takes 1 to 500 drafts a page, Gmail's bound, "
        "or none for Gmail's default of 100. Nothing was sent."
    )
    assert not respx_mock.calls


# Confirmed: the write alone ----------------------------------------------------------


def read_stored(replay_fixture: ReplayFixture) -> respx.Route:
    """The confirmed update's read of ``get_draft/ok``'s draft, by ``drafts.get``.

    NOT RECORDED as such: ``get_draft/ok``, recorded with ``format=full``, answers the
    confirmed call's ``format=metadata`` read of the same draft, whose ``threadId`` and
    headers, all the call reads, the two forms hold alike (conventions §10, kind 3).
    """
    return replay_fixture("get_draft", "ok")


def test_update_draft_puts_the_new_message_under_the_draft_s_id(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail keeps the draft's id and gives its new message an id of its own. The draft
    answers no message, so the update sends no ``threadId``, and Gmail gave the new message a
    conversation of its own, which held the draft alone before. The new message keeps the
    draft's From, which the read of its headers gives
    (https://github.com/xippios/sdk-google-mail/issues/179)."""
    replay_fixture("oauth2_token", "write")
    read = read_stored(replay_fixture)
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
    assert (message["To"], message["Subject"], message["From"]) == (OWN, subject, STORED_FROM)
    assert (message["In-Reply-To"], message["References"]) == (None, None)
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}", f"PUT drafts/{draft_id}"]
    assert httpx.URL(sent_urls(read)[-1]).params.get("format") == "metadata", "20 units"
    assert_meta(
        result, "gmail.users.drafts.update", {"id": draft_id, "to": [OWN], "subject": subject}
    )


def test_update_draft_writes_through_core_s_put_json(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The new message goes through the client's public ``put_json``, which decodes the
    answer, and the wrapper holds no private reader of core (conventions §6)."""
    replay_fixture("oauth2_token", "write")
    read_stored(replay_fixture)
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


# An update keeps the draft's conversation and warns of what it drops -----------------


def test_a_reply_draft_with_an_html_part_and_a_file_is_stored_in_its_original_s_conversation(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The draft that the update's recordings change: a reply to ``send_message/kept``'s
    message, read with ``format=metadata`` (``create_draft/kept``), with an HTML part and a
    file, which Gmail stored in that message's thread (``create_draft/kept_2``)."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("create_draft", "kept")
    write = replay_fixture("create_draft", "kept_2")
    original = answer("send_message", "kept")
    note = OutgoingAttachment(
        filename="keep-note.txt",
        mime_type="text/plain",
        data=b64url(b"An invented note for the kept conversation.\n"),
    )
    result = tasks_write.create_draft(
        DEMO,
        to=[OWN],
        subject=KEPT_SUBJECT,
        body="An invented reply, kept in its conversation.",
        html="<p>An invented reply, kept in its <b>conversation</b>.</p>",
        attachments=[note],
        in_reply_to_message_id=original["id"],
        confirm=True,
    )
    draft = result.data
    assert isinstance(draft, Draft)
    assert draft.id == answer("create_draft", "kept_2")["id"]
    assert draft.message is not None
    assert draft.message.thread_id == original["threadId"] == original["id"]
    assert gmail_calls(respx_mock) == [f"GET messages/{original['id']}", "POST drafts"]
    sent = sent_bodies(write)[-1]
    assert sent["message"]["threadId"] == original["threadId"]
    message = decoded(sent["message"]["raw"])
    assert (message["In-Reply-To"], message["References"]) == (ANSWERED, ANSWERED)
    assert [part.get_content_type() for part in message.walk()] == [
        "multipart/mixed",
        "multipart/alternative",
        "text/plain",
        "text/html",
        "text/plain",
    ]


def test_an_update_without_its_original_keeps_the_draft_s_conversation_and_subject(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/131 and
    https://github.com/xippios/sdk-google-mail/issues/119: the preview reads the reply draft
    (``update_draft/preview``) and the sender (``update_draft/preview_2``), shows the thread,
    the From, the In-Reply-To, the References and the subject of the draft, which the update
    keeps, says so in its action, warns of the file and the HTML part that the call does not
    give again, and writes nothing."""
    replay_fixture("oauth2_token", "write")
    read = replay_fixture("update_draft", "preview")
    replay_fixture("update_draft", "preview_2")
    draft_id = answer("update_draft", "preview")["id"]
    thread = answer("send_message", "kept")["threadId"]
    assert answer("update_draft", "preview")["message"]["threadId"] == thread
    result = tasks_write.update_draft(DEMO, draft_id, to=[OWN], subject="", body=CHANGED)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.from_ == OWN
    assert preview.thread_id == thread
    assert shown(preview) == [
        ("From", STORED_FROM),
        ("To", OWN),
        ("Subject", KEPT_SUBJECT),
        ("In-Reply-To", ANSWERED),
        ("References", ANSWERED),
    ]
    assert (preview.body_lines, preview.has_html, preview.attachments) == ([CHANGED], False, [])
    assert preview.action == (
        f"replace the message of the draft {draft_id} of account demo with this message, "
        "which keeps the draft's conversation and its subject; nothing is sent"
    )
    assert preview.warnings == [
        'The draft\'s file "keep-note.txt" (text/plain, 44 bytes) is not given again in '
        "attachments, so the update removes it from the draft.",
        "The draft's HTML part is not given again in html, so the update removes it from the "
        "draft.",
    ]
    assert preview.reads == [DRAFTS_GET, GET_PROFILE]
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}", "GET profile"]
    assert httpx.URL(sent_urls(read)[-1]).params.get("format") == "full"
    assert_meta(
        result,
        "gmail.users.drafts.update",
        {"id": draft_id, "to": [OWN], "subject": "", "threadId": thread},
    )


def test_the_confirmed_update_reads_the_draft_s_headers_and_keeps_its_conversation(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, dated: Callable[..., None]
) -> None:
    """The confirmed call reads the draft with ``format=metadata``, 20 units, as a reply's
    confirmed call reads its original (``update_draft/kept``), and sends its thread, its
    In-Reply-To, its References, its subject and its From again (``update_draft/kept_2``;
    https://github.com/xippios/sdk-google-mail/issues/179 for the From): Gmail keeps
    the draft's ``id``, gives its message a new one and keeps that in the conversation.
    ``meta.retrieved_at`` is the time of that read (conventions §4)."""
    replay_fixture("oauth2_token", "write")
    read = replay_fixture("update_draft", "kept")
    write = replay_fixture("update_draft", "kept_2")
    changed = answer("update_draft", "kept_2")
    draft_id = changed["id"]
    thread = answer("send_message", "kept")["threadId"]
    dated("drafts_get", AT)
    result = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject="", body=CHANGED, confirm=True
    )
    draft = result.data
    assert isinstance(draft, Draft)
    assert draft.id == draft_id
    assert draft.message is not None
    assert draft.message.id == changed["message"]["id"]
    assert draft.message.id != answer("update_draft", "kept")["message"]["id"], "a new id"
    assert draft.message.thread_id == thread, "the conversation that the draft answered"
    assert gmail_calls(respx_mock) == [f"GET drafts/{draft_id}", f"PUT drafts/{draft_id}"]
    assert httpx.URL(sent_urls(read)[0]).params.get("format") == "metadata"
    sent = sent_bodies(write)[-1]
    assert sent["message"]["threadId"] == thread
    message = decoded(sent["message"]["raw"])
    assert (message["Subject"], message["In-Reply-To"], message["References"]) == (
        KEPT_SUBJECT,
        ANSWERED,
        ANSWERED,
    )
    assert message["From"] == STORED_FROM, "the draft's sender, which no argument named"
    assert message.get_content_type() == "text/plain", "the call's message, whole"
    assert result.meta.retrieved_at == AT
    assert_meta(
        result,
        "gmail.users.drafts.update",
        {"id": draft_id, "to": [OWN], "subject": "", "threadId": thread},
    )


def test_the_updated_draft_reads_back_in_its_conversation_without_what_it_dropped(
    replay_fixture: ReplayFixture,
) -> None:
    """``get_draft/kept``: the draft that ``update_draft/kept_2`` changed holds the call's
    message alone, its text without the HTML part or the file, under the kept subject and
    headers, in the conversation of the message that it answers."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_draft", "kept")
    changed = answer("update_draft", "kept_2")
    draft = tasks.get_draft(DEMO, changed["id"]).data
    assert isinstance(draft, DecodedDraft)
    assert (draft.id, draft.message.id) == (changed["id"], changed["message"]["id"])
    assert draft.message.thread_id == answer("send_message", "kept")["threadId"]
    headers = {header.name: header.value for header in draft.message.headers}
    assert (headers["Subject"], headers["In-Reply-To"], headers["References"]) == (
        KEPT_SUBJECT,
        ANSWERED,
        ANSWERED,
    )
    assert (draft.message.text or "").strip() == CHANGED
    assert draft.message.attachments == []
    assert answer("get_draft", "kept")["message"]["payload"]["mimeType"] == "text/plain"


@pytest.mark.usefixtures("profile")
def test_an_empty_subject_keeps_the_subject_of_a_draft_that_answers_nothing(
    replay_fixture: ReplayFixture,
) -> None:
    """``get_draft/ok``'s draft answers no message: the update keeps its subject and sends no
    ``threadId``, and Gmail gives the new message a conversation of its own
    (``update_draft/ok``), as it held before."""
    draft_id, _ = stored(replay_fixture)
    result = tasks_write.update_draft(DEMO, draft_id, to=[OWN], subject="", body=BODY)
    preview = result.data
    assert isinstance(preview, ComposePreview)
    assert preview.thread_id is None
    assert shown(preview) == [("From", STORED_FROM), ("To", OWN), ("Subject", f"{MARK} draft")]
    assert preview.action == (
        f"replace the message of the draft {draft_id} of account demo with this message, "
        "which keeps the draft's subject; nothing is sent"
    )
    assert preview.warnings == []


@pytest.mark.usefixtures("profile")
def test_an_update_s_preview_warns_of_each_file_and_the_html_part_that_it_drops(
    respx_mock: respx.MockRouter,
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/119: a file of the draft that the call
    does not give again by its name, and the HTML part where it gives no ``html``, each one
    sentence that names the file as the preview names one; a file given again is no loss.

    NOT RECORDED: ``reply_draft``'s draft, served at its path (conventions §10, kind 4).
    """
    draft = reply_draft(files=(KEPT_FILE, "agenda.txt"))
    serve(respx_mock, draft)
    again = OutgoingAttachment(
        filename=KEPT_FILE, mime_type="text/plain", data=b64url(b"See you!\n")
    )
    preview = tasks_write.update_draft(
        DEMO, draft["id"], to=[OWN], subject="", body=BODY, attachments=[again]
    ).data
    assert isinstance(preview, ComposePreview)
    assert preview.warnings == [
        'The draft\'s file "agenda.txt" (text/plain, 9 bytes) is not given again in '
        "attachments, so the update removes it from the draft.",
        "The draft's HTML part is not given again in html, so the update removes it from the "
        "draft.",
    ]
    assert [file.filename for file in preview.attachments] == [KEPT_FILE], "the new message's"
    whole = tasks_write.update_draft(
        DEMO,
        draft["id"],
        to=[OWN],
        subject="",
        body=BODY,
        html="<p>Marmalade.</p>",
        attachments=[again, again.model_copy(update={"filename": "agenda.txt"})],
    ).data
    assert isinstance(whole, ComposePreview)
    assert whole.warnings == [], "each file and the HTML part given again"
    assert all(call.startswith("GET ") for call in gmail_calls(respx_mock)), "no write"


@pytest.mark.usefixtures("profile")
def test_an_update_warns_of_a_subject_that_stays_empty(respx_mock: respx.MockRouter) -> None:
    """A draft without a subject keeps none: the preview says that the draft is stored without
    one, and still keeps the conversation.

    NOT RECORDED: ``reply_draft``'s draft, served at its path (conventions §10, kind 4).
    """
    draft = reply_draft(subject=None, html=False, files=())
    serve(respx_mock, draft)
    preview = tasks_write.update_draft(DEMO, draft["id"], to=[OWN], subject="", body=BODY).data
    assert isinstance(preview, ComposePreview)
    assert preview.warnings == ["The subject stays empty, so the draft is stored without one."]
    assert "Subject" not in dict(shown(preview))
    assert preview.action == (
        f"replace the message of the draft {draft['id']} of account demo with this message, "
        "which keeps the draft's conversation; nothing is sent"
    )


ANOTHER_SUBJECT = (
    "The subject is not the draft's, and Gmail's threading rule asks the Subject headers of a "
    "conversation to match, so the update may take the draft out of its conversation. This "
    "package holds no recording of what Gmail does then."
)
"""The warning of an update that keeps the draft's conversation under another subject."""


def test_an_update_warns_of_another_subject_in_a_kept_conversation(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The threading rule of ``docs/upstream/discovery.json`` (``Message.threadId``) ends "3.
    The ``Subject`` headers must match." An update that keeps the reply draft's conversation
    (``update_draft/preview``) and gives another subject sends the kept ``threadId``,
    In-Reply-To and References under that subject: the preview says so in its action and
    warns of it, and no recording shows what Gmail does then. The draft's own subject given
    again is no other subject (https://github.com/xippios/sdk-google-mail/pull/144, the
    review's finding 1)."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("update_draft", "preview")
    replay_fixture("update_draft", "preview_2")
    draft_id = answer("update_draft", "preview")["id"]
    note = OutgoingAttachment(
        filename="keep-note.txt",
        mime_type="text/plain",
        data=b64url(b"An invented note for the kept conversation.\n"),
    )

    def update(subject: str) -> ComposePreview:
        """The update that gives the draft's HTML part and file again, under ``subject``."""
        preview = tasks_write.update_draft(
            DEMO,
            draft_id,
            to=[OWN],
            subject=subject,
            body=CHANGED,
            html="<p>Changed.</p>",
            attachments=[note],
        ).data
        assert isinstance(preview, ComposePreview)
        return preview

    other = f"{MARK} another subject"
    preview = update(other)
    assert preview.thread_id == answer("send_message", "kept")["threadId"], "still sent"
    assert shown(preview) == [
        ("From", STORED_FROM),
        ("To", OWN),
        ("Subject", other),
        ("In-Reply-To", ANSWERED),
        ("References", ANSWERED),
    ]
    assert preview.warnings == [ANOTHER_SUBJECT]
    assert preview.action == (
        f"replace the message of the draft {draft_id} of account demo with this message, "
        "which names the draft's conversation under another subject; nothing is sent"
    )
    assert update(KEPT_SUBJECT).warnings == [], "the draft's own subject"
    assert all(call.startswith("GET ") for call in gmail_calls(respx_mock)), "no write"


@pytest.mark.usefixtures("profile")
def test_another_subject_for_a_draft_that_answers_nothing_is_no_risk(
    replay_fixture: ReplayFixture,
) -> None:
    """``get_draft/ok``'s draft answers no message, so the update keeps no conversation that
    another subject could leave."""
    draft_id, _ = stored(replay_fixture)
    preview = tasks_write.update_draft(
        DEMO, draft_id, to=[OWN], subject=f"{MARK} draft changed", body=BODY
    ).data
    assert isinstance(preview, ComposePreview)
    assert (preview.thread_id, preview.warnings) == (None, [])


@pytest.mark.usefixtures("profile")
def test_an_update_s_preview_warns_of_the_cc_and_bcc_recipients_that_it_drops(
    respx_mock: respx.MockRouter,
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/119 names ``cc`` and ``bcc`` beside
    the files and the HTML part: a recipient of the draft's Cc or Bcc that the call gives in
    none of ``to``, ``cc`` and ``bcc``, by its address and without regard to case, is removed,
    and the preview counts them, never naming an address
    (https://github.com/xippios/sdk-google-mail/pull/144, the first review's finding 3). A
    recipient that the call moves to another header stays in the draft and is no loss (the
    second review's finding 1).

    NOT RECORDED: ``reply_draft``'s draft, served at its path (conventions §10, kind 4).
    """
    draft = reply_draft(
        html=False,
        files=(),
        cc="Carol <carol@example.com>, erin@example.com",
        bcc="dave@example.com",
    )
    serve(respx_mock, draft)

    def update(
        to: list[str] | None = None, cc: list[str] | None = None, bcc: list[str] | None = None
    ) -> ComposePreview:
        preview = tasks_write.update_draft(
            DEMO, draft["id"], to=[OWN, *(to or [])], subject="", body=BODY, cc=cc, bcc=bcc
        ).data
        assert isinstance(preview, ComposePreview)
        return preview

    dropped = update()
    assert dropped.warnings == [
        "2 recipients of the draft's Cc are not given again in to, cc or bcc, so the update "
        "removes them from the draft.",
        "1 recipient of the draft's Bcc is not given again in to, cc or bcc, so the update "
        "removes it from the draft.",
    ]
    assert not any("@" in warning for warning in dropped.warnings), "a count, no address"
    one_dropped = (
        "1 recipient of the draft's Cc is not given again in to, cc or bcc, so the update "
        "removes it from the draft."
    )
    assert update(cc=["CAROL@example.com"]).warnings[0] == one_dropped
    moved = update(to=["Carol <carol@example.com>"], cc=["dave@example.com"])
    assert moved.warnings == [one_dropped], "Carol to To and Dave to Cc stay; Erin is dropped"
    again = update(cc=["erin@example.com", "Carol <carol@example.com>"], bcc=["dave@example.com"])
    assert again.warnings == [], "each recipient given again"


@pytest.mark.usefixtures("profile")
def test_an_update_that_names_another_original_answers_that_one(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The draft answers the message of ``create_draft/thread``'s conversation, and the update
    names ``create_draft/reply``'s message: the new message answers that one, its thread, its
    Message-ID and ``Re: `` its subject, and keeps nothing of the draft's conversation.

    NOT RECORDED: ``reply_draft``'s draft, served at its path (conventions §10, kind 4).
    """
    draft = reply_draft(html=False, files=())
    serve(respx_mock, draft)
    replay_fixture("create_draft", "reply")
    original = answer("create_draft", "reply")
    assert original["threadId"] != draft["message"]["threadId"]
    preview = tasks_write.update_draft(
        DEMO,
        draft["id"],
        to=[OWN],
        subject="",
        body=BODY,
        in_reply_to_message_id=original["id"],
    ).data
    assert isinstance(preview, ComposePreview)
    assert preview.thread_id == original["threadId"]
    assert shown(preview) == [
        ("To", OWN),
        ("Subject", f"Re: {MARK} send"),
        ("In-Reply-To", "<1@example.com>"),
        ("References", "<1@example.com>"),
    ]
    assert preview.reads == [DRAFTS_GET, MESSAGES_GET, GET_PROFILE]
    assert preview.action == (
        f"replace the message of the draft {draft['id']} of account demo with this message; "
        "nothing is sent"
    )


def test_the_confirmed_update_that_names_an_original_reads_it_and_not_the_draft(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The original's read is all that the call needs, as for a reply's ``create_draft``.

    NOT RECORDED as such: ``update_draft/ok``, recorded for a message sent without a
    ``threadId``, served for the reply in a test that asserts only what was sent
    (conventions §10, kind 3).
    """
    replay_fixture("oauth2_token", "write")
    replay_fixture("create_draft", "reply")
    write = replay_fixture("update_draft", "ok")
    original = answer("create_draft", "reply")
    draft_id = answer("update_draft", "ok")["id"]
    result = tasks_write.update_draft(
        DEMO,
        draft_id,
        to=[OWN],
        subject="",
        body=BODY,
        in_reply_to_message_id=original["id"],
        confirm=True,
    )
    assert isinstance(result.data, Draft)
    assert gmail_calls(respx_mock) == [f"GET messages/{original['id']}", f"PUT drafts/{draft_id}"]
    sent = sent_bodies(write)[-1]
    assert sent["message"]["threadId"] == original["threadId"]
    message = decoded(sent["message"]["raw"])
    assert (message["Subject"], message["In-Reply-To"]) == (f"Re: {MARK} send", "<1@example.com>")
    assert message["From"] is None, "a reply writes no From unless send_as_email is given"


@pytest.mark.anyio
async def test_update_draft_s_preview_over_mcp_carries_its_warnings(
    replay_fixture: ReplayFixture,
) -> None:
    """``update_draft/preview`` and ``update_draft/preview_2``, through the write server."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("update_draft", "preview")
    replay_fixture("update_draft", "preview_2")
    draft_id = answer("update_draft", "preview")["id"]
    arguments = {"account": DEMO, "id": draft_id, "to": [OWN], "subject": "", "body": CHANGED}
    payload = await mcp_call(write_server, "google_mail_update_draft", arguments)
    assert payload["data"]["performed"] is False
    assert payload["data"]["thread_id"] == answer("send_message", "kept")["threadId"]
    assert len(payload["data"]["warnings"]) == 2, "the file and the HTML part"
