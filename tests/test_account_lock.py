"""The package's wiring of core's --account lock: its tasks bound, both entry points.

Core's ``TenantLock``, ``bind_tasks`` and ``main`` bind a server to one account, and core's
``tests/test_tenant_lock.py`` and ``tests/mcp/test_cli.py`` hold the tests of the lock, of
the command and of the loopback rule. What stays here is this package's own: its tasks
bound, the account list on a bound server, ``--account`` with ``check_account`` on both
entry points and the instructions they end with; ``tests/test_contract.py`` holds what
each tool set declares for the loopback rule. Every tool call goes through
``xippios.core.testing.mcp_call_text``, an in-process ``mcp.Client``, so core's argument
check runs as it does for a real client.
"""

import inspect
import json
import sys
import typing
from typing import Any

import pytest
from mcp.server.mcpserver import MCPServer
from xippios.core import TenantLock, bind_tasks
from xippios.core.mcp import build_server
from xippios.core.testing import ReplayFixture, mcp_call, mcp_call_text

from xippios.google.mail import mcp, mcp_write, tasks, tasks_write
from xippios.google.mail._client import DEMO, SOURCE, TENANTS

pytestmark = pytest.mark.anyio

LIST = "google_mail_list_accounts"
SENTENCE = (
    "This server is bound to account demo; every tool acts on that account and takes no account."
)
LOCK = TenantLock(TENANTS, DEMO)


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[MCPServer, str, dict[str, Any]]]:
    """Every server core's ``main`` would have run, with its transport and options."""
    served: list[tuple[MCPServer, str, dict[str, Any]]] = []

    def run(self: MCPServer, transport: str, **options: Any) -> None:
        served.append((self, transport, options))

    monkeypatch.setattr(MCPServer, "run", run)
    return served


def run_as(monkeypatch: pytest.MonkeyPatch, entry_point: str, *argv: str) -> None:
    """Set the command line as the installed entry point's script runs it.

    As the ``entry_point`` fixture of core's ``tests/mcp/test_cli.py`` sets it: core's
    ``main`` names the entry point that runs in its usage line and errors, and an
    installed script runs as ``__main__`` without a module spec, which argparse reads to
    tell it from ``python -m``.
    """
    monkeypatch.setattr(sys, "argv", [f"/opt/venv/bin/{entry_point}", *argv])
    monkeypatch.setattr(sys.modules["__main__"], "__spec__", None)


# The package's tasks, bound ----------------------------------------------------------


@pytest.mark.parametrize("name", [*tasks.__all__, *tasks_write.__all__])
def test_a_bound_task_keeps_its_name_and_drops_account(name: str) -> None:
    """Same ``__name__`` (tool names, ``MCP_CAPS`` keys), no ``account`` anywhere."""
    task = getattr(tasks, name, None) or getattr(tasks_write, name)
    bound = bind_tasks([task], LOCK)[0]
    assert bound.__name__ == task.__name__
    parameters = inspect.signature(bound).parameters
    assert "account" not in parameters
    assert list(parameters) == [p for p in inspect.signature(task).parameters if p != "account"]
    assert "account" not in typing.get_type_hints(bound)
    doc = inspect.getdoc(bound) or ""
    assert doc.splitlines()[0] == (inspect.getdoc(task) or "").splitlines()[0]
    assert "    account:" not in doc
    assert ("Args:" in doc) == bool(parameters), "an Args: block the account line emptied goes"


async def test_a_bound_sync_facade_awaits_its_async_twin(replay_fixture: ReplayFixture) -> None:
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_profile", "ok")
    result = await bind_tasks([tasks.get_profile], LOCK)[0]()
    assert (result.meta.tenant, result.meta.request) == (DEMO, {"account": DEMO})
    assert route.call_count == 1


# Calls on a bound server -------------------------------------------------------------


async def test_the_account_list_shows_the_bound_account_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(TENANTS.list_var, "xa,xb")
    unlocked = json.loads(await mcp_call_text(build_server(mcp.build()), LIST, {}))
    assert unlocked["data"] == ["xa", "xb", DEMO]
    only = json.loads(await mcp_call_text(build_server(mcp.build(LOCK)), LIST, {}))
    assert only["data"] == [DEMO]
    assert only["meta"]["tenant"] is None
    assert only["meta"]["endpoint"] == "list_accounts"
    assert tasks.list_accounts().data == ["xa", "xb", DEMO], "the task itself is unchanged"


async def test_the_bound_read_server_answers_for_the_bound_account_only(
    monkeypatch: pytest.MonkeyPatch, replay_fixture: ReplayFixture
) -> None:
    """A call without ``account`` reads the bound account, with another declared.

    Core's argument check refuses ``account`` on a bound server, as its own tests hold for
    every source.
    """
    monkeypatch.setenv(TENANTS.list_var, "xa")
    monkeypatch.setenv(TENANTS.var("xa", "REFRESH_TOKEN"), "xa-token")
    replay_fixture("oauth2_token", "ok")
    route = replay_fixture("get_profile", "ok")
    server = build_server(mcp.build(LOCK))
    payload = await mcp_call(server, "google_mail_get_profile", {})
    assert (payload["meta"]["tenant"], payload["meta"]["request"]) == (DEMO, {"account": DEMO})
    assert route.call_count == 1


# Startup and the command line --------------------------------------------------------


def test_a_listed_account_without_its_refresh_token_fails_at_startup(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    runs: list[tuple[MCPServer, str, dict[str, Any]]],
) -> None:
    monkeypatch.setenv(TENANTS.list_var, "xa")
    run_as(monkeypatch, "xippios-google-mail-mcp-read", "--account", "xa")
    with pytest.raises(SystemExit) as info:
        mcp.run()
    assert info.value.code == 2
    err = capsys.readouterr().err
    assert (
        "xippios-google-mail-mcp-read: error: GOOGLE_XA_REFRESH_TOKEN is not set; export the "
        "refresh token xippios-google-mail-auth --account xa printed"
    ) in err
    assert runs == []


@pytest.mark.parametrize("module", [mcp, mcp_write], ids=["mcp", "mcp_write"])
def test_both_entry_points_fail_fast_on_an_undeclared_account(
    module: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    runs: list[tuple[MCPServer, str, dict[str, Any]]],
) -> None:
    monkeypatch.setattr("sys.argv", ["entry-point", "--account", "nope"])
    with pytest.raises(SystemExit) as info:
        module.run()
    assert info.value.code == 2
    assert "unknown tenant 'nope'" in capsys.readouterr().err
    assert runs == []


@pytest.mark.parametrize(
    ("module", "declared"), [(mcp, tasks), (mcp_write, tasks_write)], ids=["mcp", "mcp_write"]
)
async def test_both_entry_points_bind_to_the_account(
    module: Any,
    declared: Any,
    monkeypatch: pytest.MonkeyPatch,
    runs: list[tuple[MCPServer, str, dict[str, Any]]],
) -> None:
    monkeypatch.setattr("sys.argv", ["entry-point", "--account", DEMO])
    module.run()
    ((server, transport, _),) = runs
    assert transport == "stdio"
    assert server is not module.server
    assert server.name == module.server.name == f"xippios-{SOURCE}", "core's default name"
    assert server.instructions == f"{declared.MCP_BOUND_INSTRUCTIONS} {SENTENCE}"
    assert "takes account" not in (server.instructions or ""), "no word of an account argument"
    assert "takes account" in (module.server.instructions or ""), "the unbound text keeps it"
    bound = {tool.name: tool for tool in await server.list_tools()}
    unbound = {tool.name: tool for tool in await module.server.list_tools()}
    assert bound.keys() == unbound.keys(), "the same tools, by name"
    for name, tool in bound.items():
        expected = set(unbound[name].input_schema.get("properties", {})) - {"account"}
        assert set(tool.input_schema.get("properties", {})) == expected, name
