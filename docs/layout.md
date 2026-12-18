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
                   RenewingBearerAuth, and SCOPE_SETS
  _consent.py      xippios-google-mail-auth, the loopback PKCE consent that prints a
                   refresh token once
  _compose.py      the RFC 2822 text a write task sends (EmailMessage, 7-bit, CRLF; no
                   From; an HTML alternative and attached files on request), its base64url
                   raw, the checks of the addresses (a domain outside ASCII in its IDNA form),
                   their bound of 500, the subject and the files, a reply's headers from the
                   original (Reply)
  _decode.py       decode_message, the decoded view of a message's MIME tree, and
                   decode_attachment, an attachment's content as text, a PDF's text by pypdf
                   or Gmail's base64
src/xippios/google/mail/api/
  <operation>.py   one module per operation, named by its method id minus the shared
                   gmail.users. (conventions §2): the reads get_profile, labels_list,
                   labels_get, messages_list, messages_get, threads_get, drafts_list,
                   drafts_get and messages_attachments_get, and the writes drafts_create,
                   drafts_update, drafts_send, drafts_delete, labels_create, labels_patch,
                   labels_delete, messages_send, messages_modify, messages_trash and
                   messages_untrash
scripts/
  record_fixture.py  records one exchange of the demo account, sent once by core's send_once,
                     or every exchange of a task run for demo, a read's 400 or 404 among them
                     and a write task under the write safety rule, naming the id of a write it
                     sent; core's Scrub takes the credentials in their every form, then its own
                     step the addresses, names, ids, links and tokens, inside core's frame
tests/
  fixtures/        recorded responses, never hand-written: <wrapper>/<case>.json, or
                   <task>/<case>.json for an exchange recorded through a task (conventions
                   §10), the k-th exchange of one recording <task>/<case>_<k>.json
  conftest.py      beside the family's: the demo account alone, dated, which gives a wrapper's
                   answers their times, profile, which replays the sender's read of a
                   composing preview, and no_writes, a session-wide audit hook
                   (sys.addaudithook) that watches every file write of the tests that take it
  test_auth.py     RefreshTokenAuth: the refresh, a read's 401 sent again, the refusals, no disk
  test_consent.py  the consent tool, offline
  test_account_lock.py  the package's wiring of core's --account lock on both servers
  test_contract.py the package contract's own part: ENV_VARS, what each tasks module declares
                   for its server, the read server's hold to loopback among it, what a caller is
                   told, the README's Scope against the discovery document, and no reference
                   scaffold
  test_tasks_messages.py  the read tasks on labels, messages and threads: replays, Gmail's
                   refusals of an unknown id and a bad page token, MCP calls, the search's
                   bound, its pages, the cap of a long page and its default page against the
                   discovery document, the thread's slice, its end and its cut note, and the
                   decoder's rules on messages built in memory
  test_tasks_drafts.py  the draft tasks: what each sends, the previews that read the draft
                   first and refuse an unknown id, then the sender, the replays and MCP calls
  test_tasks_labels.py  the label tasks: get_label's counts and colour, the previews of a
                   change and a deletion that read the label first and refuse an unknown id,
                   the fields checked before any request, what each write sends and the MCP
                   calls
  test_tasks_attachments.py  attachments in and out: get_attachment's three forms, its
                   replays and MCP call, the composed message's parts, the files' checks and
                   previews, send_draft's preview of a stored draft's files, the IDNA form of
                   a domain and the bound of 500 recipients
  test_tasks_write.py  the write tasks: previews that send their reads alone, the sender's
                   and a message's as a search shows it, and refuse an unknown message or a
                   label id that the mailbox lacks, the refusals before any request, those of
                   an id for the read tasks too, the composer, replays and MCP calls of the
                   confirmed tools, a restore among them, the write server (core's
                   assert_write_tools) and the live tests' safety helper
  test_record_fixture.py  the recorder's step, its check and its write safety rule, offline
  test_refresh_upstream.py  the capture script's declaration and its hook, offline
  test_observed.py  docs/upstream/OBSERVED.md: each note's operation, recording and date, no
                   recorded answer with a quota header, no dated note outside the file and no
                   citation of evidence that the repository does not hold
docs/
  adr/0001-scope-sets-consent-decoded-view-and-loopback.md  the two scope sets, the consent,
                   the decoded view and both servers on loopback, superseded by ADR-0002
  adr/0002-scope-sets-consent-decoded-view-and-loopback.md  ADR-0001's four decisions in its
                   place, the decoded view's with a part's charset, the text of a mail of HTML
                   alone with text_from and the snippet's entities decoded
```

`tests/test_tasks.py`, the family's, holds beside the replays `classify` on the recorded and the
documented error answers and the value sets written by hand, held against
`docs/upstream/discovery.json`.
