# ADR-0002: The decoded view of a message

Status: Accepted · Date: 2026-12-18 · Decided by https://github.com/xippios/sdk-google-mail/issues/134

## Context

This record changes decision 3 of ADR-0001 in part, and the status of ADR-0001 names it. The
rest of ADR-0001 stands as written.

Decision 3 of ADR-0001 holds the decoded view that `get_message`, `get_thread` and `get_draft`
answer, and it carries two amendments, the most that a record takes (`docs/adr/README.md`).
Three findings of 2026-12-18 change the view again. Each was reproduced offline at v0.4.0, two
of them with a mail built for the purpose, since no recorded mail shows them:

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

Each change is parsing a value, the one override that sdk-core's conventions §3 permit a
projection. The faithful tree and the snippet as Gmail sent it stay on the endpoint wrapper's
`Message`.

## Decision

1. **The view picks a message's parts by MIME role.** `get_message`, `get_thread` and
   `get_draft` return the ids, the labels, the time, the size and the snippet; thirteen headers
   of the top-level part, From, To, Cc, Bcc, Date, Subject, Message-ID, In-Reply-To,
   References, Reply-To, Sender, List-Id and List-Unsubscribe, as given; the text; and the
   attachments' metadata, never their content. `get_message` adds the first `text/html` part
   on request. The whole tree stays on the endpoint wrapper's `Message.payload`. A message
   over the result cap comes back as a preview with a note that says how to read it shorter.
   A fixture keeps the thirteen headers: every address header loses its names and addresses,
   and each link of List-Unsubscribe reads `<REDACTED>`. `get_attachment` reads an
   attachment's content by its `attachment_id`, as text where it is UTF-8 text, as the text
   that pypdf extracts where it is a PDF and as Gmail's base64 for the rest, with the bytes
   whole for a Python caller, so a message reads at the size of its text. This is decision 3
   of ADR-0001 with both of its amendments
   (https://github.com/xippios/sdk-google-mail/issues/25,
   https://github.com/xippios/sdk-google-mail/issues/7), as the code holds it.
2. **A part reads in the charset it declares, unless Latin-1 or Windows-1252 stands over
   UTF-8.** A body is base64url decoded and read in the `charset` of its part's
   `Content-Type`, else as UTF-8, with U+FFFD for what the charset cannot read. Where the part
   declares Latin-1 or Windows-1252, by any name that Python's codecs know for them
   (`iso-8859-1`, `latin1`, `windows-1252` and `cp1252` among them), and its bytes decode
   strictly as UTF-8 and hold a byte outside ASCII, so a sequence of several bytes, the part
   reads as UTF-8. A true Latin-1 or Windows-1252 text with a letter outside ASCII is almost
   never valid UTF-8, and a text of ASCII alone reads the same either way, so the rule takes
   nothing from a part that declares its charset rightly. It holds for `text` and `html`
   alike (https://github.com/xippios/sdk-google-mail/issues/122).
3. **A mail without a plain text answers the text of its HTML, and `text_from` names the
   part.** `text` is the first `text/plain` part that is no attachment. Where the mail has
   none, it is the text of the first `text/html` part that is no attachment, read with the
   standard library's `html.parser`: the tags dropped, the entities decoded, the content of
   `script`, `style` and `title` left out, as a browser shows none of it, the markup's
   whitespace collapsed outside `pre` as a browser collapses it, and the start and the end of
   a block and each `br` a line break. `text_from` is the media type of the part that `text`
   came from, `text/plain` or `text/html`, and `None` where the mail has neither, so a text
   derived from markup is never taken for the sender's own. `html` stays the part's markup,
   on request only (https://github.com/xippios/sdk-google-mail/issues/123).
4. **A snippet's entities are decoded.** The `snippet` of the decoded view and of a search's
   row is Gmail's with its HTML entities decoded by the standard library's `html.unescape`,
   so `&#39;` reads as an apostrophe. The endpoint wrappers' `Message` and `Thread` keep the
   snippet as Gmail sent it, and so do the recorded answers
   (https://github.com/xippios/sdk-google-mail/issues/125).

Rejected:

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
  (sdk-core ADR-0028).

## Consequences

- A change of the decoded view amends this record, as a change of decision 3 amended
  ADR-0001 before it.
- `DecodedMessage` carries `text_from`, so a caller of `get_message`, `get_thread` or
  `get_draft` tells the sender's plain text from a text derived from markup.
- The preview of `send_draft` shows the lines of a stored draft's plain text alone, and its
  `has_text` is false for a draft of HTML alone, as `text_from` of `get_draft` says.
- The recorded fixtures stay as Gmail sent them, entities included. A mail of HTML alone or
  with a wrong charset is built in its test, since no recorded mail is one and the package
  composes neither.
