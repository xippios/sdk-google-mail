"""The listing of a mailbox's send-as addresses, ``list_send_as`` (``users.settings.sendAs.list``).

Its wrapper's answer, its models and their fields against the discovery document's ``SendAs``
and ``SmtpMsa``, and its tool and route; the rows built in memory, for the rules of the
models that a recording of demo's mailbox does not show, are inputs of their tests.
"""

import json
import typing
from pathlib import Path
from typing import Any

import pytest
from xippios.core import Answer

from xippios.google.mail import api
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
