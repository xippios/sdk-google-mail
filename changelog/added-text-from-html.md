- A mail without a plain-text part answers `text` from its first HTML part, its tags
  dropped and each block's end a line break, in `get_message`, `get_thread` and `get_draft`,
  where `text` was `None`. The decoded view's new field `text_from` names the part that
  `text` came from, `text/plain` or `text/html`. (ADR-0002,
  https://github.com/xippios/sdk-google-mail/issues/123)
