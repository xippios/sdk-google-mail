# ADR-0002: Two scope sets, one consent per account, the decoded view and servers on loopback

Status: Accepted · Date: 2026-12-18 · Decided by https://github.com/xippios/sdk-google-mail/issues/134 · Supersedes ADR-0001 · Amended 2026-12-18 by https://github.com/xippios/sdk-google-mail/issues/135 · Amended 2026-12-19 by https://github.com/xippios/sdk-google-mail/issues/157

## Context

ADR-0001 holds four decisions of this source, which the maintainer decided on 2026-10-29 and
gave the source as its own record on 2026-11-24
(https://github.com/xippios/sdk-core/issues/484, part 8). Its decision 3, the decoded view
that `get_message`, `get_thread` and `get_draft` answer, carries two amendments, the most that
a record takes, and a third change of it is a new record that supersedes it
(`docs/adr/README.md`). This record is that one: decisions 1, 2 and 4 stand as ADR-0001 holds
them, and decision 3 holds the view as both amendments left it, point (a), and the three
points that the findings of 2026-12-18 add, (b) to (d). The decisions keep ADR-0001's
numbers, so a citation of ADR-0001's decision reads the same here.

The facts it rests on are the snapshot's, under `docs/upstream/`:

- A Desktop app's consent runs on a loopback redirect with PKCE
  (`pages/oauth2-native-app.md`). A refresh token stops working when it is revoked or unused
  for six months, among other ways, and after seven days under a consent screen in testing
  (`pages/oauth2.md`).
- `gmail.readonly` and `gmail.modify` are restricted scopes (`pages/auth-scopes.md`). Of the 79
  methods of `discovery.json`, 32 accept `gmail.readonly`, and 50, those 32 among them, accept
  `gmail.modify`.
- A message read with `format=full` carries its `payload`, a tree of MIME parts, each body
  base64url encoded in `data` or held back under an `attachmentId` (`discovery.json`,
  `schemas.MessagePart`).

The findings of 2026-12-18 were each reproduced offline at v0.4.0, two of them with a mail
built for the purpose, since no recorded mail shows them:

- A text part that declares `iso-8859-1` or `windows-1252` over bytes that are UTF-8, as some
  mail programs send it, reads with two wrong characters for each letter outside ASCII, in
  `text` and in `html` (https://github.com/xippios/sdk-google-mail/issues/122).
- A mail without a `text/plain` part, as newsletters and some mail programs send it, answers
  `text` as `None`, so a caller that did not ask for `include_html` sees a mail without a body
  (https://github.com/xippios/sdk-google-mail/issues/123).
- `snippet` passes Gmail's HTML entities on, `&#39;` for an apostrophe, as two recorded
  answers show, `tests/fixtures/get_message/attached.json` and
  `tests/fixtures/search_messages/trashed_2.json`
  (https://github.com/xippios/sdk-google-mail/issues/125).

Each change of the view is parsing a value, the one override that sdk-core's conventions §3
permit a projection. The faithful tree and the snippet as Gmail sent it stay on the endpoint
wrapper's `Message`.

A fourth finding of 2026-12-18 amends decision 3 by point (e): a long mail came back over MCP
as sdk-core's preview, the answer's JSON text cut at 64 KB, so the outer answer parses and the
inner one does not, and no argument reached the rest of the text
(https://github.com/xippios/sdk-google-mail/issues/38). sdk-core's result cap answers so a
result that holds no list and passes 65,536 bytes, and its paged `offset` leaves out an answer
that holds no list (sdk-core ADR-0038, ADR-0047), so the way to the rest is this package's own.

The check of this package's range amends point (e) a second time, the last amendment that this
record takes. The maintainer decided to amend the family's rule and to keep the parts
(https://github.com/xippios/sdk-google-mail/issues/151), and sdk-core's conventions §8 now admit
a task's own cut of a long value of one answer, for every caller, by the task's own `start` and
`limit` alone: a part that ends before the value does names the value's length and the `start`
to resume with, and the parts read in turn give the whole value
(https://github.com/xippios/sdk-core/issues/727). `get_message` met it. `get_draft` cut its text
with no `start` and no `limit`, and `get_thread` cut a message's text to what its row carried
while its own `start` and `limit` slice the thread's messages, so the rest of either text was
read by another task (https://github.com/xippios/sdk-google-mail/issues/157).

## Decision

1. **Two scope sets, and upstream enforces them.** An account is consented for `read`, which is
   `gmail.readonly`, or for `write`, which is `gmail.modify` and serves every read too. Neither
   server checks a grant before a call. Upstream refuses a call that the grant does not cover,
   recorded as HTTP 403 `insufficientPermissions`
   (`tests/fixtures/messages_modify/insufficient_permissions.json`), and `classify` names the
   scopes that the account was granted and the set to consent again with. The other 29 methods
   need a third set, which the package does not offer: `messages.delete`,
   `messages.batchDelete` and `threads.delete` accept `https://mail.google.com/` alone, and the
   26 that write `settings` need `gmail.settings.basic` or `gmail.settings.sharing`.
2. **One consent per account, with the operator's own client.** The operator brings a Desktop
   app's OAuth client, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, which all accounts share.
   `xippios-google-mail-auth --account <name>` runs the consent in a browser, on a loopback
   redirect with PKCE, for `--scopes read` unless `write` is asked for. It prints the refresh
   token once, to stdout, and stores nothing. The environment holds it as
   `GOOGLE_<NAME>_REFRESH_TOKEN`, and an access token lives in memory alone.
3. **A message is read as a decoded view, its parts picked by MIME role.** Decoding the tree
   is parsing a value, the one override that conventions §3 permits, and the whole tree stays
   on the endpoint wrapper's `Message.payload`.
   - (a) **The view.** `get_message` and `get_thread` return the ids, the labels, the time,
     the size and the snippet; thirteen headers, From, To, Cc, Bcc, Date, Subject, Message-ID,
     In-Reply-To, References, Reply-To, Sender, List-Id and List-Unsubscribe, as given; the
     text; and the attachments' metadata, never their content. `get_message` adds the first
     `text/html` part on request, and `get_draft` returns a draft's message as the same view.
     A message whose headers or attachments' list alone pass the result cap, where point (e)
     cannot part its text, comes back as a preview with a note that says so. A fixture keeps
     the thirteen headers: every address header loses its names and addresses, and each link
     of List-Unsubscribe reads `<REDACTED>`, since a link to leave a list names its subscriber
     (https://github.com/xippios/sdk-google-mail/issues/25).
     `get_attachment` reads an attachment's content by its `attachment_id`, by
     `messages.attachments.get`, as text where it is UTF-8 text, as the text that pypdf
     extracts where it is a PDF and as Gmail's base64 for the rest, with the bytes whole for a
     Python caller, while the view lists the attachments' metadata alone, so a message reads
     at the size of its text (https://github.com/xippios/sdk-google-mail/issues/7).
   - (b) **A part reads in the charset it declares, unless Latin-1 or Windows-1252 stands over
     UTF-8.** A body is base64url decoded and read in the `charset` of its part's
     `Content-Type`, else as UTF-8, with U+FFFD for what the charset cannot read. Where the
     part declares Latin-1 or Windows-1252, by any name that Python's codecs know for them
     (`iso-8859-1`, `latin1`, `windows-1252` and `cp1252` among them), and its bytes decode
     strictly as UTF-8 and hold a byte outside ASCII, so a sequence of several bytes, the part
     reads as UTF-8. A true Latin-1 or Windows-1252 text with a letter outside ASCII is almost
     never valid UTF-8, and a text of ASCII alone reads the same either way, so the rule takes
     nothing from a part that declares its charset rightly. It holds for `text` and `html`
     alike (https://github.com/xippios/sdk-google-mail/issues/122).
   - (c) **A mail without a plain text answers the text of its HTML, and `text_from` names
     the part.** `text` is the first `text/plain` part that is no attachment. Where the mail
     has none, it is the text of the first `text/html` part that is no attachment, read with
     the standard library's `html.parser`: the tags dropped, the entities decoded, the content
     of `script`, `style` and `title` left out, as a browser shows none of it, the markup's
     whitespace collapsed outside `pre` as a browser collapses it, and the start and the end
     of a block and each `br` a line break. `text_from` is the media type of the part that
     `text` came from, `text/plain` or `text/html`, and `None` where the mail has neither, so
     a text derived from markup is never taken for the sender's own. `html` stays the part's
     markup, on request only (https://github.com/xippios/sdk-google-mail/issues/123).
   - (d) **A snippet's entities are decoded.** The `snippet` of the decoded view and of a
     search's row is Gmail's with its HTML entities decoded by the standard library's
     `html.unescape`, so `&#39;` reads as an apostrophe. The endpoint wrappers' `Message` and
     `Thread` keep the snippet as Gmail sent it, and so do the recorded answers
     (https://github.com/xippios/sdk-google-mail/issues/125).
   - (e) **A text that does not fit the result cap is read in parts.** A message whose answer
     fits under the result cap of the MCP adapter, 65,536 bytes of compact JSON in UTF-8 as
     sdk-core counts them (sdk-core ADR-0038), is answered whole, with no note. `get_message`
     takes `start` and `limit`, which count the characters of `text` from 0 and cut `html` by
     one window where it is asked for, so one `start` resumes both. A part is the longest
     window, of at most `limit` characters, whose answer fits under the cap, measured on the
     answer at hand as sdk-core counts it, its ids, snippet, headers, attachments' list and
     `meta` with its note included, so a text of ASCII gets about six times the characters of a text
     of control characters, which JSON writes in 6 bytes each. Where an answer ends before the
     text, or before the HTML where it is asked for, a note in `meta.notes` names the length of
     each and the `start` to resume with, `start` plus the characters shown, and says so where
     the cap made the part shorter than `limit`; `meta.total` stays empty (sdk-core conventions
     §4, §8). A `limit` below 1 and a `start` below 0 are refused before any request, nothing
     for being large, since the bound is not known before the mail is read. A `start` at or
     past the end of the longer of the text and the HTML is refused after the read, naming
     their lengths, and `start` 0 never, so a message without a text answers as before.
     `get_draft` takes `start` and `limit` as `get_message` does and answers a draft's text in
     parts by the same window and the same rules, its note and its refusal naming the draft by
     its id. `get_thread` cuts no text: its `start` and `limit` slice the thread's messages,
     its answer comes whole where it fits, and over MCP sdk-core's cap cuts an answer past it
     by its rows. Where a message's row alone does not fit beside the answer's `meta`, the
     notes included, and the room of sdk-core's note on a cut list, measured the same way, a
     note names the message by its id and its place in the thread, counted from 0, says that
     `get_message` reads its text in parts by `start` and `limit`, and names the `start` that
     goes on with the thread after it, so an agent to whom sdk-core shows none of that row
     reads on, and the note says nothing of the answer's rows, so it stays true when
     sdk-core's cap drops them. Where the headers or the attachments' list alone pass the cap,
     no part of the text fits, and the answer is the whole text, which sdk-core's preview
     shows. A Python caller reads a message and a draft in parts too and a thread's every text
     whole, the endpoint wrapper's `Message` keeps the whole tree as Gmail sends it, and an
     attachment's content stays as point (a) has it
     (https://github.com/xippios/sdk-google-mail/issues/38,
     https://github.com/xippios/sdk-google-mail/issues/157).
4. **Both servers stay on loopback.** Over `--http` a server listens on `127.0.0.1`,
   `localhost` or `::1` unless `--allow-remote` is passed, with a gateway in front. Core holds
   every write server so. The read server asks for the same (`loopback_only`), since it reaches
   every declared mailbox and carries no authentication.

Rejected:

- a check of the grant before each call, a second code path beside upstream's own;
- one consent that serves both servers, since `gmail.modify` widens what a deployment that only
  reads can do;
- a token file or a keyring, since the environment is the contract (conventions §7), and an
  access token in the environment, which expires within the hour;
- loopback by default for every read server of the family, which would change every data
  source's deployment, and a rule by the number of accounts, since what counts is how sensitive
  the data is;
- a library that guesses a part's charset from its bytes, which would read a part that
  declares its charset rightly by a guess, and a dependency beside it;
- every part read as UTF-8 first, whatever it declares, which would read a part in another
  charset, ISO-8859-2 or Shift_JIS, otherwise than its sender wrote it, where its bytes
  happen to be valid UTF-8;
- a library that turns HTML into text, a dependency for what the standard library's parser
  does;
- the text of the HTML part where a plain one stands beside it, since the plain part is the
  sender's own text;
- `text` left `None` with a hint to `include_html`, which hands the caller the markup to read;
- the snippet decoded on the endpoint wrapper's `Message`, which mirrors Gmail's answer
  (sdk-core ADR-0028);
- the paged `offset` of sdk-core's cap for the rest of a text, which pages a list alone and
  runs the task again, a second `messages.get`, where conventions §8 page a tool only whose
  second run costs upstream nothing (sdk-core ADR-0047);
- a fixed bound of characters, safe for a text of control characters at 6 bytes each, which
  parts an ordinary mail that fits the cap whole, each part a read of the whole message at
  Gmail;
- a switch that answers a long text whole, which an MCP caller would meet as the preview
  again;
- a `start` and a `limit` of the HTML's own, a second pair of arguments for a part that is
  answered on request alone;
- a thread's text cut to what its row carries and a draft's cut without a `start`, each with
  `get_message` for the rest, since the parts of one task read in turn would not give the whole
  text, which sdk-core's conventions §8 ask of a task's own cut
  (https://github.com/xippios/sdk-google-mail/issues/157);
- `start` and `limit` of `get_thread` that part one message's text beside the slice of the
  thread's messages, a second meaning of one pair of arguments.

## Consequences

- A change of one of the four is decided in this repository, by an amendment of this record or
  by one that supersedes it, and a change of the decoded view amends decision 3.
- sdk-core's ADR-0025 stays in force for what is core's. Where the code and the tests cite it,
  the citation stays true, and a citation of a record of sdk-core names its repository, so that
  a bare `ADR-0002` is this one. A citation of ADR-0001's decisions stays true, since its
  status names this record and the numbers are the same.
- A task that deletes a message for good or changes a setting brings a third scope set with it,
  and the consent tool's `--scopes` takes its name.
- The package ships no gateway. Who serves a mailbox beyond loopback puts one in front.
- `DecodedMessage` carries `text_from`, so a caller of `get_message`, `get_thread` or
  `get_draft` tells the sender's plain text from a text derived from markup.
- The preview of `send_draft` shows the lines of a stored draft's plain text alone, and its
  `has_text` is false for a draft of HTML alone, as `text_from` of `get_draft` says.
- The recorded fixtures stay as Gmail sent them, entities included. A mail of HTML alone or
  with a wrong charset is built in its test, since no recorded mail is one and the package
  composes neither.
- A caller who wants the whole of a text past the cap calls `get_message` again from the
  `start` that each part's note names, each call one `messages.get` of 60 quota units. A mail
  that fits the cap is read in one call, as before.
- A draft's text past the cap is read the same way by `get_draft`, each call one `drafts.get`
  of 60 quota units. A thread's every text comes whole to a Python caller; an agent reads a
  message whose row alone passes the cap by `get_message` and goes on with the thread from the
  `start` that the note names, each call of `get_thread` one `threads.get` of 120 units.
- A third change of the decoded view is a record that supersedes this one, since this record
  holds its two amendments (`docs/adr/README.md`).
- The parts follow sdk-core's cap: its size is read from the tool's `ResultCap`, and a change of
  how sdk-core counts an answer changes the parts with it.
