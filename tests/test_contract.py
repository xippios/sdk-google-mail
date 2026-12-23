"""The package contract: what the package ships, declares for its servers and refuses.

Offline, in process: the package's modules, the README's ``## Scope``, the tool sets of both
servers, one refusal through an in-process client and the token endpoint's refusals through
``respx``.
``mcp.build()`` and ``mcp_write.build()`` are the tool sets a host serves (conventions §8;
sdk-core ADR-0063, decisions 7 and 8), and ``_client.ENV_VARS`` the variables the package
reads, for that host. Core's family check holds the part that every source shares; what
stays here is the package's own.
"""

import importlib
import importlib.util
import inspect
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from xippios.core import AuthError, EnvVar, Result, ResultMeta, TenantLock, UpstreamError
from xippios.core.mcp import build_server, cap_result
from xippios.core.testing import fixture_path, load_fixture, mcp_call_text

import xippios.google.mail
from xippios.google.mail import api, mcp, mcp_write, tasks, tasks_write
from xippios.google.mail._auth import TOKEN_URL
from xippios.google.mail._client import DEMO, ENV_VARS, SOURCE, TENANTS
from xippios.google.mail.models import DecodedMessage

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


def test_the_package_ships_no_reference_scaffold() -> None:
    """The package packages no list (``has_reference_data`` is false), so it has no
    ``params`` or ``enums`` module and no ``reference/`` directory."""
    for module in ("params", "enums"):
        assert importlib.util.find_spec(f"xippios.google.mail.{module}") is None, module
    (package,) = xippios.google.mail.__path__
    assert not (Path(package) / "reference").exists()


def method_names(resource: dict[str, Any]) -> Iterator[str]:
    """The id of every method of the discovery document under ``resource``, without the
    ``gmail.users.`` that each starts with."""
    for method in resource.get("methods", {}).values():
        yield method["id"].removeprefix("gmail.users.")
    for inner in resource.get("resources", {}).values():
        yield from method_names(inner)


def test_the_readme_s_scope_names_every_method_of_the_discovery_document() -> None:
    """The first paragraph names the methods that the package wraps, and what follows those that
    it leaves out, each item beside an issue of this repository; the settings that the package
    leaves out, all but ``settings.sendAs.list``, stand there by their count. A capture that
    brings a method, or a wrapper that takes one, changes the section."""
    document = json.loads((ROOT / "docs/upstream/discovery.json").read_text(encoding="utf-8"))
    methods = set(method_names(document))
    wrapped = {
        importlib.import_module(f"xippios.google.mail.api.{name}").ENDPOINT.removeprefix(
            "gmail.users."
        )
        for name in api.__all__
    }
    settings = {name for name in methods if name.startswith("settings.")} - wrapped
    assert "settings.sendAs.list" in wrapped
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "\n## Scope\n" in readme
    scope = readme.split("\n## Scope\n", 1)[1].split("\n## ", 1)[0]
    wraps, rest = scope.strip().split("\n\n", 1)
    span = re.compile(r"`([^`\s]+)`")
    assert f"{len(wrapped)} of the {len(methods)} methods" in " ".join(wraps.split())
    assert methods & set(span.findall(wraps)) == wrapped
    assert methods & set(span.findall(rest)) == methods - wrapped - settings
    assert f"the {len(settings)} other methods under `settings`" in " ".join(rest.split())
    items = [item for block in rest.split("\n\n") for item in re.split(r"(?m)^- ", block)[1:]]
    assert items
    for item in items:
        assert "https://github.com/xippios/sdk-google-mail/issues/" in item, item


def _words(markdown: str) -> str:
    """``markdown``'s words on one line: no quote marker at a line's start, no bold, one space."""
    lines = (re.sub(r"^\s*>\s?", "", line) for line in markdown.splitlines())
    return " ".join(" ".join(lines).replace("**", "").split())


def test_the_readme_quotes_the_quota_page_as_the_snapshot_holds_it() -> None:
    """The README's section on Google's rule on AI agents quotes the quota page in a block,
    which stands word for word in ``docs/upstream/pages/quota.md``, so a refresh that changes
    the page's words fails here until the quote follows them
    (https://github.com/xippios/sdk-google-mail/issues/133)."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    heading = "\n## Google's rule on AI agents\n"
    assert heading in readme
    section = readme.split(heading, 1)[1].split("\n## ", 1)[0]
    assert "(`docs/upstream/pages/quota.md`)" in section
    quote = "\n".join(line for line in section.splitlines() if line.startswith(">"))
    assert _words(quote), "the section quotes the quota page in a block"
    page = (ROOT / "docs/upstream/pages/quota.md").read_text(encoding="utf-8")
    assert _words(quote) in _words(page)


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
    "get_label": ["account", "id"],
    "list_messages": ["account"],
    "search_messages": ["account", "q"],
    "get_message": ["account", "id"],
    "get_thread": ["account", "id"],
    "get_attachment": ["account", "message_id", "id"],
    "list_drafts": ["account"],
    "get_draft": ["account", "id"],
    "list_send_as": ["account"],
    "create_draft": ["account"],
    "update_draft": ["account", "id"],
    "send_draft": ["account", "id"],
    "delete_draft": ["account", "id"],
    "send_message": ["account"],
    "modify_message": ["account", "id"],
    "trash_message": ["account", "id"],
    "untrash_message": ["account", "id"],
    "create_label": ["account"],
    "update_label": ["account", "id"],
    "delete_label": ["account", "id"],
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
    """``_client.refused`` says ``Nothing was sent.`` after the problem (conventions §5), and
    ``_client.refused_after`` what a request of the call sent, so no other module builds an
    ``InvalidRequestError`` of its own."""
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
            "text_from": "text/plain",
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
        (400, UpstreamError, "400 from POST /token: Bad Request (error invalid_client)"),
        (403, AuthError, "403 from POST /token: Forbidden (error invalid_client)"),
        (503, UpstreamError, "503 from POST /token: Service Unavailable (error invalid_client)"),
    ],
)
def test_a_token_answer_the_package_does_not_know_is_quoted_nowhere(
    respx_mock: respx.MockRouter, status: int, error: type[Exception], message: str
) -> None:
    """Not the three the package knows, HTTP 400 ``invalid_grant``, HTTP 401
    ``invalid_client`` and ``deleted_client``: the status, the request, the reason phrase and
    the answer's ``error`` code, and nothing else of the answer, which a token endpoint may
    write from the credentials it was sent; the message and the body quoted it before.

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
