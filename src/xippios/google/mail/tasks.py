"""Task functions, the public API: the adapters serve ``__all__`` (conventions §2).

``/add-endpoint`` adds them.

``account: str`` is the first, required parameter of every task: the name of a declared
account (``demo``, ``work``), whose client (``_client.client_for``) the task hands to the
endpoint wrappers. No task spans accounts. The one exception is ``list_accounts``, the
package's tenant list (core's ``list_task``): no argument, the declared
accounts' names only, so an agent can form valid calls.

``meta.endpoint`` is the operation's id in the discovery document
(``gmail.users.getProfile``), ``meta.tenant`` the account the data came from, by name
(sdk-core ADR-0036, decision 5), and ``meta.request`` holds ``account`` plus the parameters sent,
under upstream's names (``labelIds``, ``maxResults``, ``format``), and a parameter the
task applies itself under its own name (``include_html``, ``start``, ``limit``); never a
body. ``meta.retrieved_at`` is when the answer arrived; ``search_messages``, which reads each
message it shows, states the oldest of its answers. Gmail publishes no release time or
identifier for a mailbox, so ``published_at`` and ``vintage`` stay empty, and it reports no
count of what a query matches, only ``resultSizeEstimate``, an estimate, so ``meta.total``
stays ``None`` (sdk-core ADR-0034). ``meta.notes`` stays empty but for the notes on a part:
``get_thread``'s on a part that ends before the thread does and ``get_message``'s on a part
that ends before the text does, each naming the length and the ``start`` to resume with, and
the note of ``get_thread`` and ``get_draft`` on a text cut to what their answer carries, which
names ``get_message`` for the rest; a list's next page is its ``next_page_token``, which stays
on the data under upstream's name (conventions §4).

The message tasks return projections (conventions §3): ``get_message`` and ``get_thread``
the decoded view of sdk-core ADR-0025 and this package's ADR-0002
(``_decode.decode_message``), whose faithful MIME tree stays on the wrapper's ``Message``,
``get_draft`` a ``DecodedDraft``, the draft's id beside
that view of its message, ``search_messages`` a ``SearchPage`` of one ``SearchRow`` per
message, and ``get_attachment`` an ``AttachmentContent``, one attachment's content as
``_decode.decode_attachment`` reads it (this package's ADR-0002, decision 3 (a)).
``list_drafts`` and ``list_messages`` return upstream's page as it comes, ``list_labels``
upstream's labels and ``get_label`` upstream's label with its counts.
"""

import json
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any

from pydantic_core import to_jsonable_python
from xippios.core import Result, ResultCap, ResultMeta, ValidationError, list_task, sync

from xippios.google.mail import api
from xippios.google.mail._client import SOURCE, TENANTS, client_for, refused, refused_after
from xippios.google.mail._decode import (
    decode_attachment,
    decode_message,
    decode_snippet,
    header_value,
)
from xippios.google.mail.api.drafts_get import ENDPOINT as DRAFTS_GET
from xippios.google.mail.api.drafts_list import ENDPOINT as DRAFTS_LIST
from xippios.google.mail.api.get_profile import ENDPOINT as GET_PROFILE
from xippios.google.mail.api.labels_get import ENDPOINT as LABELS_GET
from xippios.google.mail.api.labels_list import ENDPOINT as LABELS_LIST
from xippios.google.mail.api.messages_attachments_get import ENDPOINT as ATTACHMENTS_GET
from xippios.google.mail.api.messages_get import ENDPOINT as MESSAGES_GET
from xippios.google.mail.api.messages_list import ENDPOINT as MESSAGES_LIST
from xippios.google.mail.api.threads_get import ENDPOINT as THREADS_GET
from xippios.google.mail.models import (
    AttachmentContent,
    DecodedDraft,
    DecodedMessage,
    Label,
    ListDraftsResponse,
    ListMessagesResponse,
    Message,
    Profile,
    SearchPage,
    SearchRow,
)

__all__ = [
    "get_attachment",
    "get_draft",
    "get_label",
    "get_message",
    "get_profile",
    "get_thread",
    "list_accounts",
    "list_drafts",
    "list_labels",
    "list_messages",
    "search_messages",
]

# A task named here is Python-only: no tool, no route; the adapters skip it
# (sdk-core ADR-0040, decision 4).
BULK_TASKS: frozenset[str] = frozenset()

MCP_CAPS: Mapping[str, ResultCap] = {
    # A message is no list: over the default 64 KB core returns the result's first 64 KB
    # as a preview after "result is <n> bytes, over the cap of 65536; " and this note
    # (sdk-core ADR-0038). The task answers a part of the text, the longest that fits this
    # cap, so only an answer whose headers or attachments' list alone pass it comes back so
    # (this package's ADR-0002, decision 3 (e)).
    "get_message": ResultCap(
        note=(
            "the preview is the first 64 KB of the result, since its headers or its list of "
            "attachments alone pass the cap and leave no room for a part of its text; read the "
            "message in a mail client"
        )
    ),
    # A draft is no list either: the task cuts its text to what this cap carries, so only a
    # draft whose headers or attachments' list alone pass it comes back as the preview.
    "get_draft": ResultCap(
        note=(
            "the preview is the first 64 KB of the result, since the draft's headers or its "
            "list of attachments alone pass the cap and leave no room for a part of its text; "
            "read the draft in a mail client"
        )
    ),
    # An attachment is no list: over the default 64 KB core returns the result's first 64 KB
    # as a preview with this note (sdk-core ADR-0038). The task cuts nothing and takes no
    # start, so no part of its text or base64 follows, where a message's text is read in
    # parts (this package's ADR-0002, decision 3 (e)).
    "get_attachment": ResultCap(
        note=(
            "the preview is the first 64 KB of the result, so a long attachment's text or "
            "base64 is cut; open the attachment in a mail client; there is no start to "
            "resume with"
        )
    ),
    # A thread's messages can pass the default 64 KB; the note names the two parameters
    # that page through it, and core's cut ends "; resume with start=<start + shown>"
    # from meta.request's start (conventions §8, sdk-core ADR-0038, decision 3). The task
    # cuts a text to what its row carries, so a row passes the cap alone only where its
    # headers or attachments' list leave no room for a part of its text (this package's
    # ADR-0002, decision 3 (e)).
    "get_thread": ResultCap(
        note=(
            "page through the thread with start and limit; a message's text cut to what its "
            "row carries reads on with google_mail_get_message from the start that meta.notes "
            "names, and a message whose headers or list of attachments alone pass the cap, "
            "leaving no room for a part of its text, is read in a mail client"
        )
    ),
    # A search's page returns whole, since a cut by its rows would keep the next_page_token
    # of its last row, past the rows cut: a byte bound of its own, the row bound unchanged
    # (sdk-core ADR-0038, decision 4; conventions §8). 160 KiB holds 23 rows of 7,123 bytes
    # each: a recorded row is 475 bytes as compact JSON, which leaves about 6,600 bytes for
    # To and Cc, some 165 named addresses of 40 bytes as JSON writes them. Gmail bounds a
    # message it sends at 500 recipients (docs/upstream/pages/quota.md) and states no bound on
    # a header it receives, so a page past the bound is cut, and the note says to ask for
    # fewer. No offset pages the cut answer, since a second run reads Gmail again (sdk-core
    # ADR-0061, decision 9).
    "search_messages": ResultCap(
        max_bytes=160 * 1024,
        note=(
            "the page's next_page_token follows its last row, not the last row shown: call "
            "again with a smaller max_results and every other argument unchanged, to see each "
            "row before you page on"
        ),
    ),
}
"""Per-tool result caps, keyed by the task function's name (conventions §8, sdk-core ADR-0038)."""

MCP_INSTRUCTIONS = (
    "Gmail via xippios. Tools are read-only. google_mail_list_accounts lists the configured "
    "accounts; every other tool takes account, the name of one of them, and an unknown name "
    "is answered with the declared ones. Call the list tools (google_mail_list_*) first to "
    "find valid values, then query."
)
"""The read server's instructions, which core's ``ToolSet.from_tasks`` reads (sdk-core
ADR-0063, decision 7)."""
MCP_BOUND_INSTRUCTIONS = (
    "Gmail via xippios. Tools are read-only. Call the list tools (google_mail_list_*) first to "
    "find valid values, then query."
)
"""Those of a server bound to one account, which core ends with the account's sentence."""
MCP_LOOPBACK_ONLY = True
"""The read server reaches every declared mailbox and carries no authentication, so core
holds it to loopback as it holds a write server (sdk-core ADR-0025, D-a)."""

SEARCH_MAX_RESULTS = 23
"""The most messages ``search_messages`` shows: one list and 23 reads, 24 requests and
5 + 20 x 23 = 465 quota units, about two dozen requests a call (conventions §8; sdk-core
ADR-0061, decision 8)."""
# The bound is the task's, so it holds for every caller, Python, MCP and HTTP alike
# (sdk-core ADR-0001: no logic in an adapter).
SEARCH_HEADERS = ["From", "To", "Cc", "Subject", "Date"]
"""The ``metadataHeaders`` ``search_messages`` asks for, the five a ``SearchRow`` shows."""
LIST_MAX_RESULTS = 500
"""The most ids a page of ``list_messages`` or ``list_drafts`` holds: ``maxResults`` of
``users.messages.list`` and ``users.drafts.list`` in ``docs/upstream/discovery.json``, "The
maximum allowed value for this field is 500"."""


def _check_page_size(task: str, max_results: int | None, items: str) -> None:
    """Refuse a ``max_results`` outside 1 to ``LIST_MAX_RESULTS`` before any request.

    0.4.0 sent any value on (https://github.com/xippios/sdk-core/issues/657: a call refused now
    and answered before is breaking).
    """
    if max_results is not None and not 1 <= max_results <= LIST_MAX_RESULTS:
        raise refused(
            f"max_results is {max_results}; {task} takes 1 to {LIST_MAX_RESULTS} {items} a "
            "page, Gmail's bound, or none for Gmail's default of 100"
        )


CUT_NOTE_ROOM = 512
"""The bytes that ``get_thread`` keeps beside a row for the note of core's cap on a cut list,
``"showing <k> of <n> rows (cap: ...); "``, the tool's note and the ``start`` to resume with,
some 200 to 235 bytes for the thread's cap with its key, so a page of one row and that note
fits the cap (sdk-core ADR-0038; this package's ADR-0002, decision 3 (e))."""


def _size(value: Any) -> int:
    """The bytes of ``value`` as core's result cap counts them.

    Its JSON value, written compact and as UTF-8, a lone surrogate as its three bytes, as
    ``xippios.core.mcp.cap_result`` writes and counts a task's result (sdk-core ADR-0038).
    The MCP extra, which holds that function, is optional, so the count is written here.
    """
    text = json.dumps(to_jsonable_python(value), ensure_ascii=False, separators=(",", ":"))
    return len(text.encode("utf-8", "surrogatepass"))


def _longest(most: int, fits: Callable[[int], bool]) -> int | None:
    """The largest count from 1 to ``most`` that ``fits``, or ``None`` where 1 does not.

    ``fits`` holds for every count below one that it holds for: an answer only grows with
    the characters it shows. A character takes at least one byte of the answer, so a caller
    bounds ``most`` by the bytes that it has room for.
    """
    low, high = 0, most + 1  # fits(low) holds, or low is 0; fits(high) fails, or high is past
    while high - low > 1:
        middle = (low + high) // 2
        if fits(middle):
            low = middle
        else:
            high = middle
    return low or None


def _meta(
    account: str,
    endpoint: str,
    params: Mapping[str, Any],
    *,
    retrieved_at: datetime | None,
    notes: list[str] | None = None,
) -> ResultMeta:
    """``meta`` of a task's result: ``account`` as the tenant and first in ``request``.

    ``retrieved_at`` is the client's time of the answer (``Answer.retrieved_at``), the oldest
    where a task reads several (conventions §4). ``None`` is now: for a write that read
    nothing before it, whose answer core's ``post_json`` gives without a time, and for the
    preview of one. ``notes`` are the sentences the task says about its answer, none by
    default (conventions §4).
    """
    when = {} if retrieved_at is None else {"retrieved_at": retrieved_at}
    return ResultMeta(
        source=SOURCE,
        endpoint=endpoint,
        request={"account": account, **params},
        tenant=account,
        notes=notes or [],
        **when,
    )


MESSAGE_ID = "a message's id, e.g. '19a0b0c0d0e0f001'"
THREAD_ID = "a thread's id, e.g. '19a0b0c0d0e0f001'"
DRAFT_ID = "a draft's id, e.g. 'r-1234567890123456789'"
ATTACHMENT_ID = (
    "an attachment's id, the attachment_id that get_message lists (over MCP, the tool "
    "google_mail_get_message)"
)
LABEL_ID = "a label's id, e.g. 'Label_1' or 'INBOX'"
"""What a refusal says of an ``id`` that names no message, thread, draft, attachment or label
(``_check_id``)."""


def _check_id(name: str, value: object, what: str) -> str:
    """``value`` when it can name a record; the refusal says that ``name`` is ``what``.

    An id is a segment of the request's path. An empty one leaves the path of the list, and
    ``.`` and ``..`` are dropped from a URL's path, so the request would reach another
    operation than the one asked for. Every task that takes an id checks it here, the write
    tasks too, before the account's client is asked for.
    """
    if not isinstance(value, str) or value.strip() in ("", ".", ".."):
        raise refused(f"{name} is {what}, not {value!r}")
    return value


LIST_ACCOUNTS_DOC = """List the Gmail accounts this server can reach, by name.

On a server that serves every declared account, every other tool takes one of these names
as ``account`` to choose the mailbox it reads, e.g. ``demo`` or ``work``; on a server
started with ``--account`` the tools act on that one account and this list shows it
alone. Only names come back, never an address, a token or another value; an empty list
means that no account is declared where the server runs.
"""

list_accounts = list_task(TENANTS, name="list_accounts", doc=LIST_ACCOUNTS_DOC)
"""The declared accounts' names; ``meta.source`` the registry's, ``meta.tenant`` ``None``."""


async def _read_profile(account: str) -> tuple[Profile, datetime]:
    """The profile of ``account`` as ``get_profile`` shows it, and when it was read.

    One ``users.getProfile``, 1 quota unit, which the previews of ``create_draft``,
    ``update_draft`` and ``send_message`` send too, to show the address that Gmail sets as
    From (sdk-core ADR-0050, decision 2).
    """
    answer = await api.get_profile(client_for(account))
    return answer.payload, answer.retrieved_at


async def get_profile_async(account: str) -> Result[Profile]:
    """Get an account's Gmail profile: its address, message and thread counts, history id.

    ``email_address`` is the mailbox's address, ``messages_total`` and ``threads_total``
    count every message and thread in it, and ``history_id`` is the id of the mailbox's
    current history record. One call, one quota unit.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
    """
    profile, read_at = await _read_profile(account)
    return Result(data=profile, meta=_meta(account, GET_PROFILE, {}, retrieved_at=read_at))


get_profile = sync(get_profile_async)


async def list_labels_async(account: str) -> Result[list[Label]]:
    """List the labels of an account's mailbox, the system labels and the user's own.

    Each label's ``id`` is what ``label_ids`` of ``google_mail_list_messages`` and
    ``google_mail_search_messages`` takes (``INBOX``, ``UNREAD``, ``Label_1``), ``name``
    its display name, ``type`` ``system`` or ``user``. One call, one quota unit.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
    """
    labels, read_at = await _read_labels(account)
    return Result(data=labels, meta=_meta(account, LABELS_LIST, {}, retrieved_at=read_at))


list_labels = sync(list_labels_async)


async def _read_labels(account: str) -> tuple[list[Label], datetime]:
    """The labels of ``account`` as ``list_labels`` shows them, and when they were read.

    One ``labels.list``, 1 quota unit, which the preview of ``modify_message`` sends too, so a
    label id that the mailbox lacks is refused there before any write, and so do
    ``list_messages`` and ``search_messages`` after an answer without messages
    (``_check_label_ids``).
    """
    answer = await api.labels_list(client_for(account))
    return answer.payload.labels, answer.retrieved_at


async def _check_label_ids(account: str, label_ids: list[str], listed: str) -> None:
    """After an answer without messages, refuse a label id that no label of ``account`` has.

    Gmail answers some label ids that no label has as it answers a label without messages,
    with no ``messages``, ``Label_0000000000`` among them, and refuses others itself, with HTTP
    400, ``inbox`` and ``Receipts`` among them (``docs/upstream/OBSERVED.md``). After the empty
    answer the labels are read once, one ``labels.list`` of 1 quota unit, and compared with the
    ids as given. No label is looked up by its name.

    Args:
        account: The account the list was read from.
        label_ids: The ids the list was sent, e.g. ``["INBOX", "Label_1"]``.
        listed: What the list request was, a clause, e.g. ``"The messages were listed"``.

    Raises:
        InvalidRequestError: An id that no label has, the first, after both requests.
    """
    labels, _ = await _read_labels(account)
    held = {label.id for label in labels}
    lacking = next((each for each in label_ids if each not in held), None)
    if lacking is not None:
        raise refused_after(
            f"label_ids holds {lacking!r}, which no label of account {account} has as its id; "
            "a label is named by its id, not by its name, a system label's in capitals such as "
            "INBOX, and list_labels (over MCP, the tool google_mail_list_labels) lists the "
            "label ids",
            f"{listed}, a messages.list of 5 quota units that matched no message, and the "
            "mailbox's labels read, a labels.list of 1.",
        )


async def _read_label(account: str, id: str) -> tuple[Label, datetime]:
    """The label ``id`` of ``account`` as ``get_label`` shows it, and when it was read.

    One ``labels.get``, 1 quota unit, which the previews of ``update_label`` and
    ``delete_label`` send too, so a label that does not exist is refused there as here, by
    Gmail's answer (sdk-core ADR-0050, decision 2).
    """
    answer = await api.labels_get(client_for(account), id)
    return answer.payload, answer.retrieved_at


async def get_label_async(account: str, id: str) -> Result[Label]:
    """Read one label of an account: its name, its message and thread counts, its colour.

    ``messages_total`` and ``messages_unread`` count the messages that carry the label,
    ``threads_total`` and ``threads_unread`` its conversations; ``color`` is a user label's
    text and background colour, ``None`` where it has none; ``type`` is ``system`` or
    ``user``. ``google_mail_list_labels`` lists every label without its counts. One call, one
    quota unit.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        id: The label's ``id``, e.g. ``"Label_1"``, or a system label's, e.g. ``"INBOX"``
            or ``"UNREAD"``, as ``google_mail_list_labels`` lists them; not its name.

    Raises:
        InvalidRequestError: ``id`` is empty, ``.`` or ``..``, before any request.
    """
    _check_id("id", id, LABEL_ID)
    label, read_at = await _read_label(account, id)
    return Result(data=label, meta=_meta(account, LABELS_GET, {"id": id}, retrieved_at=read_at))


get_label = sync(get_label_async)


async def list_messages_async(
    account: str,
    *,
    q: str | None = None,
    label_ids: list[str] | None = None,
    max_results: int | None = None,
    page_token: str | None = None,
    include_spam_trash: bool = False,
) -> Result[ListMessagesResponse]:
    """List the ids of an account's messages that match a query, one page at a time.

    Ids only: each item is a message's ``id`` and ``thread_id``, for
    ``google_mail_get_message`` and ``google_mail_get_thread``;
    ``google_mail_search_messages`` shows sender, subject and date too. It returns one
    page; pass ``page_token`` from ``next_page_token`` for the next; the mailbox is
    unbounded, so no call collects every page. ``result_size_estimate`` is upstream's
    estimate of the matches, not a count. One call, five quota units; where ``label_ids`` is
    given and the page holds no message, a second, the labels read for 1 unit, so at most 2
    requests in 8 attempts, retries counted. ``google_mail_get_label`` reads a label's true
    count of messages and threads.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        q: A query in Gmail's own search syntax, sent verbatim, e.g.
            ``"from:alice@example.com newer_than:7d"``, ``"is:unread has:attachment"`` or
            ``"subject:invoice after:2026/01/01"``; omitted, every message matches.
        label_ids: Label ids every message must carry, e.g. ``["INBOX"]`` or
            ``["INBOX", "UNREAD"]``: ids, not names, a system label's in capitals, as
            ``google_mail_list_labels`` lists them. Gmail refuses some ids that no label has
            itself, a system label's in lowercase among them; others it answers as a page
            without messages, and there the labels are read once more, one request of 1 quota
            unit, and an id that no label has is refused.
        max_results: Ids per page, from 1 to 500, e.g. ``10``; upstream's default 100.
        page_token: The ``next_page_token`` of the previous page, for the next page.
        include_spam_trash: ``True`` lists messages in SPAM and TRASH too.

    Raises:
        InvalidRequestError: ``max_results`` is below 1 or above 500, before any request;
            Gmail refused a label id, by its answer; or the page holds no message and a label
            id names no label of the account, after the read of the labels.
    """
    _check_page_size("list_messages", max_results, "ids")
    answer = await api.messages_list(
        client_for(account),
        q=q,
        label_ids=label_ids,
        max_results=max_results,
        page_token=page_token,
        include_spam_trash=include_spam_trash or None,
    )
    if label_ids and not answer.payload.messages:
        await _check_label_ids(account, label_ids, "The messages were listed")
    sent = {
        "q": q,
        "labelIds": label_ids,
        "maxResults": max_results,
        "pageToken": page_token,
        "includeSpamTrash": include_spam_trash or None,
    }
    return Result(
        data=answer.payload,
        meta=_meta(account, MESSAGES_LIST, sent, retrieved_at=answer.retrieved_at),
    )


list_messages = sync(list_messages_async)


def _row(message: Message) -> SearchRow:
    """``message``, a ``format=metadata`` answer with ``SEARCH_HEADERS``, as a search shows it.

    Its snippet's HTML entities are decoded (this package's ADR-0002, decision 3 (d)).
    """
    headers = message.payload.headers if message.payload is not None else []
    return SearchRow.project(
        message,
        snippet=decode_snippet(message.snippet),
        from_=header_value(headers, "From"),
        to=header_value(headers, "To"),
        cc=header_value(headers, "Cc"),
        subject=header_value(headers, "Subject"),
        date=header_value(headers, "Date"),
    )


async def _read_row(account: str, id: str) -> tuple[SearchRow, datetime]:
    """The message ``id`` of ``account`` as ``search_messages`` shows it, and when it was read.

    One ``messages.get`` with ``format=metadata`` and ``SEARCH_HEADERS``, 20 quota units, the
    request that ``search_messages`` sends for each message it shows. The previews of
    ``modify_message``, ``trash_message`` and ``untrash_message`` send it too, so a message
    that does not exist is refused there as here, by Gmail's answer (sdk-core ADR-0050,
    decision 2).
    """
    read = await api.messages_get(
        client_for(account), id, format="metadata", metadata_headers=SEARCH_HEADERS
    )
    return _row(read.payload), read.retrieved_at


async def search_messages_async(
    account: str,
    q: str,
    *,
    label_ids: list[str] | None = None,
    max_results: int = 20,
    page_token: str | None = None,
    include_spam_trash: bool = False,
) -> Result[SearchPage]:
    """Search an account's messages, a page at a time, with each match's headers and labels.

    Each match's sender, To, Cc, subject, date, labels, time, size and snippet, in the order
    upstream lists them, at most ``max_results``, 23 at most: one list request, 5 quota
    units, and one request per message, 20 units each, so at most 24 requests in 96
    attempts, retries counted, and 465 of the 6,000 units an account may spend in a minute.
    A search with ``label_ids`` that finds no message reads the labels once, 1 unit: 2
    requests in 8 attempts. It returns one page; pass ``page_token`` from
    ``next_page_token`` for the next, and no call collects every page.
    ``google_mail_get_message`` reads a message found, by ``id``.
    ``result_size_estimate`` is upstream's estimate of the matches, not a count;
    ``google_mail_get_label`` reads a label's true count of messages and threads.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        q: A query in Gmail's own search syntax, sent verbatim, e.g.
            ``"from:alice@example.com newer_than:7d"``, ``"subject:invoice"`` or
            ``"is:unread label:work"``.
        label_ids: Label ids every message must carry, e.g. ``["INBOX"]``: ids, not
            names, a system label's in capitals, as ``google_mail_list_labels`` lists them.
            Gmail refuses some ids that no label has itself, a system label's in lowercase
            among them; where the search finds no message, the labels are read once more, one
            request of 1 quota unit, and an id that no label has is refused.
        max_results: How many messages to show, from 1 to 23, e.g. ``10``; default 20,
            smaller than upstream's default of 100, since each message shown takes one more
            request.
        page_token: The ``next_page_token`` of the previous page, for the next page.
        include_spam_trash: ``True`` searches the messages in SPAM and TRASH too.

    Raises:
        InvalidRequestError: ``max_results`` is below 1 or above 23, before any request;
            Gmail refused a label id, by its answer; or the search finds no message and a
            label id names no label of the account, after the read of the labels.
    """
    if not 1 <= max_results <= SEARCH_MAX_RESULTS:
        raise refused(
            f"max_results is {max_results}; search_messages shows 1 to {SEARCH_MAX_RESULTS} "
            "messages a page, each read by a request of its own, so ask for fewer and take "
            "the next page with page_token, or page through the ids with list_messages "
            "(over MCP, the tool google_mail_list_messages)"
        )
    client = client_for(account)
    found = await api.messages_list(
        client,
        q=q,
        label_ids=label_ids,
        max_results=max_results,
        page_token=page_token,
        include_spam_trash=include_spam_trash or None,
    )
    if label_ids and not found.payload.messages:
        await _check_label_ids(account, label_ids, "The messages were searched")
    oldest = found.retrieved_at
    rows = []
    for ref in found.payload.messages:
        read = await api.messages_get(
            client, ref.id, format="metadata", metadata_headers=SEARCH_HEADERS
        )
        oldest = min(oldest, read.retrieved_at)
        rows.append(_row(read.payload))
    sent = {
        "q": q,
        "labelIds": label_ids,
        "maxResults": max_results,
        "pageToken": page_token,
        "includeSpamTrash": include_spam_trash or None,
        "format": "metadata",
        "metadataHeaders": SEARCH_HEADERS,
    }
    page = SearchPage(
        messages=rows,
        next_page_token=found.payload.next_page_token,
        result_size_estimate=found.payload.result_size_estimate,
    )
    return Result(data=page, meta=_meta(account, MESSAGES_LIST, sent, retrieved_at=oldest))


search_messages = sync(search_messages_async)


def _characters(count: int) -> str:
    return f"{count} {'character' if count == 1 else 'characters'}"


def _holds(view: DecodedMessage) -> str:
    """What the text of ``view`` holds, and its HTML where it carries one.

    E.g. ``message m1's text holds 9 characters and its html 20``.
    """
    held = f"message {view.id}'s text holds {_characters(len(view.text or ''))}"
    return held if view.html is None else f"{held} and its html {len(view.html)}"


def _part(text: str | None, start: int, stop: int) -> str | None:
    return None if text is None else text[start:stop]


async def get_message_async(
    account: str,
    id: str,
    *,
    include_html: bool = False,
    start: int = 0,
    limit: int | None = None,
) -> Result[DecodedMessage]:
    """Read one message of an account: its headers, its text and its attachments' names.

    ``headers`` holds From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To,
    References, Reply-To, Sender, List-Id and List-Unsubscribe as the message gives them,
    ``text`` the message's plain text, or the text of its HTML version where it has no plain
    one, ``text_from`` naming which, ``text/plain`` or ``text/html`` (``None`` with
    neither), ``attachments`` each attachment's file name, type and size, not its content;
    ``html`` the HTML version, only when asked for. A message whose answer fits the result
    cap, 65,536 bytes of JSON, comes whole; a longer text comes in parts, the most that fits,
    which ``start`` and ``limit`` pick, of ``html`` too: a part that ends before the text
    does says in ``meta.notes`` how long the text is and the ``start`` to resume with. One
    call, 60 quota units, whatever part is shown.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        id: The message's ``id``, e.g. ``"19a0b0c0d0e0f001"``, from
            ``google_mail_list_messages`` or ``google_mail_search_messages``.
        include_html: ``True`` returns the HTML version in ``html`` as well, its markup, for
            a message whose plain text is poor; it makes the answer longer.
        start: The first character of ``text`` to show, and of ``html`` where it is asked
            for, counted from 0; e.g. ``0``, or the ``start`` a part's note names.
        limit: The most characters to show from ``start``, e.g. ``1000``; omitted, all that
            fit. A part shows fewer where no more fit, and its note says so.

    Raises:
        InvalidRequestError: ``id`` is empty, ``.`` or ``..``, ``start`` is below 0 or
            ``limit`` below 1, before any request; or ``start`` is past 0 and at or past the
            end of the text, and of ``html`` where it is asked for, after the one request,
            naming their lengths.
    """
    _check_id("id", id, MESSAGE_ID)
    if start < 0:
        raise refused(f"start is {start}; it counts the characters of the text from 0")
    if limit is not None and limit < 1:
        raise refused(f"limit is {limit}; show at least 1 character, or omit it")
    answer = await api.messages_get(client_for(account), id, format="full")
    whole = decode_message(answer.payload, endpoint=MESSAGES_GET, include_html=include_html)
    end = max(len(whole.text or ""), len(whole.html or ""))
    # start 0 is never refused, so a message without a text answers as 0.4.0 answered it.
    if start and start >= end:
        raise refused_after(
            f"start is {start}; {_holds(whole)}, counted from 0, so start is "
            f"{'0' if end == 0 else f'below {end}'}",
            "The message was read, one messages.get request of 60 quota units, and none of it "
            "is shown.",
        )
    wanted = end - start if limit is None else min(limit, end - start)
    sent = {
        "id": id,
        "format": "full",
        "include_html": include_html,
        "start": start,
        "limit": limit,
    }

    def part(shown: int) -> Result[DecodedMessage]:
        # One window cuts the text and the HTML, so one start resumes both. A part short of
        # the end says so, worded as get_thread words a part of a thread, and says where the
        # cap made it shorter than asked; meta.total stays empty (conventions §4, §8).
        stop = start + shown
        view = whole.model_copy(
            update={"text": _part(whole.text, start, stop), "html": _part(whole.html, start, stop)}
        )
        notes: list[str] = []
        if stop < end:
            held = _holds(whole)
            shows = f"{shown}" if whole.html is None else f"at most {shown} of each"
            fit = ", as many as fit under the result cap" if shown < wanted else ""
            notes.append(
                f"{held[0].upper()}{held[1:]}, of which this answer shows {shows} from "
                f"start={start}{fit}; resume with start={stop}."
            )
        meta = _meta(account, MESSAGES_GET, sent, retrieved_at=answer.retrieved_at, notes=notes)
        return Result(data=view, meta=meta)

    # The part is the longest that fits the cap of the tool, measured on this answer as core
    # counts it; where not one character fits beside the headers, the part is all that was
    # asked for, and core's preview carries the tool's note (this package's ADR-0002,
    # decision 3 (e); sdk-core ADR-0038).
    cap = MCP_CAPS["get_message"].max_bytes
    whole_part = part(wanted)
    if _size(whole_part) <= cap:
        return whole_part
    shown = _longest(min(wanted - 1, cap), lambda count: _size(part(count)) <= cap)
    return whole_part if shown is None else part(shown)


get_message = sync(get_message_async)


def _cut_note(view: DecodedMessage, shown: int, task: str) -> str:
    """The note of ``task`` on the text of ``view`` cut to its first ``shown`` characters.

    It names the message by its id and says what ``task`` answers of its text, never what
    this answer shows, so it stays true where core's cap drops the message's row from a
    thread's answer and keeps the notes as the task wrote them (sdk-core ADR-0038; this
    package's ADR-0002, decision 3 (e)).
    """
    return (
        f"Message {view.id}'s text holds {_characters(len(view.text or ''))}, of which {task} "
        f"answers the first {shown}; get_message (over MCP, the tool google_mail_get_message) "
        f"reads the rest from start={shown}."
    )


def _with_text(view: DecodedMessage, shown: int) -> DecodedMessage:
    return view.model_copy(update={"text": (view.text or "")[:shown]})


def _longest_text(view: DecodedMessage, room: int) -> int | None:
    """The most characters of the text of ``view``, short of all, whose row fits ``room``.

    ``room`` counts bytes as core does; ``None`` where not one character fits.
    """
    most = min(len(view.text or "") - 1, room)
    return _longest(most, lambda count: _size(_with_text(view, count)) <= room)


def _fit_rows(
    views: list[DecodedMessage], envelope: Callable[[list[str]], Result[list[DecodedMessage]]]
) -> tuple[list[DecodedMessage], list[str]]:
    """``views`` with each text cut to what its row carries, and the notes that say so.

    Called for an answer past the thread's cap alone, which core cuts by its rows. A row
    carries what fits the cap beside the answer's ``meta``, the notes of the rows cut among
    them, and ``CUT_NOTE_ROOM``, measured as core counts it: the answer with no row,
    ``envelope`` of the notes, plus the row's own bytes, since a list's JSON grows by its
    rows' JSON. The notes are counted first with each text's whole length, which no cut
    length passes, so each row still fits beside the notes as they come out. A row that does
    not fit with even one character of its text stays whole, as core's note then says.
    """
    room = MCP_CAPS["get_thread"].max_bytes - CUT_NOTE_ROOM
    long: set[int] = set()
    while True:
        counted = [
            _cut_note(views[i], len(views[i].text or ""), "get_thread") for i in sorted(long)
        ]
        bare = _size(envelope(counted))
        over = {i for i, view in enumerate(views) if view.text and bare + _size(view) > room}
        if over <= long:
            break
        long |= over
    rows, notes = list(views), []
    for i in sorted(long):
        shown = _longest_text(views[i], room - bare)
        if shown is not None:
            rows[i] = _with_text(views[i], shown)
            notes.append(_cut_note(views[i], shown, "get_thread"))
    return rows, notes


async def get_thread_async(
    account: str, id: str, *, start: int = 0, limit: int | None = None
) -> Result[list[DecodedMessage]]:
    """Read a conversation of an account: its messages, in upstream's order, as text.

    Each message as ``google_mail_get_message`` shows it, its HTML version left out:
    headers, text with ``text_from`` and attachments' names. ``start`` and ``limit`` read a
    long thread in parts; a part that ends before the thread does says in ``meta.notes`` how
    many messages the thread holds, the part asked for and the ``start`` to resume with, a
    cut answer's note says where to resume in its place, and a ``start`` past the last
    message is refused, naming how many the thread holds. A thread whose answer fits the
    result cap, 65,536 bytes of JSON, comes whole; past it, a text is cut to what its row
    carries, with a note that names ``google_mail_get_message`` and the ``start`` for the
    rest. One call, 120 quota units, whatever part is shown.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        id: The thread's ``id``, a message's ``thread_id``, e.g.
            ``"19a0b0c0d0e0f001"``.
        start: The first message to show, counted from 0 in the thread's order; e.g.
            ``0`` or ``5``.
        limit: How many messages to show from ``start``, e.g. ``5``; omitted, every
            message from ``start`` on.

    Raises:
        InvalidRequestError: ``id`` is empty, ``.`` or ``..``, ``start`` is below 0 or
            ``limit`` below 1, before any request; or ``start`` is at or past the number of
            the thread's messages, after the one request, naming that number.
    """
    _check_id("id", id, THREAD_ID)
    if start < 0:
        raise refused(f"start is {start}; it counts messages from 0")
    if limit is not None and limit < 1:
        raise refused(f"limit is {limit}; show at least 1 message, or omit it")
    answer = await api.threads_get(client_for(account), id, format="full")
    count = len(answer.payload.messages)
    if start >= count:
        raise refused_after(
            f"start is {start}; thread {id} holds {count} "
            f"{'message' if count == 1 else 'messages'}, counted from 0, so start is below "
            f"{count}",
            "The thread was read, one threads.get request of 120 quota units, and none of it "
            "is shown.",
        )
    end = None if limit is None else start + limit
    views = [
        decode_message(message, endpoint=THREADS_GET)
        for message in answer.payload.messages[start:end]
    ]
    # A part short of the end says so, worded as core's cut note words a resume; meta.total
    # stays empty, since Gmail reports no count (conventions §4). Over MCP core's cap may
    # cut the part after this note is written and keeps meta as written, its own note
    # resuming at start plus the rows shown, so this note names the part asked for and
    # leaves the resume after a cut to that note (sdk-core ADR-0038).
    notes = (
        [
            f"Thread {id} holds {count} messages, and this part asks for {limit} of them "
            f"from start={start}; resume with start={end}, or, where the answer is cut, as "
            "its note says."
        ]
        if end is not None and end < count
        else []
    )
    sent = {"id": id, "format": "full", "start": start, "limit": limit}

    def envelope(cut: list[str]) -> Result[list[DecodedMessage]]:
        meta = _meta(
            account, THREADS_GET, sent, retrieved_at=answer.retrieved_at, notes=notes + cut
        )
        return Result(data=[], meta=meta)

    # An answer that fits the cap comes whole, as in 0.4.0. Past it, each row fits the cap
    # alone beside the room for core's note, so core's cut by rows shows at least one a call,
    # and a text cut to what its row carries is named by its message, after the part's note
    # (this package's ADR-0002, decision 3 (e)).
    whole: Result[list[DecodedMessage]] = Result(data=views, meta=envelope([]).meta)
    if _size(whole) <= MCP_CAPS["get_thread"].max_bytes:
        return whole
    rows, cut = _fit_rows(views, envelope)
    return Result(data=rows, meta=envelope(cut).meta)


get_thread = sync(get_thread_async)


async def list_drafts_async(
    account: str,
    *,
    q: str | None = None,
    max_results: int | None = None,
    page_token: str | None = None,
    include_spam_trash: bool = False,
) -> Result[ListDraftsResponse]:
    """List the drafts of an account that match a query, one page at a time, by id.

    Each item is a draft's ``id``, for ``google_mail_get_draft``, with its message's ``id``
    and ``thread_id`` alone. It returns one page; pass ``page_token`` from
    ``next_page_token`` for the next; no call collects every page.
    ``result_size_estimate`` is upstream's estimate of the matches, not a count. One call,
    five quota units.
    ``google_mail_get_label`` reads a label's true count of messages and threads, ``DRAFT``'s too.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        q: A query in Gmail's own search syntax, sent verbatim, e.g.
            ``"subject:invoice"`` or ``"to:alice@example.com"``; omitted, every draft
            matches.
        max_results: Drafts per page, from 1 to 500, e.g. ``10``; upstream's default 100.
        page_token: The ``next_page_token`` of the previous page, for the next page.
        include_spam_trash: ``True`` lists drafts in SPAM and TRASH too.

    Raises:
        InvalidRequestError: ``max_results`` is below 1 or above 500, before any request.
    """
    _check_page_size("list_drafts", max_results, "drafts")
    answer = await api.drafts_list(
        client_for(account),
        q=q,
        max_results=max_results,
        page_token=page_token,
        include_spam_trash=include_spam_trash or None,
    )
    sent = {
        "q": q,
        "maxResults": max_results,
        "pageToken": page_token,
        "includeSpamTrash": include_spam_trash or None,
    }
    return Result(
        data=answer.payload,
        meta=_meta(account, DRAFTS_LIST, sent, retrieved_at=answer.retrieved_at),
    )


list_drafts = sync(list_drafts_async)


async def _read_draft(
    account: str, id: str, *, include_html: bool = False
) -> tuple[DecodedDraft, datetime]:
    """The draft ``id`` of ``account`` as ``get_draft`` shows it, and when it was read.

    One ``drafts.get`` with ``format=full``, 60 quota units, which the previews of
    ``update_draft``, ``send_draft`` and ``delete_draft`` send too, so a draft that does not
    exist is refused there as here, by Gmail's answer (sdk-core ADR-0050, decision 2).
    ``include_html`` decodes its HTML part too, which ``send_draft``'s preview names.

    Raises:
        ValidationError: Gmail answered a draft without its message.
    """
    answer = await api.drafts_get(client_for(account), id, format="full")
    message = answer.payload.message
    if message is None:
        raise ValidationError(
            f"{DRAFTS_GET} answered draft {id} without its message", raw=None, source=SOURCE
        )
    view = decode_message(message, endpoint=DRAFTS_GET, include_html=include_html)
    return DecodedDraft(id=answer.payload.id, message=view), answer.retrieved_at


async def get_draft_async(account: str, id: str) -> Result[DecodedDraft]:
    """Read one draft of an account: its id and its message's headers, text and attachments.

    ``id`` is the draft's own; ``message`` shows its message as ``google_mail_get_message``
    does, its HTML version left out: the ids, the labels, ``DRAFT`` among them, From, To,
    Cc, Bcc, Subject and the other headers as the draft gives them, ``text`` the plain text,
    or the text of the HTML version where it has no plain one, ``text_from`` naming which,
    and each attachment's file name, type and size, not its content. A draft whose answer
    fits the result cap, 65,536 bytes of JSON, comes whole; a longer text is cut to what the
    answer carries, with a note in ``meta.notes`` that names ``google_mail_get_message`` and
    the ``start`` for the rest. One call, 60 quota units.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        id: The draft's ``id``, e.g. ``"r-1234567890123456789"``, from
            ``google_mail_list_drafts``; not the id of the draft's message.

    Raises:
        InvalidRequestError: ``id`` is empty, ``.`` or ``..``, before any request.
    """
    _check_id("id", id, DRAFT_ID)
    draft, read_at = await _read_draft(account, id)
    sent = {"id": id, "format": "full"}

    def cut(shown: int | None) -> Result[DecodedDraft]:
        if shown is None:
            return Result(data=draft, meta=_meta(account, DRAFTS_GET, sent, retrieved_at=read_at))
        message = _with_text(draft.message, shown)
        notes = [_cut_note(draft.message, shown, "get_draft")]
        return Result(
            data=draft.model_copy(update={"message": message}),
            meta=_meta(account, DRAFTS_GET, sent, retrieved_at=read_at, notes=notes),
        )

    # The text is cut to the most characters that fit the cap of the tool, measured on this
    # answer as core counts it; where not one fits beside the headers, the draft stays whole,
    # and core's preview carries the tool's note (this package's ADR-0002, decision 3 (e)).
    cap = MCP_CAPS["get_draft"].max_bytes
    whole = cut(None)
    text = draft.message.text or ""
    if not text or _size(whole) <= cap:
        return whole
    shown = _longest(min(len(text) - 1, cap), lambda count: _size(cut(count)) <= cap)
    return cut(shown)


get_draft = sync(get_draft_async)


async def get_attachment_async(account: str, message_id: str, id: str) -> Result[AttachmentContent]:
    """Read one attachment of a message: its text, a PDF's text, or else its base64.

    ``form`` says which: ``text`` for a text file, its content in ``text``; ``pdf`` for a
    PDF, the text of its pages in ``text``, a page break as a form feed, so a scan without
    text gives the breaks alone; ``base64`` for anything else, an image say, its content
    in ``data`` as Gmail gives it. ``size`` is the attachment's size in bytes.
    ``google_mail_get_message`` lists a message's attachments with the ``attachment_id``
    this tool takes. One call, 20 quota units. From Python, ``content`` holds the bytes
    whole.

    Args:
        account: A declared account's name, e.g. ``demo`` or ``work``;
            ``google_mail_list_accounts`` lists them.
        message_id: The message's ``id``, e.g. ``"19a0b0c0d0e0f001"``, from
            ``google_mail_search_messages`` or ``google_mail_list_messages``.
        id: The attachment's ``attachment_id``, as ``google_mail_get_message`` lists it
            under ``attachments``; a long text of letters, digits, ``-`` and ``_``.

    Raises:
        InvalidRequestError: ``message_id`` or ``id`` is empty, ``.`` or ``..``, before any
            request.
    """
    _check_id("message_id", message_id, MESSAGE_ID)
    _check_id("id", id, ATTACHMENT_ID)
    answer = await api.messages_attachments_get(client_for(account), message_id, id)
    sent = {"messageId": message_id, "id": id}
    return Result(
        data=decode_attachment(answer.payload, endpoint=ATTACHMENTS_GET, id=id),
        meta=_meta(account, ATTACHMENTS_GET, sent, retrieved_at=answer.retrieved_at),
    )


get_attachment = sync(get_attachment_async)
