"""The label tasks: ``get_label`` reads, ``create_label``, ``update_label`` and ``delete_label``
write, and the previews of a change and a deletion read the label first.

A preview that changes or deletes a label reads it as ``get_label`` does (``labels.get``), so
a label that does not exist is refused there, before any write (sdk-core ADR-0050, decision
2). The replays are one marked label's recordings: made, read, renamed, deleted and its id read
once more. A test that serves an answer that was not recorded says which and names its kind
(conventions §10).
"""

import importlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import AsyncClient, InvalidRequestError, NotFoundError, Result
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
    Label,
    LabelColor,
    LabelDeleted,
    LabelFields,
    LabelListVisibility,
    LabelPreview,
    LabelType,
    MessageListVisibility,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
MARK = "xippios-live"
LABELS_GET = "gmail.users.labels.get"
COLOR = {"textColor": "#ffffff", "backgroundColor": "#16a766"}
"""A text and a background colour of the palette that ``schemas.LabelColor`` lists."""


def answer(endpoint: str, case: str) -> Any:
    """The recorded answer's JSON."""
    return json.loads(load_fixture(fixture_path(FIXTURES, endpoint, case)).response.body)


def recorded_request(endpoint: str, case: str) -> Any:
    """The recorded request's JSON body."""
    body = load_fixture(fixture_path(FIXTURES, endpoint, case)).request.body
    assert body is not None
    return json.loads(body)


LABEL_ID = str(answer("get_label", "ok")["id"])
"""The id of the label that the recordings made, read, renamed and deleted."""


def assert_meta(result: Result[Any], endpoint: str, request: dict[str, Any]) -> None:
    meta = result.meta
    assert (meta.source, meta.endpoint, meta.tenant) == (SOURCE, endpoint, DEMO)
    assert meta.request == {"account": DEMO, **request}
    assert (meta.published_at, meta.vintage, meta.total) == (None, None, None)


def gmail_calls(respx_mock: respx.MockRouter) -> list[str]:
    """What went to Gmail, by method and path; the token request left out."""
    return [
        f"{call.request.method} {call.request.url.path.removeprefix('/gmail/v1/users/me/')}"
        for call in respx_mock.calls
        if call.request.url.host == "gmail.googleapis.com"
    ]


def stored(replay_fixture: ReplayFixture) -> respx.Route:
    """The route that replays ``get_label/ok``'s ``labels.get`` of ``LABEL_ID``."""
    return replay_fixture("get_label", "ok")


# The read ----------------------------------------------------------------------------


def test_get_label_reads_one_label_with_its_counts_and_colour(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    route = stored(replay_fixture)
    result = tasks.get_label(DEMO, LABEL_ID)
    label = result.data
    assert isinstance(label, Label)
    assert (label.id, label.name, label.type) == (LABEL_ID, f"{MARK} label", LabelType.USER)
    assert (label.messages_total, label.messages_unread) == (0, 0), "a label new and unused"
    assert (label.threads_total, label.threads_unread) == (0, 0)
    assert label.message_list_visibility == MessageListVisibility.SHOW
    assert label.label_list_visibility == LabelListVisibility.LABEL_SHOW
    assert label.color == LabelColor(text_color="#ffffff", background_color="#16a766")
    assert route.call_count == 1
    assert httpx.URL(sent_urls(route)[-1]).params == httpx.QueryParams(), "no parameter"
    assert_meta(result, LABELS_GET, {"id": LABEL_ID})


def test_get_label_sends_the_id_as_one_path_segment(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``get_label/ok``'s answer is served for another id, in a test that
    asserts only what was sent (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "ok")
    route = respx_mock.get(f"{BASE}/labels/a%2Fb").respond(200, json=answer("get_label", "ok"))
    tasks.get_label(DEMO, "a/b")
    assert route.call_count == 1


@pytest.mark.anyio
async def test_get_label_over_mcp(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "ok")
    stored(replay_fixture)
    payload = await mcp_call(
        read_server, "google_mail_get_label", {"account": DEMO, "id": LABEL_ID}
    )
    assert payload["data"]["messages_total"] == 0
    assert payload["data"]["color"] == {"text_color": "#ffffff", "background_color": "#16a766"}


# The previews ------------------------------------------------------------------------


def test_create_label_s_preview_shows_what_it_would_send_and_sends_nothing(
    respx_mock: respx.MockRouter,
) -> None:
    result = tasks_write.create_label(
        DEMO,
        name=f"{MARK} label",
        label_list_visibility=LabelListVisibility.LABEL_SHOW_IF_UNREAD,
        color=LabelColor.model_validate(COLOR),
    )
    preview = result.data
    assert isinstance(preview, LabelPreview)
    assert preview.endpoint == "gmail.users.labels.create"
    assert preview.reads == []
    assert (preview.id, preview.label) == (None, None)
    assert preview.fields == LabelFields(
        name=f"{MARK} label",
        label_list_visibility=LabelListVisibility.LABEL_SHOW_IF_UNREAD,
        color=LabelColor.model_validate(COLOR),
    )
    assert preview.action == f'make the label "{MARK} label" in the mailbox of account demo'
    assert not respx_mock.calls, "nothing sent, not even the token request"
    assert_meta(
        result,
        "gmail.users.labels.create",
        {"name": f"{MARK} label", "labelListVisibility": "labelShowIfUnread", "color": COLOR},
    )


def test_update_label_s_preview_reads_the_label_and_changes_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    stored(replay_fixture)
    result = tasks_write.update_label(DEMO, LABEL_ID, name=f"{MARK} label renamed")
    preview = result.data
    assert isinstance(preview, LabelPreview)
    assert preview.endpoint == "gmail.users.labels.patch"
    assert preview.reads == [LABELS_GET]
    assert preview.id == LABEL_ID
    assert preview.label == Label.model_validate(answer("get_label", "ok")), "as it stands"
    assert preview.fields == LabelFields(name=f"{MARK} label renamed")
    assert preview.action == (
        f'change name of the label "{MARK} label" ({LABEL_ID}) of account demo; the label '
        "keeps every other field"
    )
    assert gmail_calls(respx_mock) == [f"GET labels/{LABEL_ID}"]
    assert_meta(
        result, "gmail.users.labels.patch", {"id": LABEL_ID, "name": f"{MARK} label renamed"}
    )


def test_delete_label_s_preview_reads_the_label_and_deletes_nothing(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    replay_fixture("oauth2_token", "write")
    stored(replay_fixture)
    result = tasks_write.delete_label(DEMO, LABEL_ID)
    preview = result.data
    assert isinstance(preview, LabelPreview)
    assert preview.endpoint == "gmail.users.labels.delete"
    assert preview.reads == [LABELS_GET]
    assert preview.label is not None
    assert (preview.label.name, preview.label.messages_total) == (f"{MARK} label", 0)
    assert preview.fields is None, "a deletion sends no body"
    assert preview.action == (
        f'delete the label "{MARK} label" ({LABEL_ID}) of account demo immediately and '
        "permanently, and remove it from every message and thread that carries it"
    )
    assert gmail_calls(respx_mock) == [f"GET labels/{LABEL_ID}"]
    assert_meta(result, "gmail.users.labels.delete", {"id": LABEL_ID})


@pytest.mark.parametrize(
    "call",
    [
        lambda: tasks.get_label(DEMO, LABEL_ID),
        lambda: tasks_write.update_label(DEMO, LABEL_ID, name=MARK),
        lambda: tasks_write.delete_label(DEMO, LABEL_ID),
    ],
    ids=["get_label", "update_label", "delete_label"],
)
def test_a_label_that_does_not_exist_is_refused_by_gmail_s_404(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, call: Any
) -> None:
    """The preview's one read is refused, and nothing more is sent: no write.

    ``get_label/missing`` read the recorded label's id after its deletion.
    """
    replay_fixture("oauth2_token", "write")
    replay_fixture("get_label", "missing")
    with pytest.raises(NotFoundError) as info:
        call()
    assert info.value.message == (
        f"GET /gmail/v1/users/me/labels/{LABEL_ID} answered HTTP 404 notFound: Requested entity "
        "was not found. No label of this id stands in account demo: a label is named by its id, "
        "not by its name, a system label's in capitals such as INBOX, and the id may belong to "
        "another account; list_labels (over MCP, the tool google_mail_list_labels) lists the "
        "account's labels by id."
    )
    assert gmail_calls(respx_mock) == [f"GET labels/{LABEL_ID}"], "a 404 is not sent again"


@pytest.mark.anyio
async def test_create_label_over_mcp_previews_first(respx_mock: respx.MockRouter) -> None:
    payload = await mcp_call(
        write_server,
        "google_mail_create_label",
        {"account": DEMO, "name": f"{MARK} label", "color": COLOR},
    )
    assert payload["data"]["performed"] is False
    assert payload["data"]["fields"]["color"] == {
        "text_color": "#ffffff",
        "background_color": "#16a766",
    }
    assert not respx_mock.calls


# Refused before any request ----------------------------------------------------------

W: Any = tasks_write
"""The module untyped, so a test can pass what a type checker would refuse."""


@pytest.mark.parametrize(
    ("call", "refusal"),
    [
        (
            lambda confirm: W.create_label(DEMO, name=" ", confirm=confirm),
            "name is the label's display name, e.g. 'Invoices', not ' '",
        ),
        (
            lambda confirm: W.create_label(DEMO, name=None, confirm=confirm),
            "name is the label's display name, e.g. 'Invoices', not None",
        ),
        (
            lambda confirm: W.create_label(
                DEMO, name=MARK, message_list_visibility="visible", confirm=confirm
            ),
            "message_list_visibility is one of show, hide, not 'visible'",
        ),
        (
            lambda confirm: W.update_label(
                DEMO, LABEL_ID, label_list_visibility="show", confirm=confirm
            ),
            "label_list_visibility is one of labelShow, labelShowIfUnread, labelHide, not 'show'",
        ),
        (
            lambda confirm: W.create_label(
                DEMO, name=MARK, color={"backgroundColor": "#16a766"}, confirm=confirm
            ),
            "color takes both textColor and backgroundColor, e.g. "
            "{'textColor': '#ffffff', 'backgroundColor': '#16a766'}",
        ),
        (
            lambda confirm: W.update_label(DEMO, LABEL_ID, color="green", confirm=confirm),
            "color takes both textColor and backgroundColor, e.g. "
            "{'textColor': '#ffffff', 'backgroundColor': '#16a766'}",
        ),
        (
            lambda confirm: W.update_label(DEMO, LABEL_ID, confirm=confirm),
            "name, message_list_visibility, label_list_visibility and color are all omitted; "
            "name one change at least, e.g. name='Invoices paid'",
        ),
    ],
    ids=[
        "blank-name",
        "no-name",
        "message-list-visibility",
        "label-list-visibility",
        "half-a-colour",
        "a-colour-by-name",
        "no-change",
    ],
)
@pytest.mark.parametrize("confirm", [False, True], ids=["preview", "confirmed"])
def test_a_label_s_fields_are_checked_before_any_request(
    respx_mock: respx.MockRouter, call: Any, refusal: str, confirm: bool
) -> None:
    with pytest.raises(InvalidRequestError) as info:
        call(confirm)
    assert info.value.message == f"{refusal}. Nothing was sent."
    assert info.value.source == SOURCE
    assert not respx_mock.calls, "not even the token request"


def test_a_visibility_is_taken_by_its_value_from_python(respx_mock: respx.MockRouter) -> None:
    result = W.create_label(DEMO, name=MARK, message_list_visibility="hide")
    assert isinstance(result.data, LabelPreview)
    assert result.data.fields == LabelFields(
        name=MARK, message_list_visibility=MessageListVisibility.HIDE
    )
    assert result.meta.request == {"account": DEMO, "name": MARK, "messageListVisibility": "hide"}


# Confirmed: the write alone ----------------------------------------------------------


def test_create_label_posts_the_fields_given_and_answers_the_label_made(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail made the label without the two visibilities and answered their defaults."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("create_label", "ok")
    result = tasks_write.create_label(
        DEMO, name=f"{MARK} label", color=LabelColor.model_validate(COLOR), confirm=True
    )
    assert isinstance(result.data, Label)
    assert result.data.id == LABEL_ID
    assert result.data.message_list_visibility == MessageListVisibility.SHOW
    assert result.data.label_list_visibility == LabelListVisibility.LABEL_SHOW
    assert result.data.color == LabelColor.model_validate(COLOR)
    assert sent_bodies(route) == [{"name": f"{MARK} label", "color": COLOR}], "nothing else"
    assert sent_bodies(route) == [recorded_request("create_label", "ok")]
    assert gmail_calls(respx_mock) == ["POST labels"], "no read"
    assert_meta(result, "gmail.users.labels.create", {"name": f"{MARK} label", "color": COLOR})


def test_update_label_patches_only_what_is_given(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail changed the name it was sent and kept the colour and both visibilities."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("update_label", "ok")
    result = tasks_write.update_label(DEMO, LABEL_ID, name=f"{MARK} label renamed", confirm=True)
    assert isinstance(result.data, Label)
    assert result.data.name == f"{MARK} label renamed"
    assert result.data.color == LabelColor.model_validate(COLOR), "kept"
    assert result.data.message_list_visibility == MessageListVisibility.SHOW, "kept"
    assert sent_bodies(route) == [{"name": f"{MARK} label renamed"}], "the name alone"
    assert sent_bodies(route) == [recorded_request("update_label", "ok")]
    assert gmail_calls(respx_mock) == [f"PATCH labels/{LABEL_ID}"], "no read when confirmed"
    assert_meta(
        result, "gmail.users.labels.patch", {"id": LABEL_ID, "name": f"{MARK} label renamed"}
    )


def test_update_label_writes_through_core_s_patch_json(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The change goes through the client's public ``patch_json``, which decodes the answer,
    and the wrapper holds no private reader of core (conventions §6)."""
    replay_fixture("oauth2_token", "write")
    replay_fixture("update_label", "ok")
    sent: list[tuple[str, Any]] = []
    patch_json = AsyncClient.patch_json

    async def spy(self: AsyncClient, path: str, **kwargs: Any) -> Any:
        sent.append((path, kwargs.get("json")))
        return await patch_json(self, path, **kwargs)

    monkeypatch.setattr(AsyncClient, "patch_json", spy)
    result = tasks_write.update_label(DEMO, LABEL_ID, name=f"{MARK} label renamed", confirm=True)
    assert isinstance(result.data, Label)
    assert sent == [(f"labels/{LABEL_ID}", {"name": f"{MARK} label renamed"})]
    wrapper = importlib.import_module("xippios.google.mail.api.labels_patch")
    assert not hasattr(wrapper, "decode_json"), "no private reader of core"


def test_update_label_sends_a_visibility_under_upstream_s_name(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """NOT RECORDED as such: ``update_label/ok``'s answer, recorded for a name alone, is served
    in a test that asserts only what was sent (conventions §10, kind 3)."""
    replay_fixture("oauth2_token", "write")
    route = respx_mock.patch(f"{BASE}/labels/{LABEL_ID}").respond(
        200, json=answer("update_label", "ok")
    )
    W.update_label(DEMO, LABEL_ID, message_list_visibility="hide", confirm=True)
    assert sent_bodies(route) == [{"messageListVisibility": "hide"}]


def test_delete_label_deletes_by_id_and_acknowledges_it(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """Gmail answered the deletion with a 204 and no body (``labels.delete`` has no
    ``response``)."""
    replay_fixture("oauth2_token", "write")
    route = replay_fixture("delete_label", "ok")
    result = tasks_write.delete_label(DEMO, LABEL_ID, confirm=True)
    assert result.data == LabelDeleted(id=LABEL_ID)
    assert route.call_count == 1
    assert gmail_calls(respx_mock) == [f"DELETE labels/{LABEL_ID}"], "no read when confirmed"
    assert_meta(result, "gmail.users.labels.delete", {"id": LABEL_ID})
