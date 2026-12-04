- The previews of `modify_message`, `trash_message` and `untrash_message` read the message as
  `search_messages` reads one, one `messages.get` of 20 quota units, and show its sender,
  subject and labels in `message`, with `gmail.users.messages.get` in `reads`. An id that
  names no message is refused there by Gmail's answer, and a modify's preview also reads the
  mailbox's labels, one `labels.list` of 1 unit, and refuses a label id that no label has,
  where the previews answered without a request.
  (https://github.com/xippios/sdk-google-mail/issues/39)
