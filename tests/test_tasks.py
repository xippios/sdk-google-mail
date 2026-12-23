"""Replay tests on recorded fixtures, at least one per task (conventions §10), and ``classify``.

Every Gmail exchange replays the refresh first: ``oauth2_token/ok`` answers the token
request ``RefreshTokenAuth`` sends ahead of the call, the API fixture the call itself.
The last tests hold the value sets written by hand against the discovery document.
"""

import importlib
import inspect
import json
import pkgutil
import typing
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

import httpx
import pytest
import respx
from xippios.core import AuthError, InvalidRequestError, NotFoundError, RateLimitError
from xippios.core.mcp import tool_name
from xippios.core.testing import (
    Fixture,
    ReplayFixture,
    assert_time_between,
    fixture_path,
    load_fixture,
    mcp_call,
    mcp_call_text,
    response_from_fixture,
    sent_urls,
)

from xippios.google.mail import api, models, tasks
from xippios.google.mail._auth import SCOPE_SETS, TOKEN_URL, RefreshTokenAuth
from xippios.google.mail._client import (
    DAILY_LIMIT_WAIT,
    DEMO,
    RATE_LIMIT_WAIT,
    SOURCE,
    TENANTS,
    classify,
    client_for,
    quota_spent,
    refresh_auth,
)
from xippios.google.mail.api.messages_get import MessageFormat
from xippios.google.mail.api.threads_get import ThreadFormat
from xippios.google.mail.mcp import server
from xippios.google.mail.models import (
    LabelListVisibility,
    LabelType,
    MessageListVisibility,
    Profile,
    SecurityMode,
    VerificationStatus,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TENANT_LIST = "list_accounts"
"""The package's tenant list (core's ``list_task``): no ``account``."""
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
PROFILE_URL = f"{BASE}/profile"


def recorded(endpoint: str, case: str) -> Fixture:
    return load_fixture(fixture_path(FIXTURES, endpoint, case))


# list_accounts -----------------------------------------------------------------------


def test_list_accounts_lists_the_declared_names_only(
    monkeypatch: pytest.MonkeyPatch, respx_mock: respx.MockRouter
) -> None:
    """The registry's names, in declared order, demo last; no value and no request."""
    assert tool_name(SOURCE, tasks.list_accounts) == "google_mail_list_accounts"
    assert list(inspect.signature(tasks.list_accounts).parameters) == []
    assert tasks.list_accounts().data == [DEMO]
    assert TENANTS.source == SOURCE, "the registry names the source"
    assert TENANTS.var("work", "REFRESH_TOKEN") == "GOOGLE_WORK_REFRESH_TOKEN", "the prefix"
    monkeypatch.setenv(TENANTS.list_var, "work,private")
    monkeypatch.setenv(TENANTS.var("work", "REFRESH_TOKEN"), "hidden-work-token")
    result = tasks.list_accounts()
    assert result.data == ["work", "private", DEMO]
    assert (result.meta.source, result.meta.endpoint) == (SOURCE, TENANT_LIST)
    assert (result.meta.tenant, result.meta.request) == (None, {})
    assert "hidden" not in result.model_dump_json()
    assert not respx_mock.calls


def test_list_accounts_has_an_agent_docstring() -> None:
    doc = inspect.getdoc(tasks.list_accounts) or ""
    assert doc.splitlines()[0] == "List the Gmail accounts this server can reach, by name."
    assert "account" in doc


@pytest.mark.anyio
async def test_list_accounts_over_mcp() -> None:
    payload = await mcp_call(server, "google_mail_list_accounts", {})
    assert payload["data"] == [DEMO]
    assert payload["meta"]["tenant"] is None


# get_profile -------------------------------------------------------------------------


def test_get_profile_returns_the_recorded_profile(replay_fixture: ReplayFixture) -> None:
    token = replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_profile", "ok")
    expected = json.loads(recorded("get_profile", "ok").response.body)
    before = datetime.now(UTC)
    result = tasks.get_profile(DEMO)
    after = datetime.now(UTC)
    assert isinstance(result.data, Profile)
    assert result.data.email_address == "user@example.com"
    assert result.data.messages_total == expected["messagesTotal"]
    assert result.data.threads_total == expected["threadsTotal"]
    assert result.data.history_id == expected["historyId"]
    meta = result.meta
    assert (meta.source, meta.endpoint) == (SOURCE, "gmail.users.getProfile")
    assert (meta.tenant, meta.request) == (DEMO, {"account": DEMO})
    assert (meta.published_at, meta.vintage, meta.total) == (None, None, None)
    assert_time_between(meta.retrieved_at, before, after)
    assert sent_urls(route) == [PROFILE_URL]
    assert token.call_count == 1


def test_get_profile_serialises_snake_case(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_profile", "ok")
    data = json.loads(tasks.get_profile(DEMO).model_dump_json())["data"]
    assert sorted(data) == ["email_address", "history_id", "messages_total", "threads_total"]


@pytest.mark.anyio
async def test_get_profile_over_mcp(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_profile", "ok")
    payload = await mcp_call(server, "google_mail_get_profile", {"account": DEMO})
    assert payload["data"]["email_address"] == "user@example.com"
    assert (payload["meta"]["tenant"], payload["meta"]["request"]) == (DEMO, {"account": DEMO})


def test_an_undeclared_account_is_refused_before_any_request(
    respx_mock: respx.MockRouter,
) -> None:
    with pytest.raises(
        InvalidRequestError, match=r"^unknown tenant 'work'; declared tenants: demo"
    ):
        tasks.get_profile("work")
    assert not respx_mock.calls


# classify ----------------------------------------------------------------------------


def test_a_read_s_second_401_names_the_account_and_the_path() -> None:
    """Before any refresh the auth knows no grant: the hint names no ``--scopes``."""
    response = response_from_fixture(recorded("get_profile", "unauthenticated"))
    error = classify(response, auth=refresh_auth(DEMO))
    assert isinstance(error, AuthError)
    assert error.status == 401
    assert error.message == (
        "GET /gmail/v1/users/me/profile answered HTTP 401 authError: Gmail refused account "
        "demo's access token, also after one refresh; if the account's grant was revoked, "
        "re-run xippios-google-mail-auth --account demo and set GOOGLE_DEMO_REFRESH_TOKEN"
    )
    assert "gmail.googleapis.com" not in error.message


@pytest.mark.parametrize(
    ("method", "path"), [("POST", "messages/m1/trash"), ("DELETE", "drafts/r-1")]
)
def test_a_write_s_401_says_that_it_was_refused_and_can_be_sent_again(
    method: str, path: str
) -> None:
    """A write goes out once (conventions §6; sdk-core ADR-0011), so no refresh lies behind its
    401: Gmail refused the token before it acted, and the next call refreshes first."""
    response = documented(401, "authError", "Invalid Credentials", method=method, path=path)
    error = classify(response, auth=granted(" ".join(SCOPE_SETS["write"])))
    assert isinstance(error, AuthError)
    assert error.status == 401
    assert error.message == (
        f"{method} /gmail/v1/users/me/{path} answered HTTP 401 authError: Gmail refused "
        "account demo's access token and did nothing, so the call can be sent again; the next "
        "one refreshes the token first; if the account's grant was revoked, re-run "
        "xippios-google-mail-auth --account demo --scopes write and set "
        "GOOGLE_DEMO_REFRESH_TOKEN"
    )


def granted(scopes: str) -> RefreshTokenAuth:
    """Demo's auth after a refresh whose answer granted ``scopes``.

    The token answer is composed from its table in ``docs/upstream/pages/oauth2-web-server.md``,
    in the shape ``oauth2_token/ok`` was recorded, its access token made up and ``scopes`` its
    ``scope``, the documented scopes space-delimited. Given to ``read_token`` alone, it is an
    input of the test, not an answer from Google's token endpoint.
    """
    auth = refresh_auth(DEMO)
    request = httpx.Request("POST", TOKEN_URL)
    answer = {
        "access_token": "made-up",
        "expires_in": 3599,
        "scope": scopes,
        "token_type": "Bearer",
    }
    auth.read_token(httpx.Response(200, json=answer, request=request))
    return auth


@pytest.mark.parametrize(
    ("scopes", "hint"),
    [
        (" ".join(SCOPE_SETS["read"]), " --scopes read"),
        (" ".join(SCOPE_SETS["write"]), " --scopes write"),
        (" ".join([*SCOPE_SETS["read"], *SCOPE_SETS["write"]]), " --scopes write"),
        ("https://www.googleapis.com/auth/gmail.labels", ""),
    ],
    ids=["read", "write", "both", "another"],
)
def test_the_second_401_names_the_scope_set_the_account_was_granted(scopes: str, hint: str) -> None:
    response = response_from_fixture(recorded("get_profile", "unauthenticated"))
    error = classify(response, auth=granted(scopes))
    assert isinstance(error, AuthError)
    assert error.message.endswith(
        f"re-run xippios-google-mail-auth --account demo{hint} and set GOOGLE_DEMO_REFRESH_TOKEN"
    )


@pytest.mark.anyio
async def test_the_scope_refusal_names_the_grant_and_the_reconsent(
    replay_fixture: ReplayFixture,
) -> None:
    """The recorded shape: a readonly grant refused a modify with 403 ``insufficientPermissions``.

    The recording's two calls, replayed through demo's client: the list for an id, then
    the empty modify; the message names the granted scope the refresh answer reported.
    """
    replay_fixture("oauth2_token", "ok")
    replay_fixture("messages_list", "one")
    refused = replay_fixture("messages_modify", "insufficient_permissions")
    client = client_for(DEMO)
    listed = await api.messages_list(client, max_results=1)
    message_id = listed.payload.messages[0].id
    with pytest.raises(AuthError) as info:
        await client.request("POST", f"messages/{message_id}/modify", json={})
    assert info.value.status == 403
    assert info.value.message == (
        f"POST /gmail/v1/users/me/messages/{message_id}/modify answered HTTP 403 "
        "insufficientPermissions: account demo was granted gmail.readonly; this tool needs "
        "gmail.modify; re-run xippios-google-mail-auth --account demo --scopes write"
    )
    assert refused.call_count == 1, "an AuthError is never retried"


def test_the_scope_refusal_without_an_auth_names_no_account() -> None:
    response = response_from_fixture(recorded("messages_modify", "insufficient_permissions"))
    error = classify(response)
    assert isinstance(error, AuthError)
    assert error.message.endswith(
        "account <name> was granted scopes this process has not seen; this tool needs "
        "gmail.modify; re-run xippios-google-mail-auth --account <name> --scopes write"
    )


def documented(
    status: int, reason: str, message: str, *, method: str = "GET", path: str = "profile"
) -> httpx.Response:
    """An answer shaped as ``docs/upstream/pages/handle-errors.md``'s sample for ``reason``.

    NOT RECORDED: composed from the page, a sample's ``reason``, or a row of its table of
    status codes where it shows no sample (the 429, the 404), in the samples' ``error``
    shape, which the recorded refusals share (conventions §10, kind 2). ``classify`` reads
    the ``reason`` of a 400, 401, 403 or 404 and the ``message`` of a 400, of a 404 and of a
    403 of a reason that it does not word itself, ``quota_spent`` the ``reason`` of a 403.
    """
    body = {
        "error": {
            "code": status,
            "errors": [{"reason": reason, "message": message}],
            "message": message,
        }
    }
    return httpx.Response(status, json=body, request=httpx.Request(method, f"{BASE}/{path}"))


def with_reason(endpoint: str, case: str, reason: str) -> httpx.Response:
    """NOT RECORDED as such: the recorded refusal at its own URL, its first
    ``error.errors[].reason`` replaced in memory by ``reason``, one upstream was not seen to
    send there (conventions §10, kind 4)."""
    fixture = recorded(endpoint, case)
    body = json.loads(fixture.response.body)
    body["error"]["errors"][0]["reason"] = reason
    return httpx.Response(
        fixture.response.status,
        headers=fixture.response.headers,
        json=body,
        request=httpx.Request(fixture.request.method, fixture.request.url),
    )


@pytest.mark.parametrize(
    ("reason", "wait"),
    [
        ("rateLimitExceeded", RATE_LIMIT_WAIT),
        ("userRateLimitExceeded", RATE_LIMIT_WAIT),
        ("dailyLimitExceeded", DAILY_LIMIT_WAIT),
    ],
)
def test_a_spent_limit_is_a_rate_limit_error(reason: str, wait: float) -> None:
    error = classify(documented(403, reason, "Rate Limit Exceeded"), auth=refresh_auth(DEMO))
    assert isinstance(error, RateLimitError)
    assert error.retry_after == wait
    assert error.message.startswith(f"GET /gmail/v1/users/me/profile answered HTTP 403 {reason}")


SORTING = (
    "Sorting is not supported for queries with fullText terms. Results are always in "
    "descending relevance order."
)
"""The ``message`` of the sample for ``badRequest`` in ``docs/upstream/pages/handle-errors.md``."""


def test_a_documented_400_is_an_invalid_request_with_upstream_s_message() -> None:
    """The page: "These errors mean that the request has an error", and "To fix this error,
    check the ``message`` field and adjust your code accordingly"."""
    error = classify(documented(400, "badRequest", SORTING), auth=refresh_auth(DEMO))
    assert isinstance(error, InvalidRequestError)
    assert error.source == SOURCE
    assert error.message == (
        f"GET /gmail/v1/users/me/profile answered HTTP 400 badRequest: {SORTING}"
    )


def test_a_400_of_another_reason_is_an_invalid_request_too() -> None:
    """The page lists causes of a 400 under ``badRequest`` and says that the list "isn't
    exhaustive; other issues can cause a 400 error", so the shape decides, not the reason.

    NOT RECORDED as such: the recorded 403 refusal served at the status 400 (conventions
    §10, kind 4).
    """
    fixture = recorded("messages_modify", "insufficient_permissions")
    request = httpx.Request(fixture.request.method, fixture.request.url)
    error = classify(httpx.Response(400, text=fixture.response.body, request=request))
    assert isinstance(error, InvalidRequestError)
    said = json.loads(fixture.response.body)["error"]["message"]
    assert error.message.endswith(f" answered HTTP 400 insufficientPermissions: {said}")


@pytest.mark.anyio
async def test_a_documented_400_reaches_an_agent_and_is_sent_once(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The tool's text is upstream's message, after one request.

    NOT RECORDED: the page's sample for ``badRequest``, as ``documented`` composes it
    (conventions §10, kind 2).
    """
    replay_fixture("oauth2_token", "ok")
    sample = documented(400, "badRequest", SORTING)
    route = respx_mock.get(PROFILE_URL).respond(400, json=json.loads(sample.content))
    text = await mcp_call_text(server, "google_mail_get_profile", {"account": DEMO})
    assert text == (
        "error: InvalidRequestError: GET /gmail/v1/users/me/profile answered HTTP 400 "
        f"badRequest: {SORTING}"
    )
    assert route.call_count == 1, "a refusal of the request as given is never retried"


def another_400(body: str) -> httpx.Response:
    """NOT RECORDED: a 400 whose ``body`` has no shape upstream documents or was seen to
    send, for core to map (conventions §10, kind 5)."""
    return httpx.Response(400, text=body, request=httpx.Request("GET", PROFILE_URL))


def test_the_domain_policy_is_an_auth_error() -> None:
    sample = documented(403, "domainPolicy", "The domain administrators have disabled Gmail apps.")
    error = classify(sample, auth=refresh_auth(DEMO))
    assert isinstance(error, AuthError)
    assert error.status == 403
    assert "domainPolicy" in error.message


@pytest.mark.parametrize(
    "response",
    [
        documented(429, "rateLimitExceeded", "Too many requests"),
        with_reason("get_profile", "unauthenticated", "required"),
        documented(500, "backendError", "Backend Error"),
        httpx.Response(200, json={}, request=httpx.Request("GET", PROFILE_URL)),
        another_400("<html>Bad Request</html>"),
        another_400("{}"),
        another_400('{"error": {"errors": [{"reason": "badRequest"}], "code": 400}}'),
        another_400('{"error": {"errors": [{"reason": "badRequest"}], "message": " "}}'),
        another_400('{"error": {"message": "Bad Request", "code": 400}}'),
        httpx.Response(404, text="Not Found", request=httpx.Request("GET", f"{BASE}/messages/m1")),
        httpx.Response(403, json={}, request=httpx.Request("GET", f"{BASE}/messages/m1")),
    ],
    ids=[
        "429",
        "401-other",
        "500",
        "200",
        "400-text",
        "400-empty",
        "400-no-message",
        "400-blank-message",
        "400-no-reason",
        "404-text",
        "403-no-reason",
    ],
)
def test_everything_else_is_core_s_mapping(response: httpx.Response) -> None:
    """NOT RECORDED, all eleven: the recorded 401 refusal with a reason ``classify`` does not
    name (kind 4), the page's 429 and 500 (kind 2), and a 200 ``{}``, five 400s, a 404 and a
    403 of no shape upstream sends, without a ``reason`` (conventions §10, kind 5). Each is
    core's to map."""
    assert classify(response, auth=refresh_auth(DEMO)) is None


def test_a_403_of_another_reason_keeps_gmail_s_reason_and_message_whole() -> None:
    """0.4.0 left it to core, whose message cut the answer's JSON at 200 characters."""
    response = with_reason("messages_modify", "insufficient_permissions", "forbidden")
    error = classify(response, auth=refresh_auth(DEMO))
    assert isinstance(error, AuthError)
    assert error.status == 403
    said = json.loads(response.content)["error"]["message"]
    path = httpx.URL(recorded("messages_modify", "insufficient_permissions").request.url).path
    assert error.message == f"POST {path} answered HTTP 403 forbidden: {said}"


NO_RECORD = {
    "message": (
        "No message of this id stands in account demo: the id may belong to another account, "
        "and a draft's id is not the id of its message; list_messages (over MCP, the tool "
        "google_mail_list_messages) lists the account's messages."
    ),
    "thread": (
        "No thread of this id stands in account demo: the id may belong to another account, and "
        "a thread is named by the thread_id that its messages carry; list_messages (over MCP, "
        "the tool google_mail_list_messages) lists them."
    ),
    "draft": (
        "No draft of this id stands in account demo: the id may belong to another account, a "
        "draft's id is not the id of its message, and a draft sent or deleted stands no more; "
        "list_drafts (over MCP, the tool google_mail_list_drafts) lists the account's drafts."
    ),
    "deletion": (
        "No draft of this id stands in account demo: a deletion sent twice meets this, as do an "
        "id of another account and the id of a draft's message; list_drafts (over MCP, the tool "
        "google_mail_list_drafts) lists the account's drafts."
    ),
    "label": (
        "No label of this id stands in account demo: a label is named by its id, not by its "
        "name, a system label's in capitals such as INBOX, and the id may belong to another "
        "account; list_labels (over MCP, the tool google_mail_list_labels) lists the account's "
        "labels by id."
    ),
    "attachment": (
        "No such message or attachment stands in account demo: the message's id may belong to "
        "another account, and an attachment's id is the attachment_id that get_message (over "
        "MCP, the tool google_mail_get_message) lists for its message."
    ),
}
"""What a 404 on a record's path adds after Gmail's words, by the record."""


@pytest.mark.parametrize(
    ("method", "path", "record"),
    [
        ("GET", "messages/m1", "message"),
        ("POST", "messages/m1/modify", "message"),
        ("POST", "messages/m1/trash", "message"),
        ("POST", "messages/m1/untrash", "message"),
        ("GET", "threads/t1", "thread"),
        ("GET", "drafts/r1", "draft"),
        ("PUT", "drafts/r1", "draft"),
        ("POST", "drafts/send", "draft"),
        ("DELETE", "drafts/r1", "deletion"),
        ("GET", "labels/Label_1", "label"),
        ("PATCH", "labels/Label_1", "label"),
        ("DELETE", "labels/Label_1", "label"),
        ("GET", "messages/m1/attachments/a1", "attachment"),
    ],
)
def test_a_404_on_an_id_keeps_gmail_s_words_and_says_what_to_check(
    method: str, path: str, record: str
) -> None:
    """The class stays core's ``NotFoundError``; the message keeps Gmail's ``reason`` and
    ``message`` whole and names the causes that the caller can check, since Gmail's 404 cannot
    tell a record that is gone from an id that never named one."""
    response = documented(404, "notFound", "Not Found", method=method, path=path)
    error = classify(response, auth=refresh_auth(DEMO))
    assert isinstance(error, NotFoundError)
    assert error.source == SOURCE
    assert error.message == (
        f"{method} /gmail/v1/users/me/{path} answered HTTP 404 notFound: Not Found. "
        f"{NO_RECORD[record]}"
    )


@pytest.mark.parametrize("path", ["profile", "messages", "drafts", "labels"])
def test_a_404_on_a_path_that_names_no_record_keeps_gmail_s_words_alone(path: str) -> None:
    error = classify(documented(404, "notFound", "Not Found", path=path), auth=refresh_auth(DEMO))
    assert isinstance(error, NotFoundError)
    assert error.message == f"GET /gmail/v1/users/me/{path} answered HTTP 404 notFound: Not Found"


ATTACHMENT_NAMED = (
    "An attachment is named by its message's id and the attachment_id that get_message (over "
    "MCP, the tool google_mail_get_message) lists for that message."
)
"""What Gmail's 400 on an attachment's path adds after Gmail's words."""
LABEL_NAMED = (
    "A label is named by its id, not by its name, a system label's in capitals such as INBOX, "
    "and list_labels (over MCP, the tool google_mail_list_labels) lists the account's labels "
    "by id."
)
"""What Gmail's 400 ``Invalid label`` of ``messages.list`` adds after Gmail's words."""


@pytest.mark.parametrize(
    ("endpoint", "case", "kind", "check"),
    [
        ("get_message", "missing", NotFoundError, NO_RECORD["message"]),
        ("get_thread", "missing", NotFoundError, NO_RECORD["thread"]),
        ("get_draft", "missing", NotFoundError, NO_RECORD["draft"]),
        ("get_label", "missing", NotFoundError, NO_RECORD["label"]),
        ("get_attachment", "missing", InvalidRequestError, ATTACHMENT_NAMED),
        ("messages_list", "label_lowercase", InvalidRequestError, LABEL_NAMED),
        ("messages_list", "label_name", InvalidRequestError, LABEL_NAMED),
        ("list_messages", "bad_token", InvalidRequestError, None),
    ],
    ids=[
        "message",
        "thread",
        "draft",
        "label",
        "attachment",
        "label-lowercase",
        "label-name",
        "page-token",
    ],
)
def test_a_recorded_refusal_keeps_gmail_s_words_and_says_what_to_check(
    endpoint: str, case: str, kind: type[Exception], check: str | None
) -> None:
    """Each refusal that the package recorded and ``classify`` words, the recorded answer
    itself through ``response_from_fixture`` (conventions §6;
    https://github.com/xippios/sdk-google-mail/issues/153): Gmail's ``reason`` and
    ``message`` whole, then what to check where the path or Gmail's message names it, and
    nothing more for the bad page token, whose 400 names no attachment and no label."""
    fixture = recorded(endpoint, case)
    error = classify(response_from_fixture(fixture), auth=refresh_auth(DEMO))
    said = json.loads(fixture.response.body)["error"]
    path = httpx.URL(fixture.request.url).path
    answered = (
        f"{fixture.request.method} {path} answered HTTP {fixture.response.status} "
        f"{said['errors'][0]['reason']}: {said['message']}"
    )
    assert isinstance(error, kind)
    assert error.source == SOURCE
    assert error.message == (answered if check is None else f"{answered.rstrip('.')}. {check}")


def test_a_404_without_an_auth_names_the_account_in_words() -> None:
    error = classify(documented(404, "notFound", "Not Found.", path="labels/Label_1"))
    assert isinstance(error, NotFoundError)
    assert error.message.startswith(
        "GET /gmail/v1/users/me/labels/Label_1 answered HTTP 404 notFound: Not Found. No label of "
        "this id stands in the account: "
    )


def test_the_quota_policy_reads_the_403_of_a_spent_minute() -> None:
    assert quota_spent(documented(403, "rateLimitExceeded", "x")) == RATE_LIMIT_WAIT
    assert quota_spent(documented(403, "userRateLimitExceeded", "x")) == RATE_LIMIT_WAIT
    assert quota_spent(documented(403, "dailyLimitExceeded", "x")) is None
    assert quota_spent(response_from_fixture(recorded("get_profile", "ok"))) is None
    refusal = response_from_fixture(recorded("messages_modify", "insufficient_permissions"))
    assert quota_spent(refusal) is None


@pytest.mark.rate_limited
def test_a_spent_minute_holds_the_account_s_next_call_back(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    """The account's QuotaPolicy: after a 403 rate limit nothing is sent for 60 s.

    The wait is over the 30 s that core's policy waits out, so the next call is refused at
    once without sending (sdk-core ADR-0037).

    NOT RECORDED: the page's sample for ``userRateLimitExceeded``, as ``documented``
    composes it (conventions §10, kind 2).
    """
    replay_fixture("oauth2_token", "ok")
    sample = documented(403, "userRateLimitExceeded", "User Rate Limit Exceeded")
    route = respx_mock.get(PROFILE_URL).respond(403, json=json.loads(sample.content))
    with pytest.raises(RateLimitError) as first:
        tasks.get_profile(DEMO)
    assert first.value.retry_after == RATE_LIMIT_WAIT
    with pytest.raises(RateLimitError, match="nothing was sent") as second:
        tasks.get_profile(DEMO)
    assert second.value.retry_after is not None
    assert route.call_count == 1


def _shapes(value: Any) -> Any:
    """For a failure message: a JSON value with every string replaced by its length."""
    if isinstance(value, dict):
        return {key: _shapes(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_shapes(item) for item in value]
    return len(value) if isinstance(value, str) else value


def test_the_recorded_refusal_is_f19_s_shape() -> None:
    """403, ``insufficientPermissions``, ``PERMISSION_DENIED``, the challenge naming the scopes."""
    fixture = recorded("messages_modify", "insufficient_permissions")
    error = json.loads(fixture.response.body)["error"]
    assert fixture.response.status == 403, _shapes(error)
    assert error["status"] == "PERMISSION_DENIED"
    assert [item["reason"] for item in error["errors"]] == ["insufficientPermissions"]
    challenge = dict(fixture.response.headers)["www-authenticate"]
    assert 'error="insufficient_scope"' in challenge
    assert "https://www.googleapis.com/auth/gmail.modify" in challenge


# The value sets written by hand, held against the snapshot -----------------------------

DISCOVERY = json.loads(
    (Path(__file__).resolve().parents[1] / "docs/upstream/discovery.json").read_text("utf-8")
)
LABEL = DISCOVERY["schemas"]["Label"]["properties"]
SEND_AS = DISCOVERY["schemas"]["SendAs"]["properties"]
SMTP_MSA = DISCOVERY["schemas"]["SmtpMsa"]["properties"]
USERS = DISCOVERY["resources"]["users"]["resources"]
VALUE_SETS: dict[str, tuple[list[str], dict[str, Any], set[str]]] = {
    "LabelType": ([*LabelType], LABEL["type"], set()),
    "LabelListVisibility": ([*LabelListVisibility], LABEL["labelListVisibility"], set()),
    "MessageListVisibility": ([*MessageListVisibility], LABEL["messageListVisibility"], set()),
    "VerificationStatus": ([*VerificationStatus], SEND_AS["verificationStatus"], set()),
    "SecurityMode": ([*SecurityMode], SMTP_MSA["securityMode"], set()),
    # raw is left out: no task reads a message as its RFC 2822 text
    # (https://github.com/xippios/sdk-google-mail/issues/27).
    "MessageFormat": (
        [*typing.get_args(MessageFormat)],
        USERS["messages"]["methods"]["get"]["parameters"]["format"],
        {"raw"},
    ),
    "ThreadFormat": (
        [*typing.get_args(ThreadFormat)],
        USERS["threads"]["methods"]["get"]["parameters"]["format"],
        set(),
    ),
}
"""Each value set written by hand: its values, upstream's property or parameter in
``docs/upstream/discovery.json``, and upstream's values that the package leaves out."""


@pytest.mark.parametrize(
    ("values", "documented_as", "left_out"), VALUE_SETS.values(), ids=VALUE_SETS
)
def test_a_value_set_written_by_hand_is_upstream_s(
    values: list[str], documented_as: dict[str, Any], left_out: set[str]
) -> None:
    """In upstream's order, so that a refresh of the snapshot that adds, drops or renames a
    value fails here (sdk-core ADR-0061, decision 12)."""
    assert left_out <= set(documented_as["enum"]), "a value left out is one of upstream's"
    assert values == [value for value in documented_as["enum"] if value not in left_out]


def test_every_value_set_written_by_hand_is_held() -> None:
    """The enumerations of ``models.py`` and the ``Literal`` types of the wrappers' modules."""
    enumerations = {
        name
        for name, value in vars(models).items()
        if isinstance(value, type) and issubclass(value, StrEnum) and value is not StrEnum
    }
    literals = {
        name
        for module in pkgutil.iter_modules(api.__path__, f"{api.__name__}.")
        for name, value in vars(importlib.import_module(module.name)).items()
        if typing.get_origin(value) is Literal
    }
    assert enumerations | literals == set(VALUE_SETS)
