# What the Gmail API does but never documents

Notes, written by hand, on what Gmail and Google's token endpoint do that no file of this
snapshot states (sdk-core's conventions §3, sdk-core ADR-0028). `discovery.json` is the
reference for names and parameters, and the files under `pages/` for the limits, the errors
and the exchange of tokens. `_auth.py`, `_client.py` and `_compose.py` follow the notes below
where those files are silent or say something else. `scripts/refresh_upstream.py` neither
writes nor checks this file, and the `FETCHED.md` that it writes lists the file in a row of its
own.

Each note ends with its probe: the date, the operation, by its id in `discovery.json` or, at
the token endpoint, by its method and address, and the sample, a recording under
`tests/fixtures/` whose `recorded_at` gives the time of the request. What was seen and kept in
no answer is said in words. The notes were written on 2026-12-02 from the recordings that the
repository holds (https://github.com/xippios/sdk-google-mail/issues/35), and no request was
sent to write them. Those of 2026-12-04 come from the recordings of that day, whose requests
were sent to settle them (https://github.com/xippios/sdk-google-mail/issues/96,
https://github.com/xippios/sdk-google-mail/issues/21,
https://github.com/xippios/sdk-google-mail/issues/7,
https://github.com/xippios/sdk-google-mail/issues/22,
https://github.com/xippios/sdk-google-mail/issues/24). The probes of 2026-12-18 come from
the recordings of that day, whose requests were sent for an update that keeps a draft's
conversation (https://github.com/xippios/sdk-google-mail/issues/131) and, in three reads, for
the refusals of an attachment id and of label ids
(https://github.com/xippios/sdk-google-mail/issues/126,
https://github.com/xippios/sdk-google-mail/issues/127). Those of 2026-12-23 come from the
recordings of that day, whose requests were sent for a message from one of the mailbox's
addresses (https://github.com/xippios/sdk-google-mail/issues/150).

## Refusals

### A call that the grant does not cover: HTTP 403 `insufficientPermissions`

The error page counts it under HTTP 401 `authError`: "Missing authorization for the requested
scopes can also cause this error" (`docs/upstream/pages/handle-errors.md`). Gmail answered it
with HTTP 403. In the body, `error.status` is `PERMISSION_DENIED`, `error.errors[0].reason` is
`insufficientPermissions`, `error.message` is "Request had insufficient authentication scopes."
and one of `error.details` has the `reason` `ACCESS_TOKEN_SCOPE_INSUFFICIENT`. The answer has
the header `WWW-Authenticate: Bearer realm="https://accounts.google.com/",
error="insufficient_scope", scope="..."`, whose `scope` lists the scopes that the method takes:
each one that `discovery.json` names for it, `gmail.modify` among them, and others that it does
not name, such as `gmail.modify.restricted`.

The package reads both: the `reason` tells the refusal, and the narrowest of its scope sets
that the header lists is the one that the message says to consent to.

Probe: 2026-10-29, `gmail.users.messages.modify` with the empty body `{}` under a grant of
`gmail.readonly` alone; sample `tests/fixtures/messages_modify/insufficient_permissions.json`.

### No recorded answer carries a quota header or a `Retry-After`

The quota page (`docs/upstream/pages/quota.md`) gives Gmail's limits in units a minute, and the
error page (`docs/upstream/pages/handle-errors.md`) the body of the HTTP 403 that a spent one
answers and an HTTP 429 "with a retry time". Neither names a header that states a limit, what
is left of it or when to try again. No recording has one, of Gmail's answers or of the token
endpoint's, the refusals HTTP 400, 401, 403 and 404 among them.

No refusal of a spent quota was ever recorded, so whether such an answer has a header is not
known. The package reads its body as the error page prints it and takes the wait from the
quota's own window, a minute.

Probe: 2026-10-29, 2026-12-02 and 2026-12-04, every recording under `tests/fixtures/`, among them
`gmail.users.messages.list` in `tests/fixtures/list_messages/ok.json` and
`gmail.users.messages.send` in `tests/fixtures/send_message/ok.json`.

### A page token that no page gave: HTTP 400 `invalidArgument`

The error page's sample of an HTTP 400 has the `reason` `badRequest`, and the page says that
other issues can cause a 400 without naming their reasons (`docs/upstream/pages/handle-errors.md`).
`discovery.json` says of `pageToken` only that it retrieves "a specific page of results". Gmail
answered a `pageToken` that no page had given with HTTP 400: in the body, `error.status` is
`INVALID_ARGUMENT`, `error.errors[0].reason` is `invalidArgument` and `error.message` is
"Invalid pageToken".

The package reads it as every HTTP 400 of a read, an `InvalidRequestError` that names the
reason and the message.

Probe: 2026-12-04, `gmail.users.messages.list` with `pageToken=not-a-page-token`; sample
`tests/fixtures/list_messages/bad_token.json`.

### An attachment id that names no attachment: HTTP 400 `invalidArgument`

`discovery.json` says of `messages.attachments.get`'s `id` "The ID of the attachment" and of
its `messageId` "The ID of the message containing the attachment", and nothing of either
naming nothing. Gmail answered an invented attachment id on an invented message id with HTTP
400, not 404: in the body, `error.status` is `INVALID_ARGUMENT`, `error.errors[0].reason` is
`invalidArgument` and `error.message` is "Invalid attachment token". So whether it answers a
message id that names no message, beside an attachment id that it takes, with a 404 was not
seen.

The package reads it as every HTTP 400 of a read, an `InvalidRequestError` that names the
reason and the message, and adds that an attachment is named by its message's id and the
`attachment_id` that `get_message` lists.

Probe: 2026-12-18, `gmail.users.messages.attachments.get` with the message id
`1000000000000000` and an invented attachment id, which the recorder wrote as `att-1`; sample
`tests/fixtures/get_attachment/missing.json`.

### A system label in lowercase and a word that no label has as its id: HTTP 400 `invalidArgument`

`discovery.json` says of `labelIds` "Only return messages with labels that match all of the
specified label IDs". Gmail answered `labelIds=inbox`, the system label `INBOX` in lowercase,
and `labelIds=Receipts`, a word that no label of the mailbox has as its id, each with HTTP
400: in the body, `error.status` is `INVALID_ARGUMENT`, `error.errors[0].reason` is
`invalidArgument` and `error.message` is "Invalid label: " and the value as sent. What it
answers to the name of a label that stands was not seen.

The package reads it as every HTTP 400 of a read and adds that a label is named by its id, a
system label's in capitals, and that `list_labels` lists the ids; it reads no labels after it.

Probe: 2026-12-18, `gmail.users.messages.list` with `labelIds=inbox` and with
`labelIds=Receipts`, each with `maxResults=1`; samples
`tests/fixtures/messages_list/label_lowercase.json` and
`tests/fixtures/messages_list/label_name.json`.

### `Label_0000000000`, which no label has, is no refusal

`discovery.json` says of `labelIds` "Only return messages with labels that match all of the
specified label IDs", and nothing of an id that names no label. Gmail
answered a label id that no label of the mailbox has with HTTP 200, a `resultSizeEstimate` of
0 and no `messages`, as it answered a query that matched no message.

So the package reads the labels where such an answer is empty, one `labels.list` of 1 quota
unit, and refuses an id that no label has, naming it and `list_labels`; a label that stands
keeps the empty answer.

Probe: 2026-12-04, `gmail.users.messages.list` with `labelIds=Label_0000000000`; samples
`tests/fixtures/list_messages/unknown_label.json`, and `tests/fixtures/list_messages/updates.json`
for the query `category:updates`, which matched no message of the mailbox.

## The token endpoint

### A refresh's answer says when the refresh token runs out

The guides name `refresh_token_expires_in` in the answer to the exchange of an authorization
code and say that it "is only set when the user grants time-based access"
(`docs/upstream/pages/oauth2-web-server.md`, "Step 5: Exchange authorization code for refresh
and access tokens"). Their sections on the refresh name no such field. Both recorded answers to
a refresh carry it, with 600661 and 604649 seconds, each a little less than the 7 days after
which a refresh token runs out that was issued while the consent screen's publishing status is
"Testing" (`docs/upstream/pages/oauth2.md`, "Refresh token expiration"), as the test account's
is (https://github.com/xippios/sdk-google-mail/issues/28). Neither answer holds a
`refresh_token` or an `id_token`.

Probe: 2026-10-29, `POST https://oauth2.googleapis.com/token` with the `grant_type`
`refresh_token`; samples `tests/fixtures/oauth2_token/ok.json` under a grant of
`gmail.readonly`, and `tests/fixtures/oauth2_token/write.json` under one of `gmail.modify`.

## A composed message

### Gmail sets the From, Date and Message-ID that a sent message leaves out

`discovery.json` asks for a message as RFC 2822 text in `raw` and says of no header that Gmail
adds it. The package writes none of the three, and a message that it sent has them, which
Gmail names `From`, `Date` and `Message-Id`; so does a draft that it stored, before any send.
The recording of 2026-10-29 shows the Message-ID alone, and those of 2026-12-04 show all three:
the draft read whole, and the two messages of the thread, each a draft that `drafts.send` sent.

Probe: 2026-10-29, `gmail.users.messages.get` with `format=metadata` on a message that the
recorder had sent through `send_message` just before, the exchange that
https://github.com/xippios/sdk-google-mail/blob/v0.2.0/tests/fixtures/send_message/ok.json
holds; sample `tests/fixtures/create_draft/reply.json`. 2026-12-04, `gmail.users.drafts.get`
and `gmail.users.threads.get` with `format=full`; samples `tests/fixtures/get_draft/ok.json`
and `tests/fixtures/get_thread/two.json`.

### A file of a sent message comes back by an `attachmentId`, and its read without one

`discovery.json` says of a part's `body.attachmentId` "When present, contains the ID of an
external attachment that can be retrieved in a separate `messages.attachments.get` request.
When not present, the entire content of the message part body is contained in the data field.",
but not when it is present. Both files of a message that the package sent, a text file of 62
bytes and a PDF of 862, came back as parts with a `filename` and an `attachmentId` and no
`data`, and its plain text and HTML part with `data` and no `attachmentId`. A file named in
RFC 2231's form, `Notiz ü.txt`, came back with that name decoded. `messages.attachments.get`
answered `size` and `data` alone, its `data` base64url with the padding, as the message's own
parts carried theirs; `_decode.py` reads `data` with or without it.

Probe: 2026-12-04, `gmail.users.messages.send` of a message with a text file and a PDF, then
`gmail.users.messages.get` with `format=full` and `gmail.users.messages.attachments.get` of
each file; samples `tests/fixtures/send_message/attached.json`,
`tests/fixtures/get_message/attached.json`, `tests/fixtures/get_attachment/text.json` and
`tests/fixtures/get_attachment/pdf.json`.

### Gmail takes a message whose From names an accepted alias

`discovery.json` says of a send-as row's `sendAsEmail` "The email address that appears in the
"From:" header for mail sent using this alias." and of its `smtpMsa` that it is "An optional
SMTP service that will be used as an outbound relay for mail sent using this alias.", but not
how a message sent through the API names its alias. The package writes such a message's From
from the row of `settings.sendAs.list` that `send_as_email` names. Gmail answered HTTP 200 to
`drafts.create` and `messages.send` of a message with the From of the mailbox's one accepted
alias, whose row names a relay in `smtpMsa`, to `drafts.update` of that draft with the From
that the package kept from it, and to `drafts.send` of the updated draft. The two messages,
each sent to the mailbox itself, came back in the send's answer under `UNREAD`, `SENT` and
`INBOX`, as the message of the note on `messages.untrash` below did, and `messages.trash` left
each `UNREAD`, `TRASH` and `SENT`. The draft, read before and after its update, and each sent
message carry one `From`.

Which address that From names the recordings do not hold: the recorder writes every address of
a message `user@example.com` and keeps a write's `raw` as `REDACTED`, so the From of a
read-back reads the same whether Gmail kept the alias's address or put the primary's in its
place. The live test that sends from the alias compares the address at run time.

Probe: 2026-12-23, `gmail.users.settings.sendAs.list`, then `gmail.users.drafts.create`,
`gmail.users.drafts.get` with `format=full`, `gmail.users.drafts.update` after its read with
`format=metadata`, `gmail.users.drafts.get` again, `gmail.users.drafts.send`,
`gmail.users.messages.get` with `format=full` and `gmail.users.messages.trash` of the sent
message, then `gmail.users.messages.send`, `gmail.users.messages.get` and
`gmail.users.messages.trash` of a message from the alias; samples
`tests/fixtures/create_draft/alias.json`, `tests/fixtures/create_draft/alias_2.json`,
`tests/fixtures/get_draft/alias.json`, `tests/fixtures/update_draft/alias_2.json`,
`tests/fixtures/get_draft/alias_updated.json`, `tests/fixtures/send_draft/alias.json`,
`tests/fixtures/get_message/alias.json`, `tests/fixtures/trash_message/alias.json`,
`tests/fixtures/send_message/alias_2.json`, `tests/fixtures/get_message/alias_sent.json` and
`tests/fixtures/trash_message/alias_sent.json`.

## Messages

### `messages.untrash` puts back no label that `messages.trash` took away

`discovery.json` says that `messages.trash` "Moves the specified message to the trash." and
that `messages.untrash` "Removes the specified message from the trash.", and nothing of the
other labels of the message. A message that the mailbox had sent to itself carried `UNREAD`,
`SENT` and `INBOX`; in the trash it carried `UNREAD`, `TRASH` and `SENT`, without `INBOX`.
`messages.untrash` took `TRASH` away and answered `UNREAD` and `SENT`: the message was out of
the trash, but not back in the inbox. A second `messages.trash` put `TRASH` back.

So a restored message is found by `search_messages` or under `SENT`, and `modify_message`
with `add_label_ids=["INBOX"]` puts it back in the inbox.

Probe: 2026-12-02 and 2026-12-04, `gmail.users.messages.send`, then
`gmail.users.messages.trash`, then on 2026-12-04 `gmail.users.messages.untrash` and
`gmail.users.messages.trash` of the message that `gmail.users.messages.get` showed in the
trash; samples `tests/fixtures/send_message/ok.json` and
`tests/fixtures/trash_message/ok.json` for a trash, and
`tests/fixtures/send_message/attached.json`, `tests/fixtures/search_messages/trashed_2.json`,
`tests/fixtures/untrash_message/ok.json` and `tests/fixtures/trash_message/again.json` for a
restore.

### Removing `TRASH` with `messages.modify` takes a message out of the trash

`discovery.json` says that `messages.modify` "Modifies the labels and the Classification Label
values on the specified message." and of `removeLabelIds` "A list IDs of labels to remove from
this message.", and nothing of `TRASH`. Gmail answered a `removeLabelIds` of `TRASH` alone, on
a message in the trash, with HTTP 200 and the labels that `messages.untrash` had left the same
message, `UNREAD` and `SENT`. The recording run then trashed the message once more, by a
request that it did not record.

So the line of `remove_label_ids` in `modify_message` says that `["TRASH"]` takes a message
out of the trash, as `untrash_message` does.

Probe: 2026-12-04, `gmail.users.messages.modify` with the body `{"removeLabelIds":["TRASH"]}`
on the message that `gmail.users.messages.trash` had just trashed again; samples
`tests/fixtures/modify_message/trash_label.json`, and
`tests/fixtures/untrash_message/ok.json` for the labels of a restore.

## Drafts

### `drafts.update` gives the draft's message a new id

`discovery.json` says that `drafts.update` "Replaces a draft's content." and names the draft by
its `id`, but not what becomes of its message's. Gmail's answer kept the draft's `id` and
gave its `message` a new `id`. The draft had been stored outside any thread, and its
`threadId` changed with the message's, to the new message's `id`. A reply draft, stored in
the thread of the message that it answers and updated with that `threadId`, its In-Reply-To,
its References and its subject, kept its thread, and its message took a new `id` too.

Probe: 2026-12-04, `gmail.users.drafts.update` on a draft that `gmail.users.drafts.create`
had stored just before; samples `tests/fixtures/create_draft/source.json` and
`tests/fixtures/update_draft/ok.json`; and 2026-12-18, `gmail.users.drafts.update` on a reply
draft that `gmail.users.drafts.create` had stored in its original's thread; samples
`tests/fixtures/create_draft/kept_2.json` and `tests/fixtures/update_draft/kept_2.json`.

### `drafts.send` answers the sent message under an id of its own

`discovery.json` says that `drafts.send` "Sends the specified, existing draft to the recipients
in the To, Cc, and Bcc headers." and answers a `Message`. Its `id` was not that of the draft's
message: Gmail gave the sent message a new one, in the thread of the draft's message. A reply
draft, stored in the thread of the message that it answers, was sent into that thread too.

Probe: 2026-12-04, `gmail.users.drafts.send` on the draft that `gmail.users.drafts.update`
had changed, and on a reply draft in its thread; samples `tests/fixtures/update_draft/ok.json`,
`tests/fixtures/send_draft/ok.json`, `tests/fixtures/create_draft/thread_2.json` and
`tests/fixtures/send_draft/reply.json`.

## Labels

### `labels.create` makes a label without the visibilities that it marks required

`discovery.json` marks `name`, `messageListVisibility` and `labelListVisibility` of
`schemas.Label` "required" for `labels.create`. Gmail made a label from a `name` and a `color`
alone and answered the two visibilities as `show` and `labelShow`. Its answer had no `type`
and no counts, which `labels.get` answered for the same label: `user`, and 0 messages and
threads.

So `create_label` sends only the fields that it is given, and its preview shows them.

Probe: 2026-12-04, `gmail.users.labels.create` with a `name` and a `color`, then
`gmail.users.labels.get` of the label made; samples `tests/fixtures/create_label/ok.json` and
`tests/fixtures/get_label/ok.json`.

### `labels.patch` changes the fields that it is sent and keeps the rest

`discovery.json` says of `labels.patch` "Patch the specified label." and nothing of the fields
that the body leaves out. Gmail changed the `name` that it was sent alone, kept the label's
`color` and both visibilities, and answered the whole label, with its `type` and counts.

So `update_label` sends only the fields that it is given, and its preview says that the label
keeps every other field.

Probe: 2026-12-04, `gmail.users.labels.patch` with a `name` alone, on the label that
`gmail.users.labels.create` had made just before; sample
`tests/fixtures/update_label/ok.json`.
