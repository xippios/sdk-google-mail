"""The account registry for Gmail: one configured ``AsyncClient`` per account (conventions §6).

Gmail serves every mailbox under a grant of its own, an account's refresh token issued to
the operator's Desktop-app OAuth client (sdk-core ADR-0025). So there is no single client here:
every task takes ``account``, the name of an account declared in the environment, and
``client_for(account)`` returns that account's own client, with its own renewing bearer
(``RefreshTokenAuth``, ``_auth.py``), its own token bucket, its own quota policy and no
response cache.

The registry is core's ``Tenants``, ``TENANTS`` below; the environment is the contract
(conventions §7):

- ``GOOGLE_ACCOUNTS``: comma-separated names matching ``^[a-z0-9_]+$``, e.g. ``work,private``;
- per name, ``GOOGLE_<NAME>_REFRESH_TOKEN``, the name upper-cased
  (``GOOGLE_WORK_REFRESH_TOKEN``); ``TENANTS.var(name, "REFRESH_TOKEN")`` names it;
- ``GOOGLE_CLIENT_ID`` and ``GOOGLE_CLIENT_SECRET``, the OAuth client every account
  shares, read by the auth when it refreshes;
- the reserved account ``demo`` is never listed in ``GOOGLE_ACCOUNTS``: it exists when
  ``GOOGLE_DEMO_REFRESH_TOKEN`` is set. Fixtures, live tests and the fixture recorder use
  ``demo`` and nothing else.

The registry names this package's slug, ``google-mail``, so its errors name the source,
and its variables keep the prefix every Google source shares, ``GOOGLE`` (``var_prefix``;
sdk-core ADR-0025, amendment 2026-11-18, (b)); ``account`` is the task parameter that names an
account, declared once on the registry (``param``). ``TENANTS.names()`` lists the
declared accounts, ``TENANTS.require(account)`` refuses an undeclared one with
``InvalidRequestError`` (the caller's mistake), and a malformed list
is a ``ConfigError`` naming the variable, never a value (the operator's). The registry
keeps one client for each account until ``TENANTS.reset()``, so a renewed consent reaches a
running server at its next start. Nothing here spans accounts: ``TENANTS.names()`` returns
names only, never values.
"""

import dataclasses
import functools
import os
import re
from typing import Any

import httpx
from xippios.core import (
    AsyncClient,
    AuthError,
    ClientConfig,
    ConfigError,
    EnvVar,
    InvalidRequestError,
    NotFoundError,
    QuotaPolicy,
    RateLimit,
    RateLimitError,
    Tenants,
    XippiosError,
    request_description,
)

from xippios.google.mail._auth import (
    CONSENT_COMMAND,
    SCOPE_SETS,
    RefreshTokenAuth,
    scope_set_for,
    short_scope,
)
from xippios.google.mail._version import __version__

__all__ = [
    "BASE_URL",
    "DAILY_LIMIT_WAIT",
    "DEMO",
    "ENV_VARS",
    "QUOTA_REASONS",
    "QUOTA_WINDOW",
    "RATE_LIMIT",
    "RATE_LIMIT_WAIT",
    "SOURCE",
    "TENANTS",
    "account_config",
    "check_account",
    "classify",
    "client_for",
    "config",
    "quota_spent",
    "refresh_auth",
    "refused",
    "refused_after",
]

SOURCE = "google-mail"
BASE_URL = "https://gmail.googleapis.com/gmail/v1/users/me"
"""The authenticated user's resources: ``gmail/v1/users/{userId}`` with ``userId`` ``me``."""
ENV_VARS: tuple[EnvVar, ...] = (
    EnvVar("GOOGLE_ACCOUNTS", secret=False, required=False),
    EnvVar("GOOGLE_<NAME>_REFRESH_TOKEN", secret=True, required=True),
    EnvVar("GOOGLE_CLIENT_ID", secret=True, required=True),
    EnvVar("GOOGLE_CLIENT_SECRET", secret=True, required=True),
)
"""The variables the package reads, for a host (conventions §7; sdk-core ADR-0026, amendment
2026-11-18, point c): the account list, one refresh token per account, ``demo``'s
``GOOGLE_DEMO_REFRESH_TOKEN`` among them, and the OAuth client pair every account shares.
An ``EnvVar`` names a variable and reads none."""
# Paced under the limit upstream documents; CLAUDE.md gives both (sdk-core ADR-0033 decision 1).
# Upstream documents its limit in quota units, 6,000 a minute per user per project
# (docs/upstream/pages/quota.md), not in requests. The sustained pace, 60 a minute, keeps
# the calls of 100 units or fewer within it, 60 sends by messages.send or drafts.send, 100
# units each, spending 6,000. It can pass the quota twice: the burst lets 70 such sends
# through in a minute from idle, 7,000 units, and 51 full threads.get, what get_thread
# sends, spend 6,120. The QuotaPolicy below backs both.
RATE_LIMIT = RateLimit(per_minute=60, burst=10)
"""Per account, 60 a minute with bursts of 10, under upstream's per-user quota in units for
every call but the three above, ``messages.send``, ``drafts.send`` and a full
``threads.get``: ``client_for`` gives each account a client, and each client a token bucket
of its own, 10 requests at once, then one a second."""

QUOTA_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})
"""The reasons of upstream's HTTP 403 to a spent per-minute limit (``handle-errors.md``)."""
RATE_LIMIT_WAIT = 60.0
"""Seconds a 403 ``rateLimitExceeded`` or ``userRateLimitExceeded`` waits: the quota's
window is a minute, and upstream documents no ``Retry-After`` and no quota header, which no
recorded answer carries either (``docs/upstream/OBSERVED.md``)."""
DAILY_LIMIT_WAIT = 3600.0
"""Seconds a 403 ``dailyLimitExceeded`` waits, a project's limit the owner raises."""
QUOTA_WINDOW = 60.0
"""The quota policy's window: the per-minute quota, and a headerless 429's wait."""

DEMO = "demo"
"""The reserved account, declared by ``GOOGLE_DEMO_REFRESH_TOKEN`` alone and never listed."""

TENANTS = Tenants(
    SOURCE,
    var_prefix="GOOGLE",
    list_var="GOOGLE_ACCOUNTS",
    param="account",
    fields=("REFRESH_TOKEN",),
    reserved=(DEMO,),
)
"""Gmail's accounts, declared in the environment (sdk-core ADR-0025, D-b)."""


def check_account(account: str) -> None:
    """Stop a server bound to ``account`` at startup when its refresh token is unset.

    Core's ``main`` calls it after ``TENANTS.require``, so ``--account <name>`` fails before
    anything is served; the token itself is read on the first request.

    Raises:
        ConfigError: ``GOOGLE_<NAME>_REFRESH_TOKEN`` is unset or blank; the message names
            the variable and the consent command that prints the token, never a value.
    """
    variable = TENANTS.var(account, "REFRESH_TOKEN")
    if not os.environ.get(variable, "").strip():
        raise ConfigError(
            f"{variable} is not set; export the refresh token "
            f"{CONSENT_COMMAND} --account {account} printed",
            source=SOURCE,
        )


_READS = frozenset({"GET"})
"""The method of every read of Gmail that this package sends: core sends it again after a
renewal, and each method of a write wrapper, ``POST``, ``PUT``, ``PATCH`` and ``DELETE``, once
(sdk-core ADR-0011)."""
_SCOPE_PARAM = re.compile(r'(?:^|[\s,])scope="([^"]*)"')
"""The ``scope`` parameter of a ``WWW-Authenticate: Bearer`` challenge, space-separated."""


def refused(problem: str) -> InvalidRequestError:
    """The package's refusal of a call before any request, which says that nothing was sent.

    Every refusal that the package makes itself is worded here (conventions §5). It stands
    before the first request, the original's read of a reply and the token's renewal
    included.

    Args:
        problem: The first problem found, naming the argument and how to mend it, without a
            final stop, e.g. ``"limit is 0; show at least 1 message, or omit it"``.
    """
    return InvalidRequestError(f"{problem}. Nothing was sent.", source=SOURCE)


def refused_after(problem: str, sent: str) -> InvalidRequestError:
    """The package's refusal of a call after a request of it, which says what was sent.

    A task that learns only from its answer that the call cannot be served words what was sent
    itself (conventions §5), here beside ``refused``, so every refusal stands in this module.

    Args:
        problem: The problem, naming the argument and what the answer showed, without a final
            stop, e.g. ``"start is 3; thread t1 holds 3 messages, ..."``.
        sent: What was sent, a sentence, e.g. ``"The thread was read, one threads.get request
            of 120 quota units, and none of it is shown."``.
    """
    return InvalidRequestError(f"{problem}. {sent}", source=SOURCE)


def _error(response: httpx.Response) -> dict[str, Any] | None:
    """The ``error`` object of a Google JSON error body, else ``None``."""
    try:
        payload = response.json()
    except (ValueError, httpx.ResponseNotRead):
        return None
    error = payload.get("error") if isinstance(payload, dict) else None
    return error if isinstance(error, dict) else None


def _reason(response: httpx.Response) -> str | None:
    """The first ``error.errors[].reason`` of a Google JSON error body, e.g. ``authError``."""
    error = _error(response)
    items = error.get("errors") if error is not None else None
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        return None
    reason = items[0].get("reason")
    return reason if isinstance(reason, str) else None


def _gmail_said(response: httpx.Response, where: str) -> str | None:
    """``<where> answered HTTP <status> <reason>: <message>``, Gmail's words whole.

    ``None`` where the answer names no ``reason``, so that core's mapping words it; the
    ``message`` is left out where the answer holds none.
    """
    reason = _reason(response)
    if reason is None:
        return None
    message = (_error(response) or {}).get("message")
    said = f": {message.strip()}" if isinstance(message, str) and message.strip() else ""
    return f"{where} answered HTTP {response.status_code} {reason}{said}"


_GMAIL_PATH = httpx.URL(BASE_URL).path + "/"
"""The path that every Gmail request of the package starts with, ``/gmail/v1/users/me/``."""
_LIST_DRAFTS = "list_drafts (over MCP, the tool google_mail_list_drafts) lists the account's drafts"
_UNKNOWN: dict[str, tuple[str, str]] = {
    "message": (
        "No message of this id",
        "the id may belong to another account, and a draft's id is not the id of its message; "
        "list_messages (over MCP, the tool google_mail_list_messages) lists the account's "
        "messages",
    ),
    "thread": (
        "No thread of this id",
        "the id may belong to another account, and a thread is named by the thread_id that its "
        "messages carry; list_messages (over MCP, the tool google_mail_list_messages) lists them",
    ),
    "draft": (
        "No draft of this id",
        "the id may belong to another account, a draft's id is not the id of its message, and "
        f"a draft sent or deleted stands no more; {_LIST_DRAFTS}",
    ),
    "deletion": (
        "No draft of this id",
        "a deletion sent twice meets this, as do an id of another account and the id of a "
        f"draft's message; {_LIST_DRAFTS}",
    ),
    "label": (
        "No label of this id",
        "a label is named by its id, not by its name, a system label's in capitals such as "
        "INBOX, and the id may belong to another account; list_labels (over MCP, the tool "
        "google_mail_list_labels) lists the account's labels by id",
    ),
    "attachment": (
        "No such message or attachment",
        "the message's id may belong to another account, and an attachment's id is the "
        "attachment_id that get_message (over MCP, the tool google_mail_get_message) lists for "
        "its message",
    ),
}
"""What a 404 on a record's path says after Gmail's words, by the record: its subject, then
``stands in <account>: `` and what to check. Gmail's 404 cannot tell a record that is gone from
an id that never named one, so each names every cause that a caller can check."""


def _record_of(request: httpx.Request) -> str | None:
    """The key of ``_UNKNOWN`` for the record that ``request``'s path names by an id, if any.

    A message's attachment, a message, a thread, a draft, its deletion apart, and a label; the
    send of a draft names the draft in its body. Lists and the profile name none.
    """
    path = request.url.path
    if not path.startswith(_GMAIL_PATH):
        return None
    match path.removeprefix(_GMAIL_PATH).split("/"):
        case ["messages", _, "attachments", _]:
            return "attachment"
        case ["messages", "send"]:
            return None
        case ["messages", _] | ["messages", _, "modify" | "trash" | "untrash"]:
            return "message"
        case ["threads", _, *_]:
            return "thread"
        case ["drafts", "send"]:
            return "draft"
        case ["drafts", _]:
            return "deletion" if request.method == "DELETE" else "draft"
        case ["labels", _]:
            return "label"
    return None


_ATTACHMENT_NAMED = (
    "An attachment is named by its message's id and the attachment_id that get_message (over "
    "MCP, the tool google_mail_get_message) lists for that message"
)
_LABEL_NAMED = (
    "A label is named by its id, not by its name, a system label's in capitals such as INBOX, "
    "and list_labels (over MCP, the tool google_mail_list_labels) lists the account's labels "
    "by id"
)


def _what_to_check(request: httpx.Request, message: str) -> str | None:
    """What a 400 of Gmail on ``request`` says after Gmail's words, where the package knows it.

    Gmail answered an attachment id that names no attachment with HTTP 400 ``Invalid attachment
    token``, and ``labelIds`` of ``inbox`` and of ``Receipts``, which no label has as its id,
    with HTTP 400 ``Invalid label: <value>`` (``docs/upstream/OBSERVED.md``).
    ``messages.attachments.get`` takes no parameter but the two ids, so a 400 on its path is
    about them; a 400 of ``messages.list`` is about a label where Gmail's message says so.
    """
    if _record_of(request) == "attachment":
        return _ATTACHMENT_NAMED
    if request.url.path == f"{_GMAIL_PATH}messages" and message.startswith("Invalid label"):
        return _LABEL_NAMED
    return None


def _not_found(response: httpx.Response, where: str, named: str) -> NotFoundError | None:
    """Gmail's 404 in its own words, and what to check where the path names a record by id.

    ``None`` where the answer names no ``reason``, for core's mapping.
    """
    said = _gmail_said(response, where)
    if said is None:
        return None
    record = _record_of(response.request)
    if record is None:
        return NotFoundError(said, source=SOURCE)
    subject, check = _UNKNOWN[record]
    sentence = said if said.endswith((".", "!", "?")) else f"{said}."
    return NotFoundError(f"{sentence} {subject} stands in {named}: {check}.", source=SOURCE)


def _accepted_scopes(response: httpx.Response) -> list[str]:
    """The scopes a refused method accepts, from its ``WWW-Authenticate`` challenge.

    ``docs/upstream/OBSERVED.md`` holds the header, which no page documents.
    """
    match = _SCOPE_PARAM.search(response.headers.get("www-authenticate", ""))
    return match.group(1).split() if match is not None else []


def quota_spent(response: httpx.Response) -> float | None:
    """The quota policy's ``spent``: ``RATE_LIMIT_WAIT`` for a 403 on ``QUOTA_REASONS``.

    Upstream answers a spent per-minute limit with HTTP 403 and the reason
    ``rateLimitExceeded`` or ``userRateLimitExceeded`` and documents no quota header and no
    ``Retry-After`` (``handle-errors.md``), so the policy reads that body (sdk-core ADR-0037);
    ``None`` for every other response.
    """
    if response.status_code == 403 and _reason(response) in QUOTA_REASONS:
        return RATE_LIMIT_WAIT
    return None


def _granted_set(auth: RefreshTokenAuth | None) -> str | None:
    """The name in ``SCOPE_SETS`` of the set ``auth``'s last refresh granted, if it is one.

    ``read`` for ``gmail.readonly``, ``write`` for ``gmail.modify``; the widest set the
    grant holds whole, ``None`` without an auth, before a refresh or for another grant.
    """
    granted = auth.granted_scopes if auth is not None else None
    if not granted:
        return None
    held = [name for name, scopes in SCOPE_SETS.items() if set(scopes) <= granted]
    return held[-1] if held else None


def _scope_refusal(response: httpx.Response, auth: RefreshTokenAuth | None, where: str) -> str:
    """The re-consent message for upstream's refusal of a call the grant does not cover."""
    name = auth.account if auth is not None else "<name>"
    granted = auth.granted_scopes if auth is not None else None
    granted_text = (
        ", ".join(sorted(short_scope(scope) for scope in granted))
        if granted
        else "scopes this process has not seen"
    )
    accepted = _accepted_scopes(response)
    wanted = scope_set_for(accepted)
    head = f"{where} answered HTTP 403 insufficientPermissions: account {name} was granted"
    if wanted is None:
        listed = ", ".join(short_scope(scope) for scope in accepted) or "none named"
        return (
            f"{head} {granted_text}; this call takes one of {listed}, which no scope set of "
            f"{CONSENT_COMMAND} grants"
        )
    needs = ", ".join(short_scope(scope) for scope in SCOPE_SETS[wanted])
    return (
        f"{head} {granted_text}; this tool needs {needs}; re-run {CONSENT_COMMAND} "
        f"--account {name} --scopes {wanted}"
    )


def classify(
    response: httpx.Response, *, auth: RefreshTokenAuth | None = None
) -> XippiosError | None:
    """Gmail's error answers, documented or recorded, as taxonomy errors, else ``None``.

    The ``ClientConfig.classify`` hook (conventions §6): it sees every response before core's
    status mapping. Upstream's JSON error body names a ``reason`` in ``error.errors[0]`` and
    says in ``error.message`` what is wrong (``docs/upstream/pages/handle-errors.md``):

    - HTTP 400 with both, whatever the reason: ``InvalidRequestError`` with upstream's own
      message, which the page says to adjust the call by. The page names ``badRequest`` alone
      and says of the causes it lists there that "This list isn't exhaustive; other issues
      can cause a 400 error", so the shape decides. On an attachment's path, and on
      ``messages.list`` where Gmail's message starts ``Invalid label``, a sentence after
      Gmail's words says how the attachment or the label is named (``_what_to_check``).
    - HTTP 403 ``rateLimitExceeded`` or ``userRateLimitExceeded``: ``RateLimitError``
      with ``retry_after`` ``RATE_LIMIT_WAIT`` (60 s), the per-minute quota's window;
      the quota policy marks the account's quota spent for as long (``quota_spent``).
    - HTTP 403 ``dailyLimitExceeded``: ``RateLimitError`` with ``retry_after``
      ``DAILY_LIMIT_WAIT`` (3,600 s), the project's limit.
    - HTTP 403 ``domainPolicy``: ``AuthError``, the domain's administrators do not let
      the app reach Gmail.
    - HTTP 403 ``insufficientPermissions``, a call the account's grant does not cover:
      ``AuthError`` naming the scopes the account was granted and the scope set to
      re-consent with, ``...: account <name> was granted gmail.readonly; this tool needs
      gmail.modify; re-run xippios-google-mail-auth --account <name> --scopes write``
      (sdk-core ADR-0025, D-c). The shape is the recorded one
      (``docs/upstream/OBSERVED.md``), not the 401 ``authError`` the error page folds it
      into: ``status`` ``PERMISSION_DENIED`` and a
      ``WWW-Authenticate: Bearer error="insufficient_scope", scope="..."`` header listing
      the scopes the method accepts; the set to re-run with is the narrowest of
      ``SCOPE_SETS`` among them (``gmail.modify``, ``write``, for a write).
    - HTTP 403 of any other reason: ``AuthError`` with Gmail's ``reason`` and ``message``
      whole, ``<method> <path> answered HTTP 403 <reason>: <message>``.
    - HTTP 401 ``authError``, "Invalid Credentials": ``AuthError`` naming the account
      and the consent to re-run if the grant was revoked, with ``--scopes`` and the set
      the account's last refresh granted when that is one of ``SCOPE_SETS``. For a read it
      is the second refusal: ``RefreshTokenAuth`` refreshed the access token on the first and
      sent the read again. A write is sent once (sdk-core ADR-0011), so its 401 is the first:
      Gmail refused the token before it acted, the call can be sent again, and the next call
      refreshes first. The message says which, by the method.
    - HTTP 404: ``NotFoundError`` with Gmail's ``reason`` and ``message`` whole, and, where
      the path names a message, a thread, a draft, an attachment or a label by its id, a
      sentence that no such record stands in the account and what to check: the id may
      belong to another account, a draft's id is not its message's, a label is named by its
      id (``_UNKNOWN``). A draft's deletion says that a deletion sent twice meets it, since
      Gmail's 404 cannot tell a draft deleted from an id that never named one.

    A 429 keeps core's mapping, ``RateLimitError`` with upstream's ``Retry-After`` when
    it sends one; without one the quota policy holds the account's requests back for its
    ``QUOTA_WINDOW`` (60 s), the fallback. Everything else falls through (``None``): a 400
    in another shape is core's ``UpstreamError``, a 401 of another reason, or a 403 or 404
    that names no ``reason``, its ``AuthError`` or ``NotFoundError``. Messages name the
    method and the path, never the host or the query (conventions §5), and the account by
    name, never a token; the package's own words add no value of the mailbox.

    The granted scopes come from the account's auth: each account's client is built on
    ``account_config(auth)``, whose ``classify`` is this function bound to that client's
    ``RefreshTokenAuth`` (``functools.partial(classify, auth=auth)``), so the scopes named
    are those of the refresh answer whose access token the refused request carried
    (``RefreshTokenAuth.granted_scopes``). Called without ``auth``, the message names
    ``<name>`` and no scopes.

    Args:
        response: A response, read in full.
        auth: The account's auth, bound by ``account_config``.
    """
    status = response.status_code
    if status not in (400, 401, 403, 404):
        return None
    reason = _reason(response)
    where = request_description(response)
    if status == 400:
        message = (_error(response) or {}).get("message")
        if reason is None or not isinstance(message, str) or not message.strip():
            return None
        answered = f"{where} answered HTTP 400 {reason}: {message}"
        check = _what_to_check(response.request, message)
        if check is not None:
            sentence = answered if answered.endswith((".", "!", "?")) else f"{answered}."
            answered = f"{sentence} {check}."
        return InvalidRequestError(answered, source=SOURCE)
    named = f"account {auth.account}" if auth is not None else "the account"
    if status == 404:
        return _not_found(response, where, named)
    if status == 403 and reason in QUOTA_REASONS:
        return RateLimitError(
            f"{where} answered HTTP 403 {reason}: {named} spent Gmail's per-minute quota; "
            f"retry in {RATE_LIMIT_WAIT:g} s",
            retry_after=RATE_LIMIT_WAIT,
            source=SOURCE,
        )
    if status == 403 and reason == "dailyLimitExceeded":
        return RateLimitError(
            f"{where} answered HTTP 403 dailyLimitExceeded: the project's Gmail quota is spent; "
            f"retry in {DAILY_LIMIT_WAIT:g} s or raise the quota in the Cloud project",
            retry_after=DAILY_LIMIT_WAIT,
            source=SOURCE,
        )
    if status == 403 and reason == "domainPolicy":
        return AuthError(
            f"{where} answered HTTP 403 domainPolicy: the policy of {named}'s domain does "
            "not let this app reach Gmail; its administrator has to allow the app",
            status=status,
            source=SOURCE,
        )
    if status == 403 and reason == "insufficientPermissions":
        return AuthError(_scope_refusal(response, auth, where), status=status, source=SOURCE)
    if status == 401 and reason == "authError":
        name = auth.account if auth is not None else "<name>"
        granted = _granted_set(auth)
        scopes = f" --scopes {granted}" if granted is not None else ""
        refusal = (
            ", also after one refresh"
            if response.request.method in _READS
            else " and did nothing, so the call can be sent again; the next one refreshes the "
            "token first"
        )
        return AuthError(
            f"{where} answered HTTP 401 authError: Gmail refused {named}'s access token"
            f"{refusal}; if the account's grant was revoked, re-run "
            f"{CONSENT_COMMAND} --account {name}{scopes} and set "
            f"{TENANTS.var(name, 'REFRESH_TOKEN')}",
            status=status,
            source=SOURCE,
        )
    if status == 403:
        said = _gmail_said(response, where)
        return None if said is None else AuthError(said, status=status, source=SOURCE)
    return None


config = ClientConfig(
    source=SOURCE,
    version=__version__,
    base_url=BASE_URL,
    rate_limit=RATE_LIMIT,
    cache=None,
    classify=classify,
)
"""The configuration every account's client starts from (``account_config``).

No response cache: answers are mailbox data, fetched when asked for.
"""


def account_config(auth: RefreshTokenAuth) -> ClientConfig:
    """``config`` for the account ``auth`` signs for: its ``classify`` and its quota policy.

    ``classify`` is bound to ``auth``, so the scope refusal names that account's granted
    scopes. A ``QuotaPolicy`` of its own is installed (sdk-core ADR-0033, decisions 1 and 4;
    sdk-core ADR-0037): no quota header is read (upstream documents none), ``spent`` reads the 403
    of a spent per-minute quota (``quota_spent``) and ``window`` is ``QUOTA_WINDOW``, so
    an account request in that minute waits out what is left of it when that is 30 s or
    less, core's bound, and is otherwise refused with ``RateLimitError`` without sending.
    The policy sees the responses of the account's Gmail requests; the token request runs
    inside the auth flow and is neither held back nor observed (``RefreshTokenAuth``).
    """
    policy = QuotaPolicy(
        limit_header=None,
        remaining_header=None,
        window=QUOTA_WINDOW,
        spent=quota_spent,
        source=SOURCE,
    )
    return policy.install(
        dataclasses.replace(config, classify=functools.partial(classify, auth=auth))
    )


def refresh_auth(account: str, *, key: str | None = None) -> RefreshTokenAuth:
    """The renewing bearer of ``account``, on ``GOOGLE_<NAME>_REFRESH_TOKEN`` (or ``key``)."""
    return RefreshTokenAuth(
        TENANTS.var(account, "REFRESH_TOKEN"), account=account, key=key, source=SOURCE
    )


def _build(account: str) -> AsyncClient:
    """A new client for ``account``: its auth, its classify, its quota policy, its bucket.

    Called by ``TENANTS.client_for`` on first use, and again only after ``TENANTS.reset()``;
    the refresh token is read on the first request.
    """
    auth = refresh_auth(account)
    return AsyncClient(account_config(auth), auth=auth)


def client_for(account: str) -> AsyncClient:
    """The configured client of ``account``, built on first use and then reused.

    Each account has its own client: its renewing bearer, its token bucket
    (``RATE_LIMIT``), its quota policy and no response cache. The refresh token is read
    from ``GOOGLE_<NAME>_REFRESH_TOKEN`` on the first request, so a declared account whose
    variable was emptied fails then, with ``ConfigError``. The registry keeps one client for
    each account until ``TENANTS.reset()``, the one way to a new client
    (``Tenants.client_for``): the access token held stays in use until it lapses or Gmail
    refuses it, and the exchange after that reads the variable again. A running server reads
    a renewed consent at its next start, since its environment is that of its start.

    Raises:
        InvalidRequestError: ``account`` is not declared.
        ConfigError: ``GOOGLE_ACCOUNTS`` is malformed.
    """
    return TENANTS.client_for(account, _build)
