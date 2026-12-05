import contextlib
import os
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Any

import pytest
import respx
from xippios.core import Answer
from xippios.core.testing import ReplayFixture, keep_reserved_tenants

from xippios.google.mail import api
from xippios.google.mail._client import DEMO, TENANTS

# Core's plugin keeps the default run offline and free of real keys (sdk-core ADR-0035),
# runs anyio tests on asyncio and serves the family check in tests/test_family.py; it sets
# each secret variable of _client.ENV_VARS to its placeholder, so none is named here, and
# every RefreshTokenAuth sends the placeholder as every credential of the refresh. What
# stays here is which accounts exist in a test: demo only.
pytest_plugins = ["xippios.core.testing.plugin"]

# Once, when pytest imports this file, before any fixture of any scope: GOOGLE_ACCOUNTS and
# every account's refresh token but demo's go, GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET
# stay, so no test sees another account (conventions §7; sdk-core ADR-0042, decision 1).
keep_reserved_tenants(TENANTS)


@pytest.fixture(autouse=True)
def demo_only(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Only the demo account can exist in a test.

    The process holds no account token but demo's (stripped at import), and
    ``GOOGLE_ACCOUNTS`` is removed again for every test; core's plugin gives an offline
    test the placeholder token. Every cached client is dropped before and after each test,
    so no test is handed a client, or an access token, another test got.
    """
    monkeypatch.delenv(TENANTS.list_var, raising=False)
    TENANTS.reset()
    yield
    TENANTS.reset()


@pytest.fixture
def demo_account() -> str:
    """The one account a live test may reach: ``demo``, and only when it is all there is."""
    names = TENANTS.names()
    assert names == (DEMO,), "live tests run against the demo account and nothing else"
    return DEMO


@pytest.fixture
def profile(replay_fixture: ReplayFixture) -> respx.Route:
    """The read of a composing preview: ``get_profile/ok`` after ``oauth2_token/write``.

    The previews of ``create_draft``, ``update_draft`` and ``send_message`` read the
    account's address as ``get_profile`` does and show it; the route is the profile's.
    """
    replay_fixture("oauth2_token", "write")
    return replay_fixture("get_profile", "ok")


@pytest.fixture
def dated(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """``dated("messages_get", first, second)``: that wrapper's next answers, at those times.

    The payload stays the one the wrapper read from the replayed recording; each time is an
    input of the test, not an answer from Gmail.
    """

    def date(wrapper: str, *times: datetime) -> None:
        read, left = getattr(api, wrapper), iter(times)

        async def answer(*args: Any, **kwargs: Any) -> Answer[Any]:
            return Answer((await read(*args, **kwargs)).payload, next(left))

        monkeypatch.setattr(api, wrapper, answer)

    return date


_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_WRITE_EVENTS = frozenset(
    {
        "os.mkdir",
        "os.rename",
        "os.replace",
        "os.remove",
        "os.rmdir",
        "os.truncate",
        "os.link",
        "os.symlink",
        "shutil.copyfile",
        "tempfile.mkstemp",
        "tempfile.mkdtemp",
    }
)


class _WriteAudit:
    """Every file write the process attempts, in any thread, while ``watching``.

    One audit hook for the session (``sys.addaudithook`` cannot be removed), off unless
    a test watches: ``open`` of a path with a writing mode or flags, and the file-system
    events of ``_WRITE_EVENTS``. Not counted: Python's own bytecode cache
    (``__pycache__``), and an ``open`` whose path is an ``int``, a descriptor already open,
    which reaches no new file: from Python 3.13 on, ``socket.makefile`` wraps an accepted
    connection's descriptor through ``io.open`` and raises that event, as the consent
    tool's loopback listener does for the redirect. Writes through a descriptor opened
    before the watch are outside its reach.
    """

    def __init__(self) -> None:
        self._on = threading.Event()
        self.writes: list[tuple[str, str]] = []

    def __call__(self, event: str, args: tuple[Any, ...]) -> None:
        if not self._on.is_set():
            return
        if event == "open":
            path, mode, flags = (*args, None, None, None)[:3]
            if isinstance(path, int):
                return  # a descriptor already open: socket.makefile on 3.13+, no new file
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
                isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
            )
        elif event in _WRITE_EVENTS:
            path, writing = (args[0] if args else None), True
        else:
            return
        if writing and "__pycache__" not in str(path):
            self.writes.append((event, str(path)))

    @contextlib.contextmanager
    def watching(self) -> Iterator[list[tuple[str, str]]]:
        self.writes = []
        self._on.set()
        try:
            yield self.writes
        finally:
            self._on.clear()


_AUDIT = _WriteAudit()
sys.addaudithook(_AUDIT)


@pytest.fixture
def no_writes() -> Callable[[], AbstractContextManager[list[tuple[str, str]]]]:
    """``with no_writes() as writes:`` collects every file write attempted inside the block."""
    return _AUDIT.watching
