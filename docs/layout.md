# Layout

The files that every source of the family holds are laid out once, in the tree of
sdk-template's README,
[What gets generated](https://github.com/xippios/sdk-template/blob/main/README.md#what-gets-generated).
This file holds what `xippios-google-mail` adds to that tree, a module, a task file, a
script or a test of its own, each with what it holds, and the change that adds one updates it.

The import path is `xippios.google.mail` (sdk-core ADR-0006); `src/xippios/` is a
namespace package, and so is `src/xippios/google/`, the provider level.
Where the API's operation ids repeat across its services, `api/` keeps one module per service
instead, named after the service, and this file says so (conventions §2).

```
src/xippios/google/mail/
  _auth.py         RefreshTokenAuth, the renewing bearer, a subclass of core's
                   RenewingBearerAuth, SCOPE_SETS, and the words of a refused refresh:
                   invalid_grant with each scope set (SCOPE_SETS_NAMED), deleted_client with
                   the restore of a client within 30 days (RESTORE_CLIENT), another code named
  _consent.py      xippios-google-mail-auth, the loopback PKCE consent that prints a
                   refresh token once
  _compose.py      the RFC 2822 text a write task sends (EmailMessage, 7-bit, CRLF; a From
                   only from a row of the send-as list (sender_address) or as an update keeps
                   its draft's; an HTML alternative and attached files on request), its
                   base64url raw, the checks of the addresses (a domain outside ASCII in its
                   IDNA form, a refused one named by its place in its list), their bound of
                   500, the sender (check_sender, one bare address), the subject and the
                   files, a reply's headers from the original (Reply), and what an update
                   that names no original keeps of its draft, its From among it (Kept)
  _decode.py       decode_message, the decoded view of a message's MIME tree, with the text
                   of a mail of HTML alone (html_text), a charset declared Latin-1 or
                   Windows-1252 over UTF-8 read as UTF-8 (READ_AS_UTF8) and a snippet's
                   entities decoded (decode_snippet), and decode_attachment, an attachment's
                   content as text, a PDF's text by pypdf or Gmail's base64
src/xippios/google/mail/api/
  <operation>.py   one module per operation, named by its method id minus the shared
                   gmail.users. (conventions §2): the reads get_profile, labels_list,
                   labels_get, messages_list, messages_get, threads_get, drafts_list,
                   drafts_get, messages_attachments_get and settings_send_as_list, the
                   mailbox's send-as addresses, and the writes drafts_create,
                   drafts_update, drafts_send, drafts_delete, labels_create, labels_patch,
                   labels_delete, messages_send, messages_modify, messages_trash and
                   messages_untrash
scripts/
  record_fixture.py  records one exchange of the demo account, sent once by core's send_once,
                     or every exchange of a task run for demo, a read's 400, 403 or 404 among
                     them and a write task under the write safety rule, naming the id of a
                     write it sent, a composing task from demo's first accepted alias with
                     --from-alias, read when it records and never a parameter; core's Scrub
                     takes the credentials in their every form, then its own step the
                     addresses, names, ids, links and tokens, a send-as address's placeholder
                     of its own and a send-as row's name, signature and SMTP host as fixed
                     words among them, inside core's frame
tests/
  fixtures/        recorded responses, never hand-written: <wrapper>/<case>.json, or
                   <task>/<case>.json for an exchange recorded through a task (conventions
                   §10), the k-th exchange of one recording <task>/<case>_<k>.json
  conftest.py      beside the family's: the demo account alone, dated, which gives a wrapper's
                   answers their times, profile, which replays the sender's read of a
                   composing preview, and no_writes, a session-wide audit hook
                   (sys.addaudithook) that watches every file write of the tests that take it
  test_auth.py     RefreshTokenAuth: the refresh, a read's 401 sent again, the refusals and
                   their words, a deleted client's and another code's among them, no disk
  test_consent.py  the consent tool, offline
  test_account_lock.py  the package's wiring of core's --account lock on both servers
  test_contract.py the package contract's own part: ENV_VARS, what each tasks module declares
                   for its server, the read server's hold to loopback among it, what a caller is
                   told, the README's Scope against the discovery document and its quote of the
                   quota page against the snapshot, and no reference scaffold
  test_tasks_messages.py  the read tasks on labels, messages and threads: replays, Gmail's
                   refusals of an unknown id with what to check and of a bad page token, a
                   label id that no label has refused after an empty answer and the labels
                   Gmail refuses itself, the page size's bound, MCP calls, the search's
                   bound, its pages, the cap of a long page and its default page against the
                   discovery document, get_label named for a label's true count, a mail read
                   in parts by start and limit and joined to its text and HTML, the refusals
                   of a part, the thread's slice, its end, the note on a part short of it, its
                   cut note, its every text whole and the note on a message whose row alone
                   passes the cap while core shows none of it, what one part spends, a message
                   whose headers alone pass the cap, and the decoder's rules on messages built
                   in memory: a charset declared Latin-1 or Windows-1252 over UTF-8, a mail of
                   HTML alone and a snippet's entities
  test_tasks_drafts.py  the draft tasks: what each sends, the previews that read the draft
                   first and refuse an unknown id, then the sender, the replays and MCP calls,
                   get_draft's text read in parts by start and limit and joined, past the cap
                   too, a draft whose headers alone pass the cap, the refusals of a part and
                   the tool's schema, a deletion sent twice, the page size's bound, an update
                   that names no original and keeps the draft's conversation, subject and
                   From, its confirmed read of the draft's headers, the kept reply draft read
                   back, and each warning of an update's preview
  test_tasks_labels.py  the label tasks: get_label's counts and colour, the previews of a
                   change and a deletion that read the label first and refuse an unknown id,
                   the fields checked before any request, what each write sends and the MCP
                   calls
  test_tasks_attachments.py  attachments in and out: get_attachment's three forms, its
                   replays and MCP call, Gmail's 400 on an attachment id of no attachment with
                   what to check, the composed message's parts, the files' checks and
                   previews, send_draft's preview of a stored draft's files, the IDNA form of
                   a domain and the bound of 500 recipients
  test_tasks_write.py  the write tasks: previews that send their reads alone, the sender's
                   and a message's as a search shows it, and refuse an unknown message or a
                   label id that the mailbox lacks, the refusals before any request, those of
                   an id for the read tasks too, a refused address named by its place and what
                   a line-break refusal says, the warning of an empty subject, list_drafts
                   named for the check after a draft call that failed, the composer,
                   replays and MCP calls of the confirmed tools, a restore among them, the
                   write server (core's assert_write_tools) and the live tests' safety helper
                   and their alias
  test_tasks_sender.py  send_as_email: the refusals before any request, the send-as list read
                   in the place of the account's address, an address it lacks and an alias not
                   accepted refused after it, the From from the row's name and address on
                   every Python that CI runs, the confirmed calls' From, the From an update
                   keeps and the warning of a reply's update, and what the tools say, the
                   requests that a call with a sender sends, counted, among it
  test_tasks_send_as.py  list_send_as: its wrapper's answer, its models' fields against the
                   discovery document's SendAs and SmtpMsa, a relay's username and password
                   left out, its tool of the read server and its HTTP route, and the replays
                   of the recorded list, its time and its MCP call
  test_record_fixture.py  the recorder's step, its check, the refused reads it records, a
                   spent quota's 403 not among them, a send-as list's placeholders and fixed
                   words, the values it returns and a name that stands elsewhere refused,
                   and its write safety rule, an update's empty subject that keeps
                   the draft's marked one and a recording from demo's alias among it, and the
                   commands of the recordings of a chosen sender, offline
  test_refresh_upstream.py  the capture script's declaration and its hook, offline
  test_observed.py  docs/upstream/OBSERVED.md: each note's operation, recording and date, no
                   recorded answer with a quota header, no dated note outside the file and no
                   citation of evidence that the repository does not hold
docs/
  adr/0001-scope-sets-consent-decoded-view-and-loopback.md  the two scope sets, the consent,
                   the decoded view and both servers on loopback, superseded by ADR-0002
  adr/0002-scope-sets-consent-decoded-view-and-loopback.md  ADR-0001's four decisions in its
                   place, the decoded view's with a part's charset, the text of a mail of HTML
                   alone with text_from and the snippet's entities decoded, and its two
                   amendments of point (e): a text past the result cap read in parts by
                   get_message and get_draft, and get_thread's every text whole, a message
                   whose row alone passes the cap named in a note
  adr/0003-a-chosen-sender-from-the-send-as-list.md  the rules of a chosen sender: the
                   send-as listing, send_as_email and its two refusals, the From from the
                   listing's row with no signature, the From that an update keeps and a reply
                   that writes none unless a sender is given
  upstream/OBSERVED.md  what Gmail and Google's token endpoint do that no page of the
                   documentation states, each note with its probe: the one file under
                   docs/upstream/ written by hand, which test_observed.py holds
```

`tests/test_tasks.py`, the family's, holds beside the replays `classify` on the recorded and the
documented error answers and the value sets written by hand, held against
`docs/upstream/discovery.json`.
