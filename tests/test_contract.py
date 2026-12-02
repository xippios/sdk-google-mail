"""The package contract: what the package ships, declares for its servers and refuses.

Offline, in process: the package's modules, the tool sets of both servers, one refusal
through an in-process client and the token endpoint's refusals through ``respx``.
``mcp.build()`` and ``mcp_write.build()`` are the tool sets a host serves (conventions §8;
sdk-core ADR-0063, decisions 7 and 8), and ``_client.ENV_VARS`` the variables the package
reads, for that host. Core's family check holds the part that every source shares; what
stays here is the package's own.
"""

import importlib.util
import inspect
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import AuthError, EnvVar, Result, ResultMeta, TenantLock, UpstreamError
from xippios.core.mcp import build_server, cap_result
from xippios.core.testing import fixture_path, load_fixture, mcp_call_text

import xippios.google.mail
from xippios.google.mail import mcp, mcp_write, tasks, tasks_write
from xippios.google.mail._auth import TOKEN_URL
from xippios.google.mail._client import DEMO, ENV_VARS, SOURCE, TENANTS
from xippios.google.mail.models import DecodedMessage

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_the_package_ships_no_reference_scaffold() -> None:
    """The package packages no list (``has_reference_data`` is false), so it has no
    ``params`` or ``enums`` module and no ``reference/`` directory."""
    for module in ("params", "enums"):
        assert importlib.util.find_spec(f"xippios.google.mail.{module}") is None, module
    (package,) = xippios.google.mail.__path__
    assert not (Path(package) / "reference").exists()


# The package contract ----------------------------------------------------------------


def test_env_vars_name_the_account_list_the_refresh_tokens_and_the_client_pair() -> None:
    assert (
        EnvVar("GOOGLE_ACCOUNTS", secret=False, required=False),
        EnvVar("GOOGLE_<NAME>_REFRESH_TOKEN", secret=True, required=True),
        EnvVar("GOOGLE_CLIENT_ID", secret=True, required=True),
        EnvVar("GOOGLE_CLIENT_SECRET", secret=True, required=True),
    ) == ENV_VARS
    assert TENANTS.var("work", "REFRESH_TOKEN") == "GOOGLE_WORK_REFRESH_TOKEN", "the pattern"


@pytest.mark.parametrize(
    ("module", "declared"), [(mcp, tasks), (mcp_write, tasks_write)], ids=["mcp", "mcp_write"]
)
def test_each_tasks_module_declares_what_its_server_says(module: Any, declared: Any) -> None:
    """The instructions stand beside the tasks (sdk-core ADR-0063, decision 7), and neither
    server has an option of the package's own."""
    tools = module.build()
    assert tools.instructions == declared.MCP_INSTRUCTIONS
    assert tools.add_options is None, "no option of the package's own"
    assert tools.apply_options is None


def test_the_read_server_is_held_to_loopback_bound_or_not() -> None:
    """The read server reaches every declared mailbox and carries no authentication
    (sdk-core ADR-0025, D-a): core holds it to loopback as it holds the write server."""
    assert mcp.build().loopback_only
    assert mcp.build(TenantLock(TENANTS, DEMO)).loopback_only


@pytest.mark.anyio
async def test_the_write_server_is_the_one_a_host_builds() -> None:
    """Core's family check holds both of ``mcp.py`` alone
    (https://github.com/xippios/sdk-google-mail/issues/74)."""
    assert mcp_write.ENV_VARS is ENV_VARS, "the write server names the client's list"
    served, built = mcp_write.server, build_server(mcp_write.build())
    assert await served.list_tools() == await built.list_tools()


POSITIONAL: dict[str, list[str]] = {
    "list_accounts": [],
    "get_profile": ["account"],
    "list_labels": ["account"],
    "list_messages": ["account"],
    "search_messages": ["account", "q"],
    "get_message": ["account", "id"],
    "get_thread": ["account", "id"],
    "create_draft": ["account"],
    "delete_draft": ["account", "id"],
    "send_message": ["account"],
    "modify_message": ["account", "id"],
    "trash_message": ["account", "id"],
}


def test_only_the_account_and_what_names_the_record_are_positional() -> None:
    """``account``, then upstream's ``id`` of the record or the query of a search; every
    other argument is taken by name alone, a message's ``to``, ``subject`` and ``body``
    among them (sdk-core ADR-0061, decision 5;
    https://github.com/xippios/sdk-usda-esr/issues/60, part 1)."""
    functions = {name: getattr(tasks, name) for name in tasks.__all__}
    functions |= {name: getattr(tasks_write, name) for name in tasks_write.__all__}
    positional = {
        name: [
            parameter.name
            for parameter in inspect.signature(function).parameters.values()
            if parameter.kind is not inspect.Parameter.KEYWORD_ONLY
        ]
        for name, function in functions.items()
    }
    assert positional == POSITIONAL


def test_every_refusal_before_a_request_is_worded_in_one_place() -> None:
    """``_client.refused`` says ``Nothing was sent.`` after the problem (conventions §5), so
    no other module builds an ``InvalidRequestError`` of its own."""
    (package,) = xippios.google.mail.__path__
    building = [
        path.relative_to(package).as_posix()
        for path in sorted(Path(package).rglob("*.py"))
        if "InvalidRequestError(" in path.read_text(encoding="utf-8")
    ]
    assert building == ["_client.py"]


# What a caller is told -----------------------------------------------------------------


@pytest.mark.anyio
async def test_the_search_bound_names_the_tool_of_list_messages() -> None:
    """An error that names another task names that task's MCP tool too (conventions §8)."""
    text = await mcp_call_text(
        mcp.server, "google_mail_search_messages", {"account": DEMO, "q": "x", "max_results": 24}
    )
    assert text.endswith(
        "page through the ids with list_messages (over MCP, the tool "
        "google_mail_list_messages). Nothing was sent."
    )


def test_an_unknown_account_names_the_source_google_mail() -> None:
    """The registry is core's, named after the package's slug, its variables keeping the
    prefix ``GOOGLE``; the error named ``google`` before."""
    with pytest.raises(Exception, match="unknown tenant 'nope'; declared tenants: demo") as info:
        tasks.get_profile("nope")
    assert getattr(info.value, "source", None) == SOURCE


def test_a_thread_cut_whose_first_message_alone_passes_the_cap_names_no_resume() -> None:
    """The note says so and names no offset, where it ended ``resume with start=0``, the
    start the call had just used.

    The message is an input of the test, not an answer from Gmail.
    """
    message = DecodedMessage.model_validate(
        {
            "id": "m1",
            "thread_id": "t",
            "label_ids": [],
            "internal_date": None,
            "size_estimate": None,
            "snippet": None,
            "headers": [],
            "text": "x" * 70_000,
            "html": None,
            "attachments": [],
        }
    )
    meta = ResultMeta(
        source=SOURCE,
        endpoint="gmail.users.threads.get",
        request={"account": DEMO, "id": "t", "start": 0},
        retrieved_at="2026-11-20T00:00:00Z",
    )
    capped = json.loads(
        cap_result(Result(data=[message, message], meta=meta), tasks.MCP_CAPS["get_thread"])
    )
    assert capped["data"] == []
    assert capped["note"] == (
        "showing 0 of 2 rows (cap: 200 rows or 65536 bytes); the row at offset 0 alone exceeds "
        f"the byte cap; {tasks.MCP_CAPS['get_thread'].note}"
    )


@pytest.mark.parametrize(
    ("status", "error", "message"),
    [
        (400, UpstreamError, "400 from POST /token: Bad Request"),
        (403, AuthError, "403 from POST /token: Forbidden"),
        (503, UpstreamError, "503 from POST /token: Service Unavailable"),
    ],
)
def test_a_token_answer_the_package_does_not_know_is_quoted_nowhere(
    respx_mock: respx.MockRouter, status: int, error: type[Exception], message: str
) -> None:
    """Not the two the package knows, HTTP 400 ``invalid_grant`` and HTTP 401
    ``invalid_client``: the status, the request and the reason phrase, and nothing of the
    answer, which a token endpoint may write from the credentials it was sent; the message
    and the body quoted it before.

    NOT RECORDED as such: ``oauth2_token/invalid_client``, the token endpoint's recorded
    refusal of the client, its body and headers as recorded, served in memory at HTTP 400,
    403 and 503, statuses the endpoint was not seen to send it with (conventions §10,
    kind 4).
    """
    refused = load_fixture(fixture_path(FIXTURES, "oauth2_token", "invalid_client")).response
    described = json.loads(refused.body)["error_description"]
    respx_mock.post(TOKEN_URL).mock(
        return_value=httpx.Response(status, headers=refused.headers, content=refused.content)
    )
    with pytest.raises(error) as info:
        tasks.get_profile(DEMO)
    assert str(info.value) == message
    assert described not in str(info.value)
    assert not getattr(info.value, "body", None)
