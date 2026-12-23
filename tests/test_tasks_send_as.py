"""The listing of a mailbox's send-as addresses, ``list_send_as`` (``users.settings.sendAs.list``).

Its wrapper's answer, its models and their fields against the discovery document's ``SendAs``
and ``SmtpMsa``, its tool and route, and the replays of ``list_send_as/ok``, demo's list of
its primary address and a second one, recorded through the task after the refresh,
``oauth2_token/ok``. Values are read from the fixture, not pinned, so a re-recording breaks no
assertion on content. The rows built in memory, for the rules of the models that the
recording does not show, are inputs of their tests.
"""

import json
import typing
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from xippios.core import Answer
from xippios.core.testing import (
    ReplayFixture,
    assert_time_between,
    fixture_path,
    load_fixture,
    mcp_call,
    sent_urls,
)

from xippios.google.mail import api, tasks
from xippios.google.mail._client import DEMO, SOURCE
from xippios.google.mail.http import router
from xippios.google.mail.mcp import server
from xippios.google.mail.models import (
    ListSendAsResponse,
    SecurityMode,
    SendAs,
    SmtpMsa,
    VerificationStatus,
)

ROOT = Path(__file__).resolve().parents[1]
DISCOVERY = json.loads((ROOT / "docs/upstream/discovery.json").read_text("utf-8"))
SCHEMAS = DISCOVERY["schemas"]
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
ENDPOINT = "gmail.users.settings.sendAs.list"


def recorded_rows() -> list[dict[str, Any]]:
    """The rows of the recorded list, ``list_send_as/ok``, as Gmail sent them."""
    fixture = load_fixture(fixture_path(ROOT / "tests" / "fixtures", "list_send_as", "ok"))
    rows: list[dict[str, Any]] = json.loads(fixture.response.body)["sendAs"]
    return rows


def test_the_wrapper_returns_core_s_answer_of_the_list() -> None:
    """The parsed answer with the time it was retrieved (conventions §4)."""
    returned = typing.get_type_hints(api.settings_send_as_list)["return"]
    assert (typing.get_origin(returned), typing.get_args(returned)) == (
        Answer,
        (ListSendAsResponse,),
    )
    assert api.settings_send_as_list.__module__.endswith(".settings_send_as_list")


def test_a_row_holds_upstream_s_fields_under_their_python_names() -> None:
    """Every field of ``schemas.SendAs`` in snake case, and ``SmtpMsa`` without the two that
    Gmail never fills: "a write-only field ... never populated in responses" (sdk-core
    conventions §3)."""
    send_as = set(SCHEMAS["SendAs"]["properties"])
    assert {field.validation_alias or name for name, field in SendAs.model_fields.items()} == (
        send_as
    )
    assert list(SendAs.model_fields) == [
        "send_as_email",
        "display_name",
        "reply_to_address",
        "is_primary",
        "is_default",
        "verification_status",
        "treat_as_alias",
        "signature",
        "smtp_msa",
    ]
    smtp = SCHEMAS["SmtpMsa"]["properties"]
    for left_out in ("username", "password"):
        assert "never populated in responses" in smtp[left_out]["description"]
    kept = {field.validation_alias or name for name, field in SmtpMsa.model_fields.items()}
    assert kept == set(smtp) - {"username", "password"}
    assert list(SmtpMsa.model_fields) == ["host", "port", "security_mode"]
    (listed,) = SCHEMAS["ListSendAsResponse"]["properties"]
    assert ListSendAsResponse.model_fields["send_as"].validation_alias == listed


def test_a_list_parses_upstream_s_names_and_leaves_out_an_smtp_credential() -> None:
    """The list of a primary and an alias with every field of the schema is an input of the
    test, not an answer from Gmail; ``username`` and ``password`` stand in it as a write sends
    them, so the model's dump shows that they never reach a caller."""
    answer = ListSendAsResponse.model_validate(
        {
            "sendAs": [
                {
                    "sendAsEmail": "demo.inbox@example.net",
                    "displayName": "Demo",
                    "isPrimary": True,
                    "isDefault": True,
                },
                {
                    "sendAsEmail": "alias@example.org",
                    "displayName": "",
                    "replyToAddress": "demo.inbox@example.net",
                    "signature": "<div>Demo</div>",
                    "isDefault": False,
                    "treatAsAlias": True,
                    "verificationStatus": "accepted",
                    "smtpMsa": {
                        "host": "smtp.example.org",
                        "port": 587,
                        "securityMode": "starttls",
                        "username": "alias",
                        "password": "made-up",  # pragma: allowlist secret
                    },
                },
            ]
        }
    )
    primary, alias = answer.send_as
    assert (primary.is_primary, primary.is_default, primary.verification_status) == (
        True,
        True,
        None,
    )
    assert (primary.smtp_msa, primary.signature, primary.treat_as_alias) == (None, None, None)
    assert alias.is_primary is None, "a field the answer leaves out is None"
    assert alias.verification_status is VerificationStatus.ACCEPTED
    assert alias.smtp_msa == SmtpMsa(host="smtp.example.org", port=587, security_mode="starttls")
    assert alias.smtp_msa.security_mode is SecurityMode.STARTTLS
    dumped = alias.model_dump(mode="json")
    assert dumped["smtp_msa"] == {
        "host": "smtp.example.org",
        "port": 587,
        "security_mode": "starttls",
    }
    assert "username" not in json.dumps(dumped)
    assert "password" not in json.dumps(dumped)
    assert dumped["reply_to_address"] == "demo.inbox@example.net"


def test_an_empty_list_has_no_rows() -> None:
    """``{}`` is an input of the test, not an answer from Gmail: the schema's one field, a list,
    is ``[]`` where an answer leaves it out, as the module's rule has it."""
    assert ListSendAsResponse.model_validate({}).send_as == []


@pytest.mark.anyio
async def test_the_read_server_serves_the_list_as_a_tool_of_the_account_alone() -> None:
    """A tool of the read server, read-only, and an HTTP route, as every read task is
    (sdk-core ADR-0001); the write server serves it not."""
    tools = {tool.name: tool for tool in await server.list_tools()}
    tool = tools["google_mail_list_send_as"]
    schema: dict[str, Any] = tool.input_schema
    assert set(schema["properties"]) == {"account"}
    assert schema["required"] == ["account"]
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert len(tool.description or "") < 1000
    routes = {(route.path, *sorted(route.methods)) for route in router.routes}  # type: ignore[attr-defined]
    assert ("/google-mail/list_send_as", "GET") in routes


# The recorded list ---------------------------------------------------------------------


def test_list_send_as_returns_the_recorded_rows(replay_fixture: ReplayFixture) -> None:
    """One row per address under upstream's fields: one primary and one default, as "Every
    Gmail account has" (``schemas.SendAs``), and the placeholders tell the rows apart."""
    token = replay_fixture("oauth2_token", "ok")
    route = replay_fixture("list_send_as", "ok")
    expected = recorded_rows()
    before = datetime.now(UTC)
    result = tasks.list_send_as(DEMO)
    after = datetime.now(UTC)
    rows = result.data
    assert all(isinstance(row, SendAs) for row in rows)
    assert [row.send_as_email for row in rows] == [row["sendAsEmail"] for row in expected]
    assert len({row.send_as_email for row in rows}) == len(rows), "a placeholder each"
    assert [row.is_primary for row in rows] == [row.get("isPrimary") for row in expected]
    assert [row.is_default for row in rows] == [row.get("isDefault") for row in expected]
    assert [row.verification_status for row in rows] == [
        row.get("verificationStatus") for row in expected
    ]
    assert [row.display_name for row in rows] == [row.get("displayName") for row in expected]
    assert [row.signature for row in rows] == [row.get("signature") for row in expected]
    assert sum(1 for row in rows if row.is_primary) == 1
    assert sum(1 for row in rows if row.is_default) == 1
    for row, sent in zip(rows, expected, strict=True):
        relay = sent.get("smtpMsa")
        assert row.smtp_msa == (None if relay is None else SmtpMsa.model_validate(relay))
    meta = result.meta
    assert (meta.source, meta.endpoint, meta.tenant) == (SOURCE, ENDPOINT, DEMO)
    assert meta.request == {"account": DEMO}
    assert (meta.published_at, meta.vintage, meta.total, meta.notes) == (None, None, None, [])
    assert_time_between(meta.retrieved_at, before, after)
    assert sent_urls(route) == [f"{BASE}/settings/sendAs"]
    assert token.call_count == 1


def test_list_send_as_states_when_its_answer_was_retrieved(
    replay_fixture: ReplayFixture, dated: Callable[..., None]
) -> None:
    """The time the wrapper's answer came (conventions §4)."""
    at = datetime(2026, 12, 23, 6, 30, tzinfo=UTC)
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_send_as", "ok")
    dated("settings_send_as_list", at)
    assert tasks.list_send_as(DEMO).meta.retrieved_at == at


@pytest.mark.anyio
async def test_list_send_as_over_mcp(replay_fixture: ReplayFixture) -> None:
    """Each row under the Python names, the relay without a username or a password."""
    replay_fixture("oauth2_token", "ok")
    replay_fixture("list_send_as", "ok")
    payload = await mcp_call(server, "google_mail_list_send_as", {"account": DEMO})
    assert len(payload["data"]) == len(recorded_rows())
    assert "note" not in payload, "the list fits the default cap"
    assert {"send_as_email", "is_primary", "is_default"} <= set(payload["data"][0])
    relays = [row["smtp_msa"] for row in payload["data"] if row["smtp_msa"] is not None]
    assert all(set(relay) == {"host", "port", "security_mode"} for relay in relays)
