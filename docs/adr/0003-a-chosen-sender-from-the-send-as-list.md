# ADR-0003: A chosen sender from the send-as list

Status: Accepted · Date: 2026-12-23 · Decided by https://github.com/xippios/sdk-google-mail/issues/179 · Amended 2026-12-23 by https://github.com/xippios/sdk-google-mail/issues/184

## Context

Up to 0.5.0 a composed message carries no From, and Gmail sets one
(`docs/upstream/OBSERVED.md`), so a caller cannot choose among the addresses that the mailbox
sends as. https://github.com/xippios/sdk-google-mail/issues/150 asks for a message from one of
them, and leaves two choices open: what an update of a draft does with the sender that the
draft holds, and what a reply sends from.

The facts it rests on are the snapshot's, under `docs/upstream/`:

- `settings.sendAs.list` is a GET that `gmail.readonly` and `gmail.modify` both cover, and
  its answer holds the primary address beside the aliases (`discovery.json`). It costs 1
  quota unit (`pages/quota.md`).
- A row's `sendAsEmail` is "The email address that appears in the "From:" header for mail
  sent using this alias.", its `verificationStatus` applies to custom "from" aliases alone
  and reads `accepted` where "The address is ready to use as a send-as alias.", and its
  `signature` is "included in messages composed with this alias in the Gmail web UI"
  (`discovery.json`, `schemas.SendAs`). `schemas.SmtpMsa`
  says of `username` and of `password` that each is "never populated in responses".
- For a custom address whose `displayName` is empty, "Gmail will populate the "From:" header
  with the name that is used for the primary address associated with the account"
  (`discovery.json`, `schemas.SendAs`).

Gmail answered HTTP 200 to `drafts.create`, `drafts.update`, `drafts.send` and
`messages.send` of messages that the package wrote with the From of an accepted alias, and
each read-back carries one From (`docs/upstream/OBSERVED.md`). The recorded fixtures write
every address of a message `user@example.com`, so they do not hold which address that From
names.

## Decision

A caller names one of the mailbox's own addresses and nothing else, no From is written from a
caller's text, and a call that names no sender sends the requests that 0.5.0 sends, in number
and order, but for the From that an update keeps by point (d).

- (a) **The listing.** `list_send_as(account)` reads `settings.sendAs.list`, 1 quota unit,
  under either scope set, so it needs no new consent. It answers one row per address, the
  primary one among them, with upstream's fields under their Python names: `send_as_email`,
  `display_name`, `reply_to_address`, `is_primary`, `is_default`, `verification_status`,
  `treat_as_alias`, `signature`, and `smtp_msa` with its `host`, `port` and `security_mode`,
  without `username` and `password`. It is a tool of the read server and an HTTP route.
- (b) **The argument and its two refusals.** `create_draft`, `update_draft` and
  `send_message` take `send_as_email=None`, one bare address, under the name of the row's key.
  A value that holds a display name, angle brackets or a line break, or that is no single
  address with a domain, is refused before any request (`check_sender`), naming the argument
  and never the value. Given, the preview and the confirmed call each read the list, one
  request of 1 unit, and an address that the list lacks, or holds neither as the primary nor
  as an alias whose `verification_status` is `accepted`, compared without regard to case, is
  refused after that read: the refusal words each read that the call sent, the draft's or the
  original's before the list's, says that nothing was written, and names `list_send_as`
  (`_read_sender`).
- (c) **The From from the listing.** The header is built with `email.headerregistry.Address`
  from the row, its `display_name` and its `send_as_email`, never from the caller's text
  (`sender_address`). A line break in the name is taken as a space, an empty name writes the
  bare address, and a domain outside ASCII goes out in its IDNA form, as a recipient's does.
  A message gets no signature, which Gmail adds in its web interface alone, and the tools'
  descriptions say so. From joins the headers that a preview shows (`PREVIEW_HEADERS`): a
  composing preview's `from_` is the chosen row's address, and the previews of `send_draft`
  and `delete_draft` show the stored From, with no request more.
- (d) **The kept sender of an update.** `update_draft` that names neither an original nor
  `send_as_email` writes the stored draft's From again, as it keeps the draft's conversation
  (https://github.com/xippios/sdk-google-mail/issues/131): its confirmed call reads the
  draft's headers already and takes the From from that read (`Kept.sender`), where it names
  one address, and the preview shows it. A caller moves a draft to another address by naming
  it. An update that names an original (`in_reply_to_message_id`) reads no draft when
  confirmed, so it writes no From unless a sender is given, and its preview warns where the
  stored draft's From is another address than the account's (`_another_sender`), naming no
  address.
- (e) **A reply.** A reply (`in_reply_to_message_id`) writes no From unless a sender is
  given, so Gmail sets it, as it does for every message of 0.5.0. The package does not pick
  the address that the original was sent to: a caller reads it from the original's To and
  names it.

## Consequences

- A call with `send_as_email` reads the send-as list, `settings.sendAs.list` of 1 unit: its
  preview in the place of the account's address, `users.getProfile` of 1 unit, and its
  confirmed call as one request more. A refused address costs the reads sent up to and with
  the list's, and writes nothing. A call without it sends the requests that it sent before, in
  number and order, but for the From that a confirmed update keeps of its draft.
- A draft whose sender a person chose in Gmail keeps it through an update that names no
  original, and the preview of an update that names one warns that it would lose a From other
  than the account's address.
- A message sent through the package carries no signature, even where the row holds one; a
  caller who wants one writes it into the body.
- An alias whose `display_name` is empty goes out under its bare address. Whether Gmail then
  writes the primary address's name into the From, as the discovery document says of such an
  alias, no recording shows.
- Which address a read-back's From names is held by the live test that sends from the alias,
  `test_a_draft_and_a_message_go_out_from_demo_s_alias` in `tests/test_live.py`, which
  compares it with the row's address at run time, since the fixtures cannot.
- A reply from the address that the original was sent to stays the caller's choice. The reply
  tools of https://github.com/xippios/sdk-google-mail/issues/142, if they come, may take it up
  by a record of their own.
- A change of these rules amends this record, twice at most (`docs/adr/README.md`).
