"""RefreshTokenAuth (sdk-core ADR-0025, D-b): the refresh, the 401 retry, the refusals, no disk.

The recorded exchanges are the refresh (``oauth2_token/ok``), the token endpoint's
``invalid_grant`` and ``invalid_client``, the profile and its 401 to a garbage bearer
(``get_profile/unauthenticated``). The token endpoint's other answers are built, and the test
or the helper that builds one says so (conventions §10): the refusals that ``token_refusal``
composes from the documented codes, ``deleted_client`` at a 4xx and at a 5xx and
``invalid_request`` (kind 2), the refresh's answer changed in memory in two tests (kind 4)
and an ``error`` field of no documented shape (kind 5). Offline, core's plugin sets the
secret variables of ``_client.ENV_VARS`` to its placeholder and pins
``RenewingBearerAuth.credential``, so the refresh sends the placeholder
(``placeholder_api_key``).
"""

import json
import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from urllib.parse import parse_qsl

import httpx
import pytest
import respx
from xippios.core import AsyncClient, AuthError, ConfigError, UpstreamError, ValidationError
from xippios.core.testing import (
    Fixture,
    ReplayFixture,
    fixture_path,
    load_fixture,
    response_from_fixture,
)

from xippios.google.mail import api, tasks
from xippios.google.mail._auth import (
    CLIENT_ID_ENV,
    CLIENT_SECRET_ENV,
    SCOPE_SETS,
    TOKEN_URL,
    RefreshTokenAuth,
)
from xippios.google.mail._client import DEMO, SOURCE, TENANTS, account_config

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
SCOPE_SETS_NAMED = (
    "--scopes write for an account that the write tools serve, or --scopes read for one that "
    "only reads"
)
"""The consent tool asks for ``--scopes read`` by default, so every message that names its
re-run names the write set for an account that writes, as the scope refusal of a write does."""
REVOKED = (
    "account demo: refresh token revoked or expired; re-run xippios-google-mail-auth "
    f"--account demo {SCOPE_SETS_NAMED}, and set GOOGLE_DEMO_REFRESH_TOKEN"
)


def recorded(endpoint: str, case: str) -> Fixture:
    return load_fixture(fixture_path(FIXTURES, endpoint, case))


class Clock:
    """Monotonic seconds a test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def demo_client(clock: Clock | None = None) -> tuple[AsyncClient, RefreshTokenAuth]:
    """Demo's client as ``client_for`` builds it, on an auth the test holds."""
    var = TENANTS.var(DEMO, "REFRESH_TOKEN")
    auth = (
        RefreshTokenAuth(var, account=DEMO, source=SOURCE)
        if clock is None
        else RefreshTokenAuth(var, account=DEMO, source=SOURCE, clock=clock)
    )
    return AsyncClient(account_config(auth), auth=auth), auth


def test_one_refresh_serves_every_call_within_the_expiry(replay_fixture: ReplayFixture) -> None:
    token = replay_fixture("oauth2_token", "ok")
    profile = replay_fixture("get_profile", "ok")
    tasks.get_profile(DEMO)
    tasks.get_profile(DEMO)
    assert (token.call_count, profile.call_count) == (1, 2)


def test_the_refresh_sends_the_documented_form_and_the_bearer_the_access_token(
    replay_fixture: ReplayFixture, placeholder_api_key: str
) -> None:
    """``oauth2-web-server.md``'s refresh: four form fields; then the access token as bearer."""
    token = replay_fixture("oauth2_token", "ok")
    profile = replay_fixture("get_profile", "ok")
    tasks.get_profile(DEMO)
    form = dict(parse_qsl(token.calls.last.request.content.decode()))
    assert sorted(form) == ["client_id", "client_secret", "grant_type", "refresh_token"]
    assert form["grant_type"] == "refresh_token"
    assert form["refresh_token"] == placeholder_api_key, "the key is the refresh token"
    assert form["client_id"] == form["client_secret"] == placeholder_api_key
    sent = profile.calls.last.request.headers["authorization"]
    assert sent == "Bearer REDACTED", "the recorded access token, never the refresh token"


@pytest.mark.anyio
async def test_a_token_is_renewed_within_the_margin_of_its_expiry(
    replay_fixture: ReplayFixture,
) -> None:
    token = replay_fixture("oauth2_token", "ok")
    replay_fixture("get_profile", "ok")
    expires_in = json.loads(recorded("oauth2_token", "ok").response.body)["expires_in"]
    clock = Clock()
    client, auth = demo_client(clock)
    await api.get_profile(client)
    clock.now += expires_in - auth.margin - 1
    await api.get_profile(client)
    assert token.call_count == 1, "outside the margin the token is reused"
    clock.now += 2
    await api.get_profile(client)
    assert token.call_count == 2, "within 60 s of its expiry it is refreshed"
    await client.aclose()


@pytest.mark.anyio
async def test_the_answer_s_granted_scopes_and_refresh_lifetime_are_kept(
    replay_fixture: ReplayFixture,
) -> None:
    replay_fixture("oauth2_token", "ok")
    replay_fixture("get_profile", "ok")
    client, auth = demo_client()
    assert (auth.granted_scopes, auth.refresh_token_expires_in) == (None, None)
    await api.get_profile(client)
    recorded_answer = json.loads(recorded("oauth2_token", "ok").response.body)
    assert auth.granted_scopes == frozenset(SCOPE_SETS["read"])
    assert auth.refresh_token_expires_in == recorded_answer["refresh_token_expires_in"]
    auth.reset()
    assert auth.granted_scopes == frozenset(SCOPE_SETS["read"]), "reset forgets the token only"
    await client.aclose()


def test_a_read_s_401_refreshes_once_and_sends_it_again(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    token = replay_fixture("oauth2_token", "ok")
    profile = respx_mock.get(PROFILE_URL)
    profile.side_effect = [
        response_from_fixture(recorded("get_profile", "unauthenticated")),
        response_from_fixture(recorded("get_profile", "ok")),
    ]
    result = tasks.get_profile(DEMO)
    assert result.data.email_address == "user@example.com"
    assert (token.call_count, profile.call_count) == (2, 2)


def test_a_read_s_second_401_is_an_auth_error(
    replay_fixture: ReplayFixture, respx_mock: respx.MockRouter
) -> None:
    token = replay_fixture("oauth2_token", "ok")
    profile = replay_fixture("get_profile", "unauthenticated")
    with pytest.raises(AuthError) as info:
        tasks.get_profile(DEMO)
    assert info.value.status == 401
    assert info.value.message == (
        "GET /gmail/v1/users/me/profile answered HTTP 401 authError: Gmail refused account "
        "demo's access token, also after one refresh; if the account's grant was revoked, "
        "re-run xippios-google-mail-auth --account demo --scopes read and set "
        "GOOGLE_DEMO_REFRESH_TOKEN"
    ), "the refresh granted gmail.readonly, the read set"
    assert (token.call_count, profile.call_count) == (2, 2), "one refresh, one resend, no more"


def test_invalid_grant_is_the_reconsent_error_and_never_retried(
    replay_fixture: ReplayFixture,
) -> None:
    token = replay_fixture("oauth2_token", "invalid_grant")
    profile = replay_fixture("get_profile", "ok")
    with pytest.raises(AuthError) as info:
        tasks.get_profile(DEMO)
    assert info.value.message == REVOKED
    assert info.value.status == 400
    assert (token.call_count, profile.call_count) == (1, 0), "no retry, no Gmail request"


def test_invalid_client_is_a_config_error_naming_the_client_variables(
    replay_fixture: ReplayFixture,
) -> None:
    token = replay_fixture("oauth2_token", "invalid_client")
    profile = replay_fixture("get_profile", "ok")
    with pytest.raises(ConfigError) as info:
        tasks.get_profile(DEMO)
    assert CLIENT_ID_ENV in info.value.message
    assert CLIENT_SECRET_ENV in info.value.message
    assert "invalid_client" in info.value.message
    assert (token.call_count, profile.call_count) == (1, 0)


DELETED = "The OAuth client being used to make the request has been deleted."
"""The first sentence under ``deleted_client`` in ``docs/upstream/pages/oauth2-web-server.md``."""


def token_refusal(status: int, code: str, description: str) -> httpx.Response:
    """A refusal of the token endpoint in the shape of ``oauth2_token/invalid_client``.

    NOT RECORDED: composed from the codes that ``docs/upstream/pages/oauth2-web-server.md``
    documents, ``deleted_client`` and ``invalid_request``, at a status that the page does not
    give, in the recorded shape of an ``error`` and an ``error_description`` (conventions §10,
    kind 2).
    """
    return httpx.Response(status, json={"error": code, "error_description": description})


@pytest.mark.parametrize("status", [400, 401])
def test_a_deleted_client_is_a_config_error_with_the_way_to_restore_it(
    respx_mock: respx.MockRouter, replay_fixture: ReplayFixture, status: int
) -> None:
    """The operator mends it in the configuration, as ``invalid_client``: the message names the
    code, Google's restore within 30 days, both variables and each account's consent with its
    scope set. Google gives the code no status, and 0.4.0 raised core's error for the status,
    ``AuthError`` ``401 from POST /token: Unauthorized`` at a 401 and ``UpstreamError`` ``400
    from POST /token: Bad Request`` at a 400."""
    token = respx_mock.post(TOKEN_URL).mock(
        return_value=token_refusal(status, "deleted_client", DELETED)
    )
    profile = replay_fixture("get_profile", "ok")
    with pytest.raises(ConfigError) as info:
        tasks.get_profile(DEMO)
    assert info.value.message == (
        f"the token endpoint refused the OAuth client (HTTP {status} deleted_client from POST "
        "/token): the client that GOOGLE_CLIENT_ID names was deleted, by hand or as unused, and "
        "can be restored within 30 days of its deletion "
        "(https://support.google.com/cloud/answer/15549257); else set GOOGLE_CLIENT_ID and "
        "GOOGLE_CLIENT_SECRET to a new Desktop-app client and, for each account, re-run "
        "xippios-google-mail-auth --account <name> --scopes write for an account that the write "
        "tools serve, or --scopes read for one that only reads, and set "
        "GOOGLE_<NAME>_REFRESH_TOKEN"
    )
    assert SCOPE_SETS_NAMED in info.value.message, "the scope sets in the lapsed grant's words"
    assert DELETED not in info.value.message, "nothing of the answer but its code"
    assert (token.call_count, profile.call_count) == (1, 0), "no retry, no Gmail request"


def test_a_deleted_client_at_a_5xx_is_core_s_error_for_the_status_with_its_code(
    respx_mock: respx.MockRouter, replay_fixture: ReplayFixture
) -> None:
    """https://github.com/xippios/sdk-google-mail/issues/172: the ``ConfigError`` above holds at
    a 4xx alone, as ``token_refused`` bounds it, since a 5xx says the endpoint failed and not
    that the configuration is wrong; there the error is core's for the status with the code, as
    another code's is."""
    token = respx_mock.post(TOKEN_URL).mock(
        return_value=token_refusal(500, "deleted_client", DELETED)
    )
    profile = replay_fixture("get_profile", "ok")
    with pytest.raises(UpstreamError) as info:
        tasks.get_profile(DEMO)
    assert str(info.value) == "500 from POST /token: Internal Server Error (error deleted_client)"
    assert info.value.body == ""
    assert (token.call_count, profile.call_count) == (1, 0), "no retry, no Gmail request"


def test_another_refusal_of_the_token_endpoint_carries_its_code(
    respx_mock: respx.MockRouter, replay_fixture: ReplayFixture
) -> None:
    respx_mock.post(TOKEN_URL).mock(
        return_value=token_refusal(400, "invalid_request", "Missing required parameter")
    )
    replay_fixture("get_profile", "ok")
    with pytest.raises(UpstreamError) as info:
        tasks.get_profile(DEMO)
    assert str(info.value) == "400 from POST /token: Bad Request (error invalid_request)"
    assert info.value.body == ""


@pytest.mark.parametrize("code", ["ya29.not-a-code", "Invalid Request", "", "x" * 65])
def test_an_error_field_of_another_shape_is_not_shown(
    respx_mock: respx.MockRouter, replay_fixture: ReplayFixture, code: str
) -> None:
    """The answer may echo what it was sent, so only a code's shape is shown.

    NOT RECORDED: an ``error`` field of no shape the token endpoint documents (conventions
    §10, kind 5).
    """
    respx_mock.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": code}))
    replay_fixture("get_profile", "ok")
    with pytest.raises(UpstreamError) as info:
        tasks.get_profile(DEMO)
    assert str(info.value) == "400 from POST /token: Bad Request"


@pytest.mark.parametrize("variable", [CLIENT_ID_ENV, CLIENT_SECRET_ENV])
def test_an_unset_client_variable_sends_nothing(
    replay_fixture: ReplayFixture, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    token = replay_fixture("oauth2_token", "ok")
    profile = replay_fixture("get_profile", "ok")
    monkeypatch.delenv(variable)
    with pytest.raises(ConfigError, match=f"^{variable} is not set; export"):
        tasks.get_profile(DEMO)
    assert (token.call_count, profile.call_count) == (0, 0)


def test_an_answer_that_is_not_the_documented_one_is_not_quoted(
    respx_mock: respx.MockRouter,
) -> None:
    """A 200 that is not the documented answer: refused, nothing of it in the message.

    NOT RECORDED as such: ``oauth2_token/ok``'s 200 with its ``expires_in`` replaced in
    memory by text, a form the token endpoint was not seen to send (conventions §10, kind 4).
    """
    fixture = recorded("oauth2_token", "ok")
    body = json.loads(fixture.response.body) | {"expires_in": "a-value-never-shown"}
    respx_mock.post(TOKEN_URL).respond(200, headers=fixture.response.headers, json=body)
    with pytest.raises(ValidationError) as info:
        tasks.get_profile(DEMO)
    assert "a-value-never-shown" not in str(info.value)
    assert info.value.message.startswith("POST /token answered HTTP 200, but not the documented")


def _chain(error: BaseException) -> list[BaseException]:
    """``error`` and every exception behind it, its cause and its context, each once."""
    seen: list[BaseException] = []
    pending: list[BaseException | None] = [error]
    while pending:
        item = pending.pop()
        if item is None or any(item is known for known in seen):
            continue
        seen.append(item)
        pending += [item.__cause__, item.__context__]
    return seen


def test_a_malformed_token_answer_leaves_no_part_of_it_behind_the_error(
    respx_mock: respx.MockRouter,
) -> None:
    """Neither the error, its ``args``, its ``repr``, its cause nor its context holds the
    answer: pydantic's own error, which quotes it, is not kept as the context
    (https://github.com/xippios/sdk-google-mail/issues/61).

    NOT RECORDED as such: ``oauth2_token/ok``'s 200 with a made-up access token in a list,
    which fails the model at the token, a form the token endpoint was not seen to send
    (conventions §10, kind 4).
    """
    token = "ya29.made-up-token-never-shown"  # pragma: allowlist secret
    fixture = recorded("oauth2_token", "ok")
    body = json.loads(fixture.response.body) | {"access_token": [token]}
    respx_mock.post(TOKEN_URL).respond(200, headers=fixture.response.headers, json=body)
    with pytest.raises(ValidationError) as info:
        tasks.get_profile(DEMO)
    chain = _chain(info.value)
    assert [type(error) for error in chain] == [ValidationError], "no cause and no context"
    for error in chain:
        shown = [str(error), repr(error), *(str(arg) for arg in error.args)]
        assert not [text for text in shown if token in text]


def _files(root: Path) -> set[Path]:
    """Every file under ``root``, but caches, the virtual environment and git's own."""
    skipped = {".git", ".venv", ".mypy_cache", ".ruff_cache", ".pytest_cache", "__pycache__"}
    found: set[Path] = set()
    for directory, names, files in os.walk(root):
        names[:] = [name for name in names if name not in skipped]
        found.update(Path(directory) / name for name in files)
    return found


def test_nothing_is_written_to_disk(
    replay_fixture: ReplayFixture,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    no_writes: Callable[[], AbstractContextManager[list[tuple[str, str]]]],
) -> None:
    """A refresh, its reuse and a 401's renewal attempt no file write anywhere.

    An audit hook watches every ``open`` of a path for writing and every file-system
    change of the process, in every thread, the sync facade's loop among them; a
    descriptor already open (an ``open`` of an ``int``, which a socket's file raises on
    3.13+) is outside its reach. A first call outside the watch loads what the calls
    import. HOME, the cwd and the repository are listed too.
    """
    home, cwd = tmp_path / "home", tmp_path / "cwd"
    home.mkdir()
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    before = _files(ROOT)
    token = replay_fixture("oauth2_token", "ok")
    profile = respx_mock.get(PROFILE_URL)
    profile.side_effect = [
        response_from_fixture(recorded("get_profile", case))
        for case in ("ok", "ok", "ok", "unauthenticated", "ok")
    ]
    tasks.get_profile(DEMO)  # outside the watch: the first imports
    TENANTS.reset()
    with no_writes() as writes:
        tasks.get_profile(DEMO)  # a refresh
        tasks.get_profile(DEMO)  # its reuse
        tasks.get_profile(DEMO)  # a 401, renewed and sent again
    assert writes == []
    assert (token.call_count, profile.call_count) == (3, 5)
    assert list(home.iterdir()) == []
    assert list(cwd.iterdir()) == []
    assert _files(ROOT) == before


def test_the_write_audit_sees_a_write(
    tmp_path: Path, no_writes: Callable[[], AbstractContextManager[list[tuple[str, str]]]]
) -> None:
    """The watch reports an ``open`` of a path for writing and a ``mkdir``, not a descriptor.

    A descriptor already open, wrapped for writing (``os.fdopen``, as ``socket.makefile``
    does from Python 3.13 on), raises an ``open`` event of an ``int`` on every version:
    it reaches no new file and is not counted.
    """
    reading, writing = os.pipe()
    with no_writes() as writes:
        (tmp_path / "made").mkdir()
        (tmp_path / "made" / "file").write_text("x")
        with os.fdopen(writing, "wb") as pipe:
            pipe.write(b"x")
    os.close(reading)
    assert [event for event, _ in writes] == ["os.mkdir", "open"]
    assert all(path.startswith(str(tmp_path)) for _, path in writes)
