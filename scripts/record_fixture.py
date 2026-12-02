"""Record one exchange, or every exchange a task makes, of the demo account (``/record-fixture``).

Run from the repository root with demo's refresh token and the OAuth client pair
(``GOOGLE_DEMO_REFRESH_TOKEN``, ``GOOGLE_CLIENT_ID``, ``GOOGLE_CLIENT_SECRET``) in the
environment, which reach a process only through direnv, from an ``.envrc`` no commit holds.
With ``R`` for ``direnv exec . uv run scripts/record_fixture.py``::

    R oauth2_token ok
    R oauth2_token invalid_grant --garbage-token
    R oauth2_token invalid_client --garbage-client
    R get_profile ok
    R get_profile unauthenticated --garbage-bearer
    R messages_list one maxResults=1
    R messages_modify insufficient_permissions id=<a message id>
    R list_labels ok
    R list_messages ok max_results=2
    R list_messages query q=newer_than:1y
    R list_messages label label_ids=INBOX
    R search_messages ok q=newer_than:1y max_results=2
    R get_message ok id=<a message id>
    R get_thread ok id=<its thread id>

and, under demo's write grant (``gmail.modify``), in this order::

    R oauth2_token write
    R create_draft ok subject="xippios-live draft" body=<text> confirm=true
    R delete_draft ok id=<the id create_draft/ok.json answered> confirm=true
    R send_message ok subject="xippios-live send" body=<text> confirm=true
    R create_draft reply subject="xippios-live reply" body=<text> in_reply_to_message_id=<the
      id send_message/ok.json answered>
    R trash_message ok id=<that id> confirm=true
    R modify_message ok id=<that id> add_label_ids=STARRED remove_label_ids=UNREAD
      confirm=true

``<operation>`` names the wrapper the fixture belongs to, the directory of conventions
§10: the fixture lands at ``tests/fixtures/<operation>/<case>.json``. A read task's name
in its place (``TASKS``) records through the task itself: ``key=value`` arguments are the
task's own parameters (``q``, ``max_results``, ``id``; a list parameter such as
``label_ids`` repeated, a flag ``true`` or ``false``), the account is demo, and every
Gmail exchange the task makes is written under the task's name (conventions §10: a
fixture recorded through a task lives under the task's name), the first as
``<task>/<case>.json`` and the k-th, from the second on, as ``<task>/<case>_<k>.json``:
``search_messages ok`` writes the list as ``ok.json`` and the two ``format=metadata``
calls as ``ok_2.json`` and ``ok_3.json``. The task's client is the recorder's: it is put
into the registry as demo's (``TENANTS.client_for(DEMO, ...)``), so the task's
``client_for("demo")`` returns it, and its ``observe`` hook keeps each response. The
token request runs inside the auth flow, unseen by the hook; ``oauth2_token/ok.json``
replays it. ``OPERATIONS`` maps
each Gmail operation to its method and path under ``BASE_URL`` and counts its quota units
(``docs/upstream/pages/quota.md``); ``oauth2_token`` is the refresh request of
``RefreshTokenAuth`` (``token_form``), sent to ``https://oauth2.googleapis.com/token`` as
the auth sends it, which costs no Gmail quota. ``key=value`` arguments are a GET's query
parameters, named as upstream names them; ``id=`` fills the path of
``messages_modify``, which sends an empty JSON body, ``{}``, and nothing else: under a
grant without ``gmail.modify`` upstream refuses it (the scope refusal, F19), and under one
with it, an empty modify changes no label.

A write task's name (``WRITE_TASKS``) records through the task the same way, under the
write safety rule (``CLAUDE.md``, Gmail specifics): demo writes to itself only, and every
message it writes carries ``MARK``, ``xippios-live``, in its Subject.

- ``to``, ``cc`` and ``bcc`` are no parameters of a recording, refused before any
  request: a composing task (``create_draft``, ``send_message``) is sent to demo's own
  address alone, which the recorder reads from ``users.getProfile`` at the moment it
  records (1 unit, not recorded), never from a file or a variable; ``self_only`` then
  refuses, before the task runs, a To, Cc or Bcc that is not that address.
- A composing task's ``subject`` carries ``MARK``, or the recording is refused before any
  request. ``modify_message`` and ``trash_message`` read the message's Subject first
  (``format=metadata``, 20 units, not recorded) and refuse one without the marker;
  ``delete_draft`` deletes the draft ``create_draft`` recorded, by its id.
- ``confirm=true`` makes the write; without it the task previews, and a preview that
  reads (a reply's, the original's metadata) records that read.

The request a write records holds its JSON body; ``MessageScrub`` reads it as it reads an
answer and scrubs every string, but its ``raw``, the whole message with demo's address and
the text, stands as ``REDACTED``: a recorder redacts a field of a request and drops none
(sdk-core ADR-0066, decision 7). ``check`` refuses a request body whose ``raw`` is anything
else. It runs after the write was sent, so a change of the one without the other sends a
message and writes no file.

The account is not a parameter (``--account`` is no option and ``account=`` is refused).
The recorder removes ``GOOGLE_ACCOUNTS`` from its own
environment and records through ``client_for("demo")``'s configuration only, so it cannot
reach another mailbox, in a client of its own that never retries
(``RetryPolicy(max_attempts=1)``): a 5xx is recorded as it came and spends no quota on a
retry. Three modes send a nonsense value and spend no quota:

- ``--garbage-token`` (``oauth2_token``): the refresh request with ``GARBAGE_TOKEN`` for the
  refresh token and the real client pair, upstream's ``invalid_grant``;
- ``--garbage-client`` (``oauth2_token``): the refresh request with nonsense for the client
  id, the client secret and the refresh token, so no real value is sent, upstream's
  ``invalid_client``;
- ``--garbage-bearer`` (a Gmail operation): the request with ``Authorization: Bearer``
  ``GARBAGE_BEARER``, no refresh, upstream's 401 ``authError``.

Nothing unscrubbed touches disk. The request goes through the real client with
``raise_on_error=False``, and core's ``fixture_from_response`` turns the exchange into a
fixture in memory with ``Scrub(secrets=[...])`` naming demo's refresh token, the client
secret and the client id, read by name from the environment here and never printed, and
every token the answer carries (conventions §10): credentials scrubbed, those values made
``REDACTED`` where they appear as given, and a plain verify that refuses the exchange when
one is still there as given. Then the recorder's own step (``rewrite``, sdk-core ADR-0042 decision
4) runs on the ``Fixture`` core returns:

- the same values in their percent-encoded and JSON-escaped forms (a refresh token's
  ``/`` is ``%2F`` in a form body) become ``REDACTED``;
- a form request body's ``client_id``, ``client_secret``, ``refresh_token``, ``code`` and
  ``code_verifier`` become ``REDACTED`` by key, whatever they held;
- the token answer's ``access_token``, ``id_token`` and ``refresh_token`` become
  ``REDACTED`` by key;
- every e-mail address, in the URL, the response headers and both bodies, ``@`` plain or
  ``%40``, becomes ``user@example.com``, the profile's ``emailAddress`` among them.

Before those text rewrites, ``MessageScrub`` reads a JSON answer as JSON, the
investigation's §2.7 list for messages and threads, numbering within the one fixture:

- every part's ``headers``, at any depth of the MIME tree, are cut to ``HEADER_ALLOWLIST``
  (From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To, References, Content-Type,
  MIME-Version, compared without regard to case), so ``Received``, ``ARC-*``,
  ``DKIM-Signature`` and ``X-Google-*`` with their hosts, addresses and signatures go;
- each ``<...>`` of a ``Message-ID``, ``In-Reply-To`` or ``References`` value becomes
  ``<n@example.com>``, the same id the same ``n`` (a reply's ``In-Reply-To`` names the
  number its parent's ``Message-ID`` got);
- in an address header (``ADDRESS_HEADERS``: From, To, Cc, Bcc, Reply-To, Sender, on
  every part), each ``Name <addr>`` or ``"Name" <addr>`` becomes ``User
  <user@example.com>``, an ``<addr>`` without a name ``<user@example.com>`` and a bare
  ``addr`` ``user@example.com``, the separators kept: a display name identifies its
  person as the address does (``scrub_display_names``); Reply-To and Sender are not on
  the allowlist, so they go before the rule reaches them, unless the list grows;
- every ``body.data`` is base64url decoded, its addresses made ``user@example.com``
  (bytes that are not UTF-8 kept as they came) and encoded again in upstream's padding,
  ``size`` left as served;
- every ``attachmentId``, in the body and in an ``/attachments/<id>`` path, becomes
  ``att-<n>``;
- a ``raw`` field, a whole message as text, is never recorded: an answer's is dropped, and
  a request's becomes ``REDACTED``;
- a Google account's profile-picture URL (``https://lh3.googleusercontent.com/a/...``),
  which a security notice shows beside the account it names, becomes ``.../a/REDACTED``
  in a body and in every string, since it identifies the person whose address went;
- every other string of the answer has its addresses made ``user@example.com``, so a
  ``snippet`` keeps none and no address beside a JSON escape (Google may write ``<`` as
  one) is cut through by the text rewrite.

Message and thread ids are kept: replay matches the path. A JSON answer the step changed
is written again as JSON (two-space indent, UTF-8), one it left alone as upstream sent
it. Last, before the one write, ``check`` searches the fixture's text, every decoded
string of a JSON body and every decoded ``body.data`` for what must never be written:
the secret values in any of those forms, Google's token shapes (``ya29.``, ``1//``,
``GOCSPX-``, ``apps.googleusercontent.com``), also percent-decoded, an address other than
``user@example.com``, a ``<...@...>`` other than ``<n@example.com>`` and
``<user@example.com>``, a profile-picture URL, a token field whose value is not
``REDACTED``, a part's header
outside the allowlist, an ``attachmentId`` that is not ``att-<n>`` and a ``raw`` field, a
request's that is exactly ``REDACTED`` aside.
Any of them means nothing is written and the exit status is 1; a refusal names what,
never a value. Only the status, the method, the scrubbed URL and the quota units are
printed.
"""

import argparse
import base64
import binascii
import dataclasses
import inspect
import json
import os
import re
import sys
import types
import typing
from collections.abc import Awaitable, Callable, Generator, Iterator, Sequence
from email.utils import getaddresses
from pathlib import Path
from typing import Any, TypeGuard
from urllib.parse import parse_qsl, quote, quote_plus, unquote_plus, urlencode

import httpx
from xippios.core import AsyncClient, RetryPolicy, XippiosError, sync
from xippios.core.testing import (
    REDACTED,
    Fixture,
    Scrub,
    fixture_from_response,
    fixture_path,
    fixture_text,
    write_fixture,
)

from xippios.google.mail import api, tasks, tasks_write
from xippios.google.mail._auth import (
    CLIENT_ID_ENV,
    CLIENT_SECRET_ENV,
    TOKEN_URL,
    RefreshTokenAuth,
)
from xippios.google.mail._client import (
    BASE_URL,
    DEMO,
    TENANTS,
    account_config,
    client_for,
    refresh_auth,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
TOKEN = "oauth2_token"
"""The fixture directory of the refresh request, ``POST https://oauth2.googleapis.com/token``."""
# Deliberately invalid values, no credentials: detect-secrets reads the assignments as ones.
GARBAGE_TOKEN = "not-a-refresh-token"  # pragma: allowlist secret
GARBAGE_CLIENT_ID = "not-a-client-id"
GARBAGE_CLIENT_SECRET = "not-a-client-secret"  # pragma: allowlist secret
GARBAGE_BEARER = "not-an-access-token"  # pragma: allowlist secret
_CASE = re.compile(r"[a-z0-9][a-z0-9_]*")
_ID = re.compile(r"[A-Za-z0-9_-]+")


@dataclasses.dataclass(frozen=True)
class Operation:
    """A Gmail operation the recorder may send.

    Attributes:
        method: ``GET`` or ``POST``.
        path: The path under ``BASE_URL``, ``{id}`` filled from ``id=``.
        units: Quota units a call costs (``quota.md``), printed after it.
        body: The JSON body of a POST, sent as given; ``None`` for a GET.
    """

    method: str
    path: str
    units: int
    body: dict[str, Any] | None = None

    @property
    def path_params(self) -> tuple[str, ...]:
        """The ``{name}`` parameters of ``path``, e.g. ``("id",)``."""
        return tuple(re.findall(r"\{(\w+)\}", self.path))


OPERATIONS = {
    "get_profile": Operation("GET", "profile", units=1),
    "messages_list": Operation("GET", "messages", units=5),
    "messages_modify": Operation("POST", "messages/{id}/modify", units=5, body={}),
}
"""The Gmail operations, by the wrapper (fixture directory) they belong to."""

TASKS: dict[str, Callable[..., Awaitable[Any]]] = {
    "list_labels": tasks.list_labels_async,
    "list_messages": tasks.list_messages_async,
    "search_messages": tasks.search_messages_async,
    "get_message": tasks.get_message_async,
    "get_thread": tasks.get_thread_async,
}
"""The read tasks recorded through themselves, by name (fixture directory); module doc."""

WRITE_TASKS: dict[str, Callable[..., Awaitable[Any]]] = {
    "create_draft": tasks_write.create_draft_async,
    "delete_draft": tasks_write.delete_draft_async,
    "send_message": tasks_write.send_message_async,
    "trash_message": tasks_write.trash_message_async,
    "modify_message": tasks_write.modify_message_async,
}
"""The write tasks recorded through themselves, under the write safety rule (module doc)."""
RECORDED_TASKS = TASKS | WRITE_TASKS
MARK = "xippios-live"
"""The marker every message demo writes carries in its Subject."""
COMPOSING = frozenset({"create_draft", "send_message"})
"""The write tasks that build a message: sent to demo's own address alone."""
MARKED_MESSAGES = frozenset({"modify_message", "trash_message"})
"""The write tasks that change a message: only one whose Subject carries ``MARK``."""
RECIPIENTS = ("to", "cc", "bcc")
"""The address parameters, which the recorder fills and the command line never names."""


def units_of(url: str, method: str = "GET") -> int | None:
    """The quota units of a Gmail call at ``url`` (``quota.md``); ``None`` for another one.

    ``messages.get`` costs 20, 60 with ``format`` ``full`` (its default) or ``raw``;
    ``threads.get`` 40, 120 with ``format`` ``full`` (its default); the writes
    ``drafts.create`` 10, ``drafts.delete`` 10, ``messages.send`` 100,
    ``messages.modify`` 5 and ``messages.trash`` 20.
    """
    parsed = httpx.URL(url)
    base = httpx.URL(BASE_URL).path + "/"
    if not parsed.path.startswith(base):
        return None
    segments = parsed.path.removeprefix(base).split("/")
    form = parsed.params.get("format", "full")
    if method == "POST":
        match segments:
            case ["drafts"]:
                return 10
            case ["messages", "send"]:
                return 100
            case ["messages", _, "modify"]:
                return 5
            case ["messages", _, "trash"]:
                return 20
        return None
    if method == "DELETE":
        return 10 if len(segments) == 2 and segments[0] == "drafts" else None
    match segments:
        case ["profile"] | ["labels"]:
            return 1
        case ["messages"]:
            return 5
        case ["messages", _]:
            return 60 if form in ("full", "raw") else 20
        case ["threads", _]:
            return 120 if form == "full" else 40
        case ["messages", _, "attachments", _]:
            return 20
    return None


def _kind(annotation: Any) -> Any:
    """``str``, ``int``, ``bool`` or ``list`` for a task parameter's annotation."""
    if isinstance(annotation, types.UnionType):
        (annotation,) = [arg for arg in typing.get_args(annotation) if arg is not type(None)]
    return typing.get_origin(annotation) or annotation


def task_arguments(name: str, pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """The keyword arguments of task ``name`` from ``key=value`` pairs, typed by its signature.

    A ``list`` parameter collects its repeated pairs, a ``bool`` takes ``true`` or
    ``false``, an ``int`` digits; ``account`` is never one, the recorder's account is demo,
    and neither are a composing task's ``to``, ``cc`` and ``bcc``, which it fills.

    Raises:
        ValueError: An unknown or repeated parameter, a value of the wrong kind or a
            required parameter missing.
    """
    fn = RECORDED_TASKS[name]
    hints = typing.get_type_hints(fn)
    filled = ("account", *RECIPIENTS) if name in COMPOSING else ("account",)
    parameters = {
        key: p for key, p in inspect.signature(fn).parameters.items() if key not in filled
    }
    values: dict[str, Any] = {}
    for key, raw in pairs:
        if key not in parameters:
            raise ValueError(f"{name} takes {', '.join(parameters) or 'no parameter'}, not {key}")
        kind = _kind(hints[key])
        if kind is list:
            values.setdefault(key, []).append(raw)
        elif key in values:
            raise ValueError(f"{key} is given twice")
        elif kind is bool:
            if raw not in ("true", "false"):
                raise ValueError(f"{key} is true or false")
            values[key] = raw == "true"
        elif kind is int:
            if not raw.isdigit():
                raise ValueError(f"{key} is a whole number")
            values[key] = int(raw)
        else:
            values[key] = raw
    missing = [
        key
        for key, parameter in parameters.items()
        if parameter.default is inspect.Parameter.empty and key not in values
    ]
    if missing:
        raise ValueError(f"{name} needs {', '.join(f'{key}=' for key in missing)}")
    return values


SCRUBBED_EMAIL = "user@example.com"
EMAIL = re.compile(r"[\w.+-]+(?P<at>@|%40)[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")
"""An e-mail-shaped string, ``@`` plain or percent-encoded (a query string)."""
TOKEN_FIELDS = ("access_token", "id_token", "refresh_token")
"""The token answer's fields whose value is never written."""
_TOKEN_FIELD = re.compile(
    r'(?P<field>"(?:' + "|".join(TOKEN_FIELDS) + r')"\s*:\s*)"(?:[^"\\]|\\.)*"'
)
FORM_SECRETS = ("client_id", "client_secret", "refresh_token", "code", "code_verifier")
"""A form request body's fields whose value is never written, whatever it is."""
TOKEN_SHAPES = {
    "ya29.": "an access token's shape (ya29.)",
    "1//": "a refresh token's shape (1//)",
    "GOCSPX-": "a client secret's shape (GOCSPX-)",
    "apps.googleusercontent.com": "a client id's shape (apps.googleusercontent.com)",
}
"""Google's credential shapes, refused wherever they appear."""

HEADER_ALLOWLIST = (
    "From",
    "To",
    "Cc",
    "Bcc",
    "Date",
    "Subject",
    "Message-ID",
    "In-Reply-To",
    "References",
    "Content-Type",
    "MIME-Version",
)
"""The MIME headers a fixture keeps, on every part, compared without regard to case."""
_ALLOWED = frozenset(name.lower() for name in HEADER_ALLOWLIST)
MESSAGE_ID_HEADERS = frozenset({"message-id", "in-reply-to", "references"})
"""The headers whose ids become ``<n@example.com>``, lower-cased."""
ADDRESS_HEADERS = frozenset({"from", "to", "cc", "bcc", "reply-to", "sender"})
"""The headers whose display names become ``User``, lower-cased."""
_NAMED_ADDRESS = re.compile(
    r'(?P<lead>^|,)(?P<space>\s*)(?P<name>"(?:[^"\\]|\\.)*"|[^,<>"]*?)\s*<[^<>]*>'
)
"""One ``name <addr>`` of an address list: a quoted name, which may hold a comma, or a
plain one, then the address in angle brackets; ``lead`` the comma before it, if any."""


def scrub_display_names(value: str) -> str:
    """An address header's value with every name and address made the placeholder's.

    ``Alice <a@x.org>, "Doe, John" <j@y.org>, <c@z.org>, d@w.org`` becomes ``User
    <user@example.com>, User <user@example.com>, <user@example.com>, d@w.org``, whose
    bare address the address scrub then makes ``user@example.com``. A value without an
    angle-bracketed address is returned as given.
    """

    def named(match: re.Match[str]) -> str:
        name = match["name"].strip()
        address = f"<{SCRUBBED_EMAIL}>" if name in ("", '""') else f"User <{SCRUBBED_EMAIL}>"
        return f"{match['lead']}{match['space']}{address}"

    return _NAMED_ADDRESS.sub(named, value)


_ANGLED = re.compile(r"<[^<>]*>")
MESSAGE_ID_SHAPE = re.compile(r"<(?![A-Za-z][A-Za-z0-9+.-]*:)[^<>\s@]+@[^<>\s]+>")
"""A ``<local@domain>``, the shape of a Message-ID and of an address in angle brackets.

A URI in angle brackets (``<https://...?Email=user@example.com>``, ``<mailto:...>``), as
a plain-text mail writes its links, is no Message-ID: its address is the address
check's.
"""
_KEPT_ANGLED = re.compile(r"<(?:\d+@example\.com|user@example\.com)>")
"""The two ``<...@...>`` a fixture may hold: a numbered id and the scrubbed address."""
_ATTACHMENT_ID = re.compile(r"att-\d+")
_ATTACHMENT_PATH = re.compile(r"(?P<head>/attachments/)(?P<id>[^/?#]+)")


def _b64url_decode(data: str) -> bytes:
    """``data`` decoded as base64url, its padding restored; ``binascii.Error`` if it is not."""
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


class MessageScrub:
    """The §2.7 list for one fixture's JSON: headers, ids, bodies, attachments (module doc).

    One instance per fixture, so a Message-ID and an attachment id get the same number
    wherever they appear in it, the URL included.
    """

    def __init__(self) -> None:
        self._message_ids: dict[str, int] = {}
        self._attachment_ids: dict[str, int] = {}

    def message_id(self, value: str) -> str:
        """``<n@example.com>`` for ``value``, an id in angle brackets, numbered from 1."""
        number = self._message_ids.setdefault(value, len(self._message_ids) + 1)
        return f"<{number}@example.com>"

    def attachment_id(self, value: str) -> str:
        """``att-<n>`` for ``value``, an attachment id, numbered from 1."""
        number = self._attachment_ids.setdefault(value, len(self._attachment_ids) + 1)
        return f"att-{number}"

    def header_value(self, value: str) -> str:
        """A Message-ID, In-Reply-To or References value with each id numbered."""
        if _ANGLED.search(value):
            return _ANGLED.sub(lambda match: self.message_id(match.group(0)), value)
        return self.message_id(value.strip()) if value.strip() else value

    def data(self, data: str) -> str:
        """A ``body.data``: decoded, its addresses scrubbed, encoded in upstream's padding."""
        try:
            raw = _b64url_decode(data)
        except binascii.Error:
            return data  # not base64url: check() still reads the text as it is
        text = scrub_avatars(scrub_emails(raw.decode("utf-8", "surrogateescape")))
        encoded = base64.urlsafe_b64encode(text.encode("utf-8", "surrogateescape")).decode()
        return encoded if data.endswith("=") else encoded.rstrip("=")

    def url(self, url: str) -> str:
        """``url`` with an ``/attachments/<id>`` segment made ``att-<n>``."""
        return _ATTACHMENT_PATH.sub(
            lambda match: match["head"] + self.attachment_id(match["id"]), url
        )

    def node(self, node: Any, *, sent: bool = False) -> Any:
        """A decoded JSON value, scrubbed (the module docstring's list).

        ``sent`` says that it is a request's, whose ``raw`` becomes ``REDACTED``; an
        answer's is dropped.
        """
        if isinstance(node, list):
            return [self.node(item, sent=sent) for item in node]
        if isinstance(node, str):
            return scrub_avatars(scrub_emails(node))
        if not isinstance(node, dict):
            return node
        scrubbed: dict[str, Any] = {}
        for key, value in node.items():
            if key == "raw":  # a whole message as base64url text: never recorded
                if sent:
                    scrubbed[key] = REDACTED
            elif key == "headers" and _is_header_list(value):
                scrubbed[key] = [self.header(item) for item in value if _allowed(item)]
            elif key == "data" and isinstance(value, str):
                scrubbed[key] = self.data(value)
            elif key == "attachmentId" and isinstance(value, str):
                scrubbed[key] = self.attachment_id(value)
            else:
                scrubbed[key] = self.node(value, sent=sent)
        return scrubbed

    def header(self, item: dict[str, Any]) -> dict[str, Any]:
        """One kept MIME header: its ids numbered, its names and addresses scrubbed."""
        value = item.get("value")
        name = str(item["name"]).lower()
        if isinstance(value, str) and name in MESSAGE_ID_HEADERS:
            return {**item, "value": self.header_value(value)}
        if isinstance(value, str) and name in ADDRESS_HEADERS:
            item = {**item, "value": scrub_display_names(value)}
        return {key: self.node(field) for key, field in item.items()}

    def body(self, body: str, *, sent: bool = False) -> str:
        """A JSON body scrubbed and written again; any other text, or one unchanged, as is.

        ``sent`` says that it is a request's, as in ``node``.
        """
        try:
            decoded = json.loads(body)
        except ValueError:
            return body
        scrubbed = self.node(decoded, sent=sent)
        if scrubbed == decoded:
            return body
        return json.dumps(scrubbed, indent=2, ensure_ascii=False) + "\n"


def _is_header_list(value: Any) -> TypeGuard[list[dict[str, Any]]]:
    """A MIME part's ``headers``: a list of ``{"name": ..., "value": ...}`` objects."""
    return isinstance(value, list) and all(
        isinstance(item, dict) and isinstance(item.get("name"), str) for item in value
    )


def _allowed(item: dict[str, Any]) -> bool:
    return str(item["name"]).lower() in _ALLOWED


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """The command line: operation, case, parameters and the modes."""
    parser = argparse.ArgumentParser(
        prog="record_fixture.py",
        description=(
            "Record one exchange, or every exchange a task makes, of the demo account as "
            "test fixtures."
        ),
    )
    parser.add_argument(
        "operation",
        help=f"{TOKEN}, a Gmail operation ({', '.join(sorted(OPERATIONS))}), a read task "
        f"({', '.join(sorted(TASKS))}) or a write task ({', '.join(sorted(WRITE_TASKS))})",
    )
    parser.add_argument("case", help="fixture name, e.g. ok")
    parser.add_argument(
        "params", nargs="*", metavar="key=value", help="query parameters, or id= for a path"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--garbage-token", action="store_true", help=f"{TOKEN}: a nonsense refresh token"
    )
    modes.add_argument(
        "--garbage-client",
        action="store_true",
        help=f"{TOKEN}: a nonsense client id, secret and refresh token",
    )
    modes.add_argument(
        "--garbage-bearer",
        action="store_true",
        help="a Gmail operation: a nonsense bearer and no refresh",
    )
    args = parser.parse_intermixed_args(argv)
    if args.operation != TOKEN and args.operation not in OPERATIONS | RECORDED_TASKS.keys():
        parser.error(
            f"operation {args.operation!r}: use {TOKEN}, one of {sorted(OPERATIONS)} or a task "
            f"of {sorted(RECORDED_TASKS)}"
        )
    if not _CASE.fullmatch(args.case):
        parser.error(f"case {args.case!r}: use lower-case letters, digits and underscores")
    if any("=" not in item for item in args.params):
        parser.error("parameters are key=value")
    pairs = [(key, value) for key, _, value in (item.partition("=") for item in args.params)]
    args.params = dict(pairs)
    if "account" in args.params:
        parser.error("the recorder records the demo account only; account is not a parameter")
    if args.operation in RECORDED_TASKS:
        if args.garbage_token or args.garbage_client or args.garbage_bearer:
            parser.error(
                "a task records under demo's own grant; the --garbage modes are not for it"
            )
        if args.operation in COMPOSING and set(args.params) & set(RECIPIENTS):
            parser.error(
                "demo writes to itself only: the recorder sends to demo's own address, read "
                "from users.getProfile; to, cc and bcc are not parameters"
            )
        try:
            args.task_arguments = task_arguments(args.operation, pairs)
        except ValueError as refused:
            parser.error(str(refused))
        if args.operation in COMPOSING and MARK not in args.task_arguments["subject"]:
            parser.error(f"every message demo writes carries {MARK} in its subject")
        return args
    if args.operation == TOKEN and (args.garbage_bearer or args.params):
        parser.error(f"{TOKEN} takes no parameters and no --garbage-bearer")
    if args.operation != TOKEN and (args.garbage_token or args.garbage_client):
        parser.error("--garbage-token and --garbage-client are for oauth2_token")
    operation = OPERATIONS.get(args.operation)
    if operation is not None:
        for name in operation.path_params:
            if not _ID.fullmatch(args.params.get(name, "")):
                parser.error(f"{args.operation} needs {name}=<an id of letters and digits>")
        if operation.method == "POST" and set(args.params) - set(operation.path_params):
            parser.error(f"{args.operation} sends an empty body and takes only its path's id")
    return args


def self_only(arguments: dict[str, Any], own: str) -> None:
    """Refuse a To, Cc or Bcc that is not demo's own address ``own``; never print one.

    Args:
        arguments: A composing task's keyword arguments, e.g. ``{"to": [own], ...}``.
        own: Demo's address, as ``users.getProfile`` answered it.

    Raises:
        ValueError: An address of ``to``, ``cc`` or ``bcc`` is not ``own``, or ``to`` is
            empty; the message names the parameter, never the address.
    """
    if not arguments.get("to"):
        raise ValueError("to names no address; demo writes to itself")
    for name in RECIPIENTS:
        for value in arguments.get(name) or []:
            found = getaddresses([value])
            if len(found) != 1 or found[0][1].lower() != own.lower():
                raise ValueError(f"{name} holds an address other than demo's own")


async def demo_address_async() -> str:
    """Demo's own address, from ``users.getProfile`` (1 unit), outside any recording."""
    profile = await api.get_profile(client_for(DEMO))
    return profile.email_address


async def is_marked_async(message_id: str) -> bool:
    """Whether the message's Subject carries ``MARK`` (``format=metadata``, 20 units)."""
    message = await api.messages_get(
        client_for(DEMO), message_id, format="metadata", metadata_headers=["Subject"]
    )
    headers = message.payload.headers if message.payload is not None else []
    return any(h.name.lower() == "subject" and MARK in h.value for h in headers)


def prepare_write(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """A write task's arguments under the write safety rule, checked before it runs.

    A composing task is addressed to demo's own address alone (``to``), which
    ``self_only`` checks; a message to modify or trash must carry ``MARK``.

    Raises:
        ValueError: The rule refuses the recording; the message names why, never a value.
    """
    if name in COMPOSING:
        own = sync(demo_address_async)()
        print("checked: GET profile (1 quota unit)")  # noqa: T201
        arguments = {**arguments, "to": [own]}
        self_only(arguments, own)
    elif name in MARKED_MESSAGES:
        marked = sync(is_marked_async)(arguments["id"])
        print("checked: GET the message's Subject (20 quota units)")  # noqa: T201
        if not marked:
            raise ValueError(f"the message's subject carries no {MARK}")
    return arguments


def secret_values() -> list[str]:
    """The values never written, read by name from the environment; the unset ones left out."""
    names = (TENANTS.var(DEMO, "REFRESH_TOKEN"), CLIENT_SECRET_ENV, CLIENT_ID_ENV)
    return [value for value in (os.environ.get(name, "").strip() for name in names) if value]


def answer_tokens(response: httpx.Response) -> list[str]:
    """The token values a JSON answer carries under ``TOKEN_FIELDS``, never printed."""
    try:
        payload = response.json()
    except ValueError:
        return []
    if not isinstance(payload, dict):
        return []
    return [value for name in TOKEN_FIELDS if isinstance(value := payload.get(name), str) and value]


def forms_of(value: str) -> list[str]:
    """``value`` as given, percent-encoded (both ways) and JSON-escaped: the forms looked for."""
    return sorted({value, quote(value, safe=""), quote_plus(value), value.replace("/", "\\/")})


def _secret_pattern(secrets: Sequence[str]) -> re.Pattern[str] | None:
    forms = sorted({form for value in secrets for form in forms_of(value)}, key=len, reverse=True)
    return re.compile("|".join(re.escape(form) for form in forms)) if forms else None


AVATAR = re.compile(
    r"(?P<head>https?://lh\d+\.googleusercontent\.com/a-?/)(?!REDACTED)[^\"'\s()<>&]+"
)
"""A Google account's profile-picture URL, its id after ``/a/``; ``REDACTED`` is kept."""


def scrub_avatars(text: str) -> str:
    """``text`` with every profile-picture URL's id made ``REDACTED``."""
    return AVATAR.sub(lambda match: f"{match['head']}{REDACTED}", text)


NUMBERED_ID = re.compile(r"\d+@example\.com")
"""The address part of a scrubbed Message-ID, ``<n@example.com>``, which stays as it is."""


def _scrubbed_email(match: re.Match[str]) -> str:
    if NUMBERED_ID.fullmatch(match.group(0)):
        return match.group(0)
    return SCRUBBED_EMAIL.replace("@", match["at"]) if match["at"] else SCRUBBED_EMAIL


def scrub_emails(text: str) -> str:
    """``text`` with every e-mail address made ``user@example.com`` (``%40`` kept as such).

    A scrubbed Message-ID's ``n@example.com`` is no address and is left alone.
    """
    return EMAIL.sub(_scrubbed_email, text)


def scrub_token_fields(text: str) -> str:
    """``text`` with the value of every ``TOKEN_FIELDS`` field in raw JSON made ``REDACTED``."""
    return _TOKEN_FIELD.sub(lambda match: f'{match["field"]}"{REDACTED}"', text)


TEXT_REWRITES: tuple[Callable[[str], str], ...] = (scrub_token_fields, scrub_emails)
"""The text rewrites of every location, after the secrets and ``MessageScrub``."""


def scrub_form(body: str) -> str:
    """A form body with ``FORM_SECRETS`` made ``REDACTED`` by key, the other fields as sent."""
    pairs = parse_qsl(body, keep_blank_values=True)
    return urlencode([(key, REDACTED if key in FORM_SECRETS else value) for key, value in pairs])


def rewrite(fixture: Fixture, secrets: Sequence[str]) -> Fixture:
    """The recorder's own step on core's ``Fixture``: the module docstring's list.

    ``MessageScrub`` reads a JSON request body and the response body as JSON first, one
    instance for the fixture's URL and bodies, then the secrets in their encoded forms
    and ``TEXT_REWRITES`` run over every location.
    """
    pattern = _secret_pattern(secrets)
    messages = MessageScrub()

    def text(value: str) -> str:
        if pattern is not None:
            value = pattern.sub(REDACTED, value)
        for step in TEXT_REWRITES:
            value = step(value)
        return value

    request = fixture.request
    body = request.body
    if body is not None and not request.body_base64:
        if (request.content_type or "").startswith("application/json"):
            body = messages.body(body, sent=True)  # a write's body: its raw is redacted
        body = text(body)
        if (request.content_type or "").startswith("application/x-www-form-urlencoded"):
            body = scrub_form(body)
    response = fixture.response
    return fixture.model_copy(
        update={
            "request": request.model_copy(
                update={"url": text(messages.url(request.url)), "body": body}
            ),
            "response": response.model_copy(
                update={
                    "headers": [(name, text(value)) for name, value in response.headers],
                    "body": (
                        response.body
                        if response.body_base64
                        else text(messages.body(response.body))
                    ),
                }
            ),
        }
    )


def _strings(node: Any) -> Iterator[str]:
    """Every key and string of a decoded JSON value."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)
    elif isinstance(node, str):
        yield node


def _token_fields_left(node: Any) -> Iterator[str]:
    """The ``TOKEN_FIELDS`` of a decoded JSON value whose value is not ``REDACTED``."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in TOKEN_FIELDS and value != REDACTED:
                yield key
            yield from _token_fields_left(value)
    elif isinstance(node, list):
        for item in node:
            yield from _token_fields_left(item)


def _objects(node: Any) -> Iterator[dict[str, Any]]:
    """Every object of a decoded JSON value, outermost first."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _objects(value)
    elif isinstance(node, list):
        for item in node:
            yield from _objects(item)


def _message_leaks(decoded: Any, url: str, *, sent: bool = False) -> tuple[list[str], list[str]]:
    """The §2.7 refusals of a decoded JSON answer, and the text of its decoded bodies.

    ``sent`` says that it is a request's, whose ``raw`` may be ``REDACTED`` and nothing else.
    """
    leaks: list[str] = []
    bodies: list[str] = []
    outside: set[str] = set()
    for item in _objects(decoded):
        if "raw" in item and not (sent and item["raw"] == REDACTED):
            leaks.append("a raw field, a whole message")
        headers = item.get("headers")
        if _is_header_list(headers):
            outside.update(h["name"] for h in headers if not _allowed(h))
        data = item.get("data")
        if isinstance(data, str):
            try:
                bodies.append(_b64url_decode(data).decode("utf-8", "surrogateescape"))
            except binascii.Error:
                bodies.append(data)
        attachment = item.get("attachmentId")
        if isinstance(attachment, str) and not _ATTACHMENT_ID.fullmatch(attachment):
            leaks.append("an attachmentId that is not att-<n>")
    if outside:
        leaks.append(f"a MIME header outside the allowlist ({', '.join(sorted(outside))})")
    if any(not _ATTACHMENT_ID.fullmatch(m["id"]) for m in _ATTACHMENT_PATH.finditer(url)):
        leaks.append("an attachment id in the path that is not att-<n>")
    return sorted(set(leaks)), bodies


def check(text: str, fixture: Fixture, secrets: Sequence[str]) -> list[str]:
    """What the fixture would leak, by name, never by value; empty when it may be written."""
    texts = [text]
    decoded: Any = None
    message_leaks: list[str] = []
    bodies: list[str] = []
    if not fixture.response.body_base64:
        try:
            decoded = json.loads(fixture.response.body)
        except ValueError:
            decoded = None
        texts.extend(_strings(decoded))
        message_leaks, bodies = _message_leaks(decoded, fixture.request.url)
    sent = fixture.request.body
    if sent and not fixture.request.body_base64:
        try:
            sent_decoded = json.loads(sent)
        except ValueError:
            sent_decoded = None
        texts.extend(_strings(sent_decoded))
        sent_leaks, sent_bodies = _message_leaks(sent_decoded, "", sent=True)
        message_leaks += [f"{leak}, in the request body" for leak in sent_leaks]
        bodies += sent_bodies
    unquoted = [unquote_plus(item) for item in texts]  # a form body's or a query's
    decoded_bodies = [*bodies, *(unquote_plus(item) for item in bodies)]
    texts = [*texts, *unquoted, *decoded_bodies]
    leaks: list[str] = []
    pattern = _secret_pattern(secrets)
    if pattern is not None and any(pattern.search(item) for item in texts):
        leaks.append("a value of the refresh token, the client pair or an answer's token")
    for shape, what in TOKEN_SHAPES.items():
        if any(shape in item for item in texts):
            leaks.append(what)
    addresses = {match.group(0) for item in texts for match in EMAIL.finditer(item)}
    addresses = {address for address in addresses if not NUMBERED_ID.fullmatch(address)}
    if addresses - {SCRUBBED_EMAIL, SCRUBBED_EMAIL.replace("@", "%40")}:
        leaks.append("an e-mail address other than user@example.com")
    angled_in = [
        where
        for where, searched in (
            ("the fixture's text", [*texts[: len(texts) - len(decoded_bodies)]]),
            ("a decoded body.data", decoded_bodies),
        )
        if any(
            not _KEPT_ANGLED.fullmatch(match.group(0))
            for item in searched
            for match in MESSAGE_ID_SHAPE.finditer(item)
        )
    ]
    if any(AVATAR.search(item) for item in texts):
        leaks.append("a Google account's profile-picture URL")
    if angled_in:
        leaks.append(
            "a <...@...> other than <n@example.com> and <user@example.com>, in "
            + " and ".join(angled_in)
        )
    left = sorted(set(_token_fields_left(decoded)))
    if left:
        leaks.append(f"a value under {', '.join(left)}")
    return leaks + message_leaks


class _Bearer(httpx.Auth):
    """``Authorization: Bearer <token>`` and nothing else: ``--garbage-bearer``'s auth."""

    def __init__(self, token: str) -> None:
        self._token = token

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        """Send the request once with the bearer."""
        request.headers["Authorization"] = f"Bearer {self._token}"
        yield request


def recording_client(
    auth: httpx.Auth, *, keep: Callable[[httpx.Response], None] | None = None
) -> AsyncClient:
    """The client the recorder sends through: the demo account's, never retrying.

    ``client_for("demo")`` checks that the account is declared; its configuration
    (``account_config``: base URL, pace, ``classify``, quota policy) is rebuilt on the
    recorder's own auth with ``RetryPolicy(max_attempts=1)``, since core's ``record`` takes
    no ``retry=``. ``keep``, a task recording's, is called with every response from the
    wire after the quota policy's own ``observe``.
    """
    client_for(DEMO)
    signer = auth if isinstance(auth, RefreshTokenAuth) else refresh_auth(DEMO)
    config = account_config(signer)
    observe = config.observe
    if keep is not None:
        policy, kept = observe, keep

        def observe(response: httpx.Response) -> None:
            if policy is not None:
                policy(response)
            kept(response)

    config = dataclasses.replace(config, retry=RetryPolicy(max_attempts=1), observe=observe)
    return AsyncClient(config, auth=auth)


async def exchange_async(args: argparse.Namespace) -> tuple[httpx.Response, int]:
    """The one request of the recording, an error status returned; and its quota units."""
    if args.operation == TOKEN:
        auth = refresh_auth(
            DEMO, key=GARBAGE_TOKEN if args.garbage_token or args.garbage_client else None
        )
        client = recording_client(auth)
        form = auth.token_form()
        if args.garbage_client:
            form.update(client_id=GARBAGE_CLIENT_ID, client_secret=GARBAGE_CLIENT_SECRET)
        response = await client.request(
            "POST",
            TOKEN_URL,
            data=form,
            headers={"Accept": "application/json"},
            auth=None,
            raise_on_error=False,
        )
        return response, 0
    operation = OPERATIONS[args.operation]
    signer: httpx.Auth = _Bearer(GARBAGE_BEARER) if args.garbage_bearer else refresh_auth(DEMO)
    client = recording_client(signer)
    path = operation.path.format(**{name: args.params[name] for name in operation.path_params})
    query = {key: value for key, value in args.params.items() if key not in operation.path_params}
    response = await client.request(
        operation.method,
        path,
        params=query or None,
        json=operation.body,
        raise_on_error=False,
    )
    # A request without a valid bearer names no project to charge: no quota counted.
    return response, 0 if args.garbage_bearer else operation.units


exchange = sync(exchange_async)


async def task_exchanges_async(name: str, arguments: dict[str, Any]) -> list[httpx.Response]:
    """Run task ``name`` for demo through the recorder's client; every Gmail response.

    A write task's arguments have passed ``prepare_write``.

    The registry is emptied and handed the recorder's client as demo's
    (``TENANTS.client_for``), so the task's own ``client_for("demo")`` returns it; the
    recording refuses to run if it does not.

    Raises:
        RuntimeError: The task would not use the recorder's client.
        XippiosError: The task's own error; the responses before it are not written.
    """
    responses: list[httpx.Response] = []
    client = recording_client(refresh_auth(DEMO), keep=responses.append)
    TENANTS.reset()
    if TENANTS.client_for(DEMO, lambda _name: client) is not client or (
        client_for(DEMO) is not client
    ):
        raise RuntimeError("the task would not send through the recorder's client")
    await RECORDED_TASKS[name](DEMO, **arguments)
    return responses


task_exchanges = sync(task_exchanges_async)


def _units(url: str, method: str = "GET") -> str:
    units = units_of(url, method)
    return "" if units is None else f" ({units} quota unit{'s' if units != 1 else ''})"


def record_task(args: argparse.Namespace) -> int:
    """Record every Gmail exchange of a task, each checked before any is written.

    A write task passes ``prepare_write`` first, the write safety rule.
    """
    arguments = args.task_arguments
    try:
        if args.operation in WRITE_TASKS:
            arguments = prepare_write(args.operation, arguments)
        responses = task_exchanges(args.operation, arguments)
    except ValueError as refused:  # the write safety rule; names why, never a value
        print(f"nothing written: {args.operation} refused: {refused}")  # noqa: T201
        return 1
    except XippiosError as error:  # its message names the method and path, never a value
        print(f"nothing written: {args.operation} raised {type(error).__name__}: {error}")  # noqa: T201
        return 1
    for response in responses:
        spent = _units(str(response.request.url), response.request.method)
        print(f"sent: {response.request.method} {response.status_code}{spent}")  # noqa: T201
    if not responses:
        print(f"nothing written: {args.operation} sent no Gmail request")  # noqa: T201
        return 1
    files: list[tuple[Path, Fixture]] = []
    scrub = Scrub(secrets=secret_values(), response_secrets=answer_tokens)
    for index, response in enumerate(responses, start=1):
        case = args.case if index == 1 else f"{args.case}_{index}"
        path = fixture_path(FIXTURES, args.operation, case)
        secrets = [*secret_values(), *answer_tokens(response)]
        try:
            fixture = rewrite(fixture_from_response(response, scrub=scrub), secrets)
            text = fixture_text(fixture)
        except ValueError as refused:  # names what and where, never a value
            print(f"nothing written: {path.relative_to(ROOT)}: {refused}")  # noqa: T201
            return 1
        leaks = check(text, fixture, secrets)
        if leaks:
            where = path.relative_to(ROOT)
            print(f"nothing written: {where} would contain " + "; ".join(leaks))  # noqa: T201
            return 1
        files.append((path, fixture))
    for path, fixture in files:
        write_fixture(fixture, path)
        line = f"{fixture.response.status} {fixture.request.method} {fixture.request.url}"
        print(f"{line} -> {path.relative_to(ROOT)}")  # noqa: T201
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Record, scrub in memory, check, write; return the exit status."""
    args = parse_args(argv)
    os.environ.pop(TENANTS.list_var, None)  # the recorder sees the demo account only
    if args.operation in RECORDED_TASKS:
        return record_task(args)
    path = fixture_path(FIXTURES, args.operation, args.case)
    response, units = exchange(args)
    secrets = [*secret_values(), *answer_tokens(response)]
    scrub = Scrub(secrets=secret_values(), response_secrets=answer_tokens)
    try:
        fixture = rewrite(fixture_from_response(response, scrub=scrub), secrets)
        text = fixture_text(fixture)
    except ValueError as refused:  # names what and where, never a value
        print(f"not written {path.relative_to(ROOT)}: {refused}")  # noqa: T201
        return 1
    leaks = check(text, fixture, secrets)
    spent = f" ({units} quota unit{'s' if units != 1 else ''})" if units else ""
    if leaks:
        print(f"not written {path.relative_to(ROOT)}: it would contain " + "; ".join(leaks))  # noqa: T201
        print(f"sent: {fixture.request.method} {fixture.response.status}{spent}")  # noqa: T201
        return 1
    write_fixture(fixture, path)
    print(f"{fixture.response.status} {fixture.request.method} {fixture.request.url}{spent}")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
