# xippios-google-mail

Typed Python client, MCP server and FastAPI routes for
[Gmail](https://developers.google.com/workspace/gmail/api), part of the
[xippios SDK family](https://github.com/xippios). Names and semantics follow the
upstream documentation; every response carries its metadata (source, endpoint,
retrieved_at, request).

## Scope

Gmail's discovery document (`docs/upstream/discovery.json`) gives each method an id, and the
names here are what stands in it after `gmail.users.`. The package wraps 21 of the 79 methods:
ten that read, `getProfile`, `labels.list`, `labels.get`, `messages.list`, `messages.get`,
`messages.attachments.get`, `threads.get`, `drafts.list`, `drafts.get` and
`settings.sendAs.list`, and eleven that write, `drafts.create`, `drafts.update`,
`drafts.send`, `drafts.delete`, `labels.create`, `labels.patch`, `labels.delete`,
`messages.send`, `messages.modify`, `messages.trash` and `messages.untrash`. The table under
Status below gives the task of each.

The package leaves out these methods:

- of the labels, `labels.update`, a second way to the change that `update_label` makes, which
  takes the label whole (https://github.com/xippios/sdk-google-mail/issues/22);
- of the messages, `messages.batchModify`, which relabels many in one call
  (https://github.com/xippios/sdk-google-mail/issues/47), and `messages.import` and
  `messages.insert`, which put a message into the mailbox without sending it
  (https://github.com/xippios/sdk-google-mail/issues/48);
- of the threads, `threads.list`, `threads.modify`, `threads.trash` and `threads.untrash`
  (https://github.com/xippios/sdk-google-mail/issues/43);
- permanent deletion, `messages.delete`, `messages.batchDelete` and `threads.delete`
  (https://github.com/xippios/sdk-google-mail/issues/46);
- the changes of a mailbox since a history id, `history.list`
  (https://github.com/xippios/sdk-google-mail/issues/44);
- the 44 other methods under `settings`, the vacation responder, forwarding, filters, the
  send-as aliases but their list, delegates and the rest
  (https://github.com/xippios/sdk-google-mail/issues/45);
- push notifications, `watch` and `stop` (https://github.com/xippios/sdk-google-mail/issues/49).

A documented choice that a caller of a task cannot make stands here with its issue:

- More than 23 messages in a page of `search_messages`, which reads each message it shows by
  a request of its own: a search shows 20 a page unless it is told otherwise, where Gmail's
  own default is 100 (https://github.com/xippios/sdk-google-mail/issues/26).
- The `format`, the `metadataHeaders` and the partial answer (`fields`) of a read: `get_message`
  and `get_thread` read a message whole and show thirteen of its headers
  (https://github.com/xippios/sdk-google-mail/issues/76), and no task returns a message as its
  RFC 2822 text, `format=raw` (https://github.com/xippios/sdk-google-mail/issues/27).
- The media upload that Gmail offers beside the JSON field `raw` for a message sent or a draft
  written, of 36,700,160 bytes at most, for a message too large for `raw`
  (https://github.com/xippios/sdk-google-mail/issues/95): the package sets no size bound of its
  own, and Gmail's refusal of a message too large is raised as it comes.
- The scopes of a grant: `xippios-google-mail-auth` asks for `gmail.readonly` or for
  `gmail.modify`, and for none of the narrower scopes that the discovery document names
  (https://github.com/xippios/sdk-google-mail/issues/86).

`userId` is no such choice: a grant opens the mailbox of its own account, which the argument
`account` names, so the package sends `me`. Nor are the parameters beside `fields` that the
document gives every method, such as `alt` and `quotaUser`: the package reads JSON, and the
account that signs a request is the user whose quota it spends.

## Install

```bash
uv add xippios-google-mail            # client only
uv add "xippios-google-mail[mcp]"     # + MCP server
uv add "xippios-google-mail[http]"    # + FastAPI router
```

The API takes an OAuth 2.0 bearer token, which the package renews in memory from a
refresh token per Gmail account and never writes to disk. The environment names the
operator's Desktop-app OAuth client, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, the
accounts, `GOOGLE_ACCOUNTS` (`work,private`), and one `GOOGLE_<NAME>_REFRESH_TOKEN` per
account (the test account `demo` is declared by `GOOGLE_DEMO_REFRESH_TOKEN` alone and
never listed). Every task takes the account's name first; `list_accounts` names the
declared ones.

A refresh token comes from the consent tool, which listens on `http://127.0.0.1:<port>/`,
prints the authorization URL to open in a browser signed in to the account, and prints the
refresh token once, to stdout; it stores nothing. A running server reads a new token at its
next start:

```bash
uvx --from xippios-google-mail xippios-google-mail-auth --account work                 # --scopes read: gmail.readonly
uvx --from xippios-google-mail xippios-google-mail-auth --account work --scopes write  # gmail.modify, every read too
xippios-google-mail-auth --account work   # the same, where xippios-google-mail is installed
```

Where Google refuses a refresh token as revoked or expired, the error names the consent to run
again with `--scopes write` for an account that the write tools serve, or `--scopes read` for
one that only reads. A deleted OAuth client is a configuration error that says the client can
be restored within 30 days of its deletion, or else names the consent of each account under a
new client with the same two scope sets, and any other refusal of Google's token endpoint
names its `error` code.

## 30-second example

```python
from xippios.google.mail import tasks

tasks.list_accounts().data  # ["work", "private"]
result = tasks.get_profile("work")
result.data.messages_total, result.meta.tenant, result.meta.retrieved_at

found = tasks.search_messages("work", "from:alice@example.com newer_than:7d", max_results=5)
[(row.from_, row.subject, row.date, row.label_ids) for row in found.data.messages]
found.data.next_page_token  # page_token= takes it for the next page; None on the last
message = tasks.get_message("work", found.data.messages[0].id).data
message.headers, message.text, message.attachments  # the decoded view; html on request
tasks.get_message("work", message.id, start=60_000).meta.notes  # a long text's next part
attached = tasks.get_attachment("work", message.id, message.attachments[0].attachment_id).data
attached.form, attached.text, attached.content  # "pdf": its text; content: the bytes whole
```

`q` is Gmail's own search syntax, sent as given. A search's row names the sender `from_`, as a
write's preview below does, in Python and in every answer: sdk-core's conventions §3 spell a
field's name as the language allows, `from` being a keyword of Python, and serialise no other
name, so an agent reads the name that a Python caller reads, as sdk-eurostat answers
JSON-stat's `class` as `class_`. `get_message` returns a decoded view of
the message: its From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To, References,
Reply-To, Sender, List-Id and List-Unsubscribe headers, the first plain-text part decoded, the first HTML part with `include_html=True`,
and its attachments' names, types and sizes, never their content. A mail without a plain-text
part answers in `text` the text of its first HTML part, its tags dropped and each block's end a
line break, and `text_from` names the part that `text` came from, `text/plain` or
`text/html`. A part that declares Latin-1 or Windows-1252 over bytes that are UTF-8 reads as
UTF-8, and a snippet reads with its HTML entities decoded, here and in a search's rows
(ADR-0002, decision 3, `docs/adr/0002-scope-sets-consent-decoded-view-and-loopback.md`). `get_thread` returns
the same view of each message in a thread, as text.
A message whose answer fits the result cap, 65,536 bytes of JSON as the MCP server counts
them, comes whole. A longer text comes in parts, each the most that fits the answer at hand,
which `start` and `limit` pick, counted in characters from 0 and cutting the HTML by the same
window: a part that ends before the text does names in `meta.notes` the text's length, and the
HTML's where it is asked for, and the `start` to resume with, and says where the cap made it
shorter than `limit`. A `limit` below 1 and a `start` below 0 are refused before any request,
and a `start` at or past the end after it, naming the lengths, and `start` 0 never, so a
message without a text answers. `get_draft` takes `start` and `limit` too and answers a draft's
text in the same parts, its note naming the draft's id. `get_thread` cuts no text: a Python
caller gets every text whole, and where a message's row alone passes the cap, a note names the
message by its id and its place, `get_message` for its text and the `start` that goes on with
the thread after it (ADR-0002, decision 3 (e)). `get_attachment` reads one attachment by
its `attachment_id`: a text file as text, a PDF as the text that pypdf extracts from its pages,
and anything else as Gmail's base64, in `form`, `text` and `data`, and from Python the bytes
whole in `content`, which no JSON answer carries.

The write tasks, in `xippios.google.mail.tasks_write` (re-exported from
`xippios.google.mail`), need an account consented with `--scopes write`, and each
previews unless called with `confirm=True`:

```python
from xippios.google.mail import tasks_write
from xippios.google.mail.models import OutgoingAttachment

preview = tasks_write.send_message(
    "work", to=["alice@example.com"], subject="Lunch on Friday", body="See you!"
)
preview.data.from_, preview.data.headers, preview.data.reads  # ["gmail.users.getProfile"]
note = OutgoingAttachment(filename="note.txt", mime_type="text/plain", data="U2VlIHlvdSE=")
tasks_write.send_message(
    "work", to=["alice@example.com"], subject="Lunch", body="See you!", attachments=[note]
).data.attachments  # the preview names the file: note.txt, text/plain, 8 bytes
sent = tasks_write.send_message(
    "work", to=["alice@example.com"], subject="Lunch on Friday", body="See you!", confirm=True
)
sent.data.id, sent.data.label_ids  # upstream's answer: ["SENT"], ...
tasks_write.send_message(
    "work",
    to=["alice@example.com"],
    subject="Lunch",
    body="See you!",
    send_as_email="sales@example.com",  # an address that list_send_as lists
).data.reads  # ["gmail.users.settings.sendAs.list"]
```

The read and write tasks are listed in the status table below.

## MCP

```json
{
  "mcpServers": {
    "google-mail": {
      "command": "uvx",
      "args": ["--from", "xippios-google-mail[mcp]", "xippios-google-mail-mcp-read"],
      "env": {
        "GOOGLE_CLIENT_ID": "<client id>.apps.googleusercontent.com",
        "GOOGLE_CLIENT_SECRET": "<client secret>",
        "GOOGLE_ACCOUNTS": "work,private",
        "GOOGLE_WORK_REFRESH_TOKEN": "<refresh token>",
        "GOOGLE_PRIVATE_REFRESH_TOKEN": "<refresh token>"
      }
    }
  }
}
```

The refresh tokens come from the consent tool above, one per account; a deployment that
serves one account can pass `--account work` in `args` and declare that account alone
(`"GOOGLE_ACCOUNTS": "work"` and its token) instead of listing several.

The read server's tools are read-only and named `google_mail_<verb>_<noun>`. Results are capped, at
200 rows or 64 KB unless a tool has a cap of its own, with a note on how to see the rest.
`google_mail_search_messages` shows at most 23 messages a call: one list request, 5 quota
units, and one request per message, 20 units each, so at most 24 requests and 465 units.
Its answer carries `next_page_token`, which `page_token` takes for the next page, and
`google_mail_list_messages` pages through the ids alone.
A page of the search returns whole up to 160 KB, 23 messages whose To and Cc hold some 165
addresses together; a longer page is cut by its rows, and its note says to ask again with a
smaller `max_results` and every other argument unchanged, since the token follows the page's
last row.
`google_mail_get_thread` reads a long thread in parts with `start` and `limit`: a part that
ends before the thread does says in `meta.notes` how many messages the thread holds, the part
asked for and the `start` to resume with, which a cut answer's note replaces: it ends with
where to resume. A thread whose answer fits the cap comes whole, and a longer one is cut by its
rows, each text whole: a message whose row alone passes the cap is named in `meta.notes` by its
id and its place, with `google_mail_get_message`, which reads its text in parts, and the `start`
that goes on with the thread after it, since the cut's note names no `start` past that row. A
`start` past the thread's last message is refused, naming how many the thread holds.
`google_mail_get_message` returns a message whose answer fits the cap whole, and a longer text
in parts, the most that fits, which `start` and `limit` pick: each part's note names the
text's length and the `start` to resume with. Only a message whose answer leaves no room under
the cap for a part of its text, as where its headers or its attachments' list alone pass the
cap, comes back as its first 64 KB with a note, and is read in a mail client.
`google_mail_get_draft` answers a draft's text past the cap in the same parts, by its own
`start` and `limit`, and a draft whose answer leaves no such room as its first 64 KB.
`google_mail_get_label` reads one label with its message and thread counts and its colour,
which `google_mail_list_labels` leaves out; the descriptions of `google_mail_list_messages`,
`google_mail_search_messages` and `google_mail_list_drafts` name it for a label's true count,
since their `result_size_estimate` is Gmail's estimate.
`google_mail_list_send_as` lists the addresses that the mailbox sends as, Gmail's "Send mail
as": its primary and each alias, with the alias's verification status, `accepted` or
`pending`, its display name, reply-to address, signature and SMTP relay, never the relay's
username or password, which Gmail does not answer; one request of 1 quota unit, under either
scope set.
`google_mail_get_attachment` reads one attachment that `google_mail_get_message` lists, by its
`attachment_id`: a text file as text, a PDF as its pages' text and anything else as base64,
`form` naming which, and over the cap its first 64 KB with a note.
The server serves every declared account, and every tool but `google_mail_list_accounts`
takes `account`. `--account <name>` binds the server to one account: every tool acts on it,
takes no `account` and refuses a call that names one, and the server stops at startup
unless that account is declared with its refresh token. `--http` serves streamable HTTP instead of stdio, on a loopback `--host` only
(`127.0.0.1`, `localhost`, `::1`): the server reaches every declared mailbox and carries no
authentication, so serving it beyond loopback takes `--allow-remote` and a gateway in front.

The write tools run in a server of their own, `xippios-google-mail-mcp-write`, so a
client of the read server never sees one; it takes `--account` too, and core holds it to
a loopback `--host` over `--http` unless `--allow-remote` is passed:

```json
{
  "mcpServers": {
    "google-mail-write": {
      "command": "uvx",
      "args": ["--from", "xippios-google-mail[mcp]", "xippios-google-mail-mcp-write"],
      "env": {
        "GOOGLE_CLIENT_ID": "<client id>.apps.googleusercontent.com",
        "GOOGLE_CLIENT_SECRET": "<client secret>",
        "GOOGLE_ACCOUNTS": "work,private",
        "GOOGLE_WORK_REFRESH_TOKEN": "<refresh token>",
        "GOOGLE_PRIVATE_REFRESH_TOKEN": "<refresh token>"
      }
    }
  }
}
```

Its refresh tokens come from `xippios-google-mail-auth --scopes write`; a deployment that
only reads keeps the default `read` grant, which cannot change a mailbox.

Eleven write tools store a draft (`google_mail_create_draft`), replace its message
(`google_mail_update_draft`), send it (`google_mail_send_draft`), delete it
(`google_mail_delete_draft`), send a message (`google_mail_send_message`), change a
message's labels (`google_mail_modify_message`), move a message to the trash
(`google_mail_trash_message`) and take it out again (`google_mail_untrash_message`), and
make, change and delete a label (`google_mail_create_label`, `google_mail_update_label`,
`google_mail_delete_label`). Every one returns a preview and changes nothing unless it is
called with `confirm=true`, and `reads` names what the preview read. The preview of a
message to send or to store shows the address that it goes out from, `from_`, which it reads
as `google_mail_get_profile` does, or as the mailbox's send-as list holds it where
`send_as_email` names one, or as the draft holds it where `google_mail_update_draft` keeps its
From, its From where the message carries one, To, Cc, Bcc, Subject,
In-Reply-To and References and the body's first 10 lines. The tools that change, trash and restore a message read it first,
as `google_mail_search_messages` shows one, show its sender, subject and labels and refuse an
id that names no message; `google_mail_modify_message` reads the mailbox's labels too and
refuses a label id that no label has. The three tools that take a draft's `id` read the draft
first, as `google_mail_get_draft` does, and refuse an id that names no draft before any
write; the read server's `google_mail_list_drafts` lists the drafts' ids, and shows whether
a draft was stored or deleted where a confirmed call failed. `google_mail_update_draft`
without `in_reply_to_message_id` keeps the draft's conversation, its thread, In-Reply-To and
References, where the draft answers a message, and an empty `subject` keeps the draft's
subject; its confirmed call reads the draft's headers first (`format=metadata`, 20 units).
Gmail kept such a draft in its conversation under the draft's own subject. Another subject in
a kept conversation is a risk, since Gmail's threading rule asks the Subject headers to
match: the preview warns of it, and the package holds no recording of what Gmail does then.
A new draft leaves the conversation. The update's message is the call's whole message: a
file or an HTML part of the draft that the call does not give again is removed, and so is a
Cc or Bcc recipient of the draft that it gives in none of `to`, `cc` and `bcc`. The preview's `warnings` names
each, the recipients by their count, as the previews of the three tools that compose name a
subject that stays empty. The tools that
change and delete a label read it first, as `google_mail_get_label` does, show it in the
preview and refuse an id that names no label, and `google_mail_update_label` changes only the
fields that it is given; the preview of `google_mail_create_label` shows the fields that the
call would send and reads nothing. Confirmed, a tool sends its write once and returns Gmail's
answer: the draft, or the message with its labels, or the label; `google_mail_delete_draft`
and `google_mail_delete_label`, which Gmail answers without a body, return the package's
acknowledgement, `{"performed": true, "id": "<the draft's or the label's id>"}`.
A message is plain text in UTF-8, with an HTML version beside it in `html` and files in
`attachments`, each a `filename`, a `mime_type` and its `data` in base64, which the preview
names with its type and size; the preview of `google_mail_send_draft` names a stored draft's
files too and says whether the draft has a plain text and an HTML part. To, Cc and Bcc hold
500 recipients together at most, more are refused before any request, and a recipient's
domain outside ASCII is sent in its IDNA form (`xn--bcher-kva.example` for
`bücher.example`). Gmail sets From to the account's address unless `send_as_email` names
another address that the mailbox sends as: its primary address or an alias that
`google_mail_list_send_as` lists as `accepted`, compared without regard to case. The From
then carries that row's display name and address, and no signature, which Gmail adds in its
web interface alone. A display name or a line break in `send_as_email` is refused before any
request, and an address that the list lacks or holds as an alias not accepted after the
list's read, 1 quota unit in the place of the account's address, which the confirmed call
reads too, and the refusal names each read that the call sent, the draft's or the
original's among them (https://github.com/xippios/sdk-google-mail/issues/150).
`google_mail_send_draft` sends a draft from the From that it holds.
`google_mail_update_draft` without `send_as_email` keeps the From of its draft where that
From names one address, and with `in_reply_to_message_id` writes none, so Gmail sets the
account's address, which its preview warns of where the draft went from another. A reply (`in_reply_to_message_id`) joins the
original's conversation and reads the original's headers first, its preview too, and takes
no From but the one that `send_as_email` names. A message taken out of the trash gets back no label that the
trash took, `INBOX` among them (`docs/upstream/OBSERVED.md`), which
`google_mail_modify_message` adds again. The write tools are no HTTP routes.

An id that names nothing in the account is refused with Gmail's reason and message and what to
check: the id may belong to another account, a draft's id is not the id of its message, a label
is named by its id, and a draft's deletion sent twice meets the same refusal. A 403 of a
reason that the package does not word itself carries Gmail's reason and message whole too.
`google_mail_list_messages` and `google_mail_list_drafts` take a `max_results` from 1 to 500,
Gmail's bound, and refuse another before any request. `label_ids` takes ids as
`google_mail_list_labels` lists them, a system label's in capitals (`INBOX`). Gmail refuses
some ids that no label has itself, `inbox` among them, and the refusal says how a label is
named; others it answers as an empty list (`docs/upstream/OBSERVED.md`), so where
`google_mail_list_messages` or `google_mail_search_messages` finds no message, it reads the
labels once more, one request of 1 quota unit, and refuses an id that no label has. An
attachment's id that names no attachment is refused by Gmail, and the refusal says that
`google_mail_get_message` lists a message's attachment ids. A refusal of a composed message names a
recipient by its place in its list, `to[2]`, never by its address, and says that a subject, an
address or a file's name must not hold a line break.

## Google's rule on AI agents

Google's quota page for the Gmail API, as the snapshot of the documentation holds it
(`docs/upstream/pages/quota.md`), says:

> MCP requirement enforcement starts February 1, 2027. External AI agents or similar access
> tools calling Google Workspace data must use Google Workspace MCP servers or `gwscli`.
> Internal agentic use cases aren't required to use MCP and can choose to use REST APIs, MCP
> servers, or `gwscli`.

The package's two MCP servers give an agent a mailbox through the Gmail REST API, so the rule
bears on an operator who runs them. The page that the quota page names for the policy's
details, [Usage tiers and quotas for Google Workspace APIs and MCP
servers](https://developers.google.com/workspace/guides/quota-usage-tiers), which the snapshot
does not keep, says: "Starting February 1, 2027, external AI agents or similar access tools
that call Google Workspace REST APIs directly instead of MCP are limited to Standard Tier
quotas, regardless of the tier selected." Its exception for internal use
"applies only to projects used by users within the same Google Workspace organization" and
asks for "a Cloud project that uses an internal OAuth audience, service accounts, or both,
with no external OAuth consent screen or external OAuth clients".

The words quoted here do not say whether a server that an operator runs on its own OAuth
client, for its own mailboxes, is an external agent or an internal use; by the exception's
condition, a project with an external OAuth consent screen or an external OAuth client cannot
hold the exception either way. An operator reads both pages for its own case: the package's
servers call the REST API, and nothing in the package changes on that day.

## Status

<!-- Core's family check (tests/test_family.py) reads this table: keep the "## Status"
heading and the "Task function" column. Each row's Task function cell starts with the
task's name in backticks, alone or as its call (`get_data(code, year)`); several tasks in
one row are backticked names separated by commas; prose may follow. The tables list
exactly tasks.__all__ and tasks_write.__all__. -->

| Upstream operation | Task function | MCP tool | Status |
| --- | --- | --- | --- |
| none: the declared accounts | `list_accounts` | `google_mail_list_accounts` | available; names only, no request |
| `GET gmail/v1/users/{userId}/profile` (`users.getProfile`) | `get_profile(account)` | `google_mail_get_profile` | available; `userId` `me`, the account's own |
| `GET gmail/v1/users/{userId}/labels` (`users.labels.list`) | `list_labels(account)` | `google_mail_list_labels` | available; the label ids `label_ids` takes |
| `GET gmail/v1/users/{userId}/labels/{id}` (`users.labels.get`) | `get_label(account, id)` | `google_mail_get_label` | available; one label with its message and thread counts and its colour |
| `GET gmail/v1/users/{userId}/messages` (`users.messages.list`) | `list_messages(account, *, q=None, label_ids=None, max_results=None, page_token=None, include_spam_trash=False)` | `google_mail_list_messages` | available; ids only, one page; `q` in Gmail's search syntax, verbatim; `result_size_estimate` upstream's estimate, `meta.total` `None`; `max_results` from 1 to 500; after a page without messages a label id that no label has refused (`users.labels.list`, 1 quota unit) |
| `users.messages.list`, then `GET gmail/v1/users/{userId}/messages/{id}` (`users.messages.get`, `format=metadata`) per id | `search_messages(account, q, *, label_ids=None, max_results=20, page_token=None, include_spam_trash=False)` | `google_mail_search_messages` | available; one page: From, To, Cc, Subject, Date, labels, time, size and snippet per message, and `next_page_token`; `max_results` from 1 to 23 (5 quota units for the list, 20 a message); after a search without messages a label id that no label has refused (`users.labels.list`, 1 quota unit) |
| `GET gmail/v1/users/{userId}/messages/{id}` (`users.messages.get`, `format=full`) | `get_message(account, id, *, include_html=False, start=0, limit=None)` | `google_mail_get_message` | available; the decoded view: thirteen headers, the plain text, else the text of the HTML, with `text_from`, the HTML on request, the attachments' metadata (no content); a text past the result cap in parts by `start` and `limit` |
| `GET gmail/v1/users/{userId}/messages/{messageId}/attachments/{id}` (`users.messages.attachments.get`) | `get_attachment(account, message_id, id)` | `google_mail_get_attachment` | available; one attachment's content: a text file's text, a PDF's text by pypdf, else Gmail's base64; the bytes whole in Python (`content`) |
| `GET gmail/v1/users/{userId}/threads/{id}` (`users.threads.get`, `format=full`) | `get_thread(account, id, *, start=0, limit=None)` | `google_mail_get_thread` | available; each message's decoded view, text only; `start` and `limit` read a long thread in parts, a part short of its end noted with the thread's length, a `start` past its end refused; every text whole, a message whose row alone passes the result cap named in a note with `get_message` and the `start` after it |
| `GET gmail/v1/users/{userId}/drafts` (`users.drafts.list`) | `list_drafts(account, *, q=None, max_results=None, page_token=None, include_spam_trash=False)` | `google_mail_list_drafts` | available; ids only, one page, and `next_page_token`; `q` in Gmail's search syntax, verbatim; `max_results` from 1 to 500 |
| `GET gmail/v1/users/{userId}/drafts/{id}` (`users.drafts.get`, `format=full`) | `get_draft(account, id, *, start=0, limit=None)` | `google_mail_get_draft` | available; the draft's id and its message's decoded view, text only; a text past the result cap in parts by `start` and `limit` |
| `GET gmail/v1/users/{userId}/settings/sendAs` (`users.settings.sendAs.list`) | `list_send_as(account)` | `google_mail_list_send_as` | available; the primary address and each send-as alias, one row each: its display name, reply-to address, whether it is the primary and the default, an alias's verification status, its signature and its SMTP relay without the relay's username and password; 1 quota unit |
| `POST gmail/v1/users/{userId}/drafts` (`users.drafts.create`) | `create_draft(account, *, to, subject, body, cc=None, bcc=None, in_reply_to_message_id=None, html=None, attachments=None, send_as_email=None, confirm=False)` | `google_mail_create_draft` (write server) | available; a preview unless `confirm=True`, which reads the account's address (`users.getProfile`), or with `send_as_email` the mailbox's send-as list (`users.settings.sendAs.list`), which the confirmed call reads too and whose row gives the From; an HTML part and attachments on request, 500 recipients at most; a reply reads the original's headers (`users.messages.get`, `format=metadata`) |
| `PUT gmail/v1/users/{userId}/drafts/{id}` (`users.drafts.update`) | `update_draft(account, id, *, to, subject, body, cc=None, bcc=None, in_reply_to_message_id=None, html=None, attachments=None, send_as_email=None, confirm=False)` | `google_mail_update_draft` (write server) | available; without `confirm=True` a preview that reads the draft (`users.drafts.get`) and the account's address (`users.getProfile`), or with `send_as_email` the mailbox's send-as list (`users.settings.sendAs.list`), and refuses an unknown id, its `warnings` naming each file and HTML part of the draft that the call drops, the count of its Cc and Bcc recipients that it drops, a kept conversation under another subject and a draft's other sender that a reply does not keep; an HTML part and attachments on request; a reply reads the original's headers, and without one the draft keeps its conversation, its From where it names one address unless `send_as_email` names another, and, for an empty `subject`, its subject, which the confirmed call reads first (`users.drafts.get`, `format=metadata`) |
| `POST gmail/v1/users/{userId}/drafts/send` (`users.drafts.send`) | `send_draft(account, id, *, confirm=False)` | `google_mail_send_draft` (write server) | available; without `confirm=True` a preview that reads the draft (`users.drafts.get`), shows its headers, first lines and attachments and refuses an unknown id |
| `DELETE gmail/v1/users/{userId}/drafts/{id}` (`users.drafts.delete`) | `delete_draft(account, id, *, confirm=False)` | `google_mail_delete_draft` (write server) | available; without `confirm=True` a preview that reads the draft (`users.drafts.get`) and refuses an unknown id; deleted permanently, not trashed |
| `POST gmail/v1/users/{userId}/messages/send` (`users.messages.send`) | `send_message(account, *, to, subject, body, cc=None, bcc=None, in_reply_to_message_id=None, html=None, attachments=None, send_as_email=None, confirm=False)` | `google_mail_send_message` (write server) | available; a preview unless `confirm=True`, which reads the account's address (`users.getProfile`), or with `send_as_email` the mailbox's send-as list (`users.settings.sendAs.list`), which the confirmed call reads too; plain text in UTF-8, an HTML part and attachments on request, 500 recipients at most, From set by Gmail or, with `send_as_email`, the row of the send-as list that it names |
| `POST gmail/v1/users/{userId}/messages/{id}/modify` (`users.messages.modify`) | `modify_message(account, id, *, add_label_ids=None, remove_label_ids=None, confirm=False)` | `google_mail_modify_message` (write server) | available; without `confirm=True` a preview that reads the message (`users.messages.get`, `format=metadata`) and the labels (`users.labels.list`) and refuses an unknown id or label id; label ids only, 100 each at most |
| `POST gmail/v1/users/{userId}/messages/{id}/trash` (`users.messages.trash`) | `trash_message(account, id, *, confirm=False)` | `google_mail_trash_message` (write server) | available; without `confirm=True` a preview that reads the message (`users.messages.get`, `format=metadata`) and refuses an unknown id; `untrash_message` undoes it |
| `POST gmail/v1/users/{userId}/messages/{id}/untrash` (`users.messages.untrash`) | `untrash_message(account, id, *, confirm=False)` | `google_mail_untrash_message` (write server) | available; without `confirm=True` a preview that reads the message (`users.messages.get`, `format=metadata`) and refuses an unknown id; a message in the trash, which `search_messages` finds with `include_spam_trash=True`; no label that the trash took comes back |
| `POST gmail/v1/users/{userId}/labels` (`users.labels.create`) | `create_label(account, *, name, message_list_visibility=None, label_list_visibility=None, color=None, confirm=False)` | `google_mail_create_label` (write server) | available; a preview unless `confirm=True`, which reads nothing |
| `PATCH gmail/v1/users/{userId}/labels/{id}` (`users.labels.patch`) | `update_label(account, id, *, name=None, message_list_visibility=None, label_list_visibility=None, color=None, confirm=False)` | `google_mail_update_label` (write server) | available; only the fields given change; without `confirm=True` a preview that reads the label (`users.labels.get`) and refuses an unknown id |
| `DELETE gmail/v1/users/{userId}/labels/{id}` (`users.labels.delete`) | `delete_label(account, id, *, confirm=False)` | `google_mail_delete_label` (write server) | available; without `confirm=True` a preview that reads the label (`users.labels.get`) and refuses an unknown id; deleted permanently and removed from every message |

## Upstream terms and attribution

Data comes from Gmail (https://developers.google.com/workspace/gmail/api), on whatever terms upstream
states for it, if any; this package adds no rights to it. Documentation snapshot and its
attribution: `docs/upstream/FETCHED.md`.

## Workflows

`ci.yml` runs ruff, its format check, mypy, pytest and pre-commit on Python 3.12, 3.13 and
3.14, requires a changelog entry of every pull request but Dependabot's and refuses a
fixture file over 256 KiB that a pull request adds or changes. It runs on every pull request and,
called by `publish.yml`, once for a release, and its job `ci` is the check the
organization's ruleset requires. It is handed no secret, and no variable switches it off.

`publish.yml` is the release train (conventions §12): on a push to `main` whose
`pyproject.toml` names a version that has no tag yet and has its section in `CHANGELOG.md`,
it runs `ci.yml`, refuses a core pinned to git, tags the merge commit, builds the package
and, once a reviewer of the environment `pypi` approves the run, publishes it to PyPI by
trusted publishing. Every push to `main` and a dispatch start it, and a push that brings no
release ends quietly. It is handed no secret: the step that tells a release is handed the
job's token as `GH_TOKEN`, the tag goes with the job's token and PyPI trusts the workflow
itself. Its job `tag` holds the one checkout of the repository that keeps its credentials,
since it pushes the tag with the job's token; every other checkout sets
`persist-credentials: false` (conventions §13). No variable switches it off.

`live.yml` runs every `live` test against the upstream with `--tb=short --assert=plain`, so
its public log holds neither a failing test's arguments nor the values an assertion compared.
It runs every night at 02:37 UTC and on demand, never on a pull request.
Its pytest step alone is handed `XIPPIOS_LIVE_TESTS` and, each from the secret of the same
name, `GOOGLE_DEMO_REFRESH_TOKEN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, so the checkout, setup-uv and `uv sync` see none.
A variable `WORKFLOW_LIVE` of `off`, the repository's over the organization's, switches it off.

`conventions.yml` calls the organization's review of a pull request against the documents
listed under Documents below, the check `conventions / conventions`, when a pull request
opens, is pushed to, reopens or is edited, and on a push to `main` or a dispatch the review
of the range of commits, `range / range`. It hands the review the organization's
secret of the model's key, by name. A variable `WORKFLOW_CONVENTIONS` of `off`, the
repository's over the organization's, switches both off.

`adr-index.yml` calls the organization's check of the ADR index, `adr-index / adr-index`,
which runs `scripts/adr_index.py --check`, when a pull request opens, is pushed to or
reopens. It hands over nothing, and the called workflow reads its switch itself: a variable
`WORKFLOW_ADR_INDEX` of `off`, the repository's over the organization's, skips the check.

`siblings.yml` runs `.github/scripts/check-siblings.sh`, which installs the wheel beside
every sibling on PyPI under the same provider namespace that shares its core minor and
beside the source packages it depends on, and proves that the namespace levels stay portions
(sdk-core ADR-0006, sdk-core ADR-0021). It runs on every pull request and push to `main`, a
check the ruleset does not require, in a workflow of its own, since `ci.yml` is core's file,
which `publish.yml` calls for a release. It hands the script the job's read-only token as
`GITHUB_TOKEN`, for the listing of the organization's repositories, since GitHub limits the
calls of a runner without one. A variable `WORKFLOW_SIBLINGS` of `off`, the repository's
over the organization's, switches it off.

## Documents

- sdk-core: [docs/conventions.md](https://github.com/xippios/sdk-core/blob/main/docs/conventions.md) — the conventions every xippios source package follows: its layout, names, results, tests and releases.
- sdk-core: [docs/adr.md](https://github.com/xippios/sdk-core/blob/main/docs/adr.md) — the index of the family's architecture decisions, which the conventions cite.
- sdk-core: [docs/definition-of-done.md](https://github.com/xippios/sdk-core/blob/main/docs/definition-of-done.md) — what a change satisfies before its pull request is opened.
- sdk-core: [docs/review-checklist.md](https://github.com/xippios/sdk-core/blob/main/docs/review-checklist.md) — what the review of a pull request checks, in order.
- sdk-google-mail: [docs/adr.md](https://github.com/xippios/sdk-google-mail/blob/main/docs/adr.md) — the index of this package's own decisions, generated from the records in `docs/adr/`.
- sdk-google-mail: [docs/upstream/FETCHED.md](https://github.com/xippios/sdk-google-mail/blob/main/docs/upstream/FETCHED.md) — the snapshot of the upstream documentation, the reference for names, parameters and semantics.
- sdk-google-mail: [docs/upstream/OBSERVED.md](https://github.com/xippios/sdk-google-mail/blob/main/docs/upstream/OBSERVED.md) — what Gmail and Google's token endpoint do that no page of the documentation states, each note with its probe.

## Licence

Apache-2.0. See [LICENSE](https://github.com/xippios/sdk-google-mail/blob/main/LICENSE).
