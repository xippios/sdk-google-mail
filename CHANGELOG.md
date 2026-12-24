# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/) (pre-1.0: breaking changes bump the minor).

## [0.5.1] - 2026-12-24

### Added

- `create_draft`, `update_draft` and `send_message` take `send_as_email`, one bare address
  that the mailbox sends as, its primary or an alias that `list_send_as` lists as
  `accepted`: the From carries that row's display name and address, and no signature. The
  preview reads the send-as list, 1 quota unit, in the place of the account's address, and
  the confirmed call reads it too, so a confirmed reply or update with a sender sends 3
  requests in 9 attempts at most, as each tool's description states, and a sender refused
  as empty or as not one bare address, or because the list lacks it or holds it as an alias
  not accepted, is told to choose from `list_send_as`, over MCP `google_mail_list_send_as`
  on the read server, while one that holds a line break is refused without the list. An
  update that names neither an original nor a sender keeps the From of its draft where that
  From names one address, else Gmail sets the account's address, and a preview shows From
  among the headers where the message or the stored draft carries one.
  (ADR-0003, https://github.com/xippios/sdk-google-mail/issues/150)
- `list_send_as` (over MCP `google_mail_list_send_as`) lists the addresses that a mailbox
  sends as, its primary and each send-as alias, one row each with upstream's fields: the
  display name, the reply-to address, whether it is the primary and the default, an alias's
  verification status, its signature and its SMTP relay without the relay's username and
  password. One request of 1 quota unit, under either scope set.
  (ADR-0003, https://github.com/xippios/sdk-google-mail/issues/176)

### Changed

- `CLAUDE.md`, the instructions for an agent that works on the package, states the write
  safety rule with the sender: demo writes to itself and under its own addresses only, and a
  recording from its alias (`--from-alias`) and the live test of the sender take the first
  address that the send-as list holds as `accepted` and not as the primary, read at runtime
  and printed nowhere. Where the list holds none, the recording is refused and the live test
  fails. It also says how the recorder writes a send-as list into a fixture, which From the
  composer writes and what a call with `send_as_email` reads.
  (ADR-0003, https://github.com/xippios/sdk-google-mail/issues/150)

### Fixed

- The note that `google_mail_get_message` and `google_mail_get_draft` give a preview of the
  result's first 64 KB names its cause as the tasks apply it: the rest of the answer leaves no
  room under the cap for a part of the text, of which headers or an attachments' list that
  alone pass the cap are one case, where 0.5.0's note named that case alone.
  (ADR-0002, https://github.com/xippios/sdk-google-mail/issues/170)

## [0.5.0] - 2026-12-19

### Added

- The README and the docstrings of `SearchRow` and `ComposePreview` say why an answer names
  the sender `from_`: sdk-core's conventions §3 keep a field under its Python name, `from`
  being a keyword of Python, so an agent reads the name that a Python caller reads.
  (https://github.com/xippios/sdk-google-mail/issues/120)
- The previews of `create_draft`, `update_draft` and `send_message` carry `warnings`, one
  sentence for each thing the confirmed call would lose, `[]` where it loses nothing: each
  file and the HTML part of the draft that an update does not give again, by their count the
  Cc and Bcc recipients of the draft that it gives in none of `to`, `cc` and `bcc`, a kept
  conversation under another subject, and a subject that stays empty. (https://github.com/xippios/sdk-google-mail/issues/119,
  https://github.com/xippios/sdk-google-mail/issues/131)
- The fixture recorder takes an empty `subject` for an `update_draft` that names no original,
  which keeps the draft's subject, read and held to the live tests' marker first. A caller of
  the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/131)
- A mail without a plain-text part answers `text` from its first HTML part, its tags
  dropped and each block's end a line break, in `get_message`, `get_thread` and `get_draft`,
  where `text` was `None`. The decoded view's new field `text_from` names the part that
  `text` came from, `text/plain` or `text/html`. (ADR-0002,
  https://github.com/xippios/sdk-google-mail/issues/123)
- `get_thread` with a `limit` that ends before the thread does says in `meta.notes` how many
  messages the thread holds, the part asked for and the `start` to resume with, or, where the
  answer is cut, to resume as the cut's note says. The descriptions of `list_messages`,
  `search_messages` and `list_drafts` name `get_label` for a label's true count.
  (https://github.com/xippios/sdk-google-mail/issues/124)

### Changed

- The documentation snapshot under `docs/upstream/` is of 2026-12-18. The quota page names the
  per-tool costs of Google's Gmail MCP server and lists its tools on `/mcp/v1self` too, the
  guide for web server applications says what `redirect_uri` takes after a popup flow, and the
  discovery document changes its revision alone, to 20261214. The units and limits that the
  package follows are unchanged. (https://github.com/xippios/sdk-google-mail/issues/133)
- The message of a revoked or expired refresh token names the consent with `--scopes write`
  for an account that the write tools serve, and with `--scopes read` for one that only reads.
  (https://github.com/xippios/sdk-google-mail/issues/118)
- A refusal of the token endpoint that the package does not word itself, any but
  `invalid_grant` at a 400, `invalid_client` at a 401 and `deleted_client` at a 4xx, names
  its `error` code after core's words for its status, such as `(error invalid_request)`. An
  `error` field that is no code of lowercase letters joined by `_`, at most 64 characters, is
  not shown, since the answer may echo what it was sent.
  (https://github.com/xippios/sdk-google-mail/issues/130)
- A refusal of a composed message names a refused address by its place in its list, `to[2]`,
  never by the address, and the refusals of a line break in a subject, an address or a file's
  name say that the value must not hold one.
  (https://github.com/xippios/sdk-google-mail/issues/129)
- A 404 of Gmail, and a 403 of a reason that the package does not word itself, keep Gmail's
  `reason` and `message` whole, where 0.4.0 cut the answer's JSON at 200 characters. A 404 on
  an id says that no such message, thread, draft, attachment or label stands in the account
  and what to check, such as another account's id, a draft's id in place of its message's or a
  label's name in place of its id, and a draft's deletion sent twice says so. Gmail's 400 on
  an attachment's id or on an `Invalid label` of `messages.list` says how the attachment or the
  label is named, and the classes stay `NotFoundError`, `AuthError` and `InvalidRequestError`.
  (https://github.com/xippios/sdk-google-mail/issues/126)
- `update_draft` without `in_reply_to_message_id` keeps the draft's conversation, its
  `threadId`, In-Reply-To and References, where the draft answers a message, and an empty
  `subject` keeps the draft's subject, where in 0.4.0 the new message left the conversation.
  Its confirmed call reads the draft's headers first, one request and 20 quota units more.
  Another subject than the draft's puts the conversation at risk, which the preview warns of.
  (https://github.com/xippios/sdk-google-mail/issues/131)

### Fixed

- The README quotes Google's page on usage tiers in its words of 2026-12-18: from February 1,
  2027 an external AI agent that calls a Google Workspace REST API directly is held to the
  Standard Tier's quotas, and the exception for internal use asks for a project with no
  external OAuth consent screen or client. The page words the sentence on enrolling that it
  quoted before otherwise now, and the README quotes the words that changed.
  (https://github.com/xippios/sdk-google-mail/issues/133)
- The descriptions of `create_draft` and `delete_draft` name `google_mail_list_drafts` for the
  check after a call whose outcome is unknown, in place of the list of messages, whose ids
  are no draft's. (https://github.com/xippios/sdk-google-mail/issues/132)
- A snippet reads with its HTML entities decoded, an apostrophe where Gmail sends `&#39;`,
  in the decoded view, a search's rows and the message that a preview shows. (ADR-0002,
  https://github.com/xippios/sdk-google-mail/issues/125)
- A text part that declares Latin-1 or Windows-1252 while its bytes are UTF-8 reads as
  written in `text` and `html`, where each letter outside ASCII read as two wrong
  characters. A part that declares its charset rightly reads as before. (ADR-0002,
  https://github.com/xippios/sdk-google-mail/issues/122)

### Breaking

- `get_message` and `get_draft` answer a text past the result cap in parts, where 0.4.0
  answered it whole to a Python caller and over MCP as a preview whose inner JSON did not
  parse: `start` and `limit` pick a window of the text, and of the HTML that `get_message`
  shows on request, each part the most that fits, and a part short of the end names in
  `meta.notes` the lengths and the `start` to resume with. `get_thread` cuts no text, and a
  note names a message whose row alone passes the cap by its id and its place, with
  `get_message` for its text and the `start` that goes on with the thread. A message, a draft
  or a thread that fits the cap comes whole, as before, and so does a message or a draft whose
  answer leaves no room under the cap for a part of its text, over MCP as a preview of its
  first 64 KB.
  (ADR-0002, https://github.com/xippios/sdk-google-mail/issues/38,
  https://github.com/xippios/sdk-google-mail/issues/157)
- The token endpoint's `deleted_client`, at any 4xx, is a `ConfigError` that names
  `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, says that the client can be restored within
  30 days of its deletion and names each account's consent with `--scopes write` or
  `--scopes read`. Google gives the code no status, and 0.4.0 raised core's error for the
  status with nothing but the status and its reason phrase, such as `AuthError` at a 401 or 403
  and `UpstreamError` at a 400. An `except` of 0.4.0's class no longer catches it.
  (https://github.com/xippios/sdk-google-mail/issues/130,
  https://github.com/xippios/sdk-core/issues/658)
- `list_messages` and `list_drafts` refuse a `max_results` below 1 or above 500, Gmail's
  bound, before any request, with `Nothing was sent.`, where 0.4.0 sent it to Gmail as given.
  (https://github.com/xippios/sdk-google-mail/issues/128)
- `list_messages` and `search_messages` with `label_ids` and an answer without messages read
  the account's labels once more, one `labels.list` of 1 quota unit, and refuse a label id that
  no label has, naming it and `list_labels`, where 0.4.0 answered Gmail's empty list. A label
  that stands and holds no such message still answers the empty list, and no label is looked
  up by its name. Each tool's description names that read, and that of `list_messages` the
  most that one call sends, 2 requests in 8 attempts, retries counted.
  (https://github.com/xippios/sdk-google-mail/issues/127,
  https://github.com/xippios/sdk-google-mail/issues/152)

## [0.4.0] - 2026-12-05

### Added

- The README says what Google's rule on AI agents means for an operator of the two MCP
  servers: it quotes the rule from the Gmail API's quota page, names what the page on usage
  tiers adds, the internal-use exception's bar on a project with an OAuth client configured for
  an external audience among it, and says that neither page settles whether a server run on the
  operator's own OAuth client is an external agent.
  (https://github.com/xippios/sdk-google-mail/issues/88)
- `untrash_message` takes a message out of the trash, the write server's
  `google_mail_untrash_message`, and the docstring of `trash_message` names it. Like every
  write task it previews unless called with `confirm=True`.
  (https://github.com/xippios/sdk-google-mail/issues/24)
- The fixture recorder records `get_label`, `create_label`, `update_label` and `delete_label`,
  a label's `color` given as a JSON object. It makes or renames only a label whose name
  carries the live tests' marker, and changes or deletes only such a label, read first. A
  caller of the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/22)
- `create_label` makes a label, `update_label` changes the fields of one that it is given,
  over `labels.patch`, and `delete_label` deletes one, each a preview unless called with
  `confirm=True`, as the write server's `google_mail_create_label`,
  `google_mail_update_label` and `google_mail_delete_label`. The previews of a change and a
  deletion read the label as `get_label` does, show it and refuse an id that names no label.
  (https://github.com/xippios/sdk-google-mail/issues/22)
- `get_label` reads one label of an account with its message and thread counts and its
  colour, which `list_labels` leaves out, as the read server's `google_mail_get_label`.
  (https://github.com/xippios/sdk-google-mail/issues/22)
- The fixture recorder records `get_attachment`, and a message with an HTML part and files,
  each named by its path as `attachments=<path>`, of which a recording keeps nothing. A
  caller of the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/7,
  https://github.com/xippios/sdk-google-mail/issues/23)
- `create_draft`, `update_draft` and `send_message` take `html`, an HTML version beside the
  plain text, and `attachments`, files each with a `filename`, a `mime_type` and its `data` in
  base64. Their previews name each file with its type and size and say whether the message
  has a plain text and an HTML part. (https://github.com/xippios/sdk-google-mail/issues/23)
- `get_attachment` reads one attachment of a message by the `attachment_id` that `get_message`
  lists: a text file as its text, a PDF as the text of its pages and anything else as
  Gmail's base64, `form` naming which, and from Python the bytes whole in `content`. The read
  server serves it as `google_mail_get_attachment`. (ADR-0001,
  https://github.com/xippios/sdk-google-mail/issues/7)
- A recipient whose domain is not ASCII is sent in the domain's IDNA form,
  `xn--bcher-kva.example` for `bücher.example`, where it was refused before any request. A
  domain that is no valid internationalized domain name is still refused there.
  (https://github.com/xippios/sdk-google-mail/issues/7)
- `list_drafts` lists an account's drafts a page at a time, with `next_page_token` for the
  next, and `get_draft` reads one draft, its id beside its message's decoded view, the HTML
  left out. The read server serves both, as `google_mail_list_drafts` and
  `google_mail_get_draft`. (https://github.com/xippios/sdk-google-mail/issues/7)
- The fixture recorder records `list_drafts`, `get_draft`, `update_draft` and `send_draft`.
  It changes, sends or deletes only a draft whose subject carries the live tests' marker,
  read first, and sends one only to the demo account's own address. A caller of the package
  sees no change. (https://github.com/xippios/sdk-google-mail/issues/21)
- `update_draft` replaces the message of a stored draft and `send_draft` sends a stored
  draft to its recipients, each a preview unless called with `confirm=True`, as the write
  server's `google_mail_update_draft` and `google_mail_send_draft`. Both previews read the
  draft first and refuse an id that names no draft, and that of `send_draft` shows the
  draft's headers, first lines and attachments and whether it has a plain text and an HTML
  part. A reply draft stays in its conversation only when `update_draft` is given
  `in_reply_to_message_id` again. (https://github.com/xippios/sdk-google-mail/issues/21,
  https://github.com/xippios/sdk-google-mail/issues/103)
- The fixture recorder writes a read that Gmail refuses with a 400 or a 404 as the task's
  fixture, so a replay holds the refusal's class, and a 5xx still writes nothing. A caller of
  the package sees no change. (https://github.com/xippios/sdk-google-mail/issues/33)
- The fixture recorder names the id of a draft or a message that it sent and did not record,
  and says that a write whose outcome is unknown may have been applied and what search finds
  it. A caller of the package sees no change.
  (https://github.com/xippios/sdk-google-mail/issues/93)
- `get_message` and `get_thread` show a message's Reply-To, Sender, List-Id and
  List-Unsubscribe beside the nine headers they showed, so a reply can go where the sender
  asks and an agent sees the list a message came from. The fixture recorder keeps the four,
  each link of List-Unsubscribe redacted. (ADR-0001,
  https://github.com/xippios/sdk-google-mail/issues/25)

### Changed

- The documentation snapshot under `docs/upstream/` is of 2026-12-05, and `FETCHED.md` lists
  the page on usage tiers that the README cites under Not fetched, with its reason. The seven
  pages read as on 2026-12-02, and the discovery document, revision 20261201, no longer names
  the scope `gmail.addons.current.action.compose` for `drafts.update`, `drafts.send` and
  `drafts.delete`, which keep `gmail.modify`, the scope the package writes with.
  (https://github.com/xippios/sdk-google-mail/issues/111)
- The package requires `xippios-core~=0.5.2`, each of its extras likewise, where it admitted
  0.5.0: a draft's update and a label's change are sent through the client's `put_json` and
  `patch_json`, which core 0.5.2 adds. (https://github.com/xippios/sdk-core/issues/661,
  https://github.com/xippios/sdk-google-mail/issues/108)

### Fixed

- A reply to a message whose Subject, Message-ID or References holds a line break, any
  character that `str.splitlines` splits on, takes each as a space, where the call raised the
  standard library's `ValueError` after it read the original.
  (https://github.com/xippios/sdk-google-mail/issues/105)
- A subject that holds a vertical tab, a form feed, U+001C to U+001E, U+0085, U+2028 or U+2029
  other than as its one last character, and an address whose display name holds U+0085, U+2028
  or U+2029 not after a space, or any of these characters after a space inside quotes, are
  refused before any request as a line break, where 0.3.0 raised a bare `ValueError`. An
  address that 0.3.0 refused as not one address for such a character, such as
  `eve@example.com` followed by a vertical tab, now names the line break in its refusal.
  (https://github.com/xippios/sdk-google-mail/pull/104,
  https://github.com/xippios/sdk-google-mail/issues/106)

### Security

- The `ValidationError` of a token answer that is not the documented one keeps no part of the
  answer behind it: pydantic's own error, which quotes the access token, is neither its cause
  nor its context, where it stood as the context that a debugger or an error tracker reads.
  (https://github.com/xippios/sdk-google-mail/issues/61)

### Breaking

- A subject whose one line break is its last character, a vertical tab, a form feed, U+001C to
  U+001E, U+0085, U+2028 or U+2029, is refused before any request, and so is an address in To,
  Cc or Bcc that 0.3.0 composed with one of these characters dropped. 0.3.0 sent such a subject
  with the character, and dropped it from an address where it followed a space outside quotes,
  or where U+0085, U+2028 or U+2029 stood right after its `@`, inside its domain, at its end or
  before its closing `>`. Examples are `eve@example.com` followed by U+2028, and
  `Eve <eve@example.com>` with a space and U+2028 after `Eve`.
  (https://github.com/xippios/sdk-google-mail/issues/98,
  https://github.com/xippios/sdk-google-mail/pull/104,
  https://github.com/xippios/sdk-google-mail/issues/106)
- The previews of `create_draft`, `update_draft` and `send_message` read the account's
  address as `get_profile` does, one `users.getProfile` of 1 quota unit, and show it as
  `from_`, the From that Gmail sets, with `gmail.users.getProfile` in `reads`. A new message's
  preview sent no request before, so it now needs a valid grant, as the confirmed call does.
  (https://github.com/xippios/sdk-google-mail/issues/39)
- The previews of `modify_message`, `trash_message` and `untrash_message` read the message as
  `search_messages` reads one, one `messages.get` of 20 quota units, and show its sender,
  subject and labels in `message`, with `gmail.users.messages.get` in `reads`. An id that
  names no message is refused there by Gmail's answer, and a modify's preview also reads the
  mailbox's labels, one `labels.list` of 1 unit, and refuses a label id that no label has,
  where the previews answered without a request.
  (https://github.com/xippios/sdk-google-mail/issues/39)
- `create_draft`, `update_draft` and `send_message` refuse more than 500 recipients in To, Cc
  and Bcc together before any request, naming the count and Gmail's limit of 500 recipients
  per message, where the call sent them to Gmail as given.
  (https://github.com/xippios/sdk-google-mail/issues/30)
- The preview of `delete_draft` reads the draft, one `drafts.get` of 60 quota units, and shows
  its To, Cc, Bcc and Subject in `headers`, with `gmail.users.drafts.get` in `reads`. An id
  that names no draft is refused there by Gmail's answer, where the preview answered without
  a request. (https://github.com/xippios/sdk-google-mail/issues/39)
- `get_thread` refuses a `start` at or past the number of the thread's messages with
  `InvalidRequestError`, naming that number and saying that the thread was read, where it
  answered an empty list, so a caller tells a wrong `start` from a thread read to its end.
  (https://github.com/xippios/sdk-google-mail/issues/31)
- `search_messages` answers a `SearchPage`, its rows in `messages` beside `next_page_token`
  and `result_size_estimate`, where it answered a list of rows, and takes `page_token` and
  `include_spam_trash`, so a search reads its next page as `list_messages` does. Each row
  shows the message's labels, time, size, To and Cc as well, and `meta.notes` no longer says
  that more messages match, since the token on the data says it. Over MCP a page returns whole
  up to 160 KB, and a longer one is cut with a note that asks for a smaller `max_results` and
  every other argument unchanged.
  (https://github.com/xippios/sdk-google-mail/issues/26)

## [0.3.0] - 2026-12-02

### Added

- What Gmail and Google's token endpoint do that no page of their documentation states stands
  in `docs/upstream/OBSERVED.md`, each note with its operation, its date and its recording: the
  HTTP 403 of a call that the grant does not cover, the answers without a quota header, the
  lifetime of the refresh token in a refresh's answer, and the headers that Gmail adds to a sent
  message. The code's comments cited a document outside the repository for them.
  (https://github.com/xippios/sdk-google-mail/issues/35)
- The README's `## Scope` says what of Gmail the package wraps, 11 of the 79 methods of its
  discovery document, and names each method that it leaves out and each documented choice that
  a caller cannot make, with its issue.
  (https://github.com/xippios/sdk-google-mail/issues/77)
- `search_messages` says in `meta.notes` when Gmail named a next page: more messages match than
  were read, and `list_messages` (over MCP, `google_mail_list_messages`) pages through the ids of
  every match. A search that read every match carries no note. The text of `max_results` names
  Gmail's default, 100, and why the package's stays 20, one more request for each message shown.
  (https://github.com/xippios/sdk-google-mail/issues/77,
  https://github.com/xippios/sdk-core/issues/648)
- Each write tool's preview carries `reads`, the operations that it read:
  `["gmail.users.messages.get"]` for a reply's preview, which reads the original's headers, and
  `[]` for every other, which sends nothing. (sdk-core ADR-0050,
  https://github.com/xippios/sdk-google-mail/issues/74)
- The package keeps its first decision record, ADR-0001: the two scope sets `read` and
  `write`, one consent per account, the decoded view of a message and both servers on
  loopback, decisions that stood in sdk-core's ADR-0025 alone. A caller sees no change.
  (ADR-0001, https://github.com/xippios/sdk-google-mail/issues/73)

### Changed

- The documentation snapshot under `docs/upstream/` is of 2026-12-02, with the quota page at its
  new address, `guides/quotas`, and the limits that the package follows unchanged. The discovery
  document adds 12 narrower scopes, of which the package asks for none yet, and changes no method
  and no parameter. `FETCHED.md` lists the five pages that the script cites and never requests.
  (https://github.com/xippios/sdk-google-mail/issues/77,
  https://github.com/xippios/sdk-google-mail/issues/86)
- The refusal of an argument that a tool's schema refuses ends with "Nothing was sent.", as the
  package's own refusals do. (https://github.com/xippios/sdk-core/issues/481)
- An account keeps one client until `TENANTS.reset()`, so a refresh token from a renewed consent
  reaches a running server at its next start, where a changed variable built a new client.
  (https://github.com/xippios/sdk-core/issues/475)
- `meta.retrieved_at` is the time the client read Gmail's answer, where it was the time the
  result was built. `search_messages` states that of the oldest of its answers, and a reply, its
  preview and the confirmed call alike, that of the original's headers. Every other write keeps
  the time of the result. (https://github.com/xippios/sdk-core/issues/479)
- A tool's description ends before the text of its arguments, which stands in the tool's input
  schema, one description an argument, where the description held them all.
  (https://github.com/xippios/sdk-core/issues/485)
- A confirmed write is sent once, after an HTTP 429 and a 401 too, where the client repeated
  both, and a read is repeated as before. A write's error after a 5xx or a failure in transit
  now ends with "The request was sent once and its outcome is unknown.", and, where the
  connection failed, with "Nothing was sent." The `AuthError` of a write's 401 says that Gmail
  did nothing, so the call can be sent again, and that the next one refreshes the token first.
  (sdk-core ADR-0011, https://github.com/xippios/sdk-core/issues/480)
- The fixture recorder writes `REDACTED` in the place of the `raw` that a recorded write
  sent, where it dropped the key, so that a replay is compared with its recording key by key.
  An answer's `raw` is still never kept, and a caller of the package sees no change.
  (https://github.com/xippios/sdk-core/issues/439,
  https://github.com/xippios/sdk-google-mail/issues/77)
- Every refusal that the package makes before a request ends with "Nothing was sent.": the
  bound of `search_messages`, the slice of `get_thread`, and an address, a subject, a body, an
  id or a label that a write cannot send. The refusal of a domain outside ASCII says that the
  package applies no IDNA encoding, where it named version 0.1.0. The class is unchanged,
  `InvalidRequestError`. (https://github.com/xippios/sdk-core/issues/481)
- Each write tool's description names the read that shows whether a failed write was
  applied: `google_mail_list_messages` with the label `DRAFT` for a draft stored or deleted,
  `google_mail_search_messages` with `in:sent` for a message sent, and
  `google_mail_get_message` for labels changed and a message trashed. Those of `create_draft`
  and `send_message` state what a reply sends at most, its preview 1 request in 4 attempts
  and the confirmed call 2 in 5. (https://github.com/xippios/sdk-core/issues/480)

### Fixed

- `get_message` and `get_thread` refuse an empty or blank `id`, and every task that takes an
  `id` or `in_reply_to_message_id` refuses `.` and `..`, with `InvalidRequestError` and before
  any request: `id is a message's id, e.g. '19a0b0c0d0e0f001', not '.'. Nothing was sent.` Such
  an id was sent, and the request went to another path, so a confirmed `delete_draft` of `.`
  could answer that a draft was deleted. (https://github.com/xippios/sdk-google-mail/issues/83)

### Breaking

- `xippios.google.mail.errors` leaves: the module held no class, and every error that a task
  raises is core's. Import the classes from `xippios.core`.
  (https://github.com/xippios/sdk-google-mail/issues/77)
- The six read wrappers under `api/`, `get_profile`, `labels_list`, `messages_list`,
  `messages_get`, `threads_get` and `messages_attachments_get`, return core's `Answer`, the
  model in `payload` beside `retrieved_at`, the time the client read it, where they returned
  the model: `(await api.get_profile(client)).payload.email_address`. The write wrappers return
  what they returned. (https://github.com/xippios/sdk-core/issues/479)
- The package depends on `xippios-core~=0.5.0`, its extras `mcp`, `http` and `testing`
  likewise, is updated to sdk-template v0.5.0 and applies conventions 1.31. The release brings
  this adoption together with the package's own changes, each in an entry of its own.
  (https://github.com/xippios/sdk-google-mail/issues/74,
  https://github.com/xippios/sdk-google-mail/issues/77)
- An HTTP 400 in Gmail's documented error shape is an `InvalidRequestError` with Gmail's own
  message, `GET /gmail/v1/users/me/messages answered HTTP 400 badRequest: <message>`, and a
  route answers it with 422, where it was an `UpstreamError` and a 502. A 400 in another
  shape and the token endpoint's refusals are unchanged.
  (https://github.com/xippios/sdk-google-mail/issues/77)
- `create_draft` and `send_message` take `to`, `subject` and `body` by name alone, after the
  account: `send_message("work", to=["alice@example.com"], subject="Lunch on Friday",
  body="See you!")`, where a call could give the three by position. The tools' arguments are
  unchanged. (sdk-core ADR-0061, https://github.com/xippios/sdk-usda-esr/issues/60)
- `search_messages` shows at most 23 messages a call, where it took a `max_results` of up to
  50: a call sends at most 24 requests, in 96 attempts with the client's retries, and spends
  at most 465 quota units, and its description says so. The default stays 20, and
  `list_messages` still pages through the ids of every match. (sdk-core ADR-0061,
  https://github.com/xippios/sdk-google-mail/issues/77)
- `get_message`, `get_thread`, `delete_draft`, `modify_message` and `trash_message` take the
  record they act on as `id`, upstream's own name, where they took `message_id`, `thread_id`
  and `draft_id`, in Python, over MCP and over HTTP, and no alias keeps the old names. A
  write's refusal of an id says which record's it is, `id is a draft's id, e.g.
  'r-1234567890123456789', not ''`. (sdk-core ADR-0061, https://github.com/xippios/sdk-core/issues/474)

## [0.2.0] - 2026-11-21

### Changed

- Every answer the tests serve or read without a recording says where it comes from and
  which kind of sdk-core's conventions §10 it is, and three tests serve a recorded answer
  changed in memory where they built one. A caller sees no change.
  (https://github.com/xippios/sdk-google-mail/issues/66)
- A keyed command runs as `direnv exec .` from the clone or a worktree, in `CLAUDE.md` and
  the recorder's docstring, where both named a directory outside the repository. Four
  docstrings that cited a document no reader can open state their reason, or cite
  `CLAUDE.md` and sdk-core ADR-0025. (https://github.com/xippios/sdk-google-mail/issues/18)
- The usage line and the error prefix of `xippios-google-mail-mcp-read` and
  `xippios-google-mail-mcp-write` name the command that runs, where both named the server,
  `xippios-google-mail`, and the read server's help of `--allow-remote` speaks of a read
  server, where it spoke of a write server. The read server's refusal of a remote `--host`
  is core's, `xippios-google-mail is a read server held to loopback and carries no
  authentication`, where the package's own said that the server reaches mailboxes, and it
  comes after the check of `--account`, where the package's came first.
  (https://github.com/xippios/sdk-core/issues/167)
- A route answers an argument that its parameter's type refuses, or one that is missing,
  as problem details before the task runs: status 422, title `InvalidRequestError` and
  the detail `<argument>: <message>`, as the MCP tools word it. FastAPI's own 422 answered
  a `detail` list that echoed the value sent. (https://github.com/xippios/sdk-core/issues/66)
- The refusal of a `max_results` over 50 by `search_messages` ends naming the tool of
  `list_messages` too, `(over MCP, the tool google_mail_list_messages)`, where it named
  the task alone. (https://github.com/xippios/sdk-core/issues/111)
- A `google_mail_get_thread` answer whose message at `start` alone passes the cap says so
  in its note, `the row at offset <start> alone exceeds the byte cap`, and names no resume
  offset, where it ended `resume with start=<start>`, the start the call had just used.
  Such a message reads alone with `google_mail_get_message`, as the note says.
  (https://github.com/xippios/sdk-core/issues/175)
- A token endpoint answer other than `invalid_grant` and `invalid_client` is an error that
  names its status, the request and the reason phrase, `503 from POST /token: Service
  Unavailable`, and quotes nothing of the answer. Its message and its `body` quoted the
  answer's text before, which a token endpoint may write from the credentials it was sent.
  (https://github.com/xippios/sdk-core/issues/156)
- A tool's error answer sets `isError` on its result beside the text
  `error: <ErrorClass>: <message>`, an unknown account, a refused argument and a task's
  refusal alike, where the result was not flagged and a client read the text to tell it
  from data. (https://github.com/xippios/sdk-core/issues/168)
- The error of an undeclared account names the source `google-mail`, in the exception's
  `source` and a route's problem details, where it named `google`, the prefix of the
  variables, which stays `GOOGLE`. (https://github.com/xippios/sdk-core/issues/279)
- The account registry, the `--account` lock and its serve command, the renewing bearer,
  the write requests and the fixture writer are xippios-core 0.4.0's, where the package
  carried copies of its own. The private modules `_tenants`, `_account_lock` and `_cli` go
  with them, and core holds the read server to loopback, as it holds the write server.
  (https://github.com/xippios/sdk-google-mail/issues/19)
- Adopts sdk-template v0.3.4, from v0.3.2, with conventions 1.27 and no new core minor: the
  floor stays `xippios-core~=0.3.0`. The README lists the package's documents under
  `## Documents`, and `CLAUDE.md` holds the rules that `.claude/family.md` carried, which
  leaves with `/adopt-release`. Changelog entries are fragments under `changelog/`, the
  package's own decisions go into `docs/adr/` with the index that `scripts/adr_index.py`
  writes, and a pull request runs the organization's checks from `organization.yml`, where
  `gates.yml` was. (https://github.com/xippios/sdk-template/releases/tag/v0.3.4,
  https://github.com/xippios/sdk-google-mail/issues/16)
- Adopts sdk-template v0.3.2, from v0.3.0, under conventions 1.25 and with no new core minor:
  the floor stays `xippios-core~=0.3.0`, and no module or test changes. `.github/CODEOWNERS`
  is rendered from the template's answers and names the code owner whom GitHub asks to review
  a change to `.github/`, `CLAUDE.md`, `.claude/`, `pyproject.toml` or `.copier-answers.yml`,
  `.gitignore` leaves copier's `*.rej` and `*.orig` out, and `live.yml` passes the secrets
  that the answer `live_secrets` names.
  (https://github.com/xippios/sdk-template/releases/tag/v0.3.2,
  https://github.com/xippios/sdk-google-mail/pull/15)
- `.copier-answers.yml` records sdk-template v0.3.2's answer `live_secrets` ahead of its
  adoption: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and `GOOGLE_DEMO_REFRESH_TOKEN`, the
  client pair and demo's refresh token that the nightly live tests read. The adoption then
  renders `live.yml` passing the three secrets from this answer, where a hand edit passed
  them; under sdk-template v0.4.0 the answer `tenant_credential_env` names demo's instead.

### Breaking

- `xippios.google.mail.mcp.build()` and `xippios.google.mail.mcp_write.build()` return
  core's `ToolSet`, the tools a host serves as the entry point does, and take core's
  `TenantLock`, where they returned the server and took the package's own `AccountLock`.
  A host that built a server from `build()` passes the tool set to
  `xippios.core.mcp.build_server`, binds it with `build(TenantLock(TENANTS, "<account>"))`,
  `TENANTS` of `xippios.google.mail._client`, and reads the variables the package needs
  from the modules' new `ENV_VARS`, while `mcp.server` and `mcp_write.server` are the
  servers as before. (https://github.com/xippios/sdk-core/issues/245,
  https://github.com/xippios/sdk-core/issues/166)
- A tool of either server refuses an argument it does not declare, before it runs, and
  names the ones it takes, where the argument was dropped and the tool ran with its
  defaults. So a server that `--account` binds refuses a call that still names `account`,
  where it answered it for the bound account, and a client drops the argument.
  (https://github.com/xippios/sdk-core/issues/84)
- The modules `xippios.google.mail.params` and `xippios.google.mail.enums` are gone, with
  the package's `reference/` directory. They held no list: `params.PACKAGED_LISTS` was
  empty and `enums` defined no enumeration, so a caller that imported either drops the
  import, and `LabelType` and the other value sets stay in `xippios.google.mail.models`.
  (https://github.com/xippios/sdk-google-mail/issues/58)
- Adopts sdk-template v0.4.0, from v0.3.4, with `core_version=0.4.0`,
  `live_secrets=[GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET]`,
  `rate_limit_provenance=below-documented`. The package runs on `xippios-core~=0.4.0`
  under conventions 1.28, and the four answers recorded ahead of the update,
  `write_server=true`, `tenant_param=account`,
  `tenant_credential_env=GOOGLE_<NAME>_REFRESH_TOKEN` and `has_reference_data=false`,
  render its two servers, their binding to one account and the live run's credentials,
  and drop the reference scaffold.
  (https://github.com/xippios/sdk-template/releases/tag/v0.4.0,
  https://github.com/xippios/sdk-google-mail/issues/59,
  https://github.com/xippios/sdk-google-mail/issues/52)

## [0.1.0] - 2026-10-29

First release, on xippios-core 0.3.0 from PyPI (`~=0.3.0`), sdk-template v0.3.0 and the
family's conventions 1.23. It wraps the Gmail API for several Gmail accounts at once. The
environment names the operator's Desktop-app OAuth client (`GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`), the accounts (`GOOGLE_ACCOUNTS`) and one refresh token per
account (`GOOGLE_<NAME>_REFRESH_TOKEN`); the client renews each account's access token
in memory and writes nothing to disk, and the consent tool `xippios-google-mail-auth`
gets an account's refresh token, for reading (`gmail.readonly`) or for writing as well
(`gmail.modify`). Seven read tasks name the accounts and read an account's profile, its
labels, a page of message ids, the messages a search finds, one message's decoded view
and a thread's; they are the tools of the read server, `xippios-google-mail-mcp-read`,
and routes of the FastAPI router. Five write tasks store and delete a draft, send a
message, change a message's labels and move a message to the trash; each previews and
changes nothing unless it is called with `confirm=True`, and they are the tools of a
server of their own, `xippios-google-mail-mcp-write`, never routes. Either server runs on
stdio by default and, over `--http`, serves streamable HTTP on a loopback host only unless
`--allow-remote` is passed, since neither carries authentication. The client keeps a
self-imposed pace of 60 requests a minute per account. The documentation snapshot of
2026-10-29 under `docs/upstream/`, Gmail's discovery document among it, is the reference
for names and semantics.

### Added

- Scaffold from [sdk-template](https://github.com/xippios/sdk-template): configured
  client for Gmail, empty task layer, MCP server and FastAPI router
  wired to it, test harness with core's family check, CI, the nightly live tests and
  the release train, in which a release PR's merge tags and publishes.
- The documentation snapshot in `docs/upstream/`, captured on 2026-10-29 by
  `scripts/refresh_upstream.py`: Gmail's discovery document (revision 20261026, kept
  with its keys sorted), the API's usage limits, errors and scopes, the Gmail Help
  article on search operators, and Google's OAuth 2.0 overview with its guides for
  desktop apps and web server applications, the pages as Markdown.
- README and CLAUDE.md name the credentials the API takes, an OAuth 2.0 bearer renewed
  from a refresh token per account with the operator's Desktop-app client, where the
  scaffold, rendered without a key, said none was needed; CLAUDE.md's rate-limit row
  names upstream's quota, 6,000 units per minute per user per project, where it said
  upstream documents no limit.
- Several Gmail accounts from the environment: `GOOGLE_ACCOUNTS` names them, one
  `GOOGLE_<NAME>_REFRESH_TOKEN` each, and the test account `demo` is declared by
  `GOOGLE_DEMO_REFRESH_TOKEN` alone. Each account has a client of its own, whose auth
  exchanges the refresh token at Google's token endpoint with the operator's OAuth client
  (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) and sends the access token as a bearer,
  renewed in memory before it expires and once more on a 401; nothing is written to disk.
  A revoked or expired refresh token is an `AuthError` that says how to consent again; a
  client the token endpoint refuses is a `ConfigError` naming the two client variables.
- `xippios-google-mail-auth --account <name> [--scopes read|write]`, the consent tool
  (`read` by default): a loopback redirect with PKCE that prints the account's refresh
  token once and stores nothing.
- Gmail's error answers mapped: a spent per-minute or daily quota is a `RateLimitError`
  (60 s, 3,600 s), a grant without the scope a call needs an `AuthError` naming the
  scopes granted and the consent to re-run, a domain policy or a refused access token an
  `AuthError`; each account's requests are paced at 60 a minute and held back for a
  minute after a spent quota.
- `list_accounts`, the declared accounts by name, and `get_profile(account)`, the
  account's address, message and thread counts and history id (`users.getProfile`).
- The read tasks on a mailbox, each with the account first: `list_labels`, the labels
  whose ids `label_ids` takes (`users.labels.list`); `list_messages`, one page of message
  and thread ids for a query in Gmail's own search syntax, sent verbatim, or for labels,
  with upstream's `resultSizeEstimate` as data and no total (`users.messages.list`);
  `search_messages`, at most 50 messages with their From, Subject, Date and snippet, a
  list and one `format=metadata` call per message (5 + 20 quota units each);
  `get_message`, one message's decoded view (`users.messages.get`, `format=full`): its
  From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To and References headers, the
  first plain-text part decoded in its charset, the first HTML part on request
  (`include_html`), and its attachments' metadata, never their content, a message over
  the MCP result cap coming back as its first 64 KB with a note saying so; and
  `get_thread`, the views of a thread's messages as text (`users.threads.get`,
  `format=full`), from `start` and at most `limit`, a cut answer ending with where to
  resume.
- Endpoint wrappers for `users.labels.list`, `users.messages.list`, `users.messages.get`,
  `users.threads.get` and `users.messages.attachments.get`, the last without a task, and
  faithful models of their answers, the whole MIME tree of a message among them.
- The read server's entry point is `xippios-google-mail-mcp-read`, as the family names
  the servers of a source with a write server; the write server has an entry point of
  its own. It is served over `--http` on a loopback `--host` only, unless
  `--allow-remote` is passed: it reaches every declared mailbox and carries no
  authentication.
- `--account <name>` binds either server, the read or the write one, to one account:
  every tool acts on it and takes no `account`.
- The write tools, on a server of their own, `xippios-google-mail-mcp-write`, which
  takes `--account` too and is served over `--http` on a loopback `--host` only unless
  `--allow-remote` is passed: `create_draft` and `send_message` build a plain-text
  message in UTF-8 (To, Cc, Bcc and Subject; From is Gmail's) and store it as a draft
  (`users.drafts.create`) or send it (`users.messages.send`), a reply joining the
  original's conversation with its thread, In-Reply-To and References; `delete_draft`
  deletes a draft permanently (`users.drafts.delete`); `modify_message` adds and removes
  a message's labels (`users.messages.modify`); `trash_message` moves a message to the
  trash (`users.messages.trash`). Every one previews and changes nothing unless called
  with `confirm=True`: a message's headers and first lines, or the draft or message and
  the labels; confirmed, it returns Gmail's answer, and `delete_draft`, which Gmail
  answers without a body, an acknowledgement of its own, `{"performed": true, "id"}`.
  They need an account consented with `--scopes write`, are re-exported from
  `xippios.google.mail` and are no HTTP routes; a result's request echo never carries
  the message's text.
- The fixture recorder records through a read task and scrubs a message or thread answer
  as JSON before it writes: headers cut to an allowlist on every part, Message-ID,
  In-Reply-To and References numbered `<n@example.com>`, display names in the address
  headers replaced by `User`, every body decoded, its addresses replaced and encoded
  again, attachment ids numbered, a profile-picture URL redacted and the raw message
  never kept; its final check reads the decoded bodies too.
- The fixture recorder records the write tools under a safety rule: the demo account
  writes to its own address only, read from its profile when it records, every message
  it writes carries `xippios-live` in its subject, and the raw message a write sends is
  dropped from the recorded request; the live tests follow the same rule and clean up
  what they write.
