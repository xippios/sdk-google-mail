# ADR-0001: Two scope sets, one consent per account, the decoded view and servers on loopback

Status: Accepted · Date: 2026-12-02 · Decided by https://github.com/xippios/sdk-core/issues/484 · Amended 2026-12-04 by https://github.com/xippios/sdk-google-mail/issues/25 · Amended 2026-12-04 by https://github.com/xippios/sdk-google-mail/issues/7 · Decision 3 changed in part by ADR-0002 (2026-12-18)

## Context

The maintainer decided what follows for this source on 2026-10-29, and it stood in sdk-core's
[ADR-0025](https://github.com/xippios/sdk-core/blob/main/docs/adr/0025-google-mail.md) beside
what entered core: the loopback option of a read server, the renewing bearer, the account
registry and the binding of a server to one account. On 2026-11-24 he gave each source the
records about itself (https://github.com/xippios/sdk-core/issues/484, part 8). This record
states the source's own part, as the code has it, so that a change of its scopes or its view
waits on no record of core. It changes no behavior.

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
3. **A message is read as a decoded view, its parts picked by MIME role.** `get_message` and
   `get_thread` return the ids, the labels, the time, the size and the snippet; thirteen
   headers, From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To, References, Reply-To,
   Sender, List-Id and List-Unsubscribe, as given; the first `text/plain` part decoded; and the
   attachments' metadata, never their content. `get_message` adds the first `text/html` part on
   request. Decoding the tree is parsing a value, the one override that conventions §3 permits,
   and the whole tree stays on the endpoint wrapper's `Message.payload`. A message over the
   result cap comes back as a preview with a note that says how to read it shorter. Amended by
   https://github.com/xippios/sdk-google-mail/issues/25: the view kept nine headers, and a
   reply could not see where its sender wants answers, Reply-To, who sent for From, Sender, or
   the list a message came from and how to leave it, List-Id and List-Unsubscribe. A fixture
   keeps the four as well: Reply-To and Sender lose their names and addresses as every address
   header does, and each link of List-Unsubscribe reads `<REDACTED>`, since a link to leave a
   list names its subscriber. Amended by https://github.com/xippios/sdk-google-mail/issues/7,
   on the maintainer's decision of 2026-12-04: no task read an attachment's content, and
   `get_attachment` reads one, by `messages.attachments.get`, as text where it is UTF-8 text,
   as the text that pypdf extracts where it is a PDF, and as Gmail's base64 for the rest,
   with the bytes whole for a Python caller. The decoded view still lists the attachments'
   metadata alone, never their content, so a message reads at the size of its text, and an
   attachment is read by its `attachment_id` when it is wanted.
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
  the data is.

## Consequences

- A change of one of the four is decided in this repository, by an amendment of this record or
  by one that supersedes it.
- sdk-core's ADR-0025 stays in force for what is core's. Where the code and the tests cite it,
  the citation stays true, and a citation of a record of sdk-core names its repository, so that
  a bare `ADR-0001` is this one.
- A task that deletes a message for good or changes a setting brings a third scope set with it,
  and the consent tool's `--scopes` takes its name.
- The package ships no gateway. Who serves a mailbox beyond loopback puts one in front.
