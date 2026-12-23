# sdk-google-mail — instructions for Claude Code

`xippios-google-mail` wraps Gmail as a typed Python client, an MCP server
and FastAPI routes, built on `xippios-core`. This file holds what an agent needs to work on
the package: what it wraps, its layout, its commands and what only it knows. The documents it
follows, sdk-core's conventions among them, are listed under
[`## Documents` in the README](README.md#documents); read them before you change a file. The
rules that no change breaks stand in `.claude/rules/never.md`, which Claude Code loads with
this file.

## What this package wraps

| | |
| --- | --- |
| Upstream | Gmail, https://developers.google.com/workspace/gmail/api |
| API base URL | `https://gmail.googleapis.com/gmail/v1/users/me` |
| Documentation | Gmail's discovery document, https://gmail.googleapis.com/$discovery/rest?version=v1, which the REST reference https://developers.google.com/workspace/gmail/api/reference/rest names (`SPEC_URL` of `scripts/refresh_upstream.py`), kept as `docs/upstream/discovery.json` with its keys sorted; beside it, as Markdown under `docs/upstream/pages/`, the quotas, the errors, the scopes, the Gmail Help article on search operators and Google's OAuth 2.0 overview and guides for desktop apps and web server applications (`/refresh-upstream`) |
| Credentials | an OAuth 2.0 bearer renewed from a refresh token per account: the operator's Desktop-app client `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, the account list `GOOGLE_ACCOUNTS` and one `GOOGLE_<NAME>_REFRESH_TOKEN` per account (`demo` declared by `GOOGLE_DEMO_REFRESH_TOKEN` alone, never listed), from the environment, the registry `TENANTS` in `_client.py`, core's `Tenants`; `RefreshTokenAuth` (`_auth.py`), a subclass of core's `RenewingBearerAuth`, exchanges the refresh token at `POST https://oauth2.googleapis.com/token`, keeps the access token, its expiry and the granted scopes in memory and sends the access token as a bearer, renewing it within 60 s of its expiry and, for a read, once more on a 401; nothing is written to disk; a refresh token comes from `xippios-google-mail-auth` (`_consent.py`), for the scope set `read` (`gmail.readonly`) or `write` (`gmail.modify`); the nightly `live.yml` passes the client pair and demo's token as org secrets |
| Rate limit | 60 requests per minute, burst 10, per account, enforced client-side in `_client.py` (`RATE_LIMIT`, one token bucket per account client: 10 requests at once, then one a second, so up to 70 in a minute from idle); set under the limit upstream documents (sdk-core ADR-0033), which counts quota units, not requests: 6,000 units per minute per user per project and 1,200,000 per minute per project, with the units per method on the quota page, `docs/upstream/pages/quota.md` (`getProfile` 1; `messages.get` 20, 60 with `format=full`, its default; `messages.send` and `drafts.send` 100 each; `threads.get` 40, 120 with `format=full`, its default and what `get_thread` sends). The sustained pace keeps the calls of 100 units or fewer within the per-user quota, 60 sends by `messages.send` or `drafts.send` in a minute spending 6,000, and every other call but a full `threads.get` costs 60 units or fewer, so even 70 of them spend at most 4,200. The pace can pass the quota twice: the burst lets 70 sends by `messages.send` or `drafts.send` through in a minute from idle, 7,000 units, and 51 full `threads.get` spend 6,120, the 60 of the sustained pace 7,200. The backstop for both is a `QuotaPolicy` per account (`account_config`, sdk-core ADR-0033, sdk-core ADR-0037) that reads upstream's 403 `rateLimitExceeded` and `userRateLimitExceeded` (Gmail documents no quota header and no `Retry-After`) and holds the account's requests back for 60 s, which `classify` maps to `RateLimitError` with `retry_after` 60 s, `dailyLimitExceeded` with 3,600 s |
| Token endpoint | `https://oauth2.googleapis.com/token`, the one other host the package sends to: `RefreshTokenAuth` exchanges an account's refresh token there inside core's auth flow, below the client's limiter, so no `RateLimit` paces it. Its pace comes from the bearer: one exchange per account per access token, which lives `expires_in` seconds and is renewed 60 s before it lapses, one more on a read's 401, single-flight, each ahead of a Gmail request the limiter paced; the OAuth pages of the snapshot state no request rate for the endpoint |
| Write tools | yes, eleven in `tasks_write.py`: the drafts' `create_draft`, `update_draft`, `send_draft` and `delete_draft`, the messages' `send_message`, `modify_message`, `trash_message` and `untrash_message`, and the labels' `create_label`, `update_label` and `delete_label`, served by the write server's entry point `xippios-google-mail-mcp-write` (`mcp_write.py`, registered with `read_only=False`, so core keeps `--http` on loopback without `--allow-remote`), never by the read server or the HTTP router; each takes `account` first and `confirm: bool = False` last, and without `confirm=True` sends nothing to the write endpoint and returns a preview, which reads what it shows (sdk-core ADR-0050); a confirmed write is sent once; they need the account's `write` grant (`gmail.modify`) |
| Tenants | every task but the tenant list takes `account`, one of the accounts `GOOGLE_ACCOUNTS` lists, each with a client, a refresh token `GOOGLE_<NAME>_REFRESH_TOKEN` and a token bucket of its own, `client_for(account)` in `_client.py` (core's `Tenants`); `list_accounts` (`google_mail_list_accounts`) names them; the reserved `demo`, declared by `GOOGLE_DEMO_REFRESH_TOKEN` alone, is the one fixtures and live tests use; `--account <name>` binds a server to one and stops at startup unless that account is declared with its refresh token (`check_account`; conventions §7, §8; sdk-core ADR-0036) |

The snapshot listed in `docs/upstream/FETCHED.md` is the reference for names, parameters and
semantics; a wrapper is never written from memory of the API.

## Layout

What this package adds to the family's tree, and its import path, stand in `docs/layout.md`,
imported here:

@docs/layout.md

## Commands

```bash
uv sync --all-extras
uv run pytest                      # offline, replays the fixtures
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pre-commit run --all-files
python3 -I scripts/adr_index.py --check   # the index matches the records in docs/adr/
uv run pytest -m live --tb=short --assert=plain   # needs XIPPIOS_LIVE_TESTS=1, GOOGLE_DEMO_REFRESH_TOKEN, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET; demo only

uv run xippios-google-mail-mcp-read   # stdio; --http for streamable HTTP, on loopback
uv run xippios-google-mail-mcp-read --account demo   # bound to one account
uv run xippios-google-mail-mcp-write --account demo  # the write tools; --http on loopback

xippios-google-mail-auth --account demo   # --scopes read by default; a consent: the operator's step
xippios-google-mail-auth --account demo --scopes write   # gmail.modify, for the write tools

direnv exec . uv run scripts/record_fixture.py get_profile ok   # demo only
direnv exec . uv run scripts/record_fixture.py search_messages ok \
  q=newer_than:1y max_results=2   # through the task: ok.json, ok_2.json, ok_3.json
direnv exec . uv run scripts/record_fixture.py send_message ok \
  'subject=xippios-live send' body=hi confirm=true   # a write task, to demo itself
```

`.github/workflows/live.yml` runs the live tests nightly at 02:37 UTC, a time derived from
the slug, and on demand; a pull request never runs them.
Only its `uv run pytest -m live --tb=short --assert=plain` step sees
`GOOGLE_DEMO_REFRESH_TOKEN`, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, each from the
secret of the same name, as the `live_secrets` answer in `.copier-answers.yml` names them.
Every live run takes `--tb=short --assert=plain`, since the log of `live.yml` is public:
the first keeps a failing test's frame arguments out of it, a raw upstream payload among
them, and the second the values a failed `assert` compares. A live test asserts on shapes
and counts, never on a raw payload.

## Template updates

This repository is generated from sdk-template, at the tag `.copier-answers.yml` records. A
template release reaches it in a pull request of its own, with
`uvx --from 'copier>=9.19' copier update --defaults --vcs-ref=<tag>` (conventions §15). The
update never overwrites a file this package fills, those that `_skip_if_exists` lists in
sdk-template's [`copier.yml`](https://github.com/xippios/sdk-template/blob/main/copier.yml),
and sdk-template's
[CHANGELOG](https://github.com/xippios/sdk-template/blob/main/CHANGELOG.md) says, per
release, what to port into those by hand in the same pull request.

The update writes every other file it renders again, since they are the template's,
`.claude/rules/never.md` among them. This package keeps no text of its own in them, the
docstring of `mcp.py` included: its own words go into a file it fills. A line it has to
add to one, such as a dependency in `pyproject.toml`, the update carries into the new
render, silently where the release leaves the lines around it alone and as a conflict
where it changes them.

## Gmail specifics

### The credentials

`GOOGLE_CLIENT_SECRET`, every `GOOGLE_<NAME>_REFRESH_TOKEN`, demo's and every other
account's, and any access token are never read by value, printed, logged or written to a
file or a commit, and `.envrc` is never read; code reads the variables by name. They reach a
process only through `direnv exec .` in the clone or a worktree, from an `.envrc` no commit
holds, or through the org secrets. No process listing or environment dump (`env`,
`printenv`, `set`, `export`, `ps`, `/proc/*/environ`).

A fixture is recorded through the recorder alone, never by hand: `scripts/record_fixture.py`
records through `client_for("demo")` only. Core's `Scrub(secrets=..., response_secrets=...)`
names demo's refresh token, the client secret and the client id, reads the tokens of a
refresh answer and redacts each in its every form (sdk-core ADR-0066, decision 11). Then core
runs the recorder's own step: it redacts the token fields by key, makes every address
`user@example.com` but a send-as list's, refuses the shapes of Google's tokens (`ya29.`,
`1//`, `GOCSPX-`, `apps.googleusercontent.com`) and returns each value that it replaced, and
core refuses the file where one still stands (decisions 1 and 2). A message or thread answer
is read as JSON first (`MessageScrub`; sdk-core ADR-0025), so that the decoded view replays
from it:
every part's headers cut to the decoded view's thirteen, Content-Type and MIME-Version, so
`Received`, `ARC-*`, `DKIM-Signature` and `X-Google-*` go; each id of a Message-ID,
In-Reply-To or References value numbered `<n@example.com>` within the fixture; in From, To,
Cc, Bcc, Reply-To and Sender, on every part, each `Name <addr>` or `"Name" <addr>` made
`User <user@example.com>`, a bare address `user@example.com`, since a display name
identifies its person as the address does; each link of a List-Unsubscribe value
`<REDACTED>`, wherever the message repeats it, since it names the subscriber; every
`body.data` decoded, its addresses scrubbed and encoded again, `size` as served;
`attachmentId` to `att-<n>` in the body and the path; a profile-picture URL
(`lh3.googleusercontent.com/a/...`, shown beside the account a security notice names) to
`.../a/REDACTED`; message and thread ids kept, since replay matches the path. A send-as list
is read as JSON too, wherever an answer holds one, a composing task's read of it among them:
each row's `sendAsEmail` becomes a placeholder of its own, `send-as-<n>@example.com` numbered
in the list's order, and so does the same address wherever that answer names it, a
`replyToAddress` among them, so that a replay tells the rows apart and an alias from the
primary; a `displayName` that is not empty becomes `User`, a `signature` that is not empty
`Signature`, an `smtpMsa`'s `host` `smtp.example.com`, and its `username` and `password`,
which Gmail never fills, `REDACTED` should they come; `check` refuses a row that breaks one of
these. Every other address is made `user@example.com`, an alias's in a message's From among
them, so no fixture tells which address a From names. `raw`, a whole message, is dropped
from an answer, and a write's request keeps it as `REDACTED`, since a recorder redacts a
field of a request and drops none (decision 7). A task's name, read or
write, records through the task, each Gmail exchange under the task's name (`ok.json`, then
`ok_2.json`, ...), which is this recorder's own (decision 9): a read's 400, 403 or 404 among
them (a 403 of a spent quota is a failure, as a 5xx is, and writes nothing), a preview's reads,
and a file to attach by its path. It prints a `sent:` line for each
request, with its status, its quota units and the id a write named. Grep every fixture, its decoded
`body.data` included, for those shapes and for addresses before committing it. detect-secrets
reads a `body.data` as a Base64 High Entropy String: a fixture that carries one needs an
audited `.secrets.baseline` entry.

Every Gmail fixture replays the refresh, `tests/fixtures/oauth2_token/ok.json`, before it, and
a write fixture `oauth2_token/write.json`, the refresh under the write grant. Demo holds the
write set, `gmail.modify`, which serves the reads too and which the write tasks' fixtures and
live tests need. Demo's grant stands under a published consent screen since the maintainer's
decision of 2026-12-18, so it no longer lapses by the week, as a grant under a consent screen in
testing does after seven days (`docs/upstream/pages/oauth2.md`); whether it holds is open until its own proof
(https://github.com/xippios/sdk-google-mail/issues/28). A refresh answered `invalid_grant`
still means a new consent, by hand, with `--scopes write`.

### The decoded view

`get_message` makes one `messages.get` call with `format=full` and returns a
`DecodedMessage`, the decoded view (decision 3 of this package's ADR-0002), built by
`_decode.decode_message`: decoding the MIME tree is parsing a value, conventions §3's one
permitted override, and the view picks the parts by MIME role; the
faithful tree stays on the wrapper's `Message.payload`. `headers` keeps the top-level part's
From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To, References, Reply-To, Sender,
List-Id and List-Unsubscribe (`_decode.HEADERS`), compared without regard to case, in
upstream's order, name and value as given; `text` is the first `text/plain` part that is no
attachment, and where the message has none the text of the first `text/html` part that is no
attachment, read with the standard library's `html.parser` (`_decode.html_text`), and
`text_from` names which, `text/plain` or `text/html` (decision 3 (c)); `html` is the first
`text/html` part's markup, on request only (`include_html`); a body is base64url decoded and
read in its `Content-Type` charset, else UTF-8, with U+FFFD for what that cannot read, and a
part that declares Latin-1 or Windows-1252 over bytes that are UTF-8 beyond ASCII reads as
UTF-8 (`_decode.READ_AS_UTF8`, decision 3 (b)). The view's `snippet` and a search's row's
have their HTML entities decoded (`_decode.decode_snippet`, decision 3 (d)), and the
wrapper's `Message` keeps the snippet as Gmail sent it. A part with a `filename` or a
`body.attachmentId` is an attachment: `attachments` lists its `part_id`, `filename`,
`mime_type`, `size` and `attachment_id`, never its content, and the walk does not descend into
it; `get_attachment` reads one by that id (`messages.attachments.get`), a text file as text, a
PDF as the text that pypdf extracts and anything else as Gmail's base64
(`_decode.decode_attachment`, decision 3 (a)). `get_draft` returns a draft's message as the
same view, text only.

`get_message` answers a message whose answer fits the result cap, 65,536 bytes as core counts
them (`_size`; sdk-core ADR-0038), whole; a longer one comes as a part of its text, and of its
`html` by the same window, the longest that fits the cap of `MCP_CAPS["get_message"]` measured
on the answer at hand (`_longest`), which `start` and `limit` pick, counted in characters from
0, with a note in `meta.notes` that names the text's length, the `html`'s where it is asked
for, and the `start` to resume with (decision 3 (e); conventions §8). A `start` below 0 and a
`limit` below 1 are refused before any request, and a `start` at or past the end after it,
naming the lengths, and `start` 0 never, so a message without a text answers. Only a message
whose answer leaves no room under the cap for a part of its text, as where its headers or its
attachments' list alone pass the cap, comes back uncut, over MCP as core's preview, the
result's first 64 KB with the tool's note. `get_draft` answers its text the same way, a draft
that leaves no such room included, by its own `start` and `limit` and the window that
`get_message` uses (`_in_parts`), its notes and refusals naming the draft by its id.
`get_thread` cuts no text:
past the cap core cuts the answer by its rows, and a message whose row alone passes the cap,
measured beside `meta` with its notes and `CUT_NOTE_ROOM` (`_alone_past_cap`), is named in
`meta.notes` by its id and its place, with `get_message` for its text and the `start` that goes
on with the thread, or that it is the thread's last (`_alone_note`); a row within those 512
bytes under the cap is named too, and comes whole from its own `start` where that answer fits
the cap. An attachment's content has no `start`: over the
cap `get_attachment` answers the result's first 64 KB and its note
(`MCP_CAPS["get_attachment"]`). `get_thread` returns the views of a thread's messages, text
only, from `start`, at most `limit`, and records `start` in `meta.request`, so core's cut note
ends `; resume with start=<start + shown>` (conventions §8); a part that ends before the
thread does says in `meta.notes` how many messages the thread holds and the `start` to resume
with, `meta.total` staying empty (conventions §4), and a `start` past the thread's last message
is refused after the read, naming how many it holds.

`search_messages` answers one page, a `SearchPage` with `next_page_token`, which `page_token`
takes, of at most 23 messages (`SEARCH_MAX_RESULTS`, in the task for every caller, sdk-core
ADR-0001): one list request, 5 quota units, and one `format=metadata` request per message
(`tasks._read_row`), 20 units each, so at most 24 requests (conventions §8) and 465 units. A
page returns whole up to 160 KiB, and a longer one is cut by its rows with a note to ask for
fewer, since the token follows the page's last row (`MCP_CAPS["search_messages"]`). Its
`meta.retrieved_at` is the time of the oldest of them (conventions §4). `list_messages` and
`search_messages` given `label_ids` read the labels once where the answer holds no message, one
`labels.list` of 1 unit, and refuse an id that no label has (`_check_label_ids`), since Gmail
answers some such ids as an empty list (`docs/upstream/OBSERVED.md`); no label is looked up by
its name. `list_messages` and `list_drafts` refuse a `max_results` outside 1 to 500 before any
request (`LIST_MAX_RESULTS`). No task reports `meta.total`: Gmail's `resultSizeEstimate` is an
estimate, kept as a data field, `result_size_estimate`, of `list_messages`, `search_messages`
and `list_drafts` (sdk-core ADR-0034).

### The write tools and the write safety rule

The eleven write tasks (`tasks_write.py`) take `account` first and `confirm: bool = False`
last; without `confirm=True` (from Python anything else) a task sends nothing to the
write endpoint and returns a preview, which reads what it shows as the read task that shows
it does, so an unknown id is refused there by Gmail's answer (sdk-core ADR-0050, decision 2).
A `ComposePreview` holds the sender, `from_` (`send_draft`'s none): a chosen sender's address
as its row of the send-as list names it (`settings.sendAs.list`, 1 unit, read in the place of
the profile); else the preview reads the account's address as `get_profile` does
(`users.getProfile`, 1 unit) and shows it, since Gmail sets it as From, or the address of the
From that `update_draft` keeps of its draft. Then the message's From where it sets one, To,
Cc, Bcc, Subject, In-Reply-To and References as rendered (`PREVIEW_HEADERS`), the body's
first 10 lines and its line count, whether it has a plain text and an HTML part, each
attachment's name, type and size, the `threadId` and `warnings`, a sentence for each thing the
confirmed call would lose or leave empty: each file and the HTML part of the draft that an
update does not give again, the draft's Cc and Bcc recipients that it gives in none of `to`,
`cc` and `bcc`, by their count and never an address (`_lost`), a kept conversation under
another subject (`_another_subject`), a draft's From other than the account's address that an
update naming an original does not keep, never naming an address (`_another_sender`), and a
subject that stays empty; `update_draft` and `send_draft` read the draft first (`drafts.get`,
60 units), `send_draft` showing it as Gmail stores it, its From among the headers. An
`ActionPreview` holds the id and, for `delete_draft`, the draft's headers, its From among
them, read the same way; for `modify_message`, `trash_message` and
`untrash_message` the message as `search_messages` shows it (`tasks._read_row`, 20 units), and
for a modify the labels, which it checks against the mailbox's (`labels.list`, 1 unit) and
refuses one that no label has. A
`LabelPreview` holds the fields a label call would send and, for `update_label` and
`delete_label`, the label as `get_label` reads it (`labels.get`, 1 unit); `create_label`'s
preview alone reads nothing. A preview's `reads` names the operations that it read, in order,
a reply's original among them (`messages.get` with `format=metadata`, 20 units), and its
`meta.retrieved_at` is the oldest of their answers. Confirmed, a task returns upstream's
answer: the `Draft`, the `Message` (ids and labels), the `Label`, or `DraftDeleted` or
`LabelDeleted` for a deletion, which Gmail answers with no body; no confirmed call reads but a
reply's, the original's headers, an `update_draft`'s that names no original, the draft's
headers (`drafts.get` with `format=metadata`, 20 units; `_read_kept`), so that call sends 2
requests in at most 5 attempts, and one that names a sender, the send-as list (below). A
confirmed write is sent once, after a 429, a 5xx and a 401 too (sdk-core ADR-0011):
`classify` says of a write's 401 that Gmail did nothing and that the call can be sent again,
and the next one refreshes the token first. `_compose` builds the RFC 2822 text with
`EmailMessage` under `email.policy.SMTP` held to seven bits: no Date or Message-ID, a From
only from a row of the send-as list (`sender_address`) or as an update keeps its draft's
(`Kept.sender`), Bcc kept in the text (`messages.send` reads the recipients from To, Cc and
Bcc), `raw` base64url without padding; an HTML part goes beside the text as an alternative and
each attachment after them, 500 recipients in To, Cc and Bcc together at most
(`MAX_RECIPIENTS`), a domain outside ASCII in its IDNA form by UTS #46 and IDNA 2008; a
recipient, a subject, a file or an HTML part that cannot go out so is refused before any
request, a recipient named by its place in its list, `to[2]`, never by its address. A reply
sets `threadId`, In-Reply-To (the original's Message-ID), References (its References and
Message-ID) and, for an empty subject, `Re: <original>`, the discovery document's rule for
joining a thread, each line break of the original's headers taken as a space (`Reply.of`),
and its confirmed call's `meta.retrieved_at` is the time of the original's read (conventions
§4). An `update_draft` that names no original keeps what the draft holds (`_compose.Kept`): a
draft that answers a message keeps its `threadId`, In-Reply-To and References as they stand,
an empty `subject` keeps the draft's, its From goes again where it names one address and the
call names no sender, and the confirmed call's `meta.retrieved_at` is the time of the draft's
read.
`meta.request` holds the parameters, each attachment's name and type and the `threadId`, never
the `body`, the `html` or a file's `data` (sdk-core ADR-0017). A message taken out of the
trash gets back no label that the trash took, `INBOX` among them
(`docs/upstream/OBSERVED.md`).

A sender is chosen by `send_as_email` of `create_draft`, `update_draft` and `send_message`,
one bare address (this package's ADR-0003): a display name, angle brackets or a line break in
it is refused before any request (`check_sender`). Given, the preview reads the mailbox's
send-as list in the place of the account's address, as `list_send_as` does
(`settings.sendAs.list`, 1 unit, under either scope set), and the confirmed call reads it too,
one request more in at most 4 attempts; an address that the list lacks, or holds neither as
the primary nor as an alias whose `verification_status` is `accepted`, compared without regard
to case, is refused after that read, the refusal naming each read that the call sent and that
nothing was written (`_read_sender`). The From is built from that row alone, its
`display_name` and its `send_as_email`, never from the caller's text, an empty name writing
the bare address (`sender_address`), and carries no signature, which Gmail adds in its web
interface alone. A reply writes no From unless a sender is given, nor does an update that
names an original, which reads no draft when confirmed. A call with a sender counts the list's
read among those whose oldest answer gives `meta.retrieved_at`, and a call without one reads no
send-as list.

The write safety rule binds the recorder and the live tests: demo writes to itself only, and
under its own addresses only. Its primary address comes from `users.getProfile` at runtime
(1 unit), never from a file, a constant or a variable; a To, Cc or Bcc other than that address
is refused before any write (`self_only` in the recorder, which takes no `to`, `cc` or `bcc`
at all, `self_addressed` in the live tests). A sender is never given by hand: the recorder
takes no `send_as_email`, as it takes no `to`, `cc` or `bcc`, and where a recording asks for
the alias, by `--from-alias`, it fills the first address that `users.settings.sendAs.list`
holds as `accepted` and not as the primary, read at the moment it records (1 unit, not
recorded; `alias_of`). The live tests read it the same way (`accepted_alias`) and compare a
read-back's From with it at runtime. No address is printed, so none reaches a transcript or a
public log, and a fixture holds each address of a send-as list under a placeholder of its own.
Where the list holds no accepted alias, a recording by `--from-alias` is refused before any
write and the live test of the sender fails: neither skips. Every message written carries
`xippios-live` in its Subject, and the recorder modifies, trashes or untrashes only a message
whose Subject carries it, and changes, sends or deletes only a draft whose Subject carries it,
`send_draft` only one addressed to demo alone; an `update_draft` that names no original may
take an empty `subject`, which keeps the draft's marked one (`keeps_subject`). Every label
made or renamed carries `xippios-live` in its name, and the recorder changes or deletes only a
label whose name carries it, so never a system label. The draft and the message sequences
of the live tests sweep marked leftovers first: the marked messages that `search_messages`
finds outside the trash are trashed, and the marked drafts of one page of `list_drafts`, each
read with `format=metadata` first, are deleted (`sweep`); the label sequence deletes the user
labels with the marker (`sweep_labels`), and the sender sequence sweeps nothing itself, since
every message and draft it writes carries the marker that the others' sweeps find. Each
sequence then creates, reads back, and deletes the draft or the label or trashes the messages
through the task, and in a `finally` through the wrapper; the message sequence takes the sent
message out of the trash and trashes it again. A write is irreversible even on the throwaway
mailbox: nothing else is written.

### Accounts, scopes and errors

Every task takes `account` first; `list_accounts` names the declared accounts, names only.
`--account <name>` binds either server, the read or the write one, to one account
(core's `TenantLock`, through core's `main`). `--http` serves the read server on a loopback
`--host` only unless `--allow-remote` is passed (this package's ADR-0002, decision 4;
`MCP_LOOPBACK_ONLY` in `tasks.py`), since it reaches every declared mailbox and carries no authentication, and
core's `main` holds the write server to the same rule (sdk-core ADR-0036, decision 9).

An account's client, `client_for(account)`, stays the same until `TENANTS.reset()`, so a
renewed consent reaches a running server at its next start. It keeps no cache (conventions
§6): every answer is one person's private mailbox, which no answer kept for a later call should
hold. One limiter paces each host that the package sends to (conventions §6), and the token
endpoint is the one exception: core's auth flow sends the refresh exchange below the client's
limiter, so the endpoint takes no client and no `RateLimit`, and its row above gives the pace
that its bearer sets.

The client repeats a read, four attempts at most, which is core's default. Conventions §6 hold a
client whose reads upstream bills to one attempt, and that does not bind this one as it stands:
Gmail bills no request on the Standard Tier, which every Cloud project has by default, and on the
Scaled Tier, in which an operator enrolls a project, it bills an HTTP 2xx answer alone, starting
April 1, 2027, and past a daily no-charge allowance (`docs/upstream/pages/quota.md`).

Upstream enforces a grant's scopes. `classify` maps its refusal of a call that the grant does
not cover, HTTP 403 `insufficientPermissions`, to the `AuthError` naming the granted scopes and
the re-run with `--scopes write`, and a 403 of a reason that it does not word itself to an
`AuthError` with Gmail's `reason` and `message` whole. A 404 is a `NotFoundError` with Gmail's
words and, where the path names a message, a thread, a draft, an attachment or a label by its
id, what to check (`_UNKNOWN`): the id may belong to another account, a draft's id is not its
message's, a label is named by its id, and a draft's deletion sent twice meets the same 404. A
400 on an attachment's path, and one of `messages.list` on a label, says how the attachment or
the label is named (`_what_to_check`). The token endpoint's 400 `invalid_grant` is the
`AuthError` that names the re-run of `xippios-google-mail-auth` with the scope set of each kind
of account (`SCOPE_SETS_NAMED`), its 401 `invalid_client` a `ConfigError` naming the client
variables, its `deleted_client`, at any 4xx, a `ConfigError` that names the restore of a
deleted client within 30 days (`RESTORE_CLIENT`), else a new client and each account's consent,
and any other refusal core's error with the endpoint's `error` code.
