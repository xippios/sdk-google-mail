"""Live smoke tests, skipped unless XIPPIOS_LIVE_TESTS=1 (conventions §10).

One test per read task but the reads of a draft, an attachment and a label, and the eleven
write tasks with those reads in four sequences, so every task is called once at least; the
reads pass ``page_token`` (the inbox's next page, where Gmail names one), ``include_html``,
``start`` and ``limit``. After a run, xippios-core's testing plugin prints the requests they
sent in one line, ``requests sent by the live run: <n>``: in the log of ``live.yml``, that line
is the count a release cites (``/release-prep``), so this header states none.

Every live test takes the ``demo_account`` fixture: live runs reach the demo account only,
a throwaway gmail.com mailbox, with ``GOOGLE_DEMO_REFRESH_TOKEN`` and the OAuth client pair
from the environment (``.github/workflows/live.yml`` passes the three org secrets). They
assert shapes and counts, never a raw payload or the mailbox's address, since pytest's
assertion introspection prints what an ``assert`` compares into a public log, even under
``--tb=short``: every assertion is on a named boolean or a plain value, never on an
attribute chain of a record that holds personal data (a ``Result``, ``Profile``,
``Message``, ``DecodedMessage`` or preview, whose repr carries the address and the
Message-IDs), and ``as_kind`` checks a record's type without printing it.

The write tasks need demo's write grant (``gmail.modify``) and are tested in four
sequences under the write safety rule (``CLAUDE.md``, Gmail specifics): demo writes to
itself only, its own address read from ``users.getProfile`` at runtime (``own_address``),
never written down; ``self_addressed`` refuses, before any write, a To, Cc or Bcc other
than that address or a Subject without ``MARK``, ``xippios-live``. The draft and the message
sequence sweep first: the marked messages an earlier run left outside the trash are trashed,
and the marked drafts it left are deleted (``sweep``). Then each writes, reads back, and
deletes the draft or trashes the messages through the task, and in a ``finally`` through the
wrapper should an assertion fail first. The draft sequence previews and creates one draft, reads
it back with ``get_draft``, finds it with ``list_drafts``, previews and confirms an update,
and previews and confirms its deletion; the message sequence sends one message and reads it
back with ``get_message``, previews and creates a reply draft to it, changes that draft
without naming the original, which keeps its subject, its In-Reply-To and its thread, previews
and sends it, reads the reply as the thread's second message with ``start`` and ``limit``, stars
and unstars the first message with two modifies, trashes both, previews and takes the first
out of the trash and trashes it again. A composing preview shows demo's own address as the
sender, and a message's preview the message as a search shows it. The message it sends
carries an HTML part and one small text file, which ``get_message`` reads back with
``include_html`` and ``get_attachment`` reads as the text that was sent.

The sender sequence writes from demo's alias, the first address that ``list_send_as`` holds as
``accepted`` and not as the primary, read at runtime (``accepted_alias``) and never printed,
and fails where the list holds none: it previews and creates a draft from the alias, reads it
back, updates it without naming a sender, which keeps the From, reads it back again, sends it,
reads the sent message and trashes it, then sends a message from the alias, reads it and trashes
it (https://github.com/xippios/sdk-google-mail/issues/150). Each read-back compares its From's
address with the alias's at runtime, as a named boolean. It sweeps nothing itself: every
message and draft it writes carries ``MARK``, which the sweeps of the other two find.

The label sequence holds to the same rule for labels: every label it makes carries ``MARK`` in
its name. It sweeps first, deleting the user labels whose name carries ``MARK`` that an earlier
run left (``sweep_labels``), and no other label; then it previews and makes one marked label,
reads it back with ``get_label``, previews and confirms a new name, which carries ``MARK`` too,
and previews and confirms its deletion, in a ``finally`` through the wrapper.
"""

import base64
from collections.abc import Sequence
from datetime import timedelta
from email.utils import getaddresses
from typing import cast

import pytest
from xippios.core import sync

from xippios.google.mail import api, tasks, tasks_write
from xippios.google.mail._client import client_for
from xippios.google.mail._decode import HEADERS, header_value
from xippios.google.mail.models import (
    ActionPreview,
    AttachmentContent,
    ComposePreview,
    DecodedDraft,
    DecodedMessage,
    Draft,
    DraftDeleted,
    Label,
    LabelColor,
    LabelDeleted,
    LabelPreview,
    LabelType,
    ListDraftsResponse,
    ListMessagesResponse,
    Message,
    OutgoingAttachment,
    Profile,
    SearchPage,
    SearchRow,
    SendAs,
    VerificationStatus,
)

KEPT = {name.lower() for name in HEADERS}
MARK = "xippios-live"
"""The marker in the Subject of every message and the name of every label a live test writes,
and what the sweeps look for."""
BODY = "Written by the xippios-google-mail live tests, to this mailbox itself."
CHANGED = "Changed by the xippios-google-mail live tests."
HTML = "<p>Written by the <b>xippios-google-mail</b> live tests.</p>"
NOTE = "Attached by the xippios-google-mail live tests.\n"
ATTACHED = OutgoingAttachment(
    filename="xippios-live.txt",
    mime_type="text/plain",
    data=base64.b64encode(NOTE.encode()).decode("ascii"),
)
SWEPT_DRAFTS = 10
"""The most marked drafts one sweep deletes; the next sweep takes the rest."""
COLOR = LabelColor(text_color="#ffffff", background_color="#16a766")
"""A text and a background colour of the palette that ``schemas.LabelColor`` lists."""

pytestmark = pytest.mark.live


def as_kind[T](value: object, kind: type[T], what: str) -> T:
    """``value`` as a ``kind``, or the test fails naming ``what``, never printing ``value``."""
    is_kind = isinstance(value, kind)
    assert is_kind, f"{what} is a {kind.__name__}"
    return cast("T", value)


def test_list_accounts_names_demo_alone(demo_account: str) -> None:
    result = tasks.list_accounts()
    names, tenant = result.data, result.meta.tenant
    assert names == [demo_account]
    assert tenant is None


def test_get_profile_answers_for_demo(demo_account: str) -> None:
    result = tasks.get_profile(demo_account)
    profile = as_kind(result.data, Profile, "the answer")
    has_an_address = "@" in profile.email_address
    assert has_an_address, "email_address is an address"
    messages_total, threads_total = profile.messages_total, profile.threads_total
    assert messages_total >= 0
    assert threads_total >= 0
    history_digits = profile.history_id.isdigit()
    assert history_digits, "history_id is a uint64 sent as a string of digits"
    tenant, request, endpoint = result.meta.tenant, result.meta.request, result.meta.endpoint
    assert (tenant, request) == (demo_account, {"account": demo_account})
    assert endpoint == "gmail.users.getProfile"


def test_list_labels_answers_for_demo(demo_account: str) -> None:
    result = tasks.list_labels(demo_account)
    labels = result.data
    every_label = all(isinstance(label, Label) for label in labels)
    assert every_label, "every item is a Label"
    ids = [label.id for label in labels]
    assert ids, "a mailbox has its system labels"
    assert "INBOX" in ids
    tenant, endpoint = result.meta.tenant, result.meta.endpoint
    assert (tenant, endpoint) == (demo_account, "gmail.users.labels.list")


def test_list_send_as_answers_for_demo(demo_account: str) -> None:
    """One ``settings.sendAs.list``: "Every Gmail account has exactly one primary address" and
    "exactly one default send-as address" (``schemas.SendAs``), and every row an address,
    counted and never printed."""
    result = tasks.list_send_as(demo_account)
    rows = result.data
    every_row = all(isinstance(row, SendAs) for row in rows)
    assert every_row, "every item is a SendAs"
    primaries = sum(1 for row in rows if row.is_primary)
    defaults = sum(1 for row in rows if row.is_default)
    assert primaries == 1, "one primary address"
    assert defaults == 1, "one default send-as address"
    addressed = all("@" in row.send_as_email for row in rows)
    assert addressed, "every send_as_email is an address"
    tenant, request, endpoint = result.meta.tenant, result.meta.request, result.meta.endpoint
    assert (tenant, request) == (demo_account, {"account": demo_account})
    assert endpoint == "gmail.users.settings.sendAs.list"


def first_message_id(account: str) -> tuple[str, str]:
    """The first id the list returns and its thread id, from one ``messages.list`` (5 units)."""
    refs = tasks.list_messages(account, max_results=1).data.messages
    count = len(refs)
    assert count == 1, "demo's mailbox holds messages"
    return refs[0].id, refs[0].thread_id


def test_list_messages_answers_a_page_of_ids(demo_account: str) -> None:
    result = tasks.list_messages(demo_account, max_results=2, label_ids=["INBOX"])
    page = as_kind(result.data, ListMessagesResponse, "the answer")
    count = len(page.messages)
    assert 1 <= count <= 2
    ids_alnum = all(m.id.isalnum() and m.thread_id.isalnum() for m in page.messages)
    assert ids_alnum, "message and thread ids are alphanumeric"
    estimate = page.result_size_estimate
    assert estimate is not None
    assert estimate >= 0
    total, request = result.meta.total, result.meta.request
    assert total is None
    assert request == {"account": demo_account, "labelIds": ["INBOX"], "maxResults": 2}
    if page.next_page_token is None:
        return  # the inbox fits one page: no second request
    second = tasks.list_messages(
        demo_account, max_results=2, label_ids=["INBOX"], page_token=page.next_page_token
    )
    following = as_kind(second.data, ListMessagesResponse, "the next page")
    others = {m.id for m in following.messages}.isdisjoint(m.id for m in page.messages)
    assert others, "the next page holds other messages"
    sent_token = "pageToken" in second.meta.request
    assert sent_token, "the page token was sent"


def test_search_messages_shows_two_messages(demo_account: str) -> None:
    result = tasks.search_messages(demo_account, "in:inbox", max_results=2)
    rows = as_kind(result.data, SearchPage, "the answer").messages
    count = len(rows)
    assert 1 <= count <= 2
    every_row = all(isinstance(row, SearchRow) for row in rows)
    assert every_row, "every item is a SearchRow"
    has_headers = all(
        isinstance(value, str) for row in rows for value in (row.from_, row.subject, row.date)
    )
    assert has_headers, "From, Subject and Date came back"
    asked = result.meta.request["metadataHeaders"]
    assert asked == ["From", "To", "Cc", "Subject", "Date"]


def test_get_message_decodes_a_message(demo_account: str) -> None:
    message_id, thread_id = first_message_id(demo_account)
    result = tasks.get_message(demo_account, message_id, include_html=True)
    view = as_kind(result.data, DecodedMessage, "the answer")
    same_ids = view.id == message_id and view.thread_id == thread_id
    assert same_ids, "the view is of the message asked for"
    names = {header.name.lower() for header in view.headers}
    assert names <= KEPT, "the allowlist alone"
    assert {"from", "date"} <= names
    text_is_text = view.text is None or isinstance(view.text, str)
    assert text_is_text, "text is a string or None"
    html_is_text = view.html is None or isinstance(view.html, str)
    assert html_is_text, "html, asked for, is a string or None"
    asked_html = result.meta.request["include_html"]
    assert asked_html is True
    offset = None if view.internal_date is None else view.internal_date.utcoffset()
    assert offset == timedelta(0), "an aware UTC datetime"
    endpoint = result.meta.endpoint
    assert endpoint == "gmail.users.messages.get"


def test_get_thread_decodes_its_messages(demo_account: str) -> None:
    _, thread_id = first_message_id(demo_account)
    result = tasks.get_thread(demo_account, thread_id, start=0, limit=1)
    views = result.data
    count = len(views)
    assert count == 1, "a thread holds a message at least, and limit shows one"
    text_only = all(isinstance(view, DecodedMessage) and view.html is None for view in views)
    assert text_only, "every view is a DecodedMessage, text only"
    same_thread = all(view.thread_id == thread_id for view in views)
    assert same_thread, "every view is of the thread asked for"
    start, limit = result.meta.request["start"], result.meta.request["limit"]
    assert (start, limit) == (0, 1)
    endpoint = result.meta.endpoint
    assert endpoint == "gmail.users.threads.get"


# The write tasks, under the write safety rule ----------------------------------------


def self_addressed(
    own: str,
    *,
    to: list[str],
    subject: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
) -> None:
    """The write safety rule, before any write: demo writes to itself, with the marker.

    Args:
        own: Demo's own address, as ``users.getProfile`` answered it at runtime.
        to: The To addresses of the message about to be written.
        subject: Its Subject.
        cc: Its Cc addresses.
        bcc: Its Bcc addresses.

    Raises:
        ValueError: ``to`` is empty, an address of ``to``, ``cc`` or ``bcc`` is not
            ``own`` (compared without regard to case, a display name allowed), or the
            subject lacks ``MARK``; the message names the parameter, never an address.
    """
    if not to:
        raise ValueError("to names no address; demo writes to itself")
    for name, values in (("to", to), ("cc", cc), ("bcc", bcc)):
        for value in values or []:
            found = getaddresses([value])
            if len(found) != 1 or found[0][1].lower() != own.lower():
                raise ValueError(f"{name} holds an address other than demo's own")
    if MARK not in subject:
        raise ValueError(f"the subject carries no {MARK}")


@pytest.fixture
def own_address(demo_account: str) -> str:
    """Demo's own address, read at runtime (``users.getProfile``, 1 unit), never written down."""
    return tasks.get_profile(demo_account).data.email_address


def sweep(account: str) -> int:
    """Trash the marked messages and delete the marked drafts earlier runs left; how many.

    One search finds at most ``SEARCH_MAX_RESULTS`` messages and one page of ``list_drafts``
    at most ``SWEPT_DRAFTS`` drafts, and the next sweep the rest. ``search_messages`` leaves
    the trash and spam out. A found message is trashed, and a found draft deleted, only when
    its Subject carries ``MARK``, which a draft shows in one ``drafts.get`` with
    ``format=metadata`` (20 units): the query's words are no proof.
    """
    found = tasks.search_messages(
        account, f'subject:"{MARK}" -in:drafts', max_results=tasks.SEARCH_MAX_RESULTS
    ).data.messages
    trash = sync(api.messages_trash)
    left = [row.id for row in found if MARK in (row.subject or "")]
    for message_id in left:
        trash(client_for(account), message_id)
    drafts = tasks.list_drafts(account, q=f'subject:"{MARK}"', max_results=SWEPT_DRAFTS)
    read, delete = sync(api.drafts_get), sync(api.drafts_delete)
    marked = []
    for stored in drafts.data.drafts:
        message = read(client_for(account), stored.id, format="metadata").payload.message
        payload = message.payload if message is not None else None
        subject = header_value(payload.headers, "Subject") if payload is not None else None
        if MARK in (subject or ""):
            marked.append(stored.id)
    for draft_id in marked:
        delete(client_for(account), draft_id)
    return len(left) + len(marked)


def subject_of(view: DecodedMessage) -> str | None:
    return header_value(view.headers, "Subject")


def test_a_draft_to_demo_itself_is_created_read_back_and_deleted(
    demo_account: str, own_address: str
) -> None:
    sweep(demo_account)
    to, subject = [own_address], f"{MARK} draft"
    self_addressed(own_address, to=to, subject=subject)
    preview = tasks_write.create_draft(demo_account, to=to, subject=subject, body=BODY).data
    as_kind(preview, ComposePreview, "the answer without confirm")
    self_addressed(own_address, to=to, subject=subject)
    created = tasks_write.create_draft(
        demo_account, to=to, subject=subject, body=BODY, confirm=True
    ).data
    draft = as_kind(created, Draft, "the confirmed answer")
    deleted = False
    try:
        message = as_kind(draft.message, Message, "the draft's message")
        labels = message.label_ids
        assert "DRAFT" in labels
        stored = as_kind(
            tasks.get_draft(demo_account, draft.id).data, DecodedDraft, "the read-back"
        )
        same_draft = stored.id == draft.id and stored.message.id == message.id
        assert same_draft, "the read-back is the draft created"
        got_subject = subject_of(stored.message)
        assert got_subject == subject
        to_self = own_address.lower() in (header_value(stored.message.headers, "To") or "").lower()
        assert to_self, "the draft is addressed to demo itself"
        got_text = (stored.message.text or "").strip()
        assert got_text == BODY
        listed = tasks.list_drafts(demo_account, q=f'subject:"{subject}"', max_results=10)
        page = as_kind(listed.data, ListDraftsResponse, "the list")
        found = draft.id in [each.id for each in page.drafts]
        assert found, "the list holds the draft created"
        changed_subject = f"{MARK} draft changed"
        self_addressed(own_address, to=to, subject=changed_subject)
        previewed = tasks_write.update_draft(
            demo_account, draft.id, to=to, subject=changed_subject, body=CHANGED
        ).data
        update_preview = as_kind(previewed, ComposePreview, "the update's preview")
        update_reads = update_preview.reads
        assert update_reads == ["gmail.users.drafts.get", "gmail.users.getProfile"]
        from_self = (update_preview.from_ or "").lower() == own_address.lower()
        assert from_self, "the preview shows demo's own address as the sender"
        no_warning = not update_preview.warnings
        assert no_warning, "the draft holds no file and no HTML part, and the subject is given"
        no_thread = update_preview.thread_id is None
        assert no_thread, "a draft that answers no message keeps no thread"
        self_addressed(own_address, to=to, subject=changed_subject)
        updated = tasks_write.update_draft(
            demo_account, draft.id, to=to, subject=changed_subject, body=CHANGED, confirm=True
        ).data
        kept_id = as_kind(updated, Draft, "the update's answer").id == draft.id
        assert kept_id, "the draft keeps its id"
        deletion = tasks_write.delete_draft(demo_account, draft.id).data
        shown = {h.name: h.value for h in as_kind(deletion, ActionPreview, "the preview").headers}
        shown_subject = shown.get("Subject")
        assert shown_subject == changed_subject, "the deletion's preview shows the update"
        acknowledgement = tasks_write.delete_draft(demo_account, draft.id, confirm=True).data
        acknowledged = acknowledgement == DraftDeleted(id=draft.id)
        assert acknowledged, "the deletion is acknowledged with the draft's id"
        deleted = True
    finally:
        if not deleted:
            sync(api.drafts_delete)(client_for(demo_account), draft.id)


def test_a_message_to_demo_itself_is_sent_read_back_relabelled_and_trashed(
    demo_account: str, own_address: str
) -> None:
    """Nineteen requests and 641 units, beside ``own_address``'s one and the sweep's.

    ``messages.send``, ``messages.get`` with ``format=full``, ``messages.attachments.get``,
    the reply's preview reads of the original and the profile, the reply's read of the
    original and ``drafts.create``, the update's read of the draft's headers and
    ``drafts.update``, the sent draft's preview read and ``drafts.send``,
    ``threads.get``, the reply's ``messages.trash``, two ``messages.modify``, the first
    message's ``messages.trash``, the untrash's preview read and ``messages.untrash``, and
    ``messages.trash`` once more (``docs/upstream/pages/quota.md``); each read is tried four
    times at most, each write once.
    """
    sweep(demo_account)
    to, subject = [own_address], f"{MARK} send"
    self_addressed(own_address, to=to, subject=subject)
    answer = tasks_write.send_message(
        demo_account,
        to=to,
        subject=subject,
        body=BODY,
        html=HTML,
        attachments=[ATTACHED],
        confirm=True,
    ).data
    sent = as_kind(answer, Message, "the confirmed answer")
    trashed = False
    reply_draft: str | None = None
    reply_id: str | None = None
    try:
        labels = sent.label_ids
        assert "SENT" in labels
        view = as_kind(
            tasks.get_message(demo_account, sent.id, include_html=True).data,
            DecodedMessage,
            "the read-back",
        )
        got_subject = subject_of(view)
        assert got_subject == subject
        has_html = view.html is not None
        assert has_html, "the HTML part is read back"
        files = [(item.filename, item.mime_type) for item in view.attachments]
        assert files == [("xippios-live.txt", "text/plain")]
        attachment_id = as_kind(view.attachments[0].attachment_id, str, "the attachment's id")
        content = as_kind(
            tasks.get_attachment(demo_account, sent.id, attachment_id).data,
            AttachmentContent,
            "the attachment",
        )
        form = content.form
        assert form == "text"
        same_text = content.text == NOTE
        assert same_text, "the attachment reads back as the text that was sent"
        names = {header.name.lower() for header in view.headers}
        assert {"from", "date", "message-id"} <= names, "Gmail sets From, Date and Message-ID"
        reply = as_kind(
            tasks_write.create_draft(
                demo_account, to=to, subject="", body=BODY, in_reply_to_message_id=sent.id
            ).data,
            ComposePreview,
            "the reply's preview",
        )
        reply_reads = reply.reads
        assert reply_reads == ["gmail.users.messages.get", "gmail.users.getProfile"]
        shown = {header.name: header.value for header in reply.headers}
        reply_subject = shown.get("Subject")
        assert reply_subject == f"Re: {subject}"
        answers_it = shown.get("In-Reply-To") == header_value(view.headers, "Message-ID")
        assert answers_it, "In-Reply-To names the sent message's Message-ID"
        same_thread = reply.thread_id == sent.thread_id
        assert same_thread, "the reply joins the sent message's thread"
        self_addressed(own_address, to=to, subject=f"Re: {subject}")
        stored = tasks_write.create_draft(
            demo_account, to=to, subject="", body=BODY, in_reply_to_message_id=sent.id, confirm=True
        ).data
        draft_id = as_kind(stored, Draft, "the reply draft").id
        reply_draft = draft_id
        self_addressed(own_address, to=to, subject=f"Re: {subject}")
        changed = tasks_write.update_draft(
            demo_account, draft_id, to=to, subject="", body=CHANGED, confirm=True
        ).data
        same_draft = as_kind(changed, Draft, "the reply's update").id == draft_id
        assert same_draft, "the reply draft keeps its id"
        sending = as_kind(
            tasks_write.send_draft(demo_account, draft_id).data, ComposePreview, "the preview"
        )
        send_reads = sending.reads
        assert send_reads == ["gmail.users.drafts.get"]
        stored_headers = {header.name: header.value for header in sending.headers}
        kept_subject = stored_headers.get("Subject") == f"Re: {subject}"
        assert kept_subject, "the update without the original kept the reply's subject"
        kept_answer = stored_headers.get("In-Reply-To") == header_value(view.headers, "Message-ID")
        assert kept_answer, "the update kept In-Reply-To"
        kept_thread = sending.thread_id == sent.thread_id
        assert kept_thread, "the update kept the reply in the sent message's thread"
        to_self = all(
            own_address.lower() == address.lower()
            for header in sending.headers
            if header.name in ("To", "Cc", "Bcc")
            for _, address in getaddresses([header.value])
        )
        assert to_self, "the stored draft is addressed to demo itself"
        delivered = tasks_write.send_draft(demo_account, draft_id, confirm=True).data
        reply_draft = None
        reply_id = as_kind(delivered, Message, "the send's answer").id
        thread_id = as_kind(sent.thread_id, str, "the sent message's thread id")
        second = tasks.get_thread(demo_account, thread_id, start=1, limit=1)
        views = second.data
        count = len(views)
        assert count == 1, "the thread holds two messages, and limit shows the second"
        is_reply = views[0].id == reply_id
        assert is_reply, "the thread's second message is the reply sent"
        replies = header_value(views[0].headers, "In-Reply-To") == header_value(
            view.headers, "Message-ID"
        )
        assert replies, "the second message answers the first"
        sliced = (second.meta.request["start"], second.meta.request["limit"])
        assert sliced == (1, 1)
        reply_moved = tasks_write.trash_message(demo_account, reply_id, confirm=True).data
        reply_labels = as_kind(reply_moved, Message, "the reply's trash").label_ids
        assert "TRASH" in reply_labels
        reply_id = None
        starred = tasks_write.modify_message(
            demo_account, sent.id, add_label_ids=["STARRED"], confirm=True
        ).data
        starred_labels = as_kind(starred, Message, "the first modify's answer").label_ids
        assert "STARRED" in starred_labels
        unstarred = tasks_write.modify_message(
            demo_account, sent.id, remove_label_ids=["STARRED"], confirm=True
        ).data
        unstarred_labels = as_kind(unstarred, Message, "the second modify's answer").label_ids
        assert "STARRED" not in unstarred_labels
        moved = tasks_write.trash_message(demo_account, sent.id, confirm=True).data
        trashed_labels = as_kind(moved, Message, "the trash's answer").label_ids
        assert "TRASH" in trashed_labels
        trashed = True
        restoring = as_kind(
            tasks_write.untrash_message(demo_account, sent.id).data,
            ActionPreview,
            "the untrash's preview",
        )
        shown_row = as_kind(restoring.message, SearchRow, "the message the preview read")
        shown_subject, shown_labels = shown_row.subject, shown_row.label_ids
        assert shown_subject == subject
        assert "TRASH" in shown_labels, "the preview shows the message in the trash"
        restored = tasks_write.untrash_message(demo_account, sent.id, confirm=True).data
        restored_labels = as_kind(restored, Message, "the untrash's answer").label_ids
        trashed = "TRASH" in restored_labels
        assert not trashed, "untrash takes TRASH away"
        again = tasks_write.trash_message(demo_account, sent.id, confirm=True).data
        again_labels = as_kind(again, Message, "the second trash's answer").label_ids
        assert "TRASH" in again_labels
        trashed = True
    finally:
        if reply_draft is not None:
            sync(api.drafts_delete)(client_for(demo_account), reply_draft)
        for message_id in (reply_id, None if trashed else sent.id):
            if message_id is not None:
                sync(api.messages_trash)(client_for(demo_account), message_id)


def accepted_alias(rows: Sequence[SendAs]) -> SendAs | None:
    """The first row of demo's send-as list that Gmail holds as an accepted alias.

    In the list's order, ``accepted`` and not the primary, as the recorder fills
    ``send_as_email`` with ``--from-alias``; ``None`` where the list holds none.
    """
    return next(
        (
            row
            for row in rows
            if row.is_primary is not True and row.verification_status == VerificationStatus.ACCEPTED
        ),
        None,
    )


def from_address(view: DecodedMessage, address: str) -> bool:
    """Whether the view's From names ``address`` alone, compared without regard to case."""
    found = getaddresses([header_value(view.headers, "From") or ""])
    return len(found) == 1 and found[0][1].lower() == address.lower()


def test_a_draft_and_a_message_go_out_from_demo_s_alias(
    demo_account: str, own_address: str
) -> None:
    """Fifteen requests and 529 units, beside ``own_address``'s one.

    ``settings.sendAs.list`` for the alias (1 unit), the create's preview read of the list
    (1), the create's read of the list (1) and ``drafts.create`` (10), ``drafts.get`` with
    ``format=full`` (60), the update's read of the draft's headers (20) and ``drafts.update``
    (15), ``drafts.get`` again (60), ``drafts.send`` (100), ``messages.get`` with
    ``format=full`` (60) and ``messages.trash`` (20), the send's read of the list (1) and
    ``messages.send`` (100), ``messages.get`` (60) and ``messages.trash`` (20)
    (``docs/upstream/pages/quota.md``); each read is tried four times at most, each write once.
    """
    rows = tasks.list_send_as(demo_account).data
    alias = accepted_alias(rows)
    has_alias = alias is not None
    assert has_alias, "demo's send-as list holds an accepted alias beside the primary address"
    sender = as_kind(alias, SendAs, "the alias").send_as_email
    to, subject = [own_address], f"{MARK} alias"
    self_addressed(own_address, to=to, subject=subject)
    previewed = tasks_write.create_draft(
        demo_account, to=to, subject=subject, body=BODY, send_as_email=sender
    ).data
    preview = as_kind(previewed, ComposePreview, "the answer without confirm")
    preview_reads = preview.reads
    assert preview_reads == ["gmail.users.settings.sendAs.list"], "in the place of the profile"
    shows_alias = (preview.from_ or "").lower() == sender.lower()
    assert shows_alias, "the preview shows the alias as the sender"
    self_addressed(own_address, to=to, subject=subject)
    created = tasks_write.create_draft(
        demo_account, to=to, subject=subject, body=BODY, send_as_email=sender, confirm=True
    ).data
    draft = as_kind(created, Draft, "the confirmed answer")
    draft_left: str | None = draft.id
    sent: list[str] = []
    try:
        stored = tasks.get_draft(demo_account, draft.id).data
        stored_from = from_address(as_kind(stored, DecodedDraft, "the read-back").message, sender)
        assert stored_from, "the draft's From is the alias"
        self_addressed(own_address, to=to, subject=subject)
        changed = tasks_write.update_draft(
            demo_account, draft.id, to=to, subject="", body=CHANGED, confirm=True
        ).data
        kept_id = as_kind(changed, Draft, "the update's answer").id == draft.id
        assert kept_id, "the draft keeps its id"
        updated = as_kind(
            tasks.get_draft(demo_account, draft.id).data, DecodedDraft, "the updated draft"
        )
        kept_from = from_address(updated.message, sender)
        assert kept_from, "the update that named no sender kept the alias as the From"
        kept_subject = subject_of(updated.message) == subject
        assert kept_subject, "the empty subject kept the draft's"
        delivered = tasks_write.send_draft(demo_account, draft.id, confirm=True).data
        draft_left = None
        sent_draft = as_kind(delivered, Message, "the send's answer").id
        sent.append(sent_draft)
        view = tasks.get_message(demo_account, sent_draft).data
        draft_went = from_address(as_kind(view, DecodedMessage, "the sent draft"), sender)
        assert draft_went, "the draft went out from the alias"
        moved = tasks_write.trash_message(demo_account, sent_draft, confirm=True).data
        moved_labels = as_kind(moved, Message, "the trash's answer").label_ids
        assert "TRASH" in moved_labels
        sent.remove(sent_draft)
        send_subject = f"{MARK} alias send"
        self_addressed(own_address, to=to, subject=send_subject)
        answer = tasks_write.send_message(
            demo_account,
            to=to,
            subject=send_subject,
            body=BODY,
            send_as_email=sender,
            confirm=True,
        ).data
        message_id = as_kind(answer, Message, "the send's answer").id
        sent.append(message_id)
        read = tasks.get_message(demo_account, message_id).data
        message_went = from_address(as_kind(read, DecodedMessage, "the sent message"), sender)
        assert message_went, "the message went out from the alias"
        again = tasks_write.trash_message(demo_account, message_id, confirm=True).data
        again_labels = as_kind(again, Message, "the second trash's answer").label_ids
        assert "TRASH" in again_labels
        sent.remove(message_id)
    finally:
        if draft_left is not None:
            sync(api.drafts_delete)(client_for(demo_account), draft_left)
        for left in sent:
            sync(api.messages_trash)(client_for(demo_account), left)


def sweep_labels(account: str) -> int:
    """Delete the user labels whose name carries ``MARK`` that earlier runs left; how many.

    One ``labels.list`` (1 unit) names every label of the mailbox with its type; a label is
    deleted (5 units) only when it is a user label and its name carries ``MARK``, so no system
    label and no label that a live test did not make.
    """
    labels = tasks.list_labels(account).data
    left = [label.id for label in labels if label.type == LabelType.USER and MARK in label.name]
    delete = sync(api.labels_delete)
    for label_id in left:
        delete(client_for(account), label_id)
    return len(left)


def test_a_marked_label_is_made_read_back_renamed_and_deleted(demo_account: str) -> None:
    """Six requests and 18 units, and the sweep's apart.

    The sequence sends ``labels.create`` (5 units), ``labels.get`` (1), the change's preview
    read (1) and ``labels.patch`` (5), the deletion's preview read (1) and ``labels.delete``
    (5); the creation's preview sends nothing. The sweep before it sends one ``labels.list``
    (1 unit) and one ``labels.delete`` (5 units) for each marked label that it finds.
    """
    sweep_labels(demo_account)
    name, renamed_name = f"{MARK} label", f"{MARK} label renamed"
    preview = tasks_write.create_label(demo_account, name=name, color=COLOR).data
    as_kind(preview, LabelPreview, "the answer without confirm")
    created = tasks_write.create_label(demo_account, name=name, color=COLOR, confirm=True).data
    made = as_kind(created, Label, "the confirmed answer")
    deleted = False
    try:
        got = as_kind(tasks.get_label(demo_account, made.id).data, Label, "the read-back")
        same_label = got.id == made.id and got.name == name
        assert same_label, "the read-back is the label made"
        colour_kept = got.color == COLOR
        assert colour_kept, "the label carries the colour it was made with"
        counts = (got.messages_total, got.threads_total)
        assert counts == (0, 0), "a new label is on no message"
        previewed = tasks_write.update_label(demo_account, made.id, name=renamed_name).data
        change_reads = as_kind(previewed, LabelPreview, "the change's preview").reads
        assert change_reads == ["gmail.users.labels.get"]
        changed = tasks_write.update_label(
            demo_account, made.id, name=renamed_name, confirm=True
        ).data
        renamed = as_kind(changed, Label, "the change's answer")
        renamed_alone = renamed.name == renamed_name and renamed.color == COLOR
        assert renamed_alone, "the name changes and the colour stays"
        deletion = tasks_write.delete_label(demo_account, made.id).data
        shown = as_kind(deletion, LabelPreview, "the deletion's preview").label
        shown_name = shown.name if shown is not None else None
        assert shown_name == renamed_name, "the deletion's preview shows the new name"
        acknowledgement = tasks_write.delete_label(demo_account, made.id, confirm=True).data
        acknowledged = acknowledgement == LabelDeleted(id=made.id)
        assert acknowledged, "the deletion is acknowledged with the label's id"
        deleted = True
    finally:
        if not deleted:
            sync(api.labels_delete)(client_for(demo_account), made.id)
