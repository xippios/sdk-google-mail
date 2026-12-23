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
    R list_send_as ok
    R list_messages ok max_results=2
    R list_messages page max_results=2 page_token=<ok.json's nextPageToken>
    R list_messages query q=newer_than:1y
    R list_messages label label_ids=INBOX
    R search_messages ok q=newer_than:1y max_results=2
    R search_messages page q=newer_than:1y max_results=2 page_token=<ok.json's nextPageToken>
    R get_message ok id=<a message id>
    R get_thread ok id=<its thread id>
    R get_message missing id=1000000000000000
    R get_thread missing id=1000000000000000
    R list_messages bad_token page_token=not-a-page-token
    R list_messages unknown_label label_ids=Label_0000000000
    R messages_list label_lowercase labelIds=inbox maxResults=1
    R messages_list label_name labelIds=Receipts maxResults=1
    R get_attachment missing message_id=1000000000000000 id=<an invented id>
    R list_messages updates q=category:updates max_results=1
    R list_drafts ok q=subject:xippios-live
    R get_draft ok id=<the id create_draft/source.json answered>
    R get_draft missing id=r1000000000000000000
    R get_thread two id=<the threadId send_draft/reply.json answered>
    R get_message attached id=<the id send_message/attached.json answered> include_html=true
    R get_attachment text message_id=<that id> id=<its text file's attachment id>
    R get_attachment pdf message_id=<that id> id=<its PDF's attachment id>
    R get_label ok id=<the id create_label/ok.json answered>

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
    R create_draft source subject="xippios-live draft" body=<text> confirm=true
    R update_draft ok id=<the id create_draft/source.json answered> subject="xippios-live
      draft updated" body=<text> confirm=true
    R send_draft ok id=<that id> confirm=true
    R create_draft thread subject="Re: xippios-live draft updated" body=<text>
      in_reply_to_message_id=<the id send_draft/ok.json answered> confirm=true
    R send_draft reply id=<the id create_draft/thread_2.json answered> confirm=true
    R send_message attached subject="xippios-live attached" body=<text> html=<HTML>
      attachments=<a text file> attachments=<a PDF> confirm=true
    R create_label ok name="xippios-live label" color='{"textColor": "#ffffff",
      "backgroundColor": "#16a766"}' confirm=true
    R update_label ok id=<the id create_label/ok.json answered> name="xippios-live label
      renamed" confirm=true
    R delete_label ok id=<that id> confirm=true
    R get_label missing id=<that id, deleted>
    R search_messages trashed q='in:trash subject:"xippios-live"' include_spam_trash=true
      max_results=1
    R untrash_message ok id=<the message search_messages/trashed.json found> confirm=true
    R trash_message again id=<that id> confirm=true
    R modify_message trash_label id=<that id> remove_label_ids=TRASH confirm=true
    R send_message kept subject="xippios-live kept" body=<text> confirm=true
    R create_draft kept subject="Re: xippios-live kept" body=<text> html=<HTML>
      attachments=<a text file> in_reply_to_message_id=<the id send_message/kept.json
      answered> confirm=true
    R update_draft preview id=<the id create_draft/kept_2.json answered> subject= body=<text>
    R update_draft kept id=<that id> subject= body=<text> confirm=true
    R get_draft kept id=<that id>
    R delete_draft kept id=<that id> confirm=true
    R trash_message kept id=<the id send_message/kept.json answered> confirm=true

and, once demo's mailbox holds an alias that Gmail lists as ``accepted``, the recordings of a
chosen sender, in this order, each id printed by the ``sent:`` line of the write before it::

    R create_draft alias_preview subject="xippios-live alias" body=<text> --from-alias
    R create_draft alias subject="xippios-live alias" body=<text> --from-alias confirm=true
    R get_draft alias id=<the id create_draft/alias_2.json answered>
    R update_draft alias id=<that id> subject= body=<text> confirm=true
    R get_draft alias_updated id=<that id>
    R send_draft alias id=<that id> confirm=true
    R get_message alias id=<the id send_draft/alias.json answered>
    R trash_message alias id=<that id> confirm=true
    R send_message alias subject="xippios-live alias send" body=<text> --from-alias
      confirm=true
    R get_message alias_sent id=<the id send_message/alias_2.json answered>
    R trash_message alias_sent id=<that id> confirm=true

the reads of the drafts, the sent draft and its reply's thread, those of the attached
message and its two files, the reads of the label between its making and its change and
after its deletion, the search of a marked message in the trash before its restore, and the
read of the reply draft after an update that kept its conversation, among the writes, as each
needs the one before it. A recording keeps ``att-<n>`` in the place of an
attachment's id, and the recorder prints none, so the id that ``get_attachment`` takes comes
from Gmail's answer to the ``get_message`` before it, read in the process that records that
answer, before the scrub; no other read is sent for it.

``<operation>`` names the wrapper the fixture belongs to, the directory of conventions
§10: the fixture lands at ``tests/fixtures/<operation>/<case>.json``. A read task's name
in its place (``TASKS``) records through the task itself: ``key=value`` arguments are the
task's own parameters (``q``, ``max_results``, ``id``; a list parameter such as
``label_ids`` repeated, a flag ``true`` or ``false``, a file to attach by its path,
``attachments=<path>``, one for each file, and a model such as a label's ``color`` a JSON
object), the account is demo, and every
Gmail exchange the task makes is written under the task's name (conventions §10: a
fixture recorded through a task lives under the task's name), the first as
``<task>/<case>.json`` and the k-th, from the second on, as ``<task>/<case>_<k>.json``:
``search_messages ok`` writes the list as ``ok.json`` and the two ``format=metadata``
calls as ``ok_2.json`` and ``ok_3.json``. The recording of a task is this recorder's own
(sdk-core ADR-0066, decision 9): its client for one attempt is put into the registry as
demo's (``TENANTS.client_for(DEMO, ...)``), so the task's ``client_for("demo")`` returns
it, its ``observe`` hook keeps each response, and the files are written once every exchange
passed. The token request runs inside the auth flow, unseen by the hook;
``oauth2_token/ok.json`` replays it. ``OPERATIONS`` maps
each Gmail operation to its method and path under ``BASE_URL`` and counts its quota units
(``docs/upstream/pages/quota.md``); ``oauth2_token`` is the refresh request of
``RefreshTokenAuth`` (``token_form``), sent to ``https://oauth2.googleapis.com/token`` as
the auth sends it, which costs no Gmail quota. ``key=value`` arguments are a GET's query
parameters, named as upstream names them; ``id=`` fills the path of
``messages_modify``, which sends an empty JSON body, ``{}``, and nothing else: under a
grant without ``gmail.modify`` upstream refuses it (the scope refusal,
``docs/upstream/OBSERVED.md``), and under one with it, an empty modify changes no label.

A write task's name (``WRITE_TASKS``) records through the task the same way, under the
write safety rule (``CLAUDE.md``, Gmail specifics): demo writes to itself only, under its own
addresses only, and every message it writes carries ``MARK``, ``xippios-live``, in its
Subject.

- ``to``, ``cc`` and ``bcc`` are no parameters of a recording, refused before any
  request: a composing task (``create_draft``, ``update_draft``, ``send_message``) is sent
  to demo's own address alone, which the recorder reads from ``users.getProfile`` at the moment it
  records (1 unit, not recorded), never from a file or a variable; ``self_only`` then
  refuses, before the task runs, a To, Cc or Bcc that is not that address.
- ``send_as_email`` is no parameter of a recording either, refused before any request: a
  composing task goes from demo's default address, or, with ``--from-alias``, from the first
  address that ``users.settings.sendAs.list`` holds as ``accepted`` and not as the primary,
  read at the moment it records (1 unit, not recorded) and printed nowhere; a list without
  such an alias refuses the recording before any write (``alias_of``).
- A composing task's ``subject`` carries ``MARK``, or the recording is refused before any
  request; an ``update_draft`` that names no original may take an empty ``subject``, which
  keeps the draft's own, held to the marker below (``keeps_subject``).
  ``modify_message``, ``trash_message`` and ``untrash_message`` read the message's
  Subject first (``format=metadata``, 20 units, not recorded) and refuse one without the
  marker.
- ``update_draft``, ``send_draft`` and ``delete_draft`` read the draft's headers first
  (``drafts.get`` with ``format=metadata``, 20 units, not recorded) and refuse a draft whose
  Subject carries no marker. ``send_draft`` then reads demo's address from
  ``users.getProfile`` and refuses a draft whose To is empty or whose To, Cc or Bcc holds
  any other address, so a draft is sent to demo alone.
- A label that ``create_label`` makes, or that ``update_label`` names anew, carries ``MARK``
  in its ``name``, or the recording is refused before any request. ``update_label`` and
  ``delete_label`` read the label first (``labels.get``, 1 unit, not recorded) and refuse one
  whose name carries no marker, a system label's among them.
- ``confirm=true`` makes the write; without it the task previews, and a preview records what
  it reads: a reply's original, the account's profile, a message, the mailbox's labels, a
  draft or a label.

A read task that Gmail refuses with a 400, a 403 or a 404 is recorded all the same, its
answer written as the task's fixture, so that a replay holds the error's class (``missing``
and ``bad_token`` above); a 403 of a spent quota, which ``classify`` makes a
``RateLimitError``, and a 5xx are failures and write nothing. Every response that came is
printed as ``sent: <method> <status> (<units>)``, those before an error of the task too,
with ``, id <id>`` where a write's answer names the draft or the message it made: so a write
that the recorder sent and did not record is named. Where no answer names it and the task's
error leaves the outcome unknown, after a 5xx or a failure in transit, the recorder says that
the write may have been applied and that the search for ``MARK`` in the subject finds it, or
for a label that ``list_labels`` names it.

The request a write records holds its JSON body; ``MessageScrub`` reads it as it reads an
answer and scrubs every string, but its ``raw``, the whole message with demo's address and
the text, stands as ``REDACTED``: a recorder redacts a field of a request and drops none
(sdk-core ADR-0066, decision 7). ``check`` refuses a request body whose ``raw`` is anything
else. It runs after the write was sent, so a change of the one without the other sends a
message and writes no file.

The account is not a parameter (``--account`` is no option and ``account=`` is refused).
The recorder removes ``GOOGLE_ACCOUNTS`` from its own
environment and records through ``client_for("demo")`` and its configuration only, so it
cannot reach another mailbox. Each request is sent once, the one of an operation by core's
``send_once`` and a task's by the client for one attempt, but a read answered 401, which the
bearer renews once, a request to the token endpoint, and sends once more: a 5xx is recorded
as it came and spends no quota on a retry, and core refuses an answer of a 1xx or a 3xx status
before anything is written (sdk-core ADR-0066, decisions 3 and 4). Three modes send a nonsense
value and spend no quota:

- ``--garbage-token`` (``oauth2_token``): the refresh request with ``GARBAGE_TOKEN`` for the
  refresh token and the real client pair, upstream's ``invalid_grant``;
- ``--garbage-client`` (``oauth2_token``): the refresh request with nonsense for the client
  id, the client secret and the refresh token, so no real value is sent, upstream's
  ``invalid_client``;
- ``--garbage-bearer`` (a Gmail operation): the request with ``Authorization: Bearer``
  ``GARBAGE_BEARER``, no refresh, upstream's 401 ``authError``.

Nothing unscrubbed touches disk. Core's ``fixture_from_response`` turns the exchange into
a fixture in memory (``built``), with ``Scrub(secrets=[...])`` naming demo's refresh token,
the client secret and the client id, read by name from the environment here and never
printed, and every token the answer carries (conventions §10): those values become
``REDACTED`` in each of their forms, a refresh token's ``/`` as ``%2F`` in a form body
among them, and one that is still there refuses the exchange (sdk-core ADR-0066, decision
11). Then core runs the recorder's own step, ``step``, passed as ``rewrite=`` (decisions 1
and 2), on the scrubbed ``Fixture``:

- a form request body's ``client_id``, ``client_secret``, ``refresh_token``, ``code`` and
  ``code_verifier`` become ``REDACTED`` by key, whatever they held;
- the token answer's ``access_token``, ``id_token`` and ``refresh_token`` become
  ``REDACTED`` by key;
- every e-mail address, in the URL, the response headers and both bodies, ``@`` plain or
  ``%40``, becomes ``user@example.com``, the profile's ``emailAddress`` among them, and a
  send-as placeholder stays as it is.

Before those text rewrites, ``MessageScrub`` reads a JSON answer as JSON and applies this
list to messages, threads and send-as lists (sdk-core ADR-0025), numbering within the one
fixture:

- every part's ``headers``, at any depth of the MIME tree, are cut to ``HEADER_ALLOWLIST``
  (From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To, References, Reply-To, Sender,
  List-Id, List-Unsubscribe, Content-Type, MIME-Version, compared without regard to case),
  the decoded view's headers and the two that read a part, so ``Received``, ``ARC-*``,
  ``DKIM-Signature`` and ``X-Google-*`` with their hosts, addresses and signatures go;
- each ``<...>`` of a ``Message-ID``, ``In-Reply-To`` or ``References`` value becomes
  ``<n@example.com>``, the same id the same ``n`` (a reply's ``In-Reply-To`` names the
  number its parent's ``Message-ID`` got);
- in an address header (``ADDRESS_HEADERS``: From, To, Cc, Bcc, Reply-To, Sender, on
  every part), each ``Name <addr>`` or ``"Name" <addr>`` becomes ``User
  <user@example.com>``, an ``<addr>`` without a name ``<user@example.com>`` and a bare
  ``addr`` ``user@example.com``, the separators kept: a display name identifies its
  person as the address does (``scrub_display_names``);
- each link of a ``List-Unsubscribe`` value becomes ``<REDACTED>``, and so does the link
  wherever the message repeats it, in a string or a decoded ``body.data``, an HTML body's
  ``&amp;`` among its forms, since a link to leave a list names its subscriber
  (``LIST_UNSUBSCRIBE``); ``List-Id`` stays as given;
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
  one) is cut through by the text rewrite;
- in a send-as list (``settings.sendAs.list``, ``list_send_as``), each row's ``sendAsEmail``
  becomes a placeholder of its own, ``send-as-<n>@example.com`` numbered from 1 in the list's
  order, and so does the same address, compared without regard to case, wherever else the
  answer names it, a ``replyToAddress`` among them, so that a replay tells the rows apart and
  an alias from the primary; a ``displayName`` that is not empty becomes ``User``, a
  ``signature`` that is not empty ``Signature``, an ``smtpMsa``'s ``host``
  ``smtp.example.com``, and its ``username`` and ``password``, which Gmail never fills,
  ``REDACTED`` should they come; an empty name or signature stays empty, which tells a row
  without one, and the flags, the verification status and the relay's port and security mode
  stay as given.

Message and thread ids are kept: replay matches the path. A JSON answer the step changed
is written again as JSON (two-space indent, UTF-8), one it left alone as upstream sent
it. The step ends with ``check``, which searches the fixture's text, every decoded
string of a JSON body and every decoded ``body.data`` for the shape of what must never be
written: Google's token shapes (``ya29.``, ``1//``,
``GOCSPX-``, ``apps.googleusercontent.com``), also percent-decoded, an address other than
``user@example.com`` and a send-as placeholder, a ``<...@...>`` other than ``<n@example.com>`` and
``<user@example.com>``, a profile-picture URL, a token field whose value is not
``REDACTED``, a part's header
outside the allowlist, a link of ``List-Unsubscribe`` that is not ``<REDACTED>``, an
``attachmentId`` that is not ``att-<n>`` and a ``raw`` field, a request's that is exactly
``REDACTED`` aside; and in a send-as row, a ``sendAsEmail`` that is no placeholder, two rows
under one placeholder, and a name, a signature or a host other than its fixed word or empty,
and a relay's username or password that is not ``REDACTED``.
The step returns every value that it replaced, as it stood: a request's ``raw``, a token,
an address, a ``Name <addr>``, a Message-ID, a link to leave a list, an attachment id, a
picture's URL, a ``body.data``, a relay's username or password, and a send-as row's name,
signature and host, one that is empty or its fixed word already aside, and no header that
it left out, which ``check`` refuses by name. Core then refuses the exchange where one of
them still stands, as a plain substring in its letter case anywhere in the fixture, keys
and fixed words among it: a send-as name that is also a word of the answer, ``Alias`` in
``treatAsAlias``, refuses the recording. Any refusal means nothing is written and the exit
status is 1; it names what, never a value. Only the status, the method, the scrubbed URL,
the quota units and the id that a write's answer names are printed, so no send-as address
is.
"""

import argparse
import base64
import binascii
import dataclasses
import inspect
import json
import mimetypes
import os
import re
import sys
import types
import typing
from collections.abc import Awaitable, Callable, Generator, Iterator, Sequence
from email.utils import getaddresses
from pathlib import Path
from typing import Any, TypeGuard
from urllib.parse import parse_qsl, quote_plus, unquote_plus, urlencode

import httpx
from pydantic import BaseModel
from xippios.core import (
    AsyncClient,
    AuthError,
    InvalidRequestError,
    NotFoundError,
    RetryPolicy,
    XippiosError,
    sync,
)
from xippios.core.errors import IDEMPOTENT_METHODS
from xippios.core.testing import (
    REDACTED,
    Fixture,
    Scrub,
    fixture_from_response,
    fixture_path,
    fixture_text,
    send_once,
    write_fixture,
)

from xippios.google.mail import api, tasks, tasks_write
from xippios.google.mail._auth import CLIENT_ID_ENV, CLIENT_SECRET_ENV, TOKEN_URL
from xippios.google.mail._client import (
    BASE_URL,
    DEMO,
    TENANTS,
    account_config,
    client_for,
    refresh_auth,
)
from xippios.google.mail.models import OutgoingAttachment, SendAs, VerificationStatus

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
    "list_drafts": tasks.list_drafts_async,
    "get_draft": tasks.get_draft_async,
    "get_attachment": tasks.get_attachment_async,
    "get_label": tasks.get_label_async,
    "list_send_as": tasks.list_send_as_async,
}
"""The read tasks recorded through themselves, by name (fixture directory); module doc."""

WRITE_TASKS: dict[str, Callable[..., Awaitable[Any]]] = {
    "create_draft": tasks_write.create_draft_async,
    "update_draft": tasks_write.update_draft_async,
    "send_draft": tasks_write.send_draft_async,
    "delete_draft": tasks_write.delete_draft_async,
    "send_message": tasks_write.send_message_async,
    "trash_message": tasks_write.trash_message_async,
    "untrash_message": tasks_write.untrash_message_async,
    "modify_message": tasks_write.modify_message_async,
    "create_label": tasks_write.create_label_async,
    "update_label": tasks_write.update_label_async,
    "delete_label": tasks_write.delete_label_async,
}
"""The write tasks recorded through themselves, under the write safety rule (module doc)."""
RECORDED_TASKS = TASKS | WRITE_TASKS
MARK = "xippios-live"
"""The marker every message demo writes carries in its Subject, and every label in its name."""
COMPOSING = frozenset({"create_draft", "update_draft", "send_message"})
"""The write tasks that build a message: sent to demo's own address alone."""
MARKED_MESSAGES = frozenset({"modify_message", "trash_message", "untrash_message"})
"""The write tasks that change a message: only one whose Subject carries ``MARK``."""
MARKED_DRAFTS = frozenset({"update_draft", "send_draft", "delete_draft"})
"""The write tasks on a stored draft: only one whose Subject carries ``MARK``."""
NAMING_LABELS = frozenset({"create_label", "update_label"})
"""The write tasks that name a label: a ``name`` given carries ``MARK``."""
MARKED_LABELS = frozenset({"update_label", "delete_label"})
"""The write tasks on a stored label: only one whose name carries ``MARK``."""
RECIPIENTS = ("to", "cc", "bcc")
"""The address parameters, which the recorder fills and the command line never names."""
SENDER = "send_as_email"
"""The sender parameter of a composing task, which the recorder fills with ``--from-alias``
alone and the command line never names."""


def units_of(url: str, method: str = "GET") -> int | None:
    """The quota units of a Gmail call at ``url`` (``quota.md``); ``None`` for another one.

    ``messages.get`` costs 20, 60 with ``format`` ``full`` (its default) or ``raw``;
    ``threads.get`` 40, 120 with ``format`` ``full`` (its default); ``drafts.list`` 5,
    ``drafts.get`` 20, 60 with ``format`` ``full`` (its default), ``raw`` or ``html``;
    ``labels.get`` and ``settings.sendAs.list`` 1; the writes ``drafts.create`` 10,
    ``drafts.update`` 15, ``drafts.send`` 100, ``drafts.delete`` 10, ``messages.send`` 100,
    ``messages.modify`` 5, ``messages.trash`` 20, ``messages.untrash`` 5, ``labels.create``
    5, ``labels.delete`` 5 and ``labels.patch`` 5, which the page does not list: those of
    ``labels.update``, the same change.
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
            case ["labels"]:
                return 5
            case ["drafts", "send"] | ["messages", "send"]:
                return 100
            case ["messages", _, "modify"]:
                return 5
            case ["messages", _, "trash"]:
                return 20
            case ["messages", _, "untrash"]:
                return 5
        return None
    if method == "PUT":
        return 15 if len(segments) == 2 and segments[0] == "drafts" else None
    if method == "PATCH":
        return 5 if len(segments) == 2 and segments[0] == "labels" else None
    if method == "DELETE":
        match segments:
            case ["drafts", _]:
                return 10
            case ["labels", _]:
                return 5
        return None
    match segments:
        case ["profile"] | ["labels"] | ["labels", _] | ["settings", "sendAs"]:
            return 1
        case ["messages"] | ["drafts"]:
            return 5
        case ["drafts", _]:
            return 60 if form in ("full", "raw", "html") else 20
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


def attached_file(path: str) -> OutgoingAttachment:
    """The file at ``path`` as an attachment: its name, its media type and its content in base64.

    The media type is the one ``mimetypes`` knows for the file's extension, else
    ``application/octet-stream``.

    Raises:
        ValueError: No file stands at ``path``.
    """
    file = Path(path)
    if not file.is_file():
        raise ValueError(f"attachments takes the path of a file, not {path!r}")
    mime_type, _ = mimetypes.guess_type(file.name)
    return OutgoingAttachment(
        filename=file.name,
        mime_type=mime_type or "application/octet-stream",
        data=base64.b64encode(file.read_bytes()).decode("ascii"),
    )


def task_arguments(name: str, pairs: Sequence[tuple[str, str]]) -> dict[str, Any]:
    """The keyword arguments of task ``name`` from ``key=value`` pairs, typed by its signature.

    A ``list`` parameter collects its repeated pairs, ``attachments`` the files at their
    paths (``attached_file``), a ``bool`` takes ``true`` or ``false``, an ``int`` digits, a
    model, such as a label's ``LabelColor``, a JSON object;
    ``account`` is never one, the recorder's account is demo, and neither are a composing
    task's ``to``, ``cc``, ``bcc`` and ``send_as_email``, which it fills.

    Raises:
        ValueError: An unknown or repeated parameter, a value of the wrong kind, a file to
            attach that is not there or a required parameter missing.
    """
    fn = RECORDED_TASKS[name]
    hints = typing.get_type_hints(fn)
    filled = ("account", *RECIPIENTS, SENDER) if name in COMPOSING else ("account",)
    parameters = {
        key: p for key, p in inspect.signature(fn).parameters.items() if key not in filled
    }
    values: dict[str, Any] = {}
    for key, raw in pairs:
        if key not in parameters:
            raise ValueError(f"{name} takes {', '.join(parameters) or 'no parameter'}, not {key}")
        kind = _kind(hints[key])
        if key == "attachments":
            values.setdefault(key, []).append(attached_file(raw))
        elif kind is list:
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
        elif inspect.isclass(kind) and issubclass(kind, BaseModel):
            try:
                values[key] = kind.model_validate_json(raw)
            except ValueError:
                raise ValueError(f"{key} is a JSON object of {kind.__name__}") from None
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
    r'(?P<field>"(?:' + "|".join(TOKEN_FIELDS) + r')"\s*:\s*)"(?P<value>(?:[^"\\]|\\.)*)"'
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
    "Reply-To",
    "Sender",
    "List-Id",
    "List-Unsubscribe",
    "Content-Type",
    "MIME-Version",
)
"""The MIME headers a fixture keeps, on every part, compared without regard to case: those of
the decoded view (``_decode.HEADERS``) and the two that read a part."""
_ALLOWED = frozenset(name.lower() for name in HEADER_ALLOWLIST)
MESSAGE_ID_HEADERS = frozenset({"message-id", "in-reply-to", "references"})
"""The headers whose ids become ``<n@example.com>``, lower-cased."""
ADDRESS_HEADERS = frozenset({"from", "to", "cc", "bcc", "reply-to", "sender"})
"""The headers whose display names become ``User``, lower-cased."""
LIST_UNSUBSCRIBE = "list-unsubscribe"
"""The header whose links become ``<REDACTED>``, lower-cased: RFC 2369 writes each in angle
brackets, a ``mailto:`` or an ``https:`` link that names the subscriber."""
_NAMED_ADDRESS = re.compile(
    r'(?P<lead>(?:^|,)\s*)(?P<mailbox>(?P<name>"(?:[^"\\]|\\.)*"|[^,<>"]*?)\s*<[^<>]*>)'
)
"""One ``name <addr>`` of an address list, ``mailbox``: a quoted name, which may hold a
comma, or a plain one, then the address in angle brackets; ``lead`` the comma before it."""


def _sub(
    pattern: re.Pattern[str],
    replacement: Callable[[re.Match[str]], str],
    text: str,
    replaced: list[str] | None,
    group: str | int = 0,
) -> str:
    """``pattern.sub``, each match that it changed noted in ``replaced`` by its ``group``."""

    def noted(match: re.Match[str]) -> str:
        new = replacement(match)
        if replaced is not None and new != match.group(0):
            replaced.append(match.group(group))
        return new

    return pattern.sub(noted, text)


def scrub_display_names(value: str, replaced: list[str] | None = None) -> str:
    """An address header's value with every name and address made the placeholder's.

    ``Alice <a@x.org>, "Doe, John" <j@y.org>, <c@z.org>, d@w.org`` becomes ``User
    <user@example.com>, User <user@example.com>, <user@example.com>, d@w.org``, whose
    bare address the address scrub then makes ``user@example.com``. A value without an
    angle-bracketed address is returned as given. ``replaced`` collects each ``name <addr>``
    that changed, and never a name alone, which may stand elsewhere in the message by right.
    """

    def named(match: re.Match[str]) -> str:
        name = match["name"].strip()
        address = f"<{SCRUBBED_EMAIL}>" if name in ("", '""') else f"User <{SCRUBBED_EMAIL}>"
        return f"{match['lead']}{address}"

    return _sub(_NAMED_ADDRESS, named, value, replaced, "mailbox")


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
    """The module doc's list for one fixture's JSON: headers, ids, bodies, attachments.

    One instance per fixture, so a Message-ID and an attachment id get the same number
    wherever they appear in it, the URL included.

    Attributes:
        replaced: Each value the scrub replaced, as it stood: what core looks for in the
            rewritten fixture (``step``).
    """

    def __init__(self) -> None:
        self.replaced: list[str] = []
        self._message_ids: dict[str, int] = {}
        self._attachment_ids: dict[str, int] = {}
        self._links: list[str] = []
        self._send_as: dict[str, str] = {}

    def _noted(self, value: str, scrubbed: str) -> str:
        """``scrubbed``, with ``value`` noted as replaced where the two differ."""
        if scrubbed != value:
            self.replaced.append(value)
        return scrubbed

    def message_id(self, value: str) -> str:
        """``<n@example.com>`` for ``value``, an id in angle brackets, numbered from 1."""
        number = self._message_ids.setdefault(value, len(self._message_ids) + 1)
        return self._noted(value, f"<{number}@example.com>")

    def attachment_id(self, value: str) -> str:
        """``att-<n>`` for ``value``, an attachment id, numbered from 1."""
        number = self._attachment_ids.setdefault(value, len(self._attachment_ids) + 1)
        return self._noted(value, f"att-{number}")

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
        text = self.text(raw.decode("utf-8", "surrogateescape"))
        encoded = base64.urlsafe_b64encode(text.encode("utf-8", "surrogateescape")).decode()
        return self._noted(data, encoded if data.endswith("=") else encoded.rstrip("="))

    def text(self, text: str) -> str:
        """``text`` without a link to leave a list, an address or a profile picture's id."""
        for link in self._links:
            for form in (link, link.replace("&", "&amp;")):
                if form in text:
                    self.replaced.append(form)
                    text = text.replace(form, REDACTED)
        return scrub_avatars(scrub_emails(text, self.replaced, self._send_as), self.replaced)

    def send_as_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A send-as list: each address numbered first, then each row scrubbed.

        So an address that another row names, as its ``replyToAddress`` say, takes the
        placeholder of its own row wherever it stands.
        """
        for row in rows:
            address = row.get("sendAsEmail")
            if isinstance(address, str):
                placeholder = SEND_AS_EMAIL.format(len(self._send_as) + 1)
                self._send_as.setdefault(address.lower(), placeholder)
        return [self.send_as_row(row) for row in rows]

    def send_as_row(self, row: dict[str, Any]) -> dict[str, Any]:
        """One row: a name, a signature and a host as their fixed words, an SMTP login redacted.

        An empty name or signature stays empty, since Gmail tells by it a row without one.
        Each name, signature and host that the row held is noted as replaced, an empty one
        and one that is its fixed word already aside, so core refuses the fixture where it
        still stands (sdk-core ADR-0066, decision 2), and ``check`` holds each to its fixed
        word too. Core looks for a value as a plain substring anywhere in the fixture, so a
        name that is also a word of the answer, ``Alias`` in the key ``treatAsAlias``,
        refuses the recording: it fails closed.
        """
        fixed = {"displayName": SEND_AS_NAME, "signature": SEND_AS_SIGNATURE}
        scrubbed: dict[str, Any] = {}
        for key, value in row.items():
            if key in fixed and isinstance(value, str):
                scrubbed[key] = self._noted(value, fixed[key]) if value else value
            elif key == "smtpMsa" and isinstance(value, dict):
                scrubbed[key] = self.smtp_msa(value)
            else:
                scrubbed[key] = self.node(value)
        return scrubbed

    def smtp_msa(self, relay: dict[str, Any]) -> dict[str, Any]:
        """An ``smtpMsa``: its ``host`` ``SEND_AS_HOST``, a username or password ``REDACTED``.

        Each value replaced is noted, an empty host and ``SEND_AS_HOST`` itself aside.
        """
        scrubbed: dict[str, Any] = {}
        for key, value in relay.items():
            if key == "host" and isinstance(value, str):
                scrubbed[key] = self._noted(value, SEND_AS_HOST) if value else SEND_AS_HOST
            elif key in SMTP_SECRETS:
                self.replaced.extend(text for text in _strings(value) if text != REDACTED)
                scrubbed[key] = REDACTED
            else:
                scrubbed[key] = self.node(value)
        return scrubbed

    def unsubscribe(self, value: str) -> str:
        """A ``List-Unsubscribe`` value with each link ``<REDACTED>``; all of it without one."""
        links = [match.group(0)[1:-1] for match in _ANGLED.finditer(value)]
        if not links:
            return self._noted(value, REDACTED)
        self.replaced.extend(link for link in links if link != REDACTED)
        return ", ".join(f"<{REDACTED}>" for _ in links)

    def collect_links(self, decoded: Any) -> None:
        """Note the links of every ``List-Unsubscribe`` in ``decoded``, before any is scrubbed.

        So ``text`` redacts them wherever the message repeats them.
        """
        for item in _objects(decoded):
            headers = item.get("headers")
            if not _is_header_list(headers):
                continue
            for header in headers:
                value = header.get("value")
                if header["name"].lower() == LIST_UNSUBSCRIBE and isinstance(value, str):
                    found = (match.group(0)[1:-1] for match in _ANGLED.finditer(value))
                    self._links.extend(link for link in found if link and link != REDACTED)
        self._links.sort(key=len, reverse=True)  # a longer link first, so none is cut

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
            return self.text(node)
        if not isinstance(node, dict):
            return node
        scrubbed: dict[str, Any] = {}
        for key, value in node.items():
            if key == "raw":  # a whole message as base64url text: never recorded
                self.replaced.extend(text for text in _strings(value) if text != REDACTED)
                if sent:
                    scrubbed[key] = REDACTED
            elif key == "headers" and _is_header_list(value):
                scrubbed[key] = [self.header(item) for item in value if _allowed(item)]
            elif key == "data" and isinstance(value, str):
                scrubbed[key] = self.data(value)
            elif key == "attachmentId" and isinstance(value, str):
                scrubbed[key] = self.attachment_id(value)
            elif key == "sendAs" and _is_row_list(value):
                scrubbed[key] = self.send_as_rows(value)
            else:
                scrubbed[key] = self.node(value, sent=sent)
        return scrubbed

    def header(self, item: dict[str, Any]) -> dict[str, Any]:
        """One kept MIME header: its ids numbered, its names and addresses scrubbed."""
        value = item.get("value")
        name = str(item["name"]).lower()
        if isinstance(value, str) and name in MESSAGE_ID_HEADERS:
            return {**item, "value": self.header_value(value)}
        if isinstance(value, str) and name == LIST_UNSUBSCRIBE:
            return {**item, "value": self.unsubscribe(value)}
        if isinstance(value, str) and name in ADDRESS_HEADERS:
            item = {**item, "value": scrub_display_names(value, self.replaced)}
        return {key: self.node(field) for key, field in item.items()}

    def body(self, body: str, *, sent: bool = False) -> str:
        """A JSON body scrubbed and written again; any other text, or one unchanged, as is.

        ``sent`` says that it is a request's, as in ``node``.
        """
        try:
            decoded = json.loads(body)
        except ValueError:
            return body
        self.collect_links(decoded)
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


def _is_row_list(value: Any) -> TypeGuard[list[dict[str, Any]]]:
    """A list of JSON objects, as a send-as list's ``sendAs`` is."""
    return isinstance(value, list) and all(isinstance(item, dict) for item in value)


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
    parser.add_argument(
        "--from-alias",
        action="store_true",
        help=f"{', '.join(sorted(COMPOSING))}: send as demo's first accepted alias, read from "
        "users.settings.sendAs.list",
    )
    args = parser.parse_intermixed_args(argv)
    if args.from_alias and args.operation not in COMPOSING:
        parser.error(f"--from-alias is for {', '.join(sorted(COMPOSING))}")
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
        if args.operation in COMPOSING and SENDER in args.params:
            parser.error(
                "demo sends under its own addresses only: --from-alias sends as demo's alias, "
                "read from users.settings.sendAs.list; send_as_email is not a parameter"
            )
        try:
            args.task_arguments = task_arguments(args.operation, pairs)
        except ValueError as refused:
            parser.error(str(refused))
        if (
            args.operation in COMPOSING
            and MARK not in args.task_arguments["subject"]
            and not keeps_subject(args.operation, args.task_arguments)
        ):
            parser.error(f"every message demo writes carries {MARK} in its subject")
        named = args.task_arguments.get("name")
        if args.operation in NAMING_LABELS and named is not None and MARK not in named:
            parser.error(f"every label demo makes or names carries {MARK} in its name")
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


def keeps_subject(name: str, arguments: dict[str, Any]) -> bool:
    """Whether the task keeps the stored draft's subject, which then needs no ``MARK`` given.

    An ``update_draft`` with an empty ``subject`` that names no original keeps the draft's
    own subject, and ``prepare_write`` reads the draft and refuses one whose subject carries
    no ``MARK`` before the task runs. With an original named, an empty subject would take the
    original's, which no check reads.
    """
    return (
        name == "update_draft"
        and arguments.get("subject") == ""
        and arguments.get("in_reply_to_message_id") is None
    )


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
    answer = await api.get_profile(client_for(DEMO))
    return answer.payload.email_address


def alias_of(rows: Sequence[SendAs]) -> str | None:
    """The first address of ``rows`` that Gmail holds as an accepted alias.

    In the list's order, ``accepted`` and not the primary; ``None`` where it holds none.
    """
    return next(
        (
            row.send_as_email
            for row in rows
            if row.is_primary is not True and row.verification_status == VerificationStatus.ACCEPTED
        ),
        None,
    )


async def demo_alias_async() -> str | None:
    """Demo's alias, ``alias_of`` its send-as list, outside any recording; never printed.

    One ``settings.sendAs.list``, 1 unit, read at the moment the recorder records.
    """
    answer = await api.settings_send_as_list(client_for(DEMO))
    return alias_of(answer.payload.send_as)


async def draft_headers_async(draft_id: str) -> dict[str, list[str]]:
    """The headers of a draft's message, by lower-case name (``format=metadata``, 20 units).

    ``drafts.get`` takes no ``metadataHeaders``, so every header comes; the caller reads the
    Subject, To, Cc and Bcc.
    """
    answer = await api.drafts_get(client_for(DEMO), draft_id, format="metadata")
    message = answer.payload.message
    payload = message.payload if message is not None else None
    found: dict[str, list[str]] = {}
    for header in payload.headers if payload is not None else []:
        found.setdefault(header.name.lower(), []).append(header.value)
    return found


async def is_marked_async(message_id: str) -> bool:
    """Whether the message's Subject carries ``MARK`` (``format=metadata``, 20 units)."""
    answer = await api.messages_get(
        client_for(DEMO), message_id, format="metadata", metadata_headers=["Subject"]
    )
    payload = answer.payload.payload
    headers = payload.headers if payload is not None else []
    return any(h.name.lower() == "subject" and MARK in h.value for h in headers)


async def label_name_async(label_id: str) -> str:
    """The name of a label of demo's mailbox (``labels.get``, 1 unit), outside any recording."""
    answer = await api.labels_get(client_for(DEMO), label_id)
    return answer.payload.name


def prepare_write(
    name: str, arguments: dict[str, Any], *, from_alias: bool = False
) -> dict[str, Any]:
    """A write task's arguments under the write safety rule, checked before it runs.

    A draft to change, send or delete must carry ``MARK``, read first; a composing task is
    addressed to demo's own address alone (``to``), which ``self_only`` checks, and so is a
    draft to send, by the To, Cc and Bcc that it holds; with ``from_alias`` a composing task
    goes from demo's alias (``send_as_email``), the first that its send-as list holds as
    accepted and not as the primary, read after the profile; a message to modify or trash must
    carry ``MARK``, and so must the name of a label to change or delete, read first.

    Raises:
        ValueError: The rule refuses the recording; the message names why, never a value.
    """
    if name in MARKED_DRAFTS:
        headers = sync(draft_headers_async)(arguments["id"])
        print("checked: GET the draft's headers (20 quota units)")  # noqa: T201
        if not any(MARK in value for value in headers.get("subject", [])):
            raise ValueError(f"the draft's subject carries no {MARK}")
        if name == "send_draft":
            own = sync(demo_address_async)()
            print("checked: GET profile (1 quota unit)")  # noqa: T201
            try:
                self_only({key: headers.get(key, []) for key in RECIPIENTS}, own)
            except ValueError as refused:
                raise ValueError(f"the draft's {refused}") from None
    if name in COMPOSING:
        own = sync(demo_address_async)()
        print("checked: GET profile (1 quota unit)")  # noqa: T201
        arguments = {**arguments, "to": [own]}
        self_only(arguments, own)
        if from_alias:
            alias = sync(demo_alias_async)()
            print("checked: GET the send-as list (1 quota unit)")  # noqa: T201
            if alias is None:
                raise ValueError(
                    "demo's send-as list holds no alias that Gmail accepted beside the primary "
                    "address"
                )
            arguments = {**arguments, SENDER: alias}
    elif name in MARKED_MESSAGES:
        marked = sync(is_marked_async)(arguments["id"])
        print("checked: GET the message's Subject (20 quota units)")  # noqa: T201
        if not marked:
            raise ValueError(f"the message's subject carries no {MARK}")
    elif name in MARKED_LABELS:
        label = sync(label_name_async)(arguments["id"])
        print("checked: GET the label's name (1 quota unit)")  # noqa: T201
        if MARK not in label:
            raise ValueError(f"the label's name carries no {MARK}")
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


AVATAR = re.compile(
    r"(?P<head>https?://lh\d+\.googleusercontent\.com/a-?/)(?!REDACTED)[^\"'\s()<>&]+"
)
"""A Google account's profile-picture URL, its id after ``/a/``; ``REDACTED`` is kept."""


def scrub_avatars(text: str, replaced: list[str] | None = None) -> str:
    """``text`` with every profile-picture URL's id made ``REDACTED``."""
    return _sub(AVATAR, lambda match: f"{match['head']}{REDACTED}", text, replaced)


NUMBERED_ID = re.compile(r"\d+@example\.com")
"""The address part of a scrubbed Message-ID, ``<n@example.com>``, which stays as it is."""
SEND_AS_EMAIL = "send-as-{}@example.com"
"""The placeholder of a send-as list's n-th address, numbered from 1 in the list's order."""
SEND_AS_SHAPE = re.compile(r"send-as-\d+(?:@|%40)example\.com")
"""A send-as placeholder, which stays as it is wherever it stands."""
SEND_AS_NAME = "User"
"""A send-as row's ``displayName`` that is not empty, as a message's display names are."""
SEND_AS_SIGNATURE = "Signature"
"""A send-as row's ``signature`` that is not empty, an HTML text that names its person."""
SEND_AS_HOST = "smtp.example.com"
"""An ``smtpMsa``'s ``host``, the relay of an alias's own domain."""
SMTP_SECRETS = ("username", "password")
"""An ``smtpMsa``'s fields that Gmail never fills, ``REDACTED`` should one come."""


def scrub_emails(
    text: str, replaced: list[str] | None = None, known: dict[str, str] | None = None
) -> str:
    """``text`` with every e-mail address made ``user@example.com`` (``%40`` kept as such).

    A scrubbed Message-ID's ``n@example.com`` and a send-as placeholder are no address and
    are left alone. ``known`` gives an address, lower-cased, a placeholder of its own: a
    send-as address its ``send-as-<n>@example.com``.
    """

    def scrubbed(match: re.Match[str]) -> str:
        found = match.group(0)
        if NUMBERED_ID.fullmatch(found) or SEND_AS_SHAPE.fullmatch(found):
            return found
        address = (known or {}).get(found.replace("%40", "@").lower(), SCRUBBED_EMAIL)
        return address.replace("@", match["at"])

    return _sub(EMAIL, scrubbed, text, replaced)


def scrub_token_fields(text: str, replaced: list[str] | None = None) -> str:
    """``text`` with the value of every ``TOKEN_FIELDS`` field in raw JSON made ``REDACTED``."""
    return _sub(
        _TOKEN_FIELD, lambda match: f'{match["field"]}"{REDACTED}"', text, replaced, "value"
    )


def scrub_form(body: str, replaced: list[str] | None = None) -> str:
    """A form body with ``FORM_SECRETS`` made ``REDACTED`` by key, the other fields as sent.

    ``replaced`` collects each value that changed as it is and as the form encodes it.
    """
    pairs = parse_qsl(body, keep_blank_values=True)
    if replaced is not None:
        secret = [value for key, value in pairs if key in FORM_SECRETS and value != REDACTED]
        replaced.extend(form for value in secret for form in (value, quote_plus(value)))
    return urlencode([(key, REDACTED if key in FORM_SECRETS else value) for key, value in pairs])


def step(fixture: Fixture) -> tuple[Fixture, list[str]]:
    """The recorder's step, which core runs as ``rewrite=`` on each scrubbed exchange.

    ``rewrite``, then ``check`` on what it made, which refuses what must never be written by
    its shape; the values that ``rewrite`` replaced go back to core, which refuses the
    exchange where one of them still stands (sdk-core ADR-0066, decisions 1 and 2).

    Raises:
        ValueError: ``check`` found a leak; the message names what, never a value.
    """
    rewritten, replaced = rewrite(fixture)
    leaks = check(fixture_text(rewritten), rewritten)
    if leaks:
        raise ValueError("the fixture would hold " + "; ".join(leaks))
    return rewritten, replaced


def built(response: httpx.Response) -> Fixture:
    """The exchange as it is written: core's scrub with the secrets, ``step``, core's check.

    Raises:
        ValueError: Core's refusal or the step's; nothing may be written.
    """
    scrub = Scrub(secrets=secret_values(), response_secrets=answer_tokens)
    return fixture_from_response(response, scrub=scrub, rewrite=step)


def rewrite(fixture: Fixture) -> tuple[Fixture, list[str]]:
    """The fixture without what the module docstring's list names, and the values replaced.

    ``MessageScrub`` reads a JSON request body and the response body as JSON first, one
    instance for the fixture's URL and bodies, then the token fields and the addresses go
    from every location as text.
    """
    messages = MessageScrub()
    replaced = messages.replaced

    def text(value: str) -> str:
        return scrub_emails(scrub_token_fields(value, replaced), replaced)

    request = fixture.request
    body = request.body
    if body is not None and not request.body_base64:
        if (request.content_type or "").startswith("application/json"):
            body = messages.body(body, sent=True)  # a write's body: its raw is redacted
        body = text(body)
        if (request.content_type or "").startswith("application/x-www-form-urlencoded"):
            body = scrub_form(body, replaced)
    response = fixture.response
    rewritten = fixture.model_copy(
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
    return rewritten, list(dict.fromkeys(replaced))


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


def _unredacted_link(header: dict[str, Any]) -> bool:
    """Whether ``header`` is a ``List-Unsubscribe`` that holds anything but redacted links."""
    value = header.get("value")
    if str(header["name"]).lower() != LIST_UNSUBSCRIBE or not isinstance(value, str):
        return False
    if value == REDACTED:
        return False
    links = _ANGLED.findall(value)
    rest = _ANGLED.sub("", value).replace(",", "").strip()
    return not links or bool(rest) or any(link != f"<{REDACTED}>" for link in links)


def _send_as_leaks(row: dict[str, Any]) -> Iterator[str]:
    """What breaks the module doc's list in one send-as row, ``row`` holding ``sendAsEmail``."""
    address = row["sendAsEmail"]
    if not (isinstance(address, str) and SEND_AS_SHAPE.fullmatch(address) and "@" in address):
        yield "a send-as row whose sendAsEmail is not send-as-<n>@example.com"
    if row.get("displayName", "") not in ("", SEND_AS_NAME):
        yield f"a send-as displayName other than {SEND_AS_NAME}"
    if row.get("signature", "") not in ("", SEND_AS_SIGNATURE):
        yield f"a send-as signature other than {SEND_AS_SIGNATURE}"
    relay = row.get("smtpMsa")
    if isinstance(relay, dict):
        if relay.get("host", SEND_AS_HOST) != SEND_AS_HOST:
            yield f"an SMTP host other than {SEND_AS_HOST}"
        if any(relay.get(key, REDACTED) != REDACTED for key in SMTP_SECRETS):
            yield f"an SMTP username or password that is not {REDACTED}"


def _message_leaks(decoded: Any, url: str, *, sent: bool = False) -> tuple[list[str], list[str]]:
    """What breaks the module doc's list in a decoded JSON answer, and its decoded bodies' text.

    ``sent`` says that it is a request's, whose ``raw`` may be ``REDACTED`` and nothing else.
    """
    leaks: list[str] = []
    bodies: list[str] = []
    outside: set[str] = set()
    placeholders: list[str] = []
    for item in _objects(decoded):
        if "raw" in item and not (sent and item["raw"] == REDACTED):
            leaks.append("a raw field, a whole message")
        headers = item.get("headers")
        if _is_header_list(headers):
            outside.update(h["name"] for h in headers if not _allowed(h))
            if any(_unredacted_link(h) for h in headers):
                leaks.append(f"a link of List-Unsubscribe that is not <{REDACTED}>")
        data = item.get("data")
        if isinstance(data, str):
            try:
                bodies.append(_b64url_decode(data).decode("utf-8", "surrogateescape"))
            except binascii.Error:
                bodies.append(data)
        attachment = item.get("attachmentId")
        if isinstance(attachment, str) and not _ATTACHMENT_ID.fullmatch(attachment):
            leaks.append("an attachmentId that is not att-<n>")
        if "sendAsEmail" in item:
            leaks.extend(_send_as_leaks(item))
            if isinstance(item["sendAsEmail"], str):
                placeholders.append(item["sendAsEmail"].lower())
    if len(placeholders) != len(set(placeholders)):
        leaks.append("two send-as rows under one placeholder")
    if outside:
        leaks.append(f"a MIME header outside the allowlist ({', '.join(sorted(outside))})")
    if any(not _ATTACHMENT_ID.fullmatch(m["id"]) for m in _ATTACHMENT_PATH.finditer(url)):
        leaks.append("an attachment id in the path that is not att-<n>")
    return sorted(set(leaks)), bodies


def check(text: str, fixture: Fixture) -> list[str]:
    """What the fixture would leak, by name, never by value; empty when it may be written.

    A search by shape, which a value that no scrub was told of cannot pass: the credentials'
    (``TOKEN_SHAPES``), an address, a Message-ID. The credentials' values are core's to look
    for, in each of their encoded forms (sdk-core ADR-0066, decision 11).
    """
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
    for shape, what in TOKEN_SHAPES.items():
        if any(shape in item for item in texts):
            leaks.append(what)
    addresses = {match.group(0) for item in texts for match in EMAIL.finditer(item)}
    addresses = {
        address
        for address in addresses
        if not NUMBERED_ID.fullmatch(address) and not SEND_AS_SHAPE.fullmatch(address)
    }
    if addresses - {SCRUBBED_EMAIL, SCRUBBED_EMAIL.replace("@", "%40")}:
        leaks.append("an e-mail address other than user@example.com and send-as-<n>@example.com")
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


def exchange(args: argparse.Namespace) -> tuple[httpx.Response, int]:
    """The one request of the recording, whatever its final status; and its quota units.

    Sent once by core's ``send_once`` through the demo account's client, the token request
    without the client's auth.

    Raises:
        ValueError: An answer of a 1xx or a 3xx status, which core refuses.
    """
    client = client_for(DEMO)
    if args.operation == TOKEN:
        auth = refresh_auth(
            DEMO, key=GARBAGE_TOKEN if args.garbage_token or args.garbage_client else None
        )
        form = auth.token_form()
        if args.garbage_client:
            form.update(client_id=GARBAGE_CLIENT_ID, client_secret=GARBAGE_CLIENT_SECRET)
        accept = {"Accept": "application/json"}
        return send_once(client, TOKEN_URL, method="POST", data=form, headers=accept, auth=None), 0
    operation = OPERATIONS[args.operation]
    path = operation.path.format(**{name: args.params[name] for name in operation.path_params})
    query = {key: value for key, value in args.params.items() if key not in operation.path_params}
    bearer: dict[str, Any] = {"auth": _Bearer(GARBAGE_BEARER)} if args.garbage_bearer else {}
    response = send_once(
        client, path, method=operation.method, params=query or None, json=operation.body, **bearer
    )
    # A request without a valid bearer names no project to charge: no quota counted.
    return response, 0 if args.garbage_bearer else operation.units


def task_client(keep: Callable[[httpx.Response], None]) -> AsyncClient:
    """The client a task is recorded through: the demo account's, for one attempt.

    ``client_for("demo")`` checks that the account is declared; its configuration
    (``account_config``: base URL, pace, ``classify``, quota policy) is rebuilt with
    ``RetryPolicy(max_attempts=1)``, since a task sends through ``client.request`` and no
    send of core records a task (sdk-core ADR-0066, decision 9). ``keep`` is called with
    every response from the wire after the quota policy's own ``observe``.
    """
    client_for(DEMO)
    auth = refresh_auth(DEMO)
    config = account_config(auth)
    policy = config.observe

    def observe(response: httpx.Response) -> None:
        if policy is not None:
            policy(response)
        keep(response)

    config = dataclasses.replace(config, retry=RetryPolicy(max_attempts=1), observe=observe)
    return AsyncClient(config, auth=auth)


async def task_exchanges_async(
    name: str, arguments: dict[str, Any], responses: list[httpx.Response]
) -> None:
    """Run task ``name`` for demo through the recorder's client, each Gmail response kept.

    A write task's arguments have passed ``prepare_write``. ``responses`` gets every response
    as it comes, so the caller holds those that came before an error of the task too.

    The registry is emptied and handed the recorder's client as demo's
    (``TENANTS.client_for``), so the task's own ``client_for("demo")`` returns it; the
    recording refuses to run if it does not.

    Raises:
        RuntimeError: The task would not use the recorder's client.
        XippiosError: The task's own error, after the responses that came before it.
    """
    client = task_client(responses.append)
    TENANTS.reset()
    if TENANTS.client_for(DEMO, lambda _name: client) is not client or (
        client_for(DEMO) is not client
    ):
        raise RuntimeError("the task would not send through the recorder's client")
    await RECORDED_TASKS[name](DEMO, **arguments)


task_exchanges = sync(task_exchanges_async)


def _units(url: str, method: str = "GET") -> str:
    units = units_of(url, method)
    return "" if units is None else f" ({units} quota unit{'s' if units != 1 else ''})"


def answered_id(response: httpx.Response) -> str | None:
    """The ``id`` that a write's answer names, the draft's or the message's; else ``None``.

    Only an answer of 2xx to a write, a request of a method outside core's
    ``IDEMPOTENT_METHODS``, whose JSON object carries an ``id`` of letters, digits, ``-`` and
    ``_``: an id is no new disclosure, since a recording that succeeds keeps it.
    """
    if response.request.method in IDEMPOTENT_METHODS or not response.is_success:
        return None
    try:
        payload = response.json()
    except (ValueError, httpx.ResponseNotRead):
        return None
    found = payload.get("id") if isinstance(payload, dict) else None
    return found if isinstance(found, str) and _ID.fullmatch(found) else None


def sent_line(response: httpx.Response) -> str:
    """``sent: <method> <status> (<units>)``, and ``, id <id>`` where a write's answer names one."""
    spent = _units(str(response.request.url), response.request.method)
    found = answered_id(response)
    named = "" if found is None else f", id {found}"
    return f"sent: {response.request.method} {response.status_code}{spent}{named}"


OUTCOME_UNKNOWN = "its outcome is unknown"
"""What core's error of a write says where a 5xx came or the request failed in transit,
``The request was sent once and its outcome is unknown.`` (sdk-core ADR-0011, amendment
2026-11-24)."""
MAY_BE_APPLIED = (
    f'the write may have been applied: the search subject:"{MARK}" finds it, in:drafts for a draft'
)
"""The recorder's sentence where no answer names the write's id and it may have been applied."""
LABEL_MAY_BE_APPLIED = (
    f"the write may have been applied: list_labels names a label whose name carries {MARK}"
)
"""The same sentence for a write on a label, which no search of messages finds."""
REFUSED_READ = frozenset({400, 403, 404})
"""The statuses of a read task's answer that the recorder writes as the task's fixture."""


def is_refused_read(name: str, error: XippiosError, responses: list[httpx.Response]) -> bool:
    """Whether the read task ``name`` raised for Gmail's refusal, its last answer a 400, 403 or 404.

    Such an answer is recorded, so that a replay holds its class. A 403 of a spent quota is
    ``classify``'s ``RateLimitError`` and a 5xx core's ``UpstreamError``, failures that are not.
    """
    return (
        name in TASKS
        and isinstance(error, NotFoundError | InvalidRequestError | AuthError)
        and bool(responses)
        and responses[-1].status_code in REFUSED_READ
    )


def record_task(args: argparse.Namespace) -> int:
    """Record every Gmail exchange of a task, each checked before any is written.

    A write task passes ``prepare_write`` first, the write safety rule. Each response that came
    is printed by ``sent_line``, the id of a write's answer among it, those before the task's
    error too. A read task's 400, 403 or 404 is written as its fixture (``is_refused_read``); any
    other error writes nothing, and a confirmed write whose error leaves its outcome unknown
    prints ``MAY_BE_APPLIED``.
    """
    arguments = args.task_arguments
    responses: list[httpx.Response] = []
    error: XippiosError | None = None
    try:
        if args.operation in WRITE_TASKS:
            arguments = prepare_write(args.operation, arguments, from_alias=args.from_alias)
        task_exchanges(args.operation, arguments, responses)
    except ValueError as refused:  # the write safety rule; names why, never a value
        print(f"nothing written: {args.operation} refused: {refused}")  # noqa: T201
        return 1
    except XippiosError as raised:  # its message names the method and path, never a value
        error = raised
    for response in responses:
        print(sent_line(response))  # noqa: T201
    if error is not None:
        raised_line = f"{args.operation} raised {type(error).__name__}: {error}"
        if not is_refused_read(args.operation, error, responses):
            print(f"nothing written: {raised_line}")  # noqa: T201
            if args.operation in WRITE_TASKS and OUTCOME_UNKNOWN in str(error):
                labelled = args.operation in NAMING_LABELS | MARKED_LABELS
                print(LABEL_MAY_BE_APPLIED if labelled else MAY_BE_APPLIED)  # noqa: T201
            return 1
        print(f"{raised_line}; its answer is recorded")  # noqa: T201
    if not responses:
        print(f"nothing written: {args.operation} sent no Gmail request")  # noqa: T201
        return 1
    files: list[tuple[Path, Fixture]] = []
    for index, response in enumerate(responses, start=1):
        case = args.case if index == 1 else f"{args.case}_{index}"
        path = fixture_path(FIXTURES, args.operation, case)
        try:
            files.append((path, built(response)))
        except ValueError as refused:  # names what and where, never a value
            print(f"nothing written: {path.relative_to(ROOT)}: {refused}")  # noqa: T201
            return 1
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
    try:
        response, units = exchange(args)
    except ValueError as refused:  # a 1xx or a 3xx: core names the status, never a value
        print(f"not written {path.relative_to(ROOT)}: {refused}")  # noqa: T201
        return 1
    spent = f" ({units} quota unit{'s' if units != 1 else ''})" if units else ""
    try:
        fixture = built(response)
    except ValueError as refused:  # names what and where, never a value
        print(f"not written {path.relative_to(ROOT)}: {refused}")  # noqa: T201
        print(f"sent: {response.request.method} {response.status_code}{spent}")  # noqa: T201
        return 1
    write_fixture(fixture, path)
    print(f"{fixture.response.status} {fixture.request.method} {fixture.request.url}{spent}")  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
